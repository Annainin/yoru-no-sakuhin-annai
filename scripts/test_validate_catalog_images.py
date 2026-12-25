import unittest

from scripts.validate_catalog import image_url_matches_product


class CatalogImageAssociationTests(unittest.TestCase):
    def test_exact_product_code_in_image_path(self):
        self.assertTrue(image_url_matches_product(
            "https://pics.dmm.co.jp/digital/video/mida846/mida846pl.jpg",
            "MIDA846",
        ))

    def test_zero_padded_image_code_is_accepted(self):
        self.assertTrue(image_url_matches_product(
            "https://pics.dmm.co.jp/digital/video/ipvr00396/ipvr00396pl.jpg",
            "IPVR396",
        ))

    def test_bod_image_suffix_is_accepted(self):
        self.assertTrue(image_url_matches_product(
            "https://pics.dmm.co.jp/mono/movie/adult/mida762bod/mida762bodpl.jpg",
            "MIDA762",
        ))

    def test_manufacturer_prefix_is_accepted_when_code_is_present(self):
        self.assertTrue(image_url_matches_product(
            "https://pics.dmm.co.jp/mono/movie/adult/h_346rebd1066/h_346rebd1066pl.jpg",
            "REBD-1066",
        ))

    def test_explicit_api_image_content_id_is_accepted(self):
        self.assertTrue(image_url_matches_product(
            "https://pics.dmm.co.jp/digital/video/apiimage00999/apiimage00999pl.jpg",
            "PRODUCT123",
            "PRODUCT123",
            "APIIMAGE00999",
        ))

    def test_api_image_path_id_is_accepted_when_api_product_id_differs(self):
        self.assertTrue(image_url_matches_product(
            "https://pics.dmm.co.jp/digital/video/apiimage00999/apiimage00999pl.jpg",
            "PRODUCT123",
            "PRODUCT123",
            None,
            "apiimage00999",
        ))

    def test_unrelated_image_path_is_rejected(self):
        self.assertFalse(image_url_matches_product(
            "https://pics.dmm.co.jp/digital/video/other00001/other00001pl.jpg",
            "MIDA846",
        ))

    def test_unsafe_image_url_is_rejected(self):
        self.assertFalse(image_url_matches_product(
            "http://pics.dmm.co.jp/digital/video/mida846/mida846pl.jpg",
            "MIDA846",
        ))


if __name__ == "__main__":
    unittest.main()
