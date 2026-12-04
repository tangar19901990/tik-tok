import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import connect, init_db

V1 = (1, "create_tires", ("CREATE TABLE tires (id INTEGER PRIMARY KEY)",))
V2 = (
    2,
    "create_offers",
    ("CREATE TABLE offers (id INTEGER PRIMARY KEY, tire_id INTEGER REFERENCES tires(id))",),
)
BROKEN = (
    3,
    "broken",
    ("CREATE TABLE half_done (id INTEGER)", "INSERT INTO missing_table VALUES (1)"),
)


class InitDbTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "app.db"

    def tearDown(self):
        self._tmp.cleanup()

    def _query(self, db_path, sql):
        conn = sqlite3.connect(db_path)
        try:
            return conn.execute(sql).fetchall()
        finally:
            conn.close()

    def _tables(self, db_path=None):
        rows = self._query(
            db_path or self.path, "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
        return {row[0] for row in rows}

    def _versions(self, db_path=None):
        rows = self._query(
            db_path or self.path, "SELECT version FROM schema_migrations ORDER BY version"
        )
        return [row[0] for row in rows]

    def test_fresh_database_creates_bookkeeping_and_applies_all_in_order(self):
        applied = init_db(self.path, (V2, V1))

        self.assertEqual(applied, [1, 2])
        self.assertTrue({"schema_migrations", "tires", "offers"} <= self._tables())
        self.assertEqual(self._versions(), [1, 2])

    def test_rerun_does_not_reapply_migrations(self):
        init_db(self.path, (V1, V2))

        self.assertEqual(init_db(self.path, (V1, V2)), [])
        self.assertEqual(self._versions(), [1, 2])

    def test_only_new_migration_is_applied_on_existing_database(self):
        init_db(self.path, (V1,))

        self.assertEqual(init_db(self.path, (V1, V2)), [2])
        self.assertEqual(self._versions(), [1, 2])

    def test_failed_migration_rolls_back_its_own_changes_only(self):
        with self.assertRaises(sqlite3.OperationalError):
            init_db(self.path, (V1, BROKEN))

        self.assertEqual(self._versions(), [1])
        self.assertNotIn("half_done", self._tables())

    def test_failed_migration_is_retried_after_fix(self):
        with self.assertRaises(sqlite3.OperationalError):
            init_db(self.path, (V1, BROKEN))

        fixed = (3, "broken", ("CREATE TABLE half_done (id INTEGER)",))
        self.assertEqual(init_db(self.path, (V1, fixed)), [3])
        self.assertEqual(self._versions(), [1, 3])

    def test_foreign_keys_enabled_on_every_connection(self):
        for _ in range(2):
            conn = connect(self.path)
            try:
                self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            finally:
                conn.close()

    def test_foreign_key_is_enforced_after_init(self):
        init_db(self.path, (V1, V2))
        conn = connect(self.path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO offers (tire_id) VALUES (999)")
        finally:
            conn.close()

    def test_fresh_database_creates_no_backup(self):
        init_db(self.path, (V1, V2))

        self.assertFalse((self.dir / "backups").exists())

    def test_backup_taken_before_schema_change_on_existing_database(self):
        init_db(self.path, (V1,))

        init_db(self.path, (V1, V2))

        backups = list((self.dir / "backups").glob("app.pre-migration-*.db"))
        self.assertEqual(len(backups), 1)
        self.assertNotIn("offers", self._tables(backups[0]))
        self.assertEqual(self._versions(backups[0]), [1])

    def test_no_backup_when_nothing_is_pending(self):
        init_db(self.path, (V1,))

        init_db(self.path, (V1,))

        self.assertFalse((self.dir / "backups").exists())


if __name__ == "__main__":
    unittest.main()
