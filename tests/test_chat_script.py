import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import chat  # noqa: E402


class SelfStudyNotesTest(unittest.TestCase):
    def test_only_recent_self_study_notes(self):
        rows = [
            {"day": "2026-11-01", "task": "selbststudium", "note": "VL01 zu alt"},
            {"day": "2026-12-10", "task": "paper", "note": "anderes Paper"},
            {"day": "2026-12-10", "task": "selbststudium", "note": "VL05 MH sitzt"},
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "notes_log.jsonl")
            with open(path, "w", encoding="utf-8") as file:
                file.write("\n".join(json.dumps(row) for row in rows) + "\nkaputt\n")
            notes = chat.self_study_notes(path, dt.date(2026, 12, 12))
        self.assertEqual([note["note"] for note in notes], ["VL05 MH sitzt"])

    def test_missing_log_means_no_notes(self):
        self.assertEqual(chat.self_study_notes("gibt-es-nicht.jsonl", dt.date(2026, 12, 12)), [])


if __name__ == "__main__":
    unittest.main()
