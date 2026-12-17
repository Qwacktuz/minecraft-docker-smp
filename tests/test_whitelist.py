import json
import os
import tempfile
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import whitelist  # noqa: E402


class WhitelistTest(unittest.TestCase):
    def test_csv_for_the_game_sorted_without_duplicates(self):
        self.assertEqual(whitelist.main(["csv"], '["steve", "Alex", "Steve"]'), "Alex,steve")

    def test_json_from_the_old_comma_separated_list(self):
        self.assertEqual(json.loads(whitelist.main(["json", " Steve, Alex ,,"], "")), ["Alex", "Steve"])

    def test_add_and_remove(self):
        added = whitelist.main(["add", "Notch"], '["Alex"]')
        self.assertEqual(json.loads(added), ["Alex", "Notch"])
        self.assertEqual(json.loads(whitelist.main(["add", "alex"], '["Alex"]')), ["Alex"])  # already on it
        self.assertEqual(json.loads(whitelist.main(["remove", "notch"], added)), ["Alex"])

    def test_refuses_bad_names_and_bad_files(self):
        for argv, stdin in ((["csv"], '["Alex", "no spaces"]'), (["csv"], '{"Alex": 1}'), (["csv"], "not json"),
                            (["add", "x" * 17], '["Alex"]'), (["add", "Al;ex"], '["Alex"]'), (["csv"], '[1]')):
            with self.subTest(argv=argv, stdin=stdin), self.assertRaises(whitelist.Invalid):
                whitelist.main(argv, stdin)

    def test_never_an_empty_list(self):
        for argv, stdin in ((["csv"], "[]"), (["json", " , "], ""), (["remove", "Alex"], '["Alex"]')):
            with self.subTest(argv=argv), self.assertRaises(whitelist.Invalid):
                whitelist.main(argv, stdin)

    def test_removing_someone_not_on_it_is_an_error(self):
        with self.assertRaises(whitelist.Invalid):
            whitelist.main(["remove", "Notch"], '["Alex", "Steve"]')

    def test_changes_against_the_games_whitelist(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as game:
            json.dump([{"uuid": "1", "name": "alex"}, {"uuid": "2", "name": "Griefer"}], game)
        self.addCleanup(os.unlink, game.name)
        self.assertEqual(whitelist.main(["changes", game.name], '["Alex", "Notch"]'), "add Notch\nremove Griefer")
        self.assertEqual(whitelist.main(["changes", game.name], '["alex", "Griefer"]'), "")
        with self.assertRaises(whitelist.Invalid):
            whitelist.main(["changes", game.name + ".missing"], '["Alex"]')

    def test_the_web_app_checks_names_the_same_way(self):
        # web/src/lib/whitelist.ts edits the same file from the Worker.
        source = (ROOT / "web/src/lib/whitelist.ts").read_text()
        self.assertIn(f"const NAME = /{whitelist.NAME.pattern}/;", source)

    def test_command_line_exit_codes(self):
        script = str(ROOT / "scripts/whitelist.py")
        ok = subprocess.run([sys.executable, script, "csv"], input='["Alex"]', capture_output=True, text=True)
        self.assertEqual((ok.returncode, ok.stdout), (0, "Alex\n"))
        bad = subprocess.run([sys.executable, script, "csv"], input="[]", capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("empty", bad.stderr)


if __name__ == "__main__":
    unittest.main()
