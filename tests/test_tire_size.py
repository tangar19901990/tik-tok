import unittest

from app.tire_size import parse_tire_size, parse_tire_size_parts


class TireSizeTests(unittest.TestCase):
    def test_common_spellings_map_to_one_canonical_form(self):
        for raw in ("385/65 R22.5", "385 65 22.5", "385/65R22.5", "385/65r22.5", "  385/65 R22.5  "):
            with self.subTest(raw=raw):
                self.assertEqual(parse_tire_size(raw), "385/65 R22.5")

    def test_comma_and_hyphen_variants_are_accepted(self):
        for raw in ("385/65R22,5", "385-65-R22.5", "385/65 r 22,5", "385/65 R22,50", "385/65 R22.50"):
            with self.subTest(raw=raw):
                self.assertEqual(parse_tire_size(raw), "385/65 R22.5")

    def test_agricultural_prefix_is_kept_in_canonical_form(self):
        self.assertEqual(parse_tire_size("VF 620/70 R26"), "VF 620/70 R26")
        self.assertEqual(parse_tire_size("vf620/70r26"), "VF 620/70 R26")

    def test_integer_rim_stays_integer_and_is_a_separate_key(self):
        self.assertEqual(parse_tire_size("315/80 R22"), "315/80 R22")
        self.assertNotEqual(parse_tire_size("315/80 R22"), parse_tire_size("315/80 R22.5"))

    def test_load_and_speed_indices_are_parsed_but_not_part_of_key(self):
        parts = parse_tire_size_parts("385/65 R22.5 158L")

        self.assertEqual(parts["canonical"], "385/65 R22.5")
        self.assertEqual(parts["load_index"], "158")
        self.assertEqual(parts["speed_index"], "L")

    def test_lt_and_tl_suffixes_are_part_of_key(self):
        self.assertEqual(parse_tire_size("385/65R22.5 LT"), "385/65 R22.5 LT")
        self.assertEqual(parse_tire_size("385/65 R22.5TL"), "385/65 R22.5 TL")
        self.assertNotEqual(parse_tire_size("385/65 R22.5 LT"), parse_tire_size("385/65 R22.5"))

    def test_suffix_and_load_together(self):
        parts = parse_tire_size_parts("385/65 R22.5 LT 158K")

        self.assertEqual(parts["canonical"], "385/65 R22.5 LT")
        self.assertEqual(parts["suffix"], "LT")
        self.assertEqual(parts["speed_index"], "K")

    def test_parts_expose_numeric_fields(self):
        parts = parse_tire_size_parts("385/65 R22.5")

        self.assertEqual(parts["width_mm"], 385)
        self.assertEqual(parts["aspect"], 65)
        self.assertEqual(parts["rim"], 22.5)
        self.assertIsNone(parts["suffix"])

    def test_unrecognised_text_is_rejected(self):
        for raw in ("", "abc", "385/65", "38/65 R22.5", "385/65 R22.25", "385,65 R22.5", "385/65 R22.5 XYZ"):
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
