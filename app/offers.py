import json
from datetime import datetime, timezone

from app.offer_validation import CONDITIONS, validate_offer
from app.tire_size import parse_tire_size

NEW_CONDITIONS = ("new",)
USED_CONDITIONS = ("used_inspected", "used_uninspected")


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _fold(text):
    return (text or "").strip().casefold()


def summarize(statuses):
    return {
        "rows_total": len(statuses),
        "rows_imported": statuses.count("imported") + statuses.count("possible_duplicate"),
        "rows_possible_duplicate": statuses.count("possible_duplicate"),
        "rows_duplicate": statuses.count("duplicate"),
        "rows_error": statuses.count("error"),
    }


def create_import(conn, *, kind, source_name, filename=None, checksum=None, encoding=None, delimiter=None, mapping=None):
    cursor = conn.execute(
        "INSERT INTO imports (kind, filename, checksum, source_name, encoding, delimiter, mapping_json, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            kind,
            filename,
            checksum,
            source_name,
            encoding,
            delimiter,
            json.dumps(mapping, ensure_ascii=False, sort_keys=True) if mapping is not None else None,
            _now_iso(),
        ),
    )
    return cursor.lastrowid


def update_import_summary(conn, import_id, summary, report_json):
    conn.execute(
        "UPDATE imports SET rows_total = ?, rows_imported = ?, rows_possible_duplicate = ?, "
        "rows_duplicate = ?, rows_error = ?, report_json = ? WHERE id = ?",
        (
            summary["rows_total"],
            summary["rows_imported"],
            summary["rows_possible_duplicate"],
            summary["rows_duplicate"],
            summary["rows_error"],
            report_json,
            import_id,
        ),
    )


def _find_exact_duplicate(conn, clean):
    if clean["source_listing_id"]:
        return conn.execute(
            "SELECT id, price_minor FROM offers WHERE source_name = ? AND source_listing_id = ? ORDER BY id LIMIT 1",
            (clean["source_name"], clean["source_listing_id"]),
        ).fetchone()
    if clean["source_url"]:
        return conn.execute(
            "SELECT id, price_minor FROM offers WHERE source_name = ? AND source_url = ? ORDER BY id LIMIT 1",
            (clean["source_name"], clean["source_url"]),
        ).fetchone()
    return None


def _find_possible_duplicate(conn, clean):
    if not (clean["brand"] or clean["model"]):
        return None
    candidates = conn.execute(
        "SELECT id, brand, model FROM offers WHERE size_normalized = ? AND condition = ? AND price_minor = ? "
        "AND currency = ? AND quantity = ? AND source_name <> ? ORDER BY id",
        (
            clean["size_normalized"],
            clean["condition"],
            clean["price_minor"],
            clean["currency"],
            clean["quantity"],
            clean["source_name"],
        ),
    ).fetchall()
    key = (_fold(clean["brand"]), _fold(clean["model"]))
    for offer_id, brand, model in candidates:
        if (_fold(brand), _fold(model)) == key:
            return offer_id
    return None


def store_offer(conn, import_id, row_number, clean, raw, warnings):
    exact = _find_exact_duplicate(conn, clean)
    if exact is not None:
        duplicate_id, previous_price = exact
        return {
            "status": "duplicate",
            "duplicate_of_id": duplicate_id,
            "price_changed": previous_price != clean["price_minor"],
            "warnings": warnings,
        }

    possible_id = _find_possible_duplicate(conn, clean)
    status = "possible_duplicate" if possible_id is not None else "imported"
    cursor = conn.execute(
        "INSERT INTO offers (import_id, source_row_number, source_name, source_listing_id, source_url, "
        "title_raw, brand, model, size_raw, size_normalized, condition, price_minor, currency, quantity, "
        "price_is_per, raw_json, duplicate_status, duplicate_of_id, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            import_id,
            row_number,
            clean["source_name"],
            clean["source_listing_id"],
            clean["source_url"],
            clean["title_raw"],
            clean["brand"],
            clean["model"],
            clean["size_raw"],
            clean["size_normalized"],
            clean["condition"],
            clean["price_minor"],
            clean["currency"],
            clean["quantity"],
            clean["price_is_per"],
            json.dumps(raw, ensure_ascii=False, sort_keys=True),
            "possible" if possible_id is not None else "none",
            possible_id,
            _now_iso(),
        ),
    )
    return {
        "status": status,
        "offer_id": cursor.lastrowid,
        "duplicate_of_id": possible_id,
        "warnings": warnings,
    }


def add_manual_offer(conn, data):
    clean, warnings = validate_offer(data)
    conn.execute("BEGIN IMMEDIATE")
    try:
        import_id = create_import(conn, kind="manual", source_name=clean["source_name"])
        result = store_offer(conn, import_id, 1, clean, dict(data), warnings)
        result["row"] = 1
        summary = summarize([result["status"]])
        update_import_summary(conn, import_id, summary, json.dumps([result], ensure_ascii=False, default=str))
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    result["import_id"] = import_id
    return result


def find_offers(conn, *, size=None, condition=None):
    clauses = []
    params = []
    if size is not None:
        clauses.append("size_normalized = ?")
        params.append(parse_tire_size(size))
    if condition is not None:
        if condition == "new":
            values = NEW_CONDITIONS
        elif condition == "used":
            values = USED_CONDITIONS
        elif condition in CONDITIONS:
            values = (condition,)
        else:
            raise ValueError(f"невідомий стан для пошуку: {condition!r}")
        clauses.append(f"condition IN ({', '.join('?' * len(values))})")
        params.extend(values)

    sql = (
        "SELECT id, import_id, size_normalized, condition, price_minor, currency, quantity, "
        "brand, model, source_name, source_url FROM offers"
    )
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY price_minor, id"
    columns = (
        "id", "import_id", "size_normalized", "condition", "price_minor", "currency",
        "quantity", "brand", "model", "source_name", "source_url",
    )
    return [dict(zip(columns, row)) for row in conn.execute(sql, params).fetchall()]
