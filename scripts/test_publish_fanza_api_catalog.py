import json
import tempfile
import unittest
from pathlib import Path

from datetime import datetime, timezone

from scripts.publish_fanza_api_catalog import (
    HOLD_RE,
    current_jst_date,
    image_path_identifier,
    is_replaceable_orphan_page,
    normalize_api_detail_page,
    normalize_actresses,
    normalize_legacy_site_copy,
    publication_batch,
    performer_catalog_id,
    serialize_catalog,
)


class PublicationBatchTests(unittest.TestCase):
    def test_publication_date_uses_japan_timezone_after_utc_midnight(self):
        utc_time = datetime(2026, 12, 25, 15, 30, tzinfo=timezone.utc)
        self.assertEqual(current_jst_date(utc_time).isoformat(), "2026-12-26")

    def test_publication_date_rejects_naive_datetime(self):
        with self.assertRaises(ValueError):
            current_jst_date(datetime(2026, 12, 26, 0, 30))

    def test_api_image_path_identifier_uses_parent_folder(self):
        self.assertEqual(
            image_path_identifier("https://pics.dmm.co.jp/digital/video/apiimage00999/apiimage00999pl.jpg"),
            "apiimage00999",
        )

    def test_returns_all_eligible_records_above_old_cap(self):
        eligible = list(range(125))
        self.assertEqual(publication_batch(eligible), eligible)
        self.assertGreater(len(publication_batch(eligible)), 30)

    def test_single_performer_works_are_prioritized_without_dropping_multi_performer_works(self):
        eligible = [
            ("2027-01-02", "multi-new", {"actresses": [{"name": "A"}, {"name": "B"}]}, set()),
            ("2027-01-01", "solo-old", {"actresses": [{"name": "C"}]}, set()),
            ("2027-01-03", "solo-new", {"actresses": [{"name": "D"}]}, set()),
            ("2027-01-04", "multi-old", {"actresses": [{"name": "E"}, {"name": "F"}]}, set()),
        ]
        ordered = publication_batch(eligible)
        self.assertEqual(
            [row[1] for row in ordered],
            ["solo-new", "solo-old", "multi-new", "multi-old"],
        )
        self.assertEqual(len(ordered), len(eligible))

    def test_title_keywords_do_not_create_publication_holds(self):
        examples = "近親関係 学生設定 逮捕 薬物 強制 支配 BEST 総集編 完全版 コンプリート コレクション"
        self.assertEqual(HOLD_RE, {})
        self.assertFalse(any(pattern.search(examples) for pattern in HOLD_RE.values()))

    def test_empty_batch_stays_empty(self):
        self.assertEqual(publication_batch([]), [])

    def test_multiple_api_performers_are_preserved_and_deduplicated(self):
        source = [
            {"name": "出演者A", "id": "100"},
            {"name": "出演者B", "id": "200"},
            {"name": "出演者A", "id": "100"},
        ]
        self.assertEqual(
            normalize_actresses(source),
            [{"name": "出演者A", "id": "100"}, {"name": "出演者B", "id": "200"}],
        )

    def test_performer_id_collision_falls_back_to_stable_name_id(self):
        existing = {"fanza-123": {"id": "fanza-123", "name": "別の出演者"}}
        performer_id = performer_catalog_id("123", "新しい出演者", existing)
        self.assertEqual(
            performer_id,
            "fanza-name-" + __import__("hashlib").sha256("新しい出演者".encode("utf-8")).hexdigest()[:16],
        )

    def test_performer_name_is_sufficient_when_api_id_is_missing(self):
        self.assertEqual(
            normalize_actresses([{"name": "出演者A"}]),
            [{"name": "出演者A", "id": ""}],
        )

    def test_missing_performer_names_are_rejected(self):
        self.assertIsNone(normalize_actresses([]))
        self.assertIsNone(normalize_actresses([{"id": "100"}]))
        self.assertIsNone(normalize_actresses([None]))

    def test_catalog_serialization_is_one_valid_json_document(self):
        source = {"version": "test", "works": []}
        serialized = serialize_catalog(source)
        self.assertEqual(json.loads(serialized), source)
        self.assertTrue(serialized.endswith("\n"))

    def test_api_detail_page_labels_do_not_claim_maker_verification(self):
        source = (
            '<meta name="description" content="メーカー公式情報を照合して整理した詳細ページ。">'
            '<meta property="og:description" content="メーカー公式情報を照合して整理した詳細ページ。">'
            '<div class="eyebrow">VERIFIED WORK INFORMATION</div>'
            '<a id="detailSource">メーカー公式の個別商品情報を確認 ↗</a>'
        )
        result = normalize_api_detail_page(source)
        self.assertIn("FANZA/DMM商品情報APIから取得した商品情報", result)
        self.assertNotIn("メーカー公式個別ページの追加照合は未実施", result)
        self.assertIn("FANZA API PRODUCT INFORMATION", result)
        self.assertIn("FANZA/DMM商品情報APIのデータを確認", result)
        self.assertNotIn("VERIFIED WORK INFORMATION", result)


    def test_legacy_performer_copy_uses_api_source_and_publication_language(self):
        source = (
            '<meta property="og:description" content="出演者の公式出典と個別商品ページ確認済みの関連作品。">'
            '<h2>照合済みの個別作品</h2>'
            '<p>現在、掲載基準を満たす個別商品ページ確認済み作品はありません。未確認作品を推測で表示していません。</p>'
        )
        result = normalize_legacy_site_copy(source)
        self.assertNotIn("公式出典", result)
        self.assertNotIn("照合済み", result)
        self.assertNotIn("個別商品ページ確認済み", result)
        self.assertIn("FANZA/DMM商品情報API", result)
        self.assertIn("掲載作品", result)
        self.assertIn("現在、掲載中の作品はありません。", result)

    def test_legacy_site_copy_removes_maker_verification_claims(self):
        source = (
            "メーカー公式確認済み"
            "｜公式個別商品ページ確認済み"
            "｜メーカー公式の個別商品情報を確認 ↗"
            "｜メーカー公式の個別商品ページを優先し、作品名、出演者、品番、発売日、収録時間などを照合します。"
        )
        result = normalize_legacy_site_copy(source)
        self.assertNotIn("メーカー公式確認済み", result)
        self.assertNotIn("公式個別商品ページ確認済み", result)
        self.assertNotIn("メーカー公式の個別商品情報を確認", result)
        self.assertIn("FANZA/DMM商品情報API", result)

    def test_matching_empty_orphan_shell_can_be_regenerated(self):
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "work-demo123.html"
            page.write_text(
                '<link rel="canonical" href="https://annainin.github.io/yoru-no-sakuhin-annai/work-demo123.html">'
                '<title>Demo Work｜作品詳細｜夜の作品案内所</title>'
                '<h1 id="detailTitle">作品情報</h1><dl id="detailSpecs"></dl>'
                '<section id="detailPurchase"></section><div id="relatedGrid"></div>'
                '<small>権利確認前の画像は掲載していません</small>',
                encoding="utf-8",
            )
            self.assertTrue(is_replaceable_orphan_page(page, "work-demo123", "Demo Work"))

    def test_page_for_different_title_is_not_replaceable(self):
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "work-demo123.html"
            page.write_text(
                '<link rel="canonical" href="https://annainin.github.io/yoru-no-sakuhin-annai/work-demo123.html">'
                '<title>Other Work｜作品詳細｜夜の作品案内所</title>'
                '<h1 id="detailTitle">作品情報</h1><dl id="detailSpecs"></dl>'
                '<section id="detailPurchase"></section><div id="relatedGrid"></div>'
                '<small>権利確認前の画像は掲載していません</small>',
                encoding="utf-8",
            )
            self.assertFalse(is_replaceable_orphan_page(page, "work-demo123", "Demo Work"))

    def test_page_with_nonmatching_canonical_is_not_replaceable(self):
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "work-demo123.html"
            page.write_text(
                '<link rel="canonical" href="https://example.com/other.html">'
                '<title>Demo Work｜作品詳細｜夜の作品案内所</title>'
                '<h1 id="detailTitle">作品情報</h1><dl id="detailSpecs"></dl>'
                '<section id="detailPurchase"></section><div id="relatedGrid"></div>'
                '<small>権利確認前の画像は掲載していません</small>',
                encoding="utf-8",
            )
            self.assertFalse(is_replaceable_orphan_page(page, "work-demo123", "Demo Work"))


if __name__ == "__main__":
    unittest.main()
