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

    def test_the_note_names_its_concepts_in_any_spelling(self):
        self.assertEqual(chat.named_concepts("K07, k08 sitzen; K12 offen"), ["K07", "K08", "K12"])
        self.assertEqual(chat.named_concepts("k7 bis K9 und VL 4, nochmal K08"), ["K07", "K08", "K09", "VL04"])
        self.assertEqual(chat.named_concepts("K07-09 klar, K10–K11 offen"), ["K07", "K08", "K09", "K10", "K11"])
        self.assertEqual(chat.named_concepts("K90 bis K10"), ["K90", "K10"])
        self.assertEqual(chat.named_concepts("Kapitel 7, 70 % Recall, OK12"), [])

    def test_never_tested_concepts_come_first(self):
        notes = [{"day": "2026-12-08", "note": "K07 sitzt, K08 offen"}, {"day": "2026-12-10", "note": "K07 bis K09, VL04"}]
        entries = [{"at": dt.datetime(2026, 12, 9, 12), "mode": "quiz", "concepts": {"K07 Box-Muller": 1, "K08 CVT": 0.5}}]
        self.assertEqual(chat.to_test(notes, entries, dt.date(2026, 12, 11)), [
            ("K09", "2026-12-10", None), ("VL04", "2026-12-10", None),
            ("K08", "2026-12-10", "wackelt"), ("K07", "2026-12-10", "einmal")])


class WeekTest(unittest.TestCase):
    TITLES = {"anki": "Anki", "reading": "Lesen", "paper": "Paper"}

    def test_a_day_shows_times_open_tasks_and_joker_reasons(self):
        entry = {"result": "partial", "done": 2, "total": 3, "jokers": ["Lesen"], "joker_ids": ["reading"],
                 "times": {"anki": "09:12"}, "open": ["paper"]}
        self.assertEqual(
            chat.day_line("2026-12-21", entry, self.TITLES, {("2026-12-21", "reading"): "Migräne"}),
            "- Mo 2026-12-21: 2/3 erledigt; Anki 09:12; offen: Paper; Joker: Lesen („Migräne“)")

    def test_old_days_and_days_away(self):
        self.assertEqual(chat.day_line("2026-12-22", {"done": 3, "total": 3, "jokers": ["Anki"]}, self.TITLES, {}),
                         "- Di 2026-12-22: 3/3 erledigt; Joker: Anki")
        self.assertEqual(chat.day_line("2026-12-23", {"result": "away", "away": "reise", "done": 0, "total": 0}, {}, {}),
                         "- Mi 2026-12-23: auf Reise; 0/0 erledigt")

    def test_patterns_in_words(self):
        found = {"days": 8, "tasks": {"anki": {"done": 6, "joker": 1, "open": 1, "typical": "21:40"},
                                      "paper": {"done": 0, "joker": 0, "open": 2, "typical": None}},
                 "weekdays": {"So": {"days": 2, "open": 3}, "Mo": {"days": 1, "open": 0}}}
        self.assertEqual(chat.pattern_lines(found, self.TITLES), [
            "- Anki: 6× gemacht, meist gegen 21:40, 1× Joker, 1× offen geblieben",
            "- Paper: 0× gemacht, 2× offen geblieben",
            "- Offen oder per Joker erlassen, im Schnitt je Wochentag: Mo 0,0; So 1,5"])

    def test_a_review_made_up_for_on_monday_looks_at_the_week_before(self):
        monday, last = dt.date(2026, 12, 28), {"at": dt.datetime(2026, 12, 20, 21)}
        self.assertEqual(chat.review_start([last], monday, "so"), dt.date(2026, 12, 21))
        self.assertEqual(chat.review_start([last, {"at": dt.datetime(2026, 12, 27, 20)}], monday, "so"), monday)
        self.assertEqual(chat.review_start([last], dt.date(2026, 12, 27), "so"), dt.date(2026, 12, 21))

    def test_marks_on_a_note(self):
        self.assertEqual(chat.note_marks({"note": "x"}), "")
        self.assertEqual(chat.note_marks({"unchecked": True, "corrected": True}),
                         " [ungeprüft, Claude war nicht erreichbar; frühere Zahl korrigiert]")
        self.assertIn("trotz Einwand", chat.note_marks({"disputed": "Kein Inhalt."}))


if __name__ == "__main__":
    unittest.main()
