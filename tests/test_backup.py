import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import backup_db, init_db


class BackupDbTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "app.db"
        init_db(self.path, ((1, "create_tires", ("CREATE TABLE tires (id INTEGER PRIMARY KEY, size TEXT)",)),))
        self._insert("385/65 R22.5")

    def tearDown(self):
        self._tmp.cleanup()

    def _insert(self, size):
        conn = sqlite3.connect(self.path)
        try:
            conn.execute("INSERT INTO tires (size) VALUES (?)", (size,))
            conn.commit()
        finally:
            conn.close()

    def _sizes(self, db_path):
        conn = sqlite3.connect(db_path)
        try:
            return [row[0] for row in conn.execute("SELECT size FROM tires ORDER BY id")]
        finally:
            conn.close()

    def test_backup_contains_same_data_and_passes_integrity(self):
        target = backup_db(self.path)

        self.assertTrue(target.is_file())
        self.assertEqual(self._sizes(target), ["385/65 R22.5"])

    def test_default_location_is_backups_folder_next_to_database(self):
        target = backup_db(self.path)

        self.assertEqual(target.parent, self.dir / "backups")
        self.assertTrue(target.name.startswith("app.manual-"))
        self.assertTrue(target.name.endswith(".db"))

    def test_custom_backup_dir_is_used(self):
        custom = self.dir / "elsewhere"

        target = backup_db(self.path, backup_dir=custom)

        self.assertEqual(target.parent, custom)
        self.assertTrue(target.is_file())

    def test_backup_is_independent_of_later_changes(self):
        target = backup_db(self.path)

        self._insert("315/80 R22.5")

        self.assertEqual(self._sizes(target), ["385/65 R22.5"])
        self.assertEqual(len(self._sizes(self.path)), 2)

    def test_consecutive_backups_get_distinct_files(self):
        first = backup_db(self.path)
        second = backup_db(self.path)

        self.assertNotEqual(first, second)

    def test_missing_database_raises_and_creates_nothing(self):
        missing = self.dir / "nope.db"

        with self.assertRaises(FileNotFoundError):
            backup_db(missing)

        self.assertFalse((self.dir / "backups").exists())


if __name__ == "__main__":
    unittest.main()
