"""Compare full structural validation in Python and native C++ on one archive."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess
import time

import validate_ghx


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path)
    parser.add_argument("archive",type=Path)
    parser.add_argument("--max-notes",type=int,default=10_000_000)
    parser.add_argument("--repeats",type=int,default=3)
    args=parser.parse_args()
    if not 1<=args.repeats<=20:
        parser.error("repeats must be 1..20")
    native, reference=[],[]
    count=None
    for _ in range(args.repeats):
        start=time.perf_counter()
        python=validate_ghx.validate(args.archive,args.max_notes)["actual_notes"]
        reference.append(time.perf_counter()-start)
        start=time.perf_counter()
        output=subprocess.check_output([str(args.binary.resolve()),"validate",str(args.archive),
                                        "--max-notes",str(args.max_notes)])
        native.append(time.perf_counter()-start)
        cpp=json.loads(output)["actual_notes"]
        if cpp!=python or (count is not None and count!=cpp):
            raise RuntimeError("native/reference note count mismatch")
        count=cpp
    a,b=statistics.median(reference),statistics.median(native)
    print(json.dumps({"notes":count,"archive_bytes":args.archive.stat().st_size,
                      "python_seconds":a,"native_seconds_including_process_start":b,
                      "speedup":a/b,"repeats":args.repeats,"counts_equal":True}))


if __name__=="__main__":
    main()
