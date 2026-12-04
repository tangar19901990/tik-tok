import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import i18n
from app.db import connect, init_db
from app.i18n import (
    LANGUAGES,
    check_locales,
    find_missing_keys,
    get_text,
    get_ui_text,
    load_catalog,
)
from app.settings import set_setting


class CatalogTests(unittest.TestCase):
    def test_ukrainian_text_by_key(self):
        self.assertEqual(get_text("uk", "nav.settings"), "Налаштування")

    def test_russian_text_by_key(self):
        self.assertEqual(get_text("ru", "nav.settings"), "Настройки")

    def test_unknown_key_raises_key_error(self):
        with self.assertRaises(KeyError):
            get_text("uk", "no.such.key")

    def test_unsupported_language_raises_value_error(self):
        with self.assertRaises(ValueError):
            get_text("en", "nav.settings")

    def test_catalogs_have_identical_key_sets(self):
        self.assertEqual(check_locales(), {"ru": [], "uk": []})

    def test_every_translation_is_non_empty_string(self):
        for lang in LANGUAGES:
            for key, value in load_catalog(lang).items():
                self.assertIsInstance(value, str, f"{lang}:{key}")
                self.assertTrue(value.strip(), f"{lang}:{key}")

    def test_missing_translation_detected_for_russian(self):
        catalogs = {"uk": {"a": "1", "b": "2"}, "ru": {"a": "1"}}

        self.assertEqual(find_missing_keys(catalogs), {"uk": [], "ru": ["b"]})

    def test_missing_translation_detected_for_ukrainian(self):
        catalogs = {"uk": {"a": "1"}, "ru": {"a": "1", "c": "3"}}

        self.assertEqual(find_missing_keys(catalogs), {"uk": ["c"], "ru": []})

    def test_identical_key_sets_report_nothing_missing(self):
        catalogs = {"uk": {"a": "1"}, "ru": {"a": "2"}}

        self.assertEqual(find_missing_keys(catalogs), {"uk": [], "ru": []})


class CatalogValidationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(i18n, "LOCALES_DIR", Path(self._tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)

    def _write(self, lang, data):
        (Path(self._tmp.name) / f"{lang}.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )

    def test_non_string_translation_is_rejected(self):
        self._write("uk", {"a": 1})

        with self.assertRaises(ValueError):
            load_catalog("uk")

    def test_empty_translation_is_rejected(self):
        self._write("ru", {"a": "  "})

        with self.assertRaises(ValueError):
            load_catalog("ru")

    def test_non_object_catalog_is_rejected(self):
        self._write("uk", ["a", "b"])

        with self.assertRaises(ValueError):
            load_catalog("uk")

    def test_key_missing_in_one_language_is_not_silently_replaced(self):
        self._write("uk", {"only.uk": "Тільки українською"})
        self._write("ru", {})

        self.assertEqual(get_text("uk", "only.uk"), "Тільки українською")
        with self.assertRaises(KeyError):
            get_text("ru", "only.uk")


class UiLanguageIntegrationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "app.db"
        init_db(self.path)
        self.conn = connect(self.path)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_default_ui_language_is_russian(self):
        self.assertEqual(get_ui_text(self.conn, "nav.settings"), "Настройки")

    def test_ui_text_follows_stored_ui_language(self):
        set_setting(self.conn, "ui_language", "uk")

        self.assertEqual(get_ui_text(self.conn, "nav.settings"), "Налаштування")


if __name__ == "__main__":
    unittest.main()
