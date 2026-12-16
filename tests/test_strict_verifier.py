"""Reproduce the verifier outside a checkout, with no repository import path."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile

import strict_storage_research as storage


class VerifierPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.tool = cls.folder/'review copy.pyz'
        cls.builder = Path(storage.__file__).resolve().parent/'tools/package_verifier.py'
        cls.command = [sys.executable, '-I', cls.builder]
        cls.report = json.loads(subprocess.check_output([*cls.command, cls.tool], cwd=cls.folder, timeout=60))

    def test_reproducible_sources_and_exclusive_output(self):
        second = self.folder/'second.pyz'
        self.assertEqual(self.report, json.loads(subprocess.check_output(
            [*self.command, second], cwd=self.folder, timeout=60)))
        self.assertEqual(self.tool.read_bytes(), second.read_bytes())
        self.assertEqual(hashlib.sha256(self.tool.read_bytes()).hexdigest(), self.report['sha256'])
        occupied = subprocess.run([*self.command, second], cwd=self.folder, capture_output=True, timeout=60)
        self.assertNotEqual(occupied.returncode, 0)
        self.assertEqual(self.tool.read_bytes(), second.read_bytes())
        with zipfile.ZipFile(self.tool) as src:
            self.assertEqual(len(src.namelist()), self.report['files'])
            manifest = src.read('SHA256SUMS').decode('utf-8').splitlines()
            self.assertEqual(len(manifest)+1, self.report['files'])
            for line in manifest:
                expected, name = line.split('  ', 1)
                self.assertEqual(expected, hashlib.sha256(src.read(name)).hexdigest())
                if name != '__main__.py':
                    self.assertEqual(src.read(name), (self.builder.parents[1]/name).read_bytes())

    def test_portable_strict_encoder_and_byte_exact_round_trip(self):
        src, result, raw = (self.folder/name for name in ('song.json', 'song.ghxs', 'song.ghxo'))
        src.write_bytes(b'{"song":{"notes":[{"sectionNotes":[[1.20,0,0],[1.20,0,0],[3,4,0]]}]}}')
        cmd = [sys.executable, '-I', self.tool]

        def run(*args):
            return json.loads(subprocess.check_output([*cmd, *args], cwd=self.folder, timeout=60))

        first = run('build', src, result, '--fast', '--wr-list')
        self.assertEqual(first['wr_list']['total_individual_notes'], 3)
        info = run('unpack', result, raw)
        self.assertEqual(info['record_sha256'], first['record_sha256'])
        admitted = run('audit', result, '--source-chart', src, '--source-note-bytes',
                       '--max-archive-bytes', '1048576')
        self.assertEqual(admitted['record_sha256'], first['record_sha256'])
        for archive, budget in ((result, '189'), (result, '0'), (result, str(1 << 64)),
                                (raw, '1048576')):
            refused = subprocess.run([*cmd, 'audit', archive, '--max-archive-bytes', budget],
                                     cwd=self.folder, capture_output=True, timeout=60)
            self.assertNotEqual(refused.returncode, 0)
        for action in ('pack', 'optimize'):
            target = self.folder/(action+'.ghxs')
            opts = ['--maximum'] if action == 'optimize' else []
            report = run(action, raw, target, *opts)
            self.assertEqual(first['record_sha256'], report['record_sha256'])
            check = run('audit', target, '--source-chart', src, '--source-note-bytes', '--wr-list')
            self.assertEqual(check['occurrence_conformance']['source_occurrences_compared'], 3)
        bad = subprocess.run([*cmd, 'build', src, result, '--fast'], cwd=self.folder,
                             capture_output=True, timeout=60)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn(b'destination exists', bad.stderr)

    def test_zip_member_audit_without_member_extraction(self):
        src = self.folder/'zip-source.json'
        stored = self.folder/'zip-source.ghxs'
        restored = self.folder/'zip-source.ghxo'
        zstd = self.folder/'zip-source.ghxo.zst'
        src.write_bytes(b'{"song":{"notes":[{"sectionNotes":[[1.20,0,0],[1.20,0,0],[3,4,0]]}]}}')
        original = storage.build(src, stored, maximum=True)
        storage.unpack(stored, restored)
        storage.pack(restored, zstd, ghxs=False)
        command = [sys.executable, '-I', self.tool, 'audit']
        for mode, payload in ((zipfile.ZIP_STORED, stored), (zipfile.ZIP_DEFLATED, zstd)):
            with self.subTest(mode=mode):
                bundle = self.folder/('member-%d.zip' % mode)
                member = 'nested/' + payload.name
                with zipfile.ZipFile(bundle, 'w', compression=mode) as out:
                    out.write(payload, member)
                args = [*command, bundle, '--zip-member', member,
                        '--source-chart', src, '--source-note-bytes']
                report = json.loads(subprocess.check_output(args, cwd=self.folder, timeout=60))
                self.assertEqual(report['record_sha256'], original['record_sha256'])
                self.assertEqual(report['occurrence_conformance']['source_occurrences_compared'], 3)
                self.assertEqual(report['zip_member'], member)
                self.assertFalse((self.folder/'nested').exists())
                for extra in (['--max-member-bytes', '1'], ['--wr-list'],
                              ['--max-archive-bytes', '189']):
                    refused = subprocess.run([*args, *extra], cwd=self.folder, capture_output=True, timeout=60)
                    self.assertNotEqual(refused.returncode, 0)
                bad = subprocess.run([*command, bundle, '--zip-member', 'missing.ghxs'],
                                     cwd=self.folder, capture_output=True, timeout=60)
                self.assertNotEqual(bad.returncode, 0)
        duplicate = self.folder/'duplicate.zip'
        with zipfile.ZipFile(duplicate, 'w') as out, warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            out.write(stored, 'same.ghxs')
            out.write(stored, 'same.ghxs')
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
            with storage.open_zip_view(duplicate, 'same.ghxs'):
                pass

    def test_offline_review_and_export(self):
        source, archive, dst = (self.folder/name for name in ('input.json', 'test.ghxs', 'inspect.json'))
        source.write_bytes(b'{"song":{"notes":[{"sectionNotes":[[1.20,0,0],[1.20,0,0],[3,4,0]]}]}}')
        storage.build(source, archive, maximum=True, wr_list=True)
        cmd = [sys.executable, '-I', self.tool]
        check = [*cmd, 'audit', archive, '--source-chart', source, '--source-note-bytes', '--wr-list']
        proof = json.loads(subprocess.check_output([*cmd, 'json', source], cwd=self.folder, timeout=60))
        result = json.loads(subprocess.check_output([*check, '--export-json', dst], cwd=self.folder, timeout=60))
        self.assertEqual(result['json_export']['verified_note_arrays'], 3)
        self.assertEqual(result['wr_list']['record_sha256'], proof['record_sha256'])
        self.assertEqual(result['wr_list']['staff_decision'], 'pending')
        self.assertEqual(dst.read_bytes(), source.read_bytes()+b'\n')
        source.write_bytes(source.read_bytes().replace(b'1.20', b'1.2'))
        bad = subprocess.run(check, cwd=self.folder, timeout=60, capture_output=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn(b'source occurrence mismatch', bad.stderr)


if __name__ == '__main__':
    unittest.main()
