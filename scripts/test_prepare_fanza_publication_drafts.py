import unittest
import os

from scripts.prepare_fanza_publication_drafts import build_drafts, code_keys, is_eligible, is_secure_official_url, is_secure_https_url, resolve_format_label
from scripts.triage_fanza_candidates import find_verified_record, collect_reviewed_codes

# Importing the format checker for pure matching tests must not need live API credentials.
os.environ.setdefault("DMM_API_ID", "test")
os.environ.setdefault("DMM_AFFILIATE_ID", "test")
from scripts.check_fanza_candidate_formats import code_keys as format_code_keys
from scripts.fetch_fanza_candidates import code_keys as candidate_code_keys, collect_catalog_codes, collect_known_codes


class PublicationDraftTests(unittest.TestCase):
    def test_candidate_code_normalization_handles_zero_padding_and_hyphens(self):
        self.assertIn("mngs79", candidate_code_keys("MNGS-00079"))
        self.assertIn("mngs79", candidate_code_keys("mngs00079"))

    def test_catalog_exclusion_uses_product_content_and_image_codes(self):
        catalog = {"works": [{
            "productCode": "MNGS079",
            "imageContentId": "mngs00079",
        }]}
        existing = collect_catalog_codes(catalog)
        self.assertTrue(candidate_code_keys("mngs00079").intersection(existing))
        self.assertTrue(candidate_code_keys("MNGS079").intersection(existing))

    def test_review_queue_and_verification_codes_are_excluded_recursively(self):
        queue = {"firstBatch": {"standard": [{"productCode": "MNGS079"}]}}
        verification = {"records": [{"manufacturerProductCode": "MNGS079"}]}
        known = collect_known_codes(queue, verification)
        self.assertTrue(candidate_code_keys("mngs00079").intersection(known))

    def test_format_lookup_matches_zero_padded_manufacturer_code(self):
        candidate_keys = format_code_keys("mngs00079")
        dvd_keys = format_code_keys("MNGS079")
        self.assertIn("mngs79", candidate_keys)
        self.assertIn("mngs79", dvd_keys)
        self.assertTrue(candidate_keys.intersection(dvd_keys))

    def test_zero_padded_api_code_matches_official_code(self):
        self.assertIn("pred890", code_keys("pred00890"))
        self.assertIn("pred890", code_keys("PRED890"))

    def test_triage_preserves_verification_across_zero_padding(self):
        candidate = {"productCode": "mngs00079", "contentId": "mngs00079"}
        verified = [{
            "productCode": "MNGS079", "manufacturerProductCode": "MNGS079",
            "verificationStatus": "official_maker_product_page", "publishable": True,
        }]
        self.assertEqual(find_verified_record(candidate, verified), verified[0])

    def test_reviewed_code_collection_includes_content_id_and_image_aliases(self):
        found = set()
        collect_reviewed_codes({
            "contentId": "mngs00079",
            "imageContentId": "MNGS-079",
            "officialProductCode": "MNGS079",
        }, found)
        self.assertIn("mngs79", found)

    def test_triage_verification_match_uses_image_content_id_alias(self):
        candidate = {"imageContentId": "mngs00079"}
        verified = [{
            "imageContentId": "MNGS-079",
            "verificationStatus": "official_maker_product_page",
            "publishable": True,
        }]
        self.assertIs(find_verified_record(candidate, verified), verified[0])


    def test_published_catalog_item_is_not_drafted(self):
        verified = {
            "productCode": "pred00890", "manufacturerProductCode": "PRED890",
            "verificationStatus": "official_maker_product_page", "publishable": True,
            "remainingChecks": [], "publicationStatus": "published_in_catalog",
        }
        self.assertFalse(is_eligible(verified))

    def test_held_item_is_not_drafted(self):
        verified = {
            "verificationStatus": "official_maker_product_page", "publishable": False,
            "remainingChecks": [], "publicationHoldReason": "hold",
        }
        self.assertFalse(is_eligible(verified))

    def test_official_api_cid_verified_and_editorially_cleared_status_is_eligible(self):
        verified = {
            "verificationStatus": "official_maker_product_page_api_cid_verified_editorial_cleared",
            "officialUrl": "https://maker.example/works/123",
            "publishable": True, "remainingChecks": [], "publicationHoldReason": "",
        }
        self.assertTrue(is_eligible(verified))

    def test_official_api_cid_verified_status_still_requires_editorial_clearance(self):
        verified = {
            "verificationStatus": "official_maker_product_page_api_cid_verified_editorial_cleared",
            "officialUrl": "https://maker.example/works/123",
            "publishable": True, "remainingChecks": ["editorial review"],
            "publicationHoldReason": "",
        }
        self.assertFalse(is_eligible(verified))

    def test_unrecognized_product_status_is_not_eligible(self):
        verified = {
            "verificationStatus": "third_party_product_page",
            "officialUrl": "https://example.com/product",
            "publishable": True, "remainingChecks": [],
        }
        self.assertFalse(is_eligible(verified))

    def test_official_status_without_official_url_is_not_eligible(self):
        verified = {
            "verificationStatus": "official_maker_product_page",
            "publishable": True, "remainingChecks": [],
        }
        self.assertFalse(is_eligible(verified))

    def test_official_source_url_must_use_https(self):
        self.assertTrue(is_secure_official_url("https://maker.example/works/123"))
        self.assertFalse(is_secure_official_url("http://maker.example/works/123"))
        self.assertFalse(is_secure_official_url("javascript:alert(1)"))
        self.assertFalse(is_secure_official_url("https://user:pass@maker.example/works/123"))

    def test_image_and_affiliate_resources_must_use_https(self):
        self.assertTrue(is_secure_https_url("https://example.com/resource"))
        self.assertFalse(is_secure_https_url("http://example.com/resource"))
        self.assertFalse(is_secure_https_url("//example.com/resource"))
        self.assertFalse(is_secure_https_url("data:text/html,unsafe"))

    def test_official_format_note_fills_missing_queue_format_label(self):
        queue_record = {}
        verification_record = {
            "formatNote": "公開対象形式はアフィリエイトリンクと一致するダウンロード＋ストリーミングのみ。"
        }
        self.assertEqual(
            resolve_format_label(queue_record, verification_record),
            "ダウンロード＋ストリーミング",
        )

    def test_format_label_stays_conservative_without_exact_official_format(self):
        queue_record = {}
        verification_record = {"formatNote": "公式ページでDVD発売日と収録時間を確認。"}
        self.assertEqual(resolve_format_label(queue_record, verification_record), "配信")

    def test_cleared_unpublished_candidate_becomes_draft_only(self):
        queue = {"records": [{
            "productCode": "new00123", "apiProductCode": "new00123",
            "manufacturerProductCode": "NEW123", "maker": "Maker",
            "imageUrl": "https://example.com/image.jpg",
            "affiliateUrl": "https://example.com/affiliate",
            "formatCandidate": "配信",
        }]}
        verification = {"records": [{
            "productCode": "new00123", "manufacturerProductCode": "NEW123",
            "verificationStatus": "official_maker_product_page", "publishable": True,
            "remainingChecks": [], "officialTitle": "Official title",
            "performer": "Performer", "maker": "Maker", "releaseDate": "2026-12-01",
            "officialUrl": "https://maker.example/works/NEW123",
            "verifiedFields": ["title", "performer"],
        }]}
        catalog = {"works": []}
        drafts = build_drafts(queue, verification, catalog)
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["draftStatus"], "awaiting_human_review")
        self.assertIn("自動公開は禁止", drafts[0]["publicationGate"])


    def test_insecure_candidate_image_or_affiliate_link_is_not_drafted(self):
        verification = {"records": [{
            "productCode": "new00123", "manufacturerProductCode": "NEW123",
            "verificationStatus": "official_maker_product_page", "publishable": True,
            "remainingChecks": [], "officialTitle": "Official title",
            "performer": "Performer", "releaseDate": "2026-12-01",
            "officialUrl": "https://maker.example/works/NEW123",
        }]}
        for field in ("imageUrl", "affiliateUrl"):
            queue = {"records": [{
                "productCode": "new00123", "maker": "Maker",
                "imageUrl": "https://example.com/image.jpg",
                "affiliateUrl": "https://example.com/affiliate",
            }]}
            queue["records"][0][field] = "http://example.com/insecure"
            with self.subTest(field=field):
                self.assertEqual(build_drafts(queue, verification, {"works": []}), [])

    def test_insecure_optional_performer_source_is_not_drafted(self):
        queue = {"records": [{
            "productCode": "new00123", "maker": "Maker",
            "imageUrl": "https://example.com/image.jpg",
            "affiliateUrl": "https://example.com/affiliate",
        }]}
        verification = {"records": [{
            "productCode": "new00123", "verificationStatus": "official_maker_product_page",
            "publishable": True, "remainingChecks": [], "officialTitle": "Title",
            "performer": "Name", "releaseDate": "2026-12-01",
            "officialUrl": "https://maker.example/works/NEW123",
            "performerUrl": "http://maker.example/actress/123",
        }]}
        self.assertEqual(build_drafts(queue, verification, {"works": []}), [])

    def test_grouped_review_queue_batches_are_supported(self):
        queue = {"firstBatch": {"standard": [{
            "productCode": "new00123", "manufacturerProductCode": "NEW123",
            "maker": "Maker", "imageUrl": "https://example.com/image.jpg",
            "affiliateUrl": "https://example.com/affiliate",
        }]}}
        verification = {"records": [{
            "productCode": "new00123", "manufacturerProductCode": "NEW123",
            "verificationStatus": "official_maker_product_page", "publishable": True,
            "remainingChecks": [], "officialTitle": "Official title",
            "performer": "Performer", "releaseDate": "2026-12-01",
            "officialUrl": "https://maker.example/works/NEW123",
        }]}
        self.assertEqual(len(build_drafts(queue, verification, {"works": []})), 1)

    def test_draft_matching_uses_content_and_image_code_aliases(self):
        queue = {"records": [{
            "imageContentId": "new00042",
            "maker": "Maker", "imageUrl": "https://example.com/image.jpg",
            "affiliateUrl": "https://example.com/affiliate",
        }]}
        verification = {"records": [{
            "contentId": "NEW-042", "manufacturerProductCode": "NEW042",
            "verificationStatus": "official_maker_product_page", "publishable": True,
            "remainingChecks": [], "officialTitle": "Title", "performer": "Name",
            "releaseDate": "2026-12-01", "officialUrl": "https://maker.example",
        }]}
        drafts = build_drafts(queue, verification, {"works": []})
        self.assertEqual(len(drafts), 1)

    def test_duplicate_verification_rows_produce_only_one_draft(self):
        queue = {"records": [{
            "productCode": "new00123", "manufacturerProductCode": "NEW123",
            "imageUrl": "https://example.com/image.jpg",
            "affiliateUrl": "https://example.com/affiliate",
        }]}
        base = {
            "verificationStatus": "official_maker_product_page", "publishable": True,
            "remainingChecks": [], "officialTitle": "Title", "performer": "Name",
            "releaseDate": "2026-12-01", "officialUrl": "https://maker.example/NEW123",
        }
        verification = {"records": [
            dict(base, productCode="new00123"),
            dict(base, manufacturerProductCode="NEW-123"),
        ]}
        drafts = build_drafts(queue, verification, {"works": []})
        self.assertEqual(len(drafts), 1)

    def test_catalog_duplicate_is_excluded_by_image_content_id_alias(self):
        queue = {"records": [{
            "contentId": "new00042", "manufacturerProductCode": "NEW042",
            "imageUrl": "https://example.com/image.jpg",
            "affiliateUrl": "https://example.com/affiliate",
        }]}
        verification = {"records": [{
            "productCode": "new00042", "manufacturerProductCode": "NEW042",
            "verificationStatus": "official_maker_product_page", "publishable": True,
            "remainingChecks": [], "officialTitle": "Title", "performer": "Name",
            "releaseDate": "2026-12-01", "officialUrl": "https://maker.example",
        }]}
        catalog = {"works": [{"imageContentId": "NEW-042"}]}
        self.assertEqual(build_drafts(queue, verification, catalog), [])

    def test_catalog_duplicate_is_excluded_by_manufacturer_code(self):
        queue = {"records": [{
            "productCode": "pred00890", "manufacturerProductCode": "PRED890",
            "imageUrl": "https://example.com/image.jpg",
            "affiliateUrl": "https://example.com/affiliate",
        }]}
        verification = {"records": [{
            "productCode": "pred00890", "manufacturerProductCode": "PRED890",
            "verificationStatus": "official_maker_product_page", "publishable": True,
            "remainingChecks": [], "officialTitle": "Title", "performer": "Name",
            "releaseDate": "2026-09-15", "officialUrl": "https://maker.example",
        }]}
        catalog = {"works": [{"productCode": "PRED890"}]}
        self.assertEqual(build_drafts(queue, verification, catalog), [])


if __name__ == "__main__":
    unittest.main()
