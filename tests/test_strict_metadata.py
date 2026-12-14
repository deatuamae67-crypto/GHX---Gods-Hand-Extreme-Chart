"""GHXS v8 metadata tokens, byte envelopes and full occurrence proofs."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import compact_global_ordinal_research as compact
import extended_explicit_id_research as codecs
import ghx
import strict_metadata_research as meta
import strict_storage_research as storage
from audit_explicit_ordinal import check_occurrences


class MetadataTokens(unittest.TestCase):
    def test_exact_cuts_are_bounded(self):
        self.assertEqual(meta.MAX_OUTER, 1 << 20)
        self.assertEqual(storage.exact_frames(100_000_000, 1_500_000_000),
                         [62500, 50000, 40000, 16000, 15625, 12500])
        self.assertEqual(storage.exact_frames(100_000_000, 100_000_000 * 1024), [])
        for count in (0, 1, 8192, 65535, 65536, 1000003, 1048576, 100_000_000):
            sizes = storage.exact_frames(count, count*16)
            self.assertLessEqual(len(sizes), 6)
            self.assertEqual(len(set(sizes)), len(sizes))
            self.assertTrue(all(8192 <= n < 65536 and n*8 <= count and count % n == 0 for n in sizes))

    def test_exact_key_names_only(self):
        obj = {name: index for index, name in enumerate(meta._KEYS)}
        obj.update({'x': '"song":', '"song': 'å', 'songname': 'title', 'f': '\x01', 'mixed': [True, None]})
        data = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        encoded = meta.encode(data)
        self.assertIn(b'\x010,\x021,\x032,', encoded)
        self.assertIn(b'\\"song":', encoded)
        self.assertIn(b'\\u0001', encoded)
        self.assertEqual(meta.decode(encoded, len(data)), data)
        self.assertEqual(meta.encode(b'\t\r\n"song" :'), b'\t\r\n"song" :')
        with self.assertRaises(ValueError):
            meta.decode(encoded, len(data)-1)

    def test_canonical_expansion(self):
        for data in (b'', b'\0', b'{"bpm":120}', b'\x03'*100):
            with self.subTest(data=data), self.assertRaises(ValueError):
                meta.decode(data, 100)
        self.assertEqual(meta.decode(b'\x01', 7), b'"song":')
        self.assertEqual(meta.decode(b'\r\n\t', 3), b'\r\n\t')

    def test_outer_extent_and_optional_codec(self):
        body = b'manifest text and byte payload'*200
        with patch.object(codecs, 'brotli', side_effect=RuntimeError('optional')):
            alternatives = list(meta.alternatives(body))
            large = list(meta.alternatives(body*25))
        self.assertEqual([mode for mode, _ in alternatives], [2, 4, 4, 4, 4])
        self.assertEqual([mode for mode, _ in large], [2, 4])
        for mode, payload in alternatives:
            src = io.BytesIO(payload)
            n = compact.read_var(src.read)
            raw = src.read()
            self.assertEqual(meta.read_outer(io.BytesIO(raw), mode, n, n, 4), body)
            for invalid in (raw[:-1], raw+b'x', raw*2, b'x'*(n+1)):
                with self.assertRaises(ValueError):
                    meta.read_outer(io.BytesIO(invalid), mode, n, n, 4)
            for length in (0, n-1, n+1, 1 << 21):
                with self.assertRaises(ValueError):
                    meta.read_outer(io.BytesIO(raw), mode, length, n, 4)
        with self.assertRaises(ValueError):
            list(meta.alternatives(b'0'*(meta.MAX_OUTER+1)))


def bound(flags, digest_input, payload):
    controls = storage.METADATA_MAGIC + bytes((flags,))
    return controls + hashlib.sha256(controls + hashlib.sha256(digest_input).digest()).digest() + payload


class MetadataArchive(unittest.TestCase):
    def test_automatic_frames_preserve_every_occurrence(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/'chart.json'
            out = Path(tmp)/'chart.ghxs'
            with src.open('wb') as stream:
                stream.write(b'{"song":{"notes":[{"sectionNotes":[')
                for i in range(65536):
                    stream.write((b',' if i else b'') + (b'[1,0,0]' if i % 2 else b'[1,1,0]'))
                stream.write(b']}]}}')
            report = storage.build(src, out, maximum=True)
            layouts = report['layout_trials']
            self.assertEqual([row['align_rows'] for row in layouts], [0, 8192])
            self.assertEqual(out.stat().st_size, min(r['stored_bytes'] for r in layouts))
            self.assertEqual(report['occurrence_conformance']['source_occurrences_compared'], 65536)
            self.assertTrue(report['occurrence_conformance']['source_match'])
            self.assertEqual(report['logical_id_bits'], 65536)

    @classmethod
    def setUpClass(cls):
        try:
            import zstandard as zstd
            codecs.zstd()
            codecs.brotli()
        except (ImportError, RuntimeError) as exc:
            raise unittest.SkipTest(str(exc))
        cls.compress = zstd.ZstdCompressor(write_checksum=True).compress
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.src, cls.chosen = cls.root / 'song.json', cls.root / 'winner.ghxs'
        notes = [b'[%d.%06d,%d,0]' % (i//4, i*13, i % 8) for i in range(1027)]
        cls.count = len(notes)
        cls.src.write_bytes(b'{"song":{"song":"Trial","bpm":120.125,"keyCount":4,"notes":'
                            b'[{"mustHitSection":true,"sectionNotes":['+b','.join(notes)+b']}]}}')
        cls.report = storage.build(cls.src, cls.chosen, cls.count, maximum=True, align_rows=513)
        cls.digest = hashlib.sha256(b''.join(ghx.RECORD.pack(0, len(n))+n for n in notes)).hexdigest()

    def projection(self, version, ranked=False):
        with storage.open_view(self.chosen, self.count) as view:
            stream = io.BytesIO()
            storage._project(view.reader, stream, version, ranked, tokens=True)
            return compact.STRIDES.index(view.stride), stream.getvalue()

    def test_smallest_complete_variant_with_fallback(self):
        trials = self.report['trials']
        self.assertEqual(self.report['stored_bytes'], min(t['stored_bytes'] for t in trials))
        self.assertLessEqual(self.report['stored_bytes'], min(t['stored_bytes'] for t in trials if t['ghxs_version'] < 8))
        self.assertEqual({r['outer_mode'] for r in trials if r['ghxs_version'] == 8}, set(meta.OUTER_MODES))
        self.assertEqual(self.report['record_sha256'], self.digest)
        self.assertEqual(self.report['occurrence_conformance']['source_occurrences_compared'], self.count)

    def test_all_envelopes_and_transforms(self):
        dest = self.root/'variant.ghxs'
        seen = set()
        for version in (4, 5, 7, storage._LAYERED_DECIMAL):
            layered = version in (5, storage._LAYERED_DECIMAL)
            flags, body = self.projection(version)
            flags |= (8 if layered else 0) | (16 if version >= 7 else 0)
            raw = self.compress(body) if layered else body
            wires = dict(meta.alternatives(raw))
            wires[0] = self.compress(raw)
            for mode, data in wires.items():
                with self.subTest(version=version, mode=mode):
                    dest.write_bytes(bound(flags | (mode << 5), body, data))
                    with storage.open_view(dest, self.count) as view:
                        check = check_occurrences(view, self.src, self.count, raw_notes=True)
                        self.assertEqual(check['record_sha256'], self.digest)
                        self.assertEqual(check['explicit_occurrences'], self.count)
                    seen.add(mode)
        self.assertEqual(seen, set(meta.OUTER_MODES))

    def test_rebound_invalid_extents_tokens_and_controls(self):
        flags, body = self.projection(7)
        flags |= 16
        frame = self.compress(body)
        controls = [flags | 3, flags | 8] + [flags | (m << 5) for m in (1, 3, 5, 7)]
        wrong = [bound(f, body, frame) for f in controls]
        for marker in (b'\0', b'\x80\0', compact.varint(meta.MAX_OUTER+1), compact.varint(len(body))):
            wrong.append(bound(flags | 64, body, marker+b'x'))
        s = io.BytesIO(body)
        n = compact.read_var(s.read)
        chart, rest = s.read(n), s.read()
        for bad in (b'\0'+chart, meta.decode(chart, 1 << 20), b'{"x":"\xff"}'):
            changed = compact.varint(len(bad)) + bad + rest
            wrong.append(bound(flags, changed, self.compress(changed)))
        data = bound(flags, body, frame)
        wrong.extend((data+b'0', data[:-1], data[:10], bound(flags, body+b'x', frame)))
        for i, invalid in enumerate(wrong):
            path, out = self.root/'bad.ghxs', self.root/'partial.ghxo'
            path.write_bytes(invalid)
            with self.subTest(case=i), self.assertRaises(ValueError):
                storage.unpack(path, out, self.count)
            self.assertFalse(out.exists())
        with self.assertRaises(ValueError):
            storage.unpack(self.chosen, self.root/'excess.ghxo', self.count-1)


if __name__ == '__main__':
    unittest.main()
