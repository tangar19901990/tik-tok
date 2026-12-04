import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.db import connect, init_db
from app.market_stats import (
    FORMULA_VERSION,
    classify_sample,
    compute_market_stats,
    load_market_rows,
    percentile,
)
from app.offers import add_manual_offer

AS_OF = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
CRITERIA = {"size_key": "385/65 R22.5", "condition": "new", "currency": "UAH"}


def _row(id_, price, *, days_old=1, source="A", **overrides):
    created = (AS_OF - timedelta(days=days_old)).isoformat(timespec="seconds")
    row = {
        "id": id_,
        "price_minor": price,
        "created_at": created,
        "source_name": source,
        "price_is_per": "unit",
        "duplicate_status": "none",
        "size_key": "385/65 R22.5",
        "brand_key": "michelin",
        "model_key": "xmulti",
        "condition": "new",
        "currency": "UAH",
    }
    row.update(overrides)
    return row


def _rows(prices, **overrides):
    return [_row(i + 1, price, source=f"S{i}", **overrides) for i, price in enumerate(prices)]


class PercentileTests(unittest.TestCase):
    def test_known_odd_sample(self):
        values = [1, 2, 3, 4, 5]

        self.assertEqual(percentile(values, 0.25), 2)
        self.assertEqual(percentile(values, 0.5), 3)
        self.assertEqual(percentile(values, 0.75), 4)

    def test_known_even_sample_uses_interpolation(self):
        values = [1, 2, 3, 4]

        self.assertEqual(percentile(values, 0.25), 1.75)
        self.assertEqual(percentile(values, 0.5), 2.5)
        self.assertEqual(percentile(values, 0.75), 3.25)

    def test_single_value(self):
        self.assertEqual(percentile([7], 0.5), 7)

    def test_empty_sample_and_bad_p_are_rejected(self):
        with self.assertRaises(ValueError):
            percentile([], 0.5)
        with self.assertRaises(ValueError):
            percentile([1, 2], 1.5)


class SampleRuleTests(unittest.TestCase):
    def test_sample_classification(self):
        self.assertEqual(classify_sample(0), ("insufficient_data", "none"))
        self.assertEqual(classify_sample(2), ("insufficient_data", "none"))
        self.assertEqual(classify_sample(3), ("low_confidence", "low"))
        self.assertEqual(classify_sample(4), ("low_confidence", "low"))
        self.assertEqual(classify_sample(5), ("normal", "normal"))

    def test_fewer_than_three_gives_no_range_but_keeps_sample_size(self):
        stats = compute_market_stats(_rows([1000, 1200]), CRITERIA, as_of=AS_OF)

        self.assertEqual(stats["status"], "insufficient_data")
        self.assertEqual(stats["sample_size"], 2)
        for key in ("min", "p25", "median", "p75", "max"):
            self.assertIsNone(stats[key])

    def test_three_to_four_is_low_confidence_with_range(self):
        stats = compute_market_stats(_rows([1000, 1200, 1400, 1600]), CRITERIA, as_of=AS_OF)

        self.assertEqual(stats["status"], "low_confidence")
        self.assertEqual(stats["median"], 1300)
        self.assertEqual(stats["min"], 1000)
        self.assertEqual(stats["max"], 1600)

    def test_five_or_more_is_normal(self):
        stats = compute_market_stats(_rows([1000, 1100, 1200, 1300, 1400]), CRITERIA, as_of=AS_OF)

        self.assertEqual(stats["status"], "normal")
        self.assertEqual(stats["p25"], 1100)
        self.assertEqual(stats["median"], 1200)
        self.assertEqual(stats["p75"], 1300)


class ExclusionTests(unittest.TestCase):
    def test_stale_offers_are_excluded_by_as_of(self):
        rows = [_row(1, 1000, days_old=29), _row(2, 1000, days_old=31, source="B")]

        stats = compute_market_stats(rows, CRITERIA, as_of=AS_OF)

        self.assertEqual(stats["sample_size"], 1)
        self.assertEqual(stats["excluded"], [{"id": 2, "reason": "stale"}])

    def test_offer_exactly_at_threshold_is_kept(self):
        stats = compute_market_stats([_row(1, 1000, days_old=30)], CRITERIA, as_of=AS_OF)

        self.assertEqual(stats["sample_size"], 1)

    def test_price_per_set_is_excluded(self):
        rows = [_row(1, 1000), _row(2, 9000, price_is_per="set", source="B")]

        stats = compute_market_stats(rows, CRITERIA, as_of=AS_OF)

        self.assertEqual(stats["excluded"], [{"id": 2, "reason": "price_per_set"}])

    def test_possible_duplicate_excluded_by_default_and_optional(self):
        rows = [_row(1, 1000), _row(2, 1100, duplicate_status="possible", source="B")]

        default = compute_market_stats(rows, CRITERIA, as_of=AS_OF)
        included = compute_market_stats(rows, CRITERIA, as_of=AS_OF, exclude_possible_duplicates=False)

        self.assertEqual(default["excluded"], [{"id": 2, "reason": "possible_duplicate"}])
        self.assertEqual(included["sample_size"], 2)

    def test_invalid_timestamp_is_excluded(self):
        rows = [_row(1, 1000), _row(2, 1000, created_at="not-a-date", source="B")]

        stats = compute_market_stats(rows, CRITERIA, as_of=AS_OF)

        self.assertEqual(stats["excluded"], [{"id": 2, "reason": "invalid_created_at"}])

    def test_brand_and_model_filters_are_enforced(self):
        rows = [_row(1, 1000), _row(2, 1000, brand_key="bridgestone", source="B")]

        stats = compute_market_stats(
            rows, {**CRITERIA, "brand_key": "michelin"}, as_of=AS_OF
        )

        self.assertEqual(stats["sample_size"], 1)
        self.assertEqual(stats["excluded"], [{"id": 2, "reason": "not_comparable"}])

    def test_new_and_used_are_never_mixed(self):
        rows = [_row(1, 1000), _row(2, 500, condition="used_inspected", source="B")]

        stats = compute_market_stats(rows, CRITERIA, as_of=AS_OF)

        self.assertEqual(stats["sample_size"], 1)
        self.assertEqual(stats["excluded"], [{"id": 2, "reason": "not_comparable"}])

    def test_source_count_is_distinct(self):
        rows = [_row(1, 1000, source="A"), _row(2, 1100, source="A"), _row(3, 1200, source="B")]

        self.assertEqual(compute_market_stats(rows, CRITERIA, as_of=AS_OF)["source_count"], 2)


class ValidationTests(unittest.TestCase):
    def test_naive_as_of_is_rejected(self):
        with self.assertRaises(ValueError):
            compute_market_stats([], CRITERIA, as_of=datetime(2026, 12, 4))

    def test_missing_required_criterion_is_rejected(self):
        with self.assertRaises(ValueError):
            compute_market_stats([], {"size_key": "385/65 R22.5", "condition": "new"}, as_of=AS_OF)

    def test_result_contains_formula_version_and_comparability(self):
        stats = compute_market_stats([], CRITERIA, as_of=AS_OF)

        self.assertEqual(stats["formula_version"], FORMULA_VERSION)
        self.assertEqual(stats["comparability"]["condition"], "new")
        self.assertEqual(stats["status"], "insufficient_data")


class DatabaseLoadTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "app.db"
        init_db(self.path)
        self.conn = connect(self.path)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def _add(self, listing, price, condition="новая", size="385/65 R22.5", source="A"):
        add_manual_offer(
            self.conn,
            {
                "source_name": source,
                "size": size,
                "price": price,
                "currency": "UAH",
                "quantity": "2",
                "condition": condition,
                "brand": "Michelin",
                "model": "X Multi",
                "listing_id": listing,
            },
        )

    def test_load_returns_only_matching_size_condition_currency(self):
        self._add("N-1", "1000")
        self._add("N-2", "1100", source="B")
        self._add("U-1", "600", condition="б/у", source="C")
        self._add("LT-1", "900", size="385/65 R22.5 LT", source="D")

        rows = load_market_rows(self.conn, CRITERIA)

        self.assertEqual(len(rows), 2)
        self.assertEqual({row["condition"] for row in rows}, {"new"})

    def test_market_stats_from_database(self):
        for n, price in enumerate(["1000", "1100", "1200", "1300", "1400"]):
            self._add(f"D-{n}", price, source=f"S{n}")

        stats = compute_market_stats(load_market_rows(self.conn, CRITERIA), CRITERIA, as_of=datetime.now(timezone.utc))

        self.assertEqual(stats["status"], "normal")
        self.assertEqual(stats["median"], 120000)

    def test_computation_does_not_change_database(self):
        self._add("R-1", "1000")
        before = self.conn.execute("SELECT * FROM offers ORDER BY id").fetchall()

        compute_market_stats(load_market_rows(self.conn, CRITERIA), CRITERIA, as_of=datetime.now(timezone.utc))

        self.assertEqual(before, self.conn.execute("SELECT * FROM offers ORDER BY id").fetchall())

    def test_load_uses_size_condition_index(self):
        plan = " | ".join(
            row[-1]
            for row in self.conn.execute(
                "EXPLAIN QUERY PLAN SELECT id FROM offers WHERE size_key = ? AND condition = ? AND currency = ?",
                ("385/65 R22.5", "new", "UAH"),
            ).fetchall()
        )

        self.assertIn("idx_offers_size_condition_price", plan)


if __name__ == "__main__":
    unittest.main()
