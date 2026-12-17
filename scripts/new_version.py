#!/usr/bin/env python3
"""Checks whether the server can move to a newer Minecraft release, and moves it.

    python3 scripts/new_version.py [--write] [--game-version 26.4.1]
                                   [--settle-days 7] [--report FILE]

Run weekly by .github/workflows/version.yml; safe to run by hand (without
--write it only reads). It picks the newest Minecraft release newer than
VERSION in compose.yml, then answers with one state:

  current  VERSION is the newest release.
  waiting  A newer release exists but hasn't settled: it came out less than
           --settle-days ago, or a hotfix for it (e.g. 26.4.1) had a
           pre-release or release candidate in that time. Skipped with
           --game-version.
  blocked  It has settled, but something isn't ready: a mod without a build
           for it, a VanillaTweaks pack missing, a newer Java.
  ready    Nothing blocks. With --write, compose.yml gets the new VERSION,
           every mod re-pinned for it and the Fabric loader.

The checks always run, also while waiting, so the report shows what is still
missing. The report (Markdown, --report) becomes the PR or issue text. Not
blocking, only reported: a beta or alpha fallback, a VanillaTweaks share code
that needs replacing (a manual step on vanillatweaks.net), and MCA Selector,
which only pruning uses. Prints state=… and version=… for GITHUB_OUTPUT.
"""

import argparse
import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pin_mods  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "compose.yml"
PRUNE = ROOT / "scripts" / "prune.sh"
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
VANILLATWEAKS = "https://vanillatweaks.net/assets"
MCASELECTOR = "https://api.github.com/repos/Querz/mcaselector/releases/latest"
RELEASE = re.compile(r"^\d+(?:\.\d+)+$")
CANDIDATE = re.compile(r"^(?P<base>\d+(?:\.\d+)+)-(?P<kind>pre|rc)-?\d+$")
MARK = {True: "✅", False: "❌", "wait": "⏳", "warn": "⚠️"}  # a check's state in the report
VT_CATEGORIES = {"datapacks": "dpcategories", "craftingtweaks": "ctcategories"}


def get(path, query=None):
    """JSON from a URL, or a Modrinth API path (the pin_mods.py convention)."""
    base = path if path.startswith("https://") else f"{pin_mods.API}/{path}"
    url = base + ("?" + urllib.parse.urlencode(query) if query else "")
    headers = {"User-Agent": "minecraft-docker-smp new_version.py"}
    if url.startswith("https://api.github.com/") and os.environ.get("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GH_TOKEN']}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as response:
        return json.load(response)


def get_or_none(fetch, path, query=None):
    """Like fetch, but None for a 404."""
    try:
        return fetch(path, query)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def number(version):
    return tuple(int(part) for part in version.split("."))


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def day(moment):
    return moment.strftime("%Y-%m-%d")


def choose(manifest, current, now, settle_days, forced=None):
    """The target release and whether it has settled.

    Returns {state: current|waiting|settled, version, released, entry, reason}."""
    releases = {v["id"]: v for v in manifest["versions"] if v["type"] == "release" and RELEASE.match(v["id"])}
    if forced:
        if forced not in releases:
            raise SystemExit(f"{forced} is not a Minecraft release (Mojang's version list)")
        entry = releases[forced]
        return {"state": "settled", "version": forced, "released": when(entry["releaseTime"]), "entry": entry,
                "reason": f"{forced} was asked for by hand, so the wait is skipped."}
    newer = [v for v in releases if number(v) > number(current)]
    if not newer:
        return {"state": "current", "version": current, "released": None, "entry": None,
                "reason": f"{current} is the newest Minecraft release."}
    target = max(newer, key=number)
    entry = releases[target]
    released = when(entry["releaseTime"])
    settle = timedelta(days=settle_days)
    waits = []
    if now - released < settle:
        waits.append((released + settle, f"{target} came out on {day(released)}; a hotfix often follows "
                                         f"within days, so this waits {settle_days:g} days"))
    # Pre-releases and release candidates of a hotfix for the target's drop
    # (26.4.1-rc-4 for 26.4) that hasn't been released yet.
    pending = [v for v in manifest["versions"]
               if (match := CANDIDATE.match(v["id"])) and match["base"] not in releases
               and RELEASE.match(match["base"]) and number(match["base"])[:2] == number(target)[:2]
               and number(match["base"]) > number(target)]
    if pending:
        latest = max(pending, key=lambda v: v["releaseTime"])
        base = CANDIDATE.match(latest["id"])["base"]
        if now - when(latest["releaseTime"]) < settle:
            waits.append((when(latest["releaseTime"]) + settle,
                          f"{base} is in testing ({latest['id']} on {day(when(latest['releaseTime']))}); "
                          f"this waits for it, or for {settle_days:g} days without a new candidate"))
    if waits:
        until = max(moment for moment, _ in waits)
        reason = "; ".join(text for _, text in waits) + f". Earliest: {day(until)}."
        return {"state": "waiting", "version": target, "released": released, "entry": entry, "reason": reason}
    return {"state": "settled", "version": target, "released": released, "entry": entry,
            "reason": f"{target} came out on {day(released)} and no hotfix is in testing."}


def current_version(text):
    for line in text.splitlines():
        if (match := re.match(r'^\s*VERSION:\s*"?([^"\s#]+)', line)):
            return match[1]
    raise SystemExit("no VERSION in compose.yml")


def set_version(text, version):
    return re.sub(r'^(\s*VERSION:\s*)"?[^"\s#]+"?', rf'\g<1>"{version}"', text, count=1, flags=re.M)


def check_java(entry, compose_text, fetch):
    """(ok, text). The game's Java against the image tag's -javaNN."""
    needed = (fetch(entry["url"]).get("javaVersion") or {}).get("majorVersion")
    image = re.search(r"itzg/minecraft-server:\S*-java(\d+)", compose_text)
    if not needed or not image:
        return True, "not checked (no Java version in Mojang's data or no -javaNN image tag)"
    have = int(image[1])
    if needed > have:
        return False, (f"needs Java {needed}; the image is on the java{have} line "
                       "(docs/updates.md, \"A new Java version\")")
    return True, f"Java {needed}, the image has {have}"


def check_mods(compose_text, version, fetch):
    """Runs pin_mods.py for the version on a copy. Returns (new compose text,
    errors, notes, the changed lines)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "compose.yml"
        path.write_text(compose_text)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            pin_mods.main(["--write", "--game-version", version, "--compose", str(path)], fetch=fetch)
        new = path.read_text()
    lines = err.getvalue().splitlines()
    errors = [line.removeprefix("error: ") for line in lines if line.startswith("error: ")]
    notes = [line for line in lines if not line.startswith("error: ")]
    old = compose_text.splitlines()
    changed = [line for line in new.splitlines() if line not in old]
    return new, errors, notes, changed


def commented_mods(compose_text, version, fetch):
    """Commented-out entries in MODRINTH_PROJECTS that now have a build."""
    found, block = [], False
    for line in compose_text.splitlines():
        if re.match(r"^\s*MODRINTH_PROJECTS:\s*\|", line):
            block = True
            continue
        if block and line.strip() and not line.startswith(" " * 8):
            break
        stripped = line.strip()
        if not (block and stripped.startswith("#")):
            continue
        match = pin_mods.ENTRY.match(stripped.lstrip("#").strip())
        if not match or " " in stripped.lstrip("#").strip().split("#")[0].strip():
            continue
        loader = "datapack" if match["prefix"] else "fabric"
        versions = get_or_none(fetch, f"project/{match['slug']}/version", {
            "game_versions": json.dumps([version]), "loaders": json.dumps([loader])})
        if versions and (chosen := pin_mods.most_stable(versions)):
            found.append(f"{match['slug']} ({chosen['version_number']}, {chosen['version_type']})")
    return found


def check_vanillatweaks(compose_text, version, fetch):
    """(ok, text, manual step or None)."""
    code = re.search(r"^\s*VANILLATWEAKS_SHARECODE:\s*(\S+)", compose_text, re.M)
    if not code:
        return True, "not used", None
    share = get_or_none(fetch, f"{VANILLATWEAKS}/server/sharecode.php?code={code[1]}")
    if not share or share.get("result") != "ok":
        return False, f"share code {code[1]} didn't resolve", None
    kind = VT_CATEGORIES.get(share.get("type"))
    short = ".".join(version.split(".")[:2])
    names = list(dict.fromkeys((version, short)))
    if share.get("version") in names:
        return True, f"share code {code[1]} is for {share['version']}", None
    if kind is None:
        return False, f"share code {code[1]} is of an unknown type {share.get('type')!r}", None
    available = None
    for name in names:
        available = get_or_none(fetch, f"{VANILLATWEAKS}/resources/json/{name}/{kind}.json")
        if available:
            break
    if not available:
        return False, f"no VanillaTweaks packs for {short} yet", None
    have = {pack["name"].lower() for category in available.get("categories", []) for pack in category.get("packs", [])}
    wanted = [pack for packs in share.get("packs", {}).values() for pack in packs]
    missing = [pack for pack in wanted if pack.lower() not in have]
    if missing:
        return False, f"no {name} version yet of: {', '.join(missing)}", None
    step = (f"Make a new VanillaTweaks share code for {name} with the same packs ({', '.join(wanted)}) on "
            f"vanillatweaks.net, and put it in `VANILLATWEAKS_SHARECODE` (now `{code[1]}`, for {share['version']}).")
    return True, f"all {len(wanted)} packs exist for {name}; the share code is still for {share['version']}", step


def check_mcaselector(prune_text, version, fetch):
    """("warn" or True, text): pruning is the only user, so it never blocks."""
    pinned = re.search(r"^MCASELECTOR_VERSION=(\S+)", prune_text, re.M)
    pinned = pinned[1] if pinned else "?"
    try:
        latest = fetch(MCASELECTOR)
    except (urllib.error.URLError, OSError) as error:
        return "warn", f"pinned {pinned}; couldn't read its latest release ({error})"
    short = ".".join(version.split(".")[:2])
    mentions = short in (latest.get("body") or "") or short in (latest.get("name") or "")
    seen = f"its notes mention {short}" if mentions else f"its notes don't mention {short}; check before pruning"
    if latest.get("tag_name") != pinned:
        return "warn", (f"pinned {pinned}; {latest.get('tag_name')} is out ({seen}). Update "
                        "`MCASELECTOR_VERSION` and `MCASELECTOR_SHA256` in scripts/prune.sh")
    return (True if mentions else "warn"), f"pinned {pinned}, the newest release; {seen}"


def report(result, current, checks, notes, changed, commented, manual, branch):
    state, version = result["state"], result["version"]
    lines = []
    if state == "current":
        return f"Minecraft {current} is the newest release. Nothing to do.\n"
    headline = {
        "waiting": f"Minecraft **{version}** is out, but this waits before moving from {current}.",
        "blocked": f"Minecraft **{version}** has settled, but something isn't ready to move from {current}.",
        "ready": f"Minecraft **{version}** is ready: this moves `VERSION` from {current} and re-pins every mod "
                 "and the Fabric loader for it.",
    }[state]
    lines += [headline, "", f"**When:** {result['reason']}", ""]
    if state == "ready":
        lines += [
            "**The world converts at the first start and can't go back.** Reverting this PR alone doesn't "
            "undo it; a restore does (`server restore <id>`). Work through the list before merging.", "",
            "### Before merging", ""]
        if manual:
            lines += [f"- [ ] {step} Commit it to `{branch}`." for step in manual]
        lines += [
            "- [ ] Note the rollback point: `server backups` (the newest snapshot).",
            f"- [ ] `git fetch origin {branch} && git checkout {branch}`",
            "- [ ] `scripts/smoke-test.sh 'rcon:list'` (throwaway world)",
            "- [ ] `server start local` (a read-only copy of the real world converts), join it, then "
            "`server stop local`",
            f"- [ ] Tell the players: Minecraft {version}, and new client mods (Simple Voice Chat, webcam) "
            "if they use them.",
            "- [ ] Merge into `dev`, then `dev` into `main`, then start the server.", ""]
    lines += ["### Checks", "", "| | |", "|---|---|"]
    for name, ok, text in checks:
        lines.append(f"| {MARK[ok]} {name} | {text} |")
    lines += ["", "✅ fine · ⏳ waiting · ⚠️ look at it (doesn't block) · ❌ blocks", ""]
    if notes:
        lines += ["### Notes (not blocking)", ""] + [f"- {note}" for note in notes] + [""]
    if commented:
        lines += ["### Commented-out mods with a build now", "",
                  "Uncomment them and run `python3 scripts/pin_mods.py --write` on the branch if you want them:", ""]
        lines += [f"- {mod}" for mod in commented] + [""]
    if changed and state == "ready":
        lines += ["### New lines in compose.yml", "", "```diff"] + [f"+{line}" for line in changed] + ["```", ""]
    if state != "ready":
        lines += ["The weekly run updates this issue, and closes it with a link once the PR opens.", ""]
    return "\n".join(lines)


def run(compose_text, prune_text, *, now, settle_days, forced=None, fetch=get, branch="version/update"):
    """Returns (state, version, new compose text or None, report)."""
    current = current_version(compose_text)
    result = choose(fetch(MANIFEST), current, now, settle_days, forced)
    if result["state"] == "current":
        return "current", current, None, report(result, current, [], [], [], [], [], branch)
    version = result["version"]
    java_ok, java_text = check_java(result["entry"], compose_text, fetch)
    new, errors, notes, changed = check_mods(compose_text, version, fetch)
    vt_ok, vt_text, vt_step = check_vanillatweaks(compose_text, version, fetch)
    checks = [
        ("Mojang", "wait" if result["state"] == "waiting" else True, f"{version}, released {day(result['released'])}"),
        ("Java", java_ok, java_text),
        ("Mods", not errors, "every mod has a build" if not errors else "<br>".join(errors)),
        ("VanillaTweaks", "warn" if vt_ok and vt_step else vt_ok, vt_text),
        ("MCA Selector (pruning only)", *check_mcaselector(prune_text, version, fetch)),
    ]
    blocked = not (java_ok and not errors and vt_ok)
    if result["state"] == "settled":
        result["state"] = "blocked" if blocked else "ready"
    commented = commented_mods(compose_text, version, fetch)
    text = report(result, current, checks, notes, changed, commented, [vt_step] if vt_step else [], branch)
    new = set_version(new, version) if result["state"] == "ready" else None
    return result["state"], version, new, text


def main(argv=None, fetch=get, now=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="when ready, rewrite compose.yml")
    parser.add_argument("--game-version", help="this release, now (skips the wait, not the checks)")
    parser.add_argument("--settle-days", type=float, default=7)
    parser.add_argument("--report", type=Path, help="write the Markdown report here (default: stdout)")
    parser.add_argument("--compose", type=Path, default=COMPOSE)
    parser.add_argument("--prune", type=Path, default=PRUNE)
    args = parser.parse_args(argv)
    compose_text = args.compose.read_text()
    prune_text = args.prune.read_text() if args.prune.exists() else ""
    state, version, new, text = run(compose_text, prune_text, now=now or datetime.now(timezone.utc),
                                    settle_days=args.settle_days, forced=args.game_version, fetch=fetch)
    if args.report:
        args.report.write_text(text)
    else:
        print(text, file=sys.stderr)
    if args.write and new is not None:
        tmp = args.compose.with_suffix(".tmp")
        tmp.write_text(new)
        shutil.move(tmp, args.compose)
    print(f"state={state}")
    print(f"version={version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
