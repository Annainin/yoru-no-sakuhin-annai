"""Regression checks for affiliate-link safety and advertising disclosure in the client renderer."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.js").read_text(encoding="utf-8")


class AffiliateDisclosureTests(unittest.TestCase):
    def test_purchase_cta_uses_sponsored_nofollow_rel(self):
        self.assertRegex(
            APP,
            re.compile(
                r'<a class="purchase-button" href="\$\{esc\(purchaseHref\)\}"'
                r'[^>]*rel="sponsored nofollow noopener noreferrer"',
                re.S,
            ),
        )

    def test_purchase_section_discloses_advertising(self):
        self.assertIn('class="ad-label">広告・PR</span>', APP)
        self.assertIn("当サイトはアフィリエイト広告を利用しています", APP)

    def test_purchase_url_is_restricted_to_safe_https(self):
        self.assertIn("const purchaseHref=safeUrl(w.affiliateUrl||'')", APP)
        self.assertIn("w.affiliateUrl&&purchaseHref!=='#'", APP)
        self.assertRegex(APP, r"const safeUrl=u=>\{try\{const x=new URL\(u\);return x\.protocol==='https:'\?x\.href:'#'\}")

    def test_invalid_or_missing_purchase_url_hides_purchase_section(self):
        self.assertIn("purchase.classList.add('hidden');purchase.innerHTML=''", APP)


if __name__ == "__main__":
    unittest.main()
