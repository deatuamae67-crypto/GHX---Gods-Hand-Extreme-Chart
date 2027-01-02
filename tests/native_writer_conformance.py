"""Cross-language native writer conformance; all inputs are explicit notes."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import zlib
from unittest.mock import patch

import ghx
import ghx_edit
import validate_ghx
from native_conformance import rows as fixture_rows
from test_automatic import (TAP_CASES, bound_offset_chart, check_bound_envelopes,
                            check_mixed_layouts, check_short_offsets, final_frame_chart, fractional_cases,
                            fractional_chart, irregular_taps, offset_chart,
                            sparse_chords, two_block_size)
from test_ieee import exact_tokens, make_rows, forced as force_ieee
import ghx_ieee
import ghx_entropy
import ghx_cross
from test_context import forced as force_context, fixture_rows as context_rows, forced_plane as context_plane
from test_cross import fixture_rows as cross_rows, choose as cross_choose
from test_entropy import forced as force_entropy, forced_models


def check_single_block_stride(root, run, automatic_sizes):
    # The origin needs four bytes and every later gap fits in three.
    # Below 4,096 rows only the uniform stride can beat the isolated
    # encoder. Allow different Zstandard versions to favour either size.
    savings = []
    for rows in (512, 1024):
        rng = random.Random(437)
        value = 10_000_000
        notes = []
        for i in range(rows):
            value += 61_587 + 17 * rng.randrange(24)
            whole, fraction = divmod(value, 100)
            notes.append(f"[{whole}.{fraction:02},{(i+i//8)%4},0]")
        source = root / f"stride-{rows}.json"
        source.write_text(fractional_chart(notes), encoding="utf-8")
        # Count framed bytes after fractional_chart inserts the duplicate.
        width = sum(ghx.RECORD.size + len(note) for note in notes)
        for limit in (width, width - 1):
            target = root / f"stride-{rows}-{limit}.ghx"
            run("pack", source, target, "--block-size", limit, "--workers", 4)
            assert ghx.verify(target, source) == validate_ghx.validate(target)["actual_notes"] == rows
            with ghx.Reader(target) as reader:
                codec, count, size, _, packet = reader.block_payload(0)
                base_codec, base_size, prior = automatic_sizes(ghx.decompress(codec, packet, size))
                assert codec == base_codec
                if limit == width:
                    assert (len(reader.offsets), count, size) == (1, rows, width)
                    assert len(packet) <= base_size
                    savings.append(base_size - len(packet))
                else:
                    # The last note spilled. The first block must retain
                    # one of the packets used for multi-block offset pricing.
                    assert (len(reader.offsets), count) == (2, rows - 1)
                    assert len(packet) in (base_size, prior)
    assert any(savings), ("missing single-block timestamp stride", savings)


def check_shared_spill(binary, root):
    # Three large shared frames after an eligible ID 8 packet. With the
    # input and output open there is room for just one scratch file.
    chart = offset_chart(230)
    rng = random.Random(437)
    tail = [[0, 1, 1, rng.randbytes(320000).hex()] for _ in range(10)]
    chart["song"]["notes"][-1]["sectionNotes"] = tail
    source, target = root / "spill.json", root / "spill.ghx"
    source.write_text(json.dumps(chart, separators=(",", ":")), encoding="utf-8")
    command = [binary, "pack", source, target]
    if sys.platform.startswith("linux"):
        import resource

        def limit_files():
            resource.setrlimit(resource.RLIMIT_NOFILE, (6, 6))

        subprocess.run(command, check=True, timeout=120, preexec_fn=limit_files)
    else:
        subprocess.run(command, check=True, timeout=120)
    assert ghx.verify(target, source) == 110423
    with ghx.Reader(target) as reader:
        assert len(reader.offsets) == 5
        assert reader.offsets[-1] - reader.offsets[0] > 2 << 20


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
        check_bound_envelopes(root/"bounds.json",root/"bounds.ghx",
                              lambda path,target: run("pack",path,target),["1e1","14e2","14e2"])
        for tokens in ("[-0.125,3,0],[1.75,0,0.125]", "[-1e-1000000000,1,0],[1e1000000000,3,0]"):
            path,target=root/"exact.json",root/"exact.ghx"
            path.write_text('{"song":{"notes":[{"sectionNotes":['+tokens+']}]}}',encoding="utf-8")
            target.unlink(missing_ok=True)
            run("pack",path,target)
            assert ghx.verify(target,path)==validate_ghx.validate(target)["actual_notes"]==2
        # Exercise the bounded ID 8 search without assuming both Zstandard
        # libraries emit the same bytes. Check every section and note.
        sparse,packed_sparse=root/"sparse.json",root/"sparse.ghx"
        chords=list(sparse_chords(20000))
        split=len(chords)//3
        sections=[{"sectionNotes":chords[:split]},{"sectionNotes":[]},
                  {"mustHitSection":True},{"sectionNotes":chords[split:]}]
        sparse.write_text(json.dumps({"song":{"notes":sections}}),encoding="utf-8")
        run("pack",sparse,packed_sparse)
        with ghx.Reader(packed_sparse) as reader:
            assert len(reader.offsets)==1 and reader.block_payload(0)[0]==8
        assert ghx.verify(packed_sparse,sparse)==len(chords)
        assert validate_ghx.validate(packed_sparse)["actual_notes"]==len(chords)
        def automatic_sizes(raw):
            fixture.write_bytes(raw)
            result=subprocess.check_output([args.encoder_test.resolve(),"--automatic-sizes",fixture],timeout=60)
            return tuple(map(int,result.split()))

        check_single_block_stride(root, run, automatic_sizes)
        # Compare every original section and decimal token across readers,
        # including a duplicate on opposite sides of empty sections.
        for label,rows,chords_json in fractional_cases():
            chords_path=root/f"fractional-{label}.json"
            target=chords_path.with_suffix(".ghx")
            chords_path.write_text(chords_json,encoding="utf-8")
            run("pack",chords_path,target)
            assert ghx.verify(target,chords_path)==validate_ghx.validate(target)["actual_notes"]==rows
            with ghx.Reader(target) as reader:
                codec,n,size,_,packet=reader.block_payload(0)
                assert (codec,n)==(24,rows)
                raw=ghx.decompress(codec,packet,size)
                assert run("records",target)==raw
                # The isolated encoder cannot assume this is the only frame.
                base_codec,base_size,_=automatic_sizes(raw)
                assert codec==base_codec and len(packet)<=base_size
                # This 4,097-row case must beat the isolated packet. Equality
                # would let a writer that never enables the trial pass.
                if label=="limit-plus":
                    assert len(packet)<base_size, (label,len(packet),base_size)
            parallel=target.with_suffix(".parallel.ghx")
            run("pack",chords_path,parallel,"--workers",4)
            assert parallel.read_bytes()==target.read_bytes()
        # Exercise both outcomes of the extra trial on Zstandard 1.5.7.
        # Other library versions may produce different frames.
        for rows,period in TAP_CASES:
            taps=root/f"taps-{rows}-{period}.json"
            target=taps.with_suffix(".ghx")
            section={"sectionNotes":list(irregular_taps(rows,period))}
            taps.write_text(json.dumps({"song":{"notes":[section]}}),encoding="utf-8")
            run("pack",taps,target)
            assert ghx.verify(target,taps)==rows
            with ghx.Reader(target) as reader:
                codec,n,size,_,packet=reader.block_payload(0)
                assert (codec,n)==(8,rows)
                fixture.write_bytes(ghx.decompress(codec,packet,size))
                initial=taps.with_suffix(".bin")
                subprocess.run([args.encoder_test.resolve(),"--encode","8",fixture,initial],
                               check=True,timeout=60)
                assert len(packet)<=initial.stat().st_size
        def pack_mixed(source,target,width):
            run("pack",source,target,"--block-size",width,"--workers",3)

        check_mixed_layouts(root/"mixed.json",root/"mixed.ghx",pack_mixed,automatic_sizes)
        check_short_offsets(root/"short.json",root/"short.ghx",pack_mixed,automatic_sizes)
        # Compare with this native library's level-9 frame. A smaller
        # first packet can make the complete file larger.
        shifted=root/"offsets.json"
        shifted.write_text(json.dumps(offset_chart(522)),encoding="utf-8")
        for workers in (1,2):
            target=root/f"offsets-{workers}.ghx"
            run("pack",shifted,target,"--workers",workers)
        assert target.read_bytes()==(root/"offsets-1.ghx").read_bytes()
        assert ghx.verify(target,shifted)==110416
        assert validate_ghx.validate(target)["actual_notes"]==110416
        with ghx.Reader(target) as reader:
            codec,rows,size,_,packet=reader.block_payload(0)
            assert (codec,rows)==(8,110413)
            fixture.write_bytes(ghx.decompress(codec,packet,size))
            prior=root/"level9.bin"
            subprocess.run([str(args.encoder_test.resolve()),"--encode","8",fixture,prior],
                           check=True,timeout=60)
            assert two_block_size(reader,packet)<=two_block_size(reader,prior.read_bytes())
        # The same first block can win with a different spelling of the
        # second block's bounds. Measure both layouts with this library.
        changed=bound_offset_chart()
        shifted.write_text(json.dumps(changed),encoding="utf-8")
        target=root/"changed-bounds.ghx"
        run("pack",shifted,target)
        assert ghx.verify(target,shifted)==110416
        changed["song"]["notes"].pop()
        shifted.write_text(json.dumps(changed),encoding="utf-8")
        run("pack",shifted,root/"first.ghx")
        with ghx.Reader(target) as reader, ghx.Reader(root/"first.ghx") as first:
            frames=(prior.read_bytes(),first.block_payload(0)[4])
            tables=([["0","110412e0","110412e0"],["6212e1","12035e1","12035e1"]],
                    [["0","110412","110412"],["62120","120350","120350"]])
            assert target.stat().st_size==min(two_block_size(reader,p,t) for t in tables for p in frames)
        # Even if the first frame keeps its old size, the last frame
        # must match an isolated automatic encode on this native library.
        final=final_frame_chart()
        pair=root/"pair.json"
        pair.write_text(json.dumps(final),encoding="utf-8")
        notes=final["song"]["notes"][0]["sectionNotes"]
        del notes[:len(notes)//2]
        single=root/"single.json"
        single.write_text(json.dumps(final),encoding="utf-8")
        run("pack",single,root/"single.ghx")
        for workers in (1,2):
            target=root/f"pair-{workers}.ghx"
            run("pack",pair,target,"--workers",workers)
        assert target.read_bytes()==(root/"pair-1.ghx").read_bytes()
        assert ghx.verify(target,pair)==220826
        with ghx.Reader(target) as reader, ghx.Reader(root/"single.ghx") as isolated:
            assert len(reader.offsets)==2 and len(isolated.offsets)==1
            assert reader.block_payload(1)==isolated.block_payload(0)
            assert target.stat().st_size<=two_block_size(reader,prior.read_bytes())
        # A mixed pair would defeat the adjacent decoded-window cache.
        pair.write_text(json.dumps(final_frame_chart(repeated=True)),encoding="utf-8")
        target=root/"identical.ghx"
        run("pack",pair,target,"--workers",2)
        assert ghx.verify(target,pair)==220826
        with ghx.Reader(target) as reader:
            assert len(reader.offsets)==2
            assert reader.block_payload(0)==reader.block_payload(1)
        check_shared_spill(binary, root)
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
