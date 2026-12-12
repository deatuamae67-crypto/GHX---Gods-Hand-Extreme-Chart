import hashlib
import random
import unittest
import explicit_id_profile_research as e


def fixture(n, k, kind):
    rng = random.Random(921)
    ids = list(range(k))
    while len(ids) < n:
        if kind == 'cycle':
            value = len(ids) % k
        elif kind == 'rare':
            value = rng.randrange(k) if rng.randrange(1000) == 0 else 0
        else:
            value = rng.randrange(k)
        ids.append(value)
    keys = [(0, b'[%d,1,0]' % i) for i in range(k)]
    raw = b''.join(e.REC.pack(0, len(keys[i][1])) + keys[i][1] for i in ids)
    return raw, ids, keys


class ExplicitProfile(unittest.TestCase):
    def test_widths(self):
        for k in (1, 2, 3, 5, 17, 257, 4096):
            raw, ids, keys = fixture(5003, k, 'rare')
            digest = hashlib.sha256(raw).digest()
            for wire, meta in e.candidates(raw):
                v = e.View(wire, len(raw))
                with self.assertRaises(ValueError):
                    v.record_at(0)
                self.assertEqual(v.verify(digest), digest)
                self.assertEqual(e.decode(wire, len(raw)), raw)
                self.assertEqual(meta['explicit_ids'], len(ids))
                self.assertEqual(meta['logical_id_bits'], len(ids) * max(1, (k - 1).bit_length()))
                for p in range(v.pages):
                    page = v.page(p)
                    self.assertEqual(len(page), (v.page_count(p) * v.width + 7) // 8)
                    self.assertEqual([e.id_at(page, i, v.width) for i in range(v.page_count(p))],
                                     ids[p * v.stride:p * v.stride + v.page_count(p)])
                for i in (0, len(ids)-1, min(v.stride, len(ids)-1), 255, 256):
                    self.assertEqual(v.record_at(i), keys[ids[i]])
                with self.assertRaises(IndexError):
                    v.record_at(len(ids))
                with self.assertRaises(ValueError):
                    v.verify(bytes(32))
                with self.assertRaises(ValueError):
                    v.record_at(0)

    def test_corruption(self):
        raw, _, _ = fixture(5003, 3, 'cycle')
        wire, _ = e.candidates(raw, (256,))[0]
        v = e.View(wire, len(raw))
        start = e.HEAD.size + e.HEAD.unpack_from(wire)[7]
        page_start = start + len(v.directory)
        for bad in (wire[:-1], wire+b'\0', b'BAD!'+wire[4:], wire[:4]+b'\0'+wire[5:],
                    wire[:start]+b'\1'+wire[start+1:], wire[:page_start]+b'\xff'+wire[page_start+1:]):
            with self.assertRaises(ValueError):
                e.decode(bad, len(raw))
        with self.assertRaises(ValueError):
            e.inflate(e.zlib.compress(b'12345'), 4)
        with self.assertRaises(ValueError):
            e.inflate(e.zlib.compress(b'12345')+b'x', 5)

    def test_raw_padding_and_invalid_id(self):
        raw, _, _ = fixture(3, 3, 'cycle')
        wire, _ = e.candidates(raw, (256,))[0]
        self.assertEqual(wire[-2], 0)
        for last in (wire[-1] | 128, wire[-1] | 3):
            with self.assertRaises(ValueError):
                e.decode(wire[:-1]+bytes([last]), len(raw))
        raw, _, _ = fixture(4097, 4097, 'cycle')
        self.assertEqual(e.candidates(raw), [])


if __name__ == '__main__':
    unittest.main()
