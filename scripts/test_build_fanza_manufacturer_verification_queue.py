#!/usr/bin/env python3
"""Tests for the manufacturer official-verification queue."""
import unittest
from scripts.build_fanza_manufacturer_verification_queue import build_report, code_keys


class ManufacturerQueueTests(unittest.TestCase):
    def test_code_normalization_handles_zero_padding_and_hyphens(self):
        self.assertIn("mngs79", code_keys("MNGS-00079"))

    def test_api_item_matches_verification_log_by_normalized_product_code(self):
        catalog = {"works": [{
            "verificationStatus": "fanza_api_item",
            "productCode": "mngs00079", "maker": "MOODYZ",
            "title": "作品", "releaseDate": "2026-11-03",
        }]}
        verification = {"records": [{
            "manufacturerProductCode": "MNGS-079",
            "verificationStatus": "official_maker_product_page",
            "officialUrl": "https://maker.example/works/MNGS079",
            "checkedAt": "2026-12-24",
            "verifiedFields": ["title", "performer"],
        }]}
        report = build_report(catalog, verification)
        self.assertEqual(1, report["summary"]["apiWorksMatchedToOfficialVerificationLog"])
        row = report["makers"][0]["candidates"][0]
        self.assertEqual("official_check_recorded", row["verificationQueueStatus"])

    def test_unmatched_api_item_is_prioritized_and_not_marked_verified(self):
        catalog = {"works": [
            {"verificationStatus": "fanza_api_item", "productCode": "aaa001",
             "maker": "Maker A", "releaseDate": "2026-10-01"},
            {"verificationStatus": "fanza_api_item", "productCode": "bbb001",
             "maker": "Maker B", "releaseDate": "2026-10-02"},
        ]}
        report = build_report(catalog, {"records": []})
        self.assertEqual("Maker B", report["makers"][0]["maker"])
        self.assertEqual("not_yet_matched", report["makers"][0]["candidates"][0]["verificationQueueStatus"])
        self.assertIsNone(report["makers"][0]["candidates"][0]["officialUrl"])

    def test_catalog_display_title_and_performer_ids_are_resolved(self):
        catalog = {
            "performers": [{"id": "performer-1", "name": "出演者A"}],
            "works": [{"verificationStatus": "fanza_api_item", "productCode": "aaa001",
                       "maker": "Maker", "displayTitle": "正式表示タイトル",
                       "performerIds": ["performer-1"]}],
        }
        row = build_report(catalog, {"records": []})["makers"][0]["candidates"][0]
        self.assertEqual("正式表示タイトル", row["title"])
        self.assertEqual(["出演者A"], row["performer"])

    def test_verification_records_outside_catalog_are_reported_separately(self):
        catalog = {"works": [{"verificationStatus": "fanza_api_item", "productCode": "aaa001", "maker": "Maker"}]}
        verification = {"records": [{"productCode": "bbb002", "maker": "Other",
                                     "verificationStatus": "official_maker_product_page"}]}
        report = build_report(catalog, verification)
        self.assertEqual(1, report["summary"]["verificationLogRecordsNotInCatalog"])
        self.assertEqual("bbb002", report["verificationLogRecordsNotInCatalog"][0]["productCode"])

    def test_official_catalog_rows_are_counted_separately_from_api_queue(self):
        catalog = {"works": [
            {"verificationStatus": "official_maker_product_page", "productCode": "IPVR396", "maker": "IDEAPOCKET"},
            {"verificationStatus": "fanza_api_item", "productCode": "other001", "maker": "Maker"},
        ]}
        verification = {"records": [{"productCode": "ipvr00396", "apiProductCode": "ipvr00396",
                                     "verificationStatus": "official_maker_product_page"}]}
        report = build_report(catalog, verification)
        self.assertEqual(1, report["summary"]["officialMakerVerifiedCatalogWorks"])
        self.assertEqual(1, report["summary"]["verificationLogRecordsMatchedToCatalog"])
        self.assertEqual(0, report["summary"]["verificationLogRecordsNotInCatalog"])
        self.assertEqual(1, report["summary"]["apiWorksNotMatchedToOfficialVerificationLog"])

    def test_non_api_items_are_counted_separately(self):
        catalog = {"works": [
            {"verificationStatus": "fanza_api_item", "productCode": "aaa001", "maker": "Maker"},
            {"verificationStatus": "official_maker_product_page", "productCode": "bbb001", "maker": "Maker"},
        ]}
        report = build_report(catalog, {"records": []})
        self.assertEqual(1, report["summary"]["apiOriginWorks"])
        self.assertEqual(1, report["summary"]["nonApiOrOfficialOriginWorks"])


if __name__ == "__main__":
    unittest.main()
