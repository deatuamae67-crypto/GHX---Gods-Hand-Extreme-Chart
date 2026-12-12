import hashlib
import unittest
from unittest.mock import patch
import explicit_id_profile_research as base
import explicit_id_audit_research as audit
import compact_explicit_directory_research as c
import compact_explicit_dictionary_research as d
import compact_explicit_header_research as h
import extended_explicit_id_research as x
import explicit_occurrence_conformance as o
from test_explicit_id_profile import fixture


class ExplicitOccurrenceConformance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: x.zstd(); x.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_exact_slots_and_source(self):
        blocks=[]; source=[]; raw_parts=[]
        for k,kind,tag,module in ((1,'cycle',54,c),(2,'cycle',55,d),(17,'rare',56,h),(257,'uniform',56,h)):
            raw,ids,keys=fixture(5003,k,kind); wire,_=module.candidates(raw,(1024,))[0]
            blocks.append((tag,len(ids),len(raw),hashlib.sha256(raw).digest(),wire))
            source.extend(keys[i] for i in ids); raw_parts.append(raw)
        n=len(source)
        with patch.object(base.View,'verify',side_effect=AssertionError('shared verifier')), \
             patch.object(base.View,'record_at',side_effect=AssertionError('shared lookup')), \
             patch.object(base,'id_at',side_effect=AssertionError('shared bit extraction')):
            report=o.compare_records(o.OccurrenceScan(iter(blocks),n,n),iter(source))
        self.assertEqual(report['explicit_occurrences'],n)
        self.assertEqual(report['source_occurrences_compared'],n)
        self.assertEqual(report['logical_id_bits'],5003*(1+1+5+9))
        self.assertEqual(report['record_sha256'],hashlib.sha256(b''.join(raw_parts)).hexdigest())
        for bad in (source[:-1],source+[source[-1]],source[:5003]+source[5004:5005]+source[5004:]):
            scan=o.OccurrenceScan(blocks,n,n)
            with self.assertRaises(ValueError):o.compare_records(scan,bad)
        scan=o.OccurrenceScan(blocks,n,n,version=4)
        with self.assertRaises(ValueError):list(scan)
        self.assertIsNone(scan.report)

    def test_singleton_requires_every_slot(self):
        raw,ids,keys=fixture(100000,1,'cycle'); wire,_=h.candidates(raw,(65536,))[0]
        block=(56,len(ids),len(raw),hashlib.sha256(raw).digest(),wire)
        report=o.compare_records(o.OccurrenceScan([block],len(ids),len(ids)),(keys[i] for i in ids))
        self.assertEqual(report['logical_id_bits'],100000)
        self.assertEqual(report['packed_id_bytes'],12500)
        self.assertEqual(report['pages'],2)
        # A purported count-only representation, with no second ID page,
        # is rejected even though all note values are identical.
        v=h.View(wire,len(raw)); bad=wire[:v.header_size+v.dictionary_size+len(v.directory)+v.offset(1)]
        for corrupt in ((56,len(ids),len(raw),block[3],bad),(56,len(ids),len(raw),bytes(32),wire),(53,*block[1:]),(56,len(ids)-1,*block[2:])):
            scan=o.OccurrenceScan([corrupt],len(ids),len(ids))
            with self.assertRaises(ValueError):list(scan)
            self.assertIsNone(scan.report)

    def test_count_only_reframed(self):
        raw,ids,keys=fixture(513,1,'cycle'); wire,_=h.candidates(raw,(1024,))[0]
        v=h.View(wire,len(raw)); fields,_=v.read_header(wire)
        _,_,mode,k,rows,stride,dr,dn,sn=fields
        # All outer lengths are coherent, but a single raw ID byte cannot
        # stand for 513 occurrences. The generic inverse must reject it.
        head=h.MAGIC+bytes((mode,h.STRIDES.index(stride)))+b''.join(d.varint(i) for i in (k,rows,dr,dn,2))
        bad=head+wire[v.header_size:v.header_size+dn]+b'\0\0'
        self.assertEqual(h.View(bad,len(raw)).rows,513)
        scan=o.OccurrenceScan([(56,513,len(raw),hashlib.sha256(raw).digest(),bad)],513,513)
        with self.assertRaises(ValueError):list(scan)
        self.assertIsNone(scan.report)

    def test_empty_and_unconsumed(self):
        self.assertEqual(o.OccurrenceScan([],0,0).finish()['explicit_occurrences'],0)
        raw,ids,keys=fixture(3,3,'cycle'); wire,_=h.candidates(raw,(256,))[0]
        block=(56,3,len(raw),hashlib.sha256(raw).digest(),wire)
        scan=o.OccurrenceScan([block],3,3)
        self.assertIsNone(scan.report)
        with self.assertRaises(ValueError):scan.finish()
        self.assertIsNone(scan.report)
        with self.assertRaises(ValueError):o.OccurrenceScan([],3,2)

if __name__=='__main__':unittest.main()
