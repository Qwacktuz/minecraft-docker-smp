"""scripts/whitelist-apply.sh with docker mocked: what it sends over RCON."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

APPLY = Path(__file__).resolve().parents[1] / "scripts/whitelist-apply.sh"
DOCKER = r'''
import json, os, sys
args = sys.argv[1:]
with open(os.environ["MOCK_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
if args[:2] == ["compose", "ps"]:
    if os.environ.get("GAME_DOWN") != "1":
        print("minecraft-service")
elif "cat" in args:
    assert "RCLONE_CONFIG_R2_SECRET_ACCESS_KEY" in os.environ  # by name, never in argv
    if os.environ.get("R2_FAIL") == "1":
        sys.exit(1)
    print(os.environ["WANTED"])
'''


class WhitelistApplyTests(unittest.TestCase):
    def run_apply(self, wanted='["Alex", "Notch"]', game=({"uuid": "1", "name": "alex"}, {"uuid": "2", "name": "Griefer"}),
                  env_file="WEB_BUCKET=web\nR2_ENDPOINT=e\nR2_ACCESS_KEY_ID=k\nR2_SECRET_ACCESS_KEY=s\nMC_WHITELIST=old\n", **extra):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / "bin").mkdir()
        docker = root / "bin/docker"
        docker.write_text(f"#!{sys.executable}\n" + DOCKER)
        docker.chmod(0o755)
        (root / "data/minecraft").mkdir(parents=True)
        (root / "data/minecraft/whitelist.json").write_text(json.dumps(list(game)))
        (root / ".env").write_text(env_file)
        log = root / "docker.jsonl"
        log.touch()
        env = dict(os.environ, APP_DIR=str(root), MOCK_LOG=str(log), WANTED=wanted,
                   PATH=f"{root / 'bin'}:{os.environ['PATH']}")
        env.update(extra)
        result = subprocess.run(["bash", str(APPLY)], env=env, capture_output=True, text=True)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        rcon = [c[-1] for c in calls if "rcon-cli" in c]
        return root, result, rcon

    def test_sends_only_the_differences(self):
        root, result, rcon = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(rcon, ["whitelist add Notch", "whitelist remove Griefer"])
        self.assertIn("MC_WHITELIST=Alex,Notch", (root / ".env").read_text())
        self.assertNotIn("MC_WHITELIST=old", (root / ".env").read_text())
        self.assertEqual((root / ".env").stat().st_mode & 0o777, 0o600)

    def test_nothing_to_do(self):
        _, result, rcon = self.run_apply(wanted='["alex", "Griefer"]')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(rcon, [])
        self.assertIn("0 change(s)", result.stdout)

    def test_refuses_without_touching_the_game(self):
        for extra in ({"GAME_DOWN": "1"}, {"R2_FAIL": "1"}, {"WANTED": "[]"}, {"WANTED": '["bad name"]'}):
            with self.subTest(**extra):
                root, result, rcon = self.run_apply(**extra)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(rcon, [])
                self.assertIn("MC_WHITELIST=old", (root / ".env").read_text())


if __name__ == "__main__":
    unittest.main()
