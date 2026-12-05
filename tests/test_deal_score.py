import copy
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app.db import connect, init_db
from app.deal_score import FORMULA_VERSION, compute_deal_score, save_deal_analysis
from app.landed_cost import calculate_landed_cost, calculate_savings
from app.offers import add_manual_offer

AS_OF = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
SIZE = "385/65 R22.5"


def _market(status="normal"):
    sample = {"normal": 5, "low_confidence": 3, "insufficient_data": 2}[status]
    confidence = {"normal": "normal", "low_confidence": "low", "insufficient_data": "none"}[status]
    return {
        "formula_version": "market_stats-v1",
        "status": status,
        "confidence": confidence,
        "sample_size": sample,
        "median": None if status == "insufficient_data" else 150000,
        "excluded": [],
    }


def _savings(percent, market_status="normal"):
    return {
        "status": "calculated",
        "saving_per_unit_minor": 1,
        "saving_percent": percent,
        "basis": "оцінка: ціна ринку без витрат",
        "market_status": market_status,
        "confidence": "normal",
        "reason": None,
    }


def _not_calculated(reason, market_status="normal"):
    return {
        "status": "not_enough_data",
        "saving_per_unit_minor": None,
        "saving_percent": None,
        "basis": None,
        "market_status": market_status,
        "confidence": None,
        "reason": reason,
    }


def _offer(**overrides):
    data = {
        "condition": "new",
        "size_key": SIZE,
        "price_is_per": "unit",
        "created_at": "2026-12-01T10:00:00+00:00",
        "duplicate_status": "none",
    }
    return {**data, **overrides}


def _score(*, savings=None, market=None, offer=None, target=None, as_of=AS_OF):
    return compute_deal_score(
        savings=savings,
        market=market if market is not None else _market(),
        offer=offer if offer is not None else _offer(),
        as_of=as_of,
        target_size_key=target,
    )


def _component(result, name):
    return next(c for c in result["components"] if c["name"] == name)


class SavingPointsTests(unittest.TestCase):
    def test_saving_percent_maps_linearly_with_bounds(self):
        cases = {-5.0: 0, 0.0: 0, 5.0: 15, 7.5: 23, 15.0: 45, 20.0: 45}
        for percent, expected in cases.items():
            with self.subTest(percent=percent):
                result = _score(savings=_savings(percent), offer=_offer(condition="unknown"))
                self.assertEqual(_component(result, "saving")["points"], expected)

    def test_missing_savings_is_missing_not_zero(self):
        result = _score(savings=None)
        component = _component(result, "saving")
        self.assertEqual(component["status"], "missing")
        self.assertEqual(component["reason"], "savings_not_provided")

    def test_savings_reason_is_passed_to_component(self):
        result = _score(savings=_not_calculated("incomplete_landed_cost"))
        self.assertEqual(_component(result, "saving")["reason"], "incomplete_landed_cost")


class ConditionTests(unittest.TestCase):
    def test_new_and_used_inspected_points(self):
        self.assertEqual(_component(_score(offer=_offer(condition="new")), "condition")["points"], 25)
        self.assertEqual(_component(_score(offer=_offer(condition="used_inspected")), "condition")["points"], 18)

    def test_unknown_condition_is_missing(self):
        component = _component(_score(offer=_offer(condition="unknown")), "condition")
        self.assertEqual(component["status"], "missing")

    def test_used_uninspected_requires_inspection_label(self):
        result = _score(savings=_savings(15.0), offer=_offer(condition="used_uninspected"))
        self.assertEqual(result["label"], "REQUIRES_INSPECTION")
        self.assertEqual(result["hard_stop"], "REQUIRES_INSPECTION")
        self.assertNotEqual(result["label"], "AVOID")

    def test_retreaded_is_weak_even_with_high_score(self):
        result = _score(savings=_savings(15.0), offer=_offer(condition="retreaded"))
        self.assertEqual(result["score"], 71)
        self.assertEqual(result["label"], "WEAK")
        self.assertEqual(result["hard_stop"], "WEAK")
        self.assertEqual(_component(result, "condition")["points"], 0)

    def test_carcass_only_is_avoid(self):
        result = _score(savings=_savings(15.0), offer=_offer(condition="carcass_only"))
        self.assertEqual(result["label"], "AVOID")
        self.assertEqual(result["hard_stop"], "AVOID")


class CompatibilityTests(unittest.TestCase):
    def test_no_target_is_missing(self):
        component = _component(_score(target=None), "compatibility")
        self.assertEqual(component["status"], "missing")
        self.assertEqual(component["reason"], "target_size_not_provided")

    def test_matching_size_gives_full_points(self):
        component = _component(_score(target=SIZE), "compatibility")
        self.assertEqual((component["points"], component["status"]), (15, "available"))

    def test_mismatched_size_is_avoid(self):
        result = _score(savings=_savings(15.0), target="315/80 R22.5")
        self.assertEqual(result["label"], "AVOID")
        self.assertEqual(result["hard_stop"], "AVOID")

    def test_avoid_has_priority_over_requires_inspection(self):
        result = _score(
            savings=_savings(15.0),
            offer=_offer(condition="used_uninspected", size_key="315/80 R22.5"),
            target=SIZE,
        )
        self.assertEqual(result["label"], "AVOID")
        self.assertEqual(result["hard_stop"], "AVOID")


class MarketComponentTests(unittest.TestCase):
    def test_normal_market_gives_15(self):
        self.assertEqual(_component(_score(market=_market("normal")), "market")["points"], 15)

    def test_low_confidence_market_gives_8(self):
        component = _component(_score(market=_market("low_confidence")), "market")
        self.assertEqual((component["points"], component["status"]), (8, "available"))

    def test_insufficient_market_is_missing(self):
        component = _component(_score(market=_market("insufficient_data")), "market")
        self.assertEqual(component["status"], "missing")


class ScoreAndLabelTests(unittest.TestCase):
    def _full(self, percent, condition="new", market_status="normal"):
        return _score(
            savings=_savings(percent, market_status),
            offer=_offer(condition=condition),
            target=SIZE,
            market=_market(market_status),
        )

    def test_full_data_scores_100(self):
        result = self._full(15.0)
        self.assertEqual((result["score"], result["label"]), (100, "EXCELLENT_DEAL"))
        self.assertEqual(result["coverage_percent"], 100.0)
        self.assertEqual(result["confidence"], "high")

    def test_band_boundaries(self):
        cases = [
            (10.0, "new", 85, "EXCELLENT_DEAL"),
            (9.67, "new", 84, "GOOD_DEAL"),
            (5.0, "new", 70, "GOOD_DEAL"),
            (4.67, "new", 69, "FAIR"),
            (0.67, "used_inspected", 50, "FAIR"),
            (0.33, "used_inspected", 49, "WEAK"),
        ]
        for percent, condition, score, label in cases:
            with self.subTest(score=score):
                result = self._full(percent, condition=condition)
                self.assertEqual((result["score"], result["label"]), (score, label))

    def test_hard_stop_keeps_score_visible(self):
        result = _score(savings=_savings(15.0), offer=_offer(condition="carcass_only"))
        self.assertIsNotNone(result["score"])
        self.assertEqual(result["label"], "AVOID")

    def test_low_coverage_caps_score_at_69(self):
        result = _score(savings=None, offer=_offer(condition="new"), target=SIZE)
        self.assertEqual(result["coverage_percent"], 55.0)
        self.assertEqual(result["score"], 69)
        self.assertEqual(result["label"], "FAIR")
        self.assertEqual(result["confidence"], "low")

    def test_low_market_confidence_caps_score_at_69(self):
        result = _score(
            savings=_savings(15.0, "low_confidence"),
            offer=_offer(condition="new"),
            target=SIZE,
            market=_market("low_confidence"),
        )
        self.assertEqual(result["coverage_percent"], 100.0)
        self.assertEqual(result["score"], 69)
        self.assertEqual(result["label"], "FAIR")
        self.assertEqual(result["confidence"], "low")

    def test_both_caps_apply_strictest(self):
        result = _score(
            savings=None,
            offer=_offer(condition="new"),
            target=SIZE,
            market=_market("low_confidence"),
        )
        self.assertEqual(result["score"], 69)

    def test_missing_components_are_normalized_not_zero(self):
        result = _score(savings=None, offer=_offer(condition="new"))
        self.assertEqual(result["coverage_percent"], 40.0)
        self.assertEqual(_component(result, "saving")["status"], "missing")
        self.assertEqual(result["score"], 69)

    def test_no_available_components_gives_insufficient_data(self):
        result = _score(
            savings=None,
            offer=_offer(condition="unknown"),
            market=_market("insufficient_data"),
        )
        self.assertEqual(result["status"], "not_scored")
        self.assertIsNone(result["score"])
        self.assertEqual(result["label"], "INSUFFICIENT_DATA")
        self.assertIsNone(result["confidence"])

    def test_duplicate_possible_adds_warning_only(self):
        clean = _score(savings=_savings(15.0), target=SIZE)
        duplicate = _score(savings=_savings(15.0), target=SIZE, offer=_offer(duplicate_status="possible"))
        self.assertEqual(duplicate["score"], clean["score"])
        self.assertEqual(duplicate["label"], clean["label"])
        self.assertTrue(any("дублікат" in reason for reason in duplicate["reasons"]))


class PriceUnitTests(unittest.TestCase):
    def test_set_price_is_insufficient_data_without_score(self):
        result = _score(savings=_savings(15.0), offer=_offer(price_is_per="set"), target=SIZE)
        self.assertEqual(result["status"], "not_scored")
        self.assertIsNone(result["score"])
        self.assertEqual(result["label"], "INSUFFICIENT_DATA")
        self.assertIsNone(result["hard_stop"])
        self.assertEqual(result["components"], [])
        self.assertIsNone(result["confidence"])
        self.assertEqual(result["inputs"]["offer"]["price_is_per"], "set")

    def test_set_price_carcass_only_is_avoid(self):
        result = _score(savings=_savings(15.0), offer=_offer(price_is_per="set", condition="carcass_only"))
        self.assertEqual(result["status"], "not_scored")
        self.assertIsNone(result["score"])
        self.assertEqual(result["label"], "AVOID")
        self.assertEqual(result["hard_stop"], "AVOID")

    def test_set_price_size_mismatch_is_avoid(self):
        result = _score(
            savings=_savings(15.0),
            offer=_offer(price_is_per="set", size_key="315/80 R22.5"),
            target=SIZE,
        )
        self.assertIsNone(result["score"])
        self.assertEqual(result["label"], "AVOID")
        self.assertEqual(result["hard_stop"], "AVOID")

    def test_set_price_used_uninspected_is_requires_inspection(self):
        result = _score(savings=_savings(15.0), offer=_offer(price_is_per="set", condition="used_uninspected"))
        self.assertIsNone(result["score"])
        self.assertEqual(result["label"], "REQUIRES_INSPECTION")
        self.assertEqual(result["hard_stop"], "REQUIRES_INSPECTION")

    def test_set_price_retreaded_is_weak(self):
        result = _score(savings=_savings(15.0), offer=_offer(price_is_per="set", condition="retreaded"))
        self.assertIsNone(result["score"])
        self.assertEqual(result["label"], "WEAK")
        self.assertEqual(result["hard_stop"], "WEAK")

    def test_set_price_avoid_has_priority_over_other_hard_stops(self):
        result = _score(
            savings=_savings(15.0),
            offer=_offer(price_is_per="set", condition="carcass_only", size_key="315/80 R22.5"),
            target=SIZE,
        )
        self.assertEqual(result["label"], "AVOID")
        self.assertEqual(result["hard_stop"], "AVOID")

    def test_set_price_without_hard_stop_is_insufficient_data(self):
        result = _score(savings=_savings(15.0), offer=_offer(price_is_per="set", condition="used_inspected"), target=SIZE)
        self.assertIsNone(result["score"])
        self.assertEqual(result["label"], "INSUFFICIENT_DATA")
        self.assertIsNone(result["hard_stop"])


class ValidationTests(unittest.TestCase):
    def test_savings_wrong_type_raises(self):
        with self.assertRaises(ValueError):
            _score(savings="savings")

    def test_savings_market_status_mismatch_raises(self):
        with self.assertRaises(ValueError):
            _score(savings=_savings(5.0, "low_confidence"), market=_market("normal"))

    def test_naive_as_of_raises(self):
        with self.assertRaises(ValueError):
            _score(as_of=datetime(2026, 12, 5, 12, 0))

    def test_invalid_condition_raises(self):
        with self.assertRaises(ValueError):
            _score(offer=_offer(condition="bad"))

    def test_invalid_market_status_raises(self):
        with self.assertRaises(ValueError):
            _score(market={"status": "bad", "sample_size": 0})

    def test_size_key_wrong_type_raises(self):
        with self.assertRaises(ValueError):
            _score(offer=_offer(size_key=123))

    def test_future_created_at_raises(self):
        with self.assertRaises(ValueError):
            _score(offer=_offer(created_at="2027-01-01T00:00:00+00:00"))

    def test_invalid_price_is_per_raises(self):
        with self.assertRaises(ValueError):
            _score(offer=_offer(price_is_per="box"))


class DeterminismAndSnapshotTests(unittest.TestCase):
    def test_same_inputs_give_same_result_and_inputs_not_mutated(self):
        savings = _savings(9.67)
        market = _market()
        offer = _offer()
        before = copy.deepcopy((savings, market, offer))
        first = compute_deal_score(savings=savings, market=market, offer=offer, as_of=AS_OF, target_size_key=SIZE)
        second = compute_deal_score(savings=savings, market=market, offer=offer, as_of=AS_OF, target_size_key=SIZE)
        self.assertEqual(first, second)
        self.assertEqual((savings, market, offer), before)

    def test_result_has_formula_version_and_no_seller_or_liquidity_components(self):
        result = _score(savings=_savings(15.0), target=SIZE)
        self.assertEqual(result["formula_version"], FORMULA_VERSION)
        self.assertEqual(
            {c["name"] for c in result["components"]},
            {"saving", "condition", "compatibility", "market"},
        )

    def test_snapshot_contains_only_allowed_offer_fields(self):
        result = _score(savings=_savings(15.0), target=SIZE)
        self.assertEqual(
            set(result["inputs"]["offer"]),
            {"condition", "size_key", "price_is_per", "created_at", "duplicate_status"},
        )

    def test_pipeline_from_landed_cost_and_savings(self):
        landed = calculate_landed_cost(
            unit_price_minor=100000,
            quantity=1,
            costs={field: 0 for field in ("delivery", "buyer_fees", "payment_fees", "inspection", "preparation", "other")},
            currency="UAH",
        )
        savings = calculate_savings(
            per_unit_minor=landed["per_unit_minor"],
            market_median_minor=120000,
            market_status="normal",
            offer_currency="UAH",
            market_currency="UAH",
        )
        result = _score(savings=savings, offer=_offer(condition="new"), target=SIZE)
        self.assertEqual((result["score"], result["label"]), (100, "EXCELLENT_DEAL"))


class DealAnalysisStorageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "app.db"
        init_db(self.path)
        self.conn = connect(self.path)
        self.offer_id = add_manual_offer(
            self.conn,
            {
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
            },
        )["offer_id"]
        self.created_at = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def _offer_from_db(self):
        row = self.conn.execute(
            "SELECT condition, size_key, price_is_per, created_at, duplicate_status FROM offers WHERE id = ?",
            (self.offer_id,),
        ).fetchone()
        return dict(zip(("condition", "size_key", "price_is_per", "created_at", "duplicate_status"), row))

    def _result(self):
        return compute_deal_score(
            savings=_savings(15.0),
            market=_market(),
            offer=self._offer_from_db(),
            as_of=AS_OF,
            target_size_key=SIZE,
        )

    def test_save_stores_all_required_fields(self):
        result = self._result()
        analysis_id = save_deal_analysis(self.conn, offer_id=self.offer_id, result=result, created_at=self.created_at)
        row = self.conn.execute(
            "SELECT offer_id, created_at, as_of, status, score, label, hard_stop, coverage_percent, "
            "confidence, components_json, reasons_json, formula_version, inputs_json "
            "FROM deal_analyses WHERE id = ?",
            (analysis_id,),
        ).fetchone()
        self.assertEqual(row[0], self.offer_id)
        self.assertEqual(row[1], self.created_at.isoformat(timespec="seconds"))
        self.assertEqual(row[2], result["as_of"])
        self.assertEqual((row[3], row[4], row[5]), (result["status"], result["score"], result["label"]))
        self.assertEqual(row[11], FORMULA_VERSION)
        self.assertIn('"saving"', row[9])
        self.assertIn('"offer"', row[12])
        self.assertNotIn("Supplier A", row[12])
        self.assertNotIn("raw_json", row[12])

    def test_compute_does_not_write_to_database(self):
        self._result()
        count = self.conn.execute("SELECT COUNT(*) FROM deal_analyses").fetchone()[0]
        self.assertEqual(count, 0)

    def test_unknown_offer_is_rejected_by_foreign_key(self):
        with self.assertRaises(sqlite3.IntegrityError):
            save_deal_analysis(self.conn, offer_id=999999, result=self._result(), created_at=self.created_at)

    def test_set_price_result_is_saved_as_not_scored(self):
        result = compute_deal_score(
            savings=_savings(15.0),
            market=_market(),
            offer={**self._offer_from_db(), "price_is_per": "set"},
            as_of=AS_OF,
            target_size_key=SIZE,
        )
        analysis_id = save_deal_analysis(self.conn, offer_id=self.offer_id, result=result, created_at=self.created_at)
        row = self.conn.execute(
            "SELECT status, score, label, components_json FROM deal_analyses WHERE id = ?",
            (analysis_id,),
        ).fetchone()
        self.assertEqual(row, ("not_scored", None, "INSUFFICIENT_DATA", "[]"))

    def test_set_price_carcass_only_is_saved_as_avoid(self):
        result = compute_deal_score(
            savings=_savings(15.0),
            market=_market(),
            offer={**self._offer_from_db(), "price_is_per": "set", "condition": "carcass_only"},
            as_of=AS_OF,
            target_size_key=SIZE,
        )
        analysis_id = save_deal_analysis(self.conn, offer_id=self.offer_id, result=result, created_at=self.created_at)
        row = self.conn.execute(
            "SELECT status, score, label, hard_stop FROM deal_analyses WHERE id = ?",
            (analysis_id,),
        ).fetchone()
        self.assertEqual(row, ("not_scored", None, "AVOID", "AVOID"))

    def test_formula_version_mismatch_is_rejected(self):
        result = {**self._result(), "formula_version": "other"}
        with self.assertRaises(ValueError):
            save_deal_analysis(self.conn, offer_id=self.offer_id, result=result, created_at=self.created_at)


class MigrationFiveTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "app.db"

    def tearDown(self):
        self._tmp.cleanup()

    def test_fresh_database_creates_deal_analyses_and_is_idempotent(self):
        self.assertEqual(init_db(self.path), [1, 2, 3, 4, 5])
        conn = sqlite3.connect(self.path)
        try:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            conn.close()
        self.assertIn("deal_analyses", tables)
        self.assertEqual(init_db(self.path), [])


if __name__ == "__main__":
    unittest.main()
