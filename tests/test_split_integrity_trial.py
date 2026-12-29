import unittest
from ghx_split_integrity_trial import block_digest,verify_block

class IntegrityTest(unittest.TestCase):
    def test_digest(self):
        data=b"block"
        digest=block_digest(1,data)
        self.assertEqual(verify_block(1,data,digest),data)
        for ordinal,payload in ((2,data),(1,b"Block"),(1,data+b"x")):
            with self.assertRaises(ValueError):
                verify_block(ordinal,payload,digest)
        with self.assertRaises(ValueError):
            verify_block(1,data,b"")
