import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_fanza_candidates import (API_MAX_OFFSET, ACTRESS_DISCOVERY_TIME_BUDGET_SECONDS,
                                    actress_discovery_time_remaining, actress_search_offsets,
                                    candidate_exclusion_codes, merge_actress_entities)


class CandidateExclusionTest(unittest.TestCase):
    def test_actress_search_paginates_up_to_five_hundred_profiles(self):
        self.assertEqual(actress_search_offsets(487), [1, 101, 201, 301, 401])
        self.assertEqual(actress_search_offsets(74), [1])
        self.assertEqual(actress_search_offsets("invalid"), [])

    def test_actress_search_page_limit_can_be_configured(self):
        self.assertEqual(actress_search_offsets(1000, page_size=50, max_profiles=120), [1, 51, 101])

    def test_default_actress_discovery_expands_to_seven_hundred_fifty_profiles(self):
        self.assertEqual(actress_search_offsets(1000), [1, 101, 201, 301, 401, 501, 601, 701])

    def test_actress_discovery_has_a_bounded_twelve_minute_budget(self):
        self.assertEqual(ACTRESS_DISCOVERY_TIME_BUDGET_SECONDS, 720)
        self.assertTrue(actress_discovery_time_remaining(100, now=99))
        self.assertFalse(actress_discovery_time_remaining(100, now=100))

    def test_current_api_offset_ceiling_is_5000(self):
        self.assertEqual(API_MAX_OFFSET, 5000)

    def test_catalog_and_published_records_are_excluded(self):
        codes = candidate_exclusion_codes(
            {"works": [{"productCode": "CAT00001"}]},
            {"records": [{"productCode": "PUB00002", "publicationStatus": "published_in_catalog"}]},
            {},
        )
        self.assertIn("cat00001", codes)
        self.assertIn("pub00002", codes)
        self.assertIn("pub2", codes)


    def test_actress_filtered_api_results_fill_missing_iteminfo_performers(self):
        merged = merge_actress_entities(
            [{"name": "既存出演者", "id": "100"}],
            [{"name": "API検索で特定した出演者", "id": "200"}],
        )
        self.assertEqual(
            merged,
            [
                {"name": "既存出演者", "id": "100"},
                {"name": "API検索で特定した出演者", "id": "200"},
            ],
        )

    def test_actress_merge_deduplicates_same_performer(self):
        merged = merge_actress_entities(
            [{"name": "出演者A", "id": "100"}],
            [{"name": "出演者A", "id": "100"}],
        )
        self.assertEqual(len(merged), 1)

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
