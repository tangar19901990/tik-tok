import argparse
import html
import re
import socketserver
import sqlite3
import sys
import uuid
from collections import Counter
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from math import ceil
from pathlib import Path
from typing import NamedTuple
from urllib.parse import parse_qs, urlencode, urlsplit

from app.db import backup_db, connect, init_db
from app.i18n import get_text
from app.imports import MAX_FILE_BYTES, ImportRejected, commit_csv_import, preview_csv_import
from app.market_stats import compute_market_stats, load_market_rows
from app.normalization import normalize_brand, normalize_model_key
from app.offer_validation import CONDITIONS, CURRENCIES, PRICE_PER_VALUES, OfferValidationError
from app.offers import USED_CONDITIONS, add_manual_offer
from app.search import MAX_PAGE, SearchParamError, search_offers
from app.settings import get_setting, set_setting
from app.tire_size import parse_tire_size_parts

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = PROJECT_ROOT / "data" / "gt_tires_hunter.db"
STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_FORM_BYTES = 64 * 1024
MAX_UPLOAD_BYTES = MAX_FILE_BYTES + 64 * 1024
CATALOG_PAGE_SIZE = 50
PREVIEW_ROWS = 200
UPLOAD_TOKEN = re.compile(r"[0-9a-f]{32}")
ENCODINGS = ("utf-8-sig", "cp1251")
MARKET_CONDITIONS = ("new", "used_inspected", "used_uninspected")
SEARCH_CONDITIONS = ("", "new", "used", "used_inspected", "used_uninspected")
IMPORT_STATUSES = ("imported", "possible_duplicate", "duplicate", "error")
STATIC_FILES = {
    "/static/app.css": ("app.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
}
CSP = "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'"
NAV = (
    ("/", "nav.home"),
    ("/catalog", "nav.offers"),
    ("/search", "nav.search"),
    ("/offers/new", "nav.add"),
    ("/import", "nav.import"),
    ("/market", "nav.market"),
    ("/settings", "nav.settings"),
)


class Part(NamedTuple):
    filename: str | None
    data: bytes


class GTServer(HTTPServer):
    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_port = self.server_address[1]


def e(value):
    return "" if value is None else html.escape(str(value), quote=True)


def money_text(minor):
    if minor is None:
        return "—"
    value = (Decimal(str(minor)) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return str(value)


def prepare_database(path):
    db_path = Path(path)
    created = not db_path.exists()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if not created:
        conn = connect(db_path)
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            conn.close()
        if integrity != "ok":
            raise RuntimeError(f"Перевірка цілісності не пройдена: {integrity}")
    applied = init_db(db_path)
    return {"path": str(db_path), "created": created, "applied_migrations": applied}


def make_server(db_path, *, host=HOST, port=DEFAULT_PORT, uploads_dir=None, backups_dir=None):
    db = Path(db_path)
    prepare_database(db)
    server = GTServer((host, port), Handler)
    server.db_path = db
    server.uploads_dir = Path(uploads_dir) if uploads_dir is not None else db.parent / "uploads"
    server.backups_dir = Path(backups_dir) if backups_dir is not None else db.parent / "backups"
    server.uploads_dir.mkdir(parents=True, exist_ok=True)
    return server


def check_host(host_header, port):
    return host_header in {f"{HOST}:{port}", f"localhost:{port}"}


def check_origin(headers, port):
    value = headers.get("Origin") or headers.get("Referer")
    if not value:
        return False
    parts = urlsplit(value)
    return parts.scheme == "http" and parts.netloc in {f"{HOST}:{port}", f"localhost:{port}"}


def parse_multipart(body, content_type, max_bytes=MAX_UPLOAD_BYTES):
    if len(body) > max_bytes:
        raise ValueError("запит перевищує ліміт розміру")
    match = re.search(r'boundary=(?:"([^"]+)"|([^;\s]+))', content_type or "")
    if not match:
        raise ValueError("відсутній boundary у multipart-запиті")
    delimiter = b"--" + (match.group(1) or match.group(2)).encode("ascii")
    parts = {}
    for chunk in body.split(delimiter)[1:]:
        if chunk.startswith(b"--"):
            break
        if chunk.startswith(b"\r\n"):
            chunk = chunk[2:]
        if chunk.endswith(b"\r\n"):
            chunk = chunk[:-2]
        header_blob, separator, data = chunk.partition(b"\r\n\r\n")
        if not separator:
            continue
        headers = header_blob.decode("utf-8", "replace")
        disposition = re.search(r"Content-Disposition:[^\r\n]*", headers, re.IGNORECASE)
        if disposition is None:
            continue
        name = re.search(r'name="([^"]*)"', disposition.group(0))
        if name is None:
            continue
        filename = re.search(r'filename="([^"]*)"', disposition.group(0))
        parts[name.group(1)] = Part(filename.group(1) if filename else None, data)
    return parts


def _int_param(raw, default, low, high):
    if raw is None or raw == "":
        return default, False
    if not raw.isdigit():
        return default, True
    value = int(raw)
    if not low <= value <= high:
        return default, True
    return value, False


class Ctx:
    def __init__(self, conn, cfg, query, form, files):
        self.conn = conn
        self.cfg = cfg
        self.query = query
        self.form = form
        self.files = files
        self.lang = get_setting(conn, "ui_language")
        self.current = ""

    def t(self, key):
        return get_text(self.lang, key)

    def label(self, prefix, value, allowed):
        if value in allowed:
            return e(self.t(f"{prefix}.{value}"))
        return e(value)


def field(name, label, value="", *, error=None, kind="text", required=False, extra=""):
    attrs = f' type="{kind}" name="{e(name)}" value="{e(value)}"'
    if required:
        attrs += " required"
    cls = ' class="invalid"' if error else ""
    mark = " *" if required else ""
    message = f'<span class="err">{e(error)}</span>' if error else ""
    return f'<label class="field"><span>{e(label)}{mark}</span><input{attrs}{extra}{cls}>{message}</label>'


def select(name, label, options, selected, *, error=None, ctx):
    rows = "".join(
        f'<option value="{e(value)}"{" selected" if value == selected else ""}>{e(text)}</option>'
        for value, text in options
    )
    message = f'<span class="err">{e(error)}</span>' if error else ""
    cls = ' class="invalid"' if error else ""
    return (
        f'<label class="field"><span>{e(label)}</span>'
        f'<select name="{e(name)}"{cls}>{rows}</select>{message}</label>'
    )


def table(headers, rows, ctx):
    head = "".join(f"<th>{e(ctx.t(h))}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def notice(kind, text):
    return f'<div class="notice {kind}">{e(text)}</div>'


def page(ctx, title, body):
    links_list = []
    for path, key in NAV:
        current = ' aria-current="page"' if path == ctx.current else ""
        links_list.append(f'<a href="{path}"{current}>{e(ctx.t(key))}</a>')
    links = "".join(links_list)
    return (
        '<!doctype html><html lang="' + e(ctx.lang) + '"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{e(title)} — {e(ctx.t('app.title'))}</title>"
        '<link rel="stylesheet" href="/static/app.css"></head><body>'
        f'<header class="top"><a class="brand" href="/">{e(ctx.t("app.title"))}</a>'
        '<button class="nav-toggle" type="button" aria-controls="nav" aria-expanded="false">☰</button>'
        f'<nav id="nav">{links}</nav></header>'
        f"<main><h1>{e(title)}</h1>{body}</main>"
        '<script src="/static/app.js"></script></body></html>'
    )


def home(ctx):
    conn = ctx.conn
    total = conn.execute("SELECT COUNT(*) FROM offers").fetchone()[0]
    new = conn.execute("SELECT COUNT(*) FROM offers WHERE condition = 'new'").fetchone()[0]
    used = conn.execute(
        "SELECT COUNT(*) FROM offers WHERE condition IN (?, ?)", USED_CONDITIONS
    ).fetchone()[0]
    possible = conn.execute("SELECT COUNT(*) FROM offers WHERE duplicate_status = 'possible'").fetchone()[0]
    recent = conn.execute(
        "SELECT size_key, brand, model, condition, price_minor, currency, price_is_per, source_name, created_at "
        "FROM offers ORDER BY id DESC LIMIT 10"
    ).fetchall()
    schema = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    db_size = Path(ctx.cfg.db_path).stat().st_size

    cards = "".join(
        f'<div class="card"><span>{e(ctx.t(key))}</span><strong>{e(value)}</strong></div>'
        for key, value in (
            ("home.total", total),
            ("home.new", new),
            ("home.used", used),
            ("home.possible", possible),
        )
    )
    if recent:
        rows = [
            [
                e(size), e(brand or ""), e(model or ""), ctx.label("cond", condition, CONDITIONS),
                e(money_text(price)), e(currency),
                ctx.label("per", per, PRICE_PER_VALUES), e(source), e(added),
            ]
            for size, brand, model, condition, price, currency, per, source, added in recent
        ]
        recent_html = table(
            ["table.size", "table.brand", "table.model", "table.condition", "table.price",
             "table.currency", "table.per", "table.supplier", "table.added"],
            rows, ctx,
        )
    else:
        recent_html = notice("info", ctx.t("home.empty"))

    db_rows = [
        [e(ctx.t("home.db_path")), e(ctx.cfg.db_path)],
        [e(ctx.t("home.db_size")), e(db_size)],
        [e(ctx.t("home.db_schema")), e(schema)],
        [e(ctx.t("home.db_integrity")), e(integrity)],
    ]
    db_html = "".join(f"<tr><th>{a}</th><td>{b}</td></tr>" for a, b in db_rows)
    sources = [
        ("source.manual", "source.connected"),
        ("source.csv", "source.connected"),
        ("source.olx", "source.not_connected"),
        ("source.prom", "source.not_connected"),
        ("source.other", "source.not_connected"),
    ]
    source_rows = [[e(ctx.t(name)), e(ctx.t(state))] for name, state in sources]
    body = (
        f'<section class="cards">{cards}</section>'
        f"<h2>{e(ctx.t('home.recent'))}</h2>{recent_html}"
        f"<h2>{e(ctx.t('home.db_state'))}</h2>"
        f'<div class="table-wrap"><table class="kv"><tbody>{db_html}</tbody></table></div>'
        f"<h2>{e(ctx.t('home.sources'))}</h2>"
        f'{table(["table.supplier", "table.status"], source_rows, ctx)}'
    )
    ctx.current = "/"
    return 200, page(ctx, ctx.t("nav.home"), body)


def catalog(ctx):
    page_no, bad_page = _int_param(ctx.query.get("page"), 1, 1, MAX_PAGE)
    conn = ctx.conn
    total = conn.execute("SELECT COUNT(*) FROM offers").fetchone()[0]
    pages = max(1, ceil(total / CATALOG_PAGE_SIZE))
    rows = conn.execute(
        "SELECT size_key, brand, model, condition, price_minor, currency, price_is_per, quantity, "
        "source_name, source_url, created_at FROM offers ORDER BY id DESC LIMIT ? OFFSET ?",
        (CATALOG_PAGE_SIZE, (page_no - 1) * CATALOG_PAGE_SIZE),
    ).fetchall()
    notes = notice("error", ctx.t("common.form_errors")) if bad_page else ""
    if rows:
        body_rows = []
        for size, brand, model, condition, price, currency, per, quantity, source, url, added in rows:
            link = (
                f'<a href="{e(url)}" rel="noopener noreferrer" target="_blank">{e(ctx.t("table.open"))}</a>'
                if url and urlsplit(url).scheme in ("http", "https") else ctx.t("common.none")
            )
            body_rows.append([
                e(size), e(brand or ""), e(model or ""), ctx.label("cond", condition, CONDITIONS),
                e(money_text(price)), e(currency), ctx.label("per", per, PRICE_PER_VALUES),
                e(quantity), e(source), link, e(added),
            ])
        grid = table(
            ["table.size", "table.brand", "table.model", "table.condition", "table.price",
             "table.currency", "table.per", "table.quantity", "table.supplier", "table.link",
             "table.added"],
            body_rows, ctx,
        )
    else:
        grid = notice("info", ctx.t("catalog.empty"))
    prev_link = (
        f'<a href="/catalog?page={page_no - 1}">{e(ctx.t("catalog.prev"))}</a>' if page_no > 1 else ""
    )
    next_link = (
        f'<a href="/catalog?page={page_no + 1}">{e(ctx.t("catalog.next"))}</a>' if page_no < pages else ""
    )
    pager = (
        f'<div class="pager">{prev_link}<span>{e(ctx.t("catalog.page"))} {page_no} / {pages}</span>{next_link}</div>'
    )
    body = (
        f"{notes}<p>{e(ctx.t('catalog.total'))}: <strong>{total}</strong></p>"
        f"{grid}{pager}"
    )
    ctx.current = "/catalog"
    return 200, page(ctx, ctx.t("catalog.title"), body)


def _search_form(ctx, params, errors=()):
    options = [(value, ctx.t(f"cond.{value}") if value else ctx.t("cond.any")) for value in SEARCH_CONDITIONS]
    sort_options = [("price_asc", ctx.t("search.sort_asc")), ("price_desc", ctx.t("search.sort_desc"))]
    currency_options = [("", ctx.t("cond.any"))] + [(c, c) for c in CURRENCIES]
    checked = " checked" if params.get("hide_possible") in ("1", "true", "yes") else ""
    error_html = ""
    if errors:
        items = "".join(f"<li>{e(err['field'])}: {e(err['message'])}</li>" for err in errors)
        error_html = f'<div class="notice error"><strong>{e(ctx.t("search.errors"))}</strong><ul>{items}</ul></div>'
    return (
        f'{error_html}<form method="get" action="/search" class="grid-form">'
        f'{field("size", ctx.t("search.size"), params.get("size", ""))}'
        f'{field("brand", ctx.t("search.brand"), params.get("brand", ""))}'
        f'{field("model", ctx.t("search.model"), params.get("model", ""))}'
        f'{select("condition", ctx.t("search.condition"), options, params.get("condition", ""), ctx=ctx)}'
        f'{field("price_min", ctx.t("search.price_min"), params.get("price_min", ""))}'
        f'{field("price_max", ctx.t("search.price_max"), params.get("price_max", ""))}'
        f'{select("currency", ctx.t("search.currency"), currency_options, params.get("currency", ""), ctx=ctx)}'
        f'{field("supplier", ctx.t("search.supplier"), params.get("supplier", ""))}'
        f'{select("sort", ctx.t("search.sort"), sort_options, params.get("sort", "price_asc"), ctx=ctx)}'
        f'<label class="check"><input type="checkbox" name="hide_possible" value="1"{checked}>'
        f'<span>{e(ctx.t("search.hide_possible"))}</span></label>'
        f'<button type="submit">{e(ctx.t("search.submit"))}</button></form>'
    )


def search(ctx):
    params = dict(ctx.query)
    result = None
    errors = []
    try:
        result = search_offers(ctx.conn, params)
    except SearchParamError as exc:
        errors = exc.errors
    body = _search_form(ctx, params, errors)
    if result is not None:
        if result["items"]:
            rows = [
                [
                    e(item["size_key"]), e(item["brand"] or ""), e(item["model"] or ""),
                    ctx.label("cond", item["condition"], CONDITIONS), e(item["price_text"]),
                    e(item["currency"]), ctx.label("per", item["price_is_per"], PRICE_PER_VALUES),
                    e(item["quantity"]), e(item["source_name"]),
                    (
                        f'<a href="{e(item["source_url"])}" rel="noopener noreferrer" target="_blank">'
                        f'{e(ctx.t("table.open"))}</a>'
                        if item["source_url"] and urlsplit(item["source_url"]).scheme in ("http", "https")
                        else e(ctx.t("common.none"))
                    ),
                    e(item["duplicate_status"]),
                ]
                for item in result["items"]
            ]
            grid = table(
                ["table.size", "table.brand", "table.model", "table.condition", "table.price",
                 "table.currency", "table.per", "table.quantity", "table.supplier", "table.link",
                 "table.status"],
                rows, ctx,
            )
        else:
            grid = notice("info", ctx.t("search.no_results"))
        base = {k: v for k, v in params.items() if v and k != "page"}
        pages = max(1, ceil(result["total"] / result["page_size"]))
        current = result["page"]
        prev_link = (
            f'<a href="/search?{e(urlencode({**base, "page": current - 1}))}">{e(ctx.t("catalog.prev"))}</a>'
            if current > 1 else ""
        )
        next_link = (
            f'<a href="/search?{e(urlencode({**base, "page": current + 1}))}">{e(ctx.t("catalog.next"))}</a>'
            if current < pages else ""
        )
        body += (
            f"<h2>{e(ctx.t('search.results'))}</h2>"
            f"<p>{e(ctx.t('catalog.total'))}: <strong>{result['total']}</strong></p>"
            f"{grid}<div class=\"pager\">{prev_link}<span>{e(ctx.t('catalog.page'))} {current} / {pages}</span>"
            f"{next_link}</div>"
        )
    ctx.current = "/search"
    return 200, page(ctx, ctx.t("search.title"), body)


def _offer_form(ctx, values, errors, *, notice_html=""):
    def err(name):
        return errors.get(name)

    def val(name):
        return values.get(name, "")

    condition_options = [(c, ctx.t(f"cond.{c}")) for c in CONDITIONS]
    currency_options = [(c, c) for c in CURRENCIES]
    per_options = [(v, ctx.t(f"per.{v}")) for v in PRICE_PER_VALUES]
    general = notice("error", ctx.t("common.form_errors")) if errors else ""
    body = (
        f'{notice_html}{general}<form method="post" action="/offers/new" class="grid-form">'
        f'{field("source_name", ctx.t("add.source_name"), val("source_name"), error=err("source_name"), required=True)}'
        f'{field("size", ctx.t("add.size"), val("size"), error=err("size"), required=True)}'
        f'{field("price", ctx.t("add.price"), val("price"), error=err("price"), required=True)}'
        f'{select("currency", ctx.t("add.currency"), currency_options, val("currency") or "UAH", error=err("currency"), ctx=ctx)}'
        f'{field("quantity", ctx.t("add.quantity"), val("quantity") or "1", error=err("quantity"), required=True)}'
        f'{select("condition", ctx.t("add.condition"), condition_options, val("condition") or "new", error=err("condition"), ctx=ctx)}'
        f'{field("title", ctx.t("add.item_title"), val("title"), error=err("title"))}'
        f'{field("brand", ctx.t("search.brand"), val("brand"), error=err("brand"))}'
        f'{field("model", ctx.t("search.model"), val("model"), error=err("model"))}'
        f'{field("listing_id", ctx.t("add.listing_id"), val("listing_id"), error=err("listing_id"))}'
        f'{field("url", ctx.t("add.url"), val("url"), error=err("url"))}'
        f'{select("price_is_per", ctx.t("add.price_per"), per_options, val("price_is_per") or "unit", error=err("price_is_per"), ctx=ctx)}'
        f'<button type="submit">{e(ctx.t("add.submit"))}</button></form>'
    )
    return body


def offer_form(ctx):
    ctx.current = "/offers/new"
    return 200, page(ctx, ctx.t("add.title"), _offer_form(ctx, {}, {}))


def offer_submit(ctx):
    ctx.current = "/offers/new"
    data = dict(ctx.form)
    try:
        result = add_manual_offer(ctx.conn, data)
    except OfferValidationError as exc:
        errors = {}
        for item in exc.errors:
            errors.setdefault(item["field"], item["message"])
        return 200, page(ctx, ctx.t("add.title"), _offer_form(ctx, data, errors))
    status = result["status"]
    if status == "duplicate":
        message = f"{ctx.t('add.duplicate')} {result['duplicate_of_id']}"
        kind = "info"
    elif status == "possible_duplicate":
        message = f"{ctx.t('add.saved_possible')} {result['offer_id']}"
        kind = "info"
    else:
        message = f"{ctx.t('add.saved')} {result['offer_id']}"
        kind = "success"
    warnings = result.get("warnings") or []
    warn_html = ""
    if warnings:
        items = "".join(f"<li>{e(w)}</li>" for w in warnings)
        warn_html = f'<div class="notice info"><strong>{e(ctx.t("add.warnings"))}</strong><ul>{items}</ul></div>'
    links = (
        f'<p><a class="button" href="/catalog">{e(ctx.t("add.open_catalog"))}</a> '
        f'<a class="button secondary" href="/offers/new">{e(ctx.t("add.another"))}</a></p>'
    )
    body = f"{notice(kind, message)}{warn_html}{links}"
    return 200, page(ctx, ctx.t("add.title"), body)


def _import_form(ctx, values=None, error=None):
    values = values or {}
    encoding_options = [(enc, enc) for enc in ENCODINGS]
    error_html = notice("error", error) if error else ""
    return (
        f"{error_html}"
        f'<form method="post" action="/import/preview" enctype="multipart/form-data" class="grid-form">'
        f'<label class="field"><span>{e(ctx.t("import.file"))} *</span>'
        f'<input type="file" name="file" accept=".csv,text/csv" required></label>'
        f'{field("source_name", ctx.t("import.source_name"), values.get("source_name", ""), required=True)}'
        f'{select("encoding", ctx.t("import.encoding"), encoding_options, values.get("encoding", "utf-8-sig"), ctx=ctx)}'
        f'<button type="submit">{e(ctx.t("import.preview_btn"))}</button></form>'
    )


def import_form(ctx):
    ctx.current = "/import"
    return 200, page(ctx, ctx.t("import.title"), _import_form(ctx))


def _summary_block(ctx, summary):
    items = [
        ("import.summary_total", summary["rows_total"]),
        ("import.summary_imported", summary["rows_imported"] - summary["rows_possible_duplicate"]),
        ("import.summary_possible", summary["rows_possible_duplicate"]),
        ("import.summary_duplicate", summary["rows_duplicate"]),
        ("import.summary_error", summary["rows_error"]),
    ]
    return "".join(
        f'<div class="card"><span>{e(ctx.t(key))}</span><strong>{e(value)}</strong></div>'
        for key, value in items
    )


def _rows_table(ctx, rows):
    body = []
    for row in rows[:PREVIEW_ROWS]:
        status = row["status"]
        status_text = ctx.t(f"import.status_{status}") if status in IMPORT_STATUSES else status
        messages = [item["message"] for item in row.get("errors", [])] + list(row.get("warnings", []))
        body.append([e(row.get("row")), e(status_text), e("; ".join(messages))])
    return table(["table.row", "table.status", "table.details"], body, ctx)


def import_preview(ctx):
    ctx.current = "/import"
    upload = ctx.files.get("file")
    source_name = ctx.form.get("source_name", "")
    encoding = ctx.form.get("encoding", "utf-8-sig")
    if encoding not in ENCODINGS:
        return 200, page(ctx, ctx.t("import.title"), _import_form(ctx, ctx.form, ctx.t("import.bad_encoding")))
    if upload is None or not upload.filename:
        return 200, page(ctx, ctx.t("import.title"), _import_form(ctx, ctx.form, ctx.t("import.none_selected")))
    if not upload.filename.lower().endswith(".csv"):
        return 200, page(ctx, ctx.t("import.title"), _import_form(ctx, ctx.form, ctx.t("import.not_csv")))
    if len(upload.data) > MAX_FILE_BYTES:
        return 200, page(ctx, ctx.t("import.title"), _import_form(ctx, ctx.form, ctx.t("import.too_large")))

    token = uuid.uuid4().hex
    path = ctx.cfg.uploads_dir / f"{token}.csv"
    path.write_bytes(upload.data)
    try:
        report = preview_csv_import(ctx.conn, path, source_name, encoding=encoding)
    except ImportRejected as exc:
        path.unlink(missing_ok=True)
        return 200, page(ctx, ctx.t("import.title"), _import_form(ctx, ctx.form, str(exc)))

    mapping = report.get("mapping", {})
    ignored = report.get("ignored_columns", [])
    confirm = (
        f'<form method="post" action="/import/commit" class="confirm" data-confirm="{e(ctx.t("import.confirm_ask"))}">'
        f'<input type="hidden" name="token" value="{e(token)}">'
        f'<input type="hidden" name="checksum" value="{e(report["checksum"])}">'
        f'<input type="hidden" name="source_name" value="{e(source_name)}">'
        f'<input type="hidden" name="encoding" value="{e(encoding)}">'
        f'<p>{e(ctx.t("import.confirm_hint"))}</p>'
        f'<button type="submit">{e(ctx.t("import.confirm_btn"))}</button></form>'
    )
    body = (
        f'<section class="cards">{_summary_block(ctx, report["summary"])}</section>'
        f"<h2>{e(ctx.t('import.mapping'))}</h2>"
        f'<div class="table-wrap"><table class="kv"><tbody>'
        + "".join(f"<tr><th>{e(field_name)}</th><td>{e(column)}</td></tr>" for field_name, column in mapping.items())
        + "</tbody></table></div>"
        f"<p>{e(ctx.t('import.ignored'))}: {e(', '.join(ignored) or ctx.t('common.none'))}</p>"
        f"<p>{e(ctx.t('import.checksum'))}: <code>{e(report['checksum'])}</code></p>"
        f"<h2>{e(ctx.t('import.rows_title'))}</h2>{_rows_table(ctx, report['rows'])}"
        f"{confirm}"
        f'<p><a href="/import">{e(ctx.t("import.new_file"))}</a></p>'
    )
    return 200, page(ctx, ctx.t("import.preview_title"), body)


def import_commit(ctx):
    ctx.current = "/import"
    token = ctx.form.get("token", "")
    source_name = ctx.form.get("source_name", "")
    encoding = ctx.form.get("encoding", "utf-8-sig")
    checksum = ctx.form.get("checksum", "")
    if not UPLOAD_TOKEN.fullmatch(token):
        return 400, page(ctx, ctx.t("import.title"), _import_form(ctx, ctx.form, ctx.t("import.token_invalid")))
    path = ctx.cfg.uploads_dir / f"{token}.csv"
    if not path.is_file():
        return 404, page(ctx, ctx.t("import.title"), _import_form(ctx, ctx.form, ctx.t("import.file_missing")))
    if encoding not in ENCODINGS:
        return 200, page(ctx, ctx.t("import.title"), _import_form(ctx, ctx.form, ctx.t("import.bad_encoding")))
    try:
        report = commit_csv_import(
            ctx.conn, path, source_name, expected_checksum=checksum, encoding=encoding
        )
    except ImportRejected as exc:
        return 200, page(ctx, ctx.t("import.title"), _import_form(ctx, ctx.form, str(exc)))
    path.unlink(missing_ok=True)
    body = (
        f"{notice('success', ctx.t('import.committed'))}"
        f'<section class="cards">{_summary_block(ctx, report["summary"])}</section>'
        f'<p><a class="button" href="/catalog">{e(ctx.t("add.open_catalog"))}</a> '
        f'<a class="button secondary" href="/import">{e(ctx.t("import.new_file"))}</a></p>'
    )
    return 200, page(ctx, ctx.t("import.committed"), body)


def _market_form(ctx, values, errors):
    condition_options = [(c, ctx.t(f"cond.{c}")) for c in MARKET_CONDITIONS]
    currency_options = [(c, c) for c in CURRENCIES]
    error_html = ""
    if errors:
        items = "".join(f"<li>{e(text)}</li>" for text in errors)
        error_html = f'<div class="notice error"><ul>{items}</ul></div>'
    return (
        f'<p class="hint">{e(ctx.t("market.hint"))}</p>{error_html}'
        f'<form method="get" action="/market" class="grid-form">'
        f'{field("size", ctx.t("market.size"), values.get("size", ""), required=True)}'
        f'{select("condition", ctx.t("market.condition"), condition_options, values.get("condition", "new"), ctx=ctx)}'
        f'{select("currency", ctx.t("market.currency"), currency_options, values.get("currency", "UAH"), ctx=ctx)}'
        f'{field("brand", ctx.t("market.brand"), values.get("brand", ""))}'
        f'{field("model", ctx.t("market.model"), values.get("model", ""))}'
        f'<button type="submit">{e(ctx.t("market.run"))}</button></form>'
    )


def _market_result(ctx, stats):
    if stats["status"] == "insufficient_data":
        banner = notice("warning", ctx.t("market.insufficient"))
    else:
        banner = ""
    st_key = {
        "normal": "market.st_normal",
        "low_confidence": "market.st_low",
        "insufficient_data": "market.st_insufficient",
    }[stats["status"]]
    conf_key = {"normal": "market.conf_normal", "low": "market.conf_low", "none": "market.conf_none"}[
        stats["confidence"]
    ]
    values = [
        ("market.status", ctx.t(st_key)),
        ("market.confidence", ctx.t(conf_key)),
        ("market.sample", stats["sample_size"]),
        ("market.sources", stats["source_count"]),
        ("market.min", money_text(stats["min"])),
        ("market.p25", money_text(stats["p25"])),
        ("market.median", money_text(stats["median"])),
        ("market.p75", money_text(stats["p75"])),
        ("market.max", money_text(stats["max"])),
    ]
    cards = "".join(
        f'<div class="card"><span>{e(ctx.t(key))}</span><strong>{e(value)}</strong></div>'
        for key, value in values
    )
    excluded = stats["excluded"]
    if excluded:
        counts = Counter(item["reason"] for item in excluded)
        summary = "".join(
            f"<li>{e(ctx.t('market.reason_' + reason))}: {count}</li>"
            for reason, count in sorted(counts.items())
        )
        rows = [[e(item["id"]), e(ctx.t("market.reason_" + item["reason"]))] for item in excluded[:100]]
        excluded_html = (
            f"<ul>{summary}</ul>"
            + table(["market.id", "market.reason"], rows, ctx)
        )
    else:
        excluded_html = notice("info", ctx.t("market.none_excluded"))
    return (
        f"{banner}<section class=\"cards\">{cards}</section>"
        f"<h2>{e(ctx.t('market.excluded'))}</h2>{excluded_html}"
    )


def market(ctx):
    ctx.current = "/market"
    query = ctx.query
    size_raw = (query.get("size") or "").strip()
    if not size_raw:
        return 200, page(ctx, ctx.t("market.title"), _market_form(ctx, query, []))
    errors = []
    size_key = None
    try:
        size_key = parse_tire_size_parts(size_raw)["canonical"]
    except ValueError as exc:
        errors.append(str(exc))
    condition = query.get("condition", "new")
    if condition not in MARKET_CONDITIONS:
        errors.append(f"{ctx.t('market.condition')}: {condition}")
    currency = query.get("currency", "UAH")
    if currency not in CURRENCIES:
        errors.append(f"{ctx.t('market.currency')}: {currency}")
    if errors:
        return 200, page(ctx, ctx.t("market.title"), _market_form(ctx, query, errors))
    brand_text = (query.get("brand") or "").strip()
    model_text = (query.get("model") or "").strip()
    criteria = {
        "size_key": size_key,
        "condition": condition,
        "currency": currency,
        "brand_key": normalize_brand(brand_text)["brand_key"] if brand_text else None,
        "model_key": normalize_model_key(model_text) if model_text else None,
    }
    rows = load_market_rows(ctx.conn, criteria)
    stats = compute_market_stats(rows, criteria, as_of=datetime.now(timezone.utc))
    body = _market_form(ctx, query, []) + _market_result(ctx, stats)
    return 200, page(ctx, ctx.t("market.title"), body)


def _settings_form(ctx, errors=(), message=""):
    lang_options = [("ru", ctx.t("settings.lang_ru")), ("uk", ctx.t("settings.lang_uk"))]
    currency_options = [(c, c) for c in CURRENCIES]
    current_lang = get_setting(ctx.conn, "ui_language")
    current_currency = get_setting(ctx.conn, "default_currency")
    error_html = ""
    if errors:
        items = "".join(f"<li>{e(text)}</li>" for text in errors)
        error_html = f'<div class="notice error"><ul>{items}</ul></div>'
    message_html = notice("success", message) if message else ""
    return (
        f"{message_html}{error_html}"
        f'<form method="post" action="/settings" class="grid-form">'
        f'{select("ui_language", ctx.t("settings.ui_language"), lang_options, current_lang, ctx=ctx)}'
        f'<p class="hint">{e(ctx.t("settings.language_hint"))}</p>'
        f'{select("default_currency", ctx.t("settings.currency"), currency_options, current_currency, ctx=ctx)}'
        f'<button type="submit">{e(ctx.t("common.save"))}</button></form>'
        f"<h2>{e(ctx.t('settings.backup_title'))}</h2>"
        f'<form method="post" action="/backup"><button type="submit" class="secondary">'
        f'{e(ctx.t("settings.backup_btn"))}</button></form>'
    )


def settings_view(ctx):
    ctx.current = "/settings"
    return 200, page(ctx, ctx.t("settings.title"), _settings_form(ctx))


def settings_save(ctx):
    ctx.current = "/settings"
    errors = []
    for key in ("ui_language", "default_currency"):
        value = ctx.form.get(key, "")
        try:
            set_setting(ctx.conn, key, value)
        except ValueError:
            errors.append(f"{ctx.t('settings.ui_language' if key == 'ui_language' else 'settings.currency')}: {value}")
    ctx.lang = get_setting(ctx.conn, "ui_language")
    ctx.current = "/settings"
    message = "" if errors else ctx.t("settings.saved")
    return 200 if not errors else 400, page(ctx, ctx.t("settings.title"), _settings_form(ctx, errors, message))


def backup_action(ctx):
    ctx.current = "/settings"
    try:
        target = backup_db(ctx.cfg.db_path, backup_dir=ctx.cfg.backups_dir, label="manual")
    except (OSError, sqlite3.DatabaseError):
        return 500, page(ctx, ctx.t("settings.title"), _settings_form(ctx, [ctx.t("settings.backup_failed")]))
    message = f"{ctx.t('settings.backup_done')} {target.name}"
    return 200, page(ctx, ctx.t("settings.title"), _settings_form(ctx, (), message))


ROUTES = {
    ("GET", "/"): home,
    ("GET", "/catalog"): catalog,
    ("GET", "/search"): search,
    ("GET", "/offers/new"): offer_form,
    ("POST", "/offers/new"): offer_submit,
    ("GET", "/import"): import_form,
    ("POST", "/import/preview"): import_preview,
    ("POST", "/import/commit"): import_commit,
    ("GET", "/market"): market,
    ("GET", "/settings"): settings_view,
    ("POST", "/settings"): settings_save,
    ("POST", "/backup"): backup_action,
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    server_version = "GTTiresHunter"
    sys_version = ""

    def log_message(self, format, *args):
        return

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def _handle(self, method):
        cfg = self.server
        if not check_host(self.headers.get("Host"), cfg.server_port):
            return self._send_text(403, "403 Forbidden")
        path = urlsplit(self.path).path
        if method == "GET" and path in STATIC_FILES:
            return self._send_static(path)
        route = ROUTES.get((method, path))
        if route is None:
            if any(known == path for _, known in ROUTES):
                return self._send_text(405, "405 Method Not Allowed")
            return self._send_text(404, "404 Not Found")

        query = {}
        form = {}
        files = {}
        if method == "POST":
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self._send_text(400, "400 Bad Request")
            limit = MAX_UPLOAD_BYTES if path == "/import/preview" else MAX_FORM_BYTES
            if length > limit:
                return self._send_text(413, "413 Payload Too Large")
            body = self.rfile.read(length) if length else b""
            if not check_origin(self.headers, cfg.server_port):
                return self._send_text(403, "403 Forbidden")
            content_type = self.headers.get("Content-Type", "")
            try:
                if content_type.startswith("multipart/form-data"):
                    for name, part in parse_multipart(body, content_type, limit).items():
                        if part.filename is None:
                            form[name] = part.data.decode("utf-8", "replace")
                        else:
                            files[name] = part
                else:
                    form = {
                        key: values[0]
                        for key, values in parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True).items()
                    }
            except ValueError:
                return self._send_text(400, "400 Bad Request")
        else:
            query = {key: values[0] for key, values in parse_qs(urlsplit(self.path).query, keep_blank_values=True).items()}

        conn = connect(cfg.db_path)
        try:
            ctx = Ctx(conn, cfg, query, form, files)
            status, text = route(ctx)
        except Exception:
            status, text = 500, None
        finally:
            conn.close()
        if text is None:
            return self._send_text(500, "500 Internal Server Error")
        self._send_bytes(status, text.encode("utf-8"), "text/html; charset=utf-8")

    def _security_headers(self):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")

    def _send_bytes(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self._security_headers()
        self.end_headers()
        self.wfile.write(data)

    def _send_text(self, status, message):
        self._send_bytes(status, message.encode("utf-8"), "text/plain; charset=utf-8")

    def _send_static(self, path):
        name, content_type = STATIC_FILES[path]
        data = (STATIC_DIR / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description="GT TIRES HUNTER — локальний інтерфейс (127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--db", default=str(DEFAULT_DB))
    args = parser.parse_args(argv)
    server = make_server(args.db, port=args.port)
    print(f"GT TIRES HUNTER: http://{HOST}:{server.server_port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
