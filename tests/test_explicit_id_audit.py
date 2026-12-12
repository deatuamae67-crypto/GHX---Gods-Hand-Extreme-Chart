import hashlib
import unittest
from unittest.mock import patch
import explicit_id_profile_research as base
import compact_explicit_directory_research as explicit
import explicit_id_audit_research as audit
import extended_explicit_id_research as codecs
from test_explicit_id_profile import fixture


class ExplicitIdAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            codecs.zstd(); codecs.brotli()
        except RuntimeError as exc:
            raise unittest.SkipTest(str(exc))

    def test_stream_and_accounting(self):
        blocks=[]; originals=[]; expected=[]; total=0
        for section,k in enumerate((1,2,17,257)):
            raw,ids,keys=fixture(5003,k,'rare')
            keys=[(section,n) for _,n in keys]
            records=[keys[i] for i in ids]
            raw=b''.join(base.REC.pack(s,len(n))+n for s,n in records)
            wire,_=explicit.candidates(raw,(4096,))[0]
            blocks.append((54,len(ids),len(raw),hashlib.sha256(raw).digest(),wire))
            originals.append(raw); expected.extend(records); total+=len(ids)
        observed=[]
        # Fail if the audit attempts the full raw block inverse.
        with patch.object(explicit,'decode',side_effect=AssertionError('raw expansion')), \
             patch.object(base,'decode_view',side_effect=AssertionError('raw expansion')):
            result=audit.audit_blocks(iter(blocks),total,total,record_check=lambda s,n:observed.append((s,n)))
        self.assertEqual(observed,expected)
        self.assertEqual(result['record_sha256'],hashlib.sha256(b''.join(originals)).hexdigest())
        self.assertEqual(result['width_counts'],{1:10006,5:5003,9:5003})
        self.assertEqual(result['logical_id_bits'],5003*16)
        self.assertEqual(result['payload_bytes'],sum(len(b[-1]) for b in blocks))
        self.assertEqual(result['raw_record_bytes'],sum(map(len,originals)))
        report=audit.physical_report(result,result['payload_bytes']+100,200,24)
        self.assertEqual(report['total_bytes'],result['payload_bytes']+324)
        self.assertEqual(report['prefix_framing_bytes'],100)
        self.assertEqual(report['physical_bits_per_note'],8*report['total_bytes']/total)
        for bad in ([(53,*blocks[0][1:])]+blocks[1:], blocks[::-1], blocks[:-1],
                    [(54,5002,*blocks[0][2:])]+blocks[1:],
                    [(*blocks[0][:3],bytes(32),blocks[0][-1])]+blocks[1:]):
            with self.assertRaises(ValueError):audit.audit_blocks(bad,total,total)
        with self.assertRaises(ValueError):audit.audit_blocks(blocks,total,total-1)

    def test_visitor_failure_and_empty(self):
        raw,_,_=fixture(1000,2,'cycle');wire,_=explicit.candidates(raw,(256,))[0]
        v=explicit.View(wire,len(raw));digest=hashlib.sha256(raw).digest()
        v.verify(digest)
        def fail(s,n):raise RuntimeError('visitor rejection')
        with self.assertRaises(RuntimeError):v.verify(digest,visitor=fail)
        with self.assertRaises(ValueError):v.record_at(0)
        report=audit.audit_blocks([],0,0)
        self.assertEqual(report['record_sha256'],hashlib.sha256(b'').hexdigest())
        self.assertIsNone(audit.physical_report(report,60,136,24)['physical_bits_per_note'])
        with self.assertRaises(ValueError):audit.physical_report(dict(report,payload_bytes=61),60,136,24)

if __name__=='__main__':unittest.main()
