import unittest

from app.evaluate_retrieval import QUERIES
from app.workflow import INDEX
from app.retrieval import TfidfIndex


class TestRetrieval(unittest.TestCase):
    def test_expected_top_hit(self):
        for query, expected in QUERIES:
            with self.subTest(query=query):
                hit = INDEX.search(query, 1)[0]
                self.assertEqual(hit.document_id, expected)
                self.assertGreater(hit.score, 0)
                self.assertLessEqual(hit.score, 1)

    def test_no_match_returns_empty(self):
        self.assertEqual(INDEX.search("zzzxxyy"), [])

    def test_tie_breaker_and_limit(self):
        index = TfidfIndex({"b":"same word", "a":"same word"})
        self.assertEqual([hit.document_id for hit in index.search("same", 1)], ["a"])
