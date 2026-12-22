"""bin/server orchestration tests. Every external tool is a mock; nothing real runs."""

from datetime import datetime, timedelta, timezone
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


SERVER = Path(__file__).resolve().parents[1] / "bin/server"
AGE_KEY = "AGE-SECRET-KEY-1TESTONLYNOTAREALKEY"
MOCK = r'''
import json, os, subprocess, sys, time
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
flag = lambda key: os.environ.get(key) == "1"
stdin = "" if sys.stdin.isatty() else sys.stdin.read()
with open(os.environ["MOCK_LOG"], "a") as log:
    log.write(json.dumps({"argv": [name, *args], "stdin": stdin,
                          "tf_vars": {k[7:]: v for k, v in os.environ.items() if k.startswith("TF_VAR_")
                                      and k[7:] in ("staging", "server_name", "staging_ssh_public_key",
                                                    "server_image", "baked")}}) + "\n")
command = " ".join(args)

def snapshots():
    for tag, variable in (("pre-prune", "PRE_PRUNE"), ("pre-restore", "PRE_RESTORE")):
        if f"--tag {tag}" in command:
            # Tagged snapshots: $variable, plus the one `restic tag --add` tagged.
            # Like restic, tagging rewrites the snapshot under a new ID (abd).
            tagged = json.loads(os.environ.get(variable, "[]"))
            if Path(os.environ["MOCK_LOG"] + ".tagged-" + tag).exists():
                tagged.append({"id": "abd", "time": os.environ["SNAP_TIME"]})
            print(json.dumps(tagged))
            return
    else:
        print(os.environ.get("SNAP_JSON") or json.dumps([{"id": "abc", "time": os.environ["SNAP_TIME"]}]))

if name == "sops" and args[:1] == ["exec-env"]:
    # Like sops: run the command through a shell with the "decrypted" values.
    secrets = {"TOFU_BACKEND_BUCKET": "state-bucket", "TF_VAR_hcloud_token": "decrypted"}
    if args[1].endswith("app.enc.env"):
        secrets.update(R2_ENDPOINT="https://r2.invalid", R2_BUCKET_NAME="backups",
                       R2_ACCESS_KEY_ID="r2-id", R2_SECRET_ACCESS_KEY="r2-secret",
                       RESTIC_PASSWORD="restic-secret")
    else:
        secrets.update(VAULT_ACCESS_KEY_ID="vault-id", VAULT_SECRET_ACCESS_KEY="vault-secret")
        if os.environ.get("SECRET_SERVER_NAME"):  # a secrets file that sets the name
            secrets["TF_VAR_server_name"] = os.environ["SECRET_SERVER_NAME"]
        if os.environ.get("DISCORD"):
            secrets["DISCORD_WEBHOOK_URL"] = "https://discord.com/api/webhooks/123/webhook-token"
    sys.exit(subprocess.call(["sh", "-c", args[2]], env=dict(os.environ, **secrets)))
if name == "tofu":
    if "TF_VAR_hcloud_token" not in os.environ:
        sys.exit("tofu ran without the decrypted infra secrets")
    if "init" in args:  # like tofu: remember the backend's state key in .terraform/
        chdir = next(a.split("=", 1)[1] for a in args if a.startswith("-chdir="))
        key = next((a.split("=", 2)[2] for a in args if a.startswith("-backend-config=key=")),
                   "prod/terraform.tfstate")
        Path(chdir, ".terraform").mkdir(exist_ok=True)
        Path(chdir, ".terraform/terraform.tfstate").write_text(
            json.dumps({"backend": {"type": "s3", "config": {"key": key}}}, indent=4))
    if "state" in args and os.environ.get("STATE") == "missing":
        sys.exit("Error: No state file was found")
    if "state" in args and os.environ.get("STATE") == "broken":
        sys.exit("Error: AccessDenied")
    if "state" in args and flag("VPS"):
        print("hcloud_server.minecraft")
    if "output" in args:
        print({"server_type": "cx33", "server_location": "hel1", "server_id": "123"}.get(args[-1], "192.0.2.1"))
    if "apply" in args:
        # SOLD_OUT="cx33 cpx32@fsn1 ...": Hetzner can't place these types (everywhere,
        # or only in that location). APPLY_FAIL: any other error.
        var = lambda name: next((a.split("=", 1)[1] for a in args if a.startswith(name + "=")), "")
        sold_out = os.environ.get("SOLD_OUT", "").split()
        if var("server_type") in sold_out or f"{var('server_type')}@{var('server_location')}" in sold_out:
            print("Error: error during placement (resource_unavailable, d3eda57e)", file=sys.stderr)
            sys.exit(1)
        if flag("APPLY_FAIL"):
            print("Error: invalid token", file=sys.stderr)
            sys.exit(1)
elif name == "docker":
    if "--entrypoint" in args:  # lib.sh restic(): record where it reads from
        with open(os.environ["MOCK_LOG"] + ".repos", "a") as repos:
            repos.write(f"{os.environ['RESTIC_REPOSITORY']} {os.environ['AWS_ACCESS_KEY_ID']}\n")
        if " check " in f" {command} " and flag("CHECK_FAIL"):
            sys.exit(1)
    if "ps" in args and flag("LOCAL"):
        print("minecraft-service")
    if "backup now" in command and flag("BACKUP_FAIL"):
        sys.exit(1)
    if "snapshots" in args:
        snapshots()
elif name == "tailscale" and args[:2] == ["ip", "-4"] and os.environ.get("TS_IP"):
    print(os.environ["TS_IP"])
elif name == "ssh":
    if "cloud-init status --wait" in command and os.environ.get("CLOUD_INIT_EXIT"):
        sys.exit(int(os.environ["CLOUD_INIT_EXIT"]))
    if "test -f" in command and not flag("WORLD_ON_VPS"):
        sys.exit(1)
    if "date -u +%s" in command:
        print(int(time.time()))
    if "backup now" in command and flag("BACKUP_FAIL"):
        sys.exit(1)
    if "restic" in command and " snapshots " in command + " ":
        snapshots()
    for tag in ("pre-prune", "pre-restore"):
        if f"tag --add {tag}" in command:
            Path(os.environ["MOCK_LOG"] + ".tagged-" + tag).touch()
    if "scripts/restore.sh" in command and flag("RESTORE_FAIL"):
        sys.exit(1)
    if "restic" in command and " check " in command and flag("CHECK_FAIL"):
        print("Fatal: repository contains errors")
        sys.exit(1)
    if "scripts/deploy.sh" in command:  # its phase lines, as deploy.sh prints them
        print("--- restic-restore 12s")
    if "publish-world.sh" in command and flag("PUBLISH_FAIL"):
        sys.exit(1)
    if "publish-map.sh" in command and flag("MAP_FAIL"):
        sys.exit(1)
    if "scripts/prune.sh" in command and flag("PRUNE_FAIL"):
        sys.exit(1)
elif name == "curl" and "api.hetzner.cloud" in command:
    # BASE_IMAGE_AGE: the newest mc-base snapshot is that many days old.
    path = args[-1].split("/v1", 1)[1]
    if path.startswith("/images?"):
        images = []
        if os.environ.get("BASE_IMAGE_AGE"):
            created = time.gmtime(time.time() - float(os.environ["BASE_IMAGE_AGE"]) * 86400)
            images = [{"id": 4242, "created": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", created)}]
        if "sort=" not in path:
            images.append({"id": 77, "created": "2026-01-01T00:00:00+00:00"})
        print(json.dumps({"images": images}))
    elif path.startswith("/servers/") and "actions" not in path:
        print(json.dumps({"server": {"status": "off"}}))
    elif path.endswith("/actions/create_image"):
        print(json.dumps({"image": {"id": 4243}, "action": {"id": 5}}))
    elif path.startswith("/actions/"):
        print(json.dumps({"action": {"status": "success"}}))
elif name == "git":
    if "rev-parse" in args:
        print("0123456789abcdef0123456789abcdef01234567")
    if args[:1] == ["remote"]:
        print("github")
    if "--contains" in args and not flag("UNPUSHED"):
        print("  github/dev" if flag("NOT_MAIN") else "  github/main")
elif name == "rclone":
    with open(os.environ["MOCK_LOG"] + ".rclone-config", "a") as config:
        config.write(os.environ.get("RCLONE_CONFIG", "") + "\n")
    if args[:1] == ["size"]:
        if args[-1].endswith(os.environ.get("SIZE_FAIL", "-")):
            sys.exit(1)
        print(json.dumps({"count": 3, "bytes": 1000 + len(args[-1])}))
    # whitelist.json in the web bucket, as a file beside the log (WHITELIST_JSON: what it starts with).
    store = Path(os.environ["MOCK_LOG"] + ".whitelist")
    if not store.exists() and os.environ.get("WHITELIST_JSON"):
        store.write_text(os.environ["WHITELIST_JSON"])
    if args[:1] == ["lsf"] and store.exists():
        print("whitelist.json")
    if args[:1] == ["cat"]:
        print(store.read_text())
    if args[:1] == ["rcat"]:
        store.write_text(stdin)
    if args[:1] == ["copyto"] and args[2].endswith("/storage.json"):
        Path(os.environ["MOCK_LOG"] + ".storage").write_text(Path(args[1]).read_text())
        # The VPS key is scoped to its buckets: rclone must not try CreateBucket first.
        Path(os.environ["MOCK_LOG"] + ".storage-no-check").write_text(
            os.environ.get("RCLONE_CONFIG_BACKUPS_NO_CHECK_BUCKET", ""))
elif name == "restic":
    # The native restic of the vault sync: record which keys and password it got.
    with open(os.environ["MOCK_LOG"] + ".vault-env", "a") as seen:
        seen.write(json.dumps({k: os.environ.get(k) for k in (
            "RESTIC_PASSWORD", "RESTIC_FROM_PASSWORD", "RCLONE_CONFIG_BACKUPS_ACCESS_KEY_ID",
            "RCLONE_CONFIG_VAULT_ACCESS_KEY_ID", "RCLONE_CONFIG_VAULT_SECRET_ACCESS_KEY")}) + "\n")
    if "copy" in args and flag("VAULT_COPY_FAIL"):
        sys.exit(1)
    if "forget" in args and flag("VAULT_FORGET_FAIL"):
        sys.exit(1)
'''


def iso(offset_seconds):
    """A restic-style timestamp: nanoseconds and a non-UTC offset."""
    zone = timezone(timedelta(hours=1))
    moment = datetime.now(zone) + timedelta(seconds=offset_seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.123456789+01:00")


class ServerTests(unittest.TestCase):
    def run_server(self, *argv, **flags):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / "bin").mkdir()
        (root / "infra").mkdir()
        (root / "scripts").mkdir()
        (root / "scripts/prune.sh").write_text(
            'echo "{\\"argv\\": [\\"prune.sh\\", \\"$*\\"], \\"stdin\\": \\"\\"}" >> "$MOCK_LOG"\n')
        (root / "prune").mkdir()
        (root / "prune/settings.env").write_text(
            f"AUTO_PRUNE_DAYS={flags.pop('AUTO_PRUNE_DAYS', '0')}\n"
            f"PRUNE_KEEP_SNAPSHOTS={flags.pop('PRUNE_KEEP', '2')}\n")
        shutil.copy(SERVER, root / "bin/server")
        shutil.copy(SERVER.parents[1] / "compose.yml", root / "compose.yml")
        for script in ("lib.sh", "snapshots.py", "regions.py", "test-backup.sh", "storage.py", "whitelist.py"):
            shutil.copy(SERVER.parents[1] / "scripts" / script, root / "scripts" / script)
        # Stand-in deploy script: records the settings bin/server hands it.
        (root / "scripts/deploy.sh").write_text(
            'echo "{\\"argv\\": [\\"deploy.sh\\", \\"RESTORE=$RESTORE\\"], '
            '\\"stdin\\": \\"\\", \\"source\\": \\"${RESTIC_SOURCE:-}\\", '
            '\\"backups\\": \\"${BACKUPS:-}\\"}" >> "$MOCK_LOG"\n'
            '[ "${DEPLOY_FAIL:-}" = 1 ] && exit 1\n'
            'mkdir -p data/minecraft/world && touch data/minecraft/world/level.dat\n')
        web_toml = flags.pop("WEB_TOML", None)  # web/wrangler.toml, for the Discord bot's setup
        if web_toml is not None:
            (root / "web/src/lib").mkdir(parents=True)
            (root / "web/wrangler.toml").write_text(web_toml)
            shutil.copy(SERVER.parents[1] / "web/src/lib/discord-commands.json", root / "web/src/lib")
        mocks = root / "mocks"
        mocks.mkdir()
        for name in ("tofu", "docker", "ssh", "git", "tailscale", "sops", "sleep", "curl", "rclone", "restic"):
            path = mocks / name
            path.write_text(f"#!{sys.executable}\n" + MOCK)
            path.chmod(0o755)
        key = root / "keys.txt"
        key.write_text(f"# created: test\n# public key: age1test\n{AGE_KEY}\n")
        log = root / "calls.jsonl"
        log.touch()
        env = dict(os.environ, MOCK_LOG=str(log), SOPS_AGE_KEY_FILE=str(key),
                   SNAP_TIME=iso(+60), PATH=f"{mocks}:{os.environ['PATH']}")
        for variable in ("TS_HOST", "SSH_USER", "REPO", "RESTORE", "SERVER_TYPES", "SERVER_LOCATIONS", "GITHUB_RUN_ID", "GITHUB_REPOSITORY", "BACKUP_PING_URL", "HEALTHCHECKS_API_KEY",
                         "RESTIC_SOURCE", "VAULT_BUCKET", "R2_ENDPOINT", "STAGING", "PHASE_LOG",
                         "GITHUB_STEP_SUMMARY", "TF_VAR_staging", "TF_VAR_server_name",
                         "TF_VAR_staging_ssh_public_key", "TF_VAR_server_image", "TF_VAR_baked",
                         "MC_BASE_IMAGE", "BASE_IMAGE_AGE", "WEB_BUCKET", "PUBLIC_WORLD_BUCKET", "VAULT_KEEP", "VAULT_LOCK_DAYS", "BASE_MAX_DAYS", "TS_IP", "CLOUD_INIT_EXIT", "DISCORD_BOT_TOKEN"):
            env.pop(variable, None)
        env["STAGING_KEY"] = str(root / "staging-key/id_ed25519")
        env.update({key: value for key, value in flags.items()})
        result = subprocess.run(["bash", str(root / "bin/server"), *argv], env=env,
                                capture_output=True, text=True, stdin=subprocess.DEVNULL)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        repos = Path(f"{log}.repos")
        self.log = log
        self.repos = repos.read_text().splitlines() if repos.exists() else []
        return result, calls

    @staticmethod
    def find(calls, text):
        return [i for i, call in enumerate(calls) if text in " ".join(call["argv"])]

    def test_stop_aborts_when_backup_fails(self):
        result, calls = self.run_server("stop", BACKUP_FAIL="1", VPS="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("still running", result.stderr)
        self.assertFalse(self.find(calls, "compose down"))
        self.assertFalse(self.find(calls, "destroy"))

    def test_restic_errors_are_not_tracebacks(self):
        result, _ = self.run_server("status", VPS="1", SNAP_JSON="not json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Latest backup: unknown", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_stop_keeps_the_vps_when_the_integrity_check_fails(self):
        result, calls = self.run_server("stop", VPS="1", CHECK_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("integrity check", result.stderr)
        self.assertIn("Fatal: repository contains errors", result.stderr)
        self.assertIn("the VPS is kept", result.stderr)
        self.assertLess(self.find(calls, "backup now")[0], self.find(calls, "check --read-data-subset")[0])
        self.assertFalse(self.find(calls, "destroy"))
        self.assertFalse(self.find(calls, "tailscale logout"))

    def test_stop_checks_and_publishes_side_by_side_after_down(self):
        result, calls = self.run_server("stop", VPS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        down = self.find(calls, "compose down")[0]
        destroy = self.find(calls, "destroy")[0]
        for text in ("check --read-data-subset 2%", "publish-world.sh", "publish-status.sh", "publish-map.sh"):
            self.assertLess(down, self.find(calls, text)[0], text)
            self.assertLess(self.find(calls, text)[0], destroy, text)
        # The backup container is gone: the check runs through lib.sh's restic.
        check = " ".join(calls[self.find(calls, "check --read-data-subset")[0]]["argv"])
        self.assertIn(". scripts/lib.sh && restic --retry-lock 2m check", check)
        self.assertNotIn("docker compose exec", check)

    def test_stop_copies_the_backups_into_the_vault_after_destroy(self):
        result, calls = self.run_server("stop", VPS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        vault = self.find(calls, "_vault-sync")[0]
        self.assertLess(self.find(calls, "destroy")[0], vault)
        # The vault key is only decrypted on the laptop, never sent to the VPS.
        for call in calls:
            if call["argv"][0] == "ssh":
                self.assertNotIn("VAULT", " ".join(call["argv"]) + call["stdin"])

    def test_stop_pauses_the_alert_check_after_destroy(self):
        result, calls = self.run_server("stop", VPS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(self.find(calls, "destroy")[0], self.find(calls, "_pause-alerts")[0])

    def test_pause_alerts_keeps_the_api_key_out_of_argv(self):
        url = "https://hc-ping.com/0f75a81d-70e5-43c5-b892-f33c524284f2"
        result, calls = self.run_server("_pause-alerts", BACKUP_PING_URL=url,
                                        HEALTHCHECKS_API_KEY="hcw_secretkey")
        self.assertEqual(result.returncode, 0, result.stderr)
        curl = calls[self.find(calls, "api/v3/checks/0f75a81d-70e5-43c5-b892-f33c524284f2/pause")[0]]
        self.assertNotIn("hcw_secretkey", " ".join(curl["argv"]))
        self.assertIn("X-Api-Key: hcw_secretkey", curl["stdin"])
        # Unconfigured: nothing happens.
        result, calls = self.run_server("_pause-alerts")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.find(calls, "healthchecks.io"))

    def test_vault_sync_runs_under_both_secret_files(self):
        result, calls = self.run_server("vault")
        self.assertEqual(result.returncode, 0, result.stderr)
        files = [Path(call["argv"][2]).name for call in calls if call["argv"][0] == "sops"]
        self.assertEqual(files, ["app.enc.env", "infra.enc.env"])
        self.assertIn("_vault-sync", [c for c in calls if c["argv"][0] == "sops"][-1]["argv"][3])
        # Every rclone call runs without a config file (and without its notice).
        self.assertEqual(set(Path(f"{self.log}.rclone-config").read_text().split()), {"/dev/null"})

    def test_vault_sync_copies_the_newest_snapshot_then_trims(self):
        result, calls = self.run_server("vault")
        self.assertEqual(result.returncode, 0, result.stderr)
        restic = [call["argv"] for call in calls if call["argv"][0] == "restic"]
        self.assertEqual(len(restic), 2)
        copy, forget = restic
        # Each bucket through restic's rclone backend, so each has its own key.
        self.assertEqual(copy[1:3], ["-r", "rclone:vault:cactuz-mc-vault"])
        self.assertEqual(copy[copy.index("copy"):],
                         ["copy", "--from-repo", "rclone:backups:backups",
                          "--host", "mc-backup-worker", "latest"])
        self.assertEqual(forget[1:3], ["-r", "rclone:vault:cactuz-mc-vault"])
        self.assertEqual(forget[forget.index("forget"):],
                         ["forget", "--host", "mc-backup-worker", "--keep-last", "1",
                          "--keep-within", "31d", "--prune", "--max-unused", "unlimited"])
        # Keys and the password only in the environment, never in arguments.
        for argv in restic:
            self.assertNotIn("vault-secret", " ".join(argv))
            self.assertNotIn("restic-secret", " ".join(argv))
        seen = [json.loads(line) for line in Path(f"{self.log}.vault-env").read_text().splitlines()]
        self.assertEqual(seen[0], {"RESTIC_PASSWORD": "restic-secret", "RESTIC_FROM_PASSWORD": "restic-secret",
                                   "RCLONE_CONFIG_BACKUPS_ACCESS_KEY_ID": "r2-id",
                                   "RCLONE_CONFIG_VAULT_ACCESS_KEY_ID": "vault-id",
                                   "RCLONE_CONFIG_VAULT_SECRET_ACCESS_KEY": "vault-secret"})
        # The old file-by-file trim's record goes.
        self.assertTrue(self.find(calls, "deletefile vault:cactuz-mc-vault/trim/pending.tsv"))
        # The vault no longer mirrors the backup bucket's files.
        self.assertFalse(self.find(calls, "rclone copy backups:"))

    def test_vault_sync_settings(self):
        _, calls = self.run_server("vault", VAULT_KEEP="3", VAULT_LOCK_DAYS="7")
        forget = next(c["argv"] for c in calls if c["argv"][0] == "restic" and "forget" in c["argv"])
        self.assertEqual(forget[forget.index("--keep-last"):][:4], ["--keep-last", "3", "--keep-within", "8d"])
        result, calls = self.run_server("vault", VAULT_KEEP="0")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse([c for c in calls if c["argv"][0] == "restic"])

    def test_a_failed_vault_copy_skips_the_trim_and_a_failed_trim_only_warns(self):
        result, calls = self.run_server("vault", VAULT_COPY_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.find(calls, "forget"))
        result, calls = self.run_server("vault", VAULT_FORGET_FAIL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("could not trim the vault", result.stderr)
        # From a stop, a failed copy only warns: the VPS is gone and R2 has the backup.
        result, calls = self.run_server("stop", VPS="1", VAULT_COPY_FAIL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("run 'bin/server vault' later", result.stderr)

    def test_vault_measures_every_bucket_for_the_admin_page(self):
        result, calls = self.run_server("vault", WEB_BUCKET="web-bucket", PUBLIC_WORLD_BUCKET="pub")
        self.assertEqual(result.returncode, 0, result.stderr)
        storage = json.loads(Path(f"{self.log}.storage").read_text())
        self.assertEqual([(b["role"], b["bucket"]) for b in storage["buckets"]],
                         [("backups", "backups"), ("vault", "cactuz-mc-vault"), ("world", "pub"), ("web", "web-bucket")])
        self.assertEqual(storage["buckets"][0]["objects"], 3)
        # The vault is measured with the vault key's remote, the rest with the VPS key's.
        sizes = [calls[i]["argv"][-1] for i in self.find(calls, "rclone size")]
        self.assertEqual(sizes, ["backups:backups", "vault:cactuz-mc-vault", "backups:pub", "backups:web-bucket"])
        upload = calls[self.find(calls, "/storage.json")[-1]]["argv"]
        self.assertEqual(upload[-1], "backups:web-bucket/storage.json")
        self.assertEqual(Path(f"{self.log}.storage-no-check").read_text(), "true")
        self.assertLess(self.find(calls, "restic -r")[-1], self.find(calls, "rclone size")[0])

    def test_vault_storage_report_skips_what_it_cannot_measure(self):
        result, calls = self.run_server("vault", WEB_BUCKET="web-bucket", SIZE_FAIL="cactuz-mc-vault")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("could not measure cactuz-mc-vault", result.stderr)
        storage = json.loads(Path(f"{self.log}.storage").read_text())
        self.assertEqual([b["role"] for b in storage["buckets"]], ["backups", "web"])
        # Without WEB_BUCKET there is nowhere to publish: nothing is measured.
        result, calls = self.run_server("vault")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.find(calls, "rclone size"))

    def test_stop_aborts_when_snapshot_is_stale(self):
        result, calls = self.run_server("stop", VPS="1", SNAP_TIME=iso(-3600))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no new snapshot", result.stderr)
        self.assertFalse(self.find(calls, "compose down"))
        self.assertFalse(self.find(calls, "destroy"))

    def test_stop_vps_backs_up_then_destroys(self):
        result, calls = self.run_server("stop", VPS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        backup = self.find(calls, "backup now")[0]
        down = self.find(calls, "compose down")[0]
        logout = self.find(calls, "tailscale logout")[0]
        destroy = self.find(calls, "destroy")[0]
        self.assertLess(backup, down)
        self.assertLess(down, logout)
        self.assertLess(logout, destroy)
        # The tailnet device is removed after the server is gone; a failed
        # API call (the curl mock returns nothing) only warns.
        forget = self.find(calls, "_forget-device mc-prod")[0]
        self.assertLess(destroy, forget)
        self.assertIn("could not remove mc-prod", result.stderr)

    def test_stop_publishes_the_world_after_down_and_before_destroy(self):
        result, calls = self.run_server("stop", VPS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        publish = self.find(calls, "publish-world.sh")[0]
        self.assertLess(self.find(calls, "compose down")[0], publish)
        self.assertLess(publish, self.find(calls, "destroy")[0])
        # A failed publish only warns; the VPS is still deleted.
        result, calls = self.run_server("stop", VPS="1", PUBLISH_FAIL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("could not publish world.zip", result.stderr)
        self.assertTrue(self.find(calls, "destroy"))

    def test_stop_publishes_the_map_before_destroy(self):
        result, calls = self.run_server("stop", VPS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        publish = self.find(calls, "publish-map.sh")[0]
        self.assertLess(self.find(calls, "compose down")[0], publish)
        self.assertLess(publish, self.find(calls, "destroy")[0])
        # A failed map upload only warns; the VPS is still deleted.
        result, calls = self.run_server("stop", VPS="1", MAP_FAIL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("could not publish the map", result.stderr)
        self.assertTrue(self.find(calls, "destroy"))

    def test_stop_local_never_backs_up(self):
        result, calls = self.run_server("stop", LOCAL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.find(calls, "compose down"))
        self.assertFalse(self.find(calls, "backup now"))
        self.assertFalse(self.find(calls, "destroy"))
        self.assertFalse(self.find(calls, "ssh"))
        self.assertFalse(self.find(calls, "publish-world"))
        self.assertFalse(self.find(calls, "publish-map"))
        self.assertIn("nothing is saved to R2", result.stdout)

    def test_only_the_vps_deploy_enables_backups(self):
        _, calls = self.run_server("start", "vps")
        self.assertIn("BACKUPS=1", " ".join(calls[self.find(calls, "scripts/deploy.sh")[0]]["argv"]))
        _, calls = self.run_server("start", "local")
        self.assertFalse(self.find(calls, "BACKUPS=1"))

    def test_backup_checks_only_read_vps_snapshots(self):
        _, calls = self.run_server("stop", VPS="1")
        checks = [i for i in self.find(calls, "snapshots") if calls[i]["argv"][0] != "rclone"]
        self.assertTrue(checks)
        for i in checks:
            self.assertIn("--host mc-backup-worker", " ".join(calls[i]["argv"]))

    def test_prune_backs_up_tags_and_restarts_around_the_prune(self):
        result, calls = self.run_server("prune", VPS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        order = [self.find(calls, text)[0] for text in (
            "backup now", "tag --add pre-prune abc", "compose stop", "scripts/prune.sh", "up -d --wait")]
        self.assertEqual(order, sorted(order))
        self.assertFalse(self.find(calls, "destroy"))

    def test_prune_keeps_only_the_newest_pre_prune_tags(self):
        snaps = json.dumps([{"id": f"s{n}", "time": iso(-86400 * n)} for n in range(4)])
        result, calls = self.run_server("prune", VPS="1", PRE_PRUNE=snaps)
        self.assertEqual(result.returncode, 0, result.stderr)
        untag = " ".join(calls[self.find(calls, "tag --remove pre-prune")[0]]["argv"])
        # PRUNE_KEEP_SNAPSHOTS=2 keeps the new one (abc) and s0.
        self.assertIn("s1 s2 s3", untag)
        self.assertNotIn("s0", untag)
        self.assertIn("rollbacks: abd", result.stdout)

    def test_prune_keep_zero_pins_every_pre_prune_snapshot(self):
        snaps = json.dumps([{"id": f"s{n}", "time": iso(-86400 * n)} for n in range(4)])
        result, calls = self.run_server("prune", VPS="1", PRE_PRUNE=snaps, PRUNE_KEEP="0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.find(calls, "tag --add pre-prune abc"))
        self.assertFalse(self.find(calls, "tag --remove"))

    PINNED = json.dumps([{"id": "abcdef12" + "0" * 56, "time": "2026-11-20T07:56:23Z"}])

    def test_unpin_on_the_vps(self):
        result, calls = self.run_server("unpin", "abcdef12", "--yes", VPS="1", PRE_PRUNE=self.PINNED)
        self.assertEqual(result.returncode, 0, result.stderr)
        call = calls[self.find(calls, "tag --remove pre-prune abcdef12" + "0" * 56)[0]]
        self.assertEqual(call["argv"][0], "ssh")
        self.assertIn("--host mc-backup-worker", " ".join(call["argv"]))
        self.assertIn("Unpinned abcdef12.", result.stdout)

    def test_unpin_without_a_vps_runs_from_the_laptop(self):
        result, calls = self.run_server("unpin", "abcdef12", "--yes", PRE_PRUNE=self.PINNED)
        self.assertEqual(result.returncode, 0, result.stderr)
        call = calls[self.find(calls, "tag --remove pre-prune abcdef12")[0]]
        self.assertNotEqual(call["argv"][0], "ssh")
        self.assertIn("--host mc-backup-worker", " ".join(call["argv"]))

    def test_unpin_refuses_an_id_that_is_not_pinned_in_r2(self):
        # e.g. an ID from `server backups --vault`: restic would ignore it and exit 0.
        for flags in ({}, {"VPS": "1"}):
            with self.subTest(**flags):
                result, calls = self.run_server("unpin", "c180fe7c", "--yes", PRE_PRUNE=self.PINNED, **flags)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("no pinned (pre-prune) snapshot c180fe7c", result.stderr)
                self.assertFalse(self.find(calls, "tag --remove"))

    def test_unpin_rejects_a_bad_id(self):
        result, calls = self.run_server("unpin", "latest", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.find(calls, "tag --remove"))

    def test_failed_prune_restarts_the_game(self):
        result, calls = self.run_server("prune", VPS="1", PRUNE_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertLess(self.find(calls, "scripts/prune.sh")[0], self.find(calls, "up -d --wait")[0])

    def test_real_prune_runs_only_on_the_vps(self):
        result, calls = self.run_server("prune", LOCAL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("read-only", result.stderr)
        self.assertFalse(self.find(calls, "prune.sh"))
        result, calls = self.run_server("prune", "--dry-run", LOCAL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.find(calls, "prune.sh --dry-run"))

    def test_stop_prunes_first_only_when_due(self):
        recent = json.dumps([{"id": "p", "time": iso(-86400 * 5)}])
        cases = (({"AUTO_PRUNE_DAYS": "0"}, False),
                 ({"AUTO_PRUNE_DAYS": "30", "PRE_PRUNE": recent}, False),
                 ({"AUTO_PRUNE_DAYS": "3", "PRE_PRUNE": recent}, True),
                 ({"AUTO_PRUNE_DAYS": "30"}, True))  # never pruned
        for flags, due in cases:
            with self.subTest(**flags):
                result, calls = self.run_server("stop", VPS="1", **flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(bool(self.find(calls, "scripts/prune.sh")), due)
                if due:
                    self.assertLess(self.find(calls, "scripts/prune.sh")[0],
                                    self.find(calls, "destroy")[0])

    def test_missing_state_means_no_vps_but_a_broken_read_stops(self):
        result, _ = self.run_server("status", STATE="missing")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Stopped", result.stdout)
        result, _ = self.run_server("status", STATE="broken")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not read the OpenTofu state", result.stderr)

    def test_stop_with_nothing_running_is_a_no_op(self):
        result, calls = self.run_server("stop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Nothing is running", result.stdout)
        self.assertFalse(self.find(calls, "backup now"))

    def test_a_local_test_copy_runs_beside_the_vps(self):
        result, calls = self.run_server("start", "local", VPS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("BACKUPS=1", " ".join(calls[self.find(calls, "deploy.sh")[0]]["argv"]))
        self.assertIn("The VPS keeps running", result.stdout)
        result, calls = self.run_server("start", "vps", LOCAL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.find(calls, "apply"))

    def test_stop_with_both_running_needs_a_target(self):
        result, calls = self.run_server("stop", VPS="1", LOCAL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("stop local", result.stderr)
        self.assertFalse(self.find(calls, "compose down"))
        result, calls = self.run_server("stop", "local", VPS="1", LOCAL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.find(calls, "compose down"))
        self.assertFalse(self.find(calls, "backup now"))
        self.assertFalse(self.find(calls, "destroy"))
        result, calls = self.run_server("stop", "vps", VPS="1", LOCAL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.find(calls, "destroy"))

    def test_start_vps_asks_before_running_a_commit_not_on_main(self):
        result, calls = self.run_server("start", "vps", NOT_MAIN="1")
        self.assertIn("not on main", result.stdout + result.stderr)
        self.assertIn("Aborted", result.stdout)
        self.assertFalse(self.find(calls, "apply"))

    def test_start_vps_requires_pushed_commit(self):
        result, calls = self.run_server("start", "vps", UNPUSHED="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not pushed", result.stderr)
        self.assertFalse(self.find(calls, "apply"))

    def applies(self, calls):
        return [c["argv"] for c in calls if c["argv"][0] == "tofu" and "apply" in c["argv"]]

    def placements(self, calls):
        """The type@location of each tofu apply, in order."""
        def var(argv, name):
            return next(a.split("=", 1)[1] for a in argv if a.startswith(name + "="))
        return [f"{var(a, 'server_type')}@{var(a, 'server_location')}" for a in self.applies(calls)]

    def test_start_vps_tries_the_first_type_and_location(self):
        result, calls = self.run_server("start", "vps")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.placements(calls), ["cx33@hel1"])
        self.assertIn("a cx33 in hel1", result.stdout)

    def test_start_vps_tries_other_locations_before_another_type(self):
        result, calls = self.run_server("start", "vps", SOLD_OUT="cx33@hel1 cx33@fsn1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.placements(calls), ["cx33@hel1", "cx33@fsn1", "cx33@nbg1"])
        self.assertIn("no cx33 servers available in hel1", result.stdout)
        self.assertTrue(self.find(calls, "scripts/deploy.sh"))

    def test_start_vps_falls_back_to_the_next_type(self):
        result, calls = self.run_server("start", "vps", SOLD_OUT="cx33")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.placements(calls), ["cx33@hel1", "cx33@fsn1", "cx33@nbg1", "cx43@hel1"])
        self.assertTrue(self.find(calls, "scripts/deploy.sh"))

    def test_start_vps_stops_when_everything_is_sold_out(self):
        result, calls = self.run_server("start", "vps", SOLD_OUT="cx33 cx43 cx53 cpx32")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("none of these server types", result.stderr)
        self.assertEqual(len(self.applies(calls)), 12)  # 4 types x 3 locations
        self.assertEqual(self.placements(calls)[-1], "cpx32@nbg1")
        self.assertFalse(self.find(calls, "scripts/deploy.sh"))

    def test_start_vps_tries_cpx32_last(self):
        result, calls = self.run_server("start", "vps", SOLD_OUT="cx33 cx43 cx53")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.placements(calls)[-1], "cpx32@hel1")
        self.assertEqual(len(self.applies(calls)), 10)
        self.assertTrue(self.find(calls, "scripts/deploy.sh"))

    def test_start_vps_does_not_retry_other_apply_errors(self):
        result, calls = self.run_server("start", "vps", APPLY_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("tofu apply failed", result.stderr)
        self.assertEqual(len(self.applies(calls)), 1)
        self.assertFalse(self.find(calls, "scripts/deploy.sh"))

    def test_server_types_and_locations_can_be_overridden(self):
        result, calls = self.run_server("start", "vps", SERVER_TYPES="cax21", SERVER_LOCATIONS="nbg1",
                                        SOLD_OUT="")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.placements(calls), ["cax21@nbg1"])

    def test_start_vps_publishes_the_server_type_for_the_web_app(self):
        result, calls = self.run_server("start", "vps")
        self.assertEqual(result.returncode, 0, result.stderr)
        publish = " ".join(calls[self.find(calls, "scripts/publish-status.sh")[0]]["argv"])
        self.assertIn("SERVER_TYPE=cx33 SERVER_LOCATION=hel1 SERVER_IPV4=192.0.2.1 bash scripts/publish-status.sh", publish)

    def discord_embeds(self, calls):
        posts = [c for c in calls if c["argv"][0] == "curl" and '"embeds"' in c.get("stdin", "")]
        embeds = []
        for post in posts:
            self.assertNotIn("webhook-token", " ".join(post["argv"]))  # only in curl's config file
            body = json.loads(post["stdin"])
            self.assertEqual(body["allowed_mentions"], {"parse": []})  # a post can't ping anyone
            [embed] = body["embeds"]
            self.assertRegex(embed.pop("timestamp"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            embeds.append(embed)
        return embeds

    def discord_posts(self, calls):
        return [e["title"] for e in self.discord_embeds(calls)]

    def whitelist(self):
        return json.loads(Path(f"{self.log}.whitelist").read_text())

    def test_whitelist_edits_whitelist_json_under_the_app_secrets(self):
        result, calls = self.run_server("whitelist", "add", "Notch", WEB_BUCKET="web", WHITELIST_JSON='["Alex"]')
        self.assertEqual(result.returncode, 0, result.stderr)
        [rcat] = [c for c in calls if c["argv"][:2] == ["rclone", "rcat"]]
        self.assertEqual(rcat["argv"][2], "backups:web/whitelist.json")
        self.assertEqual([Path(c["argv"][2]).name for c in calls if c["argv"][0] == "sops"], ["app.enc.env"])
        self.assertEqual(set(Path(f"{self.log}.rclone-config").read_text().split()), {"/dev/null"})

    def test_whitelist_add_remove_and_list(self):
        result, _ = self.run_server("whitelist", "add", "Notch", WEB_BUCKET="web", WHITELIST_JSON='["Alex"]')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.whitelist(), ["Alex", "Notch"])
        result, _ = self.run_server("whitelist", "remove", "alex", WEB_BUCKET="web", WHITELIST_JSON='["Alex", "Notch"]')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.whitelist(), ["Notch"])
        result, _ = self.run_server("whitelist", WEB_BUCKET="web", WHITELIST_JSON='["b", "A"]')
        self.assertEqual((result.returncode, result.stdout), (0, "A\nb\n"))

    def test_whitelist_refuses_bad_edits_and_writes_nothing(self):
        for argv, flags in ((("add", "no spaces"), {"WHITELIST_JSON": '["Alex"]'}),
                            (("remove", "Alex"), {"WHITELIST_JSON": '["Alex"]'}),  # never empty
                            (("add", "Notch"), {}),  # no whitelist.json
                            (("seed",), {"WHITELIST_JSON": '["Alex"]'}),  # gone with MC_WHITELIST
                            (("add",), {"WHITELIST_JSON": '["Alex"]'})):
            with self.subTest(argv=argv):
                result, calls = self.run_server("whitelist", *argv, WEB_BUCKET="web", **flags)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse([c for c in calls if c["argv"][:2] == ["rclone", "rcat"]])

    def test_whitelist_apply_runs_the_apply_script_on_the_vps(self):
        result, calls = self.run_server("whitelist", "apply", VPS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        [ssh] = [c for c in calls if c["argv"][0] == "ssh" and "whitelist-apply.sh" in " ".join(c["argv"])]
        self.assertIn("cd ~/app && bash scripts/whitelist-apply.sh", " ".join(ssh["argv"]))

    def test_whitelist_apply_without_a_vps_does_nothing(self):
        result, calls = self.run_server("whitelist", "apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("applies at the next start", result.stdout)
        self.assertFalse([c for c in calls if c["argv"][0] == "ssh"])

    DISCORD_IDS = 'DISCORD_APP_ID = "123"            # comment\nDISCORD_GUILD_ID = "456"\n'

    def test_discord_commands_are_registered_in_the_guild_with_the_token_kept_out_of_argv(self):
        result, calls = self.run_server("_discord-register", WEB_TOML=self.DISCORD_IDS,
                                        DISCORD_BOT_TOKEN="bot.token-secret")
        self.assertEqual(result.returncode, 0, result.stderr)
        [put] = [c for c in calls if c["argv"][0] == "curl"]
        argv = " ".join(put["argv"])
        self.assertIn("https://discord.com/api/v10/applications/123/guilds/456/commands", argv)
        self.assertIn("-X PUT", argv)
        self.assertIn("discord-commands.json", argv)
        self.assertNotIn("bot.token-secret", argv)  # only in curl's config file

    def test_discord_commands_need_the_ids_and_are_skipped_without_a_token(self):
        result, calls = self.run_server("_discord-register", WEB_TOML='DISCORD_APP_ID = ""\nDISCORD_GUILD_ID = ""\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([c for c in calls if c["argv"][0] == "curl"], [])
        result, _ = self.run_server("_discord-register", WEB_TOML='DISCORD_APP_ID = ""\nDISCORD_GUILD_ID = ""\n',
                                    DISCORD_BOT_TOKEN="t")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DISCORD_APP_ID", result.stderr)

    def test_start_vps_posts_to_discord(self):
        result, calls = self.run_server("start", "vps", DISCORD="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.discord_embeds(calls), [{
            "title": "🟢 The server is up", "color": 0x57f287, "description": "Join at `mc.cactuz.dev`",
            "fields": [{"name": "Hardware", "value": "CX33 in hel1", "inline": True},
                       {"name": "Run", "value": "From the laptop", "inline": True}]}])

    def test_failed_start_posts_the_error_with_the_run_log(self):
        result, calls = self.run_server("start", "vps", DISCORD="1", APPLY_FAIL="1",
                                        GITHUB_RUN_ID="42", GITHUB_REPOSITORY="o/r")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.discord_embeds(calls), [{
            "title": "⚠️ The server start failed", "color": 0xed4245, "description": "tofu apply failed",
            "fields": [{"name": "Run", "value": "[GitHub log](https://github.com/o/r/actions/runs/42)", "inline": True}]}])

    def test_stop_posts_to_discord(self):
        result, calls = self.run_server("stop", VPS="1", DISCORD="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.discord_embeds(calls), [{
            "title": "🔴 The server is stopped", "color": 0x99aab5, "description": "The world is backed up.",
            "fields": [{"name": "Run", "value": "From the laptop", "inline": True}]}])

    def test_failed_stop_posts_to_discord(self):
        result, calls = self.run_server("stop", BACKUP_FAIL="1", VPS="1", DISCORD="1")
        self.assertNotEqual(result.returncode, 0)
        posts = self.discord_posts(calls)
        self.assertEqual(len(posts), 1)
        self.assertTrue(posts[0].startswith("⚠️ The server stop failed"), posts)

    def test_no_discord_post_without_a_webhook(self):
        result, calls = self.run_server("start", "vps")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.discord_posts(calls), [])

    def test_start_vps_sends_age_key_only_on_stdin(self):
        result, calls = self.run_server("start", "vps")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.find(calls, "apply"))
        deploy = calls[self.find(calls, "scripts/deploy.sh")[0]]
        self.assertIn("RESTORE=latest", " ".join(deploy["argv"]))
        self.assertEqual(deploy["stdin"].strip(), AGE_KEY)
        for call in calls:
            self.assertNotIn(AGE_KEY, " ".join(call["argv"]))

    def test_start_local_restores_latest(self):
        result, calls = self.run_server("start", "local")
        self.assertEqual(result.returncode, 0, result.stderr)
        deploy = calls[self.find(calls, "deploy.sh")[0]]["argv"]
        self.assertEqual(deploy, ["deploy.sh", "RESTORE=latest"])

    def test_existing_vps_restores_only_without_a_world(self):
        for world, expected in (("1", "RESTORE=''"), ("", "RESTORE=latest")):
            with self.subTest(world_on_vps=bool(world)):
                result, calls = self.run_server("start", "vps", VPS="1", WORLD_ON_VPS=world)
                self.assertEqual(result.returncode, 0, result.stderr)
                deploy = calls[self.find(calls, "scripts/deploy.sh")[0]]
                self.assertIn(expected + " ", " ".join(deploy["argv"]) + " ")

    def test_cloud_init_wait_is_a_separate_session(self):
        _, calls = self.run_server("start", "vps")
        wait = self.find(calls, "cloud-init status --wait")[0]
        deploy = self.find(calls, "scripts/deploy.sh")[0]
        self.assertLess(wait, deploy)
        self.assertNotIn("cloud-init", " ".join(calls[deploy]["argv"]))

    def test_restart_in_same_place_does_not_restore(self):
        result, calls = self.run_server("start", "local", LOCAL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        deploy = calls[self.find(calls, "deploy.sh")[0]]["argv"]
        self.assertIn("RESTORE=", deploy)

    def test_tofu_gets_secrets_only_through_sops(self):
        result, calls = self.run_server("tofu", "plan")
        self.assertEqual(result.returncode, 0, result.stderr)
        init = next(c["argv"] for c in calls if c["argv"][0] == "tofu" and "init" in c["argv"])
        self.assertIn("-backend-config=bucket=state-bucket", init)
        self.assertTrue(self.find(calls, "plan"))
        for call in calls:
            if call["argv"][0] == "sops":
                self.assertEqual(call["argv"][1:3], ["exec-env", call["argv"][2]])
                self.assertTrue(call["argv"][2].endswith("secrets/infra.enc.env"))

    # --- Staging and phase timings (docs/performance.md) ---------------------

    def test_start_staging_is_its_own_read_only_silent_vps(self):
        result, calls = self.run_server("start", "staging", DISCORD="1", NOT_MAIN="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        init = next(c["argv"] for c in calls if c["argv"][0] == "tofu" and "init" in c["argv"])
        self.assertIn("-backend-config=key=staging/terraform.tfstate", init)
        apply = calls[self.find(calls, "apply")[0]]
        self.assertEqual(apply["tf_vars"]["staging"], "true")
        self.assertEqual(apply["tf_vars"]["server_name"], "mc-staging")
        self.assertTrue(apply["tf_vars"]["staging_ssh_public_key"].startswith("ssh-ed25519 "))
        deploy = " ".join(calls[self.find(calls, "scripts/deploy.sh")[0]]["argv"])
        self.assertIn("deployer@mc-staging", deploy)
        self.assertIn("BACKUPS=''", deploy)  # read-only toward R2
        self.assertIn("RESTORE=latest", deploy)
        for text in ("publish-status.sh", "publish-world.sh", "BACKUPS=1"):
            self.assertFalse(self.find(calls, text), text)
        self.assertEqual(self.discord_posts(calls), [])
        self.assertNotIn("Run it on the VPS", result.stdout)  # no main check
        for call in calls:
            if call["argv"][0] == "ssh":
                self.assertIn("deployer@mc-staging", call["argv"])

    def test_stop_staging_deletes_it_without_backups(self):
        result, calls = self.run_server("stop", "staging", VPS="1", DISCORD="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        down = self.find(calls, "compose down")[0]
        destroy = self.find(calls, "destroy")[0]
        self.assertLess(down, destroy)
        self.assertEqual(calls[destroy]["tf_vars"]["server_name"], "mc-staging")
        for text in ("backup now", "check", "publish-", "_forget-device", "_pause-alerts",
                     "_vault-sync", "rclone", "restic copy"):
            self.assertFalse(self.find(calls, text), text)
        self.assertEqual(self.discord_posts(calls), [])

    def test_tofu_refuses_a_state_that_does_not_match_the_mode(self):
        # The real VPS's state is initialised with its key explicitly.
        _, calls = self.run_server("tofu", "plan")
        init = next(c["argv"] for c in calls if c["argv"][0] == "tofu" and "init" in c["argv"])
        self.assertIn("-backend-config=key=prod/terraform.tfstate", init)
        # Staging only runs as mc-staging, even if a secrets file sets another name.
        result, calls = self.run_server("tofu", "plan", STAGING="1", SECRET_SERVER_NAME="mc-prod")
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = calls[self.find(calls, "plan")[0]]
        self.assertEqual(plan["tf_vars"]["server_name"], "mc-staging")
        self.assertEqual(plan["tf_vars"]["staging"], "true")
        result, calls = self.run_server("tofu", "state", "list", STAGING="1")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_backend_guard_refuses_the_wrong_state(self):
        # A .terraform/ left initialised with the other state is refused.
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        infra = Path(temp.name, "infra/.terraform")
        infra.mkdir(parents=True)
        (infra / "terraform.tfstate").write_text('{"backend": {"config": {"key": "prod/terraform.tfstate"}}}')
        shutil.copytree(SERVER.parents[1] / "scripts", Path(temp.name, "scripts"))
        Path(temp.name, "bin").mkdir()
        shutil.copy(SERVER, Path(temp.name, "bin/server"))
        env = dict(os.environ, STAGING="1", TF_VAR_server_name="mc-staging", TF_VAR_staging="true")
        result = subprocess.run(["bash", str(Path(temp.name, "bin/server")), "_tofu", "plan"],
                                env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not initialised with staging/terraform.tfstate", result.stderr)

    def test_start_and_stop_record_their_phases(self):
        timings = Path(tempfile.mkdtemp()) / "timings"
        self.addCleanup(shutil.rmtree, timings.parent)
        result, _ = self.run_server("start", "vps", PHASE_LOG=str(timings))
        self.assertEqual(result.returncode, 0, result.stderr)
        names = [line.split()[0] for line in timings.read_text().splitlines()]
        for name in ("tofu-apply", "tailnet", "cloud-init", "deploy", "restic-restore", "publish-status"):
            self.assertIn(name, names)
        self.assertIn("restic-restore 12", timings.read_text().splitlines())
        timings.unlink()
        result, _ = self.run_server("stop", VPS="1", PHASE_LOG=str(timings))
        self.assertEqual(result.returncode, 0, result.stderr)
        names = [line.split()[0] for line in timings.read_text().splitlines()]
        self.assertEqual(names[:2], ["backup", "down"])
        self.assertEqual(sorted(names[2:6]), ["check", "map", "publish-status", "world-zip"])  # side by side
        self.assertEqual(names[6:], ["destroy"])

    def test_phases_go_to_the_github_step_summary(self):
        summary = Path(tempfile.mkdtemp()) / "summary"
        self.addCleanup(shutil.rmtree, summary.parent)
        result, _ = self.run_server("stop", VPS="1", GITHUB_STEP_SUMMARY=str(summary))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(summary.read_text(), r"(?m)^\| backup \| \d+s \|$")

    # --- The pre-built image ---------------------------------------------------

    def test_a_new_vps_starts_from_a_recent_base_image(self):
        result, calls = self.run_server("start", "vps", BASE_IMAGE_AGE="3")
        self.assertEqual(result.returncode, 0, result.stderr)
        apply = calls[self.find(calls, "apply")[0]]
        self.assertEqual(apply["tf_vars"].get("server_image"), "4242")
        self.assertEqual(apply["tf_vars"].get("baked"), "true")
        for call in calls:  # the Hetzner token never appears in arguments
            self.assertNotIn("decrypted", " ".join(call["argv"]))

    def test_an_old_or_missing_base_image_falls_back_to_debian(self):
        for flags in ({"BASE_IMAGE_AGE": "20"}, {}, {"BASE_IMAGE_AGE": "1", "MC_BASE_IMAGE": "none"}):
            with self.subTest(**flags):
                result, calls = self.run_server("start", "vps", **flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                apply = calls[self.find(calls, "apply")[0]]
                self.assertNotIn("server_image", apply["tf_vars"])

    def test_image_builds_on_a_staging_vps_snapshots_and_deletes_it(self):
        result, calls = self.run_server("image")
        self.assertEqual(result.returncode, 0, result.stderr)
        apply = calls[self.find(calls, "apply")[0]]
        self.assertEqual(apply["tf_vars"]["server_name"], "mc-staging")
        self.assertNotIn("server_image", apply["tf_vars"])  # always from debian-13
        pull = " ".join(calls[self.find(calls, "docker pull")[0]]["argv"])
        for image in ("itzg/minecraft-server:", "itzg/mc-backup:", "alpine:", "eclipse-temurin:", "rclone/rclone:"):
            self.assertIn(image, pull)
        clean = self.find(calls, "cloud-init clean")[0]
        snapshot = self.find(calls, "create_image")[0]
        self.assertIn("--machine-id", " ".join(calls[clean]["argv"]))
        body = json.loads(calls[snapshot]["argv"][calls[snapshot]["argv"].index("--data-binary") + 1])
        self.assertEqual(body["labels"]["mc-base"], "1")
        destroy = self.find(calls, "destroy")[0]
        self.assertLess(clean, snapshot)
        self.assertLess(snapshot, destroy)
        delete = [calls[i]["argv"] for i in self.find(calls, "DELETE")]
        self.assertEqual([argv[-1].rsplit("/", 1)[1] for argv in delete], ["77"])  # older ones go
        self.assertIn("mc-base snapshot 4243", result.stdout)

    def test_weekly_image_rebuilds_only_after_play(self):
        day = 86400
        cases = [
            # (last backup, image age in days, built?, deleted?, message)
            (-2 * day, None, True, False, "ran 2 day(s) ago; rebuilding"),
            (-2 * day, "8", True, False, "rebuilding"),
            (-2 * day, "3", False, False, "only 3 day(s) old; keeping it"),
            (-10 * day, "8", False, False, "nothing to do"),
            (-40 * day, "35", False, True, "deleting the image"),
            (-40 * day, None, False, False, "nothing to do"),
        ]
        for backup, age, built, deleted, message in cases:
            with self.subTest(backup=backup, age=age):
                flags = {"SNAP_TIME": iso(backup)}
                if age:
                    flags["BASE_IMAGE_AGE"] = age
                result, calls = self.run_server("image", "--if-played", **flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(message, result.stdout)
                self.assertEqual(bool(self.find(calls, "apply")), built)
                self.assertEqual(bool(self.find(calls, "DELETE")) and not built, deleted)
                # The last play comes from the VPS backups, read without a lock.
                self.assertTrue(self.find(calls, "--no-lock snapshots --host mc-backup-worker"))

    def test_github_reaches_a_vps_by_name_and_by_tailnet_address(self):
        workflows = SERVER.parents[1] / ".github/workflows"
        self.assertIn("Host mc-prod 100.*", (workflows / "server.yml").read_text())
        image = (workflows / "image.yml").read_text()
        self.assertIn("Host mc-staging 100.*", image)
        self.assertIn("bin/server image --if-played", image)  # the weekly run checks first

    def test_image_refuses_while_staging_runs(self):
        result, calls = self.run_server("image", VPS="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.find(calls, "apply"))

    def test_a_running_vps_never_changes_its_image(self):
        main = (SERVER.parents[1] / "infra/main.tf").read_text()
        self.assertRegex(main, r"ignore_changes = \[[^]]*\bimage\b")

    def test_a_new_vps_is_reached_by_its_tailnet_address(self):
        result, calls = self.run_server("start", "vps", TS_IP="100.64.0.7")
        self.assertEqual(result.returncode, 0, result.stderr)
        ssh = [call["argv"] for call in calls if call["argv"][0] == "ssh"]
        self.assertTrue(ssh)
        for argv in ssh:
            self.assertIn("deployer@100.64.0.7", argv)
        # Without an answer from Tailscale, the name.
        _, calls = self.run_server("start", "vps")
        self.assertIn("deployer@mc-prod", next(c["argv"] for c in calls if c["argv"][0] == "ssh"))

    def test_cloud_init_recoverable_errors_only_warn(self):
        result, calls = self.run_server("start", "vps", CLOUD_INIT_EXIT="2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("recoverable errors", result.stderr)
        self.assertTrue(self.find(calls, "scripts/deploy.sh"))
        result, calls = self.run_server("start", "vps", CLOUD_INIT_EXIT="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cloud-init failed", result.stderr)
        self.assertFalse(self.find(calls, "scripts/deploy.sh"))

    def test_unknown_command_shows_usage(self):
        result, _ = self.run_server("launch")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("bin/server start local", result.stderr)

    # --- Backups from the laptop (read-only) ---------------------------------

    SECRET_VALUES = ("r2-secret", "restic-secret", "vault-secret", "decrypted")

    def assert_no_secrets_in_argv(self, calls):
        for call in calls:
            for value in self.SECRET_VALUES:
                self.assertNotIn(value, " ".join(call["argv"]))

    def assert_laptop_only(self, calls):
        """Read-only from the laptop: no VPS, no OpenTofu, nothing that writes."""
        for text in ("ssh", "apply", "destroy", "backup now", "tag --add", "rclone", "deploy.sh"):
            self.assertFalse(self.find(calls, text), text)

    def test_backups_lists_vps_snapshots_without_a_lock(self):
        result, calls = self.run_server("backups")
        self.assertEqual(result.returncode, 0, result.stderr)
        listing = " ".join(calls[self.find(calls, "--entrypoint restic")[0]]["argv"])
        self.assertIn("--no-lock snapshots --host mc-backup-worker --compact", listing)
        self.assertEqual(self.repos, ["s3:https://r2.invalid/backups r2-id"])
        self.assertEqual([Path(c["argv"][2]).name for c in calls if c["argv"][0] == "sops"], ["app.enc.env"])
        self.assert_laptop_only(calls)
        self.assert_no_secrets_in_argv(calls)

    def test_backups_vault_reads_the_vault_with_its_keys(self):
        result, calls = self.run_server("backups", "--vault")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("the vault (cactuz-mc-vault)", result.stdout)
        self.assertEqual(self.repos, ["s3:https://r2.invalid/cactuz-mc-vault vault-id"])
        self.assert_laptop_only(calls)
        self.assert_no_secrets_in_argv(calls)
        result, _ = self.run_server("backups", "--bogus")
        self.assertNotEqual(result.returncode, 0)

    def test_check_reads_a_share_of_the_data_without_writing(self):
        for argv, percent in ((("check",), "5%"), (("check", "25"), "25%"), (("check", "2.5"), "2.5%")):
            with self.subTest(argv=argv):
                result, calls = self.run_server(*argv)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Backup check passed", result.stdout)
                check = " ".join(calls[self.find(calls, " check ")[0]]["argv"])
                self.assertIn(f"--no-lock check --read-data-subset {percent}", check)
                for i in self.find(calls, "--entrypoint restic"):
                    self.assertIn("--no-lock", calls[i]["argv"])
                self.assert_laptop_only(calls)
                self.assert_no_secrets_in_argv(calls)

    def test_check_vault_and_failures(self):
        result, calls = self.run_server("check", "10", "--vault")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.repos)
        self.assertEqual(set(self.repos), {"s3:https://r2.invalid/cactuz-mc-vault vault-id"})
        result, _ = self.run_server("check", CHECK_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Backup check passed", result.stdout)
        for bad in ("abc", "0", "150", "5%"):
            with self.subTest(percent=bad):
                result, calls = self.run_server("check", bad)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.find(calls, " check "))

    def test_drill_restores_from_the_vault_checks_and_stops(self):
        result, calls = self.run_server("drill")
        self.assertEqual(result.returncode, 0, result.stderr)
        deploy = calls[self.find(calls, "deploy.sh")[0]]
        self.assertEqual(deploy["argv"], ["deploy.sh", "RESTORE=latest"])
        self.assertEqual((deploy["source"], deploy["backups"]), ("vault", ""))
        self.assertLess(self.find(calls, "deploy.sh")[0], self.find(calls, "compose down")[0])
        self.assertIn("Drill passed", result.stdout)
        self.assert_no_secrets_in_argv(calls)
        for text in ("ssh", "apply", "destroy", "backup now", "rclone"):
            self.assertFalse(self.find(calls, text), text)
        _, calls = self.run_server("drill", "abc123")
        self.assertEqual(calls[self.find(calls, "deploy.sh")[0]]["argv"], ["deploy.sh", "RESTORE=abc123"])

    def test_drill_failure_stops_the_copy_and_fails(self):
        result, calls = self.run_server("drill", DEPLOY_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("drill failed", result.stderr)
        self.assertTrue(self.find(calls, "compose down"))
        result, calls = self.run_server("drill", LOCAL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.find(calls, "deploy.sh"))
        result, calls = self.run_server("drill", "../etc")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.find(calls, "deploy.sh"))

    # --- Restores ------------------------------------------------------------

    def test_restore_on_the_vps_takes_a_safety_backup_first(self):
        result, calls = self.run_server("restore", "ab", "--yes", VPS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        order = [self.find(calls, text)[0] for text in (
            "--json --host mc-backup-worker",  # the ID is resolved among VPS snapshots
            "backup now", "tag --add pre-restore abc", "scripts/restore.sh world abc --yes")]
        self.assertEqual(order, sorted(order))
        run = " ".join(calls[order[-1]]["argv"])
        # Under the deploy lock, with the backup container stopped and recreated.
        self.assertIn("flock", run)
        self.assertLess(run.index("compose stop backup"), run.index("restore.sh"))
        self.assertLess(run.index("restore.sh"), run.index("--force-recreate"))
        self.assertIn("Safety backup: abd", result.stdout)
        self.assertFalse(self.find(calls, "destroy"))

    def test_restore_asks_first_and_refuses_unknown_snapshots(self):
        result, calls = self.run_server("restore", "abc", VPS="1")  # no tty, no --yes
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Aborted", result.stdout)
        self.assertFalse(self.find(calls, "backup now"))
        self.assertFalse(self.find(calls, "restore.sh"))
        for snapshot in ("ff00", "not-hex"):
            with self.subTest(snapshot=snapshot):
                result, calls = self.run_server("restore", snapshot, "--yes", VPS="1")
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.find(calls, "backup now"))
                self.assertFalse(self.find(calls, "restore.sh"))
        result, _ = self.run_server("restore", VPS="1")
        self.assertNotEqual(result.returncode, 0)

    def test_failed_safety_backup_or_restore_stops(self):
        result, calls = self.run_server("restore", "abc", "--yes", VPS="1", BACKUP_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.find(calls, "restore.sh"))
        result, calls = self.run_server("restore", "abc", "--yes", VPS="1", RESTORE_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Safety backup: abd", result.stderr)

    def test_restore_without_a_vps_starts_a_read_only_local_copy(self):
        for flags in ({}, {"LOCAL": "1"}):
            with self.subTest(**flags):
                result, calls = self.run_server("restore", "abc123", **flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                deploy = calls[self.find(calls, "deploy.sh")[0]]
                self.assertEqual(deploy["argv"], ["deploy.sh", "RESTORE=abc123"])
                self.assertEqual(deploy["backups"], "")
                for text in ("ssh", "backup now", "tag --add", "apply"):
                    self.assertFalse(self.find(calls, text), text)

    def test_region_restore_on_the_vps(self):
        result, calls = self.run_server("restore", "abc", "--region", "nether", "-1", "511", "1", "--yes",
                                        VPS="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(self.find(calls, "tag --add pre-restore")[0], self.find(calls, "restore.sh regions")[0])
        run = " ".join(calls[self.find(calls, "restore.sh regions")[0]]["argv"])
        folder = "world/dimensions/minecraft/the_nether/region"
        # Blocks -2..0 x 510..512: regions -1 and 0 on both axes.
        for name in ("r.-1.0.mca", "r.-1.1.mca", "r.0.0.mca", "r.0.1.mca"):
            self.assertIn(f"{folder}/{name}", run)
        self.assertEqual(run.count(".mca"), 4)
        self.assertIn("compose stop backup", run)
        self.assertIn("Restored 4 region file(s)", result.stdout)

    def test_region_restore_needs_the_vps_and_valid_coordinates(self):
        result, calls = self.run_server("restore", "abc", "--region", "overworld", "0", "0", "--yes")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("runs on the VPS", result.stderr)
        self.assertFalse(self.find(calls, "deploy.sh"))
        for region in (("moon", "0", "0"), ("end", "1.5", "0"), ("end", "0")):
            with self.subTest(region=region):
                result, calls = self.run_server("restore", "abc", "--region", *region, "--yes", VPS="1")
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.find(calls, "backup now"))

    def test_rollback_on_the_vps_restores_the_newest_safety_backup(self):
        safety = json.dumps([{"id": "5afe02", "time": iso(-60)}, {"id": "5afe01", "time": iso(-7200)}])
        result, calls = self.run_server("rollback", "--yes", VPS="1", PRE_RESTORE=safety)
        self.assertEqual(result.returncode, 0, result.stderr)
        # A new safety backup first, so the rollback can be undone too.
        self.assertLess(self.find(calls, "tag --add pre-restore abc")[0],
                        self.find(calls, "restore.sh world 5afe02 --yes")[0])
        self.assertFalse(self.find(calls, "5afe01"))

    def test_rollback_without_a_vps_starts_it_from_the_safety_backup(self):
        safety = json.dumps([{"id": "5afe02", "time": iso(-60)}])
        result, calls = self.run_server("rollback", "--yes", PRE_RESTORE=safety)
        self.assertEqual(result.returncode, 0, result.stderr)
        listing = " ".join(calls[self.find(calls, "--entrypoint restic")[0]]["argv"])
        self.assertIn("--no-lock snapshots --tag pre-restore --host mc-backup-worker", listing)
        self.assertTrue(self.find(calls, "apply"))
        deploy = " ".join(calls[self.find(calls, "scripts/deploy.sh")[0]]["argv"])
        self.assertIn("RESTORE=5afe02", deploy)
        self.assert_no_secrets_in_argv(calls)

    def test_rollback_refuses_without_a_safety_backup_or_locally(self):
        result, calls = self.run_server("rollback", "--yes", VPS="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no safety backup", result.stderr)
        self.assertFalse(self.find(calls, "backup now"))
        result, calls = self.run_server("rollback", "--yes", LOCAL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.find(calls, "deploy.sh"))
        safety = json.dumps([{"id": "5afe02", "time": iso(-60)}])
        result, calls = self.run_server("rollback", PRE_RESTORE=safety)  # not confirmed
        self.assertIn("Aborted", result.stdout)
        self.assertFalse(self.find(calls, "apply"))

    def test_restores_stay_off_github(self):
        # The workflow offers only start, stop and the whitelist apply, and runs nothing else.
        workflow = (SERVER.parents[1] / ".github/workflows/server.yml").read_text()
        self.assertIn("options: [start, stop, whitelist]", workflow)
        self.assertEqual(re.findall(r"set -- ([a-z ]+) ;;", workflow), ["start vps", "stop", "whitelist apply"])
        for command in ("rollback", "drill", "restore <", "set -- restore", "backups"):
            self.assertNotIn(command, workflow)

    def test_usage_lists_the_backup_commands(self):
        result, _ = self.run_server("help")
        for command in ("backups", "check", "drill", "restore <id>", "--region", "rollback", "tofu <args>"):
            self.assertIn(command, result.stdout)


if __name__ == "__main__":
    unittest.main()
