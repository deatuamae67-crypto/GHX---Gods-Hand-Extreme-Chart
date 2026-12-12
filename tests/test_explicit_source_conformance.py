"""Verify original JSON against each explicit occurrence in a complete archive."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx_paged as paged
import explicit_ordinal_research as explicit
import audit_explicit_ordinal as cli
import explicit_id_profile_research as base
import extended_explicit_id_research as codecs


class ExplicitSourceConformance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: codecs.zstd(); codecs.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_original_chart_and_altered_occurrences(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/'original.json'; basefile=root/'base.ghx'
            archive=root/'strict.ghxo'; altered=root/'altered.json'
            # Equal-valued occurrences are independent, including across sections.
            chart={'song':{'song':'conformance','notes':[
                {'sectionNotes':[[0,1,0],[0,1,0],[2,1,0],[0,1,0]]*129},
                {'sectionNotes':[[0,1,0],[0,1,0],[3,2,0]]*91}]}}
            source.write_text(json.dumps(chart),encoding='utf-8')
            n=sum(len(s['sectionNotes']) for s in chart['song']['notes'])
            paged.pack(source,basefile,'fast',8388608,16,False,n,False,True)
            explicit.build(basefile,archive,256,256,n,version=5)
            with explicit.View(archive,n) as view:
                # The normal archive verification has already completed.
                # Independently consume packed slots against the original JSON.
                with patch.object(base.View,'verify',side_effect=AssertionError('shared verify')), \
                     patch.object(base.View,'record_at',side_effect=AssertionError('shared lookup')), \
                     patch.object(base,'id_at',side_effect=AssertionError('shared bit extraction')):
                    result=cli.check_occurrences(view,source,n)
                self.assertEqual(result['source_occurrences_compared'],n)
                self.assertTrue(result['source_match'])
                self.assertEqual(result['record_sha256'],view.record_hash.hex())
                self.assertIsNone(cli.check_occurrences(view,max_notes=n)['source_match'])
                notes=chart['song']['notes'][0]['sectionNotes']
                original=notes.copy()
                for changed in (original[:-1],original+[original[-1]],
                                original[:1]+original[2:3]+original[2:],
                                original[:1]+[original[2],original[1]]+original[3:]):
                    chart['song']['notes'][0]['sectionNotes']=changed
                    altered.write_text(json.dumps(chart),encoding='utf-8')
                    with self.assertRaises(ValueError):cli.check_occurrences(view,altered,n+1)
                chart['song']['notes'][0]['sectionNotes']=original
                chart['song']['song']='changed metadata'
                altered.write_text(json.dumps(chart),encoding='utf-8')
                with self.assertRaises(ValueError):cli.check_occurrences(view,altered,n)


if __name__=='__main__':unittest.main()
