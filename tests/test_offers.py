import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import MIGRATIONS, connect, init_db
from app.offer_validation import OfferValidationError
from app.offers import add_manual_offer, find_offers


def _manual(**overrides):
    data = {
        "source_name": "Supplier A",
        "size": "385/65 R22.5",
        "price": "1250",
        "currency": "UAH",
        "quantity": "4",
        "condition": "нова",
        "brand": "Michelin",
        "model": "X Multi",
        "listing_id": "A-1",
        "url": "https://example.com/a-1",
    }
    overrides_applied = {**data, **overrides}
    return {key: value for key, value in overrides_applied.items() if value is not None}


class OffersTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "app.db"
        init_db(self.path)
        self.conn = connect(self.path)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def _count(self, table):
        return self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


class MigrationTwoTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "app.db"

    def tearDown(self):
        self._tmp.cleanup()

    def _tables(self, path=None):
        conn = sqlite3.connect(path or self.path)
        try:
            return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            conn.close()

    def test_fresh_database_gets_imports_and_offers_tables(self):
        self.assertEqual(init_db(self.path), [1, 2, 3, 4, 5])
        self.assertTrue({"imports", "offers"} <= self._tables())

    def test_existing_database_is_backed_up_before_migration_two(self):
        init_db(self.path, MIGRATIONS[:1])
        conn = connect(self.path)
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES ('ui_language', 'uk', 'now')"
        )
        conn.close()

        self.assertEqual(init_db(self.path), [2, 3, 4, 5])

        backups = list((self.dir / "backups").glob("app.pre-migration-*.db"))
        self.assertEqual(len(backups), 1)
        self.assertNotIn("offers", self._tables(backups[0]))
        self.assertIn("offers", self._tables())

    def _schema(self):
        conn = sqlite3.connect(self.path)
        try:
            return conn.execute("SELECT group_concat(sql, '|') FROM sqlite_master").fetchone()[0]
        finally:
            conn.close()

    def test_repeated_init_does_not_change_schema(self):
        init_db(self.path)
        before = self._schema()

        self.assertEqual(init_db(self.path), [])

        self.assertEqual(before, self._schema())
        self.assertFalse((self.dir / "backups").exists())


class ManualOfferTests(OffersTestCase):
    def test_manual_offer_is_stored_with_provenance(self):
        result = add_manual_offer(self.conn, _manual())

        self.assertEqual(result["status"], "imported")
        row = self.conn.execute(
            "SELECT import_id, source_row_number, source_name, raw_json, price_minor, size_normalized "
            "FROM offers WHERE id = ?",
            (result["offer_id"],),
        ).fetchone()
        self.assertEqual(row[0], result["import_id"])
        self.assertEqual(row[1], 1)
        self.assertEqual(row[2], "Supplier A")
        self.assertIn("Michelin", row[3])
        self.assertEqual(row[4], 125000)
        self.assertEqual(row[5], "385/65 R22.5")

    def test_manual_offer_uses_same_validator_and_stores_nothing_when_invalid(self):
        with self.assertRaises(OfferValidationError):
            add_manual_offer(self.conn, _manual(price="-5", size="bad"))

        self.assertEqual(self._count("offers"), 0)
        self.assertEqual(self._count("imports"), 0)

    def test_exact_duplicate_is_not_inserted(self):
        first = add_manual_offer(self.conn, _manual())
        second = add_manual_offer(self.conn, _manual(price="1300"))

        self.assertEqual(second["status"], "duplicate")
        self.assertEqual(second["duplicate_of_id"], first["offer_id"])
        self.assertTrue(second["price_changed"])
        self.assertEqual(self._count("offers"), 1)

    def test_possible_duplicate_from_other_source_is_inserted_and_flagged(self):
        first = add_manual_offer(self.conn, _manual())
        second = add_manual_offer(
            self.conn, _manual(source_name="Supplier B", listing_id="B-9", url=None)
        )

        self.assertEqual(second["status"], "possible_duplicate")
        self.assertEqual(second["duplicate_of_id"], first["offer_id"])
        self.assertEqual(self._count("offers"), 2)
        status = self.conn.execute(
            "SELECT duplicate_status FROM offers WHERE id = ?", (second["offer_id"],)
        ).fetchone()[0]
        self.assertEqual(status, "possible")


class SearchTests(OffersTestCase):
    def test_new_and_used_are_returned_separately(self):
        add_manual_offer(self.conn, _manual(listing_id="N-1", url=None, condition="нова", price="2000"))
        add_manual_offer(self.conn, _manual(listing_id="U-1", url=None, condition="б/у з перевіркою", price="900"))
        add_manual_offer(self.conn, _manual(listing_id="U-2", url=None, condition="б/у", price="800"))
        add_manual_offer(self.conn, _manual(listing_id="R-1", url=None, condition="протекторована", price="700"))

        new = find_offers(self.conn, condition="new")
        used = find_offers(self.conn, condition="used")
        retreaded = find_offers(self.conn, condition="retreaded")

        self.assertEqual({offer["condition"] for offer in new}, {"new"})
        self.assertEqual(len(new), 1)
        self.assertEqual({offer["condition"] for offer in used}, {"used_inspected", "used_uninspected"})
        self.assertEqual(len(used), 2)
        self.assertEqual([offer["condition"] for offer in retreaded], ["retreaded"])

    def test_search_by_size_accepts_spelling_variants(self):
        add_manual_offer(self.conn, _manual(listing_id="S-1", url=None, size="385/65 R22.5"))
        add_manual_offer(self.conn, _manual(listing_id="S-2", url=None, size="315/80 R22.5", price="1500"))

        found = find_offers(self.conn, size="385 65 22.5")

        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["size_normalized"], "385/65 R22.5")

    def test_unknown_search_condition_is_rejected(self):
        with self.assertRaises(ValueError):
            find_offers(self.conn, condition="sort-of-new")


class NormalizedDuplicateTests(OffersTestCase):
    def _add(self, source, **overrides):
        data = _manual(source_name=source, listing_id=f"{source}-{len(overrides)}-{self._count('offers')}", url=None)
        data.update(overrides)
        return add_manual_offer(self.conn, {k: v for k, v in data.items() if v is not None})

    def test_x_multi_and_x_dash_multi_are_possible_duplicates(self):
        first = self._add("A", brand="Michelin", model="X Multi", size="385/65 R22.5")
        second = self._add("B", brand="MICHELIN", model="X-Multi", size="385 65 22.5")

        self.assertEqual(second["status"], "possible_duplicate")
        self.assertEqual(second["duplicate_of_id"], first["offer_id"])

    def test_synonym_brand_is_possible_duplicate(self):
        first = self._add("A", brand="Bridgestone", model="R-Drive", size="315/80 R22.5")
        second = self._add("B", brand="Bridgestone Corp", model="R Drive", size="315/80R22,5")

        self.assertEqual(second["status"], "possible_duplicate")
        self.assertEqual(second["duplicate_of_id"], first["offer_id"])

    def test_load_and_speed_index_do_not_block_match(self):
        self._add("A", brand="Michelin", model="X Multi", size="385/65 R22.5")
        second = self._add("B", brand="Michelin", model="X Multi", size="385/65 R22.5 158L")

        self.assertEqual(second["status"], "possible_duplicate")

    def test_different_size_is_never_merged(self):
        self._add("A", brand="Michelin", model="X Multi", size="385/65 R22.5")
        second = self._add("B", brand="Michelin", model="X Multi", size="385/60 R22.5")

        self.assertEqual(second["status"], "imported")

    def test_different_rim_is_never_merged(self):
        self._add("A", brand="Michelin", model="X Multi", size="385/65 R22.5")
        second = self._add("B", brand="Michelin", model="X Multi", size="385/65 R22")

        self.assertEqual(second["status"], "imported")

    def test_lt_suffix_is_never_merged_with_plain_size(self):
        self._add("A", brand="Michelin", model="X Multi", size="385/65 R22.5")
        second = self._add("B", brand="Michelin", model="X Multi", size="385/65 R22.5 LT")

        self.assertEqual(second["status"], "imported")

    def test_different_brand_is_never_merged(self):
        self._add("A", brand="Michelin", model="X Multi", size="385/65 R22.5")
        second = self._add("B", brand="Bridgestone", model="X Multi", size="385/65 R22.5")

        self.assertEqual(second["status"], "imported")

    def test_plus_model_is_never_merged(self):
        self._add("A", brand="Michelin", model="Pro", size="385/65 R22.5")
        second = self._add("B", brand="Michelin", model="Pro+", size="385/65 R22.5")

        self.assertEqual(second["status"], "imported")

    def test_missing_model_disables_possible_duplicate_check(self):
        self._add("A", brand="Michelin", model="X Multi", size="385/65 R22.5")
        second = self._add("B", brand="Michelin", model=None, title="Michelin 385/65 R22.5", size="385/65 R22.5")

        self.assertEqual(second["status"], "imported")

    def test_exact_duplicate_rule_is_unchanged(self):
        data = _manual(source_name="A", listing_id="SAME-1", url=None, size="385/65 R22.5")
        first = add_manual_offer(self.conn, data)
        again = add_manual_offer(self.conn, data)

        self.assertEqual(first["status"], "imported")
        self.assertEqual(again["status"], "duplicate")
        self.assertEqual(self._count("offers"), 1)

    def test_stored_keys_and_raw_values(self):
        result = self._add("A", brand="Bridgestone Corp", model="R-Drive", size="315/80R22,5 158L")

        row = self.conn.execute(
            "SELECT size_key, width_mm, aspect, rim, brand_raw, brand, brand_key, model_raw, model_key, "
            "load_index, speed_index FROM offers WHERE id = ?",
            (result["offer_id"],),
        ).fetchone()
        self.assertEqual(row, ("315/80 R22.5", 315, 80, 22.5, "Bridgestone Corp", "Bridgestone",
                               "bridgestone", "R-Drive", "rdrive", "158", "L"))


class KeySearchTests(OffersTestCase):
    def test_search_by_width_returns_all_profiles(self):
        add_manual_offer(self.conn, _manual(source_name="A", listing_id="W-1", url=None, size="385/65 R22.5"))
        add_manual_offer(self.conn, _manual(source_name="A", listing_id="W-2", url=None, size="385/60 R22.5"))
        add_manual_offer(self.conn, _manual(source_name="A", listing_id="W-3", url=None, size="315/80 R22.5"))

        found = find_offers(self.conn, width=385)

        self.assertEqual(len(found), 2)
        self.assertEqual({offer["width_mm"] for offer in found}, {385})

    def test_search_by_rim_does_not_return_integer_rim(self):
        add_manual_offer(self.conn, _manual(source_name="A", listing_id="R-1", url=None, size="385/65 R22.5"))
        add_manual_offer(self.conn, _manual(source_name="A", listing_id="R-2", url=None, size="315/80 R22"))

        found = find_offers(self.conn, rim=22.5)

        self.assertEqual([offer["size_normalized"] for offer in found], ["385/65 R22.5"])

    def test_search_by_size_does_not_merge_lt_variant(self):
        add_manual_offer(self.conn, _manual(source_name="A", listing_id="L-1", url=None, size="385/65 R22.5"))
        add_manual_offer(self.conn, _manual(source_name="A", listing_id="L-2", url=None, size="385/65 R22.5 LT"))

        found = find_offers(self.conn, size="385/65 R22.5")

        self.assertEqual([offer["size_normalized"] for offer in found], ["385/65 R22.5"])


if __name__ == "__main__":
    unittest.main()
