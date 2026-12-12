"""Verify a GHXO v3/v4/v5 research archive and report physical/logical accounting."""
import argparse
import json
import ghx
import explicit_ordinal_research as explicit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("--max-notes", type=int, default=ghx.DEFAULT_LIMIT)
    parser.add_argument("--expected-record-sha256",
                        help="trusted ordered-record SHA-256 from the original source")
    args = parser.parse_args()
    with explicit.View(args.archive, args.max_notes) as view:
        report = view.audit(args.expected_record_sha256)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
