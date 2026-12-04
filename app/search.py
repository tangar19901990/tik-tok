from app.offer_validation import CONDITIONS, parse_currency, parse_price
from app.normalization import normalize_brand, normalize_model_key, normalize_source_key
from app.settings import get_setting
from app.tire_size import parse_tire_size_parts

SORT_SQL = {
    "price_asc": "price_minor ASC, id ASC",
    "price_desc": "price_minor DESC, id ASC",
}
DEFAULT_SORT = "price_asc"
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
MAX_PAGE = 1_000_000
CONDITION_GROUPS = {"new": ("new",), "used": ("used_inspected", "used_uninspected")}
_TRUE_VALUES = ("true", "1", "yes")
_FALSE_VALUES = ("false", "0", "no", "")
COLUMNS = (
    "id", "import_id", "source_name", "source_listing_id", "source_url", "title_raw",
    "brand_raw", "brand", "model_raw", "model", "size_raw", "size_key", "condition",
    "price_minor", "currency", "quantity", "price_is_per", "duplicate_status", "duplicate_of_id",
)


class SearchParamError(ValueError):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("; ".join(f"{e['field']}: {e['message']}" for e in errors))


def _text(params, key):
    value = params.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _int(params, key, errors, default, low, high):
    text = _text(params, key)
    if text is None:
        return default
    if not text.isdigit() or not low <= int(text) <= high:
        errors.append({"field": key, "message": f"має бути цілим числом від {low} до {high}"})
        return default
    return int(text)


def _rim(params, errors):
    text = _text(params, "rim")
    if text is None:
        return None
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        value = None
    if value is None or not 10 <= value <= 30 or (value * 2) % 1 != 0:
        errors.append({"field": "rim", "message": "має бути 10–30 з кроком 0.5"})
        return None
    return value


def _bool(params, key, errors):
    value = params.get(key)
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE_VALUES:
        return True
    if text in _FALSE_VALUES:
        return False
    errors.append({"field": key, "message": "має бути true або false"})
    return False


def _call(errors, field, parser, value):
    try:
        return parser(value)
    except ValueError as exc:
        errors.append({"field": field, "message": str(exc)})
        return None


def parse_search_params(params):
    errors = []
    criteria = {}

    size = _text(params, "size")
    criteria["size_key"] = (
        _call(errors, "size", lambda text: parse_tire_size_parts(text)["canonical"], size) if size else None
    )
    criteria["width"] = _int(params, "width", errors, None, 100, 999)
    criteria["aspect"] = _int(params, "aspect", errors, None, 20, 100)
    criteria["rim"] = _rim(params, errors)

    condition = _text(params, "condition")
    if condition is None:
        criteria["condition_values"] = None
    elif condition in CONDITION_GROUPS:
        criteria["condition_values"] = CONDITION_GROUPS[condition]
    elif condition in CONDITIONS:
        criteria["condition_values"] = (condition,)
    else:
        errors.append({"field": "condition", "message": "невідомий стан"})
        criteria["condition_values"] = None

    brand = _text(params, "brand")
    criteria["brand_key"] = normalize_brand(brand)["brand_key"] if brand else None
    model = _text(params, "model")
    criteria["model_key"] = normalize_model_key(model) if model else None

    criteria["price_min"] = _call(errors, "price_min", parse_price, _text(params, "price_min")) if _text(params, "price_min") else None
    criteria["price_max"] = _call(errors, "price_max", parse_price, _text(params, "price_max")) if _text(params, "price_max") else None
    if criteria["price_min"] is not None and criteria["price_max"] is not None and criteria["price_min"] > criteria["price_max"]:
        errors.append({"field": "price_max", "message": "має бути не менше за price_min"})

    currency = _text(params, "currency")
    criteria["currency"] = _call(errors, "currency", parse_currency, currency) if currency else None

    supplier = _text(params, "supplier")
    criteria["supplier_key"] = normalize_source_key(supplier) if supplier else None

    criteria["hide_possible"] = _bool(params, "hide_possible", errors)

    sort = _text(params, "sort") or DEFAULT_SORT
    if sort not in SORT_SQL:
        errors.append({"field": "sort", "message": f"має бути одне з: {', '.join(SORT_SQL)}"})
        sort = DEFAULT_SORT
    criteria["sort"] = sort

    criteria["page"] = _int(params, "page", errors, 1, 1, MAX_PAGE)
    criteria["page_size"] = _int(params, "page_size", errors, DEFAULT_PAGE_SIZE, 1, MAX_PAGE_SIZE)

    if errors:
        raise SearchParamError(errors)
    return criteria


def build_where(criteria):
    clauses = []
    args = []
    if criteria["size_key"] is not None:
        clauses.append("size_key = ?")
        args.append(criteria["size_key"])
    if criteria["width"] is not None:
        clauses.append("width_mm = ?")
        args.append(criteria["width"])
    if criteria["aspect"] is not None:
        clauses.append("aspect = ?")
        args.append(criteria["aspect"])
    if criteria["rim"] is not None:
        clauses.append("rim = ?")
        args.append(criteria["rim"])
    if criteria["condition_values"] is not None:
        values = criteria["condition_values"]
        clauses.append(f"condition IN ({', '.join('?' * len(values))})")
        args.extend(values)
    if criteria["brand_key"] is not None:
        clauses.append("brand_key = ?")
        args.append(criteria["brand_key"])
    if criteria["model_key"] is not None:
        clauses.append("model_key = ?")
        args.append(criteria["model_key"])
    if criteria["price_min"] is not None:
        clauses.append("price_minor >= ?")
        args.append(criteria["price_min"])
    if criteria["price_max"] is not None:
        clauses.append("price_minor <= ?")
        args.append(criteria["price_max"])
    if criteria["currency"] is not None:
        clauses.append("currency = ?")
        args.append(criteria["currency"])
    if criteria["supplier_key"] is not None:
        clauses.append("source_key = ?")
        args.append(criteria["supplier_key"])
    if criteria["hide_possible"]:
        clauses.append("duplicate_status = 'none'")
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, args


def format_price(price_minor):
    return f"{price_minor // 100}.{price_minor % 100:02d}"


def search_offers(conn, params):
    criteria = parse_search_params(params)
    if criteria["currency"] is None and (criteria["price_min"] is not None or criteria["price_max"] is not None):
        criteria["currency"] = get_setting(conn, "default_currency")

    where, args = build_where(criteria)
    total = conn.execute(f"SELECT COUNT(*) FROM offers{where}", args).fetchone()[0]
    offset = (criteria["page"] - 1) * criteria["page_size"]
    rows = conn.execute(
        f"SELECT {', '.join(COLUMNS)} FROM offers{where} ORDER BY {SORT_SQL[criteria['sort']]} LIMIT ? OFFSET ?",
        [*args, criteria["page_size"], offset],
    ).fetchall()
    items = []
    for row in rows:
        item = dict(zip(COLUMNS, row))
        item["price_text"] = format_price(item["price_minor"])
        items.append(item)
    return {
        "total": total,
        "page": criteria["page"],
        "page_size": criteria["page_size"],
        "items": items,
    }
