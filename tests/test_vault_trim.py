"""scripts/vault_trim.py: which vault files may go, and when it refuses."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import vault_trim  # noqa: E402

DAY = 86400
NOW = 1_800_000_000
SOURCE = ["config", "keys/k", "data/aa/keep", "index/i2", "snapshots/s2"]
VAULT = SOURCE + ["data/bb/gone", "index/i1", "snapshots/s1"]


class PlanTests(unittest.TestCase):
    def test_records_files_gone_from_the_backups_without_deleting(self):
        pending, delete = vault_trim.plan(SOURCE, VAULT, {}, NOW)
        self.assertEqual(delete, [])
        self.assertEqual(pending, {"data/bb/gone": NOW, "index/i1": NOW, "snapshots/s1": NOW})

    def test_deletes_only_after_the_grace_period_and_keeps_the_first_sighting(self):
        seen = {"data/bb/gone": NOW - 61 * DAY, "index/i1": NOW - 59 * DAY}
        pending, delete = vault_trim.plan(SOURCE, VAULT, seen, NOW)
        self.assertEqual(delete, ["data/bb/gone"])
        self.assertEqual(pending, {"index/i1": NOW - 59 * DAY, "snapshots/s1": NOW})

    def test_a_file_back_in_the_backups_leaves_the_record(self):
        pending, _ = vault_trim.plan(SOURCE + ["index/i1"], VAULT, {"index/i1": NOW - 10 * DAY}, NOW)
        self.assertNotIn("index/i1", pending)

    def test_never_trims_config_or_keys(self):
        source = ["config", "keys/new", "data/aa/keep", "snapshots/s2"]
        vault = ["config", "keys/old", "data/aa/keep"]
        pending, delete = vault_trim.plan(source, vault, {"keys/old": 0}, NOW)
        self.assertEqual((pending, delete), ({}, []))

    def test_refuses_when_the_backups_look_wiped(self):
        for source in ([], ["config"], ["config", "keys/k", "data/x"], ["keys/k", "data/x", "snapshots/s"]):
            with self.subTest(source=source), self.assertRaises(ValueError):
                vault_trim.plan(source, VAULT, {}, NOW)

    def test_refuses_to_delete_most_of_the_data_at_once(self):
        vault = SOURCE + [f"data/old/{n}" for n in range(3)]
        seen = {f"data/old/{n}": NOW - 90 * DAY for n in range(3)}
        with self.assertRaises(ValueError):
            vault_trim.plan(SOURCE, vault, seen, NOW)  # 3 of 4 data files
        _, delete = vault_trim.plan(SOURCE, vault, seen, NOW, max_percent=100)
        self.assertEqual(len(delete), 3)

    def test_the_grace_period_must_outlast_the_bucket_lock(self):
        with self.assertRaises(ValueError):
            vault_trim.plan(SOURCE, VAULT, {}, NOW, grace_days=30)


class MainTests(unittest.TestCase):
    def test_files_in_files_out(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "source").write_text("\n".join(SOURCE) + "\n")
            (path / "vault").write_text("\n".join(VAULT) + "\n")
            (path / "pending").write_text(f"{NOW - 70 * DAY}\tsnapshots/s1\nnot a line\n")
            os.environ["NOW"] = str(NOW)
            try:
                code = vault_trim.main(["x", *(str(path / n) for n in ("source", "vault", "pending", "new", "delete"))])
            finally:
                del os.environ["NOW"]
            self.assertEqual(code, 0)
            self.assertEqual((path / "delete").read_text(), "snapshots/s1\n")
            self.assertEqual((path / "new").read_text(), f"{NOW}\tdata/bb/gone\n{NOW}\tindex/i1\n")


if __name__ == "__main__":
    unittest.main()
