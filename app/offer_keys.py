from app.normalization import normalize_brand, normalize_model_key
from app.tire_size import parse_tire_size_parts


def backfill_offer_keys(conn):
    rows = conn.execute(
        "SELECT id, size_raw, brand, model FROM offers WHERE size_key IS NULL ORDER BY id"
    ).fetchall()
    if not rows:
        return 0

    conn.execute("BEGIN IMMEDIATE")
    try:
        updated = 0
        for offer_id, size_raw, brand, model in rows:
            try:
                parts = parse_tire_size_parts(size_raw)
            except ValueError:
                continue
            brand_info = normalize_brand(brand) if brand else None
            conn.execute(
                "UPDATE offers SET size_key = ?, width_mm = ?, aspect = ?, rim = ?, size_suffix = ?, "
                "load_index = ?, speed_index = ?, brand_raw = ?, brand_key = ?, model_raw = ?, model_key = ? "
                "WHERE id = ?",
                (
                    parts["canonical"],
                    parts["width_mm"],
                    parts["aspect"],
                    parts["rim"],
                    parts["suffix"],
                    parts["load_index"],
                    parts["speed_index"],
                    brand_info["brand_raw"] if brand_info else None,
                    brand_info["brand_key"] if brand_info else None,
                    model,
                    normalize_model_key(model) if model else None,
                    offer_id,
                ),
            )
            updated += 1
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return updated
