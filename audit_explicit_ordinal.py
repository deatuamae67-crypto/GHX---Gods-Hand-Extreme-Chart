"""Verify GHXO v3–v6 or a strict transport and compare occurrences to source JSON."""
import argparse
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path
import tempfile

import ghx
import explicit_ordinal_research as explicit
import explicit_occurrence_conformance as occurrence
import ordinal_index_research as old


DEFAULT_EXPORT_BYTES = 512 << 20


def _scan(view, max_notes):
    view._stable()
    return occurrence.OccurrenceScan(
        (view.reader.block_payload(i) for i in range(view.blocks)),
        view.total, max_notes, version=view.version)


def check_occurrences(view, source_chart=None, max_notes=ghx.DEFAULT_LIMIT, *, raw_notes=False, review=None):
    """Use a separate sequential bit reader, not the ordinal lookup path."""
    occurrence.require(not raw_notes or source_chart is not None, 'raw source notes need a chart')
    scan = _scan(view, max_notes)
    if source_chart is None:
        for _ in scan:
            pass
        result = scan.finish()
        result['source_match'] = None
    else:
        count = 0
        sentinel = object()

        def emit(section, note, original=None):
            nonlocal count
            occurrence.require(count < max_notes, 'source note budget')
            if review is not None:
                review.note(section, note)
            text = original if raw_notes else ghx.encode_json(note)
            expected = (section, text.encode('utf-8'))
            occurrence.require(next(scan, sentinel) == expected,
                               'source occurrence mismatch at ordinal ' + str(count))
            count += 1

        # No expanded note file or expanded chart note list is required.
        with open(source_chart, encoding='utf-8', newline='') as src:
            before = old.signature_fd(src.fileno())
            occurrence.require(before == old.signature_path(source_chart), 'source chart changed')
            root = ghx.parse_chart(src, emit, raw_notes=raw_notes)
            result = scan.finish()
            occurrence.require(count == result['explicit_occurrences'], 'source count mismatch')
            occurrence.require(ghx.encode_json(root) == ghx.encode_json(view.reader.root_chart),
                               'source chart metadata mismatch')
            occurrence.require(before == old.signature_fd(src.fileno()) == old.signature_path(source_chart),
                               'source chart changed')
        result.update(source_match=True, source_occurrences_compared=count)
        if raw_notes:
            result['source_note_bytes'] = True
    stats = view.audit(result['record_sha256'])
    occurrence.require(result['explicit_occurrences'] == stats['explicit_ids']
                       and result['logical_id_bits'] == stats['logical_id_bits']
                       and result['packed_id_bytes'] == stats['packed_id_bytes']
                       and result['blocks'] == stats['blocks'], 'independent audit mismatch')
    view._stable()
    return result


@contextmanager
def stage_json(view, destination, max_notes=ghx.DEFAULT_LIMIT, max_bytes=DEFAULT_EXPORT_BYTES):
    """Publish a verified inspection copy only if all surrounding checks pass."""
    dest = Path(destination)
    require = occurrence.require
    require(not dest.exists() and not dest.is_symlink(), 'JSON destination exists')
    require(type(max_bytes) is int and max_bytes > 0, 'JSON export byte budget')
    # Even before adding metadata and separators, all array bytes must fit.
    stats = view.audit()
    array_bytes = stats['raw_record_bytes'] - ghx.RECORD.size * view.total
    require(0 <= array_bytes <= max_bytes, 'JSON export byte budget')
    scan = _scan(view, max_notes)
    size = 0
    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory(prefix='.ghx-json-', dir=dest.parent) as tmp:
        path = Path(tmp) / 'chart.json'
        with path.open('xb') as out:
            def write(data):
                nonlocal size
                size += len(data)
                require(size <= max_bytes, 'JSON export byte budget')
                out.write(data)
                digest.update(data)

            ghx.write_chart(view.reader.root_chart, scan, lambda s: write(s.encode('utf-8')), write)
            census = scan.finish()
            out.flush()
            os.fsync(out.fileno())
        # Reparse the file. Compare each array, its section and the full
        # metadata, without labeling this derived copy as an original source.
        stamp = old.signature_path(path)
        check = check_occurrences(view, path, max_notes, raw_notes=True)
        require(all(check[k] == v for k, v in census.items()), 'JSON export census mismatch')
        yield dict(bytes=size, sha256=digest.hexdigest(), record_sha256=census['record_sha256'],
                   verified_note_arrays=check['source_occurrences_compared'], metadata_checked=True)
        view._stable()
        require(stamp == old.signature_path(path), 'staged JSON changed')
        os.link(path, dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("--max-notes", type=int, default=ghx.DEFAULT_LIMIT)
    parser.add_argument("--max-archive-bytes", type=int,
                        help="limit restored GHXS or GHXO.ZST archive bytes (default 8 GiB)")
    parser.add_argument("--zip-member", help="exact GHXS or GHXO.ZST entry name inside a ZIP")
    parser.add_argument("--max-member-bytes", type=int,
                        help="limit uncompressed ZIP member bytes before GHX admission (default 8 GiB)")
    parser.add_argument("--expected-record-sha256",
                        help="trusted ordered-record SHA-256 from the original source")
    parser.add_argument("--check-occurrences", action="store_true",
                        help="independently scan every packed ID slot after generic decompression")
    parser.add_argument("--source-chart",
                        help="compare every occurrence and chart metadata to the original Psych JSON")
    parser.add_argument("--source-note-bytes", action="store_true",
                        help="compare the exact UTF-8 arrays retained by direct strict JSON import")
    parser.add_argument("--wr-list", action="store_true", help="check WR list v1.0 using the original JSON")
    parser.add_argument("--submission", help="also check a rule 7 submission JSON (implies --wr-list)")
    parser.add_argument("--events-json", help="additional external gameplay events.json for --wr-list")
    parser.add_argument("--output-dir", help="also check events.json in a pending installation directory")
    parser.add_argument("--downloaded-chart", help="compare a separate local download (implies --wr-list)")
    parser.add_argument("--export-json", metavar="PATH",
                        help="stream verified individual notes to a new Psych JSON inspection copy")
    parser.add_argument("--max-export-bytes", type=int,
                        help="limit the complete JSON output, including metadata (default 512 MiB)")
    args = parser.parse_args()
    if args.max_export_bytes is not None and (not args.export_json or args.max_export_bytes <= 0):
        parser.error("--max-export-bytes requires --export-json and a positive limit")
    if args.export_json is not None:
        if not args.export_json or Path(args.export_json).name.lower() == 'events.json':
            parser.error("choose a chart output path separate from the events.json sidecar")
    args.wr_list = args.wr_list or args.submission is not None or args.downloaded_chart is not None
    if args.zip_member is not None and args.wr_list:
        parser.error("ZIP member audit does not establish a submission file identity; use the transport file itself for --wr-list")
    if args.max_member_bytes is not None and (args.zip_member is None or not 0 < args.max_member_bytes < 1 << 64):
        parser.error("--max-member-bytes requires --zip-member and a positive uint64 budget")
    if args.wr_list and not args.source_chart:
        parser.error("--wr-list requires --source-chart with the original Psych JSON")
    if (args.events_json or args.output_dir) and not args.wr_list:
        parser.error("--events-json and --output-dir require --wr-list")
    review = None
    if args.wr_list:
        import wr_list
        wr_list.check_path(args.archive)
        review = wr_list.Review(args.source_chart)
    if args.wr_list or args.export_json:
        initial = old.signature_path(args.archive)
    if args.source_note_bytes and not args.source_chart:
        parser.error("--source-note-bytes requires --source-chart")
    name = (args.archive if args.zip_member is None else args.zip_member).lower()
    transport = name.endswith(('.ghxs', '.ghxo.zst'))
    if args.zip_member is not None and not transport:
        parser.error("--zip-member requires a GHXS or GHXO.ZST entry")
    if args.max_archive_bytes is not None:
        if not transport or not 189 <= args.max_archive_bytes < 1 << 64:
            parser.error('--max-archive-bytes requires a compressed transport and a valid byte budget (189 to 2**64-1)')
    if transport:
        from strict_storage_research import open_view, open_zip_view, MAX_ARCHIVE_BYTES
        budget = MAX_ARCHIVE_BYTES if args.max_archive_bytes is None else args.max_archive_bytes
        if args.zip_member is None:
            archive = open_view(args.archive, args.max_notes, ghxs=name.endswith('.ghxs'),
                                max_archive_bytes=budget)
        else:
            archive = open_zip_view(args.archive, args.zip_member, args.max_notes,
                                    max_archive_bytes=budget,
                                    max_member_bytes=MAX_ARCHIVE_BYTES if args.max_member_bytes is None else args.max_member_bytes)
    else:
        archive = explicit.View(args.archive, args.max_notes)
    with archive as view, ExitStack() as pending:
        report = view.audit(args.expected_record_sha256)
        if args.zip_member is not None:
            report["zip_member"] = args.zip_member
        if args.check_occurrences or args.source_chart is not None:
            report["occurrence_conformance"] = check_occurrences(
                view, args.source_chart, args.max_notes, raw_notes=args.source_note_bytes, review=review)
        if args.export_json:
            report["json_export"] = pending.enter_context(stage_json(
                view, args.export_json, args.max_notes, args.max_export_bytes or DEFAULT_EXPORT_BYTES))
        if review is not None:
            report["wr_list"] = review.finish(
                view.reader.root_chart, report["occurrence_conformance"], args.archive,
                submission=args.submission, events_json=args.events_json, output_dir=args.output_dir,
                downloaded_chart=args.downloaded_chart)
        if args.wr_list or args.export_json:
            occurrence.require(initial == old.signature_path(args.archive), 'archive changed during audit')
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, OverflowError) as exc:
        raise SystemExit(str(exc)) from exc
