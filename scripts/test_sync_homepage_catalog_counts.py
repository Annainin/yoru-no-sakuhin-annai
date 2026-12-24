#!/usr/bin/env python3
"""Regression tests for post-rebase catalog and homepage count synchronization."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.sync_homepage_catalog_counts import sync


class SyncHomepageCatalogCountsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        catalog = {
            "works": [{"id": "work-a"}, {"id": "work-b"}, {"id": "work-c"}],
            "performers": [{"id": "actor-a"}, {"id": "actor-b"}],
            "description": "旧件数",
        }
        (self.root / "catalog.json").write_text(
            json.dumps(catalog, ensure_ascii=False), encoding="utf-8"
        )
        (self.root / "index.html").write_text(
            '<strong id="statWorks">251</strong>'
            '<strong id="statActors">202</strong>'
            '<p>掲載作品251件を掲載中</p>',
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_sync_updates_catalog_description_and_all_homepage_counts(self):
        self.assertEqual((3, 2), sync(self.root))
        catalog_text = (self.root / "catalog.json").read_text(encoding="utf-8")
        catalog = json.loads(catalog_text)
        homepage = (self.root / "index.html").read_text(encoding="utf-8")

        self.assertTrue(catalog_text.endswith("\n"))
        self.assertIn("掲載作品3件", catalog["description"])
        self.assertIn("出演者2名", catalog["description"])
        self.assertIn('<strong id="statWorks">3</strong>', homepage)
        self.assertIn('<strong id="statActors">2</strong>', homepage)
        self.assertIn("掲載作品3件", homepage)
        self.assertNotIn("251", homepage)
        self.assertNotIn("202", homepage)

    def test_sync_is_idempotent(self):
        sync(self.root)
        first_catalog = (self.root / "catalog.json").read_text(encoding="utf-8")
        first_homepage = (self.root / "index.html").read_text(encoding="utf-8")
        sync(self.root)
        self.assertEqual(first_catalog, (self.root / "catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(first_homepage, (self.root / "index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
