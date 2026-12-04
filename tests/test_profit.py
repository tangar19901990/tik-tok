import inspect
import unittest

from app import profit
from app.landed_cost import calculate_landed_cost
from app.profit import PROFIT_FORMULA_VERSION, calculate_profit

RESULT_KEYS = {
    "status", "currency", "sale_price_per_unit_minor", "sale_price_source",
    "total_invested_minor", "revenue_total_minor", "sale_fees_total_minor",
    "fixed_sale_costs_minor", "profit_minor", "roi_percent", "margin_percent",
    "break_even_price_per_unit_minor", "reason", "formula_version",
}

NUMERIC_NONE_FIELDS = (
    "sale_price_per_unit_minor", "sale_price_source", "total_invested_minor",
    "revenue_total_minor", "sale_fees_total_minor", "fixed_sale_costs_minor",
    "profit_minor", "roi_percent", "margin_percent", "break_even_price_per_unit_minor",
)

PLAN_COSTS = {
    "delivery": 30000,
    "buyer_fees": 10000,
    "payment_fees": 5000,
    "inspection": 0,
    "preparation": 20000,
    "other": 5000,
}


def _profit(**overrides):
    params = {
        "total_landed_minor": 570000,
        "quantity": 4,
        "landed_currency": "UAH",
        "sale_currency": "UAH",
        "sale_price_per_unit_minor": 160000,
        "sale_fee_per_unit_minor": 8000,
        "fixed_sale_costs_minor": 15000,
    }
    params.update(overrides)
    return calculate_profit(**params)


def _median_profit(**overrides):
    params = {
        "sale_price_per_unit_minor": None,
        "market_median_minor": 160000,
        "market_status": "normal",
        "market_currency": "UAH",
    }
    params.update(overrides)
    return _profit(**params)


class ProfitFormulaTests(unittest.TestCase):
    def test_plan_example_manual_price(self):
        result = _profit()
        self.assertEqual(result["status"], "calculated")
        self.assertEqual(result["revenue_total_minor"], 640000)
        self.assertEqual(result["sale_fees_total_minor"], 32000)
        self.assertEqual(result["total_invested_minor"], 570000)
        self.assertEqual(result["profit_minor"], 23000)
        self.assertEqual(result["roi_percent"], 4.04)
        self.assertEqual(result["margin_percent"], 3.59)
        self.assertEqual(result["break_even_price_per_unit_minor"], 154250)
        self.assertEqual(result["sale_price_source"], "manual")
        self.assertIsNone(result["reason"])
        self.assertEqual(result["formula_version"], PROFIT_FORMULA_VERSION)

    def test_margin_uses_gross_revenue_not_net_of_fees(self):
        result = _profit()
        self.assertEqual(result["margin_percent"], 3.59)
        self.assertNotEqual(result["margin_percent"], 3.78)

    def test_roi_uses_landed_cost_only_as_denominator(self):
        result = _profit()
        self.assertEqual(result["roi_percent"], round(23000 / 570000 * 100, 2))

    def test_roi_half_up_rounding_on_tie(self):
        result = _profit(
            total_landed_minor=4000, quantity=1, sale_price_per_unit_minor=4001,
            sale_fee_per_unit_minor=0, fixed_sale_costs_minor=0,
        )
        self.assertEqual(result["profit_minor"], 1)
        self.assertEqual(result["roi_percent"], 0.03)
        self.assertEqual(result["margin_percent"], 0.02)

    def test_negative_profit_manual_price(self):
        result = _profit(sale_price_per_unit_minor=150000)
        self.assertEqual(result["revenue_total_minor"], 600000)
        self.assertEqual(result["profit_minor"], -17000)
        self.assertEqual(result["roi_percent"], -2.98)
        self.assertEqual(result["margin_percent"], -2.83)

    def test_zero_profit(self):
        result = _profit(sale_price_per_unit_minor=154250)
        self.assertEqual(result["profit_minor"], 0)
        self.assertEqual(result["roi_percent"], 0.0)
        self.assertEqual(result["margin_percent"], 0.0)

    def test_zero_fees_and_costs_are_not_treated_as_missing(self):
        result = _profit(sale_fee_per_unit_minor=0, fixed_sale_costs_minor=0)
        self.assertEqual(result["status"], "calculated")
        self.assertEqual(result["sale_fees_total_minor"], 0)
        self.assertEqual(result["profit_minor"], 640000 - 570000)

    def test_revenue_is_price_times_full_quantity(self):
        result = _profit(quantity=10000, total_landed_minor=10000, sale_price_per_unit_minor=3,
                         sale_fee_per_unit_minor=0, fixed_sale_costs_minor=0)
        self.assertEqual(result["revenue_total_minor"], 30000)


class BreakEvenTests(unittest.TestCase):
    def test_break_even_price_example(self):
        self.assertEqual(_profit()["break_even_price_per_unit_minor"], 154250)

    def test_profit_is_non_negative_at_break_even_and_negative_below(self):
        at = _profit(sale_price_per_unit_minor=154250)
        below = _profit(sale_price_per_unit_minor=154249)
        self.assertEqual(at["profit_minor"], 0)
        self.assertLess(below["profit_minor"], 0)

    def test_break_even_rounds_up_to_minor_unit(self):
        result = _profit(total_landed_minor=570001, sale_price_per_unit_minor=154250)
        self.assertEqual(result["break_even_price_per_unit_minor"], 154251)
        self.assertEqual(result["profit_minor"], -1)
        at_new = _profit(total_landed_minor=570001, sale_price_per_unit_minor=154251)
        self.assertEqual(at_new["profit_minor"], 3)

    def test_break_even_does_not_depend_on_sale_price(self):
        low = _profit(sale_price_per_unit_minor=150000)
        high = _profit(sale_price_per_unit_minor=160000)
        self.assertEqual(low["break_even_price_per_unit_minor"], high["break_even_price_per_unit_minor"])

    def test_break_even_is_present_when_result_is_negative(self):
        result = _profit(sale_price_per_unit_minor=150000)
        self.assertEqual(result["break_even_price_per_unit_minor"], 154250)


class SalePriceSourceTests(unittest.TestCase):
    def test_median_used_when_price_is_none(self):
        result = _median_profit()
        self.assertEqual(result["status"], "calculated")
        self.assertEqual(result["sale_price_per_unit_minor"], 160000)
        self.assertEqual(result["sale_price_source"], "market_median")
        self.assertEqual(result["profit_minor"], 23000)

    def test_low_confidence_median_used(self):
        result = _median_profit(market_status="low_confidence")
        self.assertEqual(result["sale_price_source"], "market_median")

    def test_manual_price_needs_no_market_data(self):
        result = _profit(market_median_minor=None, market_status=None, market_currency=None)
        self.assertEqual(result["status"], "calculated")
        self.assertEqual(result["sale_price_source"], "manual")

    def test_manual_price_ignores_insufficient_status_and_median(self):
        result = _profit(market_median_minor=160000, market_status="insufficient_data", market_currency="UAH")
        self.assertEqual(result["status"], "calculated")
        self.assertEqual(result["sale_price_source"], "manual")

    def test_manual_price_ignores_invalid_market_arguments(self):
        for median in (0, -5, True, 1.5, "160000"):
            with self.subTest(median=median):
                result = _profit(market_median_minor=median, market_status="unknown", market_currency="RUB")
                self.assertEqual(result["status"], "calculated")
                self.assertEqual(result["sale_price_source"], "manual")

    def test_manual_price_different_from_median_uses_manual(self):
        result = _profit(sale_price_per_unit_minor=150000, market_median_minor=160000,
                         market_status="normal", market_currency="UAH")
        self.assertEqual(result["sale_price_source"], "manual")
        self.assertEqual(result["profit_minor"], -17000)


class NoSalePriceTests(unittest.TestCase):
    def assert_not_enough(self, result, reason):
        self.assertEqual(result["status"], "not_enough_data")
        self.assertEqual(result["reason"], reason)
        for field in NUMERIC_NONE_FIELDS:
            self.assertIsNone(result[field], field)

    def test_no_market_data_at_all_returns_no_sale_price(self):
        result = _profit(sale_price_per_unit_minor=None)
        self.assert_not_enough(result, "no_sale_price")

    def test_median_none_returns_no_sale_price(self):
        result = _median_profit(market_median_minor=None)
        self.assert_not_enough(result, "no_sale_price")

    def test_insufficient_data_returns_no_sale_price(self):
        result = _median_profit(market_status="insufficient_data")
        self.assert_not_enough(result, "no_sale_price")

    def test_missing_market_status_returns_no_sale_price(self):
        result = _median_profit(market_status=None)
        self.assert_not_enough(result, "no_sale_price")

    def test_missing_market_currency_returns_no_sale_price(self):
        result = _median_profit(market_currency=None)
        self.assert_not_enough(result, "no_sale_price")

    def test_all_market_arguments_missing_is_not_value_error(self):
        result = _profit(sale_price_per_unit_minor=None, market_median_minor=None,
                         market_status=None, market_currency=None)
        self.assert_not_enough(result, "no_sale_price")


class InvalidMarketDataTests(unittest.TestCase):
    def test_invalid_market_currency_raises(self):
        with self.assertRaises(ValueError):
            _median_profit(market_currency="USD")
        with self.assertRaises(ValueError):
            _median_profit(market_currency="RUB")

    def test_invalid_market_status_raises(self):
        with self.assertRaises(ValueError):
            _median_profit(market_status="unknown")

    def test_invalid_median_raises(self):
        for median in (0, -5, True, 1.5, "160000"):
            with self.subTest(median=median):
                with self.assertRaises(ValueError):
                    _median_profit(market_median_minor=median)


class ValidationTests(unittest.TestCase):
    def test_invalid_sale_price_raises(self):
        for price in (0, -1, True, 1.5, "160000"):
            with self.subTest(price=price):
                with self.assertRaises(ValueError):
                    _profit(sale_price_per_unit_minor=price)

    def test_invalid_fee_raises(self):
        for fee in (-1, True, 1.5, "8000"):
            with self.subTest(fee=fee):
                with self.assertRaises(ValueError):
                    _profit(sale_fee_per_unit_minor=fee)

    def test_invalid_fixed_costs_raises(self):
        for fixed in (-1, True, 1.5, "15000"):
            with self.subTest(fixed=fixed):
                with self.assertRaises(ValueError):
                    _profit(fixed_sale_costs_minor=fixed)

    def test_invalid_total_landed_raises(self):
        for total in (0, -1, True, 1.5, "570000"):
            with self.subTest(total=total):
                with self.assertRaises(ValueError):
                    _profit(total_landed_minor=total)

    def test_quantity_bounds(self):
        self.assertEqual(_profit(quantity=1, total_landed_minor=1, sale_price_per_unit_minor=2,
                                 sale_fee_per_unit_minor=0, fixed_sale_costs_minor=0)["status"], "calculated")
        self.assertEqual(_profit(quantity=10000, total_landed_minor=1, sale_price_per_unit_minor=2,
                                 sale_fee_per_unit_minor=0, fixed_sale_costs_minor=0)["status"], "calculated")
        for quantity in (0, 10001, True, 1.0, "4"):
            with self.subTest(quantity=quantity):
                with self.assertRaises(ValueError):
                    _profit(quantity=quantity)

    def test_invalid_currency_raises(self):
        with self.assertRaises(ValueError):
            _profit(sale_currency="RUB", landed_currency="RUB")
        with self.assertRaises(ValueError):
            _profit(landed_currency="RUB")

    def test_currency_mismatch_raises_even_with_manual_price(self):
        with self.assertRaises(ValueError):
            _profit(sale_currency="USD")

    def test_currency_check_precedes_incomplete_landed_cost(self):
        with self.assertRaises(ValueError):
            _profit(sale_currency="USD", total_landed_minor=None)


class IncompleteInputTests(unittest.TestCase):
    def test_total_landed_none_returns_incomplete(self):
        result = _profit(total_landed_minor=None)
        self.assertEqual(result["status"], "not_enough_data")
        self.assertEqual(result["reason"], "incomplete_landed_cost")
        self.assertIsNone(result["profit_minor"])
        self.assertIsNone(result["break_even_price_per_unit_minor"])

    def test_incomplete_landed_precedes_no_sale_price(self):
        result = _profit(total_landed_minor=None, sale_price_per_unit_minor=None,
                         market_median_minor=None, market_status=None, market_currency=None)
        self.assertEqual(result["reason"], "incomplete_landed_cost")

    def test_fee_none_returns_unknown_sale_costs(self):
        result = _profit(sale_fee_per_unit_minor=None)
        self.assertEqual(result["status"], "not_enough_data")
        self.assertEqual(result["reason"], "unknown_sale_costs")
        self.assertIsNone(result["sale_fees_total_minor"])
        self.assertIsNone(result["profit_minor"])

    def test_fixed_costs_none_returns_unknown_sale_costs(self):
        result = _profit(fixed_sale_costs_minor=None)
        self.assertEqual(result["reason"], "unknown_sale_costs")
        self.assertIsNone(result["fixed_sale_costs_minor"])

    def test_unknown_costs_never_substituted_with_zero(self):
        result = _profit(fixed_sale_costs_minor=None)
        self.assertNotEqual(result.get("profit_minor"), 640000 - 32000 - 570000)


class ContractTests(unittest.TestCase):
    def test_calculated_and_not_enough_have_same_keys(self):
        calculated = _profit()
        not_enough = _profit(total_landed_minor=None)
        self.assertEqual(set(calculated), RESULT_KEYS)
        self.assertEqual(set(not_enough), RESULT_KEYS)

    def test_deterministic(self):
        self.assertEqual(_profit(), _profit())

    def test_no_partial_sale_parameter(self):
        params = inspect.signature(calculate_profit).parameters
        self.assertNotIn("sale_quantity", params)
        self.assertNotIn("sale_fraction", params)

    def test_no_percent_fee_parameter(self):
        params = inspect.signature(calculate_profit).parameters
        self.assertFalse(any("percent" in name for name in params))

    def test_module_has_no_database_access(self):
        self.assertNotIn("sqlite3", vars(profit))


class LandedCostIntegrationTests(unittest.TestCase):
    def test_total_landed_from_f009_feeds_profit(self):
        landed = calculate_landed_cost(
            unit_price_minor=125000, quantity=4, costs=PLAN_COSTS, currency="UAH",
        )
        result = _profit(total_landed_minor=landed["total_landed_minor"])
        self.assertEqual(landed["total_landed_minor"], 570000)
        self.assertEqual(result["profit_minor"], 23000)
        self.assertEqual(result["total_invested_minor"], landed["total_landed_minor"])


if __name__ == "__main__":
    unittest.main()
