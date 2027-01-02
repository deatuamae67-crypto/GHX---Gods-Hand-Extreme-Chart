"""GHX1 reference codec. Explicit, ordered, unit-valued note records."""
import argparse
import bz2
from decimal import Decimal
import hashlib
import json
import lzma
import os
from pathlib import Path
import struct
import tempfile
import zlib
from contextlib import contextmanager, ExitStack

import ghx_columns
import ghx_rans
import ghx_mixed
import ghx_arithmetic
import ghx_index
import ghx_binary
import ghx_ieee
import ghx_entropy
import ghx_context
import ghx_lzma
import ghx_cross
import ghx_predictor
import ghx_record_dictionary
import ghx_binary_entropy
import ghx_preset
import ghx_segment
from ghx_limits import manifest_budget, DEFAULT_MANIFEST_BYTES, COMPRESSED_MANIFEST_MAX

try:
    import zstandard as zstd
except ImportError:
    zstd = None

# Frozen GHXD v1 preset. ASCII, concatenated with no separators or NUL.
MANIFEST_DICTIONARY = (
    b'{"chart":{"song":{"song":"","bpm":120,"speed":1,'
    b'"player1":"","player2":"","gfVersion":"","stage":"","needsVoices":true,'
    b'"notes":[{"sectionNotes":[],"mustHitSection":false,"gfSection":false,"altAnim":false,'
    b'"changeBPM":false,"bpm":120,"sectionBeats":4,"lengthInSteps":16,"typeOfSection":0}],'
    b'"events":[]}},"blocks":[8],"notes":0,"temporal":[["0","0","0"]]}'
)

HEADER = struct.Struct("<4sI")
BLOCK = struct.Struct("<4sB3sIII32s")
FOOTER = struct.Struct("<4sQQ32s")
RECORD = struct.Struct("<II")
MAX_BLOCK = 8 << 20
MAX_NOTE = 1 << 20
MAX_META = DEFAULT_MANIFEST_BYTES  # legacy name: default resource budget, not wire maximum
DEFAULT_LIMIT = 10_000_000


class GHXError(ValueError):
    pass


def fail(message):
    raise GHXError(message)


def digest(data):
    return hashlib.sha256(data).digest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail("duplicate JSON key: " + key)
        result[key] = value
    return result


DECODER = json.JSONDecoder(parse_float=Decimal, object_pairs_hook=unique,
                           parse_constant=lambda x: fail("non-finite JSON number"))


def encode_json(value):
    """JSON with exact decimal values; deliberately not byte-identical JSON."""
    if type(value) is int:
        return str(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            fail("non-finite decimal")
        return str(value)
    if isinstance(value, list):
        return "[" + ",".join(map(encode_json, value)) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(encode_json(k) + ":" + encode_json(v)
                              for k, v in value.items()) + "}"
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def decode_json(data):
    return DECODER.decode(data.decode("utf-8"))


def validate_note(note):
    number = lambda x: type(x) in (int, Decimal)
    if (not isinstance(note, list) or len(note) < 3 or
            not number(note[0]) or type(note[1]) is not int or
            not number(note[2])):
        fail("invalid Psych note: expected [time, lane, sustain, ...]")


def _record_note(data):
    """Recognize the common unsigned integer triplet without a JSON decoder."""
    if 7 <= len(data) <= 64 and data[0] == 91 and data[-1] == 93:
        fields = data[1:-1].split(b",", 3)
        if len(fields) == 3:
            a, b, c = fields
            if (a.isdigit() and b.isdigit() and c.isdigit()
                    and (a[0] != 48 or len(a) == 1)
                    and (b[0] != 48 or len(b) == 1)
                    and (c[0] != 48 or len(c) == 1)):
                return [int(a), int(b), int(c)]
    note = decode_json(data)
    validate_note(note)
    return note


class JSONStream:
    """Bounded incremental JSON reader. Only individual values are materialized."""
    def __init__(self, source):
        self.source = source
        self.buf = ""
        self.pos = 0
        self.eof = False

    def fill(self, size=65536):
        self.buf = self.buf[self.pos:]
        self.pos = 0
        chunk = self.source.read(size)
        self.buf += chunk
        self.eof = not chunk

    def peek(self):
        while True:
            while self.pos < len(self.buf) and self.buf[self.pos] in " \t\r\n":
                self.pos += 1
            if self.pos < len(self.buf):
                return self.buf[self.pos]
            if self.eof:
                return ""
            self.fill()

    def expect(self, char):
        if self.peek() != char:
            fail("expected JSON token " + char)
        self.pos += 1

    def value(self, limit=None, *, with_text=False):
        if limit is None:limit=manifest_budget()
        if not self.peek():
            fail("unexpected end of JSON")
        while True:
            try:
                value, end = DECODER.raw_decode(self.buf, self.pos)
                complete = ((end < len(self.buf) and self.buf[end] in " \t\r\n,:]}") or
                            (end == len(self.buf) and self.eof))
                if complete:
                    if end - self.pos > limit:
                        fail("JSON value exceeds limit")
                    result = (value, self.buf[self.pos:end]) if with_text else value
                    self.pos = end
                    return result
            except json.JSONDecodeError:
                pass
            if self.eof or len(self.buf) - self.pos > limit:
                fail("invalid or oversized JSON value")
            # Geometric reads avoid quadratic reparsing of very large metadata values.
            self.fill(min(max(65536,len(self.buf)-self.pos),limit+1-(len(self.buf)-self.pos)))

    def object(self, member):
        self.expect("{")
        result = {}
        if self.peek() == "}":
            self.expect("}")
            return result
        while True:
            key = self.value()
            if not isinstance(key, str) or key in result:
                fail("invalid or duplicate JSON key")
            self.expect(":")
            result[key] = member(key)
            if self.peek() == "}":
                self.expect("}")
                return result
            self.expect(",")

    def array(self, item):
        self.expect("[")
        i = 0
        if self.peek() == "]":
            self.expect("]")
            return
        while True:
            item(i)
            i += 1
            if self.peek() == "]":
                self.expect("]")
                return
            self.expect(",")


def parse_chart(source, emit, emit_section=None, *, raw_notes=False):
    """Emit validated notes. With raw_notes pass original text as a third argument.

    Use a UTF-8 stream opened with newline='' for byte-exact note arrays.
    The parser may refill during a note, so the splice belongs in value().
    """
    stream = JSONStream(source)

    def notes():
        sections = []

        def section(i):
            def member(key):
                if key != "sectionNotes":
                    return stream.value()

                def note(_):
                    if raw_notes:
                        value, text = stream.value(MAX_NOTE, with_text=True)
                        validate_note(value)
                        emit(i, value, text)
                    else:
                        value = stream.value(MAX_NOTE)
                        validate_note(value)
                        emit(i, value)

                stream.array(note)
                return []
            value=stream.object(member)
            if emit_section is None:sections.append(value)
            else:emit_section(i,value)
        stream.array(section)
        return sections

    def song_member(key):
        return notes() if key == "notes" else stream.value()

    chart = stream.object(lambda key: stream.object(song_member)
                          if key == "song" else stream.value())
    if stream.peek():
        fail("trailing data after JSON")
    sections_of(chart)
    return chart


def sections_of(chart):
    if (not isinstance(chart, dict) or not isinstance(chart.get("song"), dict)
            or not isinstance(chart["song"].get("notes"), list)):
        fail("expected Psych song.notes array")
    sections = chart["song"]["notes"]
    for s in sections:
        if not isinstance(s, dict) or ("sectionNotes" in s and s["sectionNotes"] != []):
            fail("invalid section skeleton")
    return sections


AUTO_BLOCK = 2 << 20
PROFILES = ("auto", "fast", "balanced", "legacy-max", "max", "v02-absolute", "v03-absolute", "v04-absolute", "v11-absolute", "v12-absolute", "v13-absolute", "v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "v38-absolute", "absolute")


def _automatic(raw, *, prior=None, single_block=False):
    """Bounded competition among existing GHX1 codecs, with direct decode on close ties."""
    if not 0 < len(raw) <= MAX_BLOCK:
        fail("invalid raw block size")

    def zstandard(data, level):
        return zstd.ZstdCompressor(level=level, write_content_size=True).compress(data)

    def compact(data, preset=6, lc=0):
        return lzma.compress(data, format=lzma.FORMAT_RAW, filters=[{
            "id": lzma.FILTER_LZMA2, "dict_size": ghx_lzma.dictionary(len(data)),
            "preset": preset, "lc": lc, "lp": 0, "pb": 0,
        }])

    def column(data):
        best = (0, data)
        if len(data) >= 16:
            short = len(data) <= 16 << 10
            trial = len(data) <= 256 << 10
            if zstd is None:
                # DEFLATE is the primary compressor for all supported sizes
                # when the optional Zstandard module is absent.
                best = shorter(best, 1, zlib.compress(data, 6))
            else:
                best = shorter(best, 7, zstandard(data, 9))
                sparse = len(data) // 128 < len(best[1]) < len(data) // 8
                if trial and (short or sparse):
                    best = shorter(best, 1, zlib.compress(data, 6))
            if trial and not short and len(data) // 128 < len(best[1]) < len(data) // 8:
                best = shorter(best, 2, bz2.compress(data))
            if trial and (short or len(best[1]) > len(data) // 8 or
                          (len(best[1]) > 9 and data.count(data[:1]) == len(data))):
                best = shorter(best, 9, ghx_rans.encode(data))
            if 96 <= len(data) <= 16 << 10 and len(best[1]) > len(data) // 32:
                best = shorter(best, 21, compact(data))
                if best[0] == 21:
                    best = shorter(best, 21, compact(data, preset=6 | lzma.PRESET_EXTREME))
        return best

    def refine_time(data, codec, packed):
        # Try the slower search only on the winner of the timestamp transforms.
        if codec == 7 and 16 << 10 < len(data) <= 512 << 10 and 1024 <= len(packed) < len(data) // 3:
            codec, packed = shorter((codec, packed), 7, zstandard(data, 19))
            if len(data) >= 64 << 10 and len(packed) >= 4096:
                candidate = compact(data, preset=6 | lzma.PRESET_EXTREME)
                if len(candidate) + len(candidate) // 20 < len(packed):
                    return 21, candidate
        return codec, packed

    lane_savings = 0

    def refine_lane(data, codec, packed):
        nonlocal lane_savings
        # Limit the deeper match search to short or highly repetitive lanes.
        if (zstd is not None and 32 <= len(packed) < len(data) <= 256 << 10
                and (len(data) <= 16 << 10 or len(packed) < len(data) // 16)):
            candidate = zstandard(data, 22)
            if len(candidate) < len(packed):
                # Both packets include a stored length varint and the same raw length.
                def cost(n):
                    return n + (n.bit_length() + 6) // 7
                lane_savings = cost(len(packed)) - cost(len(candidate))
                return 7, candidate
        return codec, packed

    def shorter(best, codec, payload):
        return (codec, payload) if best is None or len(payload) < len(best[1]) else best

    small = len(raw) <= 256 << 10
    direct = (0, raw)
    if zstd is not None:
        direct = shorter(direct, 7, zstandard(raw, 9 if small else 3))
    if small or zstd is None:
        direct = shorter(direct, 1, zlib.compress(raw, 6))
    if 96 <= len(raw) <= 256 << 10 and len(direct[1]) > len(raw) // 32:
        direct = shorter(direct, 21, b"\0" + compact(raw))

    best = None
    aligned_time = []
    if len(raw) >= 48 and len(direct[1]) > len(raw) // 16384:
        data = ghx_columns.transform(raw)
        if len(data) <= MAX_BLOCK:
            prefix = struct.pack("<I", len(data))
            if zstd is None:
                best = (4, prefix + zlib.compress(data, 9))
            else:
                best = (8, prefix + zstandard(data, 9))
                if small:
                    best = shorter(best, 4, prefix + zlib.compress(data, 9))
            rows = ghx_columns.HEAD.unpack_from(data)[0]
            binary = b""

            def prefer_binary(n):
                margin = n // 20 if rows > ghx_binary.SHORT_ROWS and best[0] != 21 else 0
                return 0 < n and n + margin < len(best[1])

            if len(best[1]) > len(data) // 64:
                if not small and zstd is not None:
                    best = shorter(best, 8, prefix + zstandard(data, 15))
                if len(data) <= 256 << 10:
                    for lc in (0, 1):
                        best = shorter(best, 21, b"\1" + prefix + compact(data, lc=lc))
                elif len(best[1]) > len(data) // 8:
                    best = shorter(best, 21, b"\1" + prefix + compact(data, preset=3))
                if len(raw) <= AUTO_BLOCK and rows <= 131072 and len(best[1]) > 96:
                    # The short-block refinement uses Zstandard only.
                    align = aligned_time if zstd is not None or rows > ghx_binary.SHORT_ROWS else None
                    directory = ghx_binary.encode(raw, data, column, patched=True, quick=True,
                                                  refine_time=refine_time, refine_lane=refine_lane,
                                                  aligned_time=align, single_block=single_block and zstd is not None)
                    binary = ghx_binary.compact_directory(directory)
            # Preserve the level-19 trial if the original directory lost.
            # Compare the refined directory against the strongest challenger.
            if (best[0] == 8 and 16 << 10 < len(data) <= 1 << 20 and
                    512 <= len(best[1]) < len(data) // 8 and
                    not prefer_binary(len(binary) + lane_savings)):
                best = shorter(best, 8, prefix + zstandard(data, 19))
            if prefer_binary(len(binary)):
                best = shorter(best, 24, binary)

    if (32 << 10 <= len(raw) <= AUTO_BLOCK and
            (len(direct[1]) <= len(raw) // 512 or (best and len(best[1]) <= len(raw) // 512))):
        # Even a one-symbol dictionary stores a separate bit for every note.
        candidate = ghx_record_dictionary.body(raw, 0, max_distinct=256)
        if candidate is not None:
            body = candidate[0]
            direct = shorter(direct, 35, ghx_record_dictionary.OUTER.pack(0, 1, len(body)) +
                             zlib.compress(body, 9))
    if best and len(best[1]) + len(best[1]) // 50 < len(direct[1]):
        if decompress(*best, len(raw)) == raw:
            # Reuse the four other streams. Keep short columns on a fast
            # decoder and charge LZMA2 a margin on the complete directory.
            if best[0] == 24 and aligned_time:
                winner = None
                # Only Zstandard gets alternative short layouts. Keep
                # the original stride on ties and run LZMA2 at most once.
                streams = aligned_time if zstd is not None else aligned_time[:1]
                for stream in streams:
                    length = len(stream)
                    if length < 64 << 10 and zstd is not None:
                        codec, packed = 7, zstandard(stream, 19)
                    else:
                        codec, packed = 21, compact(stream, preset=6 | lzma.PRESET_EXTREME)
                    if len(packed) >= length:
                        continue
                    candidate = ghx_binary.compact_directory(directory, time_packet=(codec, length, packed))
                    margin = len(candidate) // 20 if codec == 21 else 0
                    if (len(candidate) + margin < len(best[1]) and
                            (winner is None or len(candidate) < len(winner))):
                        winner = candidate
                if winner is not None:
                    if decompress(24, winner, len(raw)) != raw:
                        fail("aligned time refinement mismatch")
                    if prior is not None:
                        prior.append(best[1])
                    return 24, winner
            # Refine only a verified winner, after all earlier decisions.
            if (best[0] == 8 and 16 << 10 < len(data) <= 1 << 20 and
                    256 <= len(best[1]) < len(data) // 32):
                frame = zstandard(data, 22)
                if 4 + len(frame) < len(best[1]):
                    # A marginal level-22 win can still miss long matches.
                    # Keep the original payload for the offset comparison.
                    size = len(best[1])
                    if size >= 512 and (size - 4 - len(frame)) * 64 < size:
                        params = zstd.ZstdCompressionParameters.from_level(
                            22, source_size=len(data), strategy=zstd.STRATEGY_BTOPT,
                            search_log=7, target_length=4096)
                        candidate = zstd.ZstdCompressor(compression_params=params).compress(data)
                        if len(candidate) < len(frame):
                            frame = candidate
                    if decompress(7, frame, len(data)) != data:
                        fail("ID 8 refinement mismatch")
                    if prior is not None:
                        prior.append(best[1])
                    return 8, prefix + frame
            return best
    if decompress(*direct, len(raw)) != raw:
        fail("automatic encoder roundtrip mismatch")
    return direct


def compress(raw, profile="auto"):
    """Choose one complete payload, including filter framing."""
    if profile == "auto":
        return _automatic(raw)
    new_predictor=profile=="absolute"
    if profile=="v38-absolute":profile="absolute"
    best = (0, raw)

    def offer(codec, data):
        nonlocal best
        if (len(data), codec) < (len(best[1]), best[0]):
            best = (codec, data)

    preset_cache={}
    def choose_preset(data,upper):
        if data not in preset_cache:
            # Keep cache bounded; unlike the ordinary column cache this is
            # an optional additional search, not a required transform.
            if len(preset_cache)>=128:preset_cache.clear()
            preset_cache[data]=ghx_preset.best(data,len(data)+1)
        packed=preset_cache[data]
        return packed if packed is not None and len(packed)<upper else None

    def offer_compact(data):
        if profile not in ("v25-absolute","v26-absolute","absolute"):return
        try:
            compact=ghx_binary.compact_directory(data)
            if len(compact)<len(best[1]) and decompress(24,compact,len(raw))==raw:offer(24,compact)
        except ValueError:
            pass  # do not discard an earlier valid candidate
        if profile=="absolute":
            try:
                candidate=ghx_binary.preset_directory(data,decompress,choose_preset)
                if len(candidate)<len(best[1]) and decompress(26,candidate,len(raw))==raw:offer(26,candidate)
            except ValueError:
                pass

    def try_codecs(data, shift=0, prefix=b""):
        offer(1+shift, prefix + zlib.compress(data, 1 if profile == "fast" else 9))
        if profile in ("balanced", "max"):
            # Predictive columns often contain many short near-matches.
            # Keep the original payload in contention, including framing.
            obj = zlib.compressobj(9, zlib.DEFLATED, 15, 9, zlib.Z_FILTERED)
            offer(1+shift, prefix + obj.compress(data) + obj.flush())
        if profile != "fast":
            offer(2+shift, prefix + bz2.compress(data, compresslevel=9))
        if profile in ("legacy-max", "max", "v02-absolute", "v03-absolute", "v04-absolute", "v11-absolute", "v12-absolute", "v13-absolute", "v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "absolute"):
            offer(3+shift, prefix + lzma.compress(data, format=lzma.FORMAT_XZ, preset=6))
        if profile in ("v02-absolute", "v03-absolute", "v04-absolute", "v11-absolute", "v12-absolute", "v13-absolute", "v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "absolute"):
            for strategy in (zlib.Z_FILTERED, zlib.Z_RLE, zlib.Z_HUFFMAN_ONLY):
                obj = zlib.compressobj(9, zlib.DEFLATED, 15, 9, strategy)
                offer(1+shift, prefix + obj.compress(data) + obj.flush())
            for level in (1, 5):
                offer(2+shift, prefix + bz2.compress(data, compresslevel=level))
            for preset in (3, 6 | lzma.PRESET_EXTREME):
                offer(3+shift, prefix + lzma.compress(data, format=lzma.FORMAT_XZ, preset=preset))

    def try_new(data, filtered=False):
        if profile not in ("v03-absolute", "v04-absolute", "v11-absolute", "v12-absolute", "v13-absolute", "v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "absolute"):
            return
        prefix = struct.pack("<I", len(data)) if filtered else b""
        if zstd is not None:
            for level in (3, 9, 19):
                encoded = zstd.ZstdCompressor(level=level, write_content_size=True,
                                              write_checksum=True).compress(data)
                params = zstd.get_frame_parameters(encoded)
                if params.window_size <= MAX_BLOCK:
                    offer(8 if filtered else 7, prefix + encoded)
        offer(10 if filtered else 9, prefix + ghx_rans.encode(data))

    column_cache = {}

    def choose_column(data):
        if data in column_cache:
            return column_cache[data]
        candidates = [(0, data), (1, zlib.compress(data, 9)),
                      (2, bz2.compress(data, compresslevel=9)),
                      (3, lzma.compress(data, format=lzma.FORMAT_XZ, preset=6)),
                      (9, ghx_rans.encode(data)), (12, ghx_mixed.context_encode(data))]
        if zstd is not None:
            for level in (3, 9, 19):
                encoded = zstd.ZstdCompressor(level=level, write_content_size=True,
                                              write_checksum=True).compress(data)
                if zstd.get_frame_parameters(encoded).window_size <= MAX_BLOCK:
                    candidates.append((7, encoded))
        result = min(candidates, key=lambda x: (len(x[1]), x[0]))
        column_cache[data] = result
        return result

    # The pure-Python arithmetic search is intentionally capped per candidate.
    def arithmetic_candidate(data):
        return ghx_arithmetic.encode(data) if len(data) <= 65536 else None

    def choose_advanced(data):
        best_column = choose_column(data)
        packed = arithmetic_candidate(data)
        if packed is not None and len(packed) < len(best_column[1]):
            return 13, packed
        return best_column

    try_codecs(raw)
    try_new(raw)
    if profile in ("v04-absolute", "v11-absolute", "v12-absolute", "v13-absolute", "v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "absolute"):
        offer(12, ghx_mixed.context_encode(raw))
    if profile in ("v11-absolute", "v12-absolute", "v13-absolute", "v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "absolute"):
        packed = arithmetic_candidate(raw)
        if packed is not None:
            offer(13, packed)
    if profile in ("balanced", "max", "v02-absolute", "v03-absolute", "v04-absolute", "v11-absolute", "v12-absolute", "v13-absolute", "v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "absolute"):
        filtered = ghx_columns.transform(raw)
        if len(filtered) <= MAX_BLOCK:
            try_codecs(filtered, shift=3, prefix=struct.pack("<I", len(filtered)))
            try_new(filtered, filtered=True)
            if profile == "max" or new_predictor:
                # Codec 21 mode 1 carries a four-byte filtered extent.
                for stream in ghx_lzma.short_columns(filtered):
                    offer(21, b"\1" + struct.pack("<I", len(filtered)) + stream)
            if profile in ("v04-absolute", "v11-absolute", "v12-absolute", "v13-absolute", "v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "absolute"):
                mixed = ghx_mixed.encode(filtered, choose_column)
                offer(11, mixed)
                if profile in ("v11-absolute", "v12-absolute", "v13-absolute", "v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "absolute"):
                    offer(15, ghx_mixed.compact(mixed))
                    offer(15, ghx_mixed.compact(ghx_mixed.encode(filtered, choose_advanced)))
                    packed = arithmetic_candidate(filtered)
                    if packed is not None:
                        offer(14, struct.pack("<I", len(filtered))+packed)
    if profile in ("v12-absolute", "v13-absolute", "v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "absolute"):
        try:
            candidate = ghx_binary.encode(raw, filtered, choose_column)
            offer_compact(candidate)
            if len(candidate) < len(best[1]) and ghx_binary.decode(candidate, len(raw), decompress) == raw:
                offer(16, candidate)
        except ValueError:
            pass  # noncanonical or out-of-profile numeric tokens retain old codecs
    if profile in ("v13-absolute", "v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "absolute"):
        try:
            candidate = ghx_binary.encode(raw, filtered, choose_column, ghx_ieee.candidates)
            offer_compact(candidate)
            if len(candidate) < len(best[1]) and ghx_binary.decode(candidate, len(raw), decompress, ghx_ieee.expand) == raw:
                offer(17, candidate)
        except ValueError:
            pass
    if profile in ("v14-absolute", "v20-absolute", "v21-absolute", "v22-absolute", "v23-absolute", "v25-absolute", "v26-absolute", "absolute"):
        try:
            candidate=ghx_binary.encode(raw,filtered,choose_column,ghx_ieee.candidates,
                                        lambda tokens:ghx_entropy.candidates(tokens,zstd))
            offer_compact(candidate)
            if len(candidate)<len(best[1]) and ghx_binary.decode(candidate,len(raw),decompress,
                        ghx_ieee.expand,ghx_entropy.expand)==raw:
                offer(18,candidate)
        except ValueError:
            pass
    if profile in ("v20-absolute","v21-absolute","v22-absolute","v23-absolute","v25-absolute","v26-absolute","absolute"):
        for mode in range(4):
            try:
                candidate=ghx_cross.encode(raw,mode,choose_column)
                if len(candidate)<len(best[1]) and ghx_cross.decode(candidate,len(raw),decompress)==raw:
                    offer(19,candidate)
            except ValueError:
                pass
    if profile in ("v21-absolute","v22-absolute","v23-absolute","v25-absolute","v26-absolute","absolute") and len(filtered)<=MAX_BLOCK:
        cache={};plane_cache={}
        def encode_context_plane(data):
            if data not in plane_cache:plane_cache[data]=ghx_context.encode(data)
            return plane_cache[data]
        def choose_context(data):
            if data not in cache:
                chosen=choose_column(data)
                if 32<=len(data)<=ghx_context.MAX_SEARCH:
                    packed=ghx_context.encode(data)
                    if len(packed)<len(chosen[1]):chosen=(20,packed)
                cache[data]=chosen
            return cache[data]
        try:
            candidate=ghx_binary.encode(raw,filtered,choose_context,ghx_ieee.candidates,
                                         lambda tokens:ghx_entropy.candidates(tokens,zstd,encode_context_plane))
            offer_compact(candidate)
            if len(candidate)<len(best[1]) and decompress(20,candidate,len(raw))==raw:
                offer(20,candidate)
        except ValueError:
            pass
    if profile in ("v22-absolute","v23-absolute","v25-absolute","v26-absolute","absolute"):
        offer(21,b"\0"+ghx_lzma.candidates(raw))
        if len(filtered)<=MAX_BLOCK:
            offer(21,b"\1"+struct.pack("<I",len(filtered))+ghx_lzma.candidates(filtered))
            lzma_cache={}
            def encode_lzma(data):
                if data not in lzma_cache:lzma_cache[data]=ghx_lzma.candidates(data)
                return lzma_cache[data]
            def choose_lzma(data):
                previous=choose_context(data)
                packed=encode_lzma(data)
                return (21,packed) if len(packed)<len(previous[1]) else previous
            try:
                candidate=ghx_binary.encode(raw,filtered,choose_lzma,ghx_ieee.candidates,
                    lambda tokens:ghx_entropy.candidates(tokens,zstd,encode_context_plane,encode_lzma))
                offer_compact(candidate)
                if len(candidate)<len(best[1]) and decompress(22,candidate,len(raw))==raw:offer(22,candidate)
            except ValueError:
                pass
    if profile in ("v23-absolute","v25-absolute","v26-absolute","absolute") and len(filtered)<=MAX_BLOCK:
        try:
            candidate=ghx_binary.encode(raw,filtered,choose_lzma,
                lambda tokens:ghx_ieee.candidates(tokens,True),
                lambda tokens:ghx_entropy.candidates(tokens,zstd,encode_context_plane,encode_lzma),
                patched=True)
            offer_compact(candidate)
            if len(candidate)<len(best[1]) and decompress(23,candidate,len(raw))==raw:offer(23,candidate)
        except ValueError:
            pass
    if profile in ("v26-absolute","absolute"):
        # Search all suffix/previous-lane context combinations. 0..3
        # additionally test a larger lane-only hash table.
        for mode in range(16):
            try:
                candidate=ghx_cross.encode(raw,mode,choose_column,True)
                if len(candidate)<len(best[1]) and decompress(25,candidate,len(raw))==raw:offer(25,candidate)
            except ValueError:
                pass
    if new_predictor:
        for policy in ("fixed","context","all"):
            try:
                candidate,_=ghx_predictor.encode(raw,policy,True)
                if len(candidate)<len(best[1]) and ghx_predictor.decode(candidate,len(raw),decompress)==raw:
                    offer(30,candidate)
            except ValueError:pass
    if new_predictor:
        try:
            candidate=ghx_record_dictionary.encode(raw,len(best[1]))
            if candidate is not None:offer(35,candidate)
        except ValueError:pass
    if new_predictor:
        try:
            candidate=ghx_binary_entropy.encode(raw,len(best[1]))
            if candidate is not None:offer(40,candidate)
        except ValueError:pass
    return best


def decompress(codec, packed, size):
    if type(size) is not int or not 0 < size <= MAX_BLOCK or not 0 < len(packed) <= MAX_BLOCK:
        fail("invalid block extent")
    if codec == 40:
        return ghx_binary_entropy.decode(packed,size)
    if codec == 35:
        return ghx_record_dictionary.decode(packed,size)
    if codec == 30:
        return ghx_predictor.decode(packed,size,decompress)
    if codec == 21:
        if not packed:fail("missing raw LZMA2 mode")
        if packed[0]==0:return ghx_lzma.decode(packed[1:],size)
        if packed[0]!=1 or len(packed)<=5:fail("invalid raw LZMA2 mode")
        n=struct.unpack_from("<I",packed,1)[0]
        if not 24<=n<=MAX_BLOCK:fail("invalid filtered LZMA2 size")
        return ghx_columns.restore(ghx_lzma.decode(packed[5:],n),size)
    if codec == 26:
        return ghx_binary.decode(packed,size,decompress,lambda d,n:ghx_ieee.expand(d,n,True),
                   lambda d,n,u:ghx_entropy.expand(d,n,u,ghx_context.decode,ghx_lzma.decode),
                   ghx_context.decode,ghx_lzma.decode,True,True,ghx_preset.decode)
    if codec == 25:
        return ghx_cross.decode(packed,size,decompress,True)
    if codec == 24:
        return ghx_binary.decode(packed,size,decompress,lambda d,n:ghx_ieee.expand(d,n,True),
                   lambda d,n,u:ghx_entropy.expand(d,n,u,ghx_context.decode,ghx_lzma.decode),
                   ghx_context.decode,ghx_lzma.decode,True,True)
    if codec == 23:
        return ghx_binary.decode(packed,size,decompress,lambda d,n:ghx_ieee.expand(d,n,True),
                   lambda d,n,u:ghx_entropy.expand(d,n,u,ghx_context.decode,ghx_lzma.decode),
                   ghx_context.decode,ghx_lzma.decode,True)
    if codec == 22:
        return ghx_binary.decode(packed,size,decompress,ghx_ieee.expand,
                   lambda d,n,u:ghx_entropy.expand(d,n,u,ghx_context.decode,ghx_lzma.decode),
                   ghx_context.decode,ghx_lzma.decode)
    if codec == 20:
        return ghx_binary.decode(packed,size,decompress,ghx_ieee.expand,
                                 lambda d,n,u:ghx_entropy.expand(d,n,u,ghx_context.decode),ghx_context.decode)
    if codec == 19:
        return ghx_cross.decode(packed,size,decompress)
    if codec == 18:
        return ghx_binary.decode(packed,size,decompress,ghx_ieee.expand,ghx_entropy.expand)
    if codec == 17:
        return ghx_binary.decode(packed, size, decompress, ghx_ieee.expand)
    if codec == 16:
        return ghx_binary.decode(packed, size, decompress)
    if codec == 13:
        return ghx_arithmetic.decode(packed, size)
    if codec == 14:
        if len(packed) <= 4:
            fail("truncated arithmetic columns")
        length = struct.unpack_from("<I", packed)[0]
        if not ghx_columns.HEAD.size <= length <= MAX_BLOCK:
            fail("invalid filtered size")
        return ghx_columns.restore(ghx_arithmetic.decode(packed[4:], length), size)
    if codec == 15:
        return ghx_mixed.decode_compact(packed, size, decompress)
    if codec == 11:
        return ghx_mixed.decode(packed, size, decompress)
    if codec == 12:
        return ghx_mixed.context_decode(packed, size)
    if codec in (8, 10):
        if len(packed) <= 4:
            fail("truncated filtered payload")
        filtered_size = struct.unpack_from("<I", packed)[0]
        if not ghx_columns.HEAD.size <= filtered_size <= MAX_BLOCK:
            fail("invalid filtered size")
        return ghx_columns.restore(decompress(codec - 1, packed[4:], filtered_size), size)
    if codec == 9:
        return ghx_rans.decode(packed, size)
    if codec == 7:
        if zstd is None:
            fail("Zstandard codec requires pip install -r requirements-codecs.txt")
        try:
            if packed[:4] != b"\x28\xb5\x2f\xfd":
                fail("invalid Zstandard frame magic")
            params = zstd.get_frame_parameters(packed)
            if params.content_size != size or params.window_size > MAX_BLOCK or params.dict_id:
                fail("invalid Zstandard frame parameters")
            result = zstd.ZstdDecompressor().decompress(packed, max_output_size=size,
                                                        allow_extra_data=False)
        except zstd.ZstdError as exc:
            raise GHXError("invalid Zstandard stream") from exc
        if len(result) != size:
            fail("wrong Zstandard output size")
        return result
    if codec in (4, 5, 6):
        if len(packed) <= 4:
            fail("truncated filtered payload")
        filtered_size = struct.unpack_from("<I", packed)[0]
        if not ghx_columns.HEAD.size <= filtered_size <= MAX_BLOCK:
            fail("invalid filtered size")
        return ghx_columns.restore(decompress(codec - 3, packed[4:], filtered_size), size)
    if codec == 0:
        raw = packed
    elif codec == 1:
        d = zlib.decompressobj()
        raw = d.decompress(packed, size + 1)
        if not d.eof or d.unconsumed_tail or d.unused_data:
            fail("invalid DEFLATE stream")
    elif codec in (2, 3):
        d = (bz2.BZ2Decompressor() if codec == 2 else
             lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=128 << 20))
        raw = d.decompress(packed, max_length=size + 1)
        if not d.eof or d.unused_data:
            fail("invalid compressed stream")
    else:
        fail("unknown codec")
    if len(raw) != size:
        fail("decoded block size mismatch")
    return raw


@contextmanager
def atomic_output(destination, binary=True):
    path = Path(destination)
    mode = "wb" if binary else "w"
    kwargs = {} if binary else {"encoding": "utf-8", "newline": "\n"}
    fd, name = tempfile.mkstemp(prefix=".ghx-", dir=path.parent)
    try:
        with os.fdopen(fd, mode, **kwargs) as f:
            yield f
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def distinct(source, destination):
    if Path(source).resolve() == Path(destination).resolve():
        fail("source and destination must differ")
    if Path(destination).exists() and os.path.samefile(source, destination):
        fail("source and destination must differ")


def _section_manifest(plain, size):
    """Try separate DEFLATE blocks for repeated section headers in one GHXD stream."""
    # Byte matches only guide compression. Nested objects or punctuation in
    # strings can move a boundary but cannot change the manifest itself.
    notes = plain.find(b'"notes":[')
    if notes < 0:
        return None
    separator = plain.find(b'},{', notes)
    if separator < 0:
        return None
    first = separator + 2
    last = plain.find(b'}]', first) + 1
    if last - first < 2048:
        return None
    stream = zlib.compressobj(9, zdict=MANIFEST_DICTIONARY)
    data = memoryview(plain)
    return b"".join((size, stream.compress(data[:first]), stream.flush(zlib.Z_BLOCK),
                     stream.compress(data[first:last]), stream.flush(zlib.Z_BLOCK),
                     stream.compress(data[last:]), stream.flush()))


def _stored_manifest(raw, compressed, dictionary):
    """Choose the smallest complete envelope. Keep historical ties stable."""
    if not 0 < len(raw) <= manifest_budget():
        fail("manifest exceeds limit")
    tag = b"GHXE"
    if compressed and len(raw)<=COMPRESSED_MANIFEST_MAX:
        plain = raw
        size = struct.pack("<I", len(plain))
        candidate = size + zlib.compress(plain, 9)
        if len(candidate) < len(raw):
            raw, tag = candidate, b"GHXZ"
        if dictionary and len(plain) <= 1 << 20:
            stream = zlib.compressobj(9, zdict=MANIFEST_DICTIONARY)
            preset = size + stream.compress(plain) + stream.flush()
            if len(preset) <= len(plain) // 8:
                split = _section_manifest(plain, size)
                if split is not None and len(split) < len(preset):
                    preset = split
            if len(preset) < len(raw):
                raw, tag = preset, b"GHXD"
    return tag, raw


def _emit_manifest(out, tag, raw):
    offset = out.tell()
    out.write(raw)
    out.write(FOOTER.pack(tag, offset, len(raw), digest(raw)))
    return tag != b"GHXE"


def write_manifest(out, raw, compressed=False, *, dictionary=False):
    return _emit_manifest(out, *_stored_manifest(raw, compressed, dictionary))


def _plain_bound(text):
    # Bounds.values() already prints ordinary fractions in fixed point.
    # Check the width before formatting, even for exponents near 10**9.
    if "+" in text:
        value = Decimal(text)
        if value.adjusted() + 1 + value.is_signed() <= len(text):
            return format(value, "f")
    return text


def _flat_envelope(meta, raw, compressed, automatic):
    tag, stored = _stored_manifest(raw, compressed, automatic)
    if automatic and compressed and len(raw) <= 1 << 20 and "temporal" in meta:
        bounds = meta["temporal"]
        # Numeric strings are ASCII. Each triple adds six quotes, two
        # brackets, two commas and a separator except after the last row.
        if (any("+" in t for entry in bounds for t in entry) and
                sum(11 + sum(map(len, entry)) for entry in bounds) - 1 <= 64 << 10):
            plain = [[_plain_bound(t) for t in entry] for entry in bounds]
            if plain != bounds:
                trial = encode_json(dict(meta, temporal=plain)).encode("utf-8")
                other_tag, other = _stored_manifest(trial, True, True)
                if len(other) < len(stored):
                    return other_tag, other, True
    return tag, stored, False


def _restore_prior(layout, codec, rows):
    return layout == "prior" or (codec == 24 and (
        layout == "original_time" or
        (layout == "original_short_time" and rows <= ghx_binary.SHORT_ROWS)))


def _emit_flat_tail(scratch, out, layout, expected):
    """Replay one layout from a shared sequence of temporary frame pairs."""
    end = scratch.tell()
    scratch.seek(0)
    start = out.tell()
    while scratch.tell() < end:
        old_size, = struct.unpack("<I", exact_read(scratch, 4))
        header = exact_read(scratch, BLOCK.size)
        magic, codec, reserved, rows, raw_size, size, checksum = BLOCK.unpack(header)
        if not 0 < size <= MAX_BLOCK or old_size > MAX_BLOCK:
            fail("invalid flat suffix extent")
        replace = old_size != 0 and _restore_prior(layout, codec, rows)
        if replace:
            header = BLOCK.pack(magic, codec, reserved, rows, raw_size, old_size, checksum)
        out.write(header)
        for remaining, keep in ((size, not replace), (old_size, replace)):
            while remaining:
                data = exact_read(scratch, min(remaining, 65536))
                if keep:
                    out.write(data)
                remaining -= len(data)
    if out.tell() - start != expected:
        fail("flat suffix size mismatch")


def pack(source, destination, profile="auto", block_size=None, indexed=None,
         compressed_manifest=None, max_notes=DEFAULT_LIMIT, adaptive=False, reuse_identical_blocks=True):
    if block_size is None:
        block_size = AUTO_BLOCK if profile == "auto" else 1 << 20
    optional_index = indexed is None and profile == "auto"
    if indexed is None:
        indexed = profile == "auto"
    if compressed_manifest is None:
        compressed_manifest = profile == "auto"
    if profile not in PROFILES or not 1 <= block_size <= MAX_BLOCK:
        fail("invalid compression settings")
    if type(max_notes) is not int or not 0 <= max_notes < 2**64:
        fail("invalid note budget")
    distinct(source, destination)
    offsets, raw = [], bytearray()
    temporal, bounds = [], ghx_index.Bounds()
    count = total = 0
    prior = []
    flat_auto = profile == "auto" and compressed_manifest and not adaptive
    def encode(data):
        if not flat_auto:
            return compress(data, profile)
        # A fixed window has one part. A cache hit reuses both packets.
        prior.clear()
        return _automatic(data, prior=prior)

    window = ghx_segment.WindowCache(encode, adaptive, reuse_identical_blocks)
    with open(source, encoding="utf-8") as src, atomic_output(destination) as out, ExitStack() as scratch:
        out.write(HEADER.pack(b"GHX1", 2 if indexed else 1))
        tail = prior_offsets = mixed_offsets = short_offsets = None
        prior_bytes = refined_bytes = time_saved = short_saved = 0
        first_codec = None
        first_time_short = False
        previous_packet = last_frame = paired_frame = None

        def omit_index(error):
            nonlocal indexed
            if not optional_index:
                raise error
            # Revisions 1 and 2 have identical physical blocks. Patch only
            # the temporary header and omit all bounds, including prior ones.
            indexed = False
            temporal.clear()
            position = out.tell()
            out.seek(0)
            out.write(HEADER.pack(b"GHX1", 1))
            out.seek(position)

        def flush(final=False):
            nonlocal count, bounds, tail, prior_offsets, prior_bytes, refined_bytes
            nonlocal mixed_offsets, time_saved, first_codec
            nonlocal short_offsets, short_saved, first_time_short
            nonlocal previous_packet, last_frame, paired_frame
            if not count:
                return
            data = bytes(raw)
            # A sole frame cannot move another offset or be reused later.
            if final and count == total and flat_auto:
                codec, stored = _automatic(data, single_block=True)
                parts = [(data, count, codec, stored)]
            else:
                parts = window.choose(data, count)
            for part,rows,codec,stored in parts:
                # Only a smaller non-final frame can move a later offset.
                if prior and tail is None and not final:
                    tail = scratch.enter_context(tempfile.SpooledTemporaryFile(max_size=2 << 20))
                    prior_offsets = offsets.copy()
                    first_codec = codec
                checksum = digest(part)

                def frame(payload):
                    return BLOCK.pack(b"BLK1", codec, b"\0"*3, rows, len(part), len(payload), checksum), payload

                if tail is None:
                    offsets.append(out.tell())
                    out.writelines(frame(stored))
                else:
                    # Preserve the layout that only aligns long ID 24 blocks.
                    # Copy its prefix before extending the other tables.
                    if 0 < short_saved < time_saved:
                        if short_offsets is None:
                            prefix = (mixed_offsets or prior_offsets) if first_time_short else offsets
                            short_offsets = prefix.copy()
                        short_offsets.append(out.tell() + refined_bytes + short_saved)
                    # The pre-alignment writer refined ID 8 alone. Its offsets
                    # match an existing table until both codecs move a block.
                    if 0 < time_saved < prior_bytes - refined_bytes:
                        if mixed_offsets is None:
                            mixed_offsets = (prior_offsets if first_codec == 24 else offsets).copy()
                        mixed_offsets.append(out.tell() + refined_bytes + time_saved)
                    prior_offsets.append(out.tell() + prior_bytes)
                    offsets.append(out.tell() + refined_bytes)
                    # The final packet cannot move a later offset. Keep
                    # adjacent identical packets paired for the native cache.
                    if final:
                        last_frame = frame(stored)
                        if prior and (codec, rows, prior[0]) == previous_packet:
                            paired_frame = frame(prior[0])
                    else:
                        previous_packet = (codec, rows, prior[0]) if prior else None
                        # One BLK1 header and payload per physical frame.
                        # Only a different prior payload needs extra space.
                        old_size = len(prior[0]) if prior else 0
                        tail.write(struct.pack("<I", old_size))
                        tail.writelines(frame(stored))
                        if prior:
                            tail.write(prior[0])
                            if codec == 24:
                                if not time_saved:
                                    first_time_short = rows <= ghx_binary.SHORT_ROWS
                                if rows <= ghx_binary.SHORT_ROWS:
                                    short_saved += old_size - len(stored)
                                time_saved += old_size - len(stored)
                        prior_bytes += BLOCK.size + (old_size or len(stored))
                        refined_bytes += BLOCK.size + len(stored)
                if indexed:
                    try:
                        entry=bounds.values() if len(parts)==1 else ghx_segment.bounds(part,decode_json,ghx_index.Bounds)
                        ghx_index.parse_entry(entry)
                        temporal.append(entry)
                    except ghx_index.IndexLimit as error:
                        omit_index(error)
            bounds=ghx_index.Bounds()
            raw.clear()
            count = 0

        def emit(section, note):
            nonlocal count, total
            if total >= max_notes:
                fail("note budget exceeded")
            payload = encode_json(note).encode("utf-8")
            if not 0 < len(payload) <= MAX_NOTE or section >= 2**32:
                fail("note or section exceeds format limit")
            record = RECORD.pack(section, len(payload)) + payload
            if raw and len(raw) + len(record) > block_size:
                flush()
            if indexed:
                try:
                    bounds.add(note)
                except ghx_index.IndexLimit as error:
                    omit_index(error)
            raw.extend(record)
            count += 1
            total += 1

        chart = parse_chart(src, emit)
        flush(final=True)
        meta = {"chart": chart, "blocks": offsets, "notes": total}
        if indexed:
            meta["temporal"] = temporal
        manifest = encode_json(meta).encode("utf-8")
        tag, stored, plain = _flat_envelope(meta, manifest, compressed_manifest, profile == "auto")
        if tail is not None:
            # The prefix and footer lengths are identical. Compare the
            # complete suffixes, including each compressed offset table.
            layout, expected, best_cost = "refined", refined_bytes, len(stored)
            for trial, table, extent in (("prior", prior_offsets, prior_bytes),
                                         ("original_time", mixed_offsets, refined_bytes + time_saved),
                                         ("original_short_time", short_offsets, refined_bytes + short_saved)):
                if table is None:
                    continue
                extra = extent - refined_bytes
                if paired_frame and _restore_prior(trial, *previous_packet[:2]):
                    extra += len(paired_frame[1]) - len(last_frame[1])
                if extra >= best_cost:
                    continue
                meta["blocks"] = table
                previous = encode_json(meta).encode("utf-8")
                if len(previous) > manifest_budget():
                    continue
                old_tag, old_stored, old_plain = _flat_envelope(meta, previous, True, True)
                cost = len(old_stored) + extra
                # Keep the existing tie rules. A mixed layout must win outright.
                prefer_previous = not old_plain if old_plain != plain else (not prior or paired_frame)
                if cost < best_cost or (cost == best_cost and trial == "prior" and prefer_previous):
                    tag, stored = old_tag, old_stored
                    layout, expected, best_cost = trial, extent, cost
            if paired_frame and _restore_prior(layout, *previous_packet[:2]):
                last_frame = paired_frame
            _emit_flat_tail(tail, out, layout, expected)
            out.writelines(last_frame)
        _emit_manifest(out, tag, stored)
    return total


def optimize(source, destination, profile="absolute", block_sizes=(262144, 1048576, 4194304, 8388608), indexed=False,
             compressed_manifest=False, max_notes=DEFAULT_LIMIT, adaptive=False):
    """Finite full-container search. Verify the winner before atomic publication."""
    distinct(source, destination)
    sizes = tuple(sorted(set(block_sizes)))
    if not sizes or len(sizes)>16 or any(type(n) is not int or not 1 <= n <= MAX_BLOCK for n in sizes):
        fail("invalid block-size search")
    def fingerprint():
        h=hashlib.sha256()
        with open(source,"rb") as f:
            for chunk in iter(lambda:f.read(1<<20),b""):h.update(chunk)
        return h.digest()
    initial=fingerprint()
    with tempfile.TemporaryDirectory(prefix=".ghx-search-", dir=Path(destination).parent) as tmp:
        winner = Path(tmp) / "winner.ghx"
        candidate = Path(tmp) / "candidate.ghx"
        best = None
        total = None
        for size in sizes:
            count = pack(source, candidate, profile, size, indexed=indexed,
                         compressed_manifest=compressed_manifest,max_notes=max_notes,adaptive=adaptive)
            if fingerprint()!=initial:
                fail("source changed during search")
            if total is not None and count != total:
                fail("source changed during search")
            total = count
            key = (candidate.stat().st_size, size)
            if best is None or key < best:
                os.replace(candidate, winner)
                best = key
            else:
                candidate.unlink()
        verify(winner, source, limit=total)
        import validate_ghx
        if validate_ghx.validate(winner, max_notes=total)["actual_notes"] != total:
            fail("independent validation failed")
        if fingerprint()!=initial:
            fail("source changed during verification")
        os.replace(winner, destination)
    return total, best[1]


def exact_read(f, size):
    data = f.read(size)
    if len(data) != size:
        fail("truncated file")
    return data


class Reader:
    def __init__(self, path):
        self.file = open(path, "rb")
        try:
            self._open()
        except BaseException:
            self.file.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.file.close()

    def _open(self):
        f = self.file
        magic, self.revision = HEADER.unpack(exact_read(f, HEADER.size))
        if magic != b"GHX1" or self.revision not in (1, 2):
            fail("unsupported GHX header")
        size = f.seek(0, os.SEEK_END)
        if size < HEADER.size + FOOTER.size:
            fail("truncated GHX")
        f.seek(-FOOTER.size, os.SEEK_END)
        magic, start, length, checksum = FOOTER.unpack(exact_read(f, FOOTER.size))
        if (magic not in (b"GHXE",b"GHXZ",b"GHXD") or start < HEADER.size or not 0 < length <= manifest_budget()
                or start + length + FOOTER.size != size):
            fail("invalid manifest location")
        f.seek(start)
        raw = exact_read(f, length)
        if digest(raw) != checksum:
            fail("manifest hash mismatch")
        self.manifest_tag = magic
        self.compressed_manifest = magic != b"GHXE"
        if self.compressed_manifest:
            raw = expand_manifest(raw, dictionary=magic == b"GHXD")
        self.manifest = decode_json(raw)
        keys = {"chart", "blocks", "notes"} | ({"temporal"} if self.revision == 2 else set())
        if not isinstance(self.manifest, dict) or set(self.manifest) != keys:
            fail("invalid manifest")
        self.chart = self.manifest["chart"]
        self.sections = sections_of(self.chart)
        self.offsets = self.manifest["blocks"]
        self.total = self.manifest["notes"]
        self.end = start
        if type(self.total) is not int or not 0 <= self.total < 2**64 or not isinstance(self.offsets, list):
            fail("invalid manifest counts")
        self.temporal = None
        if self.revision == 2:
            entries = self.manifest["temporal"]
            if not isinstance(entries, list) or len(entries) != len(self.offsets):
                fail("invalid temporal index length")
            self.temporal = [ghx_index.parse_entry(entry) for entry in entries]
        previous = HEADER.size - 1
        for offset in self.offsets:
            if type(offset) is not int or not previous < offset < start:
                fail("invalid block offset")
            previous = offset
        if (self.offsets[0] if self.offsets else start) != HEADER.size:
            fail("unexpected data before first block")

    def block_payload(self,i):
        """Read a bounded physical block; callers must verify its raw digest."""
        f=self.file;start=self.offsets[i]
        end=self.offsets[i+1] if i+1<len(self.offsets) else self.end
        f.seek(start)
        if self.revision>=4:
            if end-start<36:fail("truncated compact block")
            codec=exact_read(f,1)[0]
            def var():
                n=0
                for j in range(4):
                    if f.tell()>=end-32:fail("truncated compact block integer")
                    b=exact_read(f,1)[0];n|=(b&127)<<(7*j)
                    if b<128:
                        if j and not b:fail("noncanonical compact block integer")
                        return n
                fail("oversized compact block integer")
            count=var();size=var();checksum=exact_read(f,32)
            stored=end-f.tell()
        else:
            magic,codec,reserved,count,size,stored,checksum=BLOCK.unpack(exact_read(f,BLOCK.size))
            if magic!=b"BLK1" or reserved!=b"\0"*3 or start+BLOCK.size+stored!=end:
                fail("invalid block header")
        if not 0<size<=MAX_BLOCK or not 0<stored<=MAX_BLOCK or not 0<count<=size//RECORD.size:
            fail("invalid block sizes")
        return codec,count,size,checksum,exact_read(f,stored)

    def decode_payload(self,codec,payload,size):
        return decompress(codec,payload,size)

    def block_records(self, i):
        codec,count,size,checksum,payload=self.block_payload(i)
        # Exact byte key; every physical block hash and record is checked.
        key=(codec,size,payload)
        cached=getattr(self,"_decoded_window",None)
        raw=cached[1] if cached is not None and cached[0]==key else self.decode_payload(codec,payload,size)
        if digest(raw) != checksum:
            fail("block hash mismatch")
        self._decoded_window=(key,raw)
        pos = 0
        bounds = ghx_index.Bounds() if self.temporal is not None else None
        # A block-local cache for short, identical tokens only. Keep immutable
        # scalar fields and give every physical occurrence its own list.
        recent = {}
        for _ in range(count):
            if pos + RECORD.size > len(raw):
                fail("truncated record")
            section, length = RECORD.unpack_from(raw, pos)
            pos += RECORD.size
            if (not 0 < length <= MAX_NOTE or pos + length > len(raw) or
                    section >= len(self.sections) or "sectionNotes" not in self.sections[section]):
                fail("invalid record length or section")
            data = raw[pos:pos + length]
            prior = recent.get(data) if length <= 128 else None
            if prior is not None:
                note = list(prior)
            else:
                note = _record_note(data)
                if (length <= 128 and len(recent) < 1024 and
                        (len(note) == 3 or (len(note) == 4 and type(note[3]) not in (dict, list)))):
                    recent[data] = tuple(note)
            if bounds is not None:
                bounds.add(note)
            pos += length
            yield section, note
        if pos != len(raw):
            fail("trailing block data")
        if bounds is not None and (bounds.low, bounds.high, bounds.end) != self.temporal[i]:
            fail("temporal index differs from actual records")

    def records(self, limit=DEFAULT_LIMIT):
        if type(limit) is not int or not 0 <= limit < 2**64 or self.total > limit:
            fail("note limit exceeded; use an appropriate explicit validation budget")
        seen, previous = 0, -1
        for i in range(len(self.offsets)):
            for section, note in self.block_records(i):
                seen += 1
                if seen > limit or seen > self.total or section < previous:
                    fail("note count or section ordering mismatch")
                previous = section
                yield section, note
        if seen != self.total:
            fail("actual record count differs from manifest")


def verify(path, source=None, limit=DEFAULT_LIMIT):
    with Reader(path) as reader:
        records = reader.records(limit)
        if source is None:
            return sum(1 for _ in records)
        count = 0

        def compare(section, note):
            nonlocal count
            actual = next(records, None)
            if actual is None or actual[0] != section or encode_json(actual[1]) != encode_json(note):
                fail("source note differs at index " + str(count))
            count += 1

        with open(source, encoding="utf-8") as f:
            chart = parse_chart(f, compare)
        if next(records, None) is not None or encode_json(chart) != encode_json(reader.chart):
            fail("source chart metadata or length differs")
        return count


def write_chart(chart, records, write, write_note):
    """Fill the section skeleton from a sorted stream. Keep only the next record.

    write receives JSON text. write_note serializes a single record, allowing
    strict archives to retain the original UTF-8 bytes of each note array.
    """
    records = iter(records)
    current = next(records, None)

    def obj(value, special):
        write("{")
        for i, (key, val) in enumerate(value.items()):
            if i:
                write(",")
            write(encode_json(key) + ":")
            if key in special:
                special[key](val)
            else:
                write(encode_json(val))
        write("}")

    def sections(values):
        nonlocal current
        write("[")
        for i, section in enumerate(values):
            if i:
                write(",")

            def notes(_):
                nonlocal current
                write("[")
                first = True
                while current is not None and current[0] == i:
                    if not first:
                        write(",")
                    write_note(current[1])
                    first = False
                    current = next(records, None)
                write("]")
            obj(section, {"sectionNotes": notes})
        write("]")

    obj(chart, {"song": lambda value: obj(value, {"notes": sections})})
    if current is not None:
        fail("unconsumed notes")
    write("\n")


def unpack(source, destination, limit=DEFAULT_LIMIT):
    distinct(source, destination)
    with Reader(source) as reader, atomic_output(destination, binary=False) as out:
        write_chart(reader.chart, reader.records(limit), out.write,
                    lambda note: out.write(encode_json(note)))
        return reader.total


def add_index(source, destination, limit=DEFAULT_LIMIT, compressed_manifest=False):
    """Validate existing archive, copy compressed blocks unchanged, add index."""
    distinct(source, destination)
    with Reader(source) as reader:
        if type(limit) is not int or not 0 <= limit < 2**64 or reader.total > limit:
            fail("note limit exceeded")
        temporal=[]
        total, previous=0,-1
        for i in range(len(reader.offsets)):
            bounds=ghx_index.Bounds()
            for section,note in reader.block_records(i):
                if section<previous or total>=reader.total or total>=limit:
                    fail("note ordering or count mismatch")
                previous=section
                total+=1
                bounds.add(note)
            entry=bounds.values()
            ghx_index.parse_entry(entry)
            temporal.append(entry)
        if total!=reader.total:
            fail("actual note count differs from manifest")
        meta={"chart":reader.chart,"blocks":reader.offsets,"notes":total,"temporal":temporal}
        manifest=encode_json(meta).encode("utf-8")
        if len(manifest)>manifest_budget():
            fail("manifest exceeds limit")
        with atomic_output(destination) as out:
            out.write(HEADER.pack(b"GHX1",2))
            reader.file.seek(HEADER.size)
            remaining=reader.end-HEADER.size
            while remaining:
                data=exact_read(reader.file,min(1<<20,remaining))
                out.write(data)
                remaining-=len(data)
            write_manifest(out,manifest,compressed_manifest)
        return total


def expand_manifest(stored, *, dictionary=False):
    if len(stored)<=4:
        fail("truncated compressed manifest")
    n=struct.unpack_from("<I",stored)[0]
    if not 0<n<=manifest_budget():
        fail("invalid expanded manifest size")
    if len(stored) < 6 or bool(stored[5] & 32) != dictionary:
        fail("manifest dictionary flag mismatch")
    stream = zlib.decompressobj(zdict=MANIFEST_DICTIONARY) if dictionary else zlib.decompressobj()
    try:
        raw = stream.decompress(stored[4:], n+1)
    except zlib.error as exc:
        raise GHXError("invalid compressed manifest stream") from exc
    if len(raw)!=n or not stream.eof or stream.unused_data or stream.unconsumed_tail:
        fail("invalid compressed manifest stream")
    return raw


def repack_manifest(source,destination,plain=False,max_notes=DEFAULT_LIMIT):
    """Copy all blocks exactly; change only the manifest envelope."""
    import validate_ghx
    distinct(source,destination)
    dest=Path(destination)
    if dest.exists() or dest.is_symlink():
        fail("destination already exists")
    with Reader(source) as reader:
        # Validate source, then copy and validate destination independently.
        n=validate_ghx.validate(source,max_notes)["actual_notes"]
        length=reader.file.seek(0,os.SEEK_END)-reader.end-FOOTER.size
        if not 0<length<=manifest_budget():
            fail("invalid manifest envelope")
        reader.file.seek(reader.end)
        stored=exact_read(reader.file,length+FOOTER.size)
        payload,footer=stored[:-FOOTER.size],stored[-FOOTER.size:]
        tag,offset,length,checksum=FOOTER.unpack(footer)
        if offset!=reader.end or length!=len(payload) or digest(payload)!=checksum or tag not in (b"GHXE",b"GHXZ",b"GHXD"):
            fail("source manifest changed")
        raw=expand_manifest(payload, dictionary=tag==b"GHXD") if tag!=b"GHXE" else payload
        if decode_json(raw)!=reader.manifest:
            fail("source manifest changed")
        compressed=(struct.pack("<I",len(raw))+zlib.compress(raw,9)
                    if not plain and len(raw)<=COMPRESSED_MANIFEST_MAX else raw)
        use=not plain and len(compressed)<len(raw)
        result=compressed if use else raw
        with tempfile.TemporaryDirectory(prefix=".ghx-meta-",dir=dest.parent) as tmp:
            candidate=Path(tmp)/"candidate.ghx"
            copied=hashlib.sha256()
            with candidate.open("wb") as out:
                reader.file.seek(0)
                remaining=reader.end
                while remaining:
                    data=exact_read(reader.file,min(1<<20,remaining))
                    out.write(data);copied.update(data);remaining-=len(data)
                out.write(result)
                out.write(FOOTER.pack(b"GHXZ" if use else b"GHXE",reader.end,len(result),digest(result)))
                out.flush();os.fsync(out.fileno())
            if validate_ghx.validate(candidate,max_notes)["actual_notes"]!=n:
                fail("manifest repack count mismatch")
            with Reader(candidate) as check:
                if check.manifest!=reader.manifest or check.end!=reader.end:
                    fail("manifest repack mismatch")
            # Verify that the source prefix still matches the copied blocks.
            reader.file.seek(0)
            original=hashlib.sha256();remaining=reader.end
            while remaining:
                data=exact_read(reader.file,min(1<<20,remaining))
                original.update(data);remaining-=len(data)
            if copied.digest()!=original.digest():
                fail("source changed while copying")
            os.link(candidate,dest)
        return {"actual_notes":n,"manifest_original_bytes":len(payload),
                "manifest_stored_bytes":len(result),"manifest_raw_bytes":len(raw),
                "compressed":use,"valid":True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pack", description="Automatic GHX1 compression with a time index.")
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--profile", choices=PROFILES, default="auto", help=argparse.SUPPRESS)
    p.add_argument("--block-size", type=int, help=argparse.SUPPRESS)
    p.add_argument("--adaptive-blocks",action="store_true",help=argparse.SUPPRESS)
    p.add_argument("--optimize-segments",action="store_true",help=argparse.SUPPRESS)
    p.add_argument("--optimize-blocks", nargs="+", type=int,
                   help=argparse.SUPPRESS)
    p.add_argument("--indexed", action="store_true", default=None, help=argparse.SUPPRESS)
    p.add_argument("--compressed-manifest",action="store_true",help=argparse.SUPPRESS)
    p.add_argument("--max-notes",type=int,default=DEFAULT_LIMIT)
    for command in ("unpack", "verify"):
        p = sub.add_parser(command)
        p.add_argument("source")
        if command == "unpack":
            p.add_argument("destination")
        else:
            p.add_argument("--against")
        p.add_argument("--max-notes", type=int, default=DEFAULT_LIMIT)
    p = sub.add_parser("index")
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--max-notes", type=int, default=DEFAULT_LIMIT)
    p.add_argument("--compressed-manifest",action="store_true")
    p = sub.add_parser("metadata")
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--plain",action="store_true")
    p.add_argument("--max-notes",type=int,default=DEFAULT_LIMIT)
    p = sub.add_parser("inspect")
    p.add_argument("source")
    args = parser.parse_args()
    try:
        if args.command == "pack":
            if args.block_size is None:
                args.block_size = AUTO_BLOCK if args.profile == "auto" else 1 << 20
            if args.profile == "auto":
                args.compressed_manifest = True
                if args.optimize_segments or args.optimize_blocks:
                    args.indexed = True
            if args.optimize_segments:
                if args.adaptive_blocks:fail("conflicting segmentation options")
                import ghx_paged
                report=ghx_paged.optimize(args.source,args.destination,args.profile,args.optimize_blocks or [args.block_size],
                           [0],args.indexed,args.max_notes,compare_segments=True)
                print(json.dumps(report));return 0
            if args.optimize_blocks:
                n, size = optimize(args.source, args.destination, args.profile, args.optimize_blocks, indexed=args.indexed,
                                   compressed_manifest=args.compressed_manifest,max_notes=args.max_notes,adaptive=args.adaptive_blocks)
                print("Winning block target:", size)
            else:
                n = pack(args.source, args.destination, args.profile, args.block_size, indexed=args.indexed,
                         compressed_manifest=args.compressed_manifest,max_notes=args.max_notes,adaptive=args.adaptive_blocks)
        elif args.command == "index":
            n = add_index(args.source, args.destination, args.max_notes,args.compressed_manifest)
        elif args.command == "metadata":
            print(json.dumps(repack_manifest(args.source,args.destination,args.plain,args.max_notes)))
            return 0
        elif args.command == "unpack":
            n = unpack(args.source, args.destination, args.max_notes)
        elif args.command == "verify":
            n = verify(args.source, args.against, args.max_notes)
        else:
            with Reader(args.source) as reader:
                print(json.dumps({"declared_notes": reader.total, "blocks": len(reader.offsets),
                                  "revision": reader.revision, "indexed": reader.temporal is not None,
                                  "compressed_manifest": reader.compressed_manifest,
                                  "manifest_tag": reader.manifest_tag.decode("ascii"),
                                  "status": "manifest checked; records not yet verified"}))
            return 0
        print("OK:", n, "individual notes")
        return 0
    except (OSError, ValueError, EOFError, zlib.error, lzma.LZMAError, RecursionError) as exc:
        parser.exit(1, "GHX: " + str(exc) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
