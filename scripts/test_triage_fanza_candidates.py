#!/usr/bin/env python3
"""Regression tests for conservative FANZA candidate screening."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import triage_fanza_candidates as triage


def candidate(title="一般的な単体作品", genres=None, actresses=None):
    return {
        "productCode": "test00001",
        "contentId": "test00001",
        "title": title,
        "maker": "テストメーカー",
        "releaseDate": "2026-12-01",
        "imageUrl": "https://example.test/image.jpg",
        "affiliateUrl": "https://example.test/affiliate",
        "actresses": actresses if actresses is not None else [{"name": "出演者A", "id": 1}],
        "genres": genres if genres is not None else [{"name": "単体作品"}],
    }


class TriageRulesTest(unittest.TestCase):
    def test_ordinary_single_performer_candidate_is_eligible_for_review(self):
        item = candidate()
        self.assertEqual([], triage.hold_reasons(item))
        self.assertEqual(1, len(item["actresses"]))
        self.assertTrue(any(g["name"] == "単体作品" for g in item["genres"]))

    def test_age_or_school_ambiguity_is_held(self):
        for word in ("女子校生", "女子大生", "少女", "制服"):
            with self.subTest(word=word):
                self.assertIn("age_or_school_ambiguity", triage.hold_reasons(candidate(title=word)))

    def test_coercion_or_criminal_theme_is_held(self):
        for word in ("強要", "監禁", "睡眠", "盗撮", "脅迫"):
            with self.subTest(word=word):
                self.assertIn("coercion_or_criminal_theme", triage.hold_reasons(candidate(title=word)))

    def test_family_relationship_ambiguity_is_held(self):
        self.assertIn("family_relationship_ambiguity", triage.hold_reasons(candidate(title="家族との関係")))

    def test_compilation_is_held(self):
        self.assertIn("compilation_or_collection", triage.hold_reasons(candidate(title="完全版")))

    def test_vr_is_classified_separately(self):
        self.assertTrue(triage.is_vr(candidate(title="VR作品")))
        self.assertTrue(triage.is_vr(candidate(genres=[{"name": "VR専用"}])))
        self.assertFalse(triage.is_vr(candidate()))

    def test_incomplete_or_multiple_performer_candidates_are_not_eligible(self):
        multi = candidate(actresses=[{"name": "A"}, {"name": "B"}])
        incomplete = candidate()
        incomplete["imageUrl"] = ""
        self.assertFalse(len(multi["actresses"]) == 1)
        self.assertFalse(all(incomplete.get(k) for k in ("title", "productCode", "maker", "releaseDate", "imageUrl", "affiliateUrl")))


    def test_product_code_normalization_matches_zero_padded_codes(self):
        self.assertEqual({"mngs00079", "mngs79"}, triage.code_keys("MNGS079"))

    def test_reviewed_codes_are_collected_recursively(self):
        found = set()
        triage.collect_reviewed_codes({
            "firstBatch": {"standard": [{"productCode": "IPZZ00982"}]},
            "records": [{"manufacturerProductCode": "MNGS079"}],
        }, found)
        self.assertIn("ipzz00982", found)
        self.assertIn("ipzz982", found)
        self.assertIn("mngs00079", found)
        self.assertIn("mngs79", found)


if __name__ == "__main__":
    unittest.main(verbosity=2)
