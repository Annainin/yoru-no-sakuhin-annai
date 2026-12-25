#!/usr/bin/env python3
"""Regression tests for FANZA API-trust candidate screening."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import triage_fanza_candidates as triage


def candidate(title="一般的な単体作品", genres=None):
    return {
        "productCode": "test00001",
        "contentId": "test00001",
        "title": title,
        "maker": "テストメーカー",
        "releaseDate": "2026-12-01",
        "imageUrl": "https://example.test/image.jpg",
        "affiliateUrl": "https://example.test/affiliate",
        "actresses": [{"name": "出演者A", "id": 1}],
        "genres": genres if genres is not None else [{"name": "単体作品"}],
    }


class TriageRulesTest(unittest.TestCase):
    def test_ordinary_candidate_has_no_hold(self):
        self.assertEqual([], triage.hold_reasons(candidate()))

    def test_fictional_content_keywords_do_not_trigger_holds(self):
        words = ("女子校生", "女子大生", "少女", "制服", "強要", "監禁", "睡眠",
                 "盗撮", "脅迫", "家族との関係", "放尿", "肉便器")
        for word in words:
            with self.subTest(word=word):
                self.assertEqual([], triage.hold_reasons(candidate(title=word)))

    def test_compilation_remains_a_format_level_exclusion(self):
        self.assertIn("compilation_or_collection",
                      triage.hold_reasons(candidate(title="完全版")))

    def test_official_synopsis_content_words_do_not_trigger_holds(self):
        self.assertEqual([], triage.official_editorial_hold_reasons({
            "officialTitle": "新人デビュー",
            "officialDescription": "少女・監禁・家族というフィクション表現",
        }))

    def test_legacy_official_content_hold_does_not_override_api_trust(self):
        result = triage.apply_official_verification({}, {
            "publishable": True,
            "publicationHoldReason": "旧来の内容審査による保留",
            "officialSynopsis": "本人の抵抗を無視する描写",
        })
        self.assertTrue(result["publishable"])
        self.assertEqual([], result["editorialHoldReasons"])

    def test_vr_is_classified_separately(self):
        self.assertTrue(triage.is_vr(candidate(title="VR作品")))
        self.assertTrue(triage.is_vr(candidate(genres=[{"name": "VR専用"}])))
        self.assertFalse(triage.is_vr(candidate()))

    def test_code_normalization(self):
        self.assertEqual({"mngs00079", "mngs79"}, triage.code_keys("MNGS00079"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
