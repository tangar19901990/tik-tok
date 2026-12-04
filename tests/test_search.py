import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import MIGRATIONS, connect, init_db
from app.offers import add_manual_offer
from app.search import SearchParamError, build_where, parse_search_params, search_offers
from app.settings import set_setting


class ParamTests(unittest.TestCase):
    def test_defaults(self):
        criteria = parse_search_params({})

        self.assertEqual(criteria["sort"], "price_asc")
        self.assertEqual(criteria["page"], 1)
        self.assertEqual(criteria["page_size"], 50)
        self.assertFalse(criteria["hide_possible"])

    def test_size_variants_give_same_key(self):
        self.assertEqual(parse_search_params({"size": "385 65 22.5"})["size_key"], "385/65 R22.5")
        self.assertEqual(parse_search_params({"size": "385/65R22,5"})["size_key"], "385/65 R22.5")

    def test_invalid_size_is_reported(self):
        with self.assertRaises(SearchParamError) as ctx:
            parse_search_params({"size": "abc"})

        self.assertEqual(ctx.exception.errors[0]["field"], "size")

    def test_price_min_above_price_max_is_rejected(self):
        with self.assertRaises(SearchParamError) as ctx:
            parse_search_params({"price_min": "3000", "price_max": "1000"})

        self.assertEqual(ctx.exception.errors[0]["field"], "price_max")

    def test_negative_or_bad_price_is_rejected(self):
        with self.assertRaises(SearchParamError) as ctx:
            parse_search_params({"price_min": "-5"})

        self.assertEqual(ctx.exception.errors[0]["field"], "price_min")

    def test_unknown_condition_currency_and_sort_are_rejected(self):
        with self.assertRaises(SearchParamError) as ctx:
            parse_search_params({"condition": "sort-of-new", "currency": "RUB", "sort": "random"})

        fields = {error["field"] for error in ctx.exception.errors}
        self.assertEqual(fields, {"condition", "currency", "sort"})

    def test_page_and_page_size_limits(self):
        with self.assertRaises(SearchParamError):
            parse_search_params({"page": "0"})
        with self.assertRaises(SearchParamError):
            parse_search_params({"page_size": "201"})
        with self.assertRaises(SearchParamError):
            parse_search_params({"page_size": "0"})
        self.assertEqual(parse_search_params({"page_size": "200"})["page_size"], 200)

    def test_rim_accepts_comma_and_rejects_other_fractions(self):
        self.assertEqual(parse_search_params({"rim": "22,5"})["rim"], 22.5)
        with self.assertRaises(SearchParamError) as ctx:
            parse_search_params({"rim": "22.3"})
        self.assertEqual(ctx.exception.errors[0]["field"], "rim")

    def test_width_out_of_range_is_rejected(self):
        with self.assertRaises(SearchParamError):
            parse_search_params({"width": "1000"})

    def test_hide_possible_values(self):
        self.assertTrue(parse_search_params({"hide_possible": "true"})["hide_possible"])
        self.assertTrue(parse_search_params({"hide_possible": True})["hide_possible"])
        self.assertFalse(parse_search_params({"hide_possible": "false"})["hide_possible"])
        with self.assertRaises(SearchParamError):
            parse_search_params({"hide_possible": "maybe"})

    def test_all_errors_reported_together(self):
        with self.assertRaises(SearchParamError) as ctx:
            parse_search_params({"size": "x", "rim": "99", "page": "-1"})

        self.assertEqual({e["field"] for e in ctx.exception.errors}, {"size", "rim", "page"})


class DBTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "app.db"
        init_db(self.path)
        self.conn = connect(self.path)
        self._seq = 0

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def _add(self, **overrides):
        self._seq += 1
        data = {
            "source_name": "Supplier A",
            "size": "385/65 R22.5",
            "price": "1000",
            "currency": "UAH",
            "quantity": "2",
            "condition": "new",
            "brand": "Michelin",
            "model": "X Multi",
            "listing_id": f"L-{self._seq}",
        }
        data.update(overrides)
        data = {key: value for key, value in data.items() if value is not None}
        return add_manual_offer(self.conn, data)["offer_id"]

    def _search(self, **params):
        return search_offers(self.conn, {key: value for key, value in params.items()})

    def _ids(self, **params):
        return sorted(item["id"] for item in self._search(**params)["items"])


class FilterTests(DBTestCase):
    def test_size_variants_find_same_offers(self):
        first = self._add(size="385/65 R22.5")
        second = self._add(size="385 65 22.5", listing_id="X-2")

        self.assertEqual(self._ids(size="385/65R22,5"), sorted([first, second]))

    def test_lt_variant_is_not_returned_for_plain_size(self):
        plain = self._add(size="385/65 R22.5")
        self._add(size="385/65 R22.5 LT", listing_id="LT-1")

        self.assertEqual(self._ids(size="385/65 R22.5"), [plain])

    def test_new_and_used_filters_are_separate(self):
        new = self._add(condition="new", price="2000")
        inspected = self._add(condition="б/у з перевіркою", price="900", listing_id="U-1")
        uninspected = self._add(condition="б/у", price="800", listing_id="U-2")
        self._add(condition="протекторована", price="700", listing_id="R-1")

        self.assertEqual(self._ids(condition="new"), [new])
        self.assertEqual(self._ids(condition="used"), sorted([inspected, uninspected]))
        self.assertEqual(len(self._ids(condition="retreaded")), 1)

    def test_width_aspect_rim_filters(self):
        wide = self._add(size="385/65 R22.5", listing_id="A")
        low_profile = self._add(size="385/60 R22.5", listing_id="B")
        self._add(size="315/80 R22.5", listing_id="C")
        integer_rim = self._add(size="385/65 R22", listing_id="D")

        self.assertEqual(self._ids(width="385"), sorted([wide, low_profile, integer_rim]))
        self.assertEqual(self._ids(width="385", aspect="60"), [low_profile])
        self.assertEqual(self._ids(width="385", aspect="65"), sorted([wide, integer_rim]))
        self.assertEqual(self._ids(rim="22.5", width="385", aspect="65"), [wide])
        self.assertNotIn(integer_rim, self._ids(rim="22.5"))

    def test_brand_synonym_matches(self):
        offer = self._add(brand="Bridgestone", model="R-Drive", listing_id="B-1")

        self.assertEqual(self._ids(brand="Bridgestone Corp"), [offer])

    def test_unknown_brand_is_not_substituted(self):
        self._add(brand="Michelin")

        self.assertEqual(self._ids(brand="Neverland"), [])

    def test_model_matches_across_spellings(self):
        offer = self._add(model="X Multi")

        self.assertEqual(self._ids(model="x-multi"), [offer])
        self.assertEqual(self._ids(model="XMULTI"), [offer])

    def test_model_without_brand_is_allowed(self):
        offer = self._add(brand="Michelin", model="X Multi", listing_id="M-1")
        self._add(brand="Bridgestone", model="R-Drive", listing_id="M-2")

        self.assertEqual(self._ids(model="X Multi"), [offer])

    def test_price_range_is_inclusive(self):
        offer = self._add(price="1250.50")
        self._add(price="1250.51", listing_id="P-2")

        self.assertEqual(self._ids(price_min="1250.50", price_max="1250.50"), [offer])

    def test_price_without_currency_uses_default_currency(self):
        set_setting(self.conn, "default_currency", "USD")
        uah = self._add(currency="UAH", price="1000", listing_id="C-1")
        usd = self._add(currency="USD", price="1000", listing_id="C-2")

        self.assertEqual(self._ids(price_min="500"), [usd])
        self.assertNotIn(uah, self._ids(price_min="500"))

    def test_explicit_currency_overrides_default(self):
        set_setting(self.conn, "default_currency", "USD")
        uah = self._add(currency="UAH", price="1000", listing_id="C-3")
        self._add(currency="USD", price="1000", listing_id="C-4")

        self.assertEqual(self._ids(price_min="500", currency="UAH"), [uah])

    def test_no_price_and_no_currency_returns_all_currencies(self):
        uah = self._add(currency="UAH", listing_id="N-1")
        usd = self._add(currency="USD", listing_id="N-2")

        self.assertEqual(self._ids(), sorted([uah, usd]))

    def test_supplier_ignores_case_and_extra_spaces(self):
        offer = self._add(source_name="Supplier A")

        self.assertEqual(self._ids(supplier="  supplier   a "), [offer])

    def test_supplier_cyrillic_is_case_insensitive(self):
        offer = self._add(source_name="Постачальник  Б")

        self.assertEqual(self._ids(supplier="ПОСТАЧАЛЬНИК б"), [offer])

    def test_different_supplier_is_not_matched(self):
        self._add(source_name="Supplier A")

        self.assertEqual(self._ids(supplier="Supplier B"), [])

    def test_hide_possible_hides_only_flagged_offers(self):
        first = self._add(source_name="Supplier A", listing_id="H-1")
        second = self._add(source_name="Supplier B", listing_id="H-2")

        self.assertEqual(self._ids(), sorted([first, second]))
        self.assertEqual(self._ids(hide_possible="true"), [first])

    def test_offer_without_size_key_is_excluded_only_from_size_search(self):
        legacy = self._add(listing_id="LEG-1")
        other = self._add(listing_id="LEG-2", size="315/80 R22.5")
        self.conn.execute("UPDATE offers SET size_key = NULL, width_mm = NULL WHERE id = ?", (legacy,))

        self.assertEqual(self._ids(size="385/65 R22.5"), [])
        self.assertIn(legacy, self._ids())
        self.assertIn(other, self._ids())

    def test_offer_without_brand_key_is_excluded_from_brand_filter(self):
        legacy = self._add(listing_id="BRD-1")
        self.conn.execute("UPDATE offers SET brand_key = NULL WHERE id = ?", (legacy,))

        self.assertNotIn(legacy, self._ids(brand="Michelin"))
        self.assertIn(legacy, self._ids())


class SortAndPageTests(DBTestCase):
    def test_price_ascending_and_descending(self):
        cheap = self._add(price="500", listing_id="S-1")
        mid = self._add(price="900", listing_id="S-2")
        dear = self._add(price="1500", listing_id="S-3")

        self.assertEqual([i["id"] for i in self._search(sort="price_asc")["items"]], [cheap, mid, dear])
        self.assertEqual([i["id"] for i in self._search(sort="price_desc")["items"]], [dear, mid, cheap])

    def test_equal_prices_keep_stable_order_by_id(self):
        first = self._add(price="700", listing_id="T-1")
        second = self._add(price="700", listing_id="T-2")

        self.assertEqual([i["id"] for i in self._search(sort="price_asc")["items"]], [first, second])
        self.assertEqual([i["id"] for i in self._search(sort="price_desc")["items"]], [first, second])

    def test_total_is_independent_of_page(self):
        for n in range(5):
            self._add(listing_id=f"P-{n}")

        page1 = self._search(page_size="2", page="1")
        page3 = self._search(page_size="2", page="3")

        self.assertEqual(page1["total"], 5)
        self.assertEqual(page3["total"], 5)
        self.assertEqual(len(page1["items"]), 2)
        self.assertEqual(len(page3["items"]), 1)

    def test_page_beyond_range_is_empty_but_total_kept(self):
        self._add(listing_id="E-1")

        result = self._search(page="5", page_size="10")

        self.assertEqual(result["items"], [])
        self.assertEqual(result["total"], 1)

    def test_default_page_size_is_50(self):
        for n in range(55):
            self._add(listing_id=f"D-{n}")

        result = self._search()

        self.assertEqual(len(result["items"]), 50)
        self.assertEqual(result["total"], 55)
        self.assertEqual(result["page_size"], 50)


class OriginalValueTests(DBTestCase):
    def test_original_names_are_returned_unchanged(self):
        offer = self._add(brand="MICHELIN ", model="X-Multi", source_name="Supplier A", listing_id="O-1")

        item = self._search()["items"][0]

        self.assertEqual(item["id"], offer)
        self.assertEqual(item["brand_raw"], "MICHELIN")
        self.assertEqual(item["brand"], "Michelin")
        self.assertEqual(item["model_raw"], "X-Multi")
        self.assertEqual(item["source_name"], "Supplier A")
        self.assertEqual(item["source_listing_id"], "O-1")

    def test_price_text_has_two_decimals(self):
        self._add(price="1250.5")

        self.assertEqual(self._search()["items"][0]["price_text"], "1250.50")


class SourceKeyStorageTests(DBTestCase):
    def test_source_key_is_normalised_and_source_name_kept(self):
        offer = self._add(source_name="  Supplier   A ")

        source_name, source_key = self.conn.execute(
            "SELECT source_name, source_key FROM offers WHERE id = ?", (offer,)
        ).fetchone()
        self.assertEqual(source_name, "Supplier   A")
        self.assertEqual(source_key, "supplier a")

    def test_cyrillic_and_latin_are_both_keyed(self):
        cyr = self._add(source_name="Постачальник Б", listing_id="K-1")
        lat = self._add(source_name="SUPPLIER B", listing_id="K-2")

        keys = dict(self.conn.execute("SELECT id, source_key FROM offers").fetchall())
        self.assertEqual(keys[cyr], "постачальник б")
        self.assertEqual(keys[lat], "supplier b")


class ExplainQueryPlanTests(DBTestCase):
    def _plan(self, **params):
        criteria = parse_search_params(params)
        if criteria["currency"] is None and (criteria["price_min"] is not None or criteria["price_max"] is not None):
            criteria["currency"] = "UAH"
        where, args = build_where(criteria)
        rows = self.conn.execute(f"EXPLAIN QUERY PLAN SELECT id FROM offers{where}", args).fetchall()
        return " | ".join(row[-1] for row in rows)

    def test_size_search_uses_index(self):
        self.assertIn("USING", self._plan(size="385/65 R22.5", condition="new"))
        self.assertIn("idx_offers_size_condition_price", self._plan(size="385/65 R22.5", condition="new"))

    def test_brand_search_uses_brand_index(self):
        self.assertIn("idx_offers_brand_model_price", self._plan(brand="Michelin"))

    def test_supplier_search_uses_source_index(self):
        self.assertIn("idx_offers_source_key_price", self._plan(supplier="Supplier A"))


class MigrationFourTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "app.db"

    def tearDown(self):
        self._tmp.cleanup()

    def _query(self, sql, params=()):
        conn = sqlite3.connect(self.path)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def _insert_legacy(self, source_name):
        conn = connect(self.path)
        try:
            import_id = conn.execute(
                "INSERT INTO imports (kind, source_name, created_at) VALUES ('manual', ?, 'now')", (source_name,)
            ).lastrowid
            conn.execute(
                "INSERT INTO offers (import_id, source_row_number, source_name, brand, model, size_raw, "
                "size_normalized, condition, price_minor, currency, quantity, raw_json, created_at) "
                "VALUES (?, 1, ?, 'Michelin', 'X Multi', '385/65 R22.5', '385/65 R22.5', 'new', 100000, "
                "'UAH', 2, '{}', 'now')",
                (import_id, source_name),
            )
        finally:
            conn.close()

    def test_fresh_database_has_source_key_and_indexes(self):
        init_db(self.path)

        indexes = {row[1] for row in self._query("PRAGMA index_list(offers)")}
        self.assertTrue({
            "idx_offers_size_condition_price",
            "idx_offers_brand_model_price",
            "idx_offers_source_key_price",
        } <= indexes)

    def test_legacy_rows_are_backfilled_and_backup_is_created(self):
        init_db(self.path, MIGRATIONS[:3])
        self._insert_legacy("Постачальник  А")

        self.assertEqual(init_db(self.path), [4, 5])

        backups = list((self.dir / "backups").glob("app.pre-migration-*.db"))
        self.assertEqual(len(backups), 1)
        source_name, source_key = self._query("SELECT source_name, source_key FROM offers")[0]
        self.assertEqual(source_name, "Постачальник  А")
        self.assertEqual(source_key, "постачальник а")

    def test_repeated_init_does_not_change_data(self):
        init_db(self.path, MIGRATIONS[:3])
        self._insert_legacy("Supplier A")
        init_db(self.path)
        before = self._query("SELECT * FROM offers ORDER BY id")

        self.assertEqual(init_db(self.path), [])

        self.assertEqual(before, self._query("SELECT * FROM offers ORDER BY id"))


if __name__ == "__main__":
    unittest.main()
