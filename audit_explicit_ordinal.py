"""Verify GHXO v3/v4/v5/v6, optionally comparing every occurrence to source JSON."""
import argparse
import json
import ghx
import explicit_ordinal_research as explicit
import explicit_occurrence_conformance as occurrence
import ordinal_index_research as old


def check_occurrences(view, source_chart=None, max_notes=ghx.DEFAULT_LIMIT):
    """Use a separate sequential bit reader, not the ordinal lookup path."""
    view._stable()
    scan = occurrence.OccurrenceScan(
        (view.reader.block_payload(i) for i in range(view.blocks)),
        view.total, max_notes, version=view.version)
    if source_chart is None:
        for _ in scan:
            pass
        result = scan.finish()
        result['source_match'] = None
    else:
        count = 0
        sentinel = object()

        def emit(section, note):
            nonlocal count
            occurrence.require(count < max_notes, 'source note budget')
            expected = (section, ghx.encode_json(note).encode('utf-8'))
            occurrence.require(next(scan, sentinel) == expected,
                               'source occurrence mismatch at ordinal ' + str(count))
            count += 1

        # No expanded note file or expanded chart note list is required.
        with open(source_chart, encoding='utf-8') as src:
            before = old.signature_fd(src.fileno())
            occurrence.require(before == old.signature_path(source_chart), 'source chart changed')
            root = ghx.parse_chart(src, emit)
            result = scan.finish()
            occurrence.require(count == result['explicit_occurrences'], 'source count mismatch')
            occurrence.require(ghx.encode_json(root) == ghx.encode_json(view.reader.root_chart),
                               'source chart metadata mismatch')
            occurrence.require(before == old.signature_fd(src.fileno()) == old.signature_path(source_chart),
                               'source chart changed')
        result.update(source_match=True, source_occurrences_compared=count)
    stats = view.audit(result['record_sha256'])
    occurrence.require(result['explicit_occurrences'] == stats['explicit_ids']
                       and result['logical_id_bits'] == stats['logical_id_bits']
                       and result['packed_id_bytes'] == stats['packed_id_bytes']
                       and result['blocks'] == stats['blocks'], 'independent audit mismatch')
    view._stable()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("--max-notes", type=int, default=ghx.DEFAULT_LIMIT)
    parser.add_argument("--expected-record-sha256",
                        help="trusted ordered-record SHA-256 from the original source")
    parser.add_argument("--check-occurrences", action="store_true",
                        help="independently scan every packed ID slot after generic decompression")
    parser.add_argument("--source-chart",
                        help="compare every occurrence and chart metadata to the original Psych JSON")
    args = parser.parse_args()
    with explicit.View(args.archive, args.max_notes) as view:
        report = view.audit(args.expected_record_sha256)
        if args.check_occurrences or args.source_chart is not None:
            report["occurrence_conformance"] = check_occurrences(view,args.source_chart,args.max_notes)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
