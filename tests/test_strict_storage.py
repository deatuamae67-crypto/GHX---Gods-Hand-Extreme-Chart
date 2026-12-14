"""Lossless strict storage must account for each explicit ID, including equal notes."""
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import compact_global_ordinal_research as compact
import explicit_ordinal_research as explicit
import extended_explicit_id_research as codecs
import ghx
import ghx_paged as paged
import strict_storage_research as storage


class StrictStorage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import zstandard
            codecs.zstd()
            codecs.brotli()
        except (ImportError, RuntimeError) as exc:
            raise unittest.SkipTest(str(exc))
        cls.zstd = zstandard

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def archive(self, count, stride=256, version=6, tuned=False):
        source, base, path = (self.root / name for name in ('input.json', 'base.ghx', 'input.ghxo'))
        # Equal heads occur consecutively and at page boundaries. The two
        # sections must still have distinct section indices in the digest.
        records = [(int(i >= count // 2), b'[%d,1,0]' % (i // 4096)) for i in range(count)]
        groups = [b','.join(note for s, note in records if s == j) for j in (0, 1)]
        source.write_bytes(b'{"song":{"song":"A \\u03a9","bpm":120.125,"notes":[{"sectionNotes":['
                           + groups[0] + b']},{"sectionNotes":[' + groups[1] + b']}]}}')
        expected = hashlib.sha256(b''.join(ghx.RECORD.pack(s, len(n)) + n for s, n in records)).hexdigest()
        paged.pack(source, base, 'fast', 1 << 19, 16, False, max(1, count), False, True)
        explicit.build(base, path, stride, 65536, max(1, count), version=version,
                       index_search='tuned' if tuned else 'standard')
        return path, records, expected

    def check_archive(self, n, stride, tuned):
        path, records, expected = self.archive(n, stride, tuned=tuned)
        original = path.read_bytes()
        with explicit.View(path, n) as reader:
            end = reader.reader.end
            chart = reader.reader.root_chart
            prefix = reader.archive_size
        for label, kwargs in (('whole', {'ghxs': False}), ('prefix', {}), ('frames', {'optimize': True})):
            with self.subTest(mode=label):
                stored = self.root / label
                restored = stored.with_suffix('.ghxo')
                ghxs = kwargs.get('ghxs', True)
                info = storage.pack(path, stored, n, **kwargs)
                self.assertEqual(stored.stat().st_size, info['stored_bytes'])
                self.assertEqual(info['explicit_ids'], n)
                self.assertGreaterEqual(info['logical_id_bits'], n)
                self.assertEqual(info['record_sha256'], expected)
                self.assertEqual(info['stored_bytes'], min(t['stored_bytes'] for t in info['trials']))
                if label == 'frames':
                    self.assertGreaterEqual(info['saved_vs_baseline'], 0)
                    self.assertEqual(info['ghxs_version'], 2)
                if ghxs:
                    data = stored.read_bytes()
                    self.assertEqual(data[4], info['ghxs_version'])
                    self.assertEqual(data[5], compact.STRIDES.index(stride))
                    self.assertEqual(data[6:38].hex(), expected)
                else:
                    self.assertEqual(self.zstd.ZstdDecompressor().decompress(stored.read_bytes()), original)
                report = storage.unpack(stored, restored, n, ghxs=ghxs)
                self.assertEqual(report['record_sha256'], expected)
                same = len(original) if not ghxs else prefix if label == 'prefix' else end
                self.assertEqual(restored.read_bytes()[:same], original[:same])
                with storage.open_view(stored, n, ghxs=ghxs) as view:
                    self.assertEqual(view.reader.root_chart, chart)
                    self.assertEqual(view.stride, stride)
                    self.assertEqual(view.total, n)
                    for i in (0, 255, 256, n // 2 - 1, n // 2, 65535, 65536, n - 1):
                        if 0 <= i < n:
                            self.assertEqual(view.record_at(i), records[i])
                    with self.assertRaises(IndexError):
                        view.record_at(n)
                self.assertEqual(path.read_bytes(), original)

    def test_build_ghx(self):
        _, records, expected = self.archive(4097)
        base = self.root / 'base.ghx'
        dest = self.root / 'optimized.ghxs'
        result = subprocess.run([sys.executable, storage.__file__, 'build', base, dest, '--align-rows', '1024',
                                 '--max-notes', '4097', '--packing', 'front-literal',
                                 '--expected-sha256', expected.upper()], text=True, capture_output=True,
                                timeout=120, check=True)
        report = json.loads(result.stdout)
        self.assertEqual(report['notes'], report['explicit_ids'])
        self.assertEqual(report['blocks'], 5)
        self.assertTrue(report['trusted_digest_matched'])
        self.assertEqual(report['stored_bytes'], dest.stat().st_size)
        self.assertEqual(report['record_sha256'], expected)
        with storage.open_view(dest, 4097) as view:
            self.assertEqual([view.record_at(i) for i in range(len(records))], records)
        other = self.root / 'whole.ghxo.zst'
        report = storage.build(base, other, 4097, ghxs=False, align_rows=1025, packing='literal')
        self.assertFalse(report['trusted_digest_matched'])
        self.assertEqual(report['ghxs_version'], 0)
        self.assertEqual(report['record_sha256'], expected)
        for path in (dest, other):
            args = [sys.executable, Path(storage.__file__).with_name('audit_explicit_ordinal.py'), path,
                    '--source-chart', self.root/'input.json', '--max-notes', '4097',
                    '--expected-record-sha256', expected]
            report = json.loads(subprocess.check_output(args, timeout=120))
            self.assertTrue(report['occurrence_conformance']['source_match'])
            self.assertEqual(report['occurrence_conformance']['source_occurrences_compared'], 4097)
            rejected = subprocess.run(args[:-1]+['0'*64], capture_output=True, timeout=120)
            self.assertNotEqual(rejected.returncode, 0)

    def test_build_json_exact_arrays(self):
        # The third array crosses an input buffer refill. It has noncanonical
        # numerals, Windows line endings and both literal and escaped Unicode.
        a = b'[0,0,0]'
        b = b'[3.00, 1,\r\n1e1,"\\u03a9,alt",' + '"ação"'.encode() + b']'
        c = b'[1.2300e+2,1,0]'
        records = [(0, a), (0, a), (0, b), (1, c), (1, c)]
        source = self.root/'source file.JSON'
        prefix = b'{"song":{"song":"\\u03a9","bpm":120.125,"notes":[{"sectionNotes":[' + a + b',' + a + b','
        chart = (prefix + b' '*(65530-len(prefix)) + b + b']},{"sectionNotes":[' + c + b',' + c + b']}]}}')
        source.write_bytes(chart)
        expected = hashlib.sha256(b''.join(ghx.RECORD.pack(s, len(n))+n for s, n in records)).hexdigest()
        import audit_explicit_ordinal as audit
        for ghxs, suffix in ((True, 'ghxs'), (False, 'ghxo.zst')):
            dest = self.root/('output.'+suffix)
            result = subprocess.run([sys.executable, storage.__file__, 'build', source, dest,
                                     '--align-rows', '3', '--packing', 'columns-literal',
                                     '--format', 'ghxs' if ghxs else 'zstd', '--max-notes', '5',
                                     '--expected-sha256', expected] + (['--single-hash'] if ghxs else []),
                                    text=True, capture_output=True, timeout=120, check=True)
            data = json.loads(result.stdout)
            self.assertEqual(data['record_sha256'], expected)
            self.assertEqual(data['source_format'], 'json')
            self.assertEqual(data['source_bytes'], len(chart))
            self.assertEqual(data['explicit_ids'], len(records))
            self.assertGreaterEqual(data['logical_id_bits'], len(records))
            self.assertTrue(data['occurrence_conformance']['source_note_bytes'])
            self.assertEqual(data['occurrence_conformance']['source_occurrences_compared'], len(records))
            with storage.open_view(dest, 5, ghxs=ghxs) as view:
                self.assertEqual([view.record_at(i) for i in range(len(records))], records)
                # Equivalent numbers still have to match the trusted byte representation.
                source.write_bytes(chart.replace(b'1e1', b'1E+1'))
                with self.assertRaisesRegex(ValueError, 'ordinal 2'):
                    audit.check_occurrences(view, source, 5, raw_notes=True)
                source.write_bytes(chart.replace(b'120.125', b'121.125'))
                with self.assertRaisesRegex(ValueError, 'metadata'):
                    audit.check_occurrences(view, source, 5, raw_notes=True)
                source.write_bytes(chart)
                with self.assertRaises(ValueError):
                    audit.check_occurrences(view, raw_notes=True)
            checked = subprocess.check_output([sys.executable, audit.__file__, dest, '--source-chart', source,
                                               '--source-note-bytes', '--max-notes', '5'], timeout=120)
            self.assertEqual(json.loads(checked)['occurrence_conformance'], data['occurrence_conformance'])

    def test_build_json_guards_and_empty(self):
        source, dest = self.root/'source.json', self.root/'out.ghxs'
        prefix = b'{"song":{"notes":[{"sectionNotes":['
        suffix = b']}]}}'
        for raw, limit, digest in ((b'[0,1,0]', 0, None), (b'[0,1,0]', 1, '0'*64),
                                   (b'[2,1]', 1, None), (b'[2,1,0],', 2, None)):
            source.write_bytes(prefix + raw + suffix)
            with self.assertRaises(ValueError):
                storage.build(source, dest, limit, expected=digest)
            self.assertFalse(dest.exists())
        source.write_bytes(prefix + suffix)
        with patch('audit_explicit_ordinal.check_occurrences', side_effect=ValueError('audit failed')):
            with self.assertRaisesRegex(ValueError, 'audit failed'):
                storage.build(source, dest, 0)
        self.assertFalse(dest.exists())
        self.assertEqual(list(self.root.glob('.ghxs-*')), [])
        result = storage.build(source, dest, 0, single_hash=True)
        self.assertEqual(result['record_sha256'], hashlib.sha256().hexdigest())
        self.assertEqual(result['occurrence_conformance']['source_occurrences_compared'], 0)
        self.assertEqual(result['logical_id_bits'], 0)

    def test_build_guards(self):
        self.archive(5)
        base, dest = self.root / 'base.ghx', self.root / 'bad.ghxs'
        for options in (dict(align_rows=True), dict(align_rows=-1), dict(align_rows=1048577),
                        dict(packing='missing'), dict(expected='0'*64), dict(expected='x'*64),
                        dict(max_notes=4), dict(level=23)):
            with self.subTest(**options), self.assertRaises(ValueError):
                storage.build(base, dest, **options)
            self.assertFalse(dest.exists())
            self.assertEqual(list(self.root.glob('.ghxs-*')), [])
        dest.write_bytes(b'occupied')
        with self.assertRaises(ValueError):
            storage.build(base, dest)
        self.assertEqual(dest.read_bytes(), b'occupied')

    def test_single_hash_empty_and_cli(self):
        path, _, expected = self.archive(0)
        dest = self.root/'empty.ghxs'
        proc = subprocess.run([sys.executable, storage.__file__, 'optimize', path, dest,
                               '--single-hash', '--max-notes', '0'], check=True, capture_output=True)
        self.assertEqual(json.loads(proc.stdout)['record_sha256'], expected)
        self.assertEqual(dest.read_bytes()[:5], storage.SINGLE_HASH_MAGIC)
        with storage.open_view(dest, 0) as view:
            self.assertEqual(view.audit(expected)['explicit_ids'], 0)
        with self.assertRaises(ValueError):
            storage.pack(path, self.root/'invalid', single_hash=True)

    def test_empty(self):
        self.check_archive(0, 4096, False)

    def test_singleton(self):
        self.check_archive(1, 1024, False)

    def test_cross_pages_and_tuned_index(self):
        self.check_archive(65539, 256, True)

    def reject(self, data, n, *, ghxs=True, limit=1 << 20):
        bad = self.root / 'bad'
        bad.write_bytes(data)
        dest = self.root / 'forbidden'
        with self.assertRaises(ValueError):
            storage.unpack(bad, dest, n, ghxs=ghxs, max_archive_bytes=limit)
        self.assertFalse(dest.exists())
        self.assertFalse(list(self.root.glob('.ghxs-*')))

    def test_header_checksum_budgets_and_single_frame(self):
        path, _, _ = self.archive(500)
        for ghxs, optimize in ((False, False), (True, False), (True, True)):
            with self.subTest(ghxs=ghxs, optimize=optimize):
                stored = self.root / f'candidate-{ghxs}-{optimize}'
                info = storage.pack(path, stored, 500, ghxs=ghxs, optimize=optimize)
                data = stored.read_bytes()
                offset = 70 if ghxs else 0
                raw = self.zstd.ZstdDecompressor().decompress(data[offset:])
                for invalid in (b'', data[:offset+3], data[:-1], data+b'x', data+data[offset:],
                                data[:-1]+bytes([data[-1]^1])):
                    self.reject(invalid, 500, ghxs=ghxs)
                for settings in ({'write_checksum': False}, {'write_checksum': True, 'write_content_size': False}):
                    other = self.zstd.ZstdCompressor(**settings).compress(raw)
                    self.reject(data[:offset]+other, 500, ghxs=ghxs)
                self.reject(data, 500, ghxs=not ghxs)
                self.reject(data, 499, ghxs=ghxs)
                self.reject(data, 500, limit=info['total_bytes']-1, ghxs=ghxs)
                if ghxs:
                    for idx in (0, 4, 5, 6, 37, 38, 69):
                        bad = bytearray(data)
                        bad[idx] ^= 128
                        self.reject(bad, 500)

    def test_rebound_projection(self):
        path, _, _ = self.archive(300)
        stored = self.root / 'small'
        storage.pack(path, stored, 300, optimize=True)
        data = stored.read_bytes()
        self.assertEqual(data[:5], storage.FRAMES_MAGIC)
        raw = self.zstd.ZstdDecompressor().decompress(data[70:])
        stream = io.BytesIO(raw)
        length = compact.read_var(stream.read)
        stream.read(length)
        counter = stream.tell()
        self.assertEqual(compact.read_var(stream.read), 300)
        blocks = stream.tell()
        self.assertEqual(compact.read_var(stream.read), 1)
        extent = stream.tell()
        compact.read_var(stream.read)
        start = stream.tell()

        def rebound(payload, header=data[:38]):
            digest = ghx.digest(header + ghx.digest(payload))
            return header + digest + self.zstd.ZstdCompressor(write_checksum=True).compress(payload)

        def flip(idx):
            return raw[:idx] + bytes([raw[idx]^1]) + raw[idx+1:]

        # Even with fresh outer checksums, malformed lengths, a changed
        # frame, a non-strict tag or a forged ordered hash must be rejected.
        for body in (raw+b'x', raw[:-1], b'\x80\x00'+raw, b'\xff'*10+raw,
                     raw[:blocks]+b'\x00'+raw[extent:], raw[:extent]+b'\x01'+raw[start:],
                     flip(counter), flip(start+4), raw[:start]+b'\x35'+raw[start+1:], flip(len(raw)-2)):
            self.reject(rebound(body), 300)
        self.reject(rebound(raw, data[:6] + b'\0'*32), 300)

    def test_publication_is_exclusive_and_strict(self):
        path, _, _ = self.archive(100, version=5)
        dest = self.root / 'saved'
        for settings in ({}, {'level': 0}, {'level': 23}, {'level': True},
                         {'ghxs': False, 'optimize': True}, {'optimize': 1}):
            with self.assertRaises(ValueError):
                storage.pack(path, dest, 100, **settings)
            self.assertFalse(dest.exists())
        storage.pack(path, dest, 100, ghxs=False)
        original = dest.read_bytes()
        with self.assertRaises(ValueError):
            storage.pack(path, dest, 100, ghxs=False)
        with self.assertRaises(ValueError):
            storage.unpack(dest, path, 100, ghxs=False)
        self.assertEqual(dest.read_bytes(), original)
        with patch.object(storage, '_equal_prefix', side_effect=ValueError('bad inverse')):
            with self.assertRaisesRegex(ValueError, 'bad inverse'):
                storage.pack(path, self.root / 'failed', 100, ghxs=False)
        self.assertFalse((self.root / 'failed').exists())


if __name__ == '__main__':
    unittest.main()
