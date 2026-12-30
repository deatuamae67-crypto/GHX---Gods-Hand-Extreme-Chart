"""Cross-language native conformance tests; every codec is forced explicitly."""
import argparse
import bz2
import hashlib
import json
import lzma
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import zlib

import ghx
import ghx_columns
import ghx_rans
import ghx_mixed
import ghx_arithmetic
import ghx_binary
import ghx_ieee
import ghx_entropy
import ghx_cross
from test_context import forced as force_context
from test_raw_lzma import forced as force_lzma
import ghx_lzma
from test_entropy import forced as force_entropy
from test_ieee import exact_tokens, forced as force_ieee
from test_binary import make_rows, forced


def archive(blocks, total=None, section_count=2):
    data = bytearray(struct.pack("<4sI", b"GHX1", 1))
    offsets = []
    count = 0
    for codec, raw, packed, rows in blocks:
        offsets.append(len(data))
        count += rows
        data.extend(struct.pack("<4sB3sIII32s", b"BLK1", codec, b"\0"*3,
                                rows, len(raw), len(packed), hashlib.sha256(raw).digest()))
        data.extend(packed)
    meta = json.dumps({"chart":{"song":{"notes":[{"sectionNotes":[]} for _ in range(section_count)]}},
                       "blocks":offsets,"notes":count if total is None else total},
                      separators=(",",":")).encode()
    off = len(data)
    data.extend(meta)
    data.extend(struct.pack("<4sQQ32s",b"GHXE",off,len(meta),hashlib.sha256(meta).digest()))
    return bytes(data)


def rows():
    raw = bytearray()
    for i in range(500):
        note = ('['+str(i*125)+','+str(i%8)+',0,"Normal",{"tag":"a,b"}]').encode()
        if i in (0, 1):
            note = b'[0,3,0,"same"]'
        if i == 2:
            note = b'[-0.000,2,1E-20]'
        if i == 3:
            note = b'[1.234567890123456789,3,100000000000000000000000]'
        raw.extend(struct.pack("<II", i//250, len(note))+note)
    return bytes(raw)


def codecs(raw):
    f = ghx_columns.transform(raw)
    prefix = struct.pack("<I",len(f))
    zstd = ghx.zstd.ZstdCompressor(write_checksum=True).compress
    mixed = ghx_mixed.encode(f, lambda d: min(
        [(0,d),(1,zlib.compress(d)),(9,ghx_rans.encode(d)),(13,ghx_arithmetic.encode(d))],
        key=lambda x:(len(x[1]),x[0])))
    # Exercise dictionary path independently of whether it wins compression.
    dictionary_mixed = ghx_mixed.encode(f, lambda d:(0,d))
    return [(0,raw),(1,zlib.compress(raw)),(2,bz2.compress(raw)),(3,lzma.compress(raw)),
            (4,prefix+zlib.compress(f)),(5,prefix+bz2.compress(f)),(6,prefix+lzma.compress(f)),
            (7,zstd(raw)),(8,prefix+zstd(f)),(9,ghx_rans.encode(raw)),
            (10,prefix+ghx_rans.encode(f)),(11,dictionary_mixed),
            (12,ghx_mixed.context_encode(raw)),(13,ghx_arithmetic.encode(raw)),
            (14,prefix+ghx_arithmetic.encode(f)),(15,ghx_mixed.compact(mixed)),
            (16,ghx_binary.encode(raw,f,lambda d:min([(0,d),(1,zlib.compress(d))],key=lambda x:len(x[1])))),
            (17,ghx_binary.encode(raw,f,lambda d:min([(0,d),(1,zlib.compress(d))],key=lambda x:len(x[1])),ghx_ieee.candidates))]


def check_tap_columns(path, run):
    # Alternate ordinary taps with wide lane differences, nonzero holds
    # and literal tokens. A failed lookahead must leave both cursors intact.
    notes = [b"[1,0,0]", b"[1,9,0,null]", b"[1,9,0,null]", b"[2,10,0]",
             b"[3,7,0.00]", b"[3,6,0]", b"[3,5,120]", b"[4,-1,0]",
             b"[5,127,0]", b"[5,0,0]", b"[6,1,1e2]", b"[6,2,0]"]
    raw = b"".join(struct.pack("<II", i // 6, len(note)) + note
                   for i, note in enumerate(notes))
    data = ghx_columns.transform(raw)

    def store(filtered):
        packet = struct.pack("<I", len(filtered)) + ghx.zstd.ZstdCompressor().compress(filtered)
        path.write_bytes(archive([(8, raw, packet, len(notes))]))

    store(data)
    assert run("records", path) == raw
    # Overlong encodings of the first zero could otherwise produce the
    # correct raw checksum even though the varint must be rejected.
    for column in (2, 3):
        header = ghx_columns.HEAD
        rows, *sizes = header.unpack_from(data)
        pos = header.size + sum(sizes[:column]) + 1
        assert data[pos-1:pos+1] == b"\0\0"
        sizes[column] += 1
        store(header.pack(rows, *sizes) + data[header.size:pos] + b"\x80" + data[pos:])
        run("validate", path, ok=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path)
    args=parser.parse_args()
    binary=str(args.binary.resolve())
    if ghx.zstd is None:
        raise RuntimeError("install optional Zstandard for conformance")
    raw=rows()
    def run(*args,ok=True):
        p=subprocess.run([binary,*map(str,args)],capture_output=True,timeout=60)
        if (p.returncode==0)!=ok:
            raise AssertionError((args,p.returncode,p.stderr.decode(errors="replace")))
        return p.stdout
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"forced.ghx"
        check_tap_columns(path, run)
        # Force every whole-byte width, including a partial final chunk.
        # Rebuild the directory around malformed streams so the outer
        # extents and checksum cannot mask an inner length error.
        for stride in range(1,9):
            value=min(10**18,(1<<(8*stride-1))-1)
            values=[-value,0,value]*43
            data=make_rows([str(x).encode() for x in values])
            numeric=bytearray([0,0,0,0,1])
            for i,x in enumerate(values):
                if i%128==0:numeric.append(8*stride)
                numeric.extend(ghx_columns.signed(x).to_bytes(stride,"little"))
            for column,ok in ((numeric,True),(numeric[:-1],False),(numeric+b"\0",False)):
                packet=ghx_binary.compact_directory(forced(data,column))
                path.write_bytes(archive([(24,data,packet,len(values))]))
                if ok:
                    assert run("records",path)==ghx.decompress(24,packet,len(data))==data
                else:
                    run("validate",path,ok=False)
        cases=codecs(raw)+[(20,force_context(raw)),(21,b"\0"+ghx_lzma.encode(raw)),(21,b"\1"+struct.pack("<I",len(ghx_columns.transform(raw)))+ghx_lzma.encode(ghx_columns.transform(raw))),(22,force_lzma(raw))]
        for codec,packed in cases:
            path.write_bytes(archive([(codec,raw,packed,500)]))
            assert json.loads(run("validate",path))["actual_notes"]==500
            assert run("records",path)==raw
            assert run("block",path,0)==raw
            run("validate",path,"--max-notes",499,ok=False)
            path.write_bytes(archive([(codec,raw,packed,500)],total=501))
            run("validate",path,ok=False)
            # Corrupt outer raw checksum; all codecs must reject.
            broken=bytearray(archive([(codec,raw,packed,500)]))
            broken[8+20]^=1
            path.write_bytes(broken)
            run("validate",path,ok=False)
            # Keep raw checksum valid while corrupting the compressed framing.
            for bad in (packed[:-1], packed+b"\0"):
                if bad:
                    path.write_bytes(archive([(codec,raw,bad,500)]))
                    run("validate",path,ok=False)
            print("native codec",codec,"OK",flush=True)
        # Force each binary prediction and entropy mode on mixed scales.
        tokens=[b"0",b"0.125",b"-1.25",b"-1.000",b"1.50"]*51+[b"0.000"]
        binary_raw=make_rows(tokens)
        for numeric in ghx_binary.numeric_candidates(tokens):
            packed=forced(binary_raw,numeric)
            path.write_bytes(archive([(16,binary_raw,packed,len(tokens))]))
            assert run("records",path)==binary_raw
            print("native binary predictor",numeric[2],"method",numeric[3],"OK",flush=True)
        tokens=exact_tokens(257)+[b"-0",b"0",b"0.125",b"-0.125"]
        ieee_raw=make_rows(tokens)
        for numeric in ghx_ieee.candidates(tokens):
            packed=force_ieee(ieee_raw,numeric)
            path.write_bytes(archive([(17,ieee_raw,packed,len(tokens))]))
            assert run("records",path)==ieee_raw
            print("native IEEE predictor",numeric[1],"method",numeric[2],"OK",flush=True)
        for numeric in ghx_entropy.candidates(tokens,ghx.zstd):
            packed=force_entropy(ieee_raw,numeric)
            path.write_bytes(archive([(18,ieee_raw,packed,len(tokens))]))
            assert run("records",path)==ieee_raw
            print("native entropy predictor",numeric[1],"OK",flush=True)
        # All six entropy predictors have a finite, explicit record stream.
        assert len(list(ghx_entropy.candidates(tokens,ghx.zstd)))==6
        for mode in range(4):
            packed=ghx_cross.encode(raw,mode,lambda d:min([(0,d),(1,zlib.compress(d))],key=lambda x:len(x[1])))
            path.write_bytes(archive([(19,raw,packed,500)]))
            assert run("records",path)==raw
            print("native cross-field mode",mode,"OK",flush=True)
        from test_multifield import exotic,choose as multi_choose
        for record_bytes,count in ((raw,500),(exotic(),120)):
            for mode in range(16):
                packed=ghx_cross.encode(record_bytes,mode,multi_choose,True)
                path.write_bytes(archive([(25,record_bytes,packed,count)]))
                assert run("records",path)==record_bytes
                assert json.loads(run("validate",path))["actual_notes"]==count
                for bad in (packed[:-1],packed+b"\0",bytes([16])+packed[1:]):
                    path.write_bytes(archive([(25,record_bytes,bad,count)]))
                    run("validate",path,ok=False)
        print("native codec 25 all 16 modes, exact literals and invalid framing OK",flush=True)
        from test_preset import fixture as preset_fixture,forced as force_preset
        record_bytes=preset_fixture()
        payload=force_preset(record_bytes)
        path.write_bytes(archive([(26,record_bytes,payload,360)]))
        assert run("records",path)==record_bytes
        assert json.loads(run("validate",path))["actual_notes"]==360
        path.write_bytes(archive([(24,record_bytes,payload,360)]))
        run("validate",path,ok=False)
        for bad in (payload[:-1],payload+b"\0"):
            path.write_bytes(archive([(26,record_bytes,bad,360)]))
            run("validate",path,ok=False)
        print("native codec 26 forced preset stream and extent OK",flush=True)
        from test_patched import fixtures as patch_fixtures
        for record_bytes,payload in patch_fixtures():
            count=ghx_columns.Cursor(payload).var()
            path.write_bytes(archive([(23,record_bytes,payload,count)]))
            assert json.loads(run("validate",path))["actual_notes"]==count
            assert run("records",path)==record_bytes
            assert run("block",path,0)==record_bytes
            for bad in (payload[:-1],payload+b"\0"):
                path.write_bytes(archive([(23,record_bytes,bad,count)]))
                run("validate",path,ok=False)
        # Malformed patches with consistent outer framing and original hash.
        one=make_rows([b"0"])
        for chunk in (b"\x41",b"\x01\x80\x00",b"\0\x02",b"\0\x01\x00\x01",
                      b"\0\x01\x02\x01",b"\0\x01\x01\x00",
                      b"\x3f"+bytes(8)+b"\x01\x01\x02",
                      b"\x40"+bytes(8)+b"\x01",b"\0\x80\x00",b"\0\x01\x01\x80"):
            payload=forced(one,b"\0\0\0\3\1"+chunk)
            path.write_bytes(archive([(23,one,payload,1)]))
            run("validate",path,ok=False)
        print("native codec 23 forced archive and malformed patches OK",flush=True)
        from test_compact_directory import samples
        for record_bytes,old in samples():
            payload=ghx_binary.compact_directory(old)
            count=ghx_columns.Cursor(payload).var()
            path.write_bytes(archive([(24,record_bytes,payload,count)]))
            assert json.loads(run("validate",path))["actual_notes"]==count
            assert run("records",path)==record_bytes
            for bad in (payload[:-1],payload+b"\0"):
                path.write_bytes(archive([(24,record_bytes,bad,count)]))
                run("validate",path,ok=False)
        print("native codec 24 forced archive and malformed extent OK",flush=True)
        # Force three one-byte planes. Exercise all predictors, negative
        # deltas, the partial final chunk and fallback for a bad late width.
        for order in range(4):
            count=257
            header=bytearray()
            ghx_columns.put(header,count)
            body=bytearray()
            for field in range(5):
                mode=int(1<=field<=3)
                col=bytearray(count)
                if mode:
                    col=bytearray((0,0,(order+field)%4,2,1))
                    for start in range(0,count,128):
                        col.append(1)
                        col.extend((i*37+field)%256 for i in range(start,min(start+128,count)))
                header.extend((mode,0))
                ghx_columns.put(header,len(col))
                ghx_columns.put(header,len(col))
                body.extend(col)
            payload=ghx_binary.compact_directory(bytes(header+body))
            tokens=[]
            for field in (1,2,3):
                values=[]
                prev=gap=0
                for i in range(count):
                    residual=(i*37+field)%256
                    predictor=(order+field)%4
                    value=(prev^residual if predictor==3 else
                           (0,prev,prev+gap)[predictor]+ghx_columns.unsign(residual))
                    values.append(value)
                    gap=value-prev
                    prev=value
                tokens.append(values)
            raw=bytearray()
            for row in zip(*tokens):
                note=b"[%d,%d,%d]"%row
                raw.extend(ghx.RECORD.pack(0,len(note))+note)
            assert ghx.decompress(24,payload,len(raw))==raw
            path.write_bytes(archive([(24,raw,payload,count)]))
            assert run("records",path)==raw
            bad=bytearray(payload)
            bad[-count-2]=2
            path.write_bytes(archive([(24,raw,bytes(bad),count)]))
            run("validate",path,ok=False)
        print("native fused integer planes and fallback checks passed",flush=True)
        # A packed starting chunk can be wider than the rest of the block.
        # Cover aligned widths through 64 bits and a nonaligned fallback.
        for width in (8, 16, 24, 32, 40, 48, 56, 64, 37):
            count = 257
            origin = 1 << min(width-2, 59)
            header = bytearray()
            ghx_columns.put(header, count)
            columns = []
            for field in range(5):
                mode = int(1 <= field <= 3)
                col = bytearray(count)
                if mode:
                    col = bytearray((0, 0, int(field == 1), 0, 1))
                    for start in range(0, count, 128):
                        bits = width if field == 1 and not start else 8
                        col.append(bits)
                        values = []
                        for row in range(start, min(start + 128, count)):
                            value = (origin if not row else 4) if field == 1 else field
                            values.append(2*value)
                        col.extend(ghx_binary.bits(values, bits))
                header.extend((mode, 0))
                ghx_columns.put(header, len(col))
                ghx_columns.put(header, len(col))
                columns.append(col)
            payload = ghx_binary.compact_directory(bytes(header + b"".join(columns)))
            notes = [b"[%d,2,3]" % (origin + 4*i) for i in range(count)]
            raw = b"".join(ghx.RECORD.pack(0, len(n)) + n for n in notes)
            assert ghx.decompress(24, payload, len(raw)) == raw
            path.write_bytes(archive([(24, raw, payload, count)]))
            assert run("records", path) == raw
            columns[1][5] = 32 if width == 8 else 8
            bad = ghx_binary.compact_directory(bytes(header + b"".join(columns)))
            path.write_bytes(archive([(24, raw, bad, count)]))
            run("validate", path, ok=False)
        # A different note of the same length must not inherit a previously
        # validated dictionary entry's JSON check, even with a valid hash.
        valid = b"[0,1,0]"
        raw = (ghx.RECORD.pack(0, len(valid)) + valid)*256 + ghx.RECORD.pack(0, len(valid)) + b"[x,1,0]"
        body = ghx.ghx_record_dictionary.body(raw, 0)[0]
        payload = ghx.ghx_record_dictionary.OUTER.pack(0, 0, len(body)) + body
        path.write_bytes(archive([(35, raw, payload, 257)]))
        run("validate", path, ok=False)
        # A zero-length note is invalid even at a previously unused cache slot.
        for mode in (0, 1):
            raw = ghx.RECORD.pack(0, len(valid)) + valid + ghx.RECORD.pack(0, 0)
            prefix = b"" if mode else bytes(4)
            body = struct.pack("<II", 2, 2)
            for note in (valid, b""):
                body += struct.pack("<I", len(prefix + note)) + prefix + note
            body += bytes(8 * mode) + b"\x02"
            payload = ghx.ghx_record_dictionary.OUTER.pack(mode, 0, len(body)) + body
            path.write_bytes(archive([(35, raw, payload, 2)]))
            run("validate", path, ok=False)
        # Only section-zero triples built entirely from bounded integers
        # can skip the frame scan. A late literal still requires parsing.
        def filtered_block(last):
            note=b"[7,2,0]"
            raw=(ghx.RECORD.pack(0,len(note))+note)*128+ghx.RECORD.pack(0,len(last))+last
            columns=ghx_columns.transform(raw)
            return (4,raw,struct.pack("<I",len(columns))+zlib.compress(columns),129)
        integer=filtered_block(b"[8,2,1]")
        path.write_bytes(archive([integer]))
        assert json.loads(run("validate",path))["actual_notes"]==129
        # Even with correct hashes, a false count, a missing section or a
        # descending section across the block boundary must fail verification.
        higher=ghx.RECORD.pack(1,7)+b"[7,2,0]"
        for wrong in (archive([(*integer[:3],128)]),archive([(*integer[:3],130)]),
                      archive([integer],section_count=0),archive([(0,higher,higher,1),integer])):
            path.write_bytes(wrong)
            run("validate",path,ok=False)
            run("records",path,ok=False)
        for last in (b"[7,2,0]",b"[1.5,2,3]",b"[-1000000000000000000,-1000000000000000000,-1000000000000000000]"):
            other=filtered_block(last)
            path.write_bytes(archive([integer,other]))
            assert run("records",path)==integer[1]+other[1]
        for last in (b"[true,1,0]",b"[1,0.5,0]",b"[7,2,invalid]"):
            path.write_bytes(archive([integer,filtered_block(last)]))
            run("validate",path,ok=False)
        # Expanded binary timestamps are generated numeric tokens. They
        # cannot certify the lane, duration, suffix or section transitions.
        def decimal_block(last, section=1):
            tap = b"[7.25,2,0,null]"
            raw = (ghx.RECORD.pack(1,len(tap))+tap)*128 + ghx.RECORD.pack(section,len(last))+last
            numeric = next(ghx_binary.numeric_candidates([b"7.25"]*129))
            payload = ghx_binary.compact_directory(forced(raw,numeric))
            assert ghx.decompress(24,payload,len(raw)) == raw
            return (24,raw,payload,129)
        decimal = decimal_block(b"[7.25,-2,1.50,0]")
        path.write_bytes(archive([decimal,decimal]))
        assert run("records",path) == decimal[1]*2
        for last in (b"[7.25,true,0]",b"[7.25,0.0,0]",b"[7.25,0,true]",b"[7.25,0,0,nullx]"):
            path.write_bytes(archive([decimal_block(last)]))
            run("validate",path,ok=False)
        for wrong in (archive([decimal],section_count=1),
                      archive([decimal_block(b"[7.25,2,0,null]",0)]),
                      archive([(*decimal[:3],128)]),archive([(*decimal[:3],130)])):
            path.write_bytes(wrong)
            run("validate",path,ok=False)
            run("records",path,ok=False)
        # A compact directory with ordinary timestamp literals has no
        # guarantee, even if a different column is binary.
        invalid = filtered_block(b"[true,2,0]")[1]
        def store(data):
            return 0,data
        packet = ghx_binary.encode(invalid,ghx_columns.transform(invalid),store)
        path.write_bytes(archive([(24,invalid,ghx_binary.compact_directory(packet),129)]))
        run("validate",path,ok=False)
        # Mixed ordinary timestamps, bit-packed lanes and scaled holds.
        # The final chunk has one occurrence and seven padding bits.
        count=129
        header=bytearray()
        ghx_columns.put(header,count)
        timestamps=b"\0\x02"+b"\0\0"*(count-1)
        packed=b"\0\0\0\0\x7d"+b"\x02"+b"\xaa"*32+b"\x01\0"
        lanes=b"\0\0\x03\0\1"+b"\x01"+b"\xff"*16+b"\x01\x01"
        columns=[bytes(count),timestamps,lanes,packed,bytes(count)]
        for i,col in enumerate(columns):
            header.extend((int(i in (2,3)),0))
            ghx_columns.put(header,len(col))
            ghx_columns.put(header,len(col))
        def compact_body():
            return ghx_binary.compact_directory(bytes(header)+b"".join(columns))
        raw=bytearray()
        for i in range(count):
            note=b"[%d,%d,%d]"%(i+1,1-i%2,125 if i<128 else 0)
            raw.extend(ghx.RECORD.pack(0,len(note))+note)
        payload=compact_body()
        assert ghx.decompress(24,payload,len(raw))==raw
        path.write_bytes(archive([(24,raw,payload,count)]))
        assert run("records",path)==raw
        columns[3]=packed[:-1]+b"\x80"
        path.write_bytes(archive([(24,raw,compact_body(),count)]))
        run("validate",path,ok=False)
        print("integer triples, late literals, scale factors and padding OK",flush=True)
        # Large finite JSON number spellings must not depend on the
        # installed RapidJSON version's binary64 magnitude limits.
        extreme=b"9"*400
        for note in (b"[1e9999,0,0]",b"["+extreme+b",0,0]",
                     b"[0,0,1e9999,{\"value\":"+extreme+b"}]"):
            record=struct.pack("<II",0,len(note))+note
            path.write_bytes(archive([(0,record,record,1)]))
            assert run("records",path)==record
        for suffix in (b",0,0,]",b",0,0,{\"x\":1,\"\\u0078\":2}]",b",0,0,\"\\q\"]",
                       b",0,0,01]",b",0,0,1e+]",b",0,0,\""+bytes([255])+b"\"]",
                       b",0,0]true",b",0,0,["+b"["*128+b"0"+b"]"*128+b"]]"):
            note=b"[1e9999"+suffix
            record=struct.pack("<II",0,len(note))+note
            path.write_bytes(archive([(0,record,record,1)]))
            run("validate",path,ok=False)
        print("native exact large-number lexical JSON fallback OK",flush=True)
        # Multiple blocks, global ordering, empty chart and truncation.
        first=b"".join(struct.pack("<II",0,len(n))+n for n in (b"[0,0,0]",b"[1,0,0]"))
        second=struct.pack("<II",1,7)+b"[2,1,0]"
        path.write_bytes(archive([(0,first,first,2),(0,second,second,1)]))
        assert run("records",path)==first+second
        assert run("block",path,1)==second
        run("block",path,2,ok=False)
        path.write_bytes(archive([(0,second,second,1),(0,first,first,2)]))
        run("validate",path,ok=False)
        # Correct hashes must not make malformed JSON or fabricated records valid.
        for note in (b"[1,0]", b"[1,1.5,0]", b"[1,0,0,{\"x\":1,\"x\":2}]", b"[NaN,0,0]"):
            record=struct.pack("<II",0,len(note))+note
            path.write_bytes(archive([(0,record,record,1)]))
            run("validate",path,ok=False)
        path.write_bytes(archive([]))
        assert json.loads(run("validate",path))["actual_notes"]==0
        path.write_bytes(path.read_bytes()[:-1])
        run("validate",path,ok=False)
        # Real encoder output, including identical duplicates and exact decimals.
        src=Path(tmp)/"source.json"
        src.write_text('{"song":{"notes":[{"sectionNotes":[[1.234567890123456789,0,0],[1.234567890123456789,0,0],[2,1,0,"x"]]}]}}',encoding="utf-8")
        for profile in ("legacy-max","v02-absolute","v03-absolute","v04-absolute","v11-absolute","v12-absolute","v13-absolute","v14-absolute","v20-absolute","absolute"):
            ghx.pack(src,path,profile,32)
            expected=bytearray()
            with ghx.Reader(path) as reader:
                for section,note in reader.records():
                    encoded=ghx.encode_json(note).encode()
                    expected.extend(struct.pack("<II",section,len(encoded))+encoded)
            assert run("records",path)==expected
        # Compressed manifest readback with both revisions and exact record bytes.
        src.write_text('{"song":{"notes":[{"sectionNotes":[[1,0,0],[1,0,0]],"custom":"'+
                       'metadata'*1000+'"}]}}',encoding="utf-8")
        for indexed in (False,True):
            ghx.pack(src,path,"fast",indexed=indexed)
            dest=Path(tmp)/("meta-"+str(indexed)+".ghx")
            assert ghx.repack_manifest(path,dest)["compressed"]
            assert run("records",dest)==run("records",path)
            assert json.loads(run("validate",dest))["actual_notes"]==2
            data=dest.read_bytes()
            with ghx.Reader(dest) as reader:off=reader.end
            envelope=data[off:-52]+b"\0"
            dest.write_bytes(data[:off]+envelope+ghx.FOOTER.pack(b"GHXZ",off,len(envelope),ghx.digest(envelope)))
            run("validate",dest,ok=False)
        print("native compressed manifests and all native conformance tests passed",flush=True)


if __name__=="__main__":
    main()
