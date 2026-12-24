"""Regression checks for work jacket image rendering and safe fallbacks."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.js").read_text(encoding="utf-8")


class WorkImageRenderingTests(unittest.TestCase):
    def test_work_cards_render_https_safe_jacket_images(self):
        self.assertIn('safeUrl(w.imageUrl)', APP)
        self.assertIn('class="work-jacket"', APP)
        self.assertIn('loading="lazy"', APP)

    def test_work_cards_have_placeholder_when_image_is_missing(self):
        self.assertIn("OFFICIAL DATA", APP)
        self.assertIn("画像準備中", APP)
        self.assertIn("w.imageUrl?", APP)

    def test_detail_page_uses_safe_image_url_and_descriptive_alt(self):
        self.assertIn("safeUrl(currentWork.imageUrl)", APP)
        self.assertIn('class="detail-jacket"', APP)
        self.assertIn("のジャケット画像", APP)

    def test_sample_images_are_filtered_through_safe_url(self):
        self.assertIn("sampleImages.filter(u=>safeUrl(u)!=='#')", APP)
        self.assertIn("sampleImages.slice(0,12)", APP)


if __name__ == "__main__":
    unittest.main()
