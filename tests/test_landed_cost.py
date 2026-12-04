import tempfile
import unittest
from pathlib import Path

from app.db import connect, init_db
from app.landed_cost import (
    BASIS,
    COST_FIELDS,
    FORMULA_VERSION,
    calculate_landed_cost,
    calculate_savings,
)
from app.offers import add_manual_offer

RESULT_KEYS = {
    "status", "saving_per_unit_minor", "saving_percent", "basis",
    "market_status", "confidence", "reason",
}

PLAN_COSTS = {
    "delivery": 30000,
    "buyer_fees": 10000,
    "payment_fees": 5000,
    "inspection": 0,
    "preparation": 20000,
    "other": 5000,
}


def _costs(**overrides):
    costs = dict(PLAN_COSTS)
    costs.update(overrides)
    return costs


def _landed(**overrides):
    params = {
        "unit_price_minor": 125000,
        "quantity": 4,
        "costs": _costs(),
        "currency": "UAH",
    }
    params.update(overrides)
    return calculate_landed_cost(**params)


def _savings(**overrides):
    params = {
        "per_unit_minor": 142500,
        "market_median_minor": 150000,
        "market_status": "normal",
        "offer_currency": "UAH",
        "market_currency": "UAH",
    }
    params.update(overrides)
    return calculate_savings(**params)


class LandedCostFormulaTests(unittest.TestCase):
    def test_plan_example_total_and_per_unit(self):
        result = _landed()

        self.assertEqual(result["purchase_total_minor"], 500000)
        self.assertEqual(result["costs_total_minor"], 70000)
        self.assertEqual(result["total_landed_minor"], 570000)
        self.assertEqual(result["per_unit_minor"], 142500)
        self.assertTrue(result["is_complete"])
        self.assertEqual(result["unknown_costs"], [])
        self.assertEqual(result["formula_version"], FORMULA_VERSION)

    def test_per_unit_rounding_half_up(self):
        self.assertEqual(_landed(costs=_costs(other=5001))["per_unit_minor"], 142500)
        self.assertEqual(_landed(costs=_costs(other=5002))["per_unit_minor"], 142501)

    def test_breakdown_sums_to_costs_total(self):
        result = _landed()

        breakdown_costs = sum(result["breakdown"][field] for field in COST_FIELDS)
        self.assertEqual(breakdown_costs, result["costs_total_minor"])
        self.assertEqual(result["breakdown"]["purchase"], result["purchase_total_minor"])

    def test_all_zero_costs_equal_purchase(self):
        zero = {field: 0 for field in COST_FIELDS}

        result = _landed(costs=zero)

        self.assertEqual(result["total_landed_minor"], result["purchase_total_minor"])
        self.assertEqual(result["per_unit_minor"], 125000)

    def test_quantity_one_per_unit_equals_total(self):
        result = _landed(quantity=1, costs=_costs())

        self.assertEqual(result["per_unit_minor"], result["total_landed_minor"])

    def test_calculation_is_deterministic(self):
        self.assertEqual(_landed(), _landed())


class LandedCostInputTests(unittest.TestCase):
    def test_quantity_limits(self):
        self.assertTrue(_landed(quantity=1)["is_complete"])
        self.assertTrue(_landed(quantity=10_000)["is_complete"])
        for bad in (0, 10_001):
            with self.subTest(quantity=bad):
                with self.assertRaises(ValueError):
                    _landed(quantity=bad)

    def test_negative_float_bool_and_string_costs_are_rejected(self):
        for bad in (-1, 1.5, True, "100"):
            with self.subTest(value=bad):
                with self.assertRaises(ValueError):
                    _landed(costs=_costs(delivery=bad))

    def test_unit_price_must_be_positive_integer(self):
        for bad in (0, -5, True, 1.5):
            with self.subTest(value=bad):
                with self.assertRaises(ValueError):
                    _landed(unit_price_minor=bad)

    def test_costs_must_have_exactly_the_known_fields(self):
        missing = _costs()
        del missing["other"]
        with self.assertRaises(ValueError):
            _landed(costs=missing)
        with self.assertRaises(ValueError):
            _landed(costs=_costs(extra=1))

    def test_unsupported_currency_is_rejected(self):
        with self.assertRaises(ValueError):
            _landed(currency="RUB")

    def test_with_vat_is_not_implemented(self):
        with self.assertRaises(ValueError) as ctx:
            _landed(tax_mode="with_vat")
        self.assertIn("не реалізовано", str(ctx.exception))

    def test_unknown_tax_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            _landed(tax_mode="gross")

    def test_price_per_set_is_rejected_before_calculation(self):
        for value in ("set", "lot", None):
            with self.subTest(price_is_per=value):
                with self.assertRaises(ValueError):
                    _landed(price_is_per=value)


class UnknownCostTests(unittest.TestCase):
    def test_none_cost_makes_result_incomplete_and_never_zero(self):
        result = _landed(costs=_costs(delivery=None))

        self.assertFalse(result["is_complete"])
        self.assertIsNone(result["total_landed_minor"])
        self.assertIsNone(result["per_unit_minor"])
        self.assertIsNone(result["costs_total_minor"])
        self.assertEqual(result["unknown_costs"], ["delivery"])
        self.assertIsNone(result["breakdown"]["delivery"])
        self.assertEqual(result["purchase_total_minor"], 500000)

    def test_several_unknown_costs_listed_in_fixed_order(self):
        result = _landed(costs=_costs(other=None, delivery=None))

        self.assertEqual(result["unknown_costs"], ["delivery", "other"])


class SavingsFormulaTests(unittest.TestCase):
    def test_plan_example_saving_and_percent(self):
        result = _savings()

        self.assertEqual(result["status"], "calculated")
        self.assertEqual(result["saving_per_unit_minor"], 7500)
        self.assertEqual(result["saving_percent"], 5.0)
        self.assertEqual(result["basis"], BASIS)
        self.assertEqual(result["confidence"], "normal")
        self.assertIsNone(result["reason"])

    def test_percent_rounding_half_up_to_two_decimals(self):
        result = _savings(per_unit_minor=799, market_median_minor=800)

        self.assertEqual(result["saving_per_unit_minor"], 1)
        self.assertEqual(result["saving_percent"], 0.13)

    def test_negative_saving_is_shown_not_hidden(self):
        result = _savings(per_unit_minor=160000, market_median_minor=150000)

        self.assertEqual(result["status"], "calculated")
        self.assertEqual(result["saving_per_unit_minor"], -10000)
        self.assertEqual(result["saving_percent"], -6.67)

    def test_low_confidence_is_calculated_with_low_label(self):
        result = _savings(market_status="low_confidence")

        self.assertEqual(result["status"], "calculated")
        self.assertEqual(result["confidence"], "low")
        self.assertEqual(result["market_status"], "low_confidence")

    def test_normal_status_has_normal_confidence(self):
        self.assertEqual(_savings(market_status="normal")["confidence"], "normal")


class SavingsMarketTests(unittest.TestCase):
    def test_insufficient_market_data_gives_not_enough(self):
        result = _savings(market_status="insufficient_data")

        self.assertEqual(result["status"], "not_enough_data")
        self.assertEqual(result["reason"], "insufficient_market_data")

    def test_missing_median_gives_not_enough(self):
        result = _savings(market_median_minor=None)

        self.assertEqual(result["status"], "not_enough_data")
        self.assertEqual(result["reason"], "no_market_median")

    def test_unknown_market_status_is_rejected(self):
        for bad in ("unknown", "NORMAL", "", None):
            with self.subTest(status=bad):
                with self.assertRaises(ValueError):
                    _savings(market_status=bad)

    def test_zero_negative_bool_float_string_median_are_rejected(self):
        for bad in (0, -150000, True, 150000.0, "150000"):
            with self.subTest(median=bad):
                with self.assertRaises(ValueError):
                    _savings(market_median_minor=bad)


class SavingsLandedCostTests(unittest.TestCase):
    def test_incomplete_landed_cost_gives_not_enough(self):
        result = _savings(per_unit_minor=None)

        self.assertEqual(result["status"], "not_enough_data")
        self.assertEqual(result["reason"], "incomplete_landed_cost")

    def test_zero_negative_bool_float_per_unit_are_rejected(self):
        for bad in (0, -1, True, 142500.0):
            with self.subTest(per_unit=bad):
                with self.assertRaises(ValueError):
                    _savings(per_unit_minor=bad)

    def test_incomplete_cost_takes_precedence_over_missing_median(self):
        result = _savings(per_unit_minor=None, market_median_minor=None)

        self.assertEqual(result["reason"], "incomplete_landed_cost")


class SavingsCurrencyTests(unittest.TestCase):
    def test_unsupported_offer_currency_is_rejected(self):
        with self.assertRaises(ValueError):
            _savings(offer_currency="RUB", market_currency="RUB")

    def test_unsupported_market_currency_is_rejected(self):
        with self.assertRaises(ValueError):
            _savings(market_currency="RUB")

    def test_different_currencies_are_rejected_without_conversion(self):
        with self.assertRaises(ValueError):
            _savings(offer_currency="UAH", market_currency="USD")

    def test_equal_allowed_currencies_are_accepted(self):
        self.assertEqual(_savings(offer_currency="USD", market_currency="USD")["status"], "calculated")

    def test_currency_error_takes_precedence_over_missing_per_unit(self):
        with self.assertRaises(ValueError):
            _savings(offer_currency="RUB", per_unit_minor=None)


class ResultStructureTests(unittest.TestCase):
    def test_both_outcomes_have_identical_keys(self):
        calculated = _savings()
        not_enough = _savings(per_unit_minor=None)

        self.assertEqual(set(calculated), RESULT_KEYS)
        self.assertEqual(set(not_enough), RESULT_KEYS)

    def test_not_enough_has_explicit_none_fields(self):
        result = _savings(market_median_minor=None)

        for key in ("saving_per_unit_minor", "saving_percent", "basis", "confidence"):
            self.assertIsNone(result[key], key)
        self.assertEqual(result["market_status"], "normal")

    def test_basis_is_present_only_for_calculated(self):
        self.assertEqual(_savings()["basis"], BASIS)
        self.assertIsNone(_savings(per_unit_minor=None)["basis"])

    def test_savings_is_deterministic(self):
        self.assertEqual(_savings(), _savings())


class NoDatabaseChangeTests(unittest.TestCase):
    def test_functions_do_not_change_offers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "app.db"
            init_db(path)
            conn = connect(path)
            try:
                add_manual_offer(conn, {
                    "source_name": "Supplier A",
                    "size": "385/65 R22.5",
                    "price": "1250",
                    "currency": "UAH",
                    "quantity": "4",
                    "condition": "new",
                    "brand": "Michelin",
                    "model": "X Multi",
                    "listing_id": "F009-1",
                })
                before = conn.execute("SELECT * FROM offers ORDER BY id").fetchall()

                _savings()
                _landed()

                self.assertEqual(before, conn.execute("SELECT * FROM offers ORDER BY id").fetchall())
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
