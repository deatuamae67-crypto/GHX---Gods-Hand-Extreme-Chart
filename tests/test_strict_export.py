"""An inspection copy must retain every array and stay separate from origin evidence."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import audit_explicit_ordinal as audit
import ghx
import strict_storage_research as storage


class StrictExport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root/'song.json'
        self.archive = self.root/'song.ghxs'
        self.out = self.root/'inspection.json'
        note = '[1.20e+2, 1,\r\n 0,"ação\\u03a9"]'.encode('utf-8')
        self.notes = [(1, note), (1, note), (3, b'[250,0,9.10000000000001]')]
        self.source.write_bytes(
            b'{"version":2, "song":{"bpm":120.000, "notes":[{},{"extra":true,"sectionNotes":['
            + note + b', ' + note + b']},{"sectionNotes":[]},{"sectionNotes":['
            + self.notes[-1][1] + b'],"mustHitSection":false}],"events":[],"song":"test"}}')
        self.data = storage.build(self.source, self.archive, align_rows=1)
        self.cmd = [sys.executable, audit.__file__, self.archive, '--export-json', self.out]

    def test_exact_arrays_empty_sections_and_raw_container(self):
        raw = self.root/'song.ghxo'
        storage.unpack(self.archive, raw)
        for file in (self.archive, raw):
            dest = self.root/(file.name+'.json')
            cmd = [sys.executable, audit.__file__, file, '--export-json', dest]
            result = json.loads(subprocess.check_output(cmd, timeout=30))
            self.assertNotIn('wr_list', result)
            self.assertNotIn('occurrence_conformance', result)
            proof = result['json_export']
            self.assertEqual(proof['bytes'], dest.stat().st_size)
            self.assertEqual(proof['sha256'], hashlib.sha256(dest.read_bytes()).hexdigest())
            self.assertEqual(proof['record_sha256'], self.data['record_sha256'])
            self.assertEqual(proof['verified_note_arrays'], 3)
            self.assertTrue(proof['metadata_checked'])
            self.assertEqual(ghx.decode_json(dest.read_bytes()), ghx.decode_json(self.source.read_bytes()))
            tuples = []
            with dest.open(encoding='utf-8', newline='') as f:
                ghx.parse_chart(f, lambda s, v, t: tuples.append((s, t.encode())), raw_notes=True)
            self.assertEqual(tuples, self.notes)

    def test_byte_and_note_limits_are_inclusive(self):
        with storage.open_view(self.archive) as view:
            with audit.stage_json(view, self.out, max_notes=3) as proof:
                self.assertFalse(self.out.exists())
            length = proof['bytes']
            self.out.unlink()
            for notes, size in ((3, 0), (3, 1), (3, length-1), (2, length)):
                with self.assertRaisesRegex(ValueError, 'budget'):
                    with audit.stage_json(view, self.out, notes, size):
                        self.fail('accepted invalid budget')
                self.assertFalse(self.out.exists())
            with audit.stage_json(view, self.out, 3, length) as info:
                self.assertEqual(info, proof)
        self.assertEqual(self.out.stat().st_size, length)

    def test_exclusive_publication(self):
        with storage.open_view(self.archive) as view:
            with self.assertRaises(FileExistsError):
                with audit.stage_json(view, self.out):
                    self.out.write_bytes(b'other writer')
            with self.assertRaisesRegex(ValueError, 'destination exists'):
                with audit.stage_json(view, self.out):
                    self.fail('replaced existing destination')
        self.assertEqual(self.out.read_bytes(), b'other writer')
        self.assertEqual(list(self.root.glob('.ghx-json-*')), [])

    def test_reparse_detects_writer_error(self):
        real = ghx.write_chart

        def changed(chart, records, write, write_note):
            real(chart, records, write, lambda note: write_note(note.replace(b'250', b'251')))

        with storage.open_view(self.archive) as view, patch.object(ghx, 'write_chart', changed):
            with self.assertRaisesRegex(ValueError, 'source occurrence mismatch'):
                with audit.stage_json(view, self.out):
                    self.fail('wrong array survived reparse')
        self.assertFalse(self.out.exists())

    def test_wr_checks_apply_before_publication(self):
        def rejected(command, message):
            proc = subprocess.run(command, capture_output=True, timeout=30)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn(message, proc.stderr)
            self.assertFalse(self.out.exists())

        rejected(self.cmd + ['--wr-list'], b'original Psych JSON')
        rejected(self.cmd + ['--max-export-bytes', '0'], b'positive limit')
        rejected(self.cmd[:-1] + [self.root/'Events.JSON'], b'events.json')
        rejected(self.cmd + ['--expected-record-sha256', 'f'*64], b'digest mismatch')
        cmd = self.cmd + ['--source-chart', self.source, '--wr-list', '--source-note-bytes']
        sidecar = self.root/'events.json'
        sidecar.write_bytes(b'{"events":[[1,[["Add Combo",100,""]]]]}')
        rejected(cmd, b'forbidden event')
        self.assertEqual(list(self.root.glob('.ghx-json-*')), [])
        sidecar.unlink()
        self.assertEqual(json.loads(subprocess.check_output(cmd, timeout=30))['wr_list']['staff_decision'],
                         'pending')


if __name__ == '__main__':
    unittest.main()
