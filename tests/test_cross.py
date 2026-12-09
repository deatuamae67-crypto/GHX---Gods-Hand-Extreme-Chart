from pathlib import Path
import random
import struct
import tempfile
import unittest
import zlib

import ghx
import ghx_cross
import validate_ghx


def fixture_rows(count=500):
    rng=random.Random(921)
    clocks=[0]*8
    raw=bytearray()
    for i in range(count):
        lane=rng.randrange(8)
        clocks[lane]+=lane*13+1
        note=f'[{clocks[lane]},{lane},{lane*125},"lane-{lane}"]'.encode()
        raw+=struct.pack("<II",i//250,len(note))+note
    return bytes(raw)


def choose(data):
    return min([(0,data),(1,zlib.compress(data,9))],key=lambda x:len(x[1]))


class CrossTests(unittest.TestCase):
    def test_all_modes(self):
        raw=fixture_rows()
        note=b"[-0.000,-1,1.00,\"x\"]"
        raw+=struct.pack("<II",2,len(note))+note
        # Include exact duplicate and arbitrary precision literal fields.
        for note in (b"[1.234567890123456789,999999999999999999999,0]",
                     b"[1.234567890123456789,999999999999999999999,0]"):
            raw+=struct.pack("<II",2,len(note))+note
        for mode in range(4):
            payload=ghx_cross.encode(raw,mode,choose)
            for decoder in (ghx.decompress,validate_ghx.decode):
                self.assertEqual(decoder(19,payload,len(raw)),raw)
                for bad in (payload[:-1],payload+b"\0",bytes([4])+payload[1:]):
                    with self.assertRaises((ValueError,zlib.error)):
                        decoder(19,bad,len(raw))
    def test_frozen_profile(self):
        raw=fixture_rows(2000)
        old_id,old=ghx.compress(raw,"v14-absolute")
        codec,payload=ghx.compress(raw,"absolute")
        self.assertLessEqual(old_id,18)
        self.assertLessEqual(len(payload),len(old))
        self.assertEqual(ghx.decompress(codec,payload,len(raw)),raw)
        self.assertEqual(validate_ghx.decode(codec,payload,len(raw)),raw)


class ManifestTests(unittest.TestCase):
    def test_repack_both_revisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json"
            src.write_text(ghx.encode_json({"song":{"notes":[{"sectionNotes":[[1,0,0],[1,0,0]],
                "custom":"metadata"*1000}]}}))
            for indexed in (False,True):
                old=root/f"{indexed}-old.ghx";new=root/f"{indexed}-new.ghx";plain=root/f"{indexed}-plain.ghx"
                ghx.pack(src,old,"fast",indexed=indexed)
                report=ghx.repack_manifest(old,new)
                self.assertTrue(report["compressed"])
                self.assertEqual(report["actual_notes"],2)
                self.assertLess(new.stat().st_size,old.stat().st_size)
                with ghx.Reader(old) as a,ghx.Reader(new) as b:
                    self.assertEqual(a.manifest,b.manifest)
                    self.assertEqual(old.read_bytes()[:a.end],new.read_bytes()[:b.end])
                    self.assertTrue(b.compressed_manifest)
                self.assertEqual(ghx.verify(new,src),2)
                self.assertEqual(validate_ghx.validate(new)["actual_notes"],2)
                ghx.repack_manifest(new,plain,plain=True)
                self.assertEqual(plain.read_bytes(),old.read_bytes())
                with self.assertRaises(ValueError):ghx.repack_manifest(old,new)

    def test_malformed_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";path=root/"file.ghx"
            src.write_text('{"song":{"notes":[]}}')
            ghx.pack(src,path,"fast")
            original=path.read_bytes()
            with ghx.Reader(path) as reader:offset=reader.end
            raw=original[offset:-52]
            good=struct.pack("<I",len(raw))+zlib.compress(raw)
            for payload in (good[:-1],good+b"\0",struct.pack("<I",ghx.MAX_META+1)+good[4:],
                            struct.pack("<I",len(raw)-1)+good[4:],good[:4]):
                path.write_bytes(original[:offset]+payload+ghx.FOOTER.pack(b"GHXZ",offset,len(payload),ghx.digest(payload)))
                for validate in (ghx.verify,validate_ghx.validate):
                    with self.assertRaises((ValueError,zlib.error)):validate(path)


if __name__=="__main__":
    unittest.main()
