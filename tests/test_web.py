import http.client
import re
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode

from app import web
from app.db import connect
from app.i18n import LANGUAGES, load_catalog
from app.offer_validation import CONDITIONS, PRICE_PER_VALUES
from app.offers import add_manual_offer
from app.settings import set_setting
from app.web import (
    MAX_FILE_BYTES,
    check_host,
    check_origin,
    make_server,
    money_text,
    parse_multipart,
    prepare_database,
)

CSV_HEADER = "size;price;currency;quantity;condition;brand;model;listing_id;url"
CSV_TWO_ROWS = (
    CSV_HEADER + "\n"
    "385/65 R22.5;1250,50;UAH;4;new;Michelin;X Multi;L-1;https://example.com/1\n"
    "385/65 R22.5;1300;UAH;2;new;Michelin;X Multi;L-2;https://example.com/2\n"
)


def _multipart(fields, filename, content, boundary="testboundary"):
    chunks = []
    for name, value in fields.items():
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )
    chunks.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: text/csv\r\n\r\n".encode("utf-8")
    )
    chunks.append(content)
    chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db = self.root / "data" / "test.db"
        self.server = make_server(self.db, port=0)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self._tmp.cleanup()

    def call(self, method, path, *, form=None, raw=None, headers=None, origin=True):
        request_headers = {"Host": f"127.0.0.1:{self.port}"}
        body = None
        if method == "POST" and origin:
            request_headers["Origin"] = f"http://127.0.0.1:{self.port}"
        if form is not None:
            body = urlencode(form).encode("utf-8")
            request_headers["Content-Type"] = "application/x-www-form-urlencoded"
        if raw is not None:
            body, content_type = raw
            request_headers["Content-Type"] = content_type
        request_headers.update(headers or {})
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            text = response.read().decode("utf-8", "replace")
            return response.status, text, response
        finally:
            connection.close()

    def seed(self, **overrides):
        data = {
            "source_name": "Source A",
            "size": "385/65 R22.5",
            "price": "1250",
            "currency": "UAH",
            "quantity": "1",
            "condition": "new",
            "brand": "Michelin",
            "model": "X Multi",
            "listing_id": "S-1",
            "url": "https://example.com/s",
            "price_is_per": "unit",
        }
        data.update(overrides)
        conn = connect(self.db)
        try:
            return add_manual_offer(conn, data)
        finally:
            conn.close()

    def count_offers(self):
        conn = connect(self.db)
        try:
            return conn.execute("SELECT COUNT(*) FROM offers").fetchone()[0]
        finally:
            conn.close()


class PageAndSecurityTests(ServerTestCase):
    def test_home_page_opens_with_app_name_and_zero_counts(self):
        status, body, _ = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("GT TIRES HUNTER", body)
        self.assertIn("Всего предложений", body)
        self.assertIn("не подключено", body)

    def test_security_headers_are_sent(self):
        _, _, response = self.call("GET", "/")
        self.assertIn("default-src 'self'", response.getheader("Content-Security-Policy"))
        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.getheader("Referrer-Policy"), "same-origin")

    def test_server_binds_to_loopback_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_unknown_page_returns_404(self):
        status, _, _ = self.call("GET", "/no-such-page")
        self.assertEqual(status, 404)

    def test_path_traversal_through_static_is_not_served(self):
        for path in ("/static/../../app/db.py", "/static/%2e%2e/app.py", "/static/../web.py"):
            status, body, _ = self.call("GET", path)
            self.assertEqual(status, 404, path)
            self.assertNotIn("sqlite3", body)

    def test_static_files_from_whitelist_are_served(self):
        status, body, response = self.call("GET", "/static/app.css")
        self.assertEqual(status, 200)
        self.assertIn("text/css", response.getheader("Content-Type"))
        self.assertIn(".table-wrap", body)

    def test_wrong_method_returns_405(self):
        status, _, _ = self.call("POST", "/catalog", form={"x": "1"})
        self.assertEqual(status, 405)

    def test_foreign_host_header_is_rejected(self):
        status, _, _ = self.call("GET", "/", headers={"Host": "evil.example"})
        self.assertEqual(status, 403)

    def test_post_without_origin_is_rejected(self):
        status, _, _ = self.call("POST", "/offers/new", form={"source_name": "A"}, origin=False)
        self.assertEqual(status, 403)

    def test_post_with_foreign_origin_is_rejected(self):
        status, _, _ = self.call(
            "POST", "/offers/new", form={"source_name": "A"}, headers={"Origin": "http://evil.example"}
        )
        self.assertEqual(status, 403)

    def test_post_with_null_origin_is_rejected(self):
        status, _, _ = self.call(
            "POST", "/offers/new", form={"source_name": "A"}, headers={"Origin": "null"}
        )
        self.assertEqual(status, 403)

    def test_post_with_same_origin_is_accepted(self):
        status, _, _ = self.call("POST", "/offers/new", form={
            "source_name": "Origin Ok",
            "size": "385/65 R22.5",
            "price": "1250",
            "currency": "UAH",
            "quantity": "1",
            "condition": "new",
            "brand": "Michelin",
            "model": "X Multi",
            "listing_id": "O-1",
            "url": "https://example.com/o-1",
            "price_is_per": "unit",
        }, headers={"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(status, 200)
        self.assertEqual(self.count_offers(), 1)

    def test_oversized_form_is_rejected_before_reading(self):
        status, _, _ = self.call("POST", "/offers/new", headers={"Content-Length": "70000"})
        self.assertEqual(status, 413)

    def test_user_text_is_escaped_in_catalog(self):
        self.seed(source_name="<script>alert(1)</script>", listing_id="E-1")
        status, body, _ = self.call("GET", "/catalog")
        self.assertEqual(status, 200)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", body)
        self.assertNotIn("<script>alert", body)

    def test_settings_page_renders_for_both_languages(self):
        for lang in LANGUAGES:
            conn = connect(self.db)
            try:
                set_setting(conn, "ui_language", lang)
            finally:
                conn.close()
            status, _, _ = self.call("GET", "/settings")
            self.assertEqual(status, 200)


class ManualEntryTests(ServerTestCase):
    def test_valid_offer_is_saved_and_shown_in_catalog(self):
        status, body, _ = self.call("POST", "/offers/new", form={
            "source_name": "Supplier X",
            "size": "385/65 R22.5",
            "price": "1250.50",
            "currency": "UAH",
            "quantity": "4",
            "condition": "new",
            "brand": "Michelin",
            "model": "X Multi",
            "listing_id": "M-1",
            "url": "https://example.com/m-1",
            "price_is_per": "unit",
        })
        self.assertEqual(status, 200)
        self.assertIn("Предложение сохранено. ID:", body)
        self.assertEqual(self.count_offers(), 1)
        _, catalog, _ = self.call("GET", "/catalog")
        self.assertIn("1250.50", catalog)
        self.assertIn("Supplier X", catalog)
        self.assertIn('href="https://example.com/m-1"', catalog)

    def test_missing_price_shows_field_error_and_keeps_values(self):
        status, body, _ = self.call("POST", "/offers/new", form={
            "source_name": "Keep Me",
            "size": "385/65 R22.5",
            "currency": "UAH",
            "quantity": "1",
            "condition": "new",
            "brand": "Michelin",
            "model": "X Multi",
        })
        self.assertEqual(status, 200)
        self.assertIn("обов&#x27;язкове поле", body)
        self.assertIn('value="Keep Me"', body)
        self.assertEqual(self.count_offers(), 0)

    def test_duplicate_is_reported_and_not_inserted(self):
        self.seed()
        status, body, _ = self.call("POST", "/offers/new", form={
            "source_name": "Source A",
            "size": "385/65 R22.5",
            "price": "1250",
            "currency": "UAH",
            "quantity": "1",
            "condition": "new",
            "brand": "Michelin",
            "model": "X Multi",
            "listing_id": "S-1",
            "url": "https://example.com/s",
            "price_is_per": "unit",
        })
        self.assertEqual(status, 200)
        self.assertIn("Такая строка уже есть в базе", body)
        self.assertEqual(self.count_offers(), 1)

    def test_bad_url_is_rejected_with_message(self):
        status, body, _ = self.call("POST", "/offers/new", form={
            "source_name": "A", "size": "385/65 R22.5", "price": "10", "currency": "UAH",
            "quantity": "1", "condition": "new", "brand": "B", "model": "M", "url": "javascript:alert(1)",
        })
        self.assertEqual(status, 200)
        self.assertIn("http://", body)
        self.assertEqual(self.count_offers(), 0)


class SearchTests(ServerTestCase):
    def setUp(self):
        super().setUp()
        self.seed(price="1000", listing_id="A", model="M1")
        self.seed(price="800", condition="used_inspected", listing_id="B", model="M2")
        self.seed(price="2000", size="315/80 R22.5", listing_id="C", model="M3")

    def test_search_by_size_and_condition(self):
        status, body, _ = self.call("GET", "/search?size=385/65+R22.5&condition=new")
        self.assertEqual(status, 200)
        self.assertIn("1000.00", body)
        self.assertNotIn("800.00", body)
        self.assertNotIn("2000.00", body)

    def test_invalid_price_shows_errors_without_server_error(self):
        status, body, _ = self.call("GET", "/search?price_min=abc")
        self.assertEqual(status, 200)
        self.assertIn("Исправьте параметры поиска", body)

    def test_sort_by_price_descending(self):
        status, body, _ = self.call("GET", "/search?sort=price_desc")
        self.assertEqual(status, 200)
        self.assertLess(body.index("2000.00"), body.index("1000.00"))

    def test_invalid_page_shows_error(self):
        status, body, _ = self.call("GET", "/search?page=0")
        self.assertEqual(status, 200)
        self.assertIn("Исправьте параметры поиска", body)

    def test_invalid_catalog_page_shows_error(self):
        status, body, _ = self.call("GET", "/catalog?page=abc")
        self.assertEqual(status, 200)
        self.assertIn("Проверьте поля формы", body)


class CsvImportTests(ServerTestCase):
    def _preview(self, content, filename="offers.csv", source="Supplier CSV"):
        raw = _multipart({"source_name": source, "encoding": "utf-8-sig"}, filename, content)
        return self.call("POST", "/import/preview", raw=raw)

    def test_preview_then_commit_with_checksum(self):
        status, body, _ = self._preview(CSV_TWO_ROWS.encode("utf-8"))
        self.assertEqual(status, 200)
        token = re.search(r'name="token" value="([0-9a-f]{32})"', body).group(1)
        checksum = re.search(r'name="checksum" value="([0-9a-f]{64})"', body).group(1)
        self.assertEqual(self.count_offers(), 0)
        self.assertTrue((self.root / "data" / "uploads" / f"{token}.csv").is_file())

        status, body, _ = self.call("POST", "/import/commit", form={
            "token": token, "checksum": checksum, "source_name": "Supplier CSV", "encoding": "utf-8-sig",
        })
        self.assertEqual(status, 200)
        self.assertIn("Импорт завершён", body)
        self.assertEqual(self.count_offers(), 2)
        self.assertFalse((self.root / "data" / "uploads" / f"{token}.csv").exists())

    def test_commit_with_wrong_checksum_writes_nothing(self):
        _, body, _ = self._preview(CSV_TWO_ROWS.encode("utf-8"))
        token = re.search(r'name="token" value="([0-9a-f]{32})"', body).group(1)
        status, body, _ = self.call("POST", "/import/commit", form={
            "token": token, "checksum": "0" * 64, "source_name": "Supplier CSV", "encoding": "utf-8-sig",
        })
        self.assertEqual(status, 200)
        self.assertIn("файл змінився", body)
        self.assertEqual(self.count_offers(), 0)

    def test_commit_with_path_like_token_is_refused(self):
        status, _, _ = self.call("POST", "/import/commit", form={
            "token": "../x", "checksum": "0" * 64, "source_name": "S", "encoding": "utf-8-sig",
        })
        self.assertEqual(status, 400)

    def test_commit_with_unknown_token_reports_missing_file(self):
        status, body, _ = self.call("POST", "/import/commit", form={
            "token": "a" * 32, "checksum": "0" * 64, "source_name": "S", "encoding": "utf-8-sig",
        })
        self.assertEqual(status, 404)
        self.assertIn("Файл проверки не найден", body)

    def test_non_csv_file_is_refused(self):
        status, body, _ = self._preview(b"x", filename="offers.xlsx")
        self.assertEqual(status, 200)
        self.assertIn("Ожидается файл .csv", body)

    def test_file_over_five_megabytes_is_refused(self):
        status, body, _ = self._preview(b"a" * (MAX_FILE_BYTES + 1))
        self.assertEqual(status, 200)
        self.assertIn("Файл больше 5 МБ", body)
        self.assertEqual(list((self.root / "data" / "uploads").iterdir()), [])

    def test_csv_without_data_rows_is_refused(self):
        status, body, _ = self._preview(CSV_HEADER.encode("utf-8") + b"\n")
        self.assertEqual(status, 200)
        self.assertIn("не містить рядків даних", body)


class MarketTests(ServerTestCase):
    def _seed_prices(self, prices):
        for index, price in enumerate(prices):
            self.seed(price=str(price), model=f"Model {index}", listing_id=f"P-{index}", source_name="Source A")

    def test_normal_sample_shows_median_and_quartiles(self):
        self._seed_prices([1200, 1350, 1500, 1650, 1800])
        status, body, _ = self.call("GET", "/market?size=385/65+R22.5&condition=new&currency=UAH")
        self.assertEqual(status, 200)
        self.assertIn("1500.00", body)
        self.assertIn("1350.00", body)
        self.assertIn("1650.00", body)
        self.assertNotIn("Недостаточно данных", body)

    def test_four_offer_quartiles_match_hand_calculation(self):
        self._seed_prices([1000, 1200, 1500, 2000])
        _, body, _ = self.call("GET", "/market?size=385/65+R22.5&condition=new&currency=UAH")
        self.assertIn("1150.00", body)
        self.assertIn("1350.00", body)
        self.assertIn("1625.00", body)

    def test_small_sample_is_marked_insufficient_without_median(self):
        self._seed_prices([1000, 2000])
        status, body, _ = self.call("GET", "/market?size=385/65+R22.5&condition=new&currency=UAH")
        self.assertEqual(status, 200)
        self.assertIn("Недостаточно данных: медиана не рассчитывается", body)
        self.assertNotIn("1500.00", body)

    def test_set_price_offer_is_excluded_with_reason(self):
        self._seed_prices([1000, 1200, 1400])
        self.seed(price="5000", model="Set", listing_id="SET-1", price_is_per="set")
        _, body, _ = self.call("GET", "/market?size=385/65+R22.5&condition=new&currency=UAH")
        self.assertIn("цена за комплект", body)

    def test_invalid_size_shows_error(self):
        status, body, _ = self.call("GET", "/market?size=not-a-size&condition=new&currency=UAH")
        self.assertEqual(status, 200)
        self.assertIn('class="notice error"', body)
        self.assertNotIn("Недостаточно данных", body)


class SettingsAndBackupTests(ServerTestCase):
    def test_language_switch_keeps_data(self):
        self.seed()
        status, body, _ = self.call("POST", "/settings", form={"ui_language": "uk", "default_currency": "USD"})
        self.assertEqual(status, 200)
        self.assertIn("Налаштування збережено", body)
        _, page, _ = self.call("GET", "/settings")
        self.assertIn("Резервна копія", page)
        self.assertEqual(self.count_offers(), 1)

    def test_invalid_language_is_rejected_and_not_saved(self):
        self.call("POST", "/settings", form={"ui_language": "uk", "default_currency": "UAH"})
        status, body, _ = self.call("POST", "/settings", form={"ui_language": "en", "default_currency": "UAH"})
        self.assertEqual(status, 400)
        self.assertIn("Мова інтерфейсу: en", body)
        _, page, _ = self.call("GET", "/settings")
        self.assertIn("Резервна копія", page)

    def test_backup_creates_file_in_backups_folder(self):
        self.seed()
        status, body, _ = self.call("POST", "/backup")
        self.assertEqual(status, 200)
        self.assertIn("Резервная копия создана:", body)
        backups = list((self.root / "data" / "backups").glob("*.db"))
        self.assertEqual(len(backups), 1)


class PrepareDatabaseTests(unittest.TestCase):
    def test_new_database_is_created_with_all_migrations(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fresh" / "app.db"
            info = prepare_database(path)
            self.assertTrue(info["created"])
            self.assertTrue(path.is_file())
            self.assertEqual(info["applied_migrations"], [1, 2, 3, 4, 5])

    def test_existing_database_keeps_data_on_second_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "app.db"
            prepare_database(path)
            conn = connect(path)
            try:
                add_manual_offer(conn, {
                    "source_name": "A", "size": "385/65 R22.5", "price": "100", "currency": "UAH",
                    "quantity": "1", "condition": "new", "brand": "B", "model": "M",
                })
            finally:
                conn.close()
            info = prepare_database(path)
            self.assertFalse(info["created"])
            self.assertEqual(info["applied_migrations"], [])
            conn = connect(path)
            try:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM offers").fetchone()[0], 1)
            finally:
                conn.close()


class HelperTests(unittest.TestCase):
    def test_money_text_formats_minor_units(self):
        self.assertEqual(money_text(125050), "1250.50")
        self.assertEqual(money_text(0), "0.00")
        self.assertEqual(money_text(1), "0.01")
        self.assertEqual(money_text(None), "—")

    def test_check_host_accepts_only_loopback_names(self):
        self.assertTrue(check_host("127.0.0.1:8765", 8765))
        self.assertTrue(check_host("localhost:8765", 8765))
        self.assertFalse(check_host("127.0.0.1:9999", 8765))
        self.assertFalse(check_host("evil.example:8765", 8765))
        self.assertFalse(check_host(None, 8765))

    def test_check_origin_accepts_only_loopback_origin(self):
        self.assertTrue(check_origin({"Origin": "http://127.0.0.1:8765"}, 8765))
        self.assertTrue(check_origin({"Referer": "http://localhost:8765/offers/new"}, 8765))
        self.assertFalse(check_origin({"Origin": "http://evil.example"}, 8765))
        self.assertFalse(check_origin({"Origin": "null"}, 8765))
        self.assertFalse(check_origin({}, 8765))

    def test_parse_multipart_extracts_fields_and_file(self):
        raw, content_type = _multipart({"source_name": "S"}, "a.csv", b"size;price\n1;2\n")
        parts = parse_multipart(raw, content_type)
        self.assertEqual(parts["source_name"].data, b"S")
        self.assertEqual(parts["file"].filename, "a.csv")
        self.assertEqual(parts["file"].data, b"size;price\n1;2\n")

    def test_parse_multipart_requires_boundary(self):
        with self.assertRaises(ValueError):
            parse_multipart(b"x", "multipart/form-data")

    def test_parse_multipart_enforces_size_limit(self):
        raw, content_type = _multipart({"a": "b"}, "a.csv", b"x" * 100)
        with self.assertRaises(ValueError):
            parse_multipart(raw, content_type, max_bytes=50)


MARKET_REASONS = ("not_comparable", "price_per_set", "possible_duplicate", "stale", "invalid_created_at")


class CatalogConsistencyTests(unittest.TestCase):
    def test_every_ui_key_exists_in_both_catalogs(self):
        catalogs = {lang: load_catalog(lang) for lang in LANGUAGES}
        source = Path(web.__file__).read_text(encoding="utf-8")
        literal_key = r'[\"\']((?:nav|home|source|catalog|table|search|add|import|market|settings|common|cond|per|error|field)\.[a-z]+(?:[._][a-z]+)*)[\"\']'
        used = set(re.findall(literal_key, source))
        used.update(f"cond.{value}" for value in CONDITIONS)
        used.update(f"per.{value}" for value in PRICE_PER_VALUES)
        used.update(f"import.status_{value}" for value in web.IMPORT_STATUSES)
        used.update(f"market.reason_{value}" for value in MARKET_REASONS)
        for lang, catalog in catalogs.items():
            missing = sorted(key for key in used if key not in catalog)
            self.assertEqual(missing, [], lang)


if __name__ == "__main__":
    unittest.main()
