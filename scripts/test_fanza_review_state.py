import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fanza_review_state import collect_blocked_codes, code_keys


class ReviewStateTest(unittest.TestCase):
    def test_pending_and_unverified_records_are_not_blocked(self):
        result = collect_blocked_codes({"records": [
            {"productCode": "TEST00001", "reviewStatus": "official_page_check_pending"},
            {"productCode": "TEST00002", "verificationStatus": "api_candidate_only"},
        ]})
        self.assertEqual(set(), result["published"])
        self.assertEqual(set(), result["safety_hold"])

    def test_published_records_are_blocked(self):
        result = collect_blocked_codes({"items": [
            {"productCode": "IPZZ00982", "publicationStatus": "published_in_catalog"}
        ]})
        self.assertIn("ipzz00982", result["published"])
        self.assertIn("ipzz982", result["published"])

    def test_legacy_content_holds_do_not_block_api_candidates(self):
        result = collect_blocked_codes({"records": [
            {"productCode": "MNGS00079", "reviewStatus": "editorial_hold_consent_review"},
            {"productCode": "PRED00871", "publicationHoldReason": "旧来の編集保留"},
        ]})
        self.assertEqual(set(), result["safety_hold"])
        self.assertEqual(set(), result["published"])

    def test_nested_legacy_holds_do_not_block_child_records(self):
        result = collect_blocked_codes({
            "reviewStatus": "editorial_hold",
            "records": [{"productCode": "HOLD00001"}],
        })
        self.assertEqual(set(), result["safety_hold"])
        self.assertEqual(set(), result["published"])

    def test_published_parent_state_propagates_to_children(self):
        result = collect_blocked_codes({
            "publicationStatus": "published_in_catalog",
            "records": [{"productCode": "CHILD00001"}],
        })
        self.assertIn("child00001", result["published"])

    def test_code_normalization(self):
        self.assertEqual({"mngs00079", "mngs79"}, code_keys("MNGS00079"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
