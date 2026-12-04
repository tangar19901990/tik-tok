import re

_KEY_NOISE = re.compile(r"[\s\-_.]+")

_BRANDS = {
    "michelin": ("michelin", "Michelin"),
    "мішлен": ("michelin", "Michelin"),
    "bridgestone": ("bridgestone", "Bridgestone"),
    "bridgestonecorp": ("bridgestone", "Bridgestone"),
}


def _key(text):
    return _KEY_NOISE.sub("", text.casefold())


def normalize_brand(raw):
    text = raw.strip()
    key = _key(text)
    if key in _BRANDS:
        brand_key, display = _BRANDS[key]
    else:
        brand_key, display = key, text
    return {"brand_raw": text, "brand": display, "brand_key": brand_key}


def normalize_model_key(raw):
    return _key(raw.strip())


def normalize_source_key(raw):
    return " ".join(raw.split()).casefold()
