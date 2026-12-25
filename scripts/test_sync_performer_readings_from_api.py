import unittest
from unittest.mock import patch

from scripts import sync_performer_readings_from_api as sync


class PerformerReadingSyncTests(unittest.TestCase):
    def test_normalize_name_only_normalizes_width_and_spaces(self):
        self.assertEqual(sync.normalize_name(" ＪＵＬＩＡ "), "julia")
        self.assertEqual(sync.normalize_name("石川 澪"), sync.normalize_name("石川澪"))

    def test_katakana_ruby_is_converted_to_hiragana(self):
        self.assertEqual(sync.to_hiragana("カエデカレン"), "かえでかれん")

    def test_accepts_exact_match_only(self):
        payload = {
            "result": {
                "status": "200",
                "actress": [
                    {"name": "石川澪", "ruby": "イシカワミオ"},
                    {"name": "石川澪子", "ruby": "イシカワミオコ"},
                ],
            }
        }
        with patch.object(sync.urllib.request, "urlopen") as mocked:
            import json
            from io import BytesIO
            mocked.return_value.__enter__.return_value = BytesIO(
                json.dumps(payload).encode("utf-8")
            )
            self.assertEqual(sync.lookup_reading("石川澪"), "いしかわみお")

    def test_conflicting_exact_readings_are_rejected(self):
        payload = {
            "result": {
                "status": "200",
                "actress": [
                    {"name": "同名", "ruby": "どうめい"},
                    {"name": "同名", "ruby": "おなじなまえ"},
                ],
            }
        }
        with patch.object(sync.urllib.request, "urlopen") as mocked:
            import json
            from io import BytesIO
            mocked.return_value.__enter__.return_value = BytesIO(
                json.dumps(payload).encode("utf-8")
            )
            self.assertEqual(sync.lookup_reading("同名"), "")


if __name__ == "__main__":
    unittest.main()
