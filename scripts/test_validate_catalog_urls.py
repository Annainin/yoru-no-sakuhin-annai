import unittest

from scripts.validate_catalog import (
    api_content_id_matches,
    has_expected_canonical,
    is_safe_https_url,
    normalized_product_code_keys,
)


class SafeHttpsUrlTests(unittest.TestCase):
    def test_accepts_valid_https_urls(self):
        for value in (
            "https://example.com/path",
            "https://example.com:443/path",
            "https://[2001:db8::1]/image.jpg",
        ):
            with self.subTest(value=value):
                self.assertTrue(is_safe_https_url(value))

    def test_rejects_non_https_or_incomplete_urls(self):
        for value in ("", None, "http://example.com", "https:///missing-host"):
            with self.subTest(value=value):
                self.assertFalse(is_safe_https_url(value))

    def test_rejects_embedded_credentials(self):
        self.assertFalse(is_safe_https_url("https://user:pass@example.com/path"))

    def test_rejects_malformed_or_out_of_range_ports(self):
        for value in ("https://example.com:bad/path", "https://example.com:70000/path"):
            with self.subTest(value=value):
                self.assertFalse(is_safe_https_url(value))

    def test_rejects_whitespace_in_hostname(self):
        self.assertFalse(is_safe_https_url("https://exa mple.com/path"))

    def test_product_code_normalization_detects_zero_padding_variants(self):
        self.assertEqual({"mngs079", "mngs79"}, normalized_product_code_keys("MNGS079"))
        self.assertEqual({"ipzz00982", "ipzz982"}, normalized_product_code_keys("IPZZ00982"))
        self.assertEqual({"abc123"}, normalized_product_code_keys("ABC123"))

    def test_api_source_and_affiliate_destination_match_content_id(self):
        source = "https://video.dmm.co.jp/av/content/?id=sample001"
        affiliate = (
            "https://al.fanza.co.jp/?lurl="
            "https%3A%2F%2Fvideo.dmm.co.jp%2Fav%2Fcontent%2F%3Fid%3Dsample001"
            "&af_id=trusted-001&ch=api"
        )
        self.assertTrue(api_content_id_matches(source, affiliate, "sample001"))

    def test_api_source_and_affiliate_destination_reject_mismatched_ids(self):
        source = "https://video.dmm.co.jp/av/content/?id=sample001"
        affiliate = (
            "https://al.fanza.co.jp/?lurl="
            "https%3A%2F%2Fvideo.dmm.co.jp%2Fav%2Fcontent%2F%3Fid%3Dother002"
            "&af_id=trusted-001&ch=api"
        )
        self.assertFalse(api_content_id_matches(source, affiliate, "sample001"))
        self.assertFalse(api_content_id_matches(source, affiliate, ""))

    def test_canonical_link_matches_expected_page_url(self):
        html = '<link rel="canonical" href="https://example.com/work-a.html">'
        self.assertTrue(has_expected_canonical(html, "https://example.com/work-a.html"))

    def test_canonical_link_rejects_wrong_or_missing_url(self):
        self.assertFalse(has_expected_canonical(
            '<link rel="canonical" href="https://example.com/other.html">',
            "https://example.com/work-a.html",
        ))
        self.assertFalse(has_expected_canonical(
            '<title>Missing canonical</title>',
            "https://example.com/work-a.html",
        ))

    def test_canonical_link_attribute_order_does_not_matter(self):
        html = '<link href="https://example.com/work-a.html" rel="canonical">'
        self.assertTrue(has_expected_canonical(html, "https://example.com/work-a.html"))


if __name__ == "__main__":
    unittest.main()
