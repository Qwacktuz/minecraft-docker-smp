"""scripts/storage.py: rclone size results to storage.json for the admin page."""

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import storage  # noqa: E402


class StorageTests(unittest.TestCase):
    def test_combines_the_buckets_in_order_and_skips_unreadable_ones(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "a.json").write_text(json.dumps({"count": 2974, "bytes": 2_100_000_000, "sizeless": 0}))
            (path / "b.json").write_text("not json")
            (path / "c.json").write_text(json.dumps({"count": 5}))
            result = storage.measure([f"backups=bk={path}/a.json", f"vault=vt={path}/b.json",
                                      f"world=pub={path}/c.json", f"web=w={path}/missing.json"], 42)
        self.assertEqual(result, {"measured": 42, "buckets": [
            {"role": "backups", "bucket": "bk", "bytes": 2_100_000_000, "objects": 2974}]})

    def test_fails_when_nothing_could_be_measured(self):
        out = io.StringIO()
        self.assertEqual(storage.main(["storage.py", "web=w=/nonexistent.json"], out), 1)
        self.assertEqual(out.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
