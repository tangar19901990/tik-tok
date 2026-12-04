import unittest

from app.normalization import normalize_brand, normalize_model_key


class BrandTests(unittest.TestCase):
    def test_case_and_spaces_give_same_key(self):
        keys = {normalize_brand(raw)["brand_key"] for raw in ("Michelin", "MICHELIN", " michelin ")}

        self.assertEqual(keys, {"michelin"})

    def test_original_seller_value_is_kept(self):
        info = normalize_brand("  MICHELIN  ")

        self.assertEqual(info["brand_raw"], "MICHELIN")

    def test_synonym_from_dictionary_gives_canonical_display_and_key(self):
        info = normalize_brand("Bridgestone Corp")

        self.assertEqual(info["brand_key"], "bridgestone")
        self.assertEqual(info["brand"], "Bridgestone")
        self.assertEqual(info["brand_raw"], "Bridgestone Corp")

    def test_cyrillic_synonym_from_dictionary(self):
        self.assertEqual(normalize_brand("Мішлен")["brand_key"], "michelin")

    def test_unknown_brand_is_not_replaced(self):
        info = normalize_brand("Neverland Tires")

        self.assertEqual(info["brand"], "Neverland Tires")
        self.assertEqual(info["brand_key"], "neverlandtires")

    def test_unknown_brand_is_not_mapped_to_a_known_one(self):
        self.assertNotEqual(normalize_brand("Мішлен2")["brand_key"], "michelin")


class ModelKeyTests(unittest.TestCase):
    def test_spaces_hyphens_underscores_dots_and_case_are_ignored(self):
        keys = {normalize_model_key(raw) for raw in ("X Multi", "X-Multi", "x_multi", "XMULTI", "x.multi")}

        self.assertEqual(keys, {"xmulti"})

    def test_plus_sign_is_significant(self):
        self.assertNotEqual(normalize_model_key("Pro+"), normalize_model_key("Pro"))

    def test_digits_are_significant(self):
        self.assertNotEqual(normalize_model_key("XZE"), normalize_model_key("XZE2"))

    def test_no_fuzzy_matching(self):
        self.assertNotEqual(normalize_model_key("XMulti"), normalize_model_key("XMulti2"))


if __name__ == "__main__":
    unittest.main()
