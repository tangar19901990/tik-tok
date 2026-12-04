import json
from datetime import datetime, timezone

from app.offer_validation import CONDITIONS, validate_offer
from app.tire_size import parse_tire_size_parts

NEW_CONDITIONS = ("new",)
USED_CONDITIONS = ("used_inspected", "used_uninspected")


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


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
    if not (clean["brand_key"] and clean["model_key"]):
        return None
    row = conn.execute(
        "SELECT id FROM offers WHERE size_key = ? AND brand_key = ? AND model_key = ? AND condition = ? "
        "AND price_minor = ? AND currency = ? AND quantity = ? AND source_name <> ? ORDER BY id LIMIT 1",
        (
            clean["size_key"],
            clean["brand_key"],
            clean["model_key"],
            clean["condition"],
            clean["price_minor"],
            clean["currency"],
            clean["quantity"],
            clean["source_name"],
        ),
    ).fetchone()
    return row[0] if row else None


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
    row = {
        "import_id": import_id,
        "source_row_number": row_number,
        "source_name": clean["source_name"],
        "source_key": clean["source_key"],
        "source_listing_id": clean["source_listing_id"],
        "source_url": clean["source_url"],
        "title_raw": clean["title_raw"],
        "brand": clean["brand"],
        "model": clean["model"],
        "size_raw": clean["size_raw"],
        "size_normalized": clean["size_normalized"],
        "size_key": clean["size_key"],
        "width_mm": clean["width_mm"],
        "aspect": clean["aspect"],
        "rim": clean["rim"],
        "size_suffix": clean["size_suffix"],
        "load_index": clean["load_index"],
        "speed_index": clean["speed_index"],
        "brand_raw": clean["brand_raw"],
        "brand_key": clean["brand_key"],
        "model_raw": clean["model_raw"],
        "model_key": clean["model_key"],
        "condition": clean["condition"],
        "price_minor": clean["price_minor"],
        "currency": clean["currency"],
        "quantity": clean["quantity"],
        "price_is_per": clean["price_is_per"],
        "raw_json": json.dumps(raw, ensure_ascii=False, sort_keys=True),
        "duplicate_status": "possible" if possible_id is not None else "none",
        "duplicate_of_id": possible_id,
        "created_at": _now_iso(),
    }
    columns = list(row)
    cursor = conn.execute(
        f"INSERT INTO offers ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
        [row[column] for column in columns],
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


def find_offers(conn, *, size=None, condition=None, width=None, aspect=None, rim=None):
    clauses = []
    params = []
    if size is not None:
        clauses.append("size_key = ?")
        params.append(parse_tire_size_parts(size)["canonical"])
    if width is not None:
        clauses.append("width_mm = ?")
        params.append(width)
    if aspect is not None:
        clauses.append("aspect = ?")
        params.append(aspect)
    if rim is not None:
        clauses.append("rim = ?")
        params.append(rim)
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

    columns = (
        "id", "import_id", "size_normalized", "width_mm", "aspect", "rim", "condition",
        "price_minor", "currency", "quantity", "brand", "model", "source_name", "source_url",
    )
    sql = f"SELECT {', '.join(columns)} FROM offers"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY price_minor, id"
    return [dict(zip(columns, row)) for row in conn.execute(sql, params).fetchall()]
