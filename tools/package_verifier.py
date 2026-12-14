"""Build an inspectable Python zip application for offline WR data checks."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
PROGRAM = b'''"""Check individual notes from a strict archive or an original Psych JSON file."""
import runpy
import sys

commands = {'audit': 'audit_explicit_ordinal', 'json': 'wr_list'}
storage = ('build', 'pack', 'optimize', 'unpack')
if sys.argv[1:2] in ([], ['-h'], ['--help']):
    print(__doc__)
    print('  python ghx-audit.pyz audit ARCHIVE [--source-chart ORIGINAL --wr-list] [--help]')
    print('  python ghx-audit.pyz json ORIGINAL [--submission FORM] [--help]')
    print('  python ghx-audit.pyz build ORIGINAL OUTPUT.ghxs --wr-list [--fast | --maximum]')
    print('  python ghx-audit.pyz unpack ARCHIVE.ghxs OUTPUT.ghxo')
    print('  python ghx-audit.pyz pack|optimize INPUT.ghxo OUTPUT.ghxs [--help]')
    sys.exit(0)
command = sys.argv.pop(1)
if command in storage:
    sys.argv.insert(1, command)
    module = 'strict_storage_research'
elif command in commands:
    sys.argv[0] += ' ' + command
    module = commands[command]
else:
    sys.exit('Unknown command. Use --help for examples.')
try:
    runpy.run_module(module, run_name='__main__')
except (ImportError, RuntimeError, ValueError, OSError, OverflowError) as error:
    sys.exit(str(error))
'''


def sources():
    """Follow local imports including the ones guarded by optional features."""
    files = {'__main__.py': PROGRAM}
    pending = ['audit_explicit_ordinal', 'wr_list', 'strict_storage_research']
    while pending:
        module = pending.pop()
        if not module or not module.isidentifier():
            continue
        name = module+'.py'
        path = ROOT/name
        if name in files or not path.is_file():
            continue
        if path.is_symlink():
            raise ValueError('expected a local source file for '+module)
        files[name] = path.read_bytes()
        for node in ast.walk(ast.parse(files[name], filename=name)):
            if isinstance(node, ast.Import):
                pending.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                pending.append(node.module)
    for name in ('requirements-codecs.txt', 'docs/WR_LIST.md', 'docs/STRICT_STORAGE.md',
                 'docs/EXPLICIT_ORDINAL.md', 'docs/wr-submission.example.json'):
        files[name] = (ROOT/name).read_bytes()
    manifest = ''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n'
                       for name, data in sorted(files.items()))
    files['SHA256SUMS'] = manifest.encode('utf-8')
    return files


def package(destination):
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ValueError('destination already exists')
    files = sources()
    with tempfile.TemporaryDirectory(prefix='.ghx-verifier-', dir=destination.parent) as tmp:
        staged = Path(tmp)/'ghx-audit.pyz'
        with zipfile.ZipFile(staged, 'x') as out:
            for name, data in sorted(files.items()):
                entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                out.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        with zipfile.ZipFile(staged) as check:
            if check.namelist() != sorted(files) or any(check.read(k) != v for k, v in files.items()):
                raise ValueError('packaged sources differ')
        result = dict(files=len(files), bytes=staged.stat().st_size,
                      sha256=hashlib.sha256(staged.read_bytes()).hexdigest())
        os.link(staged, destination)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path, help='new output file, usually ghx-audit.pyz')
    args = parser.parse_args()
    try:
        print(json.dumps(package(args.destination), sort_keys=True))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
