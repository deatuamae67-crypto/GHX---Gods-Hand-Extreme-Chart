"""One-command GHX1 interoperability, lossless selection and bounded search."""
from decimal import Decimal, localcontext
import io
import json
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from unittest.mock import patch

import ghx
import ghx_binary
import ghx_columns
import ghx_edit
import ghx_index
import validate_ghx


def sparse_chords(count, jitter=True):
    rng = random.Random(437)
    for i in range(count):
        tick = i // 4
        delta = rng.randrange(32) if jitter and tick % 101 == 0 else 0
        yield [125 * tick + delta, i % 4, 0]


# The first pair can skip the longer search or tie on some builds. The
# additional cases cover a strict win and a rejected trial on our build.
TAP_CASES = ((30000, 301), (6000, 24), (8000, 24), (6000, 18))


def irregular_taps(count, period):
    rng = random.Random(437)
    for i in range(count):
        delta = rng.randrange(8) if i % period == 0 else 0
        yield [12 * (1 + i // 4) + 11 * delta, (i + delta) % 4, 0]


FRACTIONAL_CASES = ((9203, 32), (9203, 12), (18145, 40))


def fractional_notes(count, period):
    """Keep decimal spellings beyond binary64 precision, including trailing zeros."""
    rng = random.Random(437)
    value = 27182818284590452
    notes = []
    for i in range(count):
        if i % 4 == 0:
            value += 123456789012 + (rng.randrange(10**10) if i % period == 0 else i % 3)
        if i % 4096 == 4095:
            value -= 10**12
        whole, fraction = divmod(value, 10**10)
        notes.append(f"[{whole}.{fraction:010},{i % 4},0]")
    return notes


def short_time_notes(count, choices):
    rng = random.Random(437)
    value = 27182818284590452
    notes = []
    for i in range(count):
        value += 123456789012 + 239487613 * (1 + rng.randrange(choices))
        if i % 31 == 30:
            value -= 10**12
        whole, fraction = divmod(value, 10**10)
        notes.append(f"[{whole}.{fraction:010},{i % 4},0]")
    return notes


def fractional_chart(notes, *, prefix=(), suffix=(), title="test"):
    split = len(notes) // 3
    notes[split] = notes[split - 1]
    return ('{"song":{"song":' + json.dumps(title) + ',"bpm":120,"notes":[{"sectionNotes":[' +
            ",".join([*prefix, *notes[:split]]) + ']},{},{"sectionNotes":[]},{"mustHitSection":true,"sectionNotes":[' +
            ",".join([*notes[split:], *suffix]) + ']}]}}')


def fractional_cases():
    for rows, period in FRACTIONAL_CASES:
        yield str(period), rows, fractional_chart(fractional_notes(rows, period))

    for rows in (127, 128, 129):
        yield f"short-{rows}", rows, fractional_chart(short_time_notes(rows, 24))

    # This one starts with an ordinary time column on Zstandard 1.5.7.
    rng = random.Random(437)
    value = 27182818284590452
    notes = []
    for i in range(4096):
        value += 123456789012 + 19 * rng.randrange(23)
        whole, fraction = divmod(value, 10**10)
        notes.append(f"[{whole}.{fraction:010},{i % 4},0]")
    yield "short-limit", len(notes), fractional_chart(notes)
    # Cross the row limit with a backwards jump and a different lane.
    notes.append("[2750000.1234567890,3,0]")
    yield "limit-plus", len(notes), fractional_chart(notes)

    # Most deltas fit in two bytes. A backwards jump needs three and
    # the first absolute timestamp needs four. Retain trailing zeroes.
    rng = random.Random(437)
    value = 9876543
    notes = []
    for i in range(9600):
        value += 1500 + 7 * rng.randrange(17)
        if i == 4800:
            value -= 100000
        whole, fraction = divmod(value, 100)
        notes.append(f"[{whole}.{fraction:02},{i % 4},0]")
    yield "gap", len(notes), fractional_chart(notes)


def check_mixed_layouts(source, target, pack, packet_sizes):
    # Two different refinements move the third offset. With Zstandard
    # 1.5.7 the title can make the ID 8-only layout cheaper by 1 or 2 bytes.
    times = fractional_notes(8051, 28)
    taps = [json.dumps(row, separators=(",", ":")) for row in irregular_taps(13754, 24)]
    width = sum(ghx.RECORD.size + len(note) for note in times)
    tail = ["[21023,1,1]", "[21023,1,1]", "[3,1,0]"]
    packets = {}
    for label, blocks in (("[8,2009,3266] 0", (times, taps, tail)),
                          ("[8,2009,3266] 12", (times, taps, tail)),
                          ("[8,2009,3266]", (times, taps, tail)),
                          ("test", (times, taps, tail)),
                          ("[8,2009,3266] 0", (times, taps, taps)),
                          ("[8,1265,3266] 0", (taps, times, times))):
        source.write_text('{"song":{"song":' + json.dumps(label) + ',"bpm":120,"notes":[{"sectionNotes":[' +
                          ",".join(note for block in blocks for note in block) + ']}]}}', encoding="utf-8")
        target.unlink(missing_ok=True)
        pack(source, target, width)
        assert ghx.verify(target, source) == validate_ghx.validate(target)["actual_notes"] == sum(map(len, blocks))
        with ghx.Reader(target) as reader:
            assert len(reader.offsets) == 3
            frames = [reader.block_payload(i) for i in range(3)]
            paired = blocks[1] is blocks[2]
            if paired:
                assert frames[1] == frames[2]
            for block, (codec, rows, size, _, stored) in zip(blocks[:2], frames):
                assert codec == (24 if block is times else 8) and rows == len(block)
                if codec not in packets:
                    actual, small, old = packet_sizes(ghx.decompress(codec, stored, size))
                    assert actual == codec
                    packets[codec] = (small, old or small)

            def cost(restore):
                offsets = [ghx.HEADER.size]
                for codec, *_ in frames[:2]:
                    offsets.append(offsets[-1] + ghx.BLOCK.size + packets[codec][codec in restore])
                last = offsets[2] - offsets[1] if paired else ghx.BLOCK.size + len(frames[2][4])
                meta = dict(reader.manifest, blocks=offsets)
                out = io.BytesIO()
                ghx.write_manifest(out, ghx.encode_json(meta).encode(), True, dictionary=True)
                return offsets[2] + last + out.tell()

            assert target.stat().st_size == min(cost(()), cost((8, 24)), cost((24,)))


def check_short_offsets(source, target, pack, packet_sizes):
    # A one-byte saving on the short block can grow the compressed offsets
    # enough to lose overall. Keep the aligned long block in that case.
    long_notes = fractional_notes(9203, 32)
    width = sum(ghx.RECORD.size + len(note) for note in long_notes)
    spacer = '[3,1,0,"' + 'x' * (width - 60) + '"]'
    for rows, choices, title, first in ((128, 3, "[8,280,419,2366] 0", True),
                                        (129, 16, "[8,1947,2363] 113", False),
                                        (128, 3, "test", False)):
        text = fractional_chart(short_time_notes(rows, choices), title=title,
                                prefix=() if first else long_notes,
                                suffix=[spacer, *long_notes, spacer] if first else [spacer])
        source.write_text(text, encoding="utf-8")
        target.unlink(missing_ok=True)
        pack(source, target, width)
        count = len(long_notes) + rows + (2 if first else 1)
        assert ghx.verify(target, source) == validate_ghx.validate(target)["actual_notes"] == count
        with ghx.Reader(target) as reader:
            sizes = []
            for i in range(len(reader.offsets)):
                codec, n, raw_size, _, packet = reader.block_payload(i)
                if codec == 24:
                    actual, small, old = packet_sizes(ghx.decompress(codec, packet, raw_size))
                    assert actual == codec
                    sizes.append((n, small, old or small))
                else:
                    sizes.append((n, len(packet), len(packet)))
            assert [n for n, *_ in sizes] == ([128, 2, 9202, 1] if first else [9203, rows, 1])

            def cost(restore_up_to):
                offsets = [ghx.HEADER.size]
                for n, small, old in sizes:
                    offsets.append(offsets[-1] + ghx.BLOCK.size + (old if n <= restore_up_to else small))
                meta = dict(reader.manifest, blocks=offsets[:-1])
                out = io.BytesIO()
                ghx.write_manifest(out, ghx.encode_json(meta).encode(), True, dictionary=True)
                return offsets[-1] + out.tell()

            assert target.stat().st_size == min(cost(0), cost(4096), cost(count))


def offset_chart(period):
    """Fill the first automatic block to within two bytes of its target."""
    rng = random.Random(437)
    lanes = [rng.randrange(8) for _ in range(period)]
    notes = [[i, lanes[i % period], 0] for i in range(110413)]
    tail = [[64389, 1, 1], [64389, 1, 1], [153851, 0, 0]]
    sections = [{"sectionNotes": notes}, {"mustHitSection": True}, {"sectionNotes": tail}]
    return {"song": {"song": "test", "bpm": 190, "notes": sections}}


def bound_offset_chart():
    chart = offset_chart(522)
    chart["song"]["notes"][-1]["sectionNotes"] = [[62120, 1, 1], [62120, 1, 1], [120350, 0, 0]]
    return chart


def final_frame_chart(repeated=False):
    # Two full automatic windows. The title also occurs in the old
    # offset table with Zstandard 1.5.7, making it cheaper to compress.
    section = offset_chart(522)["song"]["notes"][0]
    tail = section if repeated else offset_chart(230)["song"]["notes"][0]
    section["sectionNotes"].extend(tail["sectionNotes"])
    sections = [section]
    sections.extend({"mustHitSection": bool(i % 2), "sectionNotes": [], "sectionBeats": 4}
                    for i in range(134))
    return {"song": {"song": "[8,538]", "bpm": 130, "notes": sections}}


def two_block_size(reader, payload, temporal=None):
    """Rebuild the envelope for a replacement first packet."""
    first, second = reader.offsets
    offset = first + ghx.BLOCK.size + len(payload)
    meta = dict(reader.manifest, blocks=[first, offset])
    if temporal is not None:
        meta["temporal"] = temporal
    out = io.BytesIO()
    ghx.write_manifest(out, ghx.encode_json(meta).encode(), True, dictionary=True)
    return offset + (reader.end - second) + out.tell()


def check_bound_envelopes(source, target, pack, original):
    # Reusing a spelling from metadata can make the longer text cheaper.
    # These three labels produce a win, a tie and a loss on zlib 1.3.1.
    for label in ("test", ",".join(original), original):
        song = {"song": "test", "label": label,
                "notes": [{"sectionNotes": [[10, 0, 0], [1400, 1, 0]]}]}
        source.write_text(json.dumps({"song": song}), encoding="utf-8")
        target.unlink(missing_ok=True)
        pack(source, target)
        assert ghx.verify(target, source) == validate_ghx.validate(target)["actual_notes"] == 2
        with ghx.Reader(target) as reader:
            assert reader.chart["song"]["label"] == label
            assert reader.temporal == [(10, 1400, 1400)]

            def cost(entry):
                meta = dict(reader.manifest, temporal=[entry])
                out = io.BytesIO()
                ghx.write_manifest(out, ghx.encode_json(meta).encode(), True, dictionary=True)
                return out.tell()

            expected = min((original, ["10", "1400", "1400"]), key=cost)
            assert reader.manifest["temporal"] == [expected]


class AutomaticTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.source, self.output = root / "notes.json", root / "notes.ghx"

    def test_one_command_and_edit(self):
        notes = [[9, 3, 5], [9, 1, 0], [9, 1, 0], [-4, 2, 0, "α", {"x": [1]}]]
        sections = [{"sectionNotes": notes}, {"meta": True}] + [{"sectionNotes": []}] * 100
        self.source.write_text(json.dumps({"song": {"notes": sections}}), encoding="utf-8")
        subprocess.run([sys.executable, ghx.__file__, "pack", self.source, self.output],
                       check=True, capture_output=True)
        with ghx.Reader(self.output) as reader:
            self.assertEqual(reader.revision, 2)
            self.assertTrue(reader.compressed_manifest)
            self.assertEqual(reader.temporal, [(-4, 9, 14)])
            self.assertEqual(list(reader.records()), [(0, n) for n in notes])
        edited = self.output.with_name("edited.ghx")
        ghx_edit.edit(self.output, edited, {"operations": [{"op": "delete", "index": 1}]})
        self.assertEqual(validate_ghx.validate(edited)["actual_notes"], 3)
        with ghx.Reader(edited) as reader:
            self.assertEqual(list(reader.records()), [(0, n) for n in notes[:1] + notes[2:]])

    def test_dictionary_envelope_and_lossless_compatibility(self):
        sections = [{"sectionNotes": [[7, 1, 0], [7, 1, 0]], "mustHitSection": False}] * 16
        self.source.write_text(json.dumps({"song": {"notes": sections}}), encoding="utf-8")
        self.assertEqual(zlib.adler32(ghx.MANIFEST_DICTIONARY), 0xe8a87169)
        self.assertEqual(ghx.MANIFEST_DICTIONARY, validate_ghx.MANIFEST_DICTIONARY)
        ghx.pack(self.source, self.output)
        original = self.output.read_bytes()
        tag, start, length, _ = ghx.FOOTER.unpack(original[-ghx.FOOTER.size:])
        self.assertEqual(tag, b"GHXD")
        stored = original[start:start + length]
        raw = ghx.expand_manifest(stored, dictionary=True)
        for plain in (True, False):
            copy = self.output.with_name(f"converted-{plain}.ghx")
            ghx.repack_manifest(self.output, copy, plain=plain)
            self.assertEqual(original[:start], copy.read_bytes()[:start])
            self.assertGreater(copy.stat().st_size, len(original))
            self.assertEqual(validate_ghx.validate(copy)["actual_notes"], 32)
            with ghx.Reader(self.output) as a, ghx.Reader(copy) as b:
                self.assertEqual(b.manifest_tag, b"GHXE" if plain else b"GHXZ")
                self.assertEqual(a.manifest, b.manifest)
                self.assertEqual(list(a.records()), list(b.records()))
        with patch.dict("os.environ", {"GHX_MAX_MANIFEST_BYTES": str(len(raw)-1)}):
            for check in (ghx.verify, validate_ghx.validate):
                with self.assertRaises(ValueError):
                    check(self.output)
        for magic, payload in [(b"GHXZ", stored), (tag, stored[:4] + zlib.compress(raw)),
                               (tag, stored[:6] + bytes(4) + stored[10:]), (tag, stored[:-1]),
                               (tag, stored + b"x"), (tag, bytes(4) + stored[4:])]:
            self.output.write_bytes(original[:start] + payload + ghx.FOOTER.pack(
                magic, start, len(payload), ghx.digest(payload)))
            for check in (ghx.verify, validate_ghx.validate):
                with self.assertRaises(ValueError):
                    check(self.output)

    def test_section_blocks_compete_as_one_manifest(self):
        # A short run can lose to the original stream. Compare both options
        # on this zlib version without fixing a platform-specific byte count.
        for count in (48, 512):
            with self.subTest(count=count):
                sections = [{"sectionNotes": [[1, 2, 0], [1, 2, 0]], "label": ""}]
                sections.extend({"sectionNotes": [], "mustHitSection": bool(i % 2),
                                 "sectionBeats": 4} for i in range(count))
                sections[-1]["sectionNotes"] = [[-50, 1, 5], [200, 0, 50]]
                song = {"song": "example", "bpm": 120, "notes": sections, "speed": 1,
                        "player1": "bf", "player2": "dad", "events": []}
                self.source.write_text(json.dumps({"song": song}), encoding="utf-8")
                ghx.pack(self.source, self.output)
                self.assertEqual(ghx.verify(self.output, self.source), 4)
                self.assertEqual(validate_ghx.validate(self.output)["actual_notes"], 4)
                data = self.output.read_bytes()
                tag, start, length, _ = ghx.FOOTER.unpack(data[-ghx.FOOTER.size:])
                self.assertEqual(tag, b"GHXD")
                stored = data[start:start + length]
                plain = ghx.expand_manifest(stored, dictionary=True)
                first = plain.index(b'},{') + 2
                last = plain.index(b'}]', first) + 1
                original = zlib.compressobj(9, zdict=ghx.MANIFEST_DICTIONARY)
                regular = original.compress(plain) + original.flush()
                stream = zlib.compressobj(9, zdict=ghx.MANIFEST_DICTIONARY)
                split = stream.compress(plain[:first]) + stream.flush(zlib.Z_BLOCK)
                split += stream.compress(plain[first:last]) + stream.flush(zlib.Z_BLOCK)
                split += stream.compress(plain[last:]) + stream.flush()
                self.assertEqual(stored[4:], min(regular, split, key=len))

    def test_section_hints_inside_strings_are_lossless(self):
        label = "},{" + "x" * 4096 + "}]"
        sections = [{"sectionNotes": [[0, 1, 0]], "label": label}]
        self.source.write_text(json.dumps({"song": {"notes": sections}}), encoding="utf-8")
        ghx.pack(self.source, self.output)
        self.assertEqual(ghx.verify(self.output, self.source), 1)
        self.assertEqual(validate_ghx.validate(self.output)["actual_notes"], 1)

    def test_exact_temporal_spelling(self):
        check_bound_envelopes(self.source, self.output, ghx.pack, ["1E+1", "1.4E+3", "1.4E+3"])
        with localcontext() as ctx:
            ctx.prec = 2
            self.assertEqual(ghx._plain_bound("-1.234567890123456789e+20"), "-123456789012345678900")
            self.assertEqual(ghx._plain_bound("1E+1000000000"), "1E+1000000000")
            self.assertEqual(ghx._plain_bound("1E-1000000000"), "1E-1000000000")

    def test_temporal_trial_limits(self):
        # Count only the triples inside the array. Check both inclusive
        # limits and one byte beyond each without depending on zlib ratios.
        digits = "1" * 32761
        for extra, padding in ((0, 0), (1, 0), (0, 1)):
            bounds = [["1E+1", digits, digits + "1" * extra]]
            self.assertEqual(len(ghx.encode_json(bounds)) - 2, (64 << 10) + extra)
            meta = {"chart": "", "temporal": bounds}
            meta["chart"] = "x" * ((1 << 20) + padding - len(ghx.encode_json(meta)))
            raw = ghx.encode_json(meta).encode()
            with patch.object(ghx, "_stored_manifest", wraps=ghx._stored_manifest) as search:
                ghx._flat_envelope(meta, raw, True, True)
                self.assertEqual(search.call_count, 1 if extra or padding else 2)

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard module")
    def test_temporal_spelling_can_change_the_winning_offsets(self):
        self.source.write_text(json.dumps(bound_offset_chart()), encoding="utf-8")
        ghx.pack(self.source, self.output)
        self.assertEqual(ghx.verify(self.output, self.source), 110416)
        with ghx.Reader(self.output) as reader:
            packet = reader.block_payload(0)[4]
            data = ghx.zstd.ZstdDecompressor().decompress(packet[4:])
            frames = [packet[:4] + ghx.zstd.ZstdCompressor(level=k).compress(data)
                      for k in (9, 22)]
            self.assertTrue(256 <= len(frames[0]) < 512)
            entries = (["6.212E+4", "1.2035E+5", "1.2035E+5"], ["62120", "120350", "120350"])
            sizes = [two_block_size(reader, frame, [["0", "110412", "110412"], entry])
                     for entry in entries for frame in (frames[0], min(frames, key=len))]
            self.assertEqual(self.output.stat().st_size, min(sizes))

    def test_ordinary_codecs_and_optional_dependency(self):
        rng = random.Random(437)
        noisy = [b"[%d,%d,%d]" % (i * 3, rng.randrange(8), rng.randrange(40))
                 for i in range(5000)]
        fixtures = [[b"[0,0,0]"], [b"[5,1,0]"] * 4000, noisy,
                    [b"[-0.000,1,1E-19]", b'[1.234567890123456789,2,0,"a,b"]'] * 25]
        for module in (None, ghx.zstd):
            with patch.object(ghx, "zstd", module):
                for notes in fixtures:
                    raw = b"".join(ghx.RECORD.pack(0, len(n)) + n for n in notes)
                    codec, packed = ghx.compress(raw)
                    self.assertIn(codec, (0, 1, 4, 7, 8, 21, 24, 35))
                    self.assertLessEqual(len(packed), len(raw))
                    self.assertEqual(ghx.decompress(codec, packed, len(raw)), raw)
                    self.assertEqual(validate_ghx.decode(codec, packed, len(raw)), raw)
                    if len(notes) > 4000:
                        self.assertLess(len(packed), len(raw) // 5)

    def test_automatic_entropy_candidates_preserve_unit_records(self):
        # Numerical noise, simultaneous notes and a sparse hold column.
        rng = random.Random(437)
        time = 0
        raw = bytearray()
        for i in range(12000):
            if i % 4 == 0:
                time += rng.choice((62, 125, 125, 250))
            note = b"[%d,%d,%d]" % (time, rng.randrange(8), rng.choice((0, 0, 0, 125)))
            raw.extend(ghx.RECORD.pack(0, len(note)) + note)
        with patch.object(ghx.ghx_rans, "encode", wraps=ghx.ghx_rans.encode) as encode:
            codec, packet = ghx.compress(bytes(raw))
        # The first directory entry codes the section column. Verify
        # selection in the stored packet as well as the candidate budget.
        self.assertEqual(codec, 24)
        directory = ghx_columns.Cursor(packet)
        self.assertEqual(directory.var(), 12000)
        self.assertEqual(directory.byte() & 31, 9)
        self.assertTrue(encode.called)
        self.assertTrue(all(16 <= len(call.args[0]) <= 256 << 10 for call in encode.call_args_list))
        self.assertEqual(ghx.decompress(codec, packet, len(raw)), raw)
        self.assertEqual(validate_ghx.decode(codec, packet, len(raw)), raw)

    def test_byte_aligned_deltas_keep_exact_tokens(self):
        # A nonzero block origin may need a wider first chunk. Subsequent
        # chunks include an incomplete tail and common positive deltas.
        for origin, width in [(1, 8), (500, 16), (1000000, 24), (10**9, 32), (10**15, 56)]:
            tokens = [str(origin + 4*i + i//9).encode() for i in range(4101)]
            candidates = list(ghx_binary.numeric_candidates(tokens, patched=True, field=1))
            wide = candidates[-1]
            self.assertEqual(wide[:6], bytes([0, 0, 1, 0, 1, width]))
            self.assertEqual(wide[6 + 16 * width], 8)
            expanded = b"".join(bytes([13, len(t)]) + t for t in tokens)
            self.assertEqual(ghx_binary.expand_numeric(wide, len(tokens), True), expanded)
        # A later large gap cannot be truncated to one byte.
        tokens[-1] = str(10**16).encode()
        for candidate in ghx_binary.numeric_candidates(tokens, patched=True, field=1):
            self.assertEqual(ghx_binary.expand_numeric(candidate, len(tokens), True),
                             b"".join(bytes([13, len(t)]) + t for t in tokens))

    @staticmethod
    def _aligned_trials(tokens, *, single_block=False):
        aligned = []
        list(ghx_binary.numeric_candidates(tokens, patched=True, field=1, aligned_time=aligned,
                                           single_block=single_block))
        return aligned

    def test_single_block_stride_includes_header_and_partial_chunk(self):
        # 5 header bytes + 74 width tags + 9351 seven-byte deltas = 64 KiB.
        pair = [b"100000000000000.1", b"100000000000020.1"]
        tokens = pair * 4675
        shared, = self._aligned_trials(tokens)
        original, uniform = self._aligned_trials(tokens, single_block=True)
        self.assertEqual(original, shared)
        self.assertEqual(len(uniform), (64 << 10) - 7)
        self.assertEqual(uniform[5], 56)
        self.assertEqual(shared[6 + 128 * 7], 16)
        self.assertEqual(uniform[6 + 128 * 7], 56)
        expected = b"".join(bytes([13, len(t)]) + t for t in tokens)
        self.assertEqual(ghx_binary.expand_numeric(uniform, len(tokens), True), expected)
        for case in (tokens + pair[:1], tokens[:128], [b"0.1", b"250"] * 129):
            self.assertEqual(self._aligned_trials(case, single_block=True), self._aligned_trials(case))

    def test_single_block_ordinary_time_gate(self):
        # Force an ordinary winner independently of the installed codecs.
        note = b"[12345.67,1,0]"
        other = b"[12367.89,2,0]"
        record = ghx.RECORD.pack(0, len(note))
        raw = (record + note + record + other) * 2048 + record + note
        filtered = ghx_columns.transform(raw)
        _, sections, times, *_ = ghx_columns.HEAD.unpack_from(filtered)
        start = ghx_columns.HEAD.size + sections
        stamp = filtered[start:start + times]

        def trials(single, codec, size):
            def choose(data):
                return (codec, bytes(size)) if data == stamp else (0, data)
            aligned = []
            ghx_binary.encode(raw, filtered, choose, quick=True, aligned_time=aligned, single_block=single)
            return aligned

        self.assertFalse(trials(False, 21, 1024))
        self.assertFalse(trials(True, 7, 1023))
        self.assertFalse(trials(True, 1, 1024))
        self.assertTrue(trials(True, 21, 1024))
        self.assertTrue(trials(True, 7, 1024))
        with patch.object(ghx, "zstd", None):
            self.assertEqual(ghx._automatic(raw, single_block=True), ghx._automatic(raw))

    def test_fractional_delta_widths_and_limits(self):
        trial = self._aligned_trials
        # A wider first chunk, scale changes, an out-of-order final record
        # and a one-record tail. The last delta determines the shared width.
        tokens = [b"1000000.1", b"1000000.10", b"1000000.11", b"1000000"] * 1024
        self.assertFalse(trial(tokens))
        self.assertFalse(trial(tokens + [tokens[0]]))
        tokens.append(b"999000.99")
        aligned, local = trial(tokens)
        self.assertEqual(aligned[:5], bytes([2, 2, 1, 0, 1]))
        start = 5 + (len(tokens) + 1) // 2
        self.assertEqual(aligned[start], 32)
        self.assertEqual(aligned[start + 1 + 128 * 4], 24)
        self.assertEqual(aligned[-4], 24)
        self.assertEqual(local[:start + 1 + 128 * 4], aligned[:start + 1 + 128 * 4])
        self.assertEqual(local[start + 1 + 128 * 4], 8)
        self.assertEqual(local[-4:], aligned[-4:])
        expected = b"".join(bytes([13, len(t)]) + t for t in tokens)
        for stream in (aligned, local):
            self.assertEqual(ghx_binary.expand_numeric(stream, len(tokens), True), expected)
            for bad in (stream[:-1], stream + b"\0"):
                with self.assertRaises(ValueError):
                    ghx_binary.expand_numeric(bad, len(tokens), True)

    def test_short_time_chunk_boundaries(self):
        # A lone value reduces to one after factoring and needs no trial.
        self.assertFalse(self._aligned_trials([b"123456.78"]))
        for rows in (127, 128, 129, 4095, 4096, 4097):
            tokens = [b"123456.78", b"123456.78", b"0.10", b"100.01"] * (rows // 4 + 1)
            tokens = tokens[:rows]
            expected = b"".join(bytes([13, len(t)]) + t for t in tokens)
            # Every chunk starts with a 25-bit zigzag delta. Even a single
            # trailing row needs a four-byte stride and its own width tag.
            stream, = self._aligned_trials(tokens)
            self.assertEqual(stream[:6], bytes([2, 1, 1, 0, 1, 2]))
            pos = 6
            for start in range(0, rows, 128):
                self.assertEqual(stream[pos], 32)
                pos += 1 + 4 * min(128, rows - start)
            self.assertEqual(pos, len(stream))
            self.assertEqual(ghx_binary.expand_numeric(stream, rows, True), expected)
        self.assertFalse(self._aligned_trials([b"0.01", b"0.02"] * 64))

    def test_local_widths_only_for_distinct_short_streams(self):
        trial = self._aligned_trials
        # Exactly 64 KiB with two bytes per row and 255 chunk widths.
        # A long stream gets only the existing LZMA2 trial.
        boundary = [b"0.1"] * 32638
        boundary[128] = b"250"
        full, = trial(boundary)
        self.assertEqual(len(full), 64 << 10)
        short, narrow = trial(boundary[:-1])
        self.assertEqual(len(short), (64 << 10) - 2)
        self.assertEqual(narrow[5], 8)
        self.assertEqual(narrow[5 + 129], 16)
        self.assertEqual(len(narrow), 5 + 255 + len(boundary) - 1 + 128)
        # A uniform stride would duplicate the fixed layout.
        self.assertEqual(len(trial([b"0.1", b"250"] * 2400)), 1)
        # Eight bytes per row would already fill the budget without headers.
        self.assertFalse(trial([b"0.1", b"99999999999999999.9"] * 65536))

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard module")
    def test_fractional_time_competes_after_directory_selection(self):
        encode = ghx_binary.encode

        def without_alignment(*args, **kwargs):
            kwargs.pop("aligned_time")
            return encode(*args, **kwargs)

        # Library versions can change the winning packet. Check the trial
        # itself and compare against the best local unaligned directory.
        trials = set()
        for label, rows, source in fractional_cases():
            self.source.write_text(source, encoding="utf-8")
            ghx.pack(self.source, self.output)
            self.assertEqual(ghx.verify(self.output, self.source), rows)
            with ghx.Reader(self.output) as reader:
                codec, count, size, _, stored = reader.block_payload(0)
                self.assertEqual((codec, count), (24, rows))
                raw = validate_ghx.decode(codec, stored, size)
            with patch.object(ghx_binary, "encode", side_effect=without_alignment):
                old_codec, old = ghx._automatic(raw)
            self.assertLessEqual(len(stored), len(ghx._automatic(raw)[1]))
            prior = []
            compact = ghx_binary.compact_directory
            with patch.object(ghx_binary, "compact_directory", wraps=compact) as calls:
                self.assertEqual(ghx._automatic(raw, prior=prior, single_block=True), (old_codec, stored))
            replaced = [c for c in calls.call_args_list if "time_packet" in c.kwargs]
            self.assertIn(len(replaced), (1, 2, 3))
            lengths, candidates = [], []
            for trial in replaced:
                sub, length, _ = trial.kwargs["time_packet"]
                self.assertEqual(sub, 7 if length < 64 << 10 else 21)
                trials.add(sub)
                lengths.append(length)
                candidate = compact(*trial.args, **trial.kwargs)
                self.assertEqual(validate_ghx.decode(codec, candidate, size), raw)
                candidates.append(candidate)
            if label == "gap":
                self.assertEqual(lengths, [29009, 19665, 38481])
            if len(lengths) > 1:
                self.assertLess(max(lengths), 64 << 10)
                self.assertEqual(len(set(lengths)), len(lengths))
            if len(lengths) == 3:
                self.assertLess(lengths[1], lengths[0])
                self.assertGreater(lengths[2], lengths[0])
            candidate = min(candidates, key=len)
            margin = len(candidate) // 20 if lengths[0] >= 64 << 10 else 0
            if len(candidate) + margin < len(old):
                self.assertEqual(stored, candidate)
                self.assertEqual(prior, [old])
                self.assertEqual(validate_ghx.decode(old_codec, old, size), raw)
            else:
                self.assertEqual(stored, old)
                self.assertFalse(prior)
        self.assertEqual(trials, {7, 21})

    def _record_search(self, raw):
        # Record the high-effort input sizes without fixing a library-specific
        # compressed size or forcing a particular winner.
        original = ghx.zstd.ZstdCompressor
        sizes = {19: [], 22: []}

        def compressor(*args, **kwargs):
            encoder = original(*args, **kwargs)
            level = kwargs.get("level")
            if level not in sizes:
                return encoder

            class RecordingEncoder:
                def compress(self, data):
                    sizes[level].append(len(data))
                    return encoder.compress(data)

            return RecordingEncoder()

        with patch.object(ghx.zstd, "ZstdCompressor", side_effect=compressor):
            codec, packet = ghx.compress(raw)
        return codec, packet, sizes

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard module")
    def test_sparse_whole_columns_keep_the_smaller_frame(self):
        # A regular four-lane pattern makes a tiny frame. Sparse changes to
        # the timestamps justify a deeper search, unless the input is too big.
        for count, jitter, tail in [(20000, False, []), (20000, True, []),
                                    (60000, True, ["regular"])]:
            with self.subTest(count=count, jitter=jitter):
                raw = bytearray()
                for i, chord in enumerate(sparse_chords(count, jitter)):
                    note = json.dumps(chord + tail, separators=(",", ":")).encode()
                    raw.extend(ghx.RECORD.pack(0 if i < count // 3 else 3, len(note)) + note)
                raw = bytes(raw)
                data = ghx_columns.transform(raw)
                codec, packet, sizes = self._record_search(raw)
                self.assertEqual(codec, 8)
                if tail:
                    self.assertGreater(len(data), 1 << 20)
                elif not jitter:
                    self.assertLess(len(packet), 256)
                expected = [len(data)] if jitter and not tail else []
                self.assertEqual(sizes[19], expected)
                self.assertEqual(sizes[22], expected)
                levels = (9, 19, 22) if expected else (9,)
                frames = [ghx.zstd.ZstdCompressor(level=k).compress(data) for k in levels]
                self.assertEqual(packet[4:], min(frames, key=len))
                self.assertEqual(ghx.decompress(codec, packet, len(raw)), raw)
                self.assertEqual(validate_ghx.decode(codec, packet, len(raw)), raw)

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard module")
    def test_marginal_column_refinement(self):
        # Compare complete packets on the installed library.
        zstd = ghx.zstd
        for count, period in TAP_CASES:
            with self.subTest(count=count):
                notes = (json.dumps(row, separators=(",", ":")).encode()
                         for row in irregular_taps(count, period))
                raw = b"".join(ghx.RECORD.pack(0, len(note)) + note for note in notes)
                data = ghx_columns.transform(raw)
                prefix = struct.pack("<I", len(data))
                packets = [prefix + zstd.ZstdCompressor(level=k).compress(data)
                           for k in (9, 19, 22)]
                prior = min(packets[:2], key=len)
                saving = len(prior) - len(packets[2])
                eligible = len(prior) >= 512 and 0 < 64 * saving < len(prior)
                if eligible:
                    params = zstd.ZstdCompressionParameters.from_level(
                        22, source_size=len(data), strategy=zstd.STRATEGY_BTOPT,
                        target_length=4096, search_log=7)
                    packets.append(prefix + zstd.ZstdCompressor(compression_params=params).compress(data))
                with patch.object(zstd, "ZstdCompressor", wraps=zstd.ZstdCompressor) as calls:
                    codec, packet = ghx.compress(raw)
                self.assertEqual(sum("compression_params" in c.kwargs for c in calls.call_args_list),
                                 int(eligible))
                self.assertEqual((codec, packet), (8, min(packets, key=len)))
                self.assertEqual(validate_ghx.decode(codec, packet, len(raw)), raw)

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard module")
    def test_whole_column_search_counts_the_compressed_offsets(self):
        # With Zstandard 1.5.7 and zlib 1.3.1 the first case saves one
        # packet byte but costs two manifest bytes. The second saves ten.
        for period in (522, 230):
            with self.subTest(period=period):
                self.source.write_text(json.dumps(offset_chart(period)), encoding="utf-8")
                ghx.pack(self.source, self.output)
                self.assertEqual(ghx.verify(self.output, self.source), 110416)
                with ghx.Reader(self.output) as reader:
                    self.assertEqual(len(reader.offsets), 2)
                    codec, rows, _, _, packet = reader.block_payload(0)
                    self.assertEqual((codec, rows), (8, 110413))
                    data = ghx.zstd.ZstdDecompressor().decompress(packet[4:])
                    frames = [packet[:4] + ghx.zstd.ZstdCompressor(level=k).compress(data)
                              for k in (9, 22)]
                    self.assertTrue(256 <= len(frames[0]) < 512)
                    # Longer frames never qualify. Complete ties keep the old one.
                    eligible = [frames[0], min(frames, key=len)]
                    winner = min(eligible, key=lambda p: two_block_size(reader, p))
                    self.assertEqual(packet, winner)
                    self.assertEqual(self.output.stat().st_size, two_block_size(reader, winner))

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard module")
    def test_last_frame_has_no_offset_cost(self):
        self.source.write_text(json.dumps(final_frame_chart()), encoding="utf-8")
        # Both candidates share a header. The last frame stays out of scratch.
        sizes = []

        class Suffix(io.BytesIO):
            def __exit__(self, *args):
                sizes.append(len(self.getvalue()))
                return super().__exit__(*args)

        with patch.object(tempfile, "SpooledTemporaryFile", side_effect=lambda **kw: Suffix()):
            ghx.pack(self.source, self.output)
        self.assertEqual(ghx.verify(self.output, self.source), 220826)
        with ghx.Reader(self.output) as reader:
            first, last = (reader.block_payload(i) for i in range(2))
            self.assertEqual(first[:2], (8, 110413))
            self.assertEqual(first[:2], last[:2])

            def trials(packet):
                data = ghx.zstd.ZstdDecompressor().decompress(packet[4:])
                return [packet[:4] + ghx.zstd.ZstdCompressor(level=k).compress(data)
                        for k in (9, 22)]

            frames = trials(first[4])
            self.assertEqual(last[4], min(trials(last[4]), key=len))
            self.assertEqual(self.output.stat().st_size,
                             min(two_block_size(reader, p) for p in (frames[0], min(frames, key=len))))
            if len(frames[1]) < len(frames[0]):
                self.assertEqual(sizes, [4 + ghx.BLOCK.size + sum(map(len, frames))])

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard module")
    def test_mixed_refinements_keep_the_id8_only_layout(self):
        def packet_sizes(raw):
            prior = []
            codec, packet = ghx._automatic(raw, prior=prior)
            return codec, len(packet), len(prior[0]) if prior else 0

        def pack(source, target, width):
            ghx.pack(source, target, block_size=width)

        check_mixed_layouts(self.source, self.output, pack, packet_sizes)
        check_short_offsets(self.source, self.output, pack, packet_sizes)

    def test_shared_tail_replays_all_layouts_across_a_spill(self):
        # A shared payload crosses the copy buffer boundary. Neither of the
        # surrounding alternative packets can bleed into it on replay.
        pairs = [(24, 4096, b"a", b"alpha"), (8, 1, b"x" * 65537, b""),
                 (24, 4097, b"c", b"gamma"), (8, 1, b"b", b"beta")]

        def frame(codec, rows, payload):
            return ghx.BLOCK.pack(b"BLK1", codec, bytes(3), rows, 100000, len(payload), bytes(32)) + payload

        with tempfile.SpooledTemporaryFile(max_size=128) as scratch:
            for codec, rows, packet, old in pairs:
                scratch.write(struct.pack("<I", len(old)) + frame(codec, rows, packet) + old)
            for layout, restore in (("prior", (0, 2, 3)), ("refined", ()),
                                    ("original_time", (0, 2)), ("original_short_time", (0,))):
                out = io.BytesIO()
                expected = b"".join(frame(c, n, old if i in restore else p)
                                    for i, (c, n, p, old) in enumerate(pairs))
                ghx._emit_flat_tail(scratch, out, layout, len(expected))
                self.assertEqual(out.getvalue(), expected)
            scratch.truncate(scratch.tell() - 1)
            scratch.seek(0, 2)
            with self.assertRaisesRegex(ghx.GHXError, "truncated"):
                ghx._emit_flat_tail(scratch, io.BytesIO(), "refined", len(expected))

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard module")
    def test_equal_final_frames_preserve_native_decode_reuse(self):
        self.source.write_text(json.dumps(final_frame_chart(repeated=True)), encoding="utf-8")
        for reuse in (True, False):
            with self.subTest(reuse=reuse):
                ghx.pack(self.source, self.output, reuse_identical_blocks=reuse)
                self.assertEqual(ghx.verify(self.output, self.source), 220826)
                with ghx.Reader(self.output) as reader:
                    self.assertEqual(len(reader.offsets), 2)
                    self.assertEqual(reader.block_payload(0), reader.block_payload(1))

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard module")
    def test_sparse_frame_below_the_level_19_threshold(self):
        # Level 22 can lose here. Compare actual frames on this library.
        rng = random.Random(444)
        lanes = [rng.randrange(8) for _ in range(340)]
        raw = bytearray()
        for i in range(12000):
            note = b"[%d,%d,0]" % (125 * i, lanes[i % len(lanes)])
            raw.extend(ghx.RECORD.pack(0, len(note)) + note)
        raw = bytes(raw)
        data = ghx_columns.transform(raw)
        codec, packet, sizes = self._record_search(raw)
        self.assertEqual(codec, 8)
        self.assertEqual(sizes, {19: [], 22: [len(data)]})
        frames = [ghx.zstd.ZstdCompressor(level=k).compress(data) for k in (9, 22)]
        self.assertEqual(packet[4:], min(frames, key=len))
        self.assertEqual(validate_ghx.decode(codec, packet, len(raw)), raw)

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard module")
    def test_refine_decimal_taps_with_bounded_search(self):
        rng = random.Random(437)
        lanes = random.Random(101)
        raw = bytearray()
        stamp = 0
        for i in range(15000):
            if i % 3 == 0:
                stamp += rng.randrange(50, 150)
            stamp += 1
            note = b"[%d.%06d,%d,0,null]" % (
                stamp // 1000, (stamp % 1000) * 1000 + i % 21, lanes.randrange(4))
            raw.extend(ghx.RECORD.pack(0, len(note)) + note)
        raw = bytes(raw)
        codec, packet, sizes = self._record_search(raw)
        self.assertIn(len(sizes[19]), (1, 2))
        self.assertTrue(all(16 << 10 < n <= 1 << 20 for n in sizes[19]))
        self.assertEqual(len(sizes[22]), 1)
        self.assertTrue(32 < sizes[22][0] <= 16 << 10)
        self.assertEqual(ghx.decompress(codec, packet, len(raw)), raw)
        self.assertEqual(validate_ghx.decode(codec, packet, len(raw)), raw)

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard module")
    def test_lane_refinement_preserves_whole_column_search(self):
        encode = ghx_binary.encode

        def without_lane(*args, **kwargs):
            kwargs.pop("refine_lane", None)
            return encode(*args, **kwargs)

        # The same repeated lanes compete against different timestamp costs.
        # The short packet can also cross the 128-byte varint boundary.
        for jitter in (2, 8):
            with self.subTest(jitter=jitter):
                rng = random.Random(437)
                lanes = [rng.randrange(8) for _ in range(123)]
                raw = bytearray()
                for i in range(26000):
                    note = b"[%d,%d,0,null]" % (125*i + rng.randrange(jitter), lanes[i % 123])
                    raw.extend(ghx.RECORD.pack(0, len(note)) + note)
                raw = bytes(raw)
                with patch.object(ghx_binary, "encode", side_effect=without_lane):
                    _, previous, before = self._record_search(raw)
                codec, packet, after = self._record_search(raw)
                self.assertEqual(after[19], before[19])
                self.assertEqual(len(after[22]), 1)
                self.assertTrue(16 << 10 < after[22][0] <= 256 << 10)
                self.assertLessEqual(len(packet), len(previous))
                self.assertEqual(ghx.decompress(codec, packet, len(raw)), raw)
                self.assertEqual(validate_ghx.decode(codec, packet, len(raw)), raw)

    def test_large_block_without_zstandard(self):
        raw = bytearray()
        for i in range(20000):
            note = b"[%d,%d,0]" % (i * 3, i % 8)
            raw.extend(ghx.RECORD.pack(0, len(note)) + note)
        self.assertGreater(len(raw), 256 << 10)
        self.assertGreater(len(ghx_columns.transform(raw)), 16 << 10)
        with patch.object(ghx, "zstd", None):
            codec, packed = ghx.compress(bytes(raw))
            self.assertEqual(ghx.decompress(codec, packed, len(raw)), raw)
            self.assertEqual(validate_ghx.decode(codec, packed, len(raw)), raw)

    def test_implicit_index_fallback_preserves_previous_blocks(self):
        for token in ("1E+1000000001", "1E-1000000001", "1E-5000"):
            self.source.write_text('{"song":{"notes":[{"sectionNotes":[[1,2,0],[' +
                                   token + ',0,1],[9,1,0]]}]}}', encoding="utf-8")
            self.assertEqual(ghx.pack(self.source, self.output, block_size=8), 3)
            with ghx.Reader(self.output) as reader:
                self.assertEqual(reader.revision, 1)
                self.assertEqual(len(reader.offsets), 3)
                self.assertIsNone(reader.temporal)
            self.assertEqual(ghx.verify(self.output, self.source), 3)
            self.assertEqual(validate_ghx.validate(self.output)["actual_notes"], 3)
            prior = self.output.read_bytes()
            with self.assertRaises(ghx_index.IndexLimit):
                ghx.pack(self.source, self.output, indexed=True)
            self.assertEqual(self.output.read_bytes(), prior)

    def test_fast_bounds_match_exact_arithmetic(self):
        with localcontext() as ctx:
            ctx.prec = 3
            for stamp, hold in [(2**63 - 1, 2**63 - 1), (-12345, 99), (4, -2),
                                (Decimal("2.50"), 0), (Decimal("-1E-90"), Decimal("3E-91"))]:
                bounds = ghx_index.Bounds()
                bounds.add([stamp, 1, hold])
                self.assertEqual(bounds.end, ghx_index.endpoint(stamp, hold))
            with self.assertRaises(ValueError):
                ghx_index.Bounds().add([0, 0, False])

    def test_varint_limits(self):
        for value in (0, 127, 128, 2**64 - 1):
            data = bytearray()
            ghx_columns.put(data, value)
            cur = ghx_columns.Cursor(data)
            self.assertEqual(cur.var(), value)
            self.assertTrue(cur.done())
        for data in (b"", b"\x80", b"\x80\0", b"\xff" * 9 + b"\x02"):
            with self.assertRaises(ValueError):
                ghx_columns.Cursor(data).var()
