"""scripts/publish-map.sh and publish-world.sh's upload, with a fake docker."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MOCK = r'''
import json
import os
import sys
args = sys.argv[1:]
keys = {name: os.environ.get(name) for name in
        ("RCLONE_CONFIG", "RCLONE_CONFIG_R2_ACCESS_KEY_ID", "RCLONE_CONFIG_R2_SECRET_ACCESS_KEY", "RCLONE_CONFIG_R2_ENDPOINT")}
with open(os.environ["MOCK_LOG"], "a") as log:
    log.write(json.dumps({"argv": args, "keys": keys}) + "\n")
if args[:2] == ["compose", "ps"] and os.environ.get("GAME_RUNNING"):
    print("minecraft-service")
if "lsf" in args:  # the published map's files
    print(os.environ.get("PUBLISHED", ""))
if "copyto" in args and "r2:pub/map-state.tar" in args and os.environ.get("ARCHIVE_FAIL"):
    sys.exit(1)
'''
ENV = ("R2_ENDPOINT=https://r2.invalid\nR2_ACCESS_KEY_ID=key-id\n"
       "R2_SECRET_ACCESS_KEY=secret-key\n")


class PublishTests(unittest.TestCase):
    def run_script(self, script, bucket="pub", web=True, world=False, pulled=False, **env):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        app = Path(temp.name)
        (app / "scripts").mkdir()
        for name in (script, "lib.sh", "world_zip.py"):
            shutil.copy(ROOT / "scripts" / name, app / "scripts" / name)
        (app / ".env").write_text(ENV + (f"PUBLIC_WORLD_BUCKET={bucket}\n" if bucket else ""))
        if web:
            maps = app / "data/minecraft/bluemap/web/maps/world"
            maps.mkdir(parents=True)
            (maps.parents[1] / "index.html").write_text("<html>")
            (maps.parents[1] / "settings.json").write_text("{}")
            (maps / "tile.prbm.gz").write_bytes(b"tile")
            (maps.parents[1] / "sql.php").write_text("<?php")
        if pulled:
            (app / "data/minecraft/bluemap/.map-pulled").touch()
        if world:
            (app / "data/minecraft/world").mkdir(parents=True)
            (app / "data/minecraft/world/level.dat").write_bytes(b"level")
        mocks = app / "mocks"
        mocks.mkdir()
        (mocks / "docker").write_text(f"#!{sys.executable}\n" + MOCK)
        (mocks / "docker").chmod(0o755)
        log = app / "calls.jsonl"
        log.touch()
        run_env = dict(os.environ, APP_DIR=str(app), MOCK_LOG=str(log),
                       PATH=f"{mocks}:{os.environ['PATH']}", **env)
        result = subprocess.run(["bash", str(app / "scripts" / script)], env=run_env,
                                capture_output=True, text=True)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        return app, result, [call for call in calls if call["argv"][:1] == ["run"]]

    def assert_keys_by_name_only(self, run):
        # RCLONE_CONFIG=/dev/null: no config file, and no notice about a missing one.
        self.assertEqual(run["keys"], {"RCLONE_CONFIG": "/dev/null",
                                       "RCLONE_CONFIG_R2_ACCESS_KEY_ID": "key-id",
                                       "RCLONE_CONFIG_R2_SECRET_ACCESS_KEY": "secret-key",
                                       "RCLONE_CONFIG_R2_ENDPOINT": "https://r2.invalid"})
        self.assertNotIn("secret-key", " ".join(run["argv"]))
        self.assertNotIn("key-id", " ".join(run["argv"]))

    def test_publishes_the_web_map_under_map(self):
        app, result, runs = self.run_script("publish-map.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        argv = runs[0]["argv"]
        self.assertIn(f"{app}/data/minecraft/bluemap/web:/work:ro", argv)
        image = next(arg for arg in argv if arg.startswith("rclone/rclone:"))
        rclone = argv[argv.index(image) + 1:]
        # Without a pull on this VPS: copy (never sync), from the mount to map/.
        self.assertEqual(rclone[:3], ["copy", "/work", "r2:pub/map"])
        self.assertIn("sql.php", rclone)
        # The browser decompresses the tiles; a Content-Encoding header would break that.
        self.assertNotIn("Content-Encoding", " ".join(rclone))
        self.assert_keys_by_name_only(runs[0])

    def rclone(self, run):
        argv = run["argv"]
        image = next(arg for arg in argv if arg.startswith("rclone/rclone:"))
        return argv[argv.index(image) + 1:]

    def test_syncs_when_this_vps_started_from_the_published_map(self):
        # 1 stale tile of 4 published files (25%): it goes.
        published = "index.html\nsettings.json\nmaps/world/tile.prbm.gz\nmaps/world/stale.prbm.gz"
        _, result, runs = self.run_script("publish-map.sh", pulled=True, PUBLISHED=published)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.rclone(runs[0])[:2], ["lsf", "-R"])
        sync = self.rclone(runs[1])
        self.assertEqual(sync[:3], ["sync", "/work", "r2:pub/map"])
        self.assertEqual(sync[sync.index("--max-delete") + 1], "1")
        self.assertIn("1 of 4 published files are stale", result.stdout)

    def test_copies_when_too_much_would_be_deleted(self):
        published = "index.html\nmaps/world/a.prbm.gz\nmaps/world/b.prbm.gz"
        _, result, runs = self.run_script("publish-map.sh", pulled=True, PUBLISHED=published)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.rclone(runs[1])[0], "copy")
        self.assertNotIn("--max-delete", self.rclone(runs[1]))
        self.assertIn("copying without deleting", result.stderr)
        # An admin can allow it for one run.
        _, result, runs = self.run_script("publish-map.sh", pulled=True, PUBLISHED=published,
                                          MAP_MAX_DELETE_PERCENT="100")
        self.assertEqual(self.rclone(runs[1])[0], "sync")

    def test_publishes_the_same_files_as_one_archive_after_them(self):
        app, result, runs = self.run_script("publish-map.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(runs), 3)  # the files, the tar, its upload
        tar = runs[1]["argv"]
        self.assertIn(f"{app}/data/minecraft/bluemap/web:/work:ro", tar)
        self.assertIn("--user", tar)  # the archive belongs to the deploy user
        image = next(arg for arg in tar if arg.startswith("alpine:"))
        self.assertEqual(tar[tar.index(image) + 1:tar.index(image) + 4], ["tar", "-C", "/work"])
        self.assertIn("sql.php", tar)
        upload = runs[2]["argv"]
        image = next(arg for arg in upload if arg.startswith("rclone/rclone:"))
        self.assertEqual(upload[upload.index(image) + 1:upload.index(image) + 4],
                         ["copyto", "/work/map-state.tar", "r2:pub/map-state.tar"])
        self.assert_keys_by_name_only(runs[2])
        self.assertFalse((app / ".cache/map-state.tar").exists())

    def test_a_failed_archive_upload_deletes_the_old_one(self):
        _, result, runs = self.run_script("publish-map.sh", ARCHIVE_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not publish the map archive", result.stderr)
        last = runs[-1]["argv"]
        self.assertIn("deletefile", last)
        self.assertIn("r2:pub/map-state.tar", last)

    def test_skips_without_a_bucket_or_a_map(self):
        _, result, runs = self.run_script("publish-map.sh", bucket="")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not publishing the map", result.stdout)
        self.assertEqual(runs, [])
        _, result, runs = self.run_script("publish-map.sh", web=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no map to publish", result.stdout)
        self.assertEqual(runs, [])

    def test_refuses_while_the_game_runs(self):
        _, result, runs = self.run_script("publish-map.sh", GAME_RUNNING="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("the game is running", result.stderr)
        self.assertEqual(runs, [])

    def test_world_zip_upload_uses_the_shared_rclone_helper(self):
        app, result, runs = self.run_script("publish-world.sh", web=False, world=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        argv = runs[-1]["argv"]
        self.assertIn(f"{app}/.cache:/upload:ro", argv)
        self.assertIn("--user", argv)
        image = next(arg for arg in argv if arg.startswith("rclone/rclone:"))
        self.assertEqual(argv[argv.index(image) + 1:argv.index(image) + 4],
                         ["copyto", "/upload/world.zip", "r2:pub/world.zip"])
        self.assert_keys_by_name_only(runs[-1])


if __name__ == "__main__":
    unittest.main()
