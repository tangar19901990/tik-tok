import unittest

from app.offer_validation import (
    OfferValidationError,
    parse_condition,
    parse_currency,
    parse_price,
    parse_quantity,
    parse_url,
    validate_offer,
)


def _valid(**overrides):
    data = {
        "source_name": "Supplier A",
        "size": "385/65 R22.5",
        "price": "1 250,50",
        "currency": "грн",
        "quantity": "4",
        "condition": "нова",
        "brand": "Michelin",
        "model": "X Multi",
    }
    data.update(overrides)
    return data


class PriceQuantityTests(unittest.TestCase):
    def test_price_is_stored_in_minor_units(self):
        self.assertEqual(parse_price("1250"), 125000)
        self.assertEqual(parse_price("1 250,50"), 125050)
        self.assertEqual(parse_price("1250.5"), 125050)
        self.assertEqual(parse_price("1\u00a0250,00"), 125000)

    def test_invalid_price_is_rejected(self):
        for raw in ("-1", "0", "abc", "1,250.50", "1250,555", ""):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_price(raw)

    def test_quantity_must_be_positive_integer(self):
        self.assertEqual(parse_quantity("2"), 2)
        for raw in ("0", "1.5", "-1", "", "abc"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_quantity(raw)


class CurrencyConditionUrlTests(unittest.TestCase):
    def test_currency_aliases_and_codes(self):
        self.assertEqual(parse_currency("грн"), "UAH")
        self.assertEqual(parse_currency("usd"), "USD")
        self.assertEqual(parse_currency("€"), "EUR")

    def test_unknown_currency_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_currency("RUB")

    def test_known_condition_has_no_warning(self):
        self.assertEqual(parse_condition("б/у"), ("used_uninspected", None))
        self.assertEqual(parse_condition("б/у з перевіркою"), ("used_inspected", None))
        self.assertEqual(parse_condition("каркас"), ("carcass_only", None))

    def test_unrecognised_condition_becomes_unknown_with_warning(self):
        condition, warning = parse_condition("дивна штука")
        self.assertEqual(condition, "unknown")
        self.assertIsNotNone(warning)

    def test_only_http_urls_are_accepted(self):
        self.assertEqual(parse_url("https://example.com/item/1"), "https://example.com/item/1")
        for raw in ("ftp://example.com/x", "javascript:alert(1)", "https://"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_url(raw)


class ValidateOfferTests(unittest.TestCase):
    def test_valid_offer_is_normalized(self):
        clean, warnings = validate_offer(_valid(url=" https://example.com/a ", listing_id="ABC-1"))

        self.assertEqual(clean["size_normalized"], "385/65 R22.5")
        self.assertEqual(clean["size_raw"], "385/65 R22.5")
        self.assertEqual(clean["price_minor"], 125050)
        self.assertEqual(clean["currency"], "UAH")
        self.assertEqual(clean["quantity"], 4)
        self.assertEqual(clean["condition"], "new")
        self.assertEqual(clean["price_is_per"], "unit")
        self.assertEqual(clean["source_url"], "https://example.com/a")
        self.assertEqual(clean["source_listing_id"], "ABC-1")
        self.assertEqual(warnings, [])

    def test_all_errors_are_reported_at_once(self):
        with self.assertRaises(OfferValidationError) as ctx:
            validate_offer({"condition": "нова", "brand": "X", "model": "Y"})

        fields = {error["field"] for error in ctx.exception.errors}
        self.assertTrue({"source_name", "size", "price", "currency", "quantity"} <= fields)

    def test_title_or_brand_and_model_is_required(self):
        with self.assertRaises(OfferValidationError) as ctx:
            validate_offer(_valid(brand="Michelin", model=""))

        self.assertIn("title", {error["field"] for error in ctx.exception.errors})

    def test_title_alone_is_enough(self):
        clean, _ = validate_offer(_valid(brand="", model="", title="Michelin X Multi 385/65 R22.5"))
        self.assertEqual(clean["title_raw"], "Michelin X Multi 385/65 R22.5")

    def test_unknown_condition_is_stored_as_unknown_with_warning(self):
        clean, warnings = validate_offer(_valid(condition="щось інше"))

        self.assertEqual(clean["condition"], "unknown")
        self.assertEqual(len(warnings), 1)

    def test_invalid_price_per_is_rejected(self):
        with self.assertRaises(OfferValidationError) as ctx:
            validate_offer(_valid(price_is_per="kg"))

        self.assertIn("price_is_per", {error["field"] for error in ctx.exception.errors})

    def test_price_per_set_is_accepted(self):
        clean, _ = validate_offer(_valid(price_is_per="set"))
        self.assertEqual(clean["price_is_per"], "set")

    def test_text_longer_than_limit_is_rejected(self):
        with self.assertRaises(OfferValidationError) as ctx:
            validate_offer(_valid(source_name="x" * 101))

        self.assertIn("source_name", {error["field"] for error in ctx.exception.errors})


if __name__ == "__main__":
    unittest.main()
