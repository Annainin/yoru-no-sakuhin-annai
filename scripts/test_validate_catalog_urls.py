import unittest

from scripts.validate_catalog import is_safe_https_url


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


if __name__ == "__main__":
    unittest.main()
