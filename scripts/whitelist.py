#!/usr/bin/env python3
"""The whitelist as stored in R2: whitelist.json in WEB_BUCKET, a JSON list of
player names (["Alex", "Steve"]). The Discord bot and /admin edit it,
`bin/server whitelist` too, and scripts/deploy.sh hands it to the game as
MC_WHITELIST at every start (docs/discord-bot.md#the-whitelist).

  whitelist.py csv            stdin: whitelist.json  -> stdout: "Alex,Steve"
  whitelist.py json <csv>     a comma-separated list -> stdout: whitelist.json
  whitelist.py add <name>     stdin: whitelist.json  -> stdout: with <name>
  whitelist.py remove <name>  stdin: whitelist.json  -> stdout: without <name>
  whitelist.py changes <file> stdin: whitelist.json; <file>: the game's own
                              whitelist.json -> stdout: "add <name>" and
                              "remove <name>" lines (scripts/whitelist-apply.sh)

Every mode refuses (exit 1) a name that isn't a Minecraft name, and a list that
would be empty: the game must never start with an empty enforced whitelist.
Names are kept in the case first given; duplicates (any case) are dropped.
"""

import json
import re
import sys

NAME = re.compile(r"^[A-Za-z0-9_]{1,16}$")


class Invalid(Exception):
    pass


def check(names):
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise Invalid("whitelist.json must be a JSON list of names")
    bad = [n for n in names if not NAME.match(n)]
    if bad:
        raise Invalid(f"not a Minecraft name: {', '.join(map(repr, bad))}")
    seen, unique = set(), []
    for name in names:
        if name.lower() not in seen:
            seen.add(name.lower())
            unique.append(name)
    if not unique:
        raise Invalid("the whitelist is empty")
    return sorted(unique, key=str.lower)


def read(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise Invalid(f"whitelist.json is not JSON: {e}") from None


def main(argv, stdin):
    mode, *rest = argv or [""]
    if mode == "csv" and not rest:
        return ",".join(check(read(stdin)))
    if mode == "json" and len(rest) == 1:
        return json.dumps(check([n.strip() for n in rest[0].split(",") if n.strip()]))
    if mode == "add" and len(rest) == 1:
        return json.dumps(check(read(stdin) + [rest[0]]))
    if mode == "remove" and len(rest) == 1:
        names = check(read(stdin))
        if rest[0].lower() not in {n.lower() for n in names}:
            raise Invalid(f"{rest[0]} is not on the whitelist")
        return json.dumps(check([n for n in names if n.lower() != rest[0].lower()]))
    if mode == "changes" and len(rest) == 1:
        wanted = check(read(stdin))
        try:
            game = [entry["name"] for entry in json.loads(open(rest[0]).read())]
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise Invalid(f"could not read the game's whitelist {rest[0]}: {e}") from None
        have = {n.lower() for n in game}
        want = {n.lower() for n in wanted}
        lines = [f"add {n}" for n in wanted if n.lower() not in have]
        lines += [f"remove {n}" for n in game if n.lower() not in want]
        return "\n".join(lines)
    raise Invalid(__doc__.split("\n\n")[1])


if __name__ == "__main__":
    try:
        print(main(sys.argv[1:], "" if sys.stdin.isatty() else sys.stdin.read()))
    except Invalid as e:
        print(f"whitelist: {e}", file=sys.stderr)
        sys.exit(1)
