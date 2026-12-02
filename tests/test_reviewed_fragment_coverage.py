import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source"))
from services.reviewed_fragment_coverage import coverage

class ReviewedFragmentCoverageTest(unittest.TestCase):
    def setUp(self):
        self.a = dict(status="reviewed", review_id="a", source_sha256="a"*64,
                      period=1, identity="home:4", start_second=1, end_second=4)
        self.b = dict(self.a, review_id="b", start_second=3, end_second=5)

    def test_overlap(self):
        result = coverage([self.a, self.b, self.a])
        self.assertEqual(result["observed_seconds"], 4)
        self.assertEqual(result["observed_intervals"], [[1,5]])

    def test_incompatible(self):
        for key,value in (("period",2),("source_sha256","b"*64),("identity","away:4"),("status","candidate_only")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                coverage([self.a, dict(self.b, **{key:value})])

    def test_gap_and_unknown(self):
        self.assertIsNone(coverage([]))
        self.assertEqual(coverage([self.a,dict(self.b,start_second=6,end_second=7)])["observed_seconds"],4)

    def test_conflicting_review_id(self):
        with self.assertRaises(ValueError):
            coverage([self.a, dict(self.a, end_second=9)])
        self.assertEqual(coverage([self.a, self.a])["observed_seconds"], 3)

    def test_boolean_bounds_rejected(self):
        for key, value in (("start_second", False), ("start_second", True), ("end_second", True)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                coverage([dict(self.a, **{key: value}, **({"start_second": 0} if key == "end_second" else {}))])
        self.assertEqual(coverage([dict(self.a, start_second=0, end_second=1)])["observed_seconds"], 1)

    def test_period_type_scope(self):
        for period in (True, False, 0, -1, 1.0, '1'):
            with self.subTest(period=period), self.assertRaises(ValueError):
                coverage([self.a, dict(self.b, period=period)])
        self.assertEqual(coverage([self.a, self.b])['observed_seconds'], 4)

    def test_invalid_review_scope_tokens(self):
        for key, value in (("review_id", True), ("review_id", " "), ("identity", False), ("identity", " "), ("source_sha256", "not-a-digest"), ("source_sha256", True)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                coverage([dict(self.a, **{key: value})])
        self.assertEqual(coverage([self.a, self.b])["review_ids"], ["a", "b"])

    def test_missing_interval_is_validation_error(self):
        for key in ('start_second', 'end_second'):
            row = dict(self.a)
            del row[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                coverage([row])

    def test_nonfinite_total(self):
        # Finite disjoint nonnegative intervals cannot overflow their enclosing span.
        a = dict(self.a, start_second=0, end_second=8e307)
        b = dict(self.b, start_second=9e307, end_second=1.7e308)
        self.assertLessEqual(coverage([a,b])['observed_seconds'], 1.7e308)
        for bound in (float('inf'), float('nan'), -float('inf')):
            with self.subTest(bound=bound), self.assertRaises(ValueError):
                coverage([dict(self.a, end_second=bound)])
