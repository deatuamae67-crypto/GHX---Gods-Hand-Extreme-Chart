"""Measure four sequential model/layout combinations against complete GHX absolute files."""
import argparse
import json
from pathlib import Path
import tempfile
import time

import ghx
import chord_stream_research as lab
from ordinal_file_identity import signature_path


def compare(source):
    started = time.monotonic()
    signature = signature_path(source)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / 'absolute.ghx'
        count = ghx.pack(source, base, 'absolute', block_size=ghx.MAX_BLOCK,
                         indexed=False, compressed_manifest=True, reuse_identical_blocks=False)
        if count != ghx.verify(base, source):
            raise ValueError('GHX verification failed')
        result = dict(source=Path(source).name, notes=count, absolute=base.stat().st_size)
        timings = {'absolute': round(time.monotonic() - started, 3)}
        expected = None
        for chords in (False, True):
            for mixed in (False, True):
                started = time.monotonic()
                name = ('chords' if chords else 'rows') + ('_mix' if mixed else '_order0')
                archive = Path(tmp) / (name + '.ghcm')
                report = lab.pack(source, archive, chords=chords, mixed=mixed)
                if expected is None:
                    expected = report['record_sha256']
                if (report['notes'] != count or report['record_sha256'] != expected
                        or signature != signature_path(source)):
                    raise ValueError('inconsistent benchmark inputs')
                timings[name] = round(time.monotonic() - started, 3)
                result[name] = archive.stat().st_size
                if chords:
                    result['timestamps'] = report['timestamps']
        result['pack_and_verify_seconds'] = timings
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources', type=Path, nargs='+')
    for path in parser.parse_args().sources:
        print(json.dumps(compare(path), sort_keys=True), flush=True)
