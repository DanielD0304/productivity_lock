"""The comparison of a paper summary with Claude. Claude, the download and the PDF reader are stand-ins here."""
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from app import paper_merge as pm  # noqa: E402
import test_lock  # noqa: E402
import test_study  # noqa: E402

PAGES = ["We find no evi-\ndence for the direct\nreuse of lemmas. The ratio is 5.84 at \ufb01rst.",
         "Accuracy drops by \u22122.5 points on the hard split and this sentence runs",
         "over the page break into page three. Only half of the tasks were used here."]
PAPER = pm.PaperText(PAGES)
URL = "https://arxiv.org/abs/2504.03048"
SUMMARY = ("Im Beispieldatensatz finden sich nur wenige wiederverwendete Bausteine und die Auswertung zeigt, "
           "dass der Unterschied zur Vergleichsgruppe bei gleichem Rechenbudget klein bleibt.")
TAKEAWAY = "Für den nächsten Test sollen beide Gruppen mit demselben Rechenbudget starten."
GOOD = {"claim": "Lemmata werden nicht direkt wiederverwendet.", "page": 1, "quote": "no evidence for the direct reuse of lemmas"}
SECOND = {"claim": "Auf dem harten Teil fällt die Genauigkeit.", "page": 2, "quote": "Accuracy drops by -2.5 points on the hard split"}
FAKE = {"claim": "Erfunden.", "page": 1, "quote": "this sentence does not stand in the paper at all"}


class Claude:
    """Answers by task and remembers what it was shown."""

    def __init__(self, **answers):
        self.seen = {}
        self.answers = {"claims": [GOOD, SECOND, FAKE], "caveats": [], "points": [
            {"text": SUMMARY, "claims": [1], "conflict": []}, {"text": TAKEAWAY, "claims": [], "conflict": []}], **answers}

    def __call__(self, system, prompt, schema, folder, model, path):
        kind = next(iter(schema["properties"]))
        self.seen[kind] = prompt
        answer = self.answers[kind]
        if isinstance(answer, Exception):
            raise answer
        return {kind: answer}


class QuoteTest(unittest.TestCase):
    def status(self, quote, page=None):
        found = PAPER.find(quote, page)
        return found and found["page"]

    def test_layout_differences_do_not_matter(self):
        self.assertEqual(self.status("We find no evidence for the direct reuse of lemmas"), 1)
        self.assertEqual(self.status("reuse of lemmas. The ratio is 5.84 at first"), 1)
        self.assertEqual(self.status("Accuracy drops by -2.5 points on the hard"), 2)

    def test_changed_words_and_numbers_are_caught(self):
        for quote in ("We find evidence for the direct reuse of lemmas", "reuse of lemmas. The ratio is 584 at first",
                      "Accuracy drops by 2.5 points on the hard", "We find no evidence … reuse of lemmas. The ratio"):
            self.assertIsNone(self.status(quote), quote)

    def test_short_or_empty_quotes_prove_nothing(self):
        for quote in ("reuse of lemmas", "", None):
            self.assertIsNone(self.status(quote))

    def test_wrong_page_is_corrected_and_page_break_is_found(self):
        self.assertEqual(self.status("Accuracy drops by -2.5 points on the hard", 1), 2)
        found = PAPER.find("this sentence runs over the page break", 3)
        self.assertEqual((found["page"], found["quote"]), (2, "this sentence runs over the page break"))
        self.assertTrue(found["before"].endswith("split and"))
        self.assertTrue(found["after"].startswith("into page three"))

    def test_same_words_on_two_pages_take_the_named_one(self):
        paper = pm.PaperText(["These words stand on both of the pages."] * 3)
        self.assertEqual(paper.find("These words stand on both of the pages", 3)["page"], 3)

    def test_long_papers_are_cut_at_a_page(self):
        paper = pm.PaperText(["x" * (pm.MAX_TEXT_CHARS // 2)] * 3)
        text, last = paper.prompt()
        self.assertEqual(last, 2)
        self.assertNotIn("SEITE 3", text)


class AddressTest(unittest.TestCase):
    def test_only_arxiv_and_openreview(self):
        self.assertEqual(pm.pdf_address("https://arxiv.org/abs/2504.03048v2"), ("https://arxiv.org/pdf/2504.03048", "2504.03048"))
        self.assertEqual(pm.pdf_address("https://openreview.net/forum?id=aB_1-x")[1], "aB_1-x")
        for url in ("https://evil.example/abs/2504.03048", "https://arxiv.org.evil.example/abs/2504.03048", "file:///c:/x.pdf", "", None):
            self.assertEqual(pm.pdf_address(url), (None, None), url)

    def test_a_web_page_is_not_stored_as_pdf(self):
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "x.pdf")
            with self.assertRaisesRegex(ValueError, "kein brauchbares PDF"):
                pm.download_pdf("https://arxiv.org/pdf/1", target, opener=lambda request, timeout: open(__file__, "rb"))
            with self.assertRaisesRegex(ValueError, "nur von arXiv"):
                pm.download_pdf("https://evil.example/x.pdf", target)
            self.assertEqual(os.listdir(folder), [])


class AskTest(unittest.TestCase):
    def ask(self, stdout="", error=None):
        def run(command, **options):
            self.command, self.options = command, options
            if error:
                raise error
            return types.SimpleNamespace(stdout=stdout, stderr="", returncode=0)
        return pm.ask_claude("system", "prompt", pm.SUMMARY_SCHEMA, "folder", path=sys.executable, run=run)

    def test_runs_without_tools_settings_or_session(self):
        os.environ["CLAUDE_TEST_LEAK"] = "1"
        self.addCleanup(os.environ.pop, "CLAUDE_TEST_LEAK")
        self.assertEqual(self.ask(json.dumps({"structured_output": {"claims": []}})), {"claims": []})
        for option in ("--tools", "--setting-sources"):
            self.assertEqual(self.command[self.command.index(option) + 1], "")
        self.assertNotIn("CLAUDE_TEST_LEAK", self.options["env"])
        self.assertEqual(self.options["input"], "prompt")

    def test_failures_are_explained(self):
        cases = [(json.dumps({"is_error": True, "result": "Not logged in · Please run /login"}), None, "nicht angemeldet"),
                 (json.dumps({"is_error": True, "result": "limit reached"}), None, "limit reached"),
                 ("kein json", None, "nicht geantwortet"), (json.dumps({"result": "Text"}), None, "falschen Format"),
                 ("", subprocess.TimeoutExpired("claude", 1), "zu lange")]
        for stdout, error, message in cases:
            with self.assertRaisesRegex(ValueError, message):
                self.ask(stdout, error)


class MergeTest(test_study.ServiceBase):
    def setUp(self):
        super().setUp()
        path = os.path.join(self.dir, "papers.json")
        with open(path, "w", encoding="utf-8") as file:
            json.dump({"papers": [{"id": "a", "short": "A", "title": "Paper A", "stage": 1, "lane": "x", "url": URL},
                                  {"id": "b", "short": "B", "stage": 1, "lane": "x", "url": "https://blog.example/b"}]}, file)
        self.config = {**test_study.CONFIG, "custom_tasks": [
            {"id": "paper", "title": "Paper", "type": "papers", "file": path},
            {"id": "wiederholen", "title": "Wiederholen", "type": "paper_review", "intervals": [7, 30]}]}
        self.start_service()
        self.service.read_paper("a", SUMMARY, TAKEAWAY)

    def start_service(self, **answers):
        self.service = test_study.study_service(self, self.config)
        merge = self.service.paper_merge
        self.claude = merge.ask = Claude(**answers)
        merge.download = lambda address, target: open(target, "wb").close()
        merge.read = lambda path: PAPER
        start = merge.start
        merge.start = lambda *args: start(*args, run_in_background=False)

    def compare(self, **answers):
        self.claude.answers.update(answers)
        return self.service.start_comparison("a")

    def test_only_claims_with_a_real_quote_survive(self):
        state = self.compare()
        self.assertIsNone(state["error"])
        self.assertEqual([claim["claim"] for claim in state["result"]["claims"]], [GOOD["claim"], SECOND["claim"]])
        self.assertEqual(state["result"]["dropped"], 1)
        self.assertEqual(state["result"]["points"][0]["claims"], [1])

    def test_claude_never_sees_the_notes_while_summarising(self):
        self.compare()
        for kind in ("claims", "caveats"):
            self.assertNotIn(SUMMARY, self.claude.seen[kind])
            self.assertNotIn(TAKEAWAY, self.claude.seen[kind])
        self.assertIn(SUMMARY, self.claude.seen["points"])

    def test_caveats_need_a_quote_too(self):
        quote = "Only half of the tasks were used here"
        claims = self.compare(caveats=[
            {"number": 1, "caveat": "Nur die Hälfte der Aufgaben.", "page": 3, "quote": quote},
            {"number": 2, "caveat": "Erfunden.", "page": 1, "quote": "not a sentence of this paper at all"},
            {"number": 9, "caveat": "Falsche Nummer.", "page": 3, "quote": quote}])["result"]["claims"]
        self.assertEqual((claims[0]["caveat"]["page"], claims[0]["caveat"]["quote"]), (3, quote))
        self.assertIsNone(claims[1]["caveat"])

    def test_notes_changed_by_claude_fall_back_to_the_original(self):
        for points in ([{"text": "Das habe ich nie geschrieben.", "claims": [1], "conflict": []}],
                       [{"text": TAKEAWAY, "claims": [], "conflict": []}], ValueError("kaputt")):
            result = self.compare(points=points)["result"]
            self.assertEqual([point["text"] for point in result["points"]], [SUMMARY, TAKEAWAY])
            self.assertIn("nicht zugeordnet", " ".join(result["warnings"]))

    def test_missing_caveat_check_is_reported(self):
        result = self.compare(caveats=ValueError("Claude hat zu lange gebraucht"))["result"]
        self.assertEqual(len(result["claims"]), 2)
        self.assertIn("nicht gesucht", result["warnings"][0])

    def test_failures_keep_the_old_result(self):
        self.compare()
        for claims in (ValueError(pm.LOGIN_HINT), [FAKE], RuntimeError("Absturz")):
            state = self.compare(claims=claims)
            self.assertTrue(state["error"])
            self.assertIsNone(state["step"])
            self.assertEqual(len(state["result"]["claims"]), 2)

    def test_needs_own_words_first_and_no_due_review(self):
        with self.assertRaisesRegex(ValueError, "eigenen Worten"):
            self.service.start_comparison("b")
        self.compare()
        self.clock.advance(7 * 24 * 3600)
        for call in (lambda: self.service.paper_comparison("a"), lambda: self.service.start_comparison("a"),
                     lambda: self.service.save_comparison("a", [{"text": SUMMARY}])):
            with self.assertRaisesRegex(ValueError, "aus dem Kopf"):
                call()

    def test_paper_without_pdf_is_refused(self):
        self.clock.advance(24 * 3600)
        self.service.read_paper("b", SUMMARY, TAKEAWAY)
        with self.assertRaisesRegex(ValueError, "kein PDF"):
            self.service.start_comparison("b")

    def test_one_comparison_at_a_time(self):
        self.service.paper_merge.jobs["x"] = {"step": "läuft"}
        with self.assertRaisesRegex(ValueError, "schon ein Vergleich"):
            self.service.start_comparison("a")

    def test_common_version_is_saved_with_our_own_evidence(self):
        self.compare()
        self.service.save_comparison("a", [{"text": SUMMARY, "claim": 0, "quote": "gefälscht", "page": 99}, {"text": TAKEAWAY, "claim": None}])
        self.start_service()
        items = self.service.papers()["merged"]["a"]["items"]
        self.assertEqual((items[0]["page"], items[0]["quote"]), (1, "no evi- dence for the direct reuse of lemmas"))
        self.assertNotIn("page", items[1])
        self.assertEqual(self.service.papers()["progress"]["a"]["summary"], SUMMARY)

    def test_sentences_of_claude_and_bad_input_are_refused(self):
        self.compare()
        copy = " " + SECOND["claim"].upper().replace(".", " !")
        for items, message in (([{"text": copy, "claim": 1}], "deinen Worten"), ([{"text": "kurz"}], "Zeichen"), ([], "Sätze"),
                               ("x", "Sätze"), ([{"text": SUMMARY, "claim": 7}], "Unbekannte"), ([{"text": SUMMARY, "claim": True}], "Unbekannte"),
                               ([SUMMARY], "Ungültige"), ([{"text": SUMMARY}] * 21, "Sätze")):
            with self.assertRaisesRegex(ValueError, message):
                self.service.save_comparison("a", items)
        self.assertEqual(self.service.papers()["merged"], {})

    def test_a_new_comparison_keeps_the_common_version_and_its_evidence(self):
        self.compare()
        self.service.save_comparison("a", [{"text": SUMMARY, "claim": 1}])
        item = self.compare(claims=[GOOD])["result"]["merged"]["items"][0]
        self.assertEqual((item["claim"], item["page"]), (None, 2))
        saved = self.service.save_comparison("a", [{"text": SUMMARY, "claim": None, "kept": 0}, {"text": TAKEAWAY, "kept": 5}])
        items = saved["result"]["merged"]["items"]
        self.assertEqual((items[0]["page"], "page" in items[1]), (2, False))

    def test_comparison_changes_nothing_for_the_lock(self):
        before = self.service.status(network=False)["checks"]
        self.compare()
        self.assertEqual(self.service.status(network=False)["checks"], before)


class MergeServerTest(unittest.TestCase):
    PORT = 47694
    setUp = test_lock.ServerTest.setUp
    request = test_lock.ServerTest.request

    def test_foreign_website_cannot_start_or_save(self):
        for path in ("/papers/a/merge/start", "/papers/a/merge/save"):
            self.assertEqual(self.request(path, method="POST", body={}, origin="https://evil.example")[0], 403, path)

    def test_unknown_papers_are_clean_errors(self):
        self.assertIn(self.request("/papers/a/merge")[0], (400, 404))
        self.assertEqual(self.request("/papers/a/merge/start", method="POST", body={})[0], 400)
        self.assertEqual(self.request("/papers/a/pdf")[0], 404)
        self.assertEqual(self.request("/papers/..%2Fx/pdf")[0], 404)


if __name__ == "__main__":
    unittest.main()
