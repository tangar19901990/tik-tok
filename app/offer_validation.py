import re
from decimal import Decimal
from urllib.parse import urlsplit

from app.normalization import normalize_brand, normalize_model_key, normalize_source_key
from app.tire_size import parse_tire_size_parts

CONDITIONS = ("new", "used_inspected", "used_uninspected", "retreaded", "carcass_only", "unknown")
CURRENCIES = ("UAH", "USD", "EUR")
PRICE_PER_VALUES = ("unit", "set")
MAX_PRICE_MINOR = 100_000_000_00
MAX_QUANTITY = 10_000

_CONDITION_ALIASES = {
    "new": "new",
    "нова": "new",
    "нові": "new",
    "новая": "new",
    "новые": "new",
    "used_inspected": "used_inspected",
    "б/у з перевіркою": "used_inspected",
    "б/у с проверкой": "used_inspected",
    "used_uninspected": "used_uninspected",
    "used": "used_uninspected",
    "б/у": "used_uninspected",
    "вживана": "used_uninspected",
    "б/у без перевірки": "used_uninspected",
    "б/у без проверки": "used_uninspected",
    "retreaded": "retreaded",
    "протекторована": "retreaded",
    "восстановленная": "retreaded",
    "carcass_only": "carcass_only",
    "каркас": "carcass_only",
    "unknown": "unknown",
}

_CURRENCY_ALIASES = {"грн": "UAH", "грн.": "UAH", "₴": "UAH", "$": "USD", "€": "EUR"}

_TEXT_LIMITS = {"source_name": 100, "title": 300, "brand": 100, "model": 100, "listing_id": 100, "url": 2048}

_PRICE_PATTERN = re.compile(r"\d+(?:[.,]\d{1,2})?")
_QUANTITY_PATTERN = re.compile(r"\d+")


class OfferValidationError(ValueError):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("; ".join(f"{e['field']}: {e['message']}" for e in errors))


def parse_price(text):
    cleaned = re.sub(r"[\s\u00a0\u202f]", "", text)
    if not _PRICE_PATTERN.fullmatch(cleaned):
        raise ValueError(f"ціна має бути додатним числом (до 2 знаків після коми): {text!r}")
    minor = int(Decimal(cleaned.replace(",", ".")).scaleb(2))
    if not 0 < minor <= MAX_PRICE_MINOR:
        raise ValueError(f"ціна поза допустимим діапазоном: {text!r}")
    return minor


def parse_quantity(text):
    if not _QUANTITY_PATTERN.fullmatch(text):
        raise ValueError(f"кількість має бути цілим числом: {text!r}")
    quantity = int(text)
    if not 1 <= quantity <= MAX_QUANTITY:
        raise ValueError(f"кількість поза допустимим діапазоном: {text!r}")
    return quantity


def parse_currency(text):
    key = text.lower()
    if key in _CURRENCY_ALIASES:
        return _CURRENCY_ALIASES[key]
    if key.upper() in CURRENCIES:
        return key.upper()
    raise ValueError(f"валюта має бути одна з {', '.join(CURRENCIES)}: {text!r}")


def parse_condition(text):
    key = " ".join(text.lower().split())
    if key in _CONDITION_ALIASES:
        return _CONDITION_ALIASES[key], None
    return "unknown", f"стан {text!r} не розпізнано, збережено як unknown"


def parse_url(text):
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError(f"посилання має починатися з http:// або https://: {text!r}")
    return text


def _limited(field, text):
    if len(text) > _TEXT_LIMITS[field]:
        raise ValueError(f"перевищено {_TEXT_LIMITS[field]} символів")
    return text


def _as_text(value):
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("значення має бути текстом або числом")
    if isinstance(value, (int, float)):
        return str(value)
    if not isinstance(value, str):
        raise ValueError("значення має бути текстом або числом")
    return value.strip() or None


def validate_offer(data):
    errors = []
    warnings = []
    clean = {}

    def fail(field, message):
        errors.append({"field": field, "message": message})

    def required(field, parse):
        try:
            text = _as_text(data.get(field))
        except ValueError as exc:
            fail(field, str(exc))
            return None
        if text is None:
            fail(field, "обов'язкове поле")
            return None
        try:
            return parse(text)
        except ValueError as exc:
            fail(field, str(exc))
            return None

    def optional(field):
        try:
            text = _as_text(data.get(field))
        except ValueError as exc:
            fail(field, str(exc))
            return None
        if text is None:
            return None
        try:
            return _limited(field, text)
        except ValueError as exc:
            fail(field, str(exc))
            return None

    clean["source_name"] = required("source_name", lambda text: _limited("source_name", text))
    clean["source_key"] = normalize_source_key(clean["source_name"]) if clean["source_name"] else None

    size = required("size", lambda text: {**parse_tire_size_parts(text), "size_raw": text})
    if size is not None:
        clean["size_raw"] = size["size_raw"]
        clean["size_normalized"] = size["canonical"]
        clean["size_key"] = size["canonical"]
        clean["width_mm"] = size["width_mm"]
        clean["aspect"] = size["aspect"]
        clean["rim"] = size["rim"]
        clean["size_suffix"] = size["suffix"]
        clean["load_index"] = size["load_index"]
        clean["speed_index"] = size["speed_index"]

    clean["price_minor"] = required("price", parse_price)
    clean["currency"] = required("currency", parse_currency)
    clean["quantity"] = required("quantity", parse_quantity)

    condition = required("condition", parse_condition)
    if condition is not None:
        clean["condition"], warning = condition
        if warning:
            warnings.append(warning)

    clean["title_raw"] = optional("title")

    brand_text = optional("brand")
    brand = normalize_brand(brand_text) if brand_text else None
    clean["brand_raw"] = brand["brand_raw"] if brand else None
    clean["brand"] = brand["brand"] if brand else None
    clean["brand_key"] = brand["brand_key"] if brand else None

    model_text = optional("model")
    clean["model"] = model_text
    clean["model_raw"] = model_text
    clean["model_key"] = normalize_model_key(model_text) if model_text else None

    if clean["title_raw"] is None and not (clean["brand"] and clean["model"]):
        fail("title", "вкажіть назву або бренд і модель")

    try:
        price_per = _as_text(data.get("price_is_per")) or "unit"
    except ValueError as exc:
        fail("price_is_per", str(exc))
        price_per = None
    if price_per is not None:
        if price_per.lower() in PRICE_PER_VALUES:
            clean["price_is_per"] = price_per.lower()
        else:
            fail("price_is_per", f"має бути одне зі значень: {', '.join(PRICE_PER_VALUES)}")

    clean["source_listing_id"] = optional("listing_id")
    clean["source_url"] = optional_url(data, fail)

    if errors:
        raise OfferValidationError(errors)
    return clean, warnings


def optional_url(data, fail):
    try:
        text = _as_text(data.get("url"))
    except ValueError as exc:
        fail("url", str(exc))
        return None
    if text is None:
        return None
    try:
        return parse_url(_limited("url", text))
    except ValueError as exc:
        fail("url", str(exc))
        return None
