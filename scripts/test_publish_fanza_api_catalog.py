import unittest

from scripts.publish_fanza_api_catalog import publication_batch


class PublicationBatchTests(unittest.TestCase):
    def test_returns_all_eligible_records_above_old_cap(self):
        eligible = list(range(125))
        self.assertEqual(publication_batch(eligible), eligible)
        self.assertGreater(len(publication_batch(eligible)), 30)

    def test_empty_batch_stays_empty(self):
        self.assertEqual(publication_batch([]), [])


if __name__ == "__main__":
    unittest.main()
