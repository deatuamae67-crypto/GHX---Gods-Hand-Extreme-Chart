import unittest
from ghx_split_verify_records import verify_records

class VerifyRecords(unittest.TestCase):
    def test_duplicates_and_streams(self):
        records = [b"a", b"a", b"b", b""]
        count, digest = verify_records(iter(records), iter(records), max_records=4)
        self.assertEqual(count, 4)
        self.assertEqual(len(digest), 64)
        self.assertNotEqual(digest, verify_records([b"a", b"b", b"a", b""], [b"a", b"b", b"a", b""], max_records=4)[1])

    def test_mismatch(self):
        for other in ([b"b", b"a"], [b"a"], [b"a", b"b", b"b"]):
            with self.assertRaises(ValueError):
                verify_records([b"a", b"b"], other, max_records=4)

    def test_budgets(self):
        with self.assertRaises(ValueError):
            verify_records([b"a"], [b"a"], max_records=0)
        with self.assertRaises(ValueError):
            verify_records([b"ab"], [b"ab"], max_records=1, max_record_bytes=1)
        with self.assertRaises(TypeError):
            verify_records(["a"], ["a"], max_records=1)
        self.assertEqual(verify_records([], [], max_records=0)[0], 0)

    def test_unambiguous_framing(self):
        a = [b"ab", b"c"]
        b = [b"a", b"bc"]
        self.assertNotEqual(verify_records(a, a, max_records=2)[1],
                            verify_records(b, b, max_records=2)[1])
