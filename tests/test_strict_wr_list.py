"""List checks stay distinct from physical validity and compression experiments."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import ghx
import ghx_paged as paged
import strict_storage_research as storage
import wr_list as wr


def form(n=3):
    return dict(chart_name='Trial', creator_username='Tester', total_individual_notes=n,
                engine_name='Test engine', engine_version='1', chart_download_url='https://example.test/a.ghxs',
                gameplay_recording_url='https://example.test/video', counter_visible_throughout=True)


class Submission(unittest.TestCase):
    def test_links_at_the_exact_threshold_and_above(self):
        for count in (1, 100_000_000, 100_000_001):
            doc = form(count)
            wr.check_submission(doc, count, 'a'*64)
            del doc['chart_download_url']
            with self.assertRaisesRegex(ValueError, '3.1' if count > wr.LARGE else 'URL'):
                wr.check_submission(doc, count, 'a'*64)

    def test_every_field_is_required(self):
        for field in form():
            with self.subTest(field=field), self.assertRaises(ValueError):
                wr.check_submission({k: v for k, v in form().items() if k != field}, 3, 'a'*64)

    def test_bad_evidence(self):
        for change in (dict(total_individual_notes=True), dict(total_individual_notes='3'),
                       dict(total_individual_notes=4), dict(counter_visible_throughout=False),
                       dict(counter_visible_throughout=1), dict(engine_version='  '),
                       dict(chart_sha256='0'*64), dict(gameplay_recording_url='file:///movie'),
                       dict(chart_download_url='https://example.test/a.BIN%2EZst?download=1'),
                       dict(chart_download_url='https://example.test/track.iuTK#fragment'),
                       dict(chart_download_url='https://'), dict(chart_download_url='https://bad url/a')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                wr.check_submission(form() | change, 3, 'a'*64)

    def test_extensions_do_not_prohibit_generic_bin(self):
        for name in ('example.bin', 'a.thr', 'a.kremk', 'a.json', 'a.ghxo.zst'):
            wr.check_path(name)
        for name in ('example.BIN.zSt', 'a.IUTK', 'a.iutk#1'):
            with self.assertRaises(ValueError):
                wr.check_path(name)


class WrChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / 'file.json'
        self.out = self.root / 'out.ghxs'
        self.song = dict(song='Patterns in a song title', bpm=120, events=[[0, [['InitState', '', '']]]],
                         notes=[dict(mustHitSection=True, sectionNotes=[[0, 0, 0], [0, 0, 0], [60, 3, 10]])])
        self.save()

    def save(self):
        self.src.write_text(json.dumps({'song': self.song}, ensure_ascii=False), encoding='utf-8')

    def test_data_only_does_not_claim_acceptance(self):
        report = wr.review_json(self.src)
        self.assertEqual(report['total_individual_notes'], 3)
        self.assertEqual(report['events_checked'], 1)
        self.assertFalse(report['submission_fields_checked'])
        self.assertFalse(report['rule_3_1_over_100m'])
        self.assertEqual(report['staff_decision'], 'pending')
        self.assertEqual(report['chart_sha256'], hashlib.sha256(self.src.read_bytes()).hexdigest())
        with self.assertRaisesRegex(ValueError, 'budget'):
            wr.review_json(self.src, 2)

    def test_download_is_a_distinct_exact_copy(self):
        path = self.root/'download.json'
        path.write_bytes(self.src.read_bytes())
        proof = wr.review_json(self.src, downloaded_chart=path)
        self.assertTrue(proof['downloaded_copy_matches'])
        self.assertEqual(proof['downloaded_sha256'], proof['chart_sha256'])
        self.assertEqual(proof['staff_decision'], 'pending')
        with self.assertRaisesRegex(ValueError, 'separate'):
            wr.review_json(self.src, downloaded_chart=self.src)
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            wr.review_json(self.src, downloaded_chart=path)
        with self.assertRaisesRegex(ValueError, 'IUTK'):
            wr.review_json(self.src, downloaded_chart=self.root/'copy.IUTK')
        with self.assertRaisesRegex(ValueError, 'forbidden'):
            wr.check_path('a#b/download.BIN.ZST')

    def test_extra_event_structures(self):
        for bad in ([{'events': [['Add Combo', '77']]}], [{'name': 'Set Property', 'values': ['combo', '9']}],
                    [{'events': [], 'name': 'NM'}]):
            with self.assertRaisesRegex(ValueError, 'forbidden event'):
                wr.check_events(bad)
        self.assertEqual(wr.check_events([{'events': [['InitState', '', '']]}]), 1)
        with self.assertRaisesRegex(ValueError, 'invalid event rows'):
            wr.chart_events({'notes': [{'sectionNotes': None}]})

    def test_non_note_payloads_forbidden(self):
        for notes in ([], [[0, 0, 0, 'NM']], [[0, 0, 0, {'count': 2}]], [[0, 0, 0, '', 50]],
                      [[0, -1, 0]], [[0, -1, 'Change Note Multiplier', '2']], [[0, 0, -10]]):
            self.song['notes'][0]['sectionNotes'] = notes
            self.save()
            with self.subTest(notes=notes), self.assertRaises(ValueError):
                wr.review_json(self.src)

    def test_disguised_iutk(self):
        self.src.write_bytes(b'FNC1\x03')
        with self.assertRaisesRegex(ValueError, 'IUTK'):
            wr.review_json(self.src)

    def test_events_in_song_root_sections_and_sidecars(self):
        for name in ('nM', 'CS', 'set-combo', 'Change Note Multiplier', 'Add Combo', 'Loop The Song',
                     'AddToCombo', 'Repeat Notes', 'GeneratePattern', 'Change Combo'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                wr.check_events([[0, [[name, '1', '']]]])
        for bad in ([{'e': 'Set Property', 'v': {'property': 'game.combo'}}],
                    [{'name': 'SET_PROPERTY', 'value1': 'songHits'}], [[0, 'Set Property', 'combo', '9999']],
                    [[0, [['InitState', '', ''], ['Add Combo', 1, '']]]]):
            for doc in ({'events': bad}, {'song': {'events': bad}}, {'song': {'notes': [{'events': bad}]}}):
                with self.assertRaises(ValueError):
                    wr.chart_events(doc)
        self.assertEqual(wr.check_events([[0, [['Set Property', 'camHUD.alpha', '0']]]]), 1)
        self.assertEqual(wr.check_events([{'e': 'InitState'}]), 1)
        for field in ('patterns', 'Note-Multiplier', 'patternCount', 'repeatNotes', 'CS'):
            with self.assertRaises(ValueError):
                wr.chart_events({'song': {'notes': [{field: 888}]}})
        extra = self.root / 'Events.JSON'
        extra.write_text('{"song":{"notes":[{"sectionNotes":[[1,-1,"add combo","99"]]}]}}')
        with self.assertRaises(ValueError):
            wr.review_json(self.src)
        extra.write_text('{"events":[[1,[["InitState","",""]]]]}')
        self.assertEqual(wr.review_json(self.src)['events_checked'], 2)

    def test_cross_check_artifact_and_submission(self):
        report = storage.build(self.src, self.out, wr_list=True, maximum=True)
        proof = report['wr_list']
        self.assertEqual(proof['chart_sha256'], hashlib.sha256(self.out.read_bytes()).hexdigest())
        self.assertEqual(report['occurrence_conformance']['explicit_occurrences'], 3)
        self.assertGreaterEqual(report['logical_id_bits'], 3)
        path = self.root/'submission.json'
        path.write_text(json.dumps(form() | dict(chart_sha256=proof['chart_sha256'])))
        cmd = [sys.executable, Path(wr.__file__).with_name('audit_explicit_ordinal.py'), self.out,
               '--submission', path, '--source-chart', self.src, '--source-note-bytes']
        download = self.root/'copy.ghxs'
        download.write_bytes(self.out.read_bytes())
        cmd += ['--downloaded-chart', download]
        actual = json.loads(subprocess.check_output(cmd))['wr_list']
        self.assertTrue(actual['downloaded_copy_matches'])
        download.write_bytes(download.read_bytes()[:-1])
        failure = subprocess.run(cmd, capture_output=True)
        self.assertNotEqual(failure.returncode, 0)
        self.assertIn(b'downloaded chart SHA-256 mismatch', failure.stderr)
        download.write_bytes(self.out.read_bytes())
        self.assertTrue(actual['submission_fields_checked'])
        self.assertEqual(actual['staff_decision'], 'pending')
        self.assertEqual(proof['record_sha256'], actual['record_sha256'])
        self.song['notes'][0]['sectionNotes'].pop(1)
        self.save()
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)

    def test_invalid_input_never_installed(self):
        self.song['events'] = [[0, [['Set Property', 'combo', '99']]]]
        self.save()
        with self.assertRaisesRegex(ValueError, 'forbidden event'):
            storage.build(self.src, self.out, wr_list=True)
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.root.iterdir()), [self.src])
        # Ordinary research can still preserve this file losslessly.
        storage.build(self.src, self.out)
        self.assertTrue(self.out.is_file())

    def test_ghx_requires_source(self):
        temp = self.root/'base.ghx'
        paged.pack(self.src, temp, 'fast', 1 << 19, 16, False, 3, compact_blocks=True, raw_notes=True)
        with self.assertRaisesRegex(ValueError, 'source-chart'):
            storage.build(temp, self.out, wr_list=True)
        self.assertFalse(self.out.exists())
        d = storage.build(temp, self.out, wr_list=True, source_chart=self.src)
        self.assertEqual(d['wr_list']['total_individual_notes'], 3)

    def test_output_events_checked_before_publication(self):
        folder = self.root/'output'
        folder.mkdir()
        (folder/'events.json').write_text('{"events":[[1,[["AddCombo",200,""]]]]}')
        with self.assertRaisesRegex(ValueError, 'forbidden event'):
            storage.build(self.src, folder/self.out.name, wr_list=True)
        self.assertFalse((folder/self.out.name).exists())


if __name__ == '__main__':
    unittest.main()
