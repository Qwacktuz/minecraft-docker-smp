"""scripts/new_version.py with fake Mojang, Modrinth, VanillaTweaks and GitHub
answers; nothing is fetched."""

from datetime import datetime, timezone
import io
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import new_version  # noqa: E402
import pin_mods  # noqa: E402

COMPOSE = """services:
  minecraft-service:
    image: itzg/minecraft-server:2026.11.1-java25@sha256:abc
    environment:
      TYPE: FABRIC
      FABRIC_LOADER_VERSION: "0.20.0"
      VERSION: "26.3"
      VANILLATWEAKS_SHARECODE: abc123
      MODRINTH_PROJECTS: |
        fabric-api:old00001 # 0.1+26.3
        lithium:old00002 # 0.2+26.3
        #appleskin # no 26.4 build yet
        # No chunky: a prose comment, not a mod

      RCON_CMDS_STARTUP: |-
        gamerule players_sleeping_percentage 0
"""
PRUNE = "MCASELECTOR_VERSION=2.9 # supports Minecraft 26.3\n"
NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)


def mojang(*versions):
    """(id, type, ISO date) → a version manifest."""
    return {"latest": {}, "versions": [
        {"id": id, "type": kind, "releaseTime": f"{date}T10:00:00+00:00", "url": f"https://mojang.test/{id}.json"}
        for id, kind, date in versions]}


def build(project, id, number, kind="release"):
    return {"project_id": project, "id": id, "version_number": number, "version_type": kind,
            "date_published": "2026-12-10T00:00:00Z", "dependencies": []}


class FakeWeb:
    def __init__(self, manifest, java=25, missing=(), vt_version="26.3", vt_packs=("afk display",),
                 mca_tag="2.9", mca_body="Supports 26.4"):
        self.manifest, self.java, self.missing = manifest, java, set(missing)
        self.vt_version, self.vt_packs = vt_version, vt_packs
        self.mca_tag, self.mca_body = mca_tag, mca_body

    def __call__(self, path, query=None):
        if path == new_version.MANIFEST:
            return self.manifest
        if path.startswith("https://mojang.test/"):
            return {"javaVersion": {"majorVersion": self.java}}
        if path.startswith(pin_mods.FABRIC_META):
            return [{"loader": {"version": "0.21.0", "stable": True}}]
        if path == "projects":
            return []
        if path.startswith("project/"):
            slug = path.split("/")[1]
            if slug in self.missing:
                return []
            game = query["game_versions"].strip('[]"')
            return [build(slug.upper(), f"{slug[:4]}{game.replace('.', '')}", f"1.0+{game}")]
        if "sharecode.php" in path:
            return {"result": "ok", "type": "datapacks", "version": self.vt_version,
                    "packs": {"informative": ["afk display"]}}
        if "/resources/json/" in path:
            if "/26.4/" not in path:
                raise urllib.error.HTTPError(path, 404, "Not Found", {}, None)
            return {"categories": [{"category": "x", "packs": [{"name": name} for name in self.vt_packs]}]}
        if path == new_version.MCASELECTOR:
            return {"tag_name": self.mca_tag, "name": self.mca_tag, "body": self.mca_body}
        raise AssertionError(f"unexpected fetch {path}")


SETTLED = mojang(("26.4", "release", "2026-12-01"), ("26.4-rc-1", "snapshot", "2026-11-28"),
                 ("26.3", "release", "2026-09-15"))


class ChooseTests(unittest.TestCase):
    def choose(self, manifest, current="26.3", forced=None):
        return new_version.choose(manifest, current, NOW, 7, forced)

    def test_current_when_nothing_newer(self):
        self.assertEqual(self.choose(SETTLED, current="26.4")["state"], "current")

    def test_waits_for_a_fresh_release(self):
        result = self.choose(mojang(("26.4", "release", "2026-12-14"), ("26.3", "release", "2026-09-15")))
        self.assertEqual((result["state"], result["version"]), ("waiting", "26.4"))
        self.assertIn("Earliest: 2026-12-21", result["reason"])

    def test_waits_for_a_hotfix_in_testing(self):
        # The real situation on 2026-12-17: 26.4 is 9 days old, 26.4.1-rc-4 a day.
        result = self.choose(mojang(("26.4.1-rc-4", "snapshot", "2026-12-16"),
                                    ("26.4.1-rc-3", "snapshot", "2026-12-15"),
                                    ("26.4", "release", "2026-12-08"), ("26.3", "release", "2026-09-15")))
        self.assertEqual((result["state"], result["version"]), ("waiting", "26.4"))
        self.assertIn("26.4.1 is in testing (26.4.1-rc-4", result["reason"])
        self.assertIn("Earliest: 2026-12-23", result["reason"])

    def test_stale_candidate_and_next_drop_snapshots_do_not_hold(self):
        result = self.choose(mojang(("27.1-pre-1", "snapshot", "2026-12-16"), ("26w50a", "snapshot", "2026-12-10"),
                                    ("26.4.1-rc-1", "snapshot", "2026-12-02"),
                                    ("26.4", "release", "2026-12-01"), ("26.3", "release", "2026-09-15")))
        self.assertEqual((result["state"], result["version"]), ("settled", "26.4"))

    def test_released_hotfix_is_the_target(self):
        result = self.choose(mojang(("26.4.1", "release", "2026-12-05"), ("26.4.1-rc-1", "snapshot", "2026-12-03"),
                                    ("26.4", "release", "2026-12-01"), ("26.3", "release", "2026-09-15")))
        self.assertEqual((result["state"], result["version"]), ("settled", "26.4.1"))

    def test_forced_skips_the_wait_but_must_exist(self):
        fresh = mojang(("26.4", "release", "2026-12-16"), ("26.3", "release", "2026-09-15"))
        self.assertEqual(self.choose(fresh, forced="26.4")["state"], "settled")
        with self.assertRaises(SystemExit):
            self.choose(fresh, forced="26.9")


class RunTests(unittest.TestCase):
    def run_main(self, web, *argv, compose=COMPOSE):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path, prune, report = (Path(temp.name) / name for name in ("compose.yml", "prune.sh", "report.md"))
        path.write_text(compose)
        prune.write_text(PRUNE)
        out = io.StringIO()
        with redirect_stdout(out):
            new_version.main(["--compose", str(path), "--prune", str(prune), "--report", str(report), *argv],
                             fetch=web, now=NOW)
        return out.getvalue(), path.read_text(), report.read_text()

    def test_ready_writes_version_and_pins(self):
        out, text, report = self.run_main(FakeWeb(SETTLED, missing={"appleskin"}), "--write")
        self.assertEqual(out, "state=ready\nversion=26.4\n")
        self.assertIn('      VERSION: "26.4"\n', text)
        self.assertIn('      FABRIC_LOADER_VERSION: "0.21.0"\n', text)
        self.assertIn("        fabric-api:fabr264 # 1.0+26.4\n", text)
        self.assertIn("        #appleskin # no 26.4 build yet\n", text)  # left alone
        self.assertIn("**The world converts at the first start", report)
        self.assertIn("Make a new VanillaTweaks share code for 26.4 with the same packs (afk display)", report)
        self.assertIn("+        lithium:lith264 # 1.0+26.4", report)
        self.assertNotIn("Commented-out mods", report)

    def test_without_write_nothing_changes(self):
        out, text, _ = self.run_main(FakeWeb(SETTLED))
        self.assertEqual(out, "state=ready\nversion=26.4\n")
        self.assertEqual(text, COMPOSE)

    def test_a_mod_without_a_build_blocks(self):
        out, text, report = self.run_main(FakeWeb(SETTLED, missing={"lithium"}), "--write")
        self.assertEqual(out, "state=blocked\nversion=26.4\n")
        self.assertEqual(text, COMPOSE)
        self.assertIn("❌ Mods | lithium: no fabric version at all", report)
        self.assertIn("### Commented-out mods with a build now", report)
        self.assertIn("- appleskin (1.0+26.4, release)", report)
        self.assertNotIn("chunky", report)

    def test_newer_java_blocks(self):
        out, _, report = self.run_main(FakeWeb(SETTLED, java=26), "--write")
        self.assertEqual(out, "state=blocked\nversion=26.4\n")
        self.assertIn("needs Java 26; the image is on the java25 line", report)

    def test_missing_vanillatweaks_pack_blocks(self):
        out, _, report = self.run_main(FakeWeb(SETTLED, vt_packs=("other",)), "--write")
        self.assertEqual(out, "state=blocked\nversion=26.4\n")
        self.assertIn("no 26.4 version yet of: afk display", report)

    def test_hotfix_uses_the_drops_vanillatweaks_packs(self):
        manifest = mojang(("26.4.1", "release", "2026-12-05"), ("26.4", "release", "2026-12-01"),
                          ("26.3", "release", "2026-09-15"))
        out, _, report = self.run_main(FakeWeb(manifest, vt_version="26.4"))
        self.assertEqual(out, "state=ready\nversion=26.4.1\n")
        self.assertIn("✅ VanillaTweaks | share code abc123 is for 26.4", report)
        self.assertNotIn("Make a new VanillaTweaks share code", report)

    def test_mcaselector_only_warns(self):
        out, _, report = self.run_main(FakeWeb(SETTLED, mca_tag="3.0", mca_body="Supports 26.4"))
        self.assertEqual(out, "state=ready\nversion=26.4\n")
        self.assertIn("⚠️ MCA Selector (pruning only) | pinned 2.9; 3.0 is out (its notes mention 26.4)", report)

    def test_waiting_still_reports_the_checks(self):
        fresh = mojang(("26.4", "release", "2026-12-16"), ("26.3", "release", "2026-09-15"))
        out, text, report = self.run_main(FakeWeb(fresh, missing={"lithium"}), "--write")
        self.assertEqual(out, "state=waiting\nversion=26.4\n")
        self.assertEqual(text, COMPOSE)
        self.assertIn("⏳ Mojang", report)
        self.assertIn("❌ Mods | lithium", report)

    def test_current(self):
        out, _, report = self.run_main(FakeWeb(SETTLED), compose=COMPOSE.replace('"26.3"', '"26.4"'))
        self.assertEqual(out, "state=current\nversion=26.4\n")
        self.assertIn("is the newest release", report)


if __name__ == "__main__":
    unittest.main()
