"""Revision 5 archive-trained bank, independent inverse and whole-file selection."""
from pathlib import Path
import tempfile
import unittest
import random
import struct
import ghx
import ghx_paged as paged
import ghx_trained as trained
import train_models
import validate_paged
import validate_ghx


def fixture(path,n=3000):
    rng=random.Random(921)
    notes=[[i*4+rng.randrange(4),rng.randrange(4),rng.randrange(32),"type-"+str(rng.randrange(16))]
           for i in range(n)]
    if n>5:notes[5]=notes[4]
    path.write_text(ghx.encode_json({"song":{"notes":[{"sectionNotes":notes}]}}),encoding="utf-8")
    return notes


def raw_archive(path,notes,rows=32,indexed=True):
    """Forced stored baseline to guarantee that the trained inverse is exercised."""
    with open(path,"wb") as out,tempfile.TemporaryFile() as pages,tempfile.TemporaryFile() as entries:
        out.write(ghx.HEADER.pack(b"GHX1",4))
        spool=paged.PageSpool(pages,entries,7,indexed,True)
        for start in range(0,len(notes),rows):
            batch=notes[start:start+rows];raw=bytearray();bounds=paged.ghx_index.Bounds()
            for note in batch:
                b=ghx.encode_json(note).encode();raw+=ghx.RECORD.pack(0,len(b))+b
                if indexed:bounds.add(note)
            spool.append(out.tell(),bounds.values() if indexed else None)
            paged.write_block(out,0,len(batch),len(raw),ghx.digest(raw),raw,True)
        spool.finish(out,{"song":{"notes":[{"sectionNotes":[]}]}},len(notes))


def replace_bank(path,bank):
    raw=path.read_bytes();tag,offset,n,_=ghx.FOOTER.unpack(raw[-52:])
    assert tag==b"GHP5"
    stored=raw[offset:offset+n];mode,size=paged.ROOT.unpack_from(stored)
    root=ghx.decode_json(paged.expand(stored[9:],size,mode));root["models"]=bank
    stored=paged.envelope(ghx.encode_json(root).encode())
    path.write_bytes(raw[:offset]+stored+ghx.FOOTER.pack(tag,offset,len(stored),ghx.digest(stored)))


class TrainedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.src=self.root/"chart.json";self.notes=fixture(self.src)
    def test_normalization_and_streams(self):
        rng=random.Random(277)
        for counts in ([0]*256,[1]*256,[10**30]+[0]*255,[rng.randrange(100) for _ in range(256)]):
            f=trained.normalize(counts)
            self.assertEqual(sum(f),4096);self.assertGreaterEqual(min(f),1)
            raw=bytes(rng.randrange(256) for _ in range(512))
            packed=trained.encode_stream(raw,f)
            self.assertEqual(trained.decode_stream(packed,len(raw),f),raw)
            for bad in (packed[:-1],packed+b"\0",bytes(4)+packed[4:]):
                with self.assertRaises(ValueError):trained.decode_stream(bad,len(raw),f)
    def test_full_archive(self):
        baseline=self.root/"base.ghx";dest=self.root/"trained.ghx";restored=self.root/"flat.ghx"
        raw_archive(baseline,self.notes)
        report=train_models.train(baseline,dest)
        self.assertEqual(report["revision"],5);self.assertGreater(report["trained_blocks"],0)
        self.assertLess(report["bytes"],report["source_bytes"])
        self.assertEqual(validate_paged.validate(dest),validate_paged.validate(baseline))
        with paged.PagedReader(dest) as r:
            self.assertEqual(r.revision,5);self.assertEqual(r.chart,{"song":{"notes":[{"sectionNotes":[]}]}})
            self.assertEqual(list(r.records()),[(0,note) for note in self.notes])
            for i in (0,r.block_count//2,r.block_count-1):
                self.assertEqual(list(r.block_records(i)),[(0,n) for n in self.notes[i*32:(i+1)*32]])
            self.assertIn(27,[r.block_payload(i)[0] for i in range(r.block_count)])
            bank=r.models
        paged.restore(dest,restored)
        self.assertEqual(validate_ghx.validate(restored)["actual_notes"],len(self.notes))
        self.assertEqual(ghx.verify(restored,self.src),len(self.notes))
        with self.assertRaises(ValueError):paged.reframe(dest,self.root/"lost.ghx")
        with self.assertRaises(ValueError):train_models.train(baseline,dest)
        original=dest.read_bytes()
        for bad in (bank[:-1],[[1]*256]*5,[bank[0][:-1]]+bank[1:],
                    [[True]+bank[0][1:]]+bank[1:]):
            dest.write_bytes(original);replace_bank(dest,bad)
            with self.assertRaises(ValueError):validate_paged.validate(dest)
            with self.assertRaises(ValueError):paged.PagedReader(dest)
        dest.write_bytes(original)
        # Recomputed root hash but an altered valid model bank: decoded
        # records must fail the block checksum or entropy termination.
        replacement=[[16]*256 for _ in range(5)]
        replace_bank(dest,replacement)
        with self.assertRaises(ValueError):validate_paged.validate(dest)
    def test_empty_and_fallback(self):
        empty=self.root/"empty.json";empty.write_text('{"song":{"notes":[]}}')
        baseline=self.root/"empty.ghx";dest=self.root/"fallback.ghx"
        paged.pack(empty,baseline,"fast",compact_blocks=True)
        report=train_models.train(baseline,dest)
        self.assertEqual(report["revision"],4);self.assertEqual(dest.read_bytes(),baseline.read_bytes())
        forced=self.root/"forced.ghx";train_models.train(baseline,forced,force=True)
        self.assertEqual(validate_paged.validate(forced)["actual_notes"],0)
        with paged.PagedReader(forced) as r:self.assertEqual(r.revision,5)

if __name__=="__main__":unittest.main()
