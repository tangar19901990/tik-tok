import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import connect, init_db
from app.settings import get_setting, set_setting


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "app.db"
        init_db(self.path)
        self.conn = connect(self.path)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def _row_count(self, key):
        conn = sqlite3.connect(self.path)
        try:
            return conn.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (key,)).fetchone()[0]
        finally:
            conn.close()

    def test_returns_default_when_no_row_stored(self):
        self.assertEqual(get_setting(self.conn, "ui_language"), "ru")
        self.assertEqual(get_setting(self.conn, "default_currency"), "UAH")

    def test_set_then_get_returns_stored_value(self):
        set_setting(self.conn, "ui_language", "uk")

        self.assertEqual(get_setting(self.conn, "ui_language"), "uk")

    def test_update_overwrites_without_duplicate_rows(self):
        set_setting(self.conn, "default_currency", "USD")
        set_setting(self.conn, "default_currency", "EUR")

        self.assertEqual(get_setting(self.conn, "default_currency"), "EUR")
        self.assertEqual(self._row_count("default_currency"), 1)

    def test_settings_persist_across_connections(self):
        set_setting(self.conn, "ui_language", "uk")
        self.conn.close()

        reopened = connect(self.path)
        try:
            self.assertEqual(get_setting(reopened, "ui_language"), "uk")
        finally:
            reopened.close()
        self.conn = connect(self.path)

    def test_unknown_key_is_rejected_for_get_and_set(self):
        with self.assertRaises(ValueError):
            get_setting(self.conn, "no_such_key")
        with self.assertRaises(ValueError):
            set_setting(self.conn, "no_such_key", "x")

    def test_invalid_value_is_rejected_and_not_written(self):
        with self.assertRaises(ValueError):
            set_setting(self.conn, "ui_language", "en")

        self.assertEqual(get_setting(self.conn, "ui_language"), "ru")
        self.assertEqual(self._row_count("ui_language"), 0)

    def test_non_string_value_is_rejected(self):
        with self.assertRaises(ValueError):
            set_setting(self.conn, "default_currency", None)
        with self.assertRaises(ValueError):
            set_setting(self.conn, "default_currency", 980)

        self.assertEqual(get_setting(self.conn, "default_currency"), "UAH")

    def test_settings_table_created_by_default_migrations(self):
        conn = sqlite3.connect(self.path)
        try:
            names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            conn.close()

        self.assertIn("settings", names)


if __name__ == "__main__":
    unittest.main()
