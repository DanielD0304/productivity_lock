"""Study tasks, pages, rules and the access for iPhone and iPad. Core tests are in test_lock.py."""
import json
import os
import plistlib
import re
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import main  # noqa: E402
from app import checks, tray  # noqa: E402
from app.server import LockServer  # noqa: E402
from app.service import LockService, build_tasks, validate_config  # noqa: E402
from app.settings import config_path  # noqa: E402
import test_lock  # noqa: E402  (as a module, so its tests do not run twice)

ANKI, CONFIG, NOW, AnkiFixture = test_lock.ANKI, test_lock.CONFIG, test_lock.NOW, test_lock.AnkiFixture


def study_service(test, config):
    return LockService(config, test.dir, clock=test.clock,
                       anki_check=lambda now, task: test.anki, leetcode_check=test.fake_leetcode)


class ServiceBase(test_lock.ServiceBase):
    def make_service(self):
        return study_service(self, CONFIG)


SUMMARY = "Das Paper zeigt, dass ein Prover auf opaken Namen nur mit passendem Kontext etwas löst. " * 2
TAKEAWAY = "Für indlib heißt das: klare Abgrenzung über Induktion und den Strom."
RECALL = "Kernaussage aus dem Kopf: Ohne die passenden Lemmas im Kontext löst der Prover fast nichts."


class TypingTaskTest(ServiceBase):
    def setUp(self):
        super().setUp()
        config = {**CONFIG, "custom_tasks": [{"id": "tippen", "title": "Tippen", "type": "typing", "minutes": 10}]}
        self.service = study_service(self, config)

    def typing(self):
        return self.service.status(network=False)["checks"]["tippen"]

    def test_ten_minutes_of_reports_finish_the_task(self):
        self.assertEqual(self.typing()["link"], "https://www.edclub.com/")
        for _ in range(39):
            self.clock.advance(15)
            self.service.add_typing(15)
        self.assertFalse(self.typing()["done"])
        self.clock.advance(15)
        self.service.add_typing(15)
        self.assertTrue(self.typing()["done"])
        self.assertEqual(self.typing()["detail"], "10/10 Min getippt")

    def test_reports_cannot_outrun_the_clock(self):
        self.service.add_typing(500)
        self.service.add_typing(15)
        self.clock.advance(5)
        self.assertEqual(self.service.add_typing(15), {"tippen": 65})

    def test_invalid_seconds_are_refused(self):
        for seconds in (None, "15", True, 0, -3):
            with self.assertRaises(ValueError):
                self.service.add_typing(seconds)

    def test_progress_resets_with_the_day(self):
        self.service.add_typing(60)
        self.clock.advance(24 * 3600)
        self.assertEqual(self.typing()["detail"], "0/10 Min getippt")


class PapersTest(ServiceBase):
    def setUp(self):
        super().setUp()
        self.plan_path = os.path.join(self.dir, "papers.json")
        self.write_plan(["a", "b"])
        config = {**CONFIG, "custom_tasks": [{"id": "paper", "title": "Paper", "type": "papers", "file": self.plan_path}]}
        self.service = study_service(self, config)

    def write_plan(self, ids):
        papers = [{"id": pid, "short": pid.upper(), "stage": 1, "lane": "x", "related": []} for pid in ids]
        with open(self.plan_path, "w", encoding="utf-8") as file:
            json.dump({"papers": papers}, file)

    def paper_task(self):
        return self.service.status(network=False)["checks"]["paper"]

    def test_reading_one_paper_finishes_the_day(self):
        self.assertEqual(self.paper_task()["detail"], "Als Nächstes: A")
        self.assertEqual(self.paper_task()["link"], "http://127.0.0.1:47615/papers")
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        self.assertTrue(self.paper_task()["done"])
        self.assertEqual(self.paper_task()["detail"], "Heute gelesen: A")

    def test_next_day_needs_a_new_paper(self):
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        self.clock.advance(24 * 3600)
        self.assertFalse(self.paper_task()["done"])
        self.assertEqual(self.paper_task()["detail"], "Als Nächstes: B")

    def test_editing_notes_keeps_the_reading_day(self):
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        self.clock.advance(24 * 3600)
        self.service.read_paper("a", SUMMARY + " Ergänzt.", TAKEAWAY)
        self.assertFalse(self.paper_task()["done"])
        self.assertTrue(self.service.papers()["progress"]["a"]["summary"].endswith("Ergänzt."))

    def test_short_notes_and_unknown_papers_are_refused(self):
        with self.assertRaisesRegex(ValueError, "Kernaussage"):
            self.service.read_paper("a", "zu kurz", TAKEAWAY)
        with self.assertRaisesRegex(ValueError, "Projektbezug"):
            self.service.read_paper("a", SUMMARY, "kurz")
        with self.assertRaisesRegex(ValueError, "Unbekanntes"):
            self.service.read_paper("zzz", SUMMARY, TAKEAWAY)
        self.assertFalse(self.paper_task()["done"])

    def write_brain(self, text):
        with open(os.path.join(self.dir, "gehirn.json"), "w", encoding="utf-8") as file:
            file.write(text)

    def test_second_route_can_be_ticked_off_too(self):
        self.write_brain(json.dumps({"nodes": {"vit": {"n": "ViT", "o": "2"}, "attn": {"n": "Transformer", "o": "V"}}}))
        self.assertEqual(self.paper_task()["detail"], "Als Nächstes: A")
        with self.assertRaisesRegex(ValueError, "Unbekanntes"):
            self.service.read_paper("attn", SUMMARY, TAKEAWAY)
        self.service.read_paper("vit", SUMMARY, TAKEAWAY)
        self.assertEqual(self.paper_task()["detail"], "Heute gelesen: ViT")
        self.assertEqual(self.service.papers()["brain"]["nodes"]["vit"]["n"], "ViT")

    def test_missing_or_broken_second_route_changes_nothing(self):
        self.assertIsNone(self.service.papers()["brain"])
        for broken in ("{kaputt", "[]", '{"nodes": []}'):
            self.write_brain(broken)
            self.assertIsNone(self.service.papers()["brain"])
            self.assertEqual(self.paper_task()["detail"], "Als Nächstes: A")

    def test_progress_survives_a_restart(self):
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        restarted = study_service(self, self.service.config)
        self.assertIn("a", restarted.papers()["progress"])

    def test_finished_list_does_not_lock_forever(self):
        self.write_plan(["a"])
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        self.clock.advance(24 * 3600)
        self.assertTrue(self.paper_task()["done"])

    def test_broken_list_reports_an_error(self):
        with open(self.plan_path, "w", encoding="utf-8") as file:
            file.write("{kaputt")
        task = self.paper_task()
        self.assertFalse(task["done"])
        self.assertTrue(task["error"])

    def test_manual_credit_counts_for_one_day(self):
        self.service._today()["credited"] = {"paper": "neue Liste, gilt ab morgen"}
        self.assertTrue(self.paper_task()["done"])
        self.assertEqual(self.paper_task()["detail"], "Gutgeschrieben: neue Liste, gilt ab morgen")
        self.clock.advance(24 * 3600)
        self.assertFalse(self.paper_task()["done"])

    def write_paths(self):
        plan = {
            "papers": {"a": {"short": "A", "title": "Paper A"}, "b": {"short": "B"}, "c": {"short": "C"}},
            "paths": [
                {"id": "neu", "title": "Neu", "items": [{"id": "c", "stage": 1, "lane": "x"}, {"id": "a", "stage": 1, "lane": "x"}]},
                {"id": "alt", "title": "Alt", "items": [{"id": "a", "stage": 1, "lane": "y", "why": "alt"}, {"id": "b", "stage": 2, "lane": "y"}]},
            ],
        }
        with open(self.plan_path, "w", encoding="utf-8") as file:
            json.dump(plan, file)

    def test_several_paths_share_the_catalogue_and_progress(self):
        self.write_paths()
        plan = self.service.papers()["plan"]
        self.assertEqual([path["id"] for path in plan["paths"]], ["neu", "alt"])
        self.assertEqual(plan["default"], "neu")
        self.assertEqual(plan["paths"][1]["papers"][0]["title"], "Paper A")
        self.assertEqual(plan["paths"][1]["papers"][0]["why"], "alt")
        self.assertEqual(self.paper_task()["detail"], "Als Nächstes: C")
        self.service.read_paper("b", SUMMARY, TAKEAWAY)  # only in the second path
        self.assertTrue(self.paper_task()["done"])
        self.assertIn("b", self.service.papers()["progress"])

    def test_finished_default_path_points_to_the_other_paths(self):
        self.write_paths()
        self.service.read_paper("c", SUMMARY, TAKEAWAY)
        self.clock.advance(24 * 3600)
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        self.clock.advance(24 * 3600)
        self.assertEqual(self.paper_task()["detail"], "Als Nächstes: B")

    def test_config_can_choose_the_default_path(self):
        self.write_paths()
        self.service.tasks[-1]["path"] = "alt"
        self.assertEqual(self.service.papers()["plan"]["default"], "alt")
        self.assertEqual(self.paper_task()["detail"], "Als Nächstes: A")


class ReviewTest(ServiceBase):
    def setUp(self):
        super().setUp()
        self.plan_path = os.path.join(self.dir, "papers.json")
        papers = [{"id": pid, "short": pid.upper(), "stage": 1, "lane": "x"} for pid in ("a", "b", "c")]
        with open(self.plan_path, "w", encoding="utf-8") as file:
            json.dump({"papers": papers}, file)
        config = {**CONFIG, "custom_tasks": [
            {"id": "paper", "title": "Paper", "type": "papers", "file": self.plan_path},
            {"id": "wiederholen", "title": "Wiederholen", "type": "paper_review", "intervals": [7, 30]},
        ]}
        self.service = study_service(self, config)

    def review_task(self):
        return self.service.status(network=False)["checks"]["wiederholen"]

    def days(self, count):
        self.clock.advance(count * 24 * 3600)

    def test_unmark_survives_other_writes_and_restores_original_schedule(self):
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        self.days(7)
        self.service.review_paper("a", RECALL, "sitzt")
        original = self.service.papers()["progress"]["a"].copy()
        paused = self.service.set_paper_mark("a", False)
        self.assertNotIn("a", paused["progress"])
        self.assertNotIn("a", paused["review"]["next"])
        self.assertIn("a", paused["unmarked"])
        with self.assertRaises(ValueError):
            self.service.read_paper("a", SUMMARY, TAKEAWAY)
        self.service.read_paper("b", SUMMARY, TAKEAWAY)
        self.days(7)
        self.service.review_paper("b", RECALL, "sitzt")
        restarted = study_service(self, self.service.config)
        restored = restarted.set_paper_mark("a", True)
        self.assertEqual(restored["progress"]["a"], original)
        self.assertEqual(restored["review"]["next"]["a"], "2026-12-07")
        self.assertFalse(restarted.status(network=False)["checks"]["paper"]["done"])

    def test_unmark_changes_today_and_rejects_stale_requests(self):
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        self.service.set_paper_mark("a", False)
        self.assertFalse(self.service.status(network=False)["checks"]["paper"]["done"])
        with self.assertRaises(ValueError):
            self.service.set_paper_mark("a", False)
        with self.assertRaises(ValueError):
            self.service.set_paper_mark("unknown", True)
        self.service.set_paper_mark("a", True)
        self.assertTrue(self.service.status(network=False)["checks"]["paper"]["done"])

    def test_nothing_read_means_nothing_due(self):
        self.assertTrue(self.review_task()["done"])
        self.assertEqual(self.review_task()["detail"], "Nichts fällig")

    def test_paper_is_due_a_week_after_reading(self):
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        self.days(6)
        self.assertTrue(self.review_task()["done"])
        self.assertEqual(self.review_task()["detail"], "Nichts fällig · nächste am 07.11.")
        self.days(1)
        self.assertFalse(self.review_task()["done"])
        self.assertEqual(self.review_task()["detail"], "Fällig: A")
        self.assertTrue(self.review_task()["link"].endswith("/papers#a"))
        self.assertEqual(self.service.papers()["review"]["due"], ["a"])

    def test_good_review_moves_to_the_next_interval(self):
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        self.days(7)
        self.service.review_paper("a", RECALL, "sitzt")
        self.assertTrue(self.review_task()["done"])
        self.assertEqual(self.review_task()["detail"], "Heute wiederholt: A")
        self.assertEqual(self.service.papers()["review"]["next"]["a"], "2026-12-07")
        with self.assertRaisesRegex(ValueError, "nicht zum Wiederholen"):
            self.service.review_paper("a", RECALL, "sitzt")

    def test_forgotten_starts_over_and_last_interval_ends(self):
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        self.days(7)
        self.service.review_paper("a", RECALL, "vergessen")
        self.assertEqual(self.service.papers()["review"]["next"]["a"], "2026-11-14")
        self.days(7)
        self.service.review_paper("a", RECALL, "sitzt")
        self.days(30)
        self.service.review_paper("a", RECALL, "sitzt")
        self.assertIsNone(self.service.papers()["review"]["next"]["a"])

    def test_bad_reviews_are_refused(self):
        with self.assertRaisesRegex(ValueError, "noch nicht gelesen"):
            self.service.review_paper("a", RECALL, "sitzt")
        self.service.read_paper("a", SUMMARY, TAKEAWAY)
        with self.assertRaisesRegex(ValueError, "nicht zum Wiederholen"):
            self.service.review_paper("a", RECALL, "sitzt")
        self.days(7)
        with self.assertRaisesRegex(ValueError, "Zeichen"):
            self.service.review_paper("a", "kurz", "sitzt")
        with self.assertRaisesRegex(ValueError, "Bewertung"):
            self.service.review_paper("a", RECALL, "super")
        self.assertFalse(self.review_task()["done"])


class ResearchLogTest(ServiceBase):
    ENTRY = {"done": "PFR-Strom in vier Stufen geteilt und den Index-Arm gestartet.",
             "result": "BWT im Index-Arm ist -2 Punkte.", "next": "Gedächtnis-Arm starten."}

    def setUp(self):
        super().setUp()
        self.markdown = os.path.join(self.dir, "LOG.md")
        config = {**CONFIG, "custom_tasks": [{"id": "log", "title": "Log", "type": "log", "file": self.markdown}]}
        self.service = study_service(self, config)

    def log_task(self):
        return self.service.status(network=False)["checks"]["log"]

    def test_entry_finishes_the_day_and_writes_markdown(self):
        self.assertFalse(self.log_task()["done"])
        self.service.write_log(self.ENTRY)
        self.assertTrue(self.log_task()["done"])
        with open(self.markdown, encoding="utf-8") as file:
            text = file.read()
        self.assertIn("## Sa 31.10.2026", text)
        self.assertIn("- **Ergebnis:** BWT im Index-Arm ist -2 Punkte.", text)

    def test_same_day_edits_and_next_day_is_open(self):
        self.service.write_log(self.ENTRY)
        self.service.write_log({**self.ENTRY, "next": "Doch erst den Orakel-Lauf."})
        data = self.service.log_data()
        self.assertEqual(len(data["entries"]), 1)
        self.assertEqual(data["entries"][0]["next"], "Doch erst den Orakel-Lauf.")
        self.clock.advance(24 * 3600)
        self.assertFalse(self.log_task()["done"])

    def test_short_entries_are_refused(self):
        with self.assertRaisesRegex(ValueError, "Gemacht"):
            self.service.write_log({**self.ENTRY, "done": "wenig"})
        with self.assertRaisesRegex(ValueError, "Als Nächstes"):
            self.service.write_log({**self.ENTRY, "next": ""})
        self.assertFalse(self.log_task()["done"])

    def test_foreign_markdown_file_is_never_overwritten(self):
        with open(self.markdown, "w", encoding="utf-8") as file:
            file.write("Meine eigenen Notizen")
        with self.assertRaisesRegex(ValueError, "stammt nicht vom Lock"):
            self.service.write_log(self.ENTRY)
        with open(self.markdown, encoding="utf-8") as file:
            self.assertEqual(file.read(), "Meine eigenen Notizen")


class TermineTest(ServiceBase):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.dir, "termine.json")
        self.service = study_service(self, {**CONFIG, "termine_file": self.path})

    def add(self, date, title, **extra):
        return self.service.add_termin({"date": date, "title": title, **extra})

    def test_optional_start_time(self):
        self.add("2026-11-02", "Later", time="15:30")
        self.add("2026-11-02", "All day")
        self.add("2026-11-02", "Early", time="09:00")
        events = self.service.status(network=False)["termine"]
        self.assertEqual([event.get("time") for event in events], [None, "09:00", "15:30"])
        self.assertNotIn("time", events[0])
        for invalid in ("24:00", "12:60", "9:00", "12:00:00", 12):
            with self.assertRaises(ValueError):
                self.add("2026-11-02", "Invalid", time=invalid)

    def test_countdown_and_state(self):
        self.add("2026-11-02", "Abgabe", kind="frist")
        self.add("2026-10-30", "Downtime", end="2026-11-03", kind="cluster")
        self.add("2026-10-20", "Altes Treffen", kind="treffen")
        events = {event["title"]: event for event in self.service.termine()["events"]}
        self.assertEqual(events["Abgabe"]["days"], 2)
        self.assertEqual(events["Abgabe"]["state"], "upcoming")
        self.assertEqual(events["Downtime"]["state"], "running")
        self.assertEqual(events["Downtime"]["end_days"], 3)
        self.assertEqual(events["Altes Treffen"]["state"], "past")
        upcoming = self.service.status(network=False)["termine"]
        self.assertEqual([event["title"] for event in upcoming], ["Downtime", "Abgabe"])

    def test_countdown_uses_the_calendar_day(self):
        self.add("2026-11-01", "Morgen")
        self.clock.advance(13 * 3600)  # 01:00, still the previous lock day
        self.assertEqual(self.service.termine()["events"][0]["state"], "running")

    def test_delete(self):
        termin_id = self.add("2026-11-02", "Abgabe")["events"][0]["id"]
        self.assertEqual(self.service.delete_termin(termin_id)["events"], [])
        with self.assertRaisesRegex(ValueError, "Unbekannter"):
            self.service.delete_termin(termin_id)

    def test_invalid_entries_are_refused(self):
        with self.assertRaisesRegex(ValueError, "Datum"):
            self.add("31.12.2026", "Prüfung")
        with self.assertRaisesRegex(ValueError, "Ende"):
            self.add("2026-12-02", "Prüfung", end="2026-12-01")
        with self.assertRaisesRegex(ValueError, "Titel"):
            self.add("2026-12-02", "x")
        with self.assertRaisesRegex(ValueError, "Art"):
            self.add("2026-12-02", "Prüfung", kind="party")
        self.assertEqual(self.service.termine()["events"], [])

    def test_without_file_there_are_no_deadlines(self):
        self.assertEqual(self.make_service().status(network=False)["termine"], [])


class NewsTest(ServiceBase):
    BRIEFING = ("# AI News\n\n**TL;DR**\n- **Erstens** mit [Link](https://a.example)\n- Zweitens\n- Drittens\n"
                "- Viertens\n\n## Top\nText\n")

    def setUp(self):
        super().setUp()
        self.news = os.path.join(self.dir, "news")
        os.makedirs(self.news)
        self.service = study_service(self, {**CONFIG, "news_dir": self.news})

    def write(self, day, text=None):
        with open(os.path.join(self.news, f"{day}.md"), "w", encoding="utf-8") as file:
            file.write(text or self.BRIEFING)

    def test_newest_briefing_and_day_list(self):
        self.write("2026-10-30")
        self.write("2026-10-31", "# Heute")
        with open(os.path.join(self.news, "claude-code-gelernt.md"), "w", encoding="utf-8") as file:
            file.write("- nicht dabei")
        news = self.service.news()
        self.assertEqual(news["day"], "2026-10-31")
        self.assertEqual(news["days"], ["2026-10-31", "2026-10-30"])
        self.assertEqual(news["markdown"], "# Heute")
        self.assertEqual(self.service.news("2026-10-30")["day"], "2026-10-30")
        with self.assertRaisesRegex(ValueError, "kein Briefing"):
            self.service.news("2026-10-01")

    def test_teaser_is_plain_tldr(self):
        self.write("2026-10-31")
        teaser = self.service.status(network=False)["news"]
        self.assertEqual(teaser["points"], ["Erstens mit Link", "Zweitens", "Drittens"])
        self.assertTrue(teaser["today"])
        self.write("2026-10-31", "# Ohne Zusammenfassung")
        self.assertEqual(self.service.status(network=False)["news"]["points"], [])

    def test_read_state_survives_restart(self):
        self.write("2026-10-31")
        self.assertFalse(self.service.status(network=False)["news"]["read"])
        self.service.mark_news_read("2026-10-31")
        self.assertTrue(self.service.news()["read"])
        restarted = study_service(self, {**CONFIG, "news_dir": self.news})
        self.assertTrue(restarted.status(network=False)["news"]["read"])
        with self.assertRaisesRegex(ValueError, "kein Briefing"):
            self.service.mark_news_read("2026-10-01")

    def test_without_briefings(self):
        self.assertIsNone(self.service.status(network=False)["news"])
        with self.assertRaisesRegex(ValueError, "Noch kein"):
            self.service.news()
        self.assertIsNone(self.make_service().status(network=False)["news"])


class SkipRuleTest(ServiceBase):
    def make_service(self):
        return study_service(self, {**CONFIG, "skippable": 1})

    def test_all_but_skippable_unlock(self):
        self.assertFalse(self.service.status()["unlocked"])
        self.anki = {"done": True, "detail": "ok", "error": None}
        self.assertFalse(self.service.status()["unlocked"])
        self.read_fully()
        status = self.service.status()
        self.assertTrue(status["unlocked"])
        self.assertEqual(status["rule"]["required"], 2)
        self.assertEqual(status["history"]["days"], {"2026-10-31": "done"})

    def test_extra_task_earns_single_joker_once(self):
        self.anki = {"done": True, "detail": "ok", "error": None}
        self.leetcode = {"done": True, "detail": "ok", "error": None}
        self.read_fully()
        self.service.status(refresh=True)
        self.assertEqual(self.service.status()["rule"]["left"], 1)
        self.assertEqual(self.service.status()["rule"]["left"], 1)

    def test_single_joker_lowers_requirement_next_day(self):
        self.anki = {"done": True, "detail": "ok", "error": None}
        self.leetcode = {"done": True, "detail": "ok", "error": None}
        self.read_fully()
        self.service.status(refresh=True)
        with self.assertRaisesRegex(ValueError, "freigeschaltet"):
            self.service.use_task_joker()
        self.clock.advance(24 * 3600)
        self.anki = {"done": True, "detail": "ok", "error": None}
        self.leetcode = {"done": False, "detail": "offen", "error": None}
        self.assertFalse(self.service.status(refresh=True)["unlocked"])
        status = self.service.use_task_joker()
        self.assertTrue(status["unlocked"])
        self.assertEqual(status["rule"]["left"], 0)
        with self.assertRaisesRegex(ValueError, "freigeschaltet"):
            self.service.use_task_joker()

    def test_no_single_joker_without_extra(self):
        with self.assertRaisesRegex(ValueError, "keinen Einzel-Joker"):
            self.service.use_task_joker()

    def test_single_jokers_survive_restart(self):
        self.anki = {"done": True, "detail": "ok", "error": None}
        self.leetcode = {"done": True, "detail": "ok", "error": None}
        self.read_fully()
        self.service.status(refresh=True)
        self.clock.advance(24 * 3600)
        self.assertEqual(self.make_service().status(network=False)["rule"]["left"], 1)


class StudyServerTest(unittest.TestCase):
    PORT = 47696
    setUp = test_lock.ServerTest.setUp
    request = test_lock.ServerTest.request

    def test_firefox_extension_origin_gets_cors(self):
        origin = "moz-extension://abc"
        _, _, headers = self.request("/status", origin=origin)
        self.assertEqual(headers["Access-Control-Allow-Origin"], origin)

    def test_typing_endpoint(self):
        self.assertEqual(self.request("/typing", method="POST", body={"seconds": "x"})[0], 400)
        self.assertEqual(self.request("/typing", method="POST", body={"seconds": 15}, origin="moz-extension://a")[0], 200)

    def test_new_pages_are_served(self):
        for page in ("/log", "/termine", "/log.js", "/termine.js", "/pages.css", "/theme.css"):
            self.assertEqual(self.request(page)[0], 200, page)
        self.assertEqual(self.request("/log/data")[0], 404)
        self.assertEqual(self.request("/termine/data")[0], 200)

    def test_news_page_and_data(self):
        for page in ("/news", "/news.js", "/news.css"):
            self.assertEqual(self.request(page)[0], 200, page)
        self.assertEqual(self.request("/news/data")[0], 404)
        self.assertEqual(self.request("/news/data?day=../config")[0], 400)
        self.assertEqual(self.request("/news/read", method="POST", body={"day": "../x"})[0], 400)
        self.assertEqual(self.request("/news/read", method="POST", body={"day": "2026-10-31"})[0], 400)
        code, _, _ = self.request("/news/read", method="POST", body={"day": "2026-10-31"}, origin="https://evil.example")
        self.assertEqual(code, 403)

    def test_foreign_website_cannot_add_deadlines_or_logs(self):
        for path in ("/termine", "/log", "/papers/a/review", "/papers/a/unread", "/papers/a/restore"):
            code, _, _ = self.request(path, method="POST", body={}, origin="https://evil.example")
            self.assertEqual(code, 403, path)

    def test_review_without_task_is_a_clean_error(self):
        code, body, _ = self.request("/papers/a/review", method="POST", body={"recall": "x", "rating": "sitzt"})
        self.assertEqual(code, 400)
        self.assertIn("Wiederhol", json.loads(body)["error"])

    def test_papers_without_task_is_404(self):
        self.assertEqual(self.request("/papers/data")[0], 404)
        self.assertEqual(self.request("/papers")[0], 200)

    def test_foreign_website_cannot_tick_papers(self):
        code, _, _ = self.request("/papers/a/read", method="POST", body={}, origin="https://evil.example")
        self.assertEqual(code, 403)

    def test_edclub_page_cannot_report_typing(self):
        code, _, _ = self.request("/typing", method="POST", body={"seconds": 15}, origin="https://www.edclub.com")
        self.assertEqual(code, 403)


class DeckRuleTest(unittest.TestCase):
    def test_without_deck_list_all_but_excluded_decks_count(self):
        fixture = AnkiFixture()
        settings = {**ANKI, "decks": [], "exclude_decks": ["Archiv"]}
        fixture.answered_today(200, deck=3)
        self.assertIn("0/200 Karten", checks.evaluate_anki(fixture.db, settings, NOW, 4)["detail"])
        fixture.answered_today(200, deck=4)
        self.assertTrue(checks.evaluate_anki(fixture.db, settings, NOW, 4)["done"])


class ManifestTest(unittest.TestCase):
    def test_manifest_runs_in_chrome_and_firefox(self):
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "extension")
        with open(os.path.join(root, "manifest.json"), encoding="utf-8") as file:
            manifest = json.load(file)
        self.assertEqual(manifest["background"]["service_worker"], "background.js")
        self.assertEqual(manifest["background"]["scripts"], ["background.js"])
        self.assertIn("id", manifest["browser_specific_settings"]["gecko"])
        # edclub runs the typing field in an iframe on edclub.app.
        self.assertIn("*://*.edclub.app/*", manifest["content_scripts"][0]["matches"])
        for script in manifest["content_scripts"]:
            for path in script["js"]:
                self.assertTrue(os.path.exists(os.path.join(root, path)))
            for match in script["matches"]:
                self.assertIn(match, manifest["host_permissions"])


class DayJokerTrayTest(unittest.TestCase):
    def test_tray_shows_the_day_joker(self):
        status = {"checks": {}, "joker": {"active": True}, "history": {"streak": 3}}
        self.assertEqual(tray.icon_label(status), "J")
        self.assertEqual(tray.tooltip(status), "Productivity Lock: Joker aktiv · Serie 3")


class DayJokerTest(ServiceBase):
    """joker.scope "day": one joker a week frees the whole day. NOW is Saturday, 2026-10-31."""
    def make_service(self, **extra):
        return study_service(self, {**CONFIG, "joker": {"per_week": 1, "scope": "day"}, **extra})

    def test_joker_frees_the_day_and_is_spent_for_the_week(self):
        self.assertFalse(self.service.status(network=False)["unlocked"])
        self.service.use_day_joker("jetlag")
        status = self.service.status(network=False)
        self.assertTrue(status["unlocked"])
        self.assertEqual(status["joker"]["reason"], "jetlag")
        self.assertFalse(status["checks"]["anki"]["done"])
        self.assertEqual(status["history"]["days"], {"2026-10-31": "partial"} if status["rule"]["finished"] else {"2026-10-31": "joker"})
        self.clock.advance(24 * 3600)
        with self.assertRaisesRegex(ValueError, "verbraucht"):
            self.service.use_day_joker("nochmal")
        self.clock.advance(24 * 3600)  # Monday
        self.assertEqual(self.service.status(network=False)["joker"]["left"], 1)

    def test_reason_is_required(self):
        with self.assertRaisesRegex(ValueError, "warum"):
            self.service.use_day_joker(" a ")

    def test_tasks_have_no_joker_of_their_own(self):
        self.assertEqual(self.service.status(network=False)["checks"]["anki"]["joker"]["per_week"], 0)
        with self.assertRaises(ValueError):
            self.service.use_joker("anki", "krank")

    def test_old_state_file_keeps_its_jokers(self):
        with open(os.path.join(self.dir, "state.json"), "w", encoding="utf-8") as file:
            json.dump({"day": "2026-10-31", "done": {}, "timers": {}, "history": {"2026-10-30": {"result": "done", "done": 6, "total": 8}},
                       "jokers": [{"day": "2026-10-30", "reason": "alt"}]}, file)
        status = self.make_service().status(network=False)
        self.assertEqual(status["joker"]["left"], 0)
        self.assertEqual(status["history"]["streak"], 1)

    def test_without_scope_there_is_no_day_joker(self):
        service = study_service(self, CONFIG)
        self.assertEqual(service.status(network=False)["joker"]["per_week"], 0)
        with self.assertRaises(ValueError):
            service.use_day_joker("krank")

    def test_unknown_scope_fails_at_start(self):
        with self.assertRaisesRegex(ValueError, "joker.scope"):
            study_service(self, {**CONFIG, "joker": {"per_week": 1, "scope": "woche"}})

    def test_required_tasks_are_recorded_for_the_calendar(self):
        self.service = self.make_service(skippable=1)
        self.anki = {"done": True, "detail": "ok", "error": None}
        self.read_fully()
        details = self.service.status()["history"]["details"]["2026-10-31"]
        self.assertEqual((details["done"], details["required"], details["total"]), (2, 2, 3))


class AllDecksTest(unittest.TestCase):
    def test_other_anki_tasks_take_their_decks_out_of_all_decks(self):
        config = {**CONFIG, "anki": {**ANKI, "decks": [], "exclude_decks": ["Archiv"]},
                  "custom_tasks": [{"id": "no", "title": "No", "type": "anki", "decks": ["Norwegisch"], "cards": 5}]}
        tasks = {task["id"]: task for task in build_tasks(config)}
        self.assertEqual(tasks["anki"]["settings"]["exclude"], ["Norwegisch"])
        self.assertEqual(tasks["no"]["settings"]["exclude"], [])

    def test_empty_deck_list_must_be_meant(self):
        with self.assertRaisesRegex(ValueError, "Deck"):
            build_tasks({**CONFIG, "anki": {**ANKI, "decks": []}})


class ConfigFileTest(unittest.TestCase):
    """The real config.json, so a typo shows up here and not when the lock does not start."""
    def test_real_config_builds_with_all_tasks(self):
        for name in ("config.json", "config.local.json"):
            if os.path.exists(os.path.join(ROOT, name)):
                with self.subTest(name):
                    self.check_config(name)

    def check_config(self, name):
        with open(os.path.join(ROOT, name), encoding="utf-8") as file:
            config = json.load(file)
        main.resolve_paths(config, ROOT)
        validate_config(config)
        self.assertEqual([task["id"] for task in build_tasks(config)],
                         ["anki", "leetcode", "reading", "pruefung", "tippen", "paper", "wiederholen", "log"])
        self.assertTrue(os.path.isabs(config["custom_tasks"][2]["file"]))
        self.assertNotIn("token", json.dumps(config))
        self.assertTrue(os.path.exists(config["custom_tasks"][2]["file"]))

    def test_local_config_wins(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(os.path.basename(config_path(folder)), "config.json")
            open(os.path.join(folder, "config.local.json"), "w").close()
            self.assertEqual(os.path.basename(config_path(folder)), "config.local.json")


class SafeSearchRulesTest(unittest.TestCase):
    """Plays Chrome's rule order: the highest priority that matches wins, over both rulesets."""
    @classmethod
    def setUpClass(cls):
        cls.rules = []
        for name in ("rules.json", "safesearch.json"):
            with open(os.path.join(ROOT, "extension", name), encoding="utf-8") as file:
                cls.rules += json.load(file)
        with open(os.path.join(ROOT, "extension", "manifest.json"), encoding="utf-8") as file:
            cls.permissions = json.load(file)["host_permissions"]

    def matches(self, rule, url):
        condition = rule["condition"]
        if "main_frame" not in condition.get("resourceTypes", []):
            return False
        host = urllib.parse.urlsplit(url).hostname
        def listed(domains):
            return any(host == domain or host.endswith("." + domain) for domain in domains)
        if listed(condition.get("excludedRequestDomains", [])):
            return False
        if "requestDomains" in condition:
            return listed(condition["requestDomains"])
        return re.search(condition["regexFilter"], url) is not None

    def open(self, url, steps=6):
        """Follows redirects like the browser; returns the final address or "gesperrt"."""
        for _ in range(steps):
            found = [rule for rule in self.rules if self.matches(rule, url) and rule["action"]["type"] != "modifyHeaders"]
            if not found:
                return url
            action = max(found, key=lambda rule: rule["priority"])["action"]
            if action["type"] == "allow":
                return url
            if action["type"] == "block":
                return "gesperrt"
            redirect = action["redirect"]
            if "extensionPath" in redirect:
                return "gesperrt"
            if "url" in redirect:
                url = redirect["url"]
                continue
            change = redirect["transform"]["queryTransform"]
            parts = urllib.parse.urlsplit(url)
            query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
                     if k not in change.get("removeParams", [])]
            for param in change.get("addOrReplaceParams", []):
                query = [(k, v) for k, v in query if k != param["key"]] + [(param["key"], param["value"])]
            url = urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))
        self.fail(f"Endlose Weiterleitung: {url}")

    def query(self, url):
        return urllib.parse.parse_qs(urllib.parse.urlsplit(self.open(url)).query)

    def test_every_engine_gets_its_parameter(self):
        for url, key, value in (
            ("https://www.google.com/search?q=x", "safe", "active"),
            ("https://www.google.de/search?q=x&tbm=isch", "safe", "active"),
            ("https://images.google.com/images?q=x", "safe", "active"),
            ("https://www.bing.com/search?q=x", "adlt", "strict"),
            ("https://duckduckgo.com/?q=x", "kp", "1"),
            ("https://html.duckduckgo.com/html/?q=x", "kp", "1"),
            ("https://search.yahoo.com/search?p=x", "vm", "r"),
            ("https://search.brave.com/search?q=x", "safesearch", "strict"),
            ("https://www.qwant.com/?q=x", "safesearch", "2"),
            ("https://yandex.com/search/?text=x", "family", "yes"),
            ("https://ya.ru/search/?text=x", "family", "yes"),
            ("https://yandex.com.tr/search/?text=x", "family", "yes"),
        ):
            self.assertEqual(self.query(url)[key], [value], url)
            self.assertTrue({"q", "p", "text"} & set(self.query(url)), url)

    def test_switching_it_off_by_hand_does_not_work(self):
        for url, key, value in (
            ("https://www.google.com/search?q=x&safe=off", "safe", "active"),
            ("https://www.google.com/search?q=x&safe=active&safe=off", "safe", "active"),
            ("https://www.google.com/search?safe=off&q=x&safe=active", "safe", "active"),
            ("https://www.google.com/search?q=x&kp=1&adlt=strict", "safe", "active"),
            ("https://www.bing.com/images/search?q=x&adlt=off", "adlt", "strict"),
            ("https://duckduckgo.com/?q=x&kp=-2", "kp", "1"),
            # Chrome matches the whole address, so text after "#" must not count as a parameter.
            ("https://duckduckgo.com/?q=x#&kp=1", "kp", "1"),
            ("https://www.bing.com/search?q=x&adlt=off#&adlt=strict", "adlt", "strict"),
            ("https://www.google.com/search?q=x#a&safe=active", "safe", "active"),
            ("https://www.google.com/search?q=x&safe=active#a&safe=off", "safe", "active"),
        ):
            self.assertEqual(self.query(url)[key], [value], url)

    def test_safesearch_never_opens_a_blocked_site(self):
        # An "allow" without a domain used to win against the block: youtube.com/?kp=1 was open.
        for url in ("https://www.youtube.com/watch?v=x&kp=1", "https://www.instagram.com/?safe=active",
                    "https://www.netflix.com/?adlt=strict", "https://www.chess.com/?vm=r"):
            self.assertEqual(self.open(url), "gesperrt", url)

    def test_google_domains_without_permission_are_closed(self):
        for url in ("https://www.google.ro/search?q=x", "https://www.google.co.za/search?q=x&safe=active"):
            self.assertEqual(self.open(url), "gesperrt", url)
        listed = next(rule["condition"]["excludedRequestDomains"] for rule in self.rules if "excludedRequestDomains" in rule["condition"])
        for domain in listed:
            self.assertIn(f"*://*.{domain}/*", self.permissions)

    def test_engines_without_a_parameter_lead_to_google(self):
        for url in ("https://www.startpage.com/do/search?q=x", "https://www.ecosia.org/search?q=x"):
            self.assertEqual(self.open(url), "https://www.google.com/webhp?safe=active")

    def test_other_google_pages_stay_untouched(self):
        for url in ("https://docs.google.com/document/d/1", "https://mail.google.com/mail/u/0/", "https://scholar.google.com/scholar?q=x"):
            self.assertEqual(self.open(url), url)

    def test_youtube_restriction_reaches_the_page_itself(self):
        rule = next(rule for rule in self.rules if rule["action"]["type"] == "modifyHeaders")
        self.assertIn("main_frame", rule["condition"]["resourceTypes"])

    def test_every_engine_has_a_host_permission(self):
        for host in ("google.com", "google.de", "bing.com", "duckduckgo.com", "qwant.com", "startpage.com", "ecosia.org"):
            self.assertIn(f"*://*.{host}/*", self.permissions)


class IosAccessTest(unittest.TestCase):
    PORT = 47697
    TOKEN = "geheim-123"

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.plan = os.path.join(self.dir, "papers.json")
        with open(self.plan, "w", encoding="utf-8") as file:
            json.dump({"papers": [{"id": "a", "short": "A", "stage": 1, "lane": "x"}]}, file)
        ready = {"done": False, "detail": "offen", "error": None}
        config = {**CONFIG, "joker": {"per_week": 1, "scope": "day"}, "termine_file": os.path.join(self.dir, "termine.json"),
                  "custom_tasks": [{"id": "paper", "title": "Paper", "type": "papers", "file": self.plan}]}
        self.service = LockService(config, self.dir, anki_check=lambda now, task: ready,
                                   leetcode_check=lambda user, start: ready)
        self.server = LockServer(self.service, os.path.join(ROOT, "extension"), port=self.PORT, token=self.TOKEN)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, path, body=None, cookie=None, origin=None):
        request = urllib.request.Request(f"http://127.0.0.1:{self.PORT}{path}",
                                         data=json.dumps(body).encode() if body is not None else None)
        if cookie:
            request.add_header("Cookie", cookie)
        if origin:
            request.add_header("Origin", origin)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read(), response.headers
        except urllib.error.HTTPError as error:
            return error.code, error.read(), error.headers

    def pair(self):
        _, _, headers = self.request(f"/pair?token={self.TOKEN}")
        return headers["Set-Cookie"].split(";")[0]

    def test_pairing_needs_the_token_and_sets_a_lasting_cookie(self):
        for path in ("/pair", "/pair?token=falsch", "/pair?token="):
            code, _, headers = self.request(path)
            self.assertEqual(code, 403, path)
            self.assertIsNone(headers["Set-Cookie"])
        code, body, headers = self.request(f"/pair?token={self.TOKEN}")
        self.assertEqual(code, 200)
        self.assertIn("Home-Bildschirm", body.decode())
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertNotIn(self.TOKEN.encode(), body)
        self.assertIn(b'href="/safesearch.mobileconfig"', body)
        for part in ("HttpOnly", "SameSite=Lax", "Max-Age="):
            self.assertIn(part, headers["Set-Cookie"])

    def test_all_pages_work_with_the_cookie_and_none_without(self):
        cookie = self.pair()
        for path in ("/", "/papers", "/papers-liste", "/vergleich", "/termine", "/log", "/news", "/pomodoro", "/papers/data", "/termine/data",
                     "/pomodoro/data", "/pomodoro/stats?span=year", "/pomodoro/export.csv", "/shell.js", "/today.js", "/theme.css"):
            self.assertEqual(self.request(path, cookie=cookie)[0], 200, path)
            self.assertEqual(self.request(path)[0], 403, path)

    def test_everything_the_pages_load_is_served(self):
        cookie = self.pair()
        for page in ("/", "/papers", "/papers-liste", "/vergleich", "/termine", "/log", "/news", "/pomodoro"):
            html = self.request(page, cookie=cookie)[1].decode()
            for asset in re.findall(r'(?:src|href)="(/?[\w/.-]+\.(?:js|css|png))"', html):
                self.assertEqual(self.request("/" + asset.lstrip("/"), cookie=cookie)[0], 200, f"{page}: {asset}")
        html = self.request(f"/pair?token={self.TOKEN}")[1].decode()
        for asset in re.findall(r'(?:src|href)="(/[\w/.-]+\.(?:js|css|png|mobileconfig))"', html):
            self.assertEqual(self.request(asset)[0], 200, asset)

    def test_shortcut_address_tells_the_state_but_changes_nothing(self):
        code, body, _ = self.request(f"/status?token={self.TOKEN}")
        self.assertEqual((code, json.loads(body)),
                         (200, {"unlocked": False, "state": "gesperrt", "finished": 0, "required": 4}))
        self.assertEqual(self.request("/status?token=falsch")[0], 403)
        self.assertEqual(self.request(f"/joker?token={self.TOKEN}", body={"reason": "krank"})[0], 403)
        self.assertEqual(self.request(f"/papers/data?token={self.TOKEN}")[0], 403)

    def test_pomodoro_runs_from_the_phone(self):
        cookie = self.pair()
        origin = f"http://127.0.0.1:{self.PORT}"
        code, body, _ = self.request("/pomodoro/start", {}, cookie, origin)
        self.assertEqual((code, json.loads(body)["running"]), (200, True))
        self.assertEqual(self.request("/pomodoro/settings", {"focus": 0}, cookie, origin)[0], 400)
        self.assertEqual(self.request("/pomodoro/pause", {})[0], 403)

    def test_reading_path_and_joker_work_from_the_ipad(self):
        cookie = self.pair()
        origin = f"http://127.0.0.1:{self.PORT}"
        code, _, _ = self.request("/papers/a/read", {"summary": SUMMARY, "takeaway": TAKEAWAY}, cookie, origin)
        self.assertEqual(code, 200)
        self.assertEqual(self.request("/joker", {"reason": "krank"}, cookie, origin)[0], 200)
        self.assertEqual(self.request("/papers/a/read", {}, cookie, "https://evil.example")[0], 403)

    def test_links_stay_on_the_phone(self):
        status = json.loads(self.request("/status", cookie=self.pair())[1])
        self.assertEqual(status["checks"]["paper"]["link"], "/papers")
        self.assertEqual(status["checks"]["leetcode"]["link"], "https://leetcode.com/problemset/")

    def test_typing_only_counts_on_the_pc(self):
        self.assertEqual(self.request("/typing", {"seconds": 15}, self.pair())[0], 404)

    def test_profile_is_valid_and_needs_no_token(self):
        code, body, headers = self.request("/safesearch.mobileconfig")
        self.assertEqual(code, 200)
        self.assertEqual(headers["Content-Type"], "application/x-apple-aspen-config")
        self.assertIsNone(headers["Set-Cookie"])
        self.assertNotIn(self.TOKEN.encode(), body)
        profile = plistlib.loads(body)
        self.assertEqual(profile["PayloadType"], "Configuration")
        self.assertFalse(profile["PayloadRemovalDisallowed"])
        payload, = profile["PayloadContent"]
        self.assertEqual(payload["PayloadType"], "com.apple.dnsSettings.managed")
        self.assertNotIn("ProhibitDisablement", payload)
        settings = payload["DNSSettings"]
        self.assertEqual(settings["DNSProtocol"], "HTTPS")
        self.assertEqual(settings["ServerURL"], "https://doh.cleanbrowsing.org/doh/family-filter/")


if __name__ == "__main__":
    unittest.main()
