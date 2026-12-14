"""Physical GHXO v5/v6 identity, metadata migration and strict format separation."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_paged as paged
import explicit_ordinal_research as explicit
import integrated_entropy_ordinal_research as integrated
import upgrade_compact_ordinal as upgrade
import audit_explicit_ordinal as audit
import extended_explicit_id_research as codecs


class CompactIndexArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: codecs.zstd();codecs.brotli()
        except RuntimeError as exc:raise unittest.SkipTest(str(exc))

    def test_older_strict_frames_survive_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, base = root/'chart.json', root/'base.ghx'
            notes = [b'[%d,1,0]' % (i//256) for i in range(4097)]
            source.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
            paged.pack(source,base,"fast",8388608,16,False,len(notes),False,True)
            for version in (3, 4):
                old, new = root/f'old-{version}', root/f'new-{version}'
                before = explicit.build(base, old, 256, 256, len(notes), version=version)
                after = upgrade.upgrade(old, new, len(notes))
                prefix = before['prefix_bytes']
                self.assertEqual(new.read_bytes()[:prefix],old.read_bytes()[:prefix])
                self.assertEqual(new.read_bytes()[prefix:prefix+4],b'GHO3')
                self.assertGreater(after['saved_bytes'], 0)
                with explicit.View(new, len(notes)) as view:
                    self.assertTrue(audit.check_occurrences(view, source, len(notes))['source_match'])

    def test_exact_prefix_and_migration(self):
        for kind,n in (("identical",100000),("unique",6000)):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);source=root/"chart.json";base=root/"base.ghx"
                notes=[b"[%d,1,0]"%(0 if kind=="identical" else i) for i in range(n)]
                source.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
                digest=hashlib.sha256(b''.join(ghx.RECORD.pack(0,len(note))+note for note in notes)).hexdigest()
                paged.pack(source,base,"fast",8388608,16,False,n,False,True)
                old=root/"v5.ghxo";new=root/"v6.ghxo";converted=root/"converted.ghxo"
                r5=explicit.build(base,old,256,65536,n,version=5)
                r6=explicit.build(base,new,256,65536,n,version=6)
                original=old.read_bytes();wire=new.read_bytes();a,b=integrated.extent(new)
                self.assertEqual(original[:a],wire[:a]);self.assertEqual(wire[a:a+4],b"GHO3")
                self.assertEqual(original[r5["prefix_bytes"]:r5["prefix_bytes"]+4],b"GHO2")
                self.assertEqual(r5["prefix_bytes"],a);self.assertEqual(r6["record_sha256"],digest)
                self.assertEqual(r6["explicit_ids"],n);self.assertEqual(r6["total_bytes"],len(wire))
                self.assertEqual(r6["total_bytes"],a+b+integrated.TRAILER.size)
                self.assertLess(r6["index_bytes"],r5["index_bytes"])
                self.assertEqual(r5["total_bytes"]-r6["total_bytes"],r5["index_bytes"]-r6["index_bytes"])
                with patch.object(explicit,"build",side_effect=AssertionError("re-encoding")), \
                     patch.object(explicit.adaptive_pages,"choose",side_effect=AssertionError("compression")):
                    report=upgrade.upgrade(old,converted,n)
                self.assertEqual(converted.read_bytes(),wire)
                tuned=root/"tuned.ghxo"
                tuned_report=upgrade.upgrade(old,tuned,n,index_search="tuned")
                self.assertEqual(tuned.read_bytes()[:a],wire[:a])
                self.assertLessEqual(tuned_report["total_bytes"],r6["total_bytes"])
                with explicit.View(tuned,n) as tuned_view:
                    self.assertTrue(audit.check_occurrences(tuned_view,source,n)["source_match"])
                with self.assertRaises(ValueError):explicit.build(base,root/"bad-search",version=5,index_search="tuned")
                self.assertFalse((root/"bad-search").exists())
                self.assertEqual(old.read_bytes(),original)
                self.assertEqual(report["saved_bytes"],r5["total_bytes"]-r6["total_bytes"])
                with explicit.View(new,n) as view:
                    self.assertEqual(view.version,6);self.assertEqual(view.record_hash.hex(),digest)
                    self.assertTrue(audit.check_occurrences(view,source,n)["source_match"])
                    for i in (0,255,256,4095,4096,n-1):
                        self.assertEqual(view.record_at(i),(0,notes[i]))
                    for i in range(view.entries):
                        block,first,count,steps=view.locate(i*view.stride)
                        self.assertLessEqual(steps,view.stride)
                        self.assertLessEqual(first,i*view.stride)
                        self.assertLess(i*view.stride,first+count)
                bad=root/"bad.ghxo"
                for old_version in (2,3,4,5):
                    bad.write_bytes(wire[:-integrated.TRAILER.size]+integrated.TRAILER.pack(b"GHXO",old_version,a,b))
                    with self.assertRaises(ValueError):integrated.View(bad,n)
                a5,b5=integrated.extent(old)
                bad.write_bytes(original[:-integrated.TRAILER.size]+integrated.TRAILER.pack(b"GHXO",6,a5,b5))
                with self.assertRaises(ValueError):explicit.View(bad,n)
                for data in (wire[:-1],wire+b'x',wire[:a+5]+bytes([wire[a+5]^1])+wire[a+6:]):
                    bad.write_bytes(data)
                    with self.assertRaises(ValueError):explicit.View(bad,n)
                with self.assertRaises(ValueError):explicit.View(new,n-1)
                with self.assertRaises(ValueError):upgrade.upgrade(new,root/"bad-upgrade",n)
                self.assertFalse((root/"bad-upgrade").exists())
                with self.assertRaises(ValueError):upgrade.upgrade(old,converted,n)

if __name__=="__main__":unittest.main()
