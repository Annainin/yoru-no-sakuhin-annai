import json
import unittest

from scripts.publish_fanza_api_catalog import publication_batch, serialize_catalog


class PublicationBatchTests(unittest.TestCase):
    def test_returns_all_eligible_records_above_old_cap(self):
        eligible = list(range(125))
        self.assertEqual(publication_batch(eligible), eligible)
        self.assertGreater(len(publication_batch(eligible)), 30)

    def test_empty_batch_stays_empty(self):
        self.assertEqual(publication_batch([]), [])

    def test_catalog_serialization_is_one_valid_json_document(self):
        source = {"version": "test", "works": []}
        serialized = serialize_catalog(source)
        self.assertEqual(json.loads(serialized), source)
        self.assertTrue(serialized.endswith("\\n"))


if __name__ == "__main__":
    unittest.main()
