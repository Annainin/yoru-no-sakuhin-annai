import unittest

from scripts.validate_fanza_publication_drafts import validate_drafts


def sample_draft():
    return {
        "productCode": "IPZZ871",
        "apiProductCode": "ipzz00871",
        "officialTitle": "Official title",
        "performer": "Performer",
        "releaseDate": "2026-08-11",
        "officialSourceUrl": "https://ideapocket.com/works/detail/IPZZ871",
        "imageUrl": "https://pics.dmm.co.jp/digital/video/ipzz00871/ipzz00871pl.jpg",
        "affiliateUrl": "https://al.fanza.co.jp/?lurl=https%3A%2F%2Fvideo.dmm.co.jp%2Fav%2Fcontent%2F%3Fid%3Dipzz00871&af_id=test-990&ch=api",
    }


class PublicationDraftValidationTests(unittest.TestCase):
    def payload(self):
        return {
            "draftCount": 1,
            "automaticPublication": False,
            "drafts": [sample_draft()],
        }

    def test_valid_draft_passes_cross_resource_checks(self):
        self.assertEqual(validate_drafts(self.payload()), [])

    def test_mismatched_affiliate_destination_is_rejected(self):
        payload = self.payload()
        payload["drafts"][0]["affiliateUrl"] = (
            "https://al.fanza.co.jp/?lurl=https%3A%2F%2Fvideo.dmm.co.jp"
            "%2Fav%2Fcontent%2F%3Fid%3Dipzz00810&af_id=test-990"
        )
        self.assertTrue(any("affiliate destination" in e for e in validate_drafts(payload)))

    def test_mismatched_jacket_image_is_rejected(self):
        payload = self.payload()
        payload["drafts"][0]["imageUrl"] = (
            "https://pics.dmm.co.jp/digital/video/ipzz00810/ipzz00810pl.jpg"
        )
        self.assertTrue(any("jacket image" in e for e in validate_drafts(payload)))

    def test_mismatched_product_code_is_rejected(self):
        payload = self.payload()
        payload["drafts"][0]["productCode"] = "IPZZ810"
        self.assertTrue(any("product code" in e for e in validate_drafts(payload)))

    def test_automatic_publication_must_stay_disabled(self):
        payload = self.payload()
        payload["automaticPublication"] = True
        self.assertTrue(any("automaticPublication" in e for e in validate_drafts(payload)))

    def test_draft_count_must_match(self):
        payload = self.payload()
        payload["draftCount"] = 2
        self.assertTrue(any("draftCount" in e for e in validate_drafts(payload)))


if __name__ == "__main__":
    unittest.main()
