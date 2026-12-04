import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import imports
from app.db import connect, init_db
from app.imports import (
    ImportRejected,
    commit_csv_import,
    preview_csv_import,
)
from app.offers import find_offers

HEADER = "розмір;ціна;валюта;кількість;стан;бренд;модель;listing_id;посилання"
ROW_OK = "385/65 R22.5;1250,50;грн;4;нова;Michelin;X Multi;L-1;https://example.com/1"
ROW_BAD_PRICE = "385 65 22.5;abc;грн;4;нова;Michelin;X Multi;L-2;"
ROW_USED = "315/80 R22.5;1400;грн;2;б/у;Bridgestone;R-Drive;L-3;"


def _content(*rows, header=HEADER):
    return "\n".join([header, *rows]) + "\n"


class ImportTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.db_path = self.dir / "app.db"
        init_db(self.db_path)
        self.conn = connect(self.db_path)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def _write(self, name, text, encoding="utf-8"):
        path = self.dir / name
        path.write_bytes(text.encode(encoding))
        return path

    def _count(self, table):
        return self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def _commit(self, path, source_name="Supplier A", **kwargs):
        preview = preview_csv_import(self.conn, path, source_name, **kwargs)
        return commit_csv_import(
            self.conn, path, source_name, expected_checksum=preview["checksum"], **kwargs
        )


class PreviewTests(ImportTestCase):
    def test_preview_writes_nothing(self):
        path = self._write("list.csv", _content(ROW_OK, ROW_BAD_PRICE, ROW_USED))

        report = preview_csv_import(self.conn, path, "Supplier A")

        self.assertFalse(report["committed"])
        self.assertIsNone(report["import_id"])
        self.assertEqual(report["summary"]["rows_imported"], 2)
        self.assertEqual(report["summary"]["rows_error"], 1)
        self.assertEqual(self._count("offers"), 0)
        self.assertEqual(self._count("imports"), 0)

    def test_commit_imports_valid_rows_and_reports_invalid_ones(self):
        path = self._write("list.csv", _content(ROW_OK, ROW_BAD_PRICE, ROW_USED))

        report = self._commit(path)

        self.assertTrue(report["committed"])
        self.assertEqual(self._count("offers"), 2)
        error_row = next(row for row in report["rows"] if row["status"] == "error")
        self.assertEqual(error_row["row"], 3)
        self.assertIn("price", {error["field"] for error in error_row["errors"]})

    def test_report_is_stored_on_import_row(self):
        path = self._write("list.csv", _content(ROW_OK, ROW_BAD_PRICE))

        report = self._commit(path)

        stored = self.conn.execute("SELECT report_json, rows_error FROM imports WHERE id = ?", (report["import_id"],)).fetchone()
        self.assertEqual(stored[1], 1)
        self.assertEqual(json.loads(stored[0])["summary"]["rows_error"], 1)

    def test_commit_without_checksum_is_refused_by_signature(self):
        path = self._write("list.csv", _content(ROW_OK))

        with self.assertRaises(TypeError):
            commit_csv_import(self.conn, path, "Supplier A")

    def test_changed_file_after_preview_is_refused(self):
        path = self._write("list.csv", _content(ROW_OK))
        preview = preview_csv_import(self.conn, path, "Supplier A")
        path.write_bytes(_content(ROW_USED).encode("utf-8"))

        with self.assertRaises(ImportRejected):
            commit_csv_import(self.conn, path, "Supplier A", expected_checksum=preview["checksum"])

        self.assertEqual(self._count("offers"), 0)


class FormatTests(ImportTestCase):
    def test_comma_delimiter_is_detected(self):
        text = "size,price,currency,quantity,condition,brand,model\n385/65 R22.5,1250,UAH,2,new,Michelin,X Multi\n"
        path = self._write("comma.csv", text)

        report = preview_csv_import(self.conn, path, "Supplier A")

        self.assertEqual(report["delimiter"], ",")
        self.assertEqual(report["summary"]["rows_imported"], 1)

    def test_cp1251_requires_explicit_encoding(self):
        path = self._write("win.csv", _content(ROW_OK), encoding="cp1251")

        with self.assertRaises(ImportRejected):
            preview_csv_import(self.conn, path, "Supplier A")

        report = preview_csv_import(self.conn, path, "Supplier A", encoding="cp1251")
        self.assertEqual(report["encoding"], "cp1251")
        self.assertEqual(report["summary"]["rows_imported"], 1)

    def test_russian_and_english_headers_are_mapped(self):
        header = "Размер;Цена;Валюта;Количество;Состояние;Бренд;Модель"
        row = "385/65 R22.5;1250;грн;2;новая;Michelin;X Multi"
        path = self._write("ru.csv", _content(row, header=header))

        report = preview_csv_import(self.conn, path, "Supplier A")

        self.assertEqual(report["summary"]["rows_imported"], 1)
        self.assertEqual(report["mapping"]["size"], "Размер")

    def test_unknown_columns_are_listed_as_ignored(self):
        header = HEADER + ";Комментарий"
        path = self._write("extra.csv", _content(ROW_OK + ";без коментаря", header=header))

        report = preview_csv_import(self.conn, path, "Supplier A")

        self.assertEqual(report["ignored_columns"], ["Комментарий"])

    def test_missing_required_column_is_rejected(self):
        header = "розмір;валюта;кількість;стан;бренд;модель"
        path = self._write("nopr.csv", _content("385/65 R22.5;грн;2;нова;Michelin;X", header=header))

        with self.assertRaises(ImportRejected) as ctx:
            preview_csv_import(self.conn, path, "Supplier A")

        self.assertIn("price", str(ctx.exception))

    def test_invalid_utf8_is_rejected_with_hint(self):
        path = self.dir / "bad.csv"
        path.write_bytes(b"\xff\xfe\x00bad")

        with self.assertRaises(ImportRejected):
            preview_csv_import(self.conn, path, "Supplier A")

    def test_empty_and_header_only_files_are_rejected(self):
        empty = self._write("empty.csv", "")
        header_only = self._write("header.csv", HEADER + "\n")

        with self.assertRaises(ImportRejected):
            preview_csv_import(self.conn, empty, "Supplier A")
        with self.assertRaises(ImportRejected):
            preview_csv_import(self.conn, header_only, "Supplier A")

    def test_non_csv_extension_is_rejected(self):
        path = self._write("list.txt", _content(ROW_OK))

        with self.assertRaises(ImportRejected):
            preview_csv_import(self.conn, path, "Supplier A")

    def test_source_name_is_required(self):
        path = self._write("list.csv", _content(ROW_OK))

        with self.assertRaises(ImportRejected):
            preview_csv_import(self.conn, path, "   ")


class LimitTests(ImportTestCase):
    def test_file_size_limit_is_enforced(self):
        path = self._write("big.csv", _content(ROW_OK))

        with mock.patch.object(imports, "MAX_FILE_BYTES", 10):
            with self.assertRaises(ImportRejected):
                preview_csv_import(self.conn, path, "Supplier A")

    def test_row_limit_is_enforced(self):
        path = self._write("many.csv", _content(ROW_OK, ROW_USED))

        with mock.patch.object(imports, "MAX_DATA_ROWS", 1):
            with self.assertRaises(ImportRejected):
                preview_csv_import(self.conn, path, "Supplier A")


class CommitTests(ImportTestCase):
    def test_pre_import_backup_is_created_for_existing_database(self):
        path = self._write("list.csv", _content(ROW_OK))

        self._commit(path)

        backups = list((self.dir / "backups").glob("app.pre-import-*.db"))
        self.assertEqual(len(backups), 1)

    def test_exact_duplicate_within_file_is_reported_not_inserted(self):
        path = self._write(
            "dup.csv",
            _content(ROW_OK, ROW_OK.replace("1250,50", "1300")),
        )

        report = self._commit(path)

        self.assertEqual(self._count("offers"), 1)
        duplicate = next(row for row in report["rows"] if row["status"] == "duplicate")
        self.assertEqual(duplicate["row"], 3)
        self.assertTrue(duplicate["price_changed"])

    def test_exact_duplicate_of_earlier_import_is_not_inserted(self):
        first = self._write("first.csv", _content(ROW_OK))
        second = self._write("second.csv", _content(ROW_OK))
        self._commit(first)

        report = self._commit(second)

        self.assertEqual(report["summary"]["rows_duplicate"], 1)
        self.assertEqual(self._count("offers"), 1)

    def test_possible_duplicate_across_suppliers_is_inserted_and_flagged(self):
        first = self._write("a.csv", _content(ROW_OK))
        other = self._write("b.csv", _content(ROW_OK.replace("L-1", "B-7").replace("https://example.com/1", "")))
        self._commit(first, source_name="Supplier A")

        report = self._commit(other, source_name="Supplier B")

        self.assertEqual(report["summary"]["rows_possible_duplicate"], 1)
        self.assertEqual(self._count("offers"), 2)
        status = self.conn.execute(
            "SELECT duplicate_status FROM offers WHERE source_name = 'Supplier B'"
        ).fetchone()[0]
        self.assertEqual(status, "possible")

    def test_every_imported_offer_keeps_provenance(self):
        path = self._write("list.csv", _content(ROW_OK, ROW_USED))

        report = self._commit(path)

        rows = self.conn.execute(
            "SELECT import_id, source_row_number, source_name, raw_json FROM offers ORDER BY id"
        ).fetchall()
        self.assertEqual(len(rows), 2)
        for import_id, row_number, source_name, raw_json in rows:
            self.assertEqual(import_id, report["import_id"])
            self.assertIn(row_number, (2, 3))
            self.assertEqual(source_name, "Supplier A")
            self.assertIn("розмір", json.loads(raw_json))

    def test_formula_like_value_is_stored_verbatim(self):
        formula = '=HYPERLINK("http://evil.example","x")'
        header = "розмір;ціна;валюта;кількість;стан;бренд;модель;назва"
        row = f"385/65 R22.5;1250;грн;2;нова;Michelin;X Multi;{formula}"
        path = self._write("formula.csv", _content(row, header=header))

        self._commit(path)

        title, raw_json = self.conn.execute("SELECT title_raw, raw_json FROM offers").fetchone()
        self.assertEqual(title, formula)
        self.assertIn(formula.replace('"', '\\"'), raw_json)

    def test_imported_new_and_used_are_searchable_separately(self):
        path = self._write("mixed.csv", _content(ROW_OK, ROW_USED))
        self._commit(path)

        self.assertEqual([o["condition"] for o in find_offers(self.conn, condition="new")], ["new"])
        self.assertEqual([o["condition"] for o in find_offers(self.conn, condition="used")], ["used_uninspected"])


if __name__ == "__main__":
    unittest.main()
