import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fanza_review_state import collect_blocked_codes, code_keys


class ReviewStateTest(unittest.TestCase):
    def test_pending_and_unverified_records_are_not_blocked(self):
        result = collect_blocked_codes({
            "records": [
                {"productCode": "TEST00001", "reviewStatus": "official_page_check_pending"},
                {"productCode": "TEST00002", "verificationStatus": "api_candidate_only"},
            ]
        })
        self.assertEqual(set(), result["published"])
        self.assertEqual(set(), result["safety_hold"])

    def test_published_records_are_blocked(self):
        result = collect_blocked_codes({
            "items": [{"productCode": "IPZZ00982", "publicationStatus": "published_in_catalog"}]
        })
        self.assertIn("ipzz00982", result["published"])
        self.assertIn("ipzz982", result["published"])

    def test_explicit_editorial_holds_are_persistently_blocked(self):
        result = collect_blocked_codes({
            "records": [
                {"productCode": "MNGS00079", "reviewStatus": "editorial_hold_consent_review"},
                {"productCode": "PRED00871", "publicationHoldReason": "編集方針により保留"},
            ]
        })
        self.assertIn("mngs00079", result["safety_hold"])
        self.assertIn("pred00871", result["safety_hold"])
        self.assertNotIn("mngs79", result["published"])

    def test_nested_records_inherit_explicit_parent_hold(self):
        result = collect_blocked_codes({
            "reviewStatus": "editorial_hold",
            "records": [{"productCode": "HOLD00001"}],
        })
        self.assertIn("hold00001", result["safety_hold"])

    def test_code_normalization(self):
        self.assertEqual({"mngs00079", "mngs79"}, code_keys("MNGS00079"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
