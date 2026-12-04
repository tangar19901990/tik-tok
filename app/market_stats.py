import math
from datetime import datetime, timedelta, timezone

FORMULA_VERSION = "market_stats-v1"
STALE_DAYS = 30
MIN_SAMPLE = 3
NORMAL_SAMPLE = 5
REQUIRED_CRITERIA = ("size_key", "condition", "currency")
OPTIONAL_CRITERIA = ("brand_key", "model_key")
_STAT_COLUMNS = (
    "id", "price_minor", "created_at", "source_name", "price_is_per",
    "duplicate_status", "size_key", "brand_key", "model_key", "condition", "currency",
)


def percentile(sorted_values, p):
    if not sorted_values:
        raise ValueError("порожня вибірка")
    if not 0 <= p <= 1:
        raise ValueError("p має бути від 0 до 1")
    position = (len(sorted_values) - 1) * p
    low = math.floor(position)
    high = math.ceil(position)
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (position - low)


def classify_sample(sample_size):
    if sample_size < MIN_SAMPLE:
        return "insufficient_data", "none"
    if sample_size < NORMAL_SAMPLE:
        return "low_confidence", "low"
    return "normal", "normal"


def _parse_timestamp(text):
    try:
        value = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value


def _exclusion_reason(row, criteria, as_of, stale_days, exclude_possible_duplicates):
    for field in REQUIRED_CRITERIA + OPTIONAL_CRITERIA:
        expected = criteria.get(field)
        if expected is not None and row[field] != expected:
            return "not_comparable"
    if row["price_is_per"] != "unit":
        return "price_per_set"
    if exclude_possible_duplicates and row["duplicate_status"] == "possible":
        return "possible_duplicate"
    created = _parse_timestamp(row["created_at"])
    if created is None:
        return "invalid_created_at"
    if as_of - created > timedelta(days=stale_days):
        return "stale"
    return None


def compute_market_stats(
    rows,
    criteria,
    *,
    as_of,
    stale_days=STALE_DAYS,
    exclude_possible_duplicates=True,
):
    if as_of.tzinfo is None:
        raise ValueError("as_of має бути з часовою зоною")
    for field in REQUIRED_CRITERIA:
        if criteria.get(field) is None:
            raise ValueError(f"обов'язковий критерій порівнянності: {field}")

    included = []
    excluded = []
    for row in rows:
        reason = _exclusion_reason(row, criteria, as_of, stale_days, exclude_possible_duplicates)
        if reason is None:
            included.append(row)
        else:
            excluded.append({"id": row["id"], "reason": reason})

    sample_size = len(included)
    status, confidence = classify_sample(sample_size)
    prices = sorted(row["price_minor"] for row in included)
    stats = {
        "formula_version": FORMULA_VERSION,
        "status": status,
        "confidence": confidence,
        "sample_size": sample_size,
        "source_count": len({row["source_name"] for row in included}),
        "as_of": as_of.isoformat(timespec="seconds"),
        "stale_days": stale_days,
        "comparability": {field: criteria.get(field) for field in REQUIRED_CRITERIA + OPTIONAL_CRITERIA},
        "excluded": excluded,
        "min": None,
        "p25": None,
        "median": None,
        "p75": None,
        "max": None,
    }
    if status != "insufficient_data":
        stats.update(
            min=round(prices[0], 2),
            p25=round(percentile(prices, 0.25), 2),
            median=round(percentile(prices, 0.5), 2),
            p75=round(percentile(prices, 0.75), 2),
            max=round(prices[-1], 2),
        )
    return stats


def load_market_rows(conn, criteria):
    clauses = ["size_key = ?", "condition = ?", "currency = ?"]
    params = [criteria["size_key"], criteria["condition"], criteria["currency"]]
    for field in OPTIONAL_CRITERIA:
        if criteria.get(field) is not None:
            clauses.append(f"{field} = ?")
            params.append(criteria[field])
    sql = f"SELECT {', '.join(_STAT_COLUMNS)} FROM offers WHERE {' AND '.join(clauses)} ORDER BY id"
    return [dict(zip(_STAT_COLUMNS, row)) for row in conn.execute(sql, params).fetchall()]
