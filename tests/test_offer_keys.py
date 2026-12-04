import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import MIGRATIONS, connect, init_db


def _columns(path):
    conn = sqlite3.connect(path)
    try:
        return {row[1] for row in conn.execute("PRAGMA table_info(offers)")}
    finally:
        conn.close()


class OfferKeysMigrationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "app.db"

    def tearDown(self):
        self._tmp.cleanup()

    def _insert_legacy(self, size_raw, brand, model, size_normalized=None):
        conn = connect(self.path)
        try:
            import_id = conn.execute(
                "INSERT INTO imports (kind, source_name, created_at) VALUES ('manual', 'Supplier A', 'now')"
            ).lastrowid
            return conn.execute(
                "INSERT INTO offers (import_id, source_row_number, source_name, brand, model, size_raw, "
                "size_normalized, condition, price_minor, currency, quantity, raw_json, created_at) "
                "VALUES (?, 1, 'Supplier A', ?, ?, ?, ?, 'new', 125000, 'UAH', 2, ?, 'now')",
                (import_id, brand, model, size_raw, size_normalized or size_raw, '{"size": "' + size_raw + '"}'),
            ).lastrowid
        finally:
            conn.close()

    def _query(self, sql, params=()):
        conn = sqlite3.connect(self.path)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def _rows(self):
        return self._query("SELECT * FROM offers ORDER BY id")

    def _legacy_database(self):
        init_db(self.path, MIGRATIONS[:2])

    def test_fresh_database_has_key_columns(self):
        init_db(self.path)

        columns = _columns(self.path)
        self.assertTrue({"size_key", "width_mm", "aspect", "rim", "size_suffix", "load_index",
                         "speed_index", "brand_raw", "brand_key", "model_raw", "model_key"} <= columns)

    def test_migration_three_on_existing_database_creates_backup_first(self):
        self._legacy_database()
        self._insert_legacy("385/65 R22.5", "Michelin", "X Multi")

        self.assertEqual(init_db(self.path), [3, 4, 5])

        backups = list((self.dir / "backups").glob("app.pre-migration-*.db"))
        self.assertEqual(len(backups), 1)
        self.assertNotIn("size_key", _columns(backups[0]))

    def test_legacy_row_is_backfilled_with_keys(self):
        self._legacy_database()
        self._insert_legacy("385/65 R22.5", "MICHELIN", "X-Multi")

        init_db(self.path)

        conn = connect(self.path)
        try:
            row = conn.execute(
                "SELECT size_key, width_mm, aspect, rim, brand_raw, brand_key, model_raw, model_key "
                "FROM offers"
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(row, ("385/65 R22.5", 385, 65, 22.5, "MICHELIN", "michelin", "X-Multi", "xmulti"))

    def test_backfill_keeps_original_values(self):
        self._legacy_database()
        offer_id = self._insert_legacy("385/65 R22.5", "MICHELIN", "X-Multi")
        sql = "SELECT brand, model, size_raw, size_normalized, raw_json FROM offers WHERE id = ?"
        before = self._query(sql, (offer_id,))

        init_db(self.path)

        self.assertEqual(before, self._query(sql, (offer_id,)))

    def test_legacy_suffix_row_gets_suffix_in_key(self):
        self._legacy_database()
        self._insert_legacy("385/65 R22.5 LT", "Michelin", "X Multi")

        init_db(self.path)

        conn = sqlite3.connect(self.path)
        try:
            key, suffix = conn.execute("SELECT size_key, size_suffix FROM offers").fetchone()
        finally:
            conn.close()
        self.assertEqual(key, "385/65 R22.5 LT")
        self.assertEqual(suffix, "LT")

    def test_unparseable_legacy_row_stays_null_and_does_not_fail(self):
        self._legacy_database()
        self._insert_legacy("garbage", "Michelin", "X Multi", size_normalized="garbage")

        init_db(self.path)

        conn = sqlite3.connect(self.path)
        try:
            key = conn.execute("SELECT size_key FROM offers").fetchone()[0]
        finally:
            conn.close()
        self.assertIsNone(key)

    def test_repeated_init_does_not_change_data(self):
        self._legacy_database()
        self._insert_legacy("385/65 R22.5", "Michelin", "X Multi")
        self._insert_legacy("garbage", "Michelin", "X Multi", size_normalized="garbage")
        init_db(self.path)
        before = self._rows()
        backups_before = len(list((self.dir / "backups").glob("*.db")))

        self.assertEqual(init_db(self.path), [])

        self.assertEqual(before, self._rows())
        self.assertEqual(len(list((self.dir / "backups").glob("*.db"))), backups_before)


if __name__ == "__main__":
    unittest.main()
