import tempfile
from pathlib import Path
import unittest
import ghx
import ghx_paged as paged
import ghx_segment as segment
import validate_ghx
import validate_paged

class WindowCacheTests(unittest.TestCase):
    def test_exact_key_and_single_window(self):
        calls=[]
        def compress(data):
            calls.append(data);return (0,data)
        cache=segment.WindowCache(compress)
        for data,count in ((b"a",1),(b"a",1),(b"b",1),(b"a",1),(b"a",2)):
            self.assertEqual(cache.choose(data,count),((data,count,0,data),))
        self.assertEqual(cache.hits,1);self.assertEqual(cache.misses,4)
        self.assertEqual(len(calls),4)
    def test_wire_equivalence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"source.json"
            note='[0,1,0,"Normal"]'
            source.write_text('{"song":{"notes":[{"sectionNotes":['+','.join([note]*2048+['[0,1,0,"Other"]']+[note]*2048)+']}]}}')
            for indexed in (False,True):
                for adaptive in (False,True):
                    for mode in ("flat","paged","section"):
                        a=root/"cached";b=root/"plain"
                        for target,enabled in ((a,True),(b,False)):
                            if mode=="flat":
                                ghx.pack(source,target,"fast",1024,indexed,True,4097,adaptive,enabled)
                            else:
                                paged.pack(source,target,"fast",1024,4,indexed,4097,adaptive,True,1 if mode=="section" else None,enabled)
                        self.assertEqual(a.read_bytes(),b.read_bytes())
                        report=(validate_ghx if mode=="flat" else validate_paged).validate(a,4097)
                        self.assertEqual(report["actual_notes"],4097)
                        a.unlink();b.unlink()
if __name__=="__main__":unittest.main()
