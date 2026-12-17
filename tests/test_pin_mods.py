"""scripts/pin_mods.py with a fake Modrinth API; nothing is fetched."""

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pin_mods  # noqa: E402

COMPOSE = """services:
  minecraft-service:
    environment:
      TYPE: FABRIC
      VERSION: "26.3"
      MODRINTH_PROJECTS: |
        datapack:skull-portable

        fabric-api
        #fabricexporter # No 26.3 release yet
        c2me-fabric:alpha
        servercore
        balm # soft dependency
        simple-voice-chat:beta
        needs-dep
        alpha-only

      RCON_CMDS_STARTUP: |-
        gamerule players_sleeping_percentage 0
"""


def version(project, id, number, kind, date, deps=()):
    return {"project_id": project, "id": id, "version_number": number, "version_type": kind,
            "date_published": date, "dependencies": [
                {"project_id": dep, "version_id": None, "dependency_type": "required"} for dep in deps]}


VERSIONS = {
    "skull-portable": [version("P0", "dp000001", "1.4", "release", "2026-11-01T00:00:00Z")],
    "fabric-api": [version("P1", "fa000002", "0.140.1", "beta", "2026-11-18T00:00:00Z"),
                   version("P1", "fa000001", "0.140.0", "release", "2026-11-10T00:00:00Z")],
    "c2me-fabric": [version("P2", "c2000001", "0.3.5+alpha.1", "alpha", "2026-11-12T00:00:00Z"),
                    version("P2", "c2000000", "0.3.4", "release", "2026-10-12T00:00:00Z")],
    "servercore": [version("P3", "sc000001", "1.5.10", "release", "2026-11-02T00:00:00Z", ["P1"])],
    "balm": [version("P4", "ba000001", "21.0.1", "release", "2026-11-03T00:00:00Z")],
    "simple-voice-chat": [version("P5", "sv000002", "2.6.7-alpha", "alpha", "2026-11-15T00:00:00Z"),
                          version("P5", "sv000001", "2.6.6", "beta", "2026-11-05T00:00:00Z")],
    "needs-dep": [version("P6", "nd000001", "1.0", "release", "2026-11-04T00:00:00Z", ["P9"])],
    "alpha-only": [version("P7", "ao000001", "0.1-alpha", "alpha", "2026-11-06T00:00:00Z")],
}


# Modrinth's server_side: P4 (balm) is client-only and unrequired; P1 (fabric-api)
# is marked client-only too, but servercore requires it.
PROJECTS = {
    "P1": {"id": "P1", "slug": "fabric-api", "server_side": "unsupported"},
    "P4": {"id": "P4", "slug": "balm", "server_side": "unsupported"},
    "P3": {"id": "P3", "slug": "servercore", "server_side": "required"},
    "P9": {"id": "P9", "slug": "hidden-lib", "server_side": "required"},
}


class FakeApi:
    def __init__(self):
        self.calls = []

    def __call__(self, path, query=None):
        self.calls.append((path, query))
        if path.startswith(pin_mods.FABRIC_META):
            return [{"loader": {"version": "0.21.0", "stable": False}},
                    {"loader": {"version": "0.20.1", "stable": True}}]
        if path == "projects":
            return [PROJECTS[id] for id in json.loads(query["ids"]) if id in PROJECTS]
        return VERSIONS.get(path.split("/")[1], [])


class PinModsTests(unittest.TestCase):
    def run_pin(self, text=COMPOSE, *argv):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        compose = Path(temp.name) / "compose.yml"
        compose.write_text(text)
        api, out, err = FakeApi(), io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = pin_mods.main(["--compose", str(compose), *argv], fetch=api)
        return code, compose.read_text(), out.getvalue(), err.getvalue(), api

    def test_pins_most_stable_kind_that_exists(self):
        code, text, _, err, api = self.run_pin(COMPOSE, "--write")
        self.assertEqual(code, 0, err)
        for line in ("        datapack:skull-portable:dp000001 # 1.4\n",
                     "        fabric-api:fa000001 # 0.140.0\n",  # a release beats a newer beta
                     "        c2me-fabric:c2000000 # 0.3.4\n",  # a release beats a newer alpha, even with :alpha
                     "        servercore:sc000001 # 1.5.10\n",
                     "        balm:ba000001 # 21.0.1 (soft dependency)\n",
                     "        simple-voice-chat:sv000001 # 2.6.6 [beta]\n",  # no release: a beta beats an alpha
                     "        alpha-only:ao000001 # 0.1-alpha [alpha]\n"):  # nothing better
            self.assertIn(line, text)
        # Untouched: comments, blank lines, other keys.
        self.assertIn("        #fabricexporter # No 26.3 release yet\n", text)
        self.assertIn("        gamerule players_sleeping_percentage 0\n", text)
        loaders = {path: json.loads(query["loaders"]) for path, query in api.calls if query and "loaders" in query}
        self.assertEqual(loaders["project/skull-portable/version"], ["datapack"])
        self.assertEqual(loaders["project/fabric-api/version"], ["fabric"])
        self.assertEqual(json.loads(api.calls[0][1]["game_versions"]), ["26.3"])

    def test_rerun_keeps_type_and_note_and_updates(self):
        _, text, _, _, _ = self.run_pin(COMPOSE, "--write")
        VERSIONS["alpha-only"].insert(0, version("P7", "ao000002", "0.2-alpha", "alpha",
                                                 "2026-11-19T00:00:00Z"))
        self.addCleanup(VERSIONS["alpha-only"].pop, 0)
        code, again, _, err, _ = self.run_pin(text, "--write")
        self.assertEqual(code, 0)
        self.assertIn("        alpha-only:ao000002 # 0.2-alpha [alpha]\n", again)
        self.assertNotIn("now alpha", err)  # same kind as before: no note
        self.assertIn("        balm:ba000001 # 21.0.1 (soft dependency)\n", again)
        self.assertEqual(again.count("\n"), text.count("\n"))

    def test_reports_unlisted_dependencies_and_missing_versions(self):
        code, text, _, err, _ = self.run_pin(COMPOSE + "", "--write")
        self.assertIn("hidden-lib is a required dependency of needs-dep", err)
        self.assertNotIn("fabric-api is a required", err)  # listed explicitly
        missing = COMPOSE.replace("        balm # soft dependency\n", "        gone-mod\n")
        code, text, _, err, _ = self.run_pin(missing, "--write")
        self.assertEqual(code, 1)
        self.assertIn("error: gone-mod: no fabric version at all (release, beta or alpha) for 26.3", err)
        self.assertIn("        gone-mod\n", text)

    def test_moves_back_to_a_release_and_notes_changes_of_kind(self):
        _, text, _, err, _ = self.run_pin(COMPOSE, "--write")
        self.assertIn("note: alpha-only: now alpha (new; no release or beta for 26.3)", err)
        self.assertIn("note: simple-voice-chat: now beta (new; no release for 26.3)", err)
        self.assertNotIn("note: fabric-api: now", err)  # new and a release: nothing to say
        VERSIONS["alpha-only"].append(version("P7", "ao000003", "1.0", "release", "2026-11-01T00:00:00Z"))
        self.addCleanup(VERSIONS["alpha-only"].pop)
        code, again, _, err, _ = self.run_pin(text, "--write")
        self.assertEqual(code, 0, err)
        self.assertIn("        alpha-only:ao000003 # 1.0\n", again)  # older, but a release
        self.assertIn("note: alpha-only: now release (was alpha)", err)

    def test_falls_back_on_a_new_game_version(self):
        pinned = "      VERSION: \"26.3\"\n      MODRINTH_PROJECTS: |\n        lithium:li000001 # 0.20\n"
        versions = {"26.3": [version("P8", "li000001", "0.20", "release", "2026-10-01T00:00:00Z")],
                    "26.4": [version("P8", "li000002", "0.21-beta", "beta", "2026-12-01T00:00:00Z")]}
        def fetch(path, query=None):
            if path.startswith("project/lithium"):
                return versions[json.loads(query["game_versions"])[0]]
            return FakeApi()(path, query)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        compose = Path(temp.name) / "compose.yml"
        compose.write_text(pinned)
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = pin_mods.main(["--compose", str(compose), "--write", "--game-version", "26.4"], fetch=fetch)
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("        lithium:li000002 # 0.21-beta [beta]\n", compose.read_text())
        self.assertIn("note: lithium: now beta (was release; no release for 26.4)", err.getvalue())

    def test_notes_client_only_mods_that_nothing_requires(self):
        code, _, _, err, _ = self.run_pin(COMPOSE, "--write")
        self.assertEqual(code, 0, err)  # a note never fails the run
        self.assertIn("note: balm is client-only on Modrinth", err)
        self.assertNotIn("note: fabric-api", err)  # servercore requires it
        self.assertNotIn("note: servercore", err)
        self.assertNotIn("note: hidden-lib", err)  # reported as missing instead
        quiet = COMPOSE.replace("balm # soft dependency", "balm # (works on the server)")
        _, _, _, err, _ = self.run_pin(quiet, "--write")
        self.assertNotIn("note: balm", err)

    def test_dry_run_prints_changes_only(self):
        code, text, out, _, _ = self.run_pin(COMPOSE)
        self.assertEqual(text, COMPOSE)
        self.assertIn("fabric-api:fa000001 # 0.140.0", out)
        self.assertNotIn("fabricexporter", out)

    def test_pins_stable_loader_for_compose_game_version(self):
        code, text, _, _, api = self.run_pin(COMPOSE, "--write")
        self.assertIn('      TYPE: FABRIC\n      FABRIC_LOADER_VERSION: "0.20.1"\n', text)
        self.assertIn((f"{pin_mods.FABRIC_META}/26.3", None), api.calls)
        _, again, _, _, _ = self.run_pin(text, "--write")
        self.assertEqual(again.count("FABRIC_LOADER_VERSION"), 1)

    def test_real_compose_entries_all_parse(self):
        lines = (ROOT / "compose.yml").read_text().splitlines(keepends=True)
        start = next(i for i, line in enumerate(lines) if "MODRINTH_PROJECTS: |" in line)
        parsed = []
        for line in lines[start + 1:]:
            if line.strip() and not line.startswith(" " * 8):
                break
            entry = pin_mods.parse(line)
            if entry:
                parsed.append(entry)
        slugs = {entry[2]: entry[3] for entry in parsed}
        self.assertGreater(len(slugs), 20)
        self.assertEqual((slugs["c2me-fabric"], slugs["simple-voice-chat"], slugs["lithium"]),
                         ("alpha", "beta", "release"))


if __name__ == "__main__":
    unittest.main()
