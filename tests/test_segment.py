import json
from pathlib import Path
import struct
import tempfile
import unittest

import ghx
import ghx_paged
import ghx_segment
import validate_ghx
import validate_paged


def fixture(path,n=1200):
    # Explicit records; alternation of distinct value distributions.
    import random
    r=random.Random(277)
    notes=[]
    for i in range(n):
        if i<n//2:
            notes.append([i*4,i%4,0,"regular"])
        else:
            notes.append([i*4+r.randrange(4),r.randrange(8),r.randrange(2048),
                          "irregular-"+str(r.randrange(20))])
    notes[2]=notes[1]
    path.write_text(json.dumps({"song":{"notes":[{"sectionNotes":notes[:n//2]},
        {"sectionNotes":[]},{"sectionNotes":notes[n//2:]}]}}),encoding="utf-8")
    return notes


class SegmentationTests(unittest.TestCase):
    def test_select_and_reject_split(self):
        # A controlled encoder cost function tests the decision rule,
        # not compression correctness. Real encoders are tested below.
        a=b'[1,0,0,"'+b"a"*1500+b'"]'
        b=b'[2,1,0,"'+b"b"*1500+b'"]'
        raw=b"".join(struct.pack("<II",0,len(n))+n for n in (a,b))
        calls=[]
        def compress(data):
            calls.append(data)
            return 0,b"x"*(1000 if len(data)==len(raw) else 20)
        parts=ghx_segment.choose(raw,2,compress,True)
        self.assertEqual(len(parts),2)
        self.assertEqual(b"".join(p[0] for p in parts),raw)
        self.assertEqual(sum(p[1] for p in parts),2)
        self.assertEqual(len(calls),3)
        self.assertEqual(len(ghx_segment.choose(raw,2,lambda x:(0,b"x"),True)),1)

    def test_bounded_search(self):
        note=b"[1,0,0]";record=struct.pack("<II",0,len(note))+note
        raw=record*1024;calls=[]
        def compress(data):
            calls.append(len(data));return 0,data
        parts=ghx_segment.choose(raw,1024,compress,True)
        self.assertEqual(len(calls),7)
        self.assertEqual(len(parts),1)
        self.assertIsNone(ghx_segment.split(record))
        self.assertEqual(ghx_segment.split(raw),(len(raw)//2,512))

    def test_section_boundary_alternative(self):
        note=b"[1,0,0]"
        raw=b"".join(struct.pack("<II",int(i>=100),len(note))+note for i in range(512))
        self.assertEqual(ghx_segment.split_candidates(raw),[(256*15,256),(100*15,100)])
        calls=[]
        def compress(data):
            calls.append(data);return 0,data
        ghx_segment.choose(raw,512,compress,True)
        self.assertLessEqual(len(calls),13)
        self.assertGreater(len(calls),7)

    def test_roundtrip_and_whole_file_minimum(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";fixture(src)
            candidates=[]
            for indexed in (False,True):
                for width in (0,3):
                    for adaptive in (False,True):
                        path=root/f"{indexed}-{width}-{adaptive}.ghx"
                        if width:
                            ghx_paged.pack(src,path,"fast",16384,width,indexed,1200,adaptive)
                            self.assertEqual(validate_paged.validate(path)["actual_notes"],1200)
                            reader=ghx_paged.PagedReader
                        else:
                            ghx.pack(src,path,"fast",16384,indexed,True,1200,adaptive)
                            self.assertEqual(validate_ghx.validate(path)["actual_notes"],1200)
                            reader=ghx.Reader
                        with reader(path) as r:
                            records=list(r.records())
                            if not adaptive:expected=records
                            else:self.assertEqual(records,expected)
                        if indexed:candidates.append((path.stat().st_size,16384,width,adaptive,path))
            size,target,width,adaptive,winner=min(candidates)
            dest=root/"best.ghx"
            report=ghx_paged.optimize(src,dest,"fast",[16384],[0,3],True,1200,
                                      compare_segments=True)
            self.assertEqual((report["bytes"],report["block_size"],report["page_rows"],report["adaptive"]),
                             (size,target,width,adaptive))
            self.assertEqual(report["candidates"],4)
            self.assertEqual(dest.read_bytes(),winner.read_bytes())

if __name__=="__main__":unittest.main()
