import json
from pathlib import Path

from app.settings import get_setting

LOCALES_DIR = Path(__file__).resolve().parent / "locales"
LANGUAGES = ("ru", "uk")


def _check_language(lang):
    if lang not in LANGUAGES:
        raise ValueError(f"Unsupported language: {lang!r}")


def load_catalog(lang):
    _check_language(lang)
    with open(LOCALES_DIR / f"{lang}.json", encoding="utf-8") as handle:
        catalog = json.load(handle)
    if not isinstance(catalog, dict) or not all(
        isinstance(key, str) and isinstance(value, str) and value.strip()
        for key, value in catalog.items()
    ):
        raise ValueError(f"Invalid catalog for {lang!r}")
    return catalog


def get_text(lang, key):
    catalog = load_catalog(lang)
    if key not in catalog:
        raise KeyError(key)
    return catalog[key]


def get_ui_text(conn, key):
    return get_text(get_setting(conn, "ui_language"), key)


def find_missing_keys(catalogs):
    all_keys = set()
    for catalog in catalogs.values():
        all_keys.update(catalog)
    return {
        lang: sorted(all_keys - set(catalog))
        for lang, catalog in catalogs.items()
    }


def check_locales():
    catalogs = {lang: load_catalog(lang) for lang in LANGUAGES}
    return find_missing_keys(catalogs)
