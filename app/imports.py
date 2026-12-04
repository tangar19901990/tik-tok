import csv
import hashlib
import io
import json
import os
from pathlib import Path

from app.db import backup_db
from app.offer_validation import OfferValidationError, validate_offer
from app.offers import create_import, store_offer, summarize, update_import_summary

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_DATA_ROWS = 5000
ALLOWED_ENCODINGS = ("utf-8-sig", "cp1251")
REQUIRED_FIELDS = ("size", "price", "currency", "quantity", "condition")
HEADER_ALIASES = {
    "size": ("size", "розмір", "размер", "tire_size"),
    "price": ("price", "ціна", "цена"),
    "currency": ("currency", "валюта"),
    "quantity": ("quantity", "qty", "кількість", "количество"),
    "condition": ("condition", "стан", "состояние"),
    "title": ("title", "name", "назва", "название", "наименование"),
    "brand": ("brand", "бренд", "марка"),
    "model": ("model", "модель"),
    "price_is_per": ("price_is_per", "ціна за", "цена за"),
    "listing_id": ("listing_id", "external_id"),
    "url": ("url", "link", "посилання", "ссылка"),
}


class ImportRejected(ValueError):
    pass


def _normalize_header(name):
    return " ".join(name.strip().lower().split())


def _detect_delimiter(first_line):
    return ";" if first_line.count(";") > first_line.count(",") else ","


def resolve_mapping(headers, overrides=None):
    index_by_header = {}
    for index, name in enumerate(headers):
        index_by_header.setdefault(_normalize_header(name), index)

    mapping = {}
    for field, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if alias in index_by_header:
                mapping[field] = index_by_header[alias]
                break

    for field, header in (overrides or {}).items():
        if field not in HEADER_ALIASES:
            raise ImportRejected(f"невідоме поле мапінгу: {field}")
        key = _normalize_header(header)
        if key not in index_by_header:
            raise ImportRejected(f"колонка для мапінгу не знайдена: {header}")
        mapping[field] = index_by_header[key]

    missing = [field for field in REQUIRED_FIELDS if field not in mapping]
    if missing:
        raise ImportRejected("не знайдено обов'язкові колонки: " + ", ".join(missing))
    return mapping


def _check_source_name(source_name):
    if not isinstance(source_name, str) or not source_name.strip():
        raise ImportRejected("вкажіть джерело (supplier_name/source_name)")
    if len(source_name.strip()) > 100:
        raise ImportRejected("назва джерела занадто довга")
    return source_name.strip()


def _database_file(conn):
    row = conn.execute("PRAGMA database_list").fetchone()
    return row[2] or None


def _run_csv_import(conn, path, source_name, *, encoding, mapping, expected_checksum, dry_run):
    source_name = _check_source_name(source_name)
    if encoding not in ALLOWED_ENCODINGS:
        raise ImportRejected(f"кодування має бути одне з: {', '.join(ALLOWED_ENCODINGS)}")

    file_path = Path(path)
    if file_path.suffix.lower() != ".csv":
        raise ImportRejected("очікується файл .csv")
    if not file_path.is_file():
        raise ImportRejected("файл не знайдено")
    if file_path.stat().st_size > MAX_FILE_BYTES:
        raise ImportRejected(f"файл перевищує ліміт {MAX_FILE_BYTES // (1024 * 1024)} МБ")

    content = file_path.read_bytes()
    checksum = hashlib.sha256(content).hexdigest()
    if expected_checksum is not None and expected_checksum != checksum:
        raise ImportRejected("файл змінився після перегляду; виконайте перегляд повторно")

    try:
        text = content.decode(encoding)
    except UnicodeDecodeError:
        raise ImportRejected(f"файл не читається як {encoding}; вкажіть інше кодування")

    delimiter = _detect_delimiter(text.split("\n", 1)[0])
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    try:
        headers = next(reader)
    except StopIteration:
        raise ImportRejected("файл порожній")

    column_index = resolve_mapping(headers, mapping)
    used_columns = set(column_index.values())
    ignored_columns = [name for i, name in enumerate(headers) if i not in used_columns and name.strip()]

    data_rows = [
        (line_number, row)
        for line_number, row in enumerate(reader, start=2)
        if any(cell.strip() for cell in row)
    ]
    if not data_rows:
        raise ImportRejected("файл не містить рядків даних")
    if len(data_rows) > MAX_DATA_ROWS:
        raise ImportRejected(f"файл перевищує ліміт {MAX_DATA_ROWS} рядків")

    db_file = _database_file(conn)
    if not dry_run and db_file and os.path.getsize(db_file) > 0:
        backup_db(db_file, label="pre-import")

    conn.execute("BEGIN IMMEDIATE")
    try:
        import_id = create_import(
            conn,
            kind="csv",
            source_name=source_name,
            filename=file_path.name,
            checksum=checksum,
            encoding=encoding,
            delimiter=delimiter,
            mapping={field: headers[index] for field, index in column_index.items()},
        )
        results = []
        for line_number, row in data_rows:
            values = {field: (row[index] if index < len(row) else "") for field, index in column_index.items()}
            values["source_name"] = source_name
            raw = {
                name: (row[i] if i < len(row) else "")
                for i, name in enumerate(headers)
                if name.strip()
            }
            try:
                clean, warnings = validate_offer(values)
            except OfferValidationError as exc:
                results.append({"row": line_number, "status": "error", "errors": exc.errors, "warnings": []})
                continue
            outcome = store_offer(conn, import_id, line_number, clean, raw, warnings)
            outcome["row"] = line_number
            results.append(outcome)

        summary = summarize([result["status"] for result in results])
        report = {
            "committed": not dry_run,
            "import_id": import_id,
            "checksum": checksum,
            "encoding": encoding,
            "delimiter": delimiter,
            "mapping": {field: headers[index] for field, index in column_index.items()},
            "ignored_columns": ignored_columns,
            "summary": summary,
            "rows": results,
        }
        update_import_summary(conn, import_id, summary, json.dumps(report, ensure_ascii=False, default=str))
        conn.execute("ROLLBACK" if dry_run else "COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise

    if dry_run:
        report["import_id"] = None
    return report


def preview_csv_import(conn, path, source_name, *, encoding="utf-8-sig", mapping=None):
    return _run_csv_import(
        conn, path, source_name, encoding=encoding, mapping=mapping, expected_checksum=None, dry_run=True
    )


def commit_csv_import(conn, path, source_name, *, expected_checksum, encoding="utf-8-sig", mapping=None):
    return _run_csv_import(
        conn, path, source_name, encoding=encoding, mapping=mapping,
        expected_checksum=expected_checksum, dry_run=False,
    )
