"""Cross-check packed native ordinal snapshots against independent Python sources."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile

import ghx
import ghx_paged as paged
import explicit_ordinal_research as explicit


def check(ok, message):
    if not ok:
        raise ValueError(message)


def run(binary):
    queries = archives = 0
    rng = random.Random(147)
    # Exercise fixed-size frames down to one ID each. The 4,097-key
    # windows force irregular frame splits at the 4,096-key boundary.
    for version, count, keys, align in ((3, 1041, 257, 0), (4, 2781, 513, 0),
                                         (5, 66001, 3, 0), (6, 12311, 4096, 4096),
                                         (6, 8097, 37, 39), (6, 4099, 2, 1),
                                         (6, 12501, 8192, 4097)):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, base, dest = root/'chart.json', root/'chart.ghx', root/'archive.ghxo'
            records = [(int(i >= count//2), b'[%d,0,0]' % (i % keys)) for i in range(count)]
            groups = [b','.join(n for s, n in records if s == j) for j in (0, 1)]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+groups[0]+b']},{"sectionNotes":['+
                            groups[1]+b']}]}}')
            paged.pack(src, base, 'fast', 1 << 20, 16, False, count, False, True)
            settings = (dict(merge_source_blocks=True, align_rows=align, packing='front-literal')
                        if align else {})
            explicit.build(base, dest, 4096, 256, count, version=version, **settings)
            original = hashlib.sha256(dest.read_bytes()).digest()

            def query(ids, auth, cap, expect_fast):
                nonlocal queries
                reference = b''.join(ghx.RECORD.pack(s, len(note))+note
                                     for s, note in (records[i] for i in ids))
                proc = subprocess.run([binary, dest, str(count), str(auth), str(cap)],
                                      input=' '.join(map(str, ids)).encode(), capture_output=True,
                                      timeout=180, check=True)
                check(proc.stdout == reference, 'native ordinal digest')
                lookup, table = proc.stderr.decode().splitlines()
                used = int(lookup.split()[1])
                size, fast, slow = map(int, table.split()[1:])
                check(size <= auth and used <= cap and bool(used) == expect_fast, 'lookup budget')
                if expect_fast:
                    check(size == fast == slow == 0, 'unnecessary cold frame proofs or replay')
                else:
                    check(bool(fast) == bool(auth) and bool(slow) != bool(auth), 'fallback verification')
                queries += len(ids)
                return used

            edge = [0, count-1, count//2, 1, 255, 256, count//2-1]
            edge.extend(i for i in (4095, 4096, 65535, 65536) if i < count)
            if align == 1:
                # The public locator also cross-checks each tested anchor.
                full = edge + [rng.randrange(count) for _ in range(250)]
            else:
                full = list(range(count))
                rng.shuffle(full)
            used = query(full, 4 << 20, 8 << 20, True)
            query(edge, 0, used, True)
            query(edge, 4 << 20, used-1, False)
            query(edge, 0, 0, False)
            proc = subprocess.run([binary, dest, str(count), '0', str(used)],
                                  input=str(count).encode(), capture_output=True, timeout=60)
            check(proc.returncode == 1 and not proc.stdout, 'out of range ordinal')
            check(hashlib.sha256(dest.read_bytes()).digest() == original, 'source changed')
            archives += 1
    # Three variable-length records in a single frame. Force the exact
    # last representable 16-bit sentinel, then exceed it by one byte.
    # Also exercise a canonical record too large for the 64 KiB SHA buffer.
    for sections in (1, 2):
        budgets = []
        for extent in (65535, 65536, 65588):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                src, base, dest = (root/name for name in ('input.json', 'base.ghx', 'test.ghxo'))
                notes = [b'[0,0,0]', b'[1,1,0]', b'[2,2,0,""]']
                padding = extent - 2*4 - (4 if sections == 1 else 12) - sum(map(len, notes))
                notes[-1] = notes[-1][:-2]+b'z'*padding+b'"]'
                records = [(int(sections == 2 and i > 0), note) for i, note in enumerate(notes)]
                groups = [b'{"sectionNotes":['+b','.join(n for s, n in records if s == j)+b']}'
                          for j in range(sections)]
                src.write_bytes(b'{"song":{"notes":['+b','.join(groups)+b']}}')
                paged.pack(src, base, 'fast', 1 << 20, 16, False, 3, False, True)
                explicit.build(base, dest, 4096, 256, 3, version=6, merge_source_blocks=True,
                               align_rows=3, packing='columns-literal')
                ids = [2, 0, 1, 2]
                reference = b''.join(ghx.RECORD.pack(s, len(note))+note
                                     for s, note in (records[i] for i in ids))
                proc = subprocess.run([binary, dest, '3', '1048576', '1048576'], input=b'2 0 1 2',
                                      capture_output=True, timeout=180, check=True)
                check(proc.stdout == reference, 'large dictionary ID lookup')
                lookup, table = proc.stderr.decode().splitlines()
                check(table == 'AUTH 0 0 0', 'unnecessary frame proofs')
                budgets.append(int(lookup.split()[1]))
                queries += len(ids)
                archives += 1
        check(budgets[1]-budgets[0] == 9 and budgets[2]-budgets[1] == 52, 'dictionary offset threshold')
    print(json.dumps(dict(archives=archives, ordinals=queries, verified=True)))


if __name__ == '__main__':
    run(Path(sys.argv[1]).resolve())
