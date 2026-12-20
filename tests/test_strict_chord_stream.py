"""One ordered unit per occurrence, including duplicates and unsorted chords."""
import hashlib
from io import BytesIO, StringIO
from pathlib import Path
import os
import random
import tempfile
import unittest
from unittest.mock import patch

import chord_stream_research as lab
from continuous_mixer_research import Coder
import ghx
import validate_paged


class ChordStream(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src, self.arc, self.out = (self.root / name for name in ('in.json', 'test.ghcm', 'out.json'))

    def write(self, groups):
        expected = hashlib.sha256()
        for section, group in enumerate(groups):
            for token in group:
                expected.update(ghx.RECORD.pack(section, len(token)) + token)
        self.src.write_bytes(b'{"song":{"notes":[' + b','.join(
            b'{"sectionNotes":[' + b','.join(group) + b']}' for group in groups) + b']}}')
        return expected.hexdigest()

    def test_mask_is_not_a_count(self):
        digest = self.write([[b'[1,3,2]', b'[1,1,0]', b'[1,3,0]', b'[2,2,0]']])
        report = lab.pack(self.src, self.arc, chords=True)
        self.assertEqual(self.arc.read_bytes(), bytes.fromhex(
            '4748434d0103043c0d84fe727ac895fb67936d56461d785de48e5225553930aea8'
            'f8c8a8cebff0fc9e9eb4ce8c8df99a6ad046617301fa9e0300d77f610afb41641e9c'))
        self.assertEqual((report['notes'], report['timestamps'], report['record_sha256']), (4, 2, digest))
        self.assertEqual(lab.unpack(self.arc, self.out), report)
        self.assertEqual(self.src.read_bytes(), self.out.read_bytes().strip())
        self.write([[b'[1,1,0]', b'[1,3,2]', b'[1,3,0]', b'[2,2,0]']])
        with self.assertRaises(ValueError):
            lab.verify(self.arc, self.src)

    def test_literal_fallback_precision_metadata_and_sections(self):
        same = b'[60.000,3,0.250,"hold"]'
        digest = self.write([[], [same, same, b'[60.000,1,0]', b'[60.0,0,0]'], [],
                             [b'[60.0,0,0]', b'[3e0,9,10]', b'[ -0.0, 0, 0, "caf\xc3\xa9" ]',
                              b'[2.12345678901234567,0,0]', b'[0,3,0,true]', b'[0,4,0,null]']])
        baseline = self.src.read_bytes()
        for mixed in (False, True):
            for chords in (False, True):
                with self.subTest(chords=chords, mixed=mixed):
                    report = lab.pack(self.src, self.arc, chords=chords, mixed=mixed)
                    self.assertEqual(report['timestamps'], 7 if chords else 10)
                    self.assertEqual(report['record_sha256'], digest)
                    self.assertEqual(lab.verify(self.arc, self.src), report)
                    self.assertEqual(lab.unpack(self.arc, self.out), report)
                    self.assertEqual(self.out.read_bytes().strip(), baseline)
                    self.arc.unlink()
                    self.out.unlink()
        self.src.write_bytes(baseline.replace(b'"song":{', b'"song":{"bpm":120.50,'))
        lab.pack(self.src, self.arc)
        self.src.write_bytes(baseline)
        with self.assertRaises(ValueError):
            lab.verify(self.arc, self.src)

    def test_explicit_tag_budget_and_auto_selection(self):
        digest = self.write([[f'[50,{i % 5},0]'.encode() for i in range(2 * lab.GROUP + 1)]])
        sizes = []
        for chords in (False, True):
            info = lab.pack(self.src, self.arc, chords=chords)
            self.assertEqual(info['timestamps'], 3 if chords else 2 * lab.GROUP + 1)
            self.assertEqual(info['record_sha256'], digest)
            sizes.append(self.arc.stat().st_size)
            self.arc.unlink()
        info = lab.pack(self.src, self.arc)
        self.assertEqual(info['archive_bytes'], min(sizes))
        self.assertEqual(info['notes'], 2 * lab.GROUP + 1)

    def test_invalid_mask_and_end_flag_are_rejected_without_using_digest(self):
        class Fake:
            def __init__(self, values):
                self.values = iter(values)

            def byte(self, field, **kwargs):
                return next(self.values)

            def occurrence(self, lane):
                pass

        # No occurrence for one set bit, rank outside mask, missing last
        # token, unknown tag and an invalid time scale.
        for mask, scale, tag in [(3, 0, 8), (1, 0, 9), (1, 0, 0), (1, 0, 56), (1, 17, 8)]:
            with self.assertRaises(ValueError):
                list(lab._records(Fake([0, mask, scale, 0, tag]), lab._Audit(1, 15),
                                  [{'sectionNotes': []}], True))

    def test_reject_counts_events_and_unsupported_payloads(self):
        for token in [b'[0,1,0,10]', b'[1,0,0,"repeat notes"]', b'[1,0,0,{"count":9}]',
                      b'[1,-1,0]', b'[1,2,-1]', b'[1,0,0,"",5]']:
            self.write([[token]])
            with self.assertRaises(ValueError):
                lab.pack(self.src, self.arc)
            self.assertFalse(self.arc.exists())
        self.write([[b'[0,0,0]']])
        for extra in [b'"patterns":[1]', b'"events":[[0,[["Note Multiplier","4",""]]]]']:
            original = self.src.read_bytes()
            self.src.write_bytes(original.replace(b'"song":{', b'"song":{' + extra + b','))
            with self.assertRaises(ValueError):
                lab.pack(self.src, self.arc)
            self.src.write_bytes(original)
        self.write([[]])
        with self.assertRaises(ValueError):
            lab.pack(self.src, self.arc)

    def test_damage_limits_and_exclusive_publication(self):
        self.write([[b'[1,2,0]']])
        lab.pack(self.src, self.arc)
        original = self.arc.read_bytes()
        for broken in (original[:-1], original + b'x', original[:15], original[:6] + b'\x81\0' + original[7:],
                       original[:-33] + bytes([original[-33] ^ 1]) + original[-32:],
                       original[:-1] + bytes([original[-1] ^ 1])):
            self.arc.write_bytes(broken)
            with self.assertRaises(ValueError):
                lab.unpack(self.arc, self.out)
            self.assertFalse(self.out.exists())
        self.arc.write_bytes(original)
        for limits in (dict(max_notes=0), dict(max_bytes=14)):
            with self.assertRaises(ValueError):
                lab.unpack(self.arc, self.out, **limits)
            self.assertFalse(self.out.exists())
        self.out.write_bytes(b'keep')
        with self.assertRaises(FileExistsError):
            lab.unpack(self.arc, self.out)
        with self.assertRaises(FileExistsError):
            lab.pack(self.src, self.arc)
        self.assertEqual(self.out.read_bytes(), b'keep')
        self.assertEqual(self.arc.read_bytes(), original)
        self.assertFalse(list(self.root.glob('.ghcm-*')))

    def test_changed_source_between_passes(self):
        self.write([[b'[0,0,0]']])
        scan = lab._scan

        def changed(*args):
            result = scan(*args)
            self.write([[b'[0,1,0]']])
            return result

        with patch.object(lab, '_scan', side_effect=changed), self.assertRaises(ValueError):
            lab.pack(self.src, self.arc, chords=True)
        self.assertFalse(self.arc.exists())

    def test_game_conversion_keeps_original_tokens(self):
        digest = self.write([[b'[0,2,0]', b'[0,1,0]', b'[0,2,0]', b'[3.00,2,1.00,"Hurt Note"]']])
        lab.pack(self.src, self.arc, chords=True)
        dest = self.root / 'song.ghx'
        lab.to_ghx(self.arc, dest, profile='fast')
        result = validate_paged.validate(dest)
        self.assertEqual((result['actual_notes'], result['record_sha256']), (4, digest))
        with self.assertRaises(FileExistsError):
            lab.to_ghx(self.arc, dest, profile='fast')

    def test_aggregate_metadata_budget_stops_before_later_notes(self):
        sections = ','.join('{"sectionNotes":[]}' for _ in range(5000))
        data = '{"song":{"notes":[' + sections + ',{"sectionNotes":[[1,2,0]]}]}}'
        stream = StringIO(data)
        with patch.dict(os.environ, {'GHX_MAX_MANIFEST_BYTES': '100'}):
            with self.assertRaisesRegex(ValueError, 'metadata budget'):
                lab._skeleton(stream, lambda *_: self.fail('read past metadata budget'))
            self.assertLess(stream.tell(), len(data))
        text = '{"before":0,"song":{"bpm":120.50,"notes":[{},{"sectionNotes":[[0,0,0]]}]},"after":1}'
        expected = ghx.parse_chart(StringIO(text), lambda *_: None)
        raw = ghx.encode_json(expected).encode()
        with patch.dict(os.environ, {'GHX_MAX_MANIFEST_BYTES': str(len(raw))}):
            self.assertEqual(lab._skeleton(StringIO(text), lambda *_: None), raw)
        with patch.dict(os.environ, {'GHX_MAX_MANIFEST_BYTES': str(len(raw) - 1)}):
            with self.assertRaises(ValueError):
                lab._skeleton(StringIO(text), lambda *_: None)

    def test_compact_higher_lanes_use_literals(self):
        digest = self.write([[b'[7,8,2]', b'[7,10,2]', b'[7,255,1]', b'[7,256,1]']])
        for layout in (True, False):
            result = lab.pack(self.src, self.arc, chords=layout)
            self.assertEqual(result['record_sha256'], digest)
            self.assertEqual(result['timestamps'], 4)
            self.arc.unlink()

    def test_cli_escapes_control_characters(self):
        err = StringIO()
        with patch('sys.argv', ['tool', 'verify', 'test.ghcm']), patch('sys.stderr', err), \
                patch.object(lab, 'verify', side_effect=ValueError('bad key: \x1b[2J')):
            with self.assertRaises(SystemExit):
                lab.main()
        self.assertNotIn('\x1b', err.getvalue())
        self.assertIn('\\x1b', err.getvalue())

    def test_context_shape_switches(self):
        buf = BytesIO()
        model = Coder(buf)
        cases = [(3, None), (1, 7), (0, None), (15, 15)]
        for value, mask in cases:
            model.byte(5, value, mask=mask)
        model.finish()
        buf.seek(0)
        model = Coder(buf, reading=True)
        for value, mask in cases:
            self.assertEqual(model.byte(5, mask=mask), value)
        model.finish()

    def test_continuous_range_stream_and_large_header_integers(self):
        for n in (0, 127, 128, 11_440_000_000_000_000_000, (1 << 128) - 1):
            self.assertEqual(lab._integer(iter(lab._varint(n)).__next__), n)
        with self.assertRaises(ValueError):
            bytes(lab._varint(1 << 128))
        random_bytes = random.Random(391).randbytes(1024)
        buf = BytesIO()
        model = Coder(buf)
        for value in random_bytes:
            model.byte(2, value)
        model.finish()
        buf.seek(0)
        model = Coder(buf, reading=True)
        self.assertEqual(bytes(model.byte(2) for _ in random_bytes), random_bytes)
        model.finish()
        self.assertFalse(buf.read())


if __name__ == '__main__':
    unittest.main()
