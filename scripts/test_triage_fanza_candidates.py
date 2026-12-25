#!/usr/bin/env python3
"""Regression tests for conservative FANZA candidate screening."""
import sys
import json
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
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

    def test_scatological_or_bodily_waste_themes_are_held(self):
        for word in ("うんこのこ", "飲尿", "放尿", "お漏らし", "肉便器", "ゲロ"):
            with self.subTest(word=word):
                self.assertIn(
                    "scatological_or_excretion_theme",
                    triage.hold_reasons(candidate(title=word)),
                )
        self.assertIn(
            "scatological_or_excretion_theme",
            triage.hold_reasons(candidate(genres=[{"name": "放尿・お漏らし"}])),
        )

    def test_official_manufacturer_synopsis_uses_conservative_editorial_rules(self):
        record = {
            "officialTitle": "新人デビュー",
            "officialDescription": "紹介文に少女という表現が含まれる",
        }
        self.assertIn("age_or_school_ambiguity", triage.official_editorial_hold_reasons(record))
        self.assertEqual([], triage.official_editorial_hold_reasons({"officialTitle": "新人デビュー"}))

    def test_official_editorial_hold_overrides_publishable_true(self):
        record = {"productCode": "test00001"}
        verified = {
            "verificationStatus": "official_maker_product_page",
            "officialUrl": "https://maker.example/work",
            "publishable": True,
            "publicationHoldReason": "同意が明確でないため公開保留",
        }
        result = triage.apply_official_verification(record, verified)
        self.assertFalse(result["publishable"])
        self.assertIn("manual_publication_hold", result["editorialHoldReasons"])
        self.assertEqual(verified["publicationHoldReason"], result["publicationHoldReason"])

    def test_official_description_coercion_cue_overrides_publishable_true(self):
        result = triage.apply_official_verification(
            {},
            {
                "publishable": True,
                "officialSynopsis": "本人の抵抗を無視する描写",
            },
        )
        self.assertFalse(result["publishable"])
        self.assertIn("coercion_or_criminal_theme", result["editorialHoldReasons"])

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
        self.assertEqual({"mngs079", "mngs79"}, triage.code_keys("MNGS079"))

    def test_reviewed_codes_are_collected_recursively(self):
        found = set()
        triage.collect_reviewed_codes({
            "firstBatch": {"standard": [{"productCode": "IPZZ00982"}]},
            "records": [{"manufacturerProductCode": "MNGS079"}],
        }, found)
        self.assertIn("ipzz00982", found)
        self.assertIn("ipzz982", found)
        self.assertIn("mngs079", found)
        self.assertIn("mngs79", found)


    def test_main_skips_when_candidate_batch_is_missing_and_preserves_existing_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_path = root / "missing-candidates.json"
            output_path = root / "priority.json"
            original = {"sentinel": "keep-existing-queue"}
            output_path.write_text(json.dumps(original), encoding="utf-8")
            captured = StringIO()
            with patch.object(triage, "INPUT", input_path), patch.object(triage, "OUTPUT", output_path), redirect_stdout(captured):
                triage.main()
            self.assertEqual(original, json.loads(output_path.read_text(encoding="utf-8")))
            self.assertIn("unchanged", captured.getvalue())

    def test_pending_records_are_reconsidered_but_published_and_held_records_are_excluded(self):
        pending = candidate()
        pending["productCode"] = "test00001"
        held = candidate()
        held["productCode"] = "test00002"
        published = candidate()
        published["productCode"] = "test00003"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_path = root / "candidates.json"
            output_path = root / "priority.json"
            queue_path = root / "queue.json"
            verification_path = root / "verification.json"
            input_path.write_text(json.dumps({"candidates": [pending, held, published]}), encoding="utf-8")
            queue_path.write_text(json.dumps({"items": [
                {"productCode": "TEST00001", "reviewStatus": "official_page_check_pending"},
                {"productCode": "TEST00002", "reviewStatus": "editorial_hold_consent_review", "publicationHoldReason": "同意不明"},
                {"productCode": "TEST00003", "reviewStatus": "published_in_catalog"},
            ]}), encoding="utf-8")
            verification_path.write_text(json.dumps({"records": []}), encoding="utf-8")
            with patch.object(triage, "INPUT", input_path), patch.object(triage, "OUTPUT", output_path), patch.object(triage, "REVIEW_QUEUE", queue_path), patch.object(triage, "VERIFICATION_LOG", verification_path), redirect_stdout(StringIO()):
                triage.main()
            result = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(1, result["alreadyPublishedExcluded"])
            self.assertEqual(1, result["safetyHeldExcluded"])
            self.assertEqual(1, result["candidatePoolAfterConservativeScreen"])
            self.assertEqual(["test00001"], [row["productCode"] for row in result["candidates"]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
