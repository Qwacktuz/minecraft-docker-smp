#!/usr/bin/env python3
"""Pins every MODRINTH_PROJECTS entry in compose.yml to a Modrinth version ID.

    python3 scripts/pin_mods.py [--write] [--game-version 26.3]

The game version defaults to VERSION in compose.yml. The Fabric loader
(FABRIC_LOADER_VERSION) is pinned too: the newest stable loader for it.

Run it on the laptop (it needs api.modrinth.com). Without --write it prints
the new lines; with --write it rewrites compose.yml. For each active entry it
picks the most stable kind of build that exists for the game version and
loader (fabric, or datapack for `datapack:` entries): the newest release; if
there is none, the newest beta; if there is none, the newest alpha. So a mod
moves back to a release by itself once its author publishes one. Pinned lines
look like

    c2me-fabric:AbCdEf12 # 0.3.5+alpha.1 [alpha]

The bracket says which kind is pinned (none for a release). The script writes
it and only uses it to note a change of kind. A mod with no build at all for
the game version is an error: its line keeps the old pin (which won't load on a
new game version) and the run exits 1, so you decide by hand. Commented-out
entries are left alone. Required dependencies that aren't listed are reported:
itzg pulls them in (MODRINTH_DOWNLOAD_DEPENDENCIES), unpinned, so add them.
Mods that Modrinth marks as client-only (server_side: unsupported) and that no
listed mod requires get a note: they may do nothing on a server. Notes never
fail the run, because that metadata is sometimes wrong; a note "(works on the
server)" on the entry silences it.
"""

import argparse
import json
from pathlib import Path
import re
import sys
import urllib.parse
import urllib.request

API = "https://api.modrinth.com/v2"
FABRIC_META = "https://meta.fabricmc.net/v2/versions/loader"
COMPOSE = Path(__file__).resolve().parents[1] / "compose.yml"
TYPES = ("release", "beta", "alpha")  # most stable first
ENTRY = re.compile(
    r"^(?P<indent>\s*)(?P<prefix>datapack:)?(?P<slug>[a-z0-9_.-]+)"
    r"(?::(?P<version>[A-Za-z0-9.+_-]+))?\s*(?:#\s*(?P<comment>.*))?$")
ALLOWED = re.compile(r"\[(alpha|beta|release)\]")


def get(path, query=None, opener=urllib.request.urlopen):
    base = path if path.startswith("https://") else f"{API}/{path}"
    url = base + ("?" + urllib.parse.urlencode(query) if query else "")
    request = urllib.request.Request(url, headers={"User-Agent": "minecraft-docker-smp pin_mods.py"})
    with opener(request, timeout=30) as response:
        return json.load(response)


def parse(line):
    """(indent, prefix, slug, pinned type or None, note) for an active entry, else None."""
    if not line.strip() or line.lstrip().startswith("#"):
        return None
    match = ENTRY.match(line.rstrip("\n"))
    if not match:
        raise ValueError(f"can't read MODRINTH_PROJECTS line: {line.strip()!r}")
    version, comment = match["version"], match["comment"] or ""
    # The kind pinned now: the [type] a previous run wrote, else a release.
    # None for an entry that isn't pinned yet (a bare slug, or an old-style
    # `slug:beta` / `slug:alpha`, which needs no suffix any more).
    pinned = None
    if version not in (None, *TYPES):
        found = ALLOWED.search(comment)
        pinned = found[1] if found else "release"
    # Drop what a previous run wrote (version and [type]); keep the owner's note.
    note = ALLOWED.sub("", comment)
    if version not in (None, *TYPES):
        note = re.sub(r"^\S+\s*", "", note)  # the human version number
    note = note.strip().strip("()").strip()
    return match["indent"], match["prefix"] or "", match["slug"], pinned, note


def most_stable(versions):
    """The newest release; if there is none, the newest beta; then alpha."""
    for kind in TYPES:
        candidates = [v for v in versions if v["version_type"] == kind]
        if candidates:
            return max(candidates, key=lambda v: v["date_published"])
    return None


def pin(lines, game_version, fetch=get):
    """Returns (new lines, problems, notes, listed project IDs {id: slug},
    required project IDs {id: the first listed slug that requires it})."""
    block, out, problems, notes, listed, needed = False, [], [], [], {}, {}
    for line in lines:
        if re.match(r"^\s*MODRINTH_PROJECTS:\s*\|", line):
            block = True
            out.append(line)
            continue
        if block and line.strip() and not line.startswith(" " * 8):
            block = False
        entry = parse(line) if block else None
        if entry is None:
            out.append(line)
            continue
        indent, prefix, slug, pinned, note = entry
        loader = "datapack" if prefix else "fabric"
        versions = fetch(f"project/{slug}/version", {
            "game_versions": json.dumps([game_version]), "loaders": json.dumps([loader])})
        chosen = most_stable(versions)
        if chosen is None:
            problems.append(f"{slug}: no {loader} version at all (release, beta or alpha) for "
                            f"{game_version}; still on its old pin, which may not load. "
                            "Comment it out, or wait for an update")
            out.append(line)
            continue
        kind = chosen["version_type"]
        if kind != (pinned or "release"):
            was = f"was {pinned}" if pinned else "new"
            why = f"; no release{' or beta' if kind == 'alpha' else ''} for {game_version}"
            notes.append(f"{slug}: now {kind} ({was}{why if kind != 'release' else ''})")
        listed[chosen["project_id"]] = None if "works on the server" in note else slug
        for dependency in chosen.get("dependencies", []):
            if dependency.get("dependency_type") == "required" and dependency.get("project_id"):
                needed.setdefault(dependency["project_id"], slug)
        tag = f" [{kind}]" if kind != "release" else ""
        extra = f" ({note})" if note else ""
        out.append(f"{indent}{prefix}{slug}:{chosen['id']} # {chosen['version_number']}{tag}{extra}\n")
    return out, problems, notes, listed, needed


def game_version_of(lines):
    for line in lines:
        if (match := re.match(r'^\s*VERSION:\s*"?([^"\s#]+)', line)):
            return match[1]
    raise SystemExit("no VERSION in compose.yml; pass --game-version")


def pin_loader(lines, game_version, fetch=get):
    """Sets FABRIC_LOADER_VERSION (after TYPE: FABRIC) to the newest stable loader."""
    at = next((i for i, line in enumerate(lines) if re.match(r"^\s*TYPE:\s*FABRIC\s*$", line)), None)
    if at is None:
        return lines, []
    stable = [entry["loader"]["version"] for entry in fetch(f"{FABRIC_META}/{game_version}")
              if entry["loader"].get("stable")]
    if not stable:
        return lines, [f"fabric loader: no stable version for {game_version}; left as is"]
    indent = re.match(r"^\s*", lines[at])[0]
    new = f'{indent}FABRIC_LOADER_VERSION: "{stable[0]}"\n'
    out = [line for line in lines if not re.match(r"^\s*FABRIC_LOADER_VERSION:", line)]
    at = next(i for i, line in enumerate(out) if re.match(r"^\s*TYPE:\s*FABRIC\s*$", line))
    out.insert(at + 1, new)
    return out, []


def main(argv=None, fetch=get):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="rewrite compose.yml")
    parser.add_argument("--game-version", help="default: VERSION in compose.yml")
    parser.add_argument("--compose", type=Path, default=COMPOSE)
    args = parser.parse_args(argv)
    lines = args.compose.read_text().splitlines(keepends=True)
    game_version = args.game_version or game_version_of(lines)
    out, problems, notes, listed, needed = pin(lines, game_version, fetch)
    missing = {project: by for project, by in needed.items() if project not in listed}
    out, loader_problems = pin_loader(out, game_version, fetch)
    problems += loader_problems
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    for note in notes:
        print(f"note: {note}", file=sys.stderr)
    projects = fetch("projects", {"ids": json.dumps(sorted({*listed, *missing}))}) if listed or missing else []
    for project in projects:
        if project["id"] in missing:
            print(f"warning: {project['slug']} is a required dependency of {missing[project['id']]} "
                  "but not listed; itzg downloads it unpinned. Add it and run again.", file=sys.stderr)
        elif (project.get("server_side") == "unsupported" and project["id"] not in needed
              and listed.get(project["id"])):
            print(f"note: {listed[project['id']]} is client-only on Modrinth and no listed mod requires it; "
                  "remove it unless it is known to work on the server.", file=sys.stderr)
    if args.write:
        args.compose.write_text("".join(out))
    else:
        old = set(lines)
        sys.stdout.writelines(line for line in out if line not in old)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
