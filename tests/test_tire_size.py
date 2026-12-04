import unittest

from app.tire_size import parse_tire_size


class TireSizeTests(unittest.TestCase):
    def test_common_spellings_map_to_one_canonical_form(self):
        for raw in ("385/65 R22.5", "385 65 22.5", "385/65R22.5", "385/65r22.5", "  385/65 R22.5  "):
            with self.subTest(raw=raw):
                self.assertEqual(parse_tire_size(raw), "385/65 R22.5")

    def test_agricultural_prefix_is_kept_in_canonical_form(self):
        self.assertEqual(parse_tire_size("VF 620/70 R26"), "VF 620/70 R26")
        self.assertEqual(parse_tire_size("vf620/70r26"), "VF 620/70 R26")

    def test_integer_rim_stays_integer(self):
        self.assertEqual(parse_tire_size("315/80 R22"), "315/80 R22")

    def test_unrecognised_text_is_rejected(self):
        for raw in ("", "abc", "385/65", "385/65 R22.25", "38/65 R22.5"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_tire_size(raw)

    def test_out_of_range_values_are_rejected(self):
        with self.assertRaises(ValueError):
            parse_tire_size("385/15 R22.5")
        with self.assertRaises(ValueError):
            parse_tire_size("385/65 R45")

    def test_non_string_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_tire_size(385)


if __name__ == "__main__":
    unittest.main()
