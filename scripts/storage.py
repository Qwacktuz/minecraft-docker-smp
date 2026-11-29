#!/usr/bin/env python3
"""Combines `rclone size --json` results into storage.json for the web app.

    storage.py <role>=<bucket>=<size.json> ...

Each size.json is what `rclone size --json` printed for that bucket:
{"count": <objects>, "bytes": <bytes>, ...}. A missing or unreadable file
leaves that bucket out. Prints
{"measured": <epoch>, "buckets": [{"role", "bucket", "bytes", "objects"}, ...]}
in the order given. Exits 1 when no bucket could be read.

`bin/server vault` writes it after every vault copy (it holds the keys to
every bucket), and the admin page shows it (web/src/lib/storage.ts).
"""

import json
import sys
import time


def measure(specs, now):
    buckets = []
    for spec in specs:
        role, bucket, path = spec.split("=", 2)
        try:
            with open(path) as file:
                size = json.load(file)
            buckets.append({"role": role, "bucket": bucket,
                            "bytes": int(size["bytes"]), "objects": int(size["count"])})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return {"measured": now, "buckets": buckets}


def main(argv, out=sys.stdout):
    result = measure(argv[1:], int(time.time()))
    if not result["buckets"]:
        print("storage: no bucket could be measured", file=sys.stderr)
        return 1
    json.dump(result, out)
    out.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
