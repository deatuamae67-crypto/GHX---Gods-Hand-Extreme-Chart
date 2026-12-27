"""Cross-language native writer conformance; all inputs are explicit notes."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
import random
import subprocess
import tempfile
import zlib
from unittest.mock import patch

import ghx
import ghx_edit
import validate_ghx
from native_conformance import rows as fixture_rows
from test_ieee import exact_tokens, make_rows, forced as force_ieee
import ghx_ieee
import ghx_entropy
import ghx_cross
from test_context import forced as force_context, fixture_rows as context_rows, forced_plane as context_plane
from test_cross import fixture_rows as cross_rows, choose as cross_choose
from test_entropy import forced as force_entropy, forced_models


def check_tap_batches(encoder, root):
    """Compare every predictor byte, including transitions into the scalar path."""
    import ghx_columns

    rng = random.Random(1053)
    records = bytearray()

    def add(note, section=0):
        records.extend(ghx_columns.REC.pack(section, len(note)))
        records.extend(note)

    for count in (1, 255, 256, 257, 512, 513):
        for i in range(count):
            # Vary the point position in a 16-character token and keep
            # every trailing zero. Allow the largest possible section jump.
            digits = str(rng.randrange(10**14, 10**15)).encode()
            dot = 3 + i % 12
            stamp = digits[:dot] + b"." + digits[dot:]
            add(b"[%s,%d,0]" % (stamp, i % 10), (2**32-1) if i & 1 else 0)
        add(b'[1.23456789012345,1,7,"type"]')

    for lane in (-10**18, -55, -54, 64, 65, 10**18):
        add(b"[-1000000000000000000,%d,1]" % lane)
        add(b"[999999999999999999,9,0]")
        add(b"[0,0,0]")
    for note in (b"[0,3,0,0]", b"[0,1,0,null]", b"[0,0,0]", b"[0,0,0]",
                 b"[-0,5,0]", b"[1.2e+01,5,0]", b"[ 1 , 2 , 0 ]",
                 b"[0.000000000000,4,0]", b"[123456.000000000,1,0]"):
        add(note)
    # This low-level codec accepts literal fields. Exercise every byte
    # value in both unaligned digit groups, including invalid UTF-8.
    stamp = b"123456.987654321"
    for position in range(len(stamp)):
        for byte in range(256):
            token = stamp[:position] + bytes([byte]) + stamp[position+1:]
            add(b"[" + token + b",1,0]")
    raw = bytes(records)
    expected = ghx_columns.transform(raw)
    source, target = root/"taps.bin", root/"taps.deflate"
    source.write_bytes(raw)
    subprocess.run([encoder, "--encode", "4", source, target], check=True, timeout=60)
    data = target.read_bytes()
    if int.from_bytes(data[:4], "little") != len(expected) or zlib.decompress(data[4:]) != expected:
        raise AssertionError("native tap batch changed the predictor bytes")


def check_tap_restore(encoder, root):
    """Compare every decoded byte or rejection with the scalar Python inverse."""
    import struct
    import ghx_columns

    rng = random.Random(2179)
    rows = []
    for i in range(512):
        value = rng.choice([10**14-1, 10**14, 10**15-1, 10**15, rng.randrange(10**14,10**15)])
        digits = str(value).encode()
        scale = i % 13
        stamp = digits[:-scale]+b"."+digits[-scale:] if scale else digits
        rows.append(b"[%s,%d,0]" % (stamp, i%10))
        if i%29 == 0:
            rows.extend([b'[-1.0,12,8,"a,b"]', b'[1E-4,9,0,null]', b'[-0,-1,2]',
                         b'[-1000000000000000000,4,0]', b'[0.000000000001,3,0]'])
    raw = b"".join(ghx.RECORD.pack(i//4, len(note))+note for i, note in enumerate(rows))
    payload = ghx_columns.transform(raw)
    small = b""
    for i, note in enumerate(rows[10:22]):
        small += ghx.RECORD.pack(i, len(note))+note
    example = ghx_columns.transform(small)
    cases = [(payload, len(raw)), (example, len(small))]
    for size in range(len(small)-40, len(small)+8):
        cases.append((example, size))
    for pos in range(len(example)):
        cases.append((example[:pos], len(small)))
        for byte in (0x80, 0xff, 13, 0):
            cases.append((example[:pos] + bytes([byte]) + example[pos+1:], len(small)))
    expected = []
    path, result = root/"tap-cases", root/"tap-results"
    with path.open("wb") as stream:
        stream.write(struct.pack("<I", len(cases)))
        for data, n in cases:
            try:
                expected.append(ghx_columns.restore(data, n))
            except ValueError:
                expected.append(None)
            body = struct.pack("<I", len(data)) + zlib.compress(data, 1)
            stream.write(struct.pack("<BII", 4, n, len(body)))
            stream.write(body)
    subprocess.run([encoder, "--decode-batch", path, result], check=True, timeout=60)
    with result.open("rb") as stream:
        for i, inverse in enumerate(expected):
            accepted, size = struct.unpack("<BI", stream.read(5))
            assert accepted == (inverse is not None) and size == len(inverse or b""), i
            assert stream.read(size) == (inverse or b""), i
        assert not stream.read(1)
    print("tap inverse agrees with Python on", len(cases), "cases", flush=True)


def check_note_parser(run, root):
    source, output = root/"boundaries.json", root/"boundaries.ghx"
    prefix = b'{"song":{"notes":[{"sectionNotes":['
    suffix = b']}]}}'
    # Padding crosses stream-buffer boundaries. Quoted commas and spaces
    # inside a nested value are data, whitespace between tokens is not.
    notes = [b'[ -0.000 , 2 , 1E-20 ]', b'[1,0,0,"a, b",{"x":[1, true, null]}]',
             b'[ 123456.123456789, 3 , 0 ]', b'[1,7,0,null]']
    source.write_bytes(prefix + (b',\t\n'+b' '*8192).join(notes) + suffix + b' \r\n')
    run("pack", source, output, "--profile", "rapid")
    expected = [b'[-0.000,2,1E-20]', b'[1,0,0,"a, b",{"x":[1,true,null]}]',
                b'[123456.123456789,3,0]', b'[1,7,0,null]']
    assert run("records", output) == b"".join(ghx.RECORD.pack(0, len(x))+x for x in expected)
    output.unlink()
    for note in (b'[1 2,0,0]', b'[1,2,- 3]', b'[2,0,0,]', b'[2,,0]', b'[1,2,3',
                 b'[1,2,3,{"x":0,"x":1}]', b'[1,2,3,tr ue]', b'[1,2,3,"x" "y"]',
                 b'[1,2,3,["a",]]', b'[1,2,3,"\xff"]', b'null', b'[]'):
        source.write_bytes(prefix + note + suffix)
        run("pack", source, output, "--profile", "rapid", ok=False)
        assert not output.exists()
    for damaged in (prefix+b"[1,0,0]", prefix+b"[1,0,0]"+suffix+b'\0'):
        source.write_bytes(damaged)
        run("pack", source, output, "--profile", "rapid", ok=False)
        assert not output.exists()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path)
    parser.add_argument("encoder_test",type=Path)
    args=parser.parse_args()
    binary=str(args.binary.resolve())
    def run(*cmd,ok=True):
        p=subprocess.run([binary,*map(str,cmd)],capture_output=True,timeout=120)
        if (p.returncode==0)!=ok:
            raise AssertionError((cmd,p.returncode,p.stderr.decode(errors="replace")))
        return p.stdout
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        check_note_parser(run, root)
        check_tap_batches(args.encoder_test.resolve(), root)
        check_tap_restore(args.encoder_test.resolve(), root)
        raw=fixture_rows()
        fixture=root/"raw.bin"
        fixture.write_bytes(raw)
        subprocess.run([str(args.encoder_test.resolve()),str(fixture),str(root)],check=True,timeout=120)
        for codec in range(27):
            packed=(root/f"{codec}.bin").read_bytes()
            assert ghx.decompress(codec,packed,len(raw))==raw,codec
            assert validate_ghx.decode(codec,packed,len(raw))==raw,codec
            print("native encoder codec",codec,"verified by both Python decoders",flush=True)
        raw=context_rows(500);fixture.write_bytes(raw)
        context_path=root/"context-forced.bin";context_path.write_bytes(force_context(raw))
        subprocess.run([str(args.encoder_test.resolve()),"--decode","20",
                        str(context_path),str(fixture)],check=True,timeout=60)
        raw,packed=context_plane();fixture.write_bytes(raw);context_path.write_bytes(packed)
        subprocess.run([str(args.encoder_test.resolve()),"--decode","20",
                        str(context_path),str(fixture)],check=True,timeout=60)
        print("native higher-order context column and plane substreams verified",flush=True)
        from test_raw_lzma import forced_plane as lzma_plane
        raw,packed=lzma_plane();fixture.write_bytes(raw)
        lzma_path=root/"lzma-plane.bin";lzma_path.write_bytes(packed)
        subprocess.run([str(args.encoder_test.resolve()),"--decode","22",
                        str(lzma_path),str(fixture)],check=True,timeout=60)
        print("native raw LZMA2 residual plane verified",flush=True)
        from test_patched import fixtures as patch_fixtures
        for raw,packed in patch_fixtures():
            fixture.write_bytes(raw)
            path=root/"patch-forced.bin";path.write_bytes(packed)
            subprocess.run([str(args.encoder_test.resolve()),"--decode","23",
                            str(path),str(fixture)],check=True,timeout=60)
            for codec in (22,):
                result=subprocess.run([str(args.encoder_test.resolve()),"--decode",str(codec),
                              str(path),str(fixture)],capture_output=True,timeout=60)
                assert result.returncode!=0
        print("native patched fixed-point and IEEE residuals verified",flush=True)
        from test_compact_directory import samples
        from ghx_binary import compact_directory
        for raw,old in samples():
            fixture.write_bytes(raw)
            path=root/"compact-forced.bin";path.write_bytes(compact_directory(old))
            subprocess.run([str(args.encoder_test.resolve()),"--decode","24",
                            str(path),str(fixture)],check=True,timeout=60)
        print("native compact binary directory and earlier transforms verified",flush=True)
        # A second native-encoded fixture must exercise IEEE mode, not just legacy columns.
        import ghx_columns
        raw=make_rows(exact_tokens(500))
        fixture.write_bytes(raw)
        subprocess.run([str(args.encoder_test.resolve()),str(fixture),str(root)],check=True,timeout=120)
        packed=(root/"17.bin").read_bytes()
        cursor=ghx_columns.Cursor(packed);cursor.var()
        modes=[]
        for _ in range(5):
            mode,codec=cursor.take(2);modes.append(mode);cursor.var();cursor.var()
        assert modes[1]==2,modes
        assert ghx.decompress(17,packed,len(raw))==raw
        assert validate_ghx.decode(17,packed,len(raw))==raw
        print("native IEEE encoder mode 2 verified",flush=True)
        # Direct codec test bypasses the chart parser's independent JSON limits.
        # Cover subnormals, maximum finite values and both signed zeros.
        words=[0,1,2,(1<<52)-1,1<<52,0x3fb999999999999a,
               0x7fefffffffffffff,0x8000000000000000,0x8000000000000001,
               0xbfb999999999999a,0xffefffffffffffff]
        for style in (0,1):
            tokens=[ghx_ieee.render(w,style) for w in words]
            raw=make_rows(tokens)
            fixture.write_bytes(raw)
            for numeric in ghx_ieee.candidates(tokens):
                forced_path=root/"ieee-forced.bin"
                forced_path.write_bytes(force_ieee(raw,numeric))
                subprocess.run([str(args.encoder_test.resolve()),"--decode","17",
                                str(forced_path),str(fixture)],check=True,timeout=60)
            for numeric in ghx_entropy.candidates(tokens,ghx.zstd):
                forced_path=root/"entropy-forced.bin"
                forced_path.write_bytes(force_entropy(raw,numeric))
                subprocess.run([str(args.encoder_test.resolve()),"--decode","18",
                                str(forced_path),str(fixture)],check=True,timeout=60)
        for codec,raw,packed in forced_models():
            fixture.write_bytes(raw)
            forced_path=root/"entropy-model.bin";forced_path.write_bytes(packed)
            subprocess.run([str(args.encoder_test.resolve()),"--decode","18",
                            str(forced_path),str(fixture)],check=True,timeout=60)
            print("native entropy plane codec",codec,"OK",flush=True)
        print("native IEEE and entropy extreme-value render tests passed",flush=True)
        raw=cross_rows()
        fixture.write_bytes(raw)
        for mode in range(4):
            forced_path=root/"cross-forced.bin"
            forced_path.write_bytes(ghx_cross.encode(raw,mode,cross_choose))
            subprocess.run([str(args.encoder_test.resolve()),"--decode","19",
                            str(forced_path),str(fixture)],check=True,timeout=60)
            print("native cross-field mode",mode,"OK",flush=True)
        src=root/"source.json"
        rng=random.Random(921)
        rows=[[i*125,i%8,0,"Normal",{"tag":"a,b"}] for i in range(600)]
        rows += [[rng.randrange(-1000,1000),rng.randrange(8),rng.randrange(250),
                  rng.choice(["Alt","Normal","Custom"])] for _ in range(300)]
        # Lexical numeric precision, UTF-8, nested values, escaped keys.
        source='{"extra":{"number":1.2345678901234567890123456789},"s\\u006fng":{"events":[[0,["a,b"]]],"notes":[{"sectionNotes":['
        source+=','.join(['[1.234567890123456789,3,0,"same"]']*2+
                         ['[-0.000,2,1E-20]','[1.000,7,0,"árvore"]',
                          '[1.234567890123456789,3,100000000000000000000000]']+
                         [json.dumps(n,ensure_ascii=False) for n in rows])
        source+=']},{"sectionNotes":[]},{"mustHitSection":false},{"sectionNotes":[[1,2,3]]}]}}'
        src.write_text(source,encoding="utf-8")
        count=len(rows)+6
        # Default CLI, reference decoder and independent validation.
        automatic=root/"automatic.ghx"
        run("pack",src,automatic)
        assert validate_ghx.validate(automatic)["actual_notes"]==count
        with ghx.Reader(automatic) as reader:
            assert reader.revision==2 and reader.compressed_manifest
            assert len(list(reader.records()))==count
        from_python=root/"auto-python.ghx"
        ghx.pack(src,from_python)
        assert json.loads(run("validate",from_python))["actual_notes"]==count
        with ghx.Reader(from_python) as a, ghx.Reader(automatic) as b:
            assert list(a.records())==list(b.records())
            assert a.chart==b.chart
        # Rapid uses existing on-disk codecs and keeps every lexical record,
        # including equal timestamps and literal fields split across blocks.
        expected=run("records",automatic)
        for workers in (1,2):
            rapid=root/f"rapid-{workers}.ghx"
            run("pack",src,rapid,"--profile","rapid","--workers",workers,"--block-size",4096)
            assert run("records",rapid)==expected
            assert validate_ghx.validate(rapid)["actual_notes"]==count
            with ghx.Reader(rapid) as reader:
                assert reader.revision==2 and reader.compressed_manifest
                assert len(reader.offsets)>1 and len(list(reader.records()))==count
                assert rapid.read_bytes()[reader.offsets[0]+4]==8
            prior=rapid.read_bytes()
            run("pack",src,rapid,"--profile","rapid","--max-notes",count-1,ok=False)
            assert rapid.read_bytes()==prior
        assert (root/"rapid-1.ghx").read_bytes()==(root/"rapid-2.ghx").read_bytes()
        rapid_python=root/"rapid-python.ghx"
        ghx.pack(src,rapid_python,"rapid",block_size=4096)
        assert json.loads(run("validate",rapid_python))["actual_notes"]==count
        with ghx.Reader(rapid_python) as a, ghx.Reader(rapid) as b:
            assert list(a.records())==list(b.records()) and a.chart==b.chart
        print("rapid GHX1 writer interoperability passed",flush=True)
        # Repeated headers must preserve section membership, schema and
        # node budgets. Include punctuation inside a string for the fallback.
        repeat=root/"headers.json"
        def nodes(value):
            if isinstance(value,dict):return 1+sum(map(nodes,value.values()))
            if isinstance(value,list):return 1+sum(map(nodes,value))
            return 1
        for index,label in enumerate(("tag}part","tag")):
            packed_headers=root/f"headers-{index}.ghx"
            sections=[{"sectionNotes":[[7,1,0]],"label":label},{"mustHitSection":False}]*32
            repeat.write_text(json.dumps({"song":{"notes":sections}}),encoding="utf-8")
            run("pack",repeat,packed_headers)
            with ghx.Reader(packed_headers) as reader:
                assert reader.manifest_tag==b"GHXD"
                budget=nodes(reader.manifest)
                assert [i for i,n in reader.records()]==list(range(0,64,2))
            with patch.dict("os.environ",{"GHX_MAX_MANIFEST_NODES":str(budget)}):
                assert json.loads(run("validate",packed_headers))["actual_notes"]==32
            with patch.dict("os.environ",{"GHX_MAX_MANIFEST_NODES":str(budget-1)}):
                run("validate",packed_headers,ok=False)
        # Drain the 64 KiB zlib buffer during a section boundary flush.
        # Punctuation inside strings is only a hint, never a JSON delimiter.
        wide=root/"wide.json"
        alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
        noise="".join(random.Random(222).choices(alphabet,k=95000))
        for index in (0,1):
            sections=[{"sectionNotes":[[7,1,0],[7,1,0]]}]
            sections.extend({"sectionNotes":[]} for _ in range(128))
            sections.append({"sectionNotes":[[-3,2,0]]})
            sections[index]["label"]=noise+"x"*640000+"}]"
            wide.write_text(json.dumps({"song":{"notes":sections}}),encoding="utf-8")
            dst=root/f"wide-{index}.ghx"
            run("pack",wide,dst)
            assert ghx.verify(dst,wide)==3
            assert validate_ghx.validate(dst)["actual_notes"]==3
        whole=packed_headers.read_bytes()
        tag,start,length,_=ghx.FOOTER.unpack(whole[-ghx.FOOTER.size:])
        stored=whole[start:start+length]
        raw=ghx.expand_manifest(stored,dictionary=True)
        bad=root/"bad-headers.ghx"
        for magic,payload in [(b"GHXZ",stored),(tag,stored[:4]+zlib.compress(raw)),
                              (tag,stored[:6]+bytes(4)+stored[10:]),(tag,stored[:-1]),
                              (tag,stored+b"x"),(tag,bytes(4)+stored[4:]),
                              (b"GHXE",raw.replace(b'"label":',b'"label":1,"label":',1)),
                              (b"GHXE",raw.replace(b'"sectionNotes":[]',b'"sectionNotes":[1]',1)),
                              (b"GHXE",raw.replace(b'"sectionNotes":[]',b'"other":[]',1))]:
            bad.write_bytes(whole[:start]+payload+ghx.FOOTER.pack(magic,start,len(payload),ghx.digest(payload)))
            run("validate",bad,ok=False)
        for j,token in enumerate(("1e1000000001","1e-1000000001","1e-5000")):
            unusual=root/"huge.json"
            unusual.write_text('{"song":{"notes":[{"sectionNotes":[[1,0,0],['+token+',1,1]]}]}}',encoding="utf-8")
            fallback=root/f"fallback-{j}.ghx"
            run("pack",unusual,fallback,"--block-size",8,"--workers",2)
            with ghx.Reader(fallback) as reader:
                assert reader.revision==1 and len(reader.offsets)==2
            assert ghx.verify(fallback,unusual)==2
            required=root/"index-required.ghx"
            run("pack",unusual,required,"--indexed",ok=False)
            assert not required.exists()
        for profile in ("auto","fast","balanced","max","absolute"):
            for indexed in ((True,) if profile=="auto" else (False,True)):
                outputs=[]
                for workers in (1,3):
                    dst=root/f"{profile}-{indexed}-{workers}.ghx"
                    options=["--profile",profile,"--workers",workers,"--block-size",8192]
                    if indexed: options.append("--indexed")
                    assert json.loads(run("pack",src,dst,*options))["actual_notes"]==count
                    assert validate_ghx.validate(dst)["actual_notes"]==count
                    # Compare parsed JSON values, not JSON escape spellings.
                    out=root/"restored.json"
                    ghx.unpack(dst,out)
                    assert ghx.DECODER.decode(source)==ghx.DECODER.decode(out.read_text(encoding="utf-8"))
                    assert json.loads(run("validate",dst))["actual_notes"]==count
                    outputs.append(dst.read_bytes())
                    with ghx.Reader(dst) as reader:
                        assert reader.revision==(2 if indexed else 1)
                        assert len(reader.offsets)>1
                    if indexed:
                        assert run("overlap",dst,"0","1000")==run("overlap",dst,"0","1000","--trusted-index")
                assert outputs[0]==outputs[1],(profile,indexed,"parallel order differs")
                print("native writer",profile,"indexed",indexed,"OK",flush=True)
        # Direct compact manifest writing must equal separate repacking of
        # the same native plain archive, including all note blocks.
        for indexed in (False,True):
            plain=root/f"metadata-plain-{indexed}.ghx"
            compact=root/f"metadata-compact-{indexed}.ghx"
            repacked=root/f"metadata-repacked-{indexed}.ghx"
            options=["--profile","fast","--block-size",8192]
            if indexed:options.append("--indexed")
            run("pack",src,plain,*options)
            run("pack",src,compact,*options,"--compressed-manifest")
            ghx.repack_manifest(plain,repacked)
            # Different zlib versions may choose different DEFLATE streams.
            # The blocks and expanded manifest must nevertheless be identical.
            with ghx.Reader(plain) as p,ghx.Reader(compact) as c,ghx.Reader(repacked) as q:
                assert p.manifest==c.manifest==q.manifest
                assert p.end==c.end==q.end
                assert plain.read_bytes()[:p.end]==compact.read_bytes()[:c.end]
                assert compact.stat().st_size<=plain.stat().st_size
            assert validate_ghx.validate(compact)["actual_notes"]==count
            assert run("records",plain)==run("records",compact)
            if indexed:
                assert run("overlap",plain,"0","1000")==run("overlap",compact,"0","1000")
        print("native direct compressed manifest interoperability passed",flush=True)
        # Optimize complete validated archives, with deterministic tie breaking.
        choices=(4096,8192,16384)
        candidates=[]
        for target in choices:
            path=root/f"candidate-{target}.ghx"
            run("pack",src,path,"--profile","balanced","--workers",2,
                "--indexed","--block-size",target)
            candidates.append((path.stat().st_size,target,path))
        size,target,winner=min(candidates)
        optimized=root/"optimized.ghx"
        report=json.loads(run("pack",src,optimized,"--profile","balanced","--workers",2,
                              "--indexed","--optimize-blocks",*choices))
        assert report["actual_notes"]==count
        assert report["bytes"]==size and report["block_size"]==target
        assert optimized.read_bytes()==winner.read_bytes()
        assert validate_ghx.validate(optimized)["actual_notes"]==count
        # The Python transactional editor must interoperate with native archives
        # and preserve untouched compressed block bytes.
        edited=root/"edited.ghx"
        with ghx.Reader(optimized) as reader:
            expected=list(reader.records())
        result=ghx_edit.edit(optimized,edited,{"operations":[
            {"op":"delete","index":1},
            {"op":"replace","index":2,"section":0,"note":[12,3,200]},
            {"op":"insert","index":2,"section":0,"note":[11,3,0]}
        ]},"fast",4096)
        expected[2]=(0,[12,3,200])
        expected[1]=(0,[11,3,0])
        with ghx.Reader(edited) as reader:
            assert list(reader.records())==expected
        assert result["copied_blocks"]>0
        assert json.loads(run("validate",edited))["actual_notes"]==count
        assert run("overlap",edited,"0","1000")==run("overlap",edited,"0","1000","--trusted-index")
        print("native optimizer and selective editor interoperability passed",flush=True)
        dst=root/"bad.ghx"
        for bad in ['{"song":{"notes":[{"sectionNotes":[[1,2]]}]}}',
                    '{"song":{"notes":[{"sectionNotes":[[1,2,0],[1 2,3,4]]}]}}',
                    '{"song":{"notes":[{"sectionNotes":[[1,2,0]],"sectionNotes":[]}]}}',
                    '{"song":{"notes":[]},"extra":NaN}',
                    '{"song":{"notes":[]}} trailing',
                    '{"song":{"notes":[{"sectionNotes":[[1,2,0,{"x":1,"x":2}]]}]}}']:
            src.write_text(bad,encoding="utf-8")
            run("pack",src,dst,ok=False)
            assert not dst.exists()
        src.write_text('{"song":{"notes":[{"sectionNotes":[[0,1,0],[0,1,0]]}]}}',encoding="utf-8")
        run("pack",src,dst,"--max-notes",1,ok=False)
        assert not dst.exists()
        dst.write_bytes(b"existing")
        run("pack",src,dst,ok=False)
        assert dst.read_bytes()==b"existing"
        src.write_text('{"song":{"notes":[]}}',encoding="utf-8")
        empty=root/"empty.ghx"
        run("pack",src,empty,"--indexed")
        assert validate_ghx.validate(empty)["actual_notes"]==0
        assert not list(root.glob(".ghx-write-*"))
    print("native writer cross-language conformance passed",flush=True)


if __name__=="__main__":
    main()
