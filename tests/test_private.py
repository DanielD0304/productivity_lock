"""data/privat.json: private repositories that must not stand in the public config.json."""
import json
import os
import shutil
import tempfile
import unittest

from app.private import add_private
from app.service import build_tasks

PROJECT = {"id": "projekt", "title": "Projekt", "type": "github", "username": "me", "repos": ["me/open"], "suggestions": ["open: weiter"]}
PAPER = {"id": "paper", "title": "Paper", "type": "check"}


class PrivateTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.config = {"anki": {"decks": ["A"], "cards": 1}, "leetcode": {"username": "x"}, "reading": {"minutes": 1},
                       "custom_tasks": [dict(PROJECT), dict(PAPER)]}

    def added(self, private):
        with open(os.path.join(self.dir, "privat.json"), "w", encoding="utf-8") as file:
            file.write(private if isinstance(private, str) else json.dumps(private))
        return add_private(self.config, self.dir)

    def test_without_the_file_nothing_changes(self):
        self.assertIs(add_private(self.config, self.dir), self.config)

    def test_private_repos_and_ideas_come_on_top(self):
        config = self.added({"projekt": {"repos": ["me/secret", "me/open"], "suggestions": ["secret: weiter"]}})
        task = next(task for task in build_tasks(config) if task["id"] == "projekt")
        self.assertEqual((task["repos"], task["suggestions"]), (["me/open", "me/secret"], ["open: weiter", "secret: weiter"]))
        self.assertEqual(self.config["custom_tasks"][0], PROJECT)  # What was read stays as it was.

    def test_a_private_repo_never_shuts_out_the_others(self):
        del self.config["custom_tasks"][0]["repos"]
        self.assertNotIn("repos", self.added({"projekt": {"repos": ["me/secret"]}})["custom_tasks"][0])

    def test_a_private_repo_can_be_planned_for_a_day(self):
        self.config["custom_tasks"][0]["day_repos"] = {"fr": "me/open"}
        config = self.added({"projekt": {"repos": ["me/secret"], "day_repos": {"sa": "me/secret"}}})
        self.assertEqual(build_tasks(config)[-2]["day_repos"], {4: "me/open", 5: "me/secret"})

    def test_mistakes_fail_at_start(self):
        for private in ("kaputt", [], {"projket": {"repos": []}}, {"paper": {"repos": []}}, {"projekt": {"repo": []}},
                        {"projekt": {"repos": "me/secret"}}, {"projekt": []}, {"projekt": {"day_repos": ["sa"]}}):
            with self.assertRaisesRegex(ValueError, "privat.json", msg=str(private)):
                self.added(private)


if __name__ == "__main__":
    unittest.main()
