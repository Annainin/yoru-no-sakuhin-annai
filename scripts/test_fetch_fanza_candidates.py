import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_fanza_candidates import candidate_exclusion_codes


class CandidateExclusionTest(unittest.TestCase):
    def test_catalog_and_published_records_are_excluded(self):
        codes = candidate_exclusion_codes(
            {"works": [{"productCode": "CAT00001"}]},
            {"records": [{"productCode": "PUB00002", "publicationStatus": "published_in_catalog"}]},
            {},
        )
        self.assertIn("cat00001", codes)
        self.assertIn("pub00002", codes)
        self.assertIn("pub2", codes)

    def test_legacy_editorial_holds_do_not_suppress_candidates(self):
        codes = candidate_exclusion_codes(
            {"works": []},
            {"records": [
                {"productCode": "HOLD00001", "reviewStatus": "editorial_hold_coercion"},
                {"productCode": "PENDING00002", "publicationHoldReason": "旧方針による保留"},
            ]},
            {"records": [
                {"productCode": "VERIFY00003", "publicationHoldReason": "確認待ち"}
            ]},
        )
        self.assertNotIn("hold00001", codes)
        self.assertNotIn("pending00002", codes)
        self.assertNotIn("verify00003", codes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
