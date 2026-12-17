#!/usr/bin/env python3
"""Plans which vault files to delete, so the vault stops growing forever.

    vault_trim.py <source.txt> <vault.txt> <pending.tsv> <new-pending.tsv> <delete.txt>

source.txt and vault.txt are `rclone lsf -R --files-only` listings of the
backup bucket and the vault. pending.tsv is the vault's own record
(trim/pending.tsv in the vault bucket) of when each vault file was first seen
missing from the backups: "<epoch>\\t<path>" per line.

A vault file goes once it has been missing from the backups for GRACE_DAYS
(default 60) in a row, i.e. once restic's retention in the backups dropped it
that long ago. Restic's files never change, and a prune drops a snapshot's
files, the packs only it used and the indexes naming them together, so they
leave the vault together too, GRACE_DAYS later. The vault is then the backups
as they are plus everything they held in the last GRACE_DAYS.

Only data/, index/ and snapshots/ are ever trimmed; config and keys/ never.
A file missing for GRACE_DAYS was copied in before that, so the vault's
30-day bucket lock (shorter than GRACE_DAYS) no longer protects it.

Refuses (exit 2, nothing to delete, the record unchanged) when the backups
look wiped: no config, keys, snapshots or data, or more than MAX_PERCENT
(default 50) of the vault's data/ files would go at once. A wiped or
vandalised backup bucket must never empty the vault. Raise MAX_PERCENT for
one run after a big prune, once `server check --vault` has passed.

Writes the new record and the delete list; prints a one-line summary.
"""

import os
import sys
import time

TRIMMED = ("data/", "index/", "snapshots/")


def read_lines(path):
    with open(path) as file:
        return [line.strip() for line in file if line.strip()]


def read_pending(path):
    pending = {}
    for line in read_lines(path):
        first, _, name = line.partition("\t")
        if name and first.isdigit():
            pending[name] = int(first)
    return pending


def plan(source, vault, pending, now, grace_days=60, max_percent=50):
    """Returns (new_pending, delete) or raises ValueError when it refuses."""
    if grace_days <= 30:
        raise ValueError("VAULT_TRIM_DAYS must be over 30, the vault's bucket lock")
    source = set(source)
    if "config" not in source or not all(
            any(name.startswith(prefix) for name in source) for prefix in ("keys/", "data/", "snapshots/")):
        raise ValueError("the backup bucket has no restic config, keys, data or snapshots; not trimming the vault")
    missing = {name for name in vault if name.startswith(TRIMMED) and name not in source}
    # Keep the first time each file was seen missing; a file back in the
    # backups (or gone from the vault) drops out of the record.
    new_pending = {name: pending.get(name, now) for name in missing}
    delete = sorted(name for name, first in new_pending.items() if now - first >= grace_days * 86400)
    data = sum(1 for name in vault if name.startswith("data/"))
    going = sum(1 for name in delete if name.startswith("data/"))
    if data and going * 100 > max_percent * data:
        raise ValueError(f"{going} of the vault's {data} data files would be deleted (over {max_percent}%); "
                         "not trimming. Check the backups (server check), then rerun with a higher VAULT_TRIM_MAX_PERCENT")
    for name in delete:
        del new_pending[name]
    return new_pending, delete


def main(argv):
    if len(argv) != 6:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 1
    _, source, vault, pending, new_pending_path, delete_path = argv
    try:
        new_pending, delete = plan(read_lines(source), read_lines(vault), read_pending(pending),
                                   int(os.environ.get("NOW") or time.time()),
                                   float(os.environ.get("VAULT_TRIM_DAYS") or 60),
                                   float(os.environ.get("VAULT_TRIM_MAX_PERCENT") or 50))
    except ValueError as error:
        print(f"vault trim: {error}", file=sys.stderr)
        return 2
    with open(new_pending_path, "w") as file:
        file.writelines(f"{first}\t{name}\n" for name, first in sorted(new_pending.items()))
    with open(delete_path, "w") as file:
        file.writelines(f"{name}\n" for name in delete)
    print(f"vault trim: {len(delete)} files to delete, {len(new_pending)} waiting out the grace period")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
