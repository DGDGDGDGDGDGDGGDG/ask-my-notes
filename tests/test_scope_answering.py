"""Questions and quizzes within a scope, on made-up passages with a stub model."""
import json
import random
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import answer  # noqa: E402
import quiz  # noqa: E402
import search  # noqa: E402
import server  # noqa: E402
from grounding import MIN_SUPPORT, support  # noqa: E402
from test_find import Notes  # noqa: E402


def lecture(word):
    """A passage long enough to be asked about."""
    return (f"A {word} is a fixed length of work that the team plans at the start and "
            f"reviews at the end, so that the {word} gives everyone a regular point to "
            "look at what was built and to agree what to change next time.")


def answer_from_passage(instructions, message):
    """Stands in for the model: it answers with words of the first passage it was given."""
    if instructions == answer.VERIFY:
        return "YES"
    word = re.search(r"A (\w+) is a fixed length of work", message)[1]
    drafted = f"A {word} is a fixed length of work that the team plans at the start."
    if instructions == quiz.INSTRUCTIONS:
        return f"Q: What does the team call its planned {word}?\nA: {drafted}"
    return drafted


class Scoped(Notes):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(search, "DATA", self.data),
                      mock.patch.object(server, "HISTORY", self.data / "history.json"),
                      mock.patch.object(server, "use_ollama"),
                      mock.patch.object(search, "embed", lambda texts: [[1.0, 0.0] for _ in texts])):
            patch.start()
            self.addCleanup(patch.stop)
        self.chat = mock.Mock(side_effect=answer_from_passage)
        for module in (answer, quiz):
            patch = mock.patch.object(module, "chat", self.chat)
            patch.start()
            self.addCleanup(patch.stop)
        self.add("week1.pdf", lecture("sprint"), lecture("backlog"))
        self.add("week7.pdf", lecture("retrospective"), lecture("standup"))
        self.all = ["week1.pdf", "week7.pdf"]

    def test_filtered_study_material_uses_one_catalog_and_picks_up_new_notes(self):
        sources = ["week7.pdf", "week1.pdf", "week7.pdf"]
        scope = {"pages": {"from": 1, "to": 1}}
        with mock.patch.object(server, "catalog", wraps=server.catalog) as catalog:
            passages, *_ = server.study_passages(sources, scope, None)
            self.assertEqual([p["source"] for p in passages], ["week1.pdf", "week7.pdf"])
            self.assertEqual(catalog.call_count, 1)
            self.add("week7.pdf", "New text")
            updated, *_ = server.study_passages(sources, scope, None)
            self.assertEqual(updated[1]["text"], "New text")
            self.assertEqual(catalog.call_count, 2)

    def test_no_filter_searches_the_same_passages_as_before(self):
        before = server.ask("What is a sprint?", self.all)
        everything = {"files": self.all, "sections": [], "kinds": []}
        after = server.ask("What is a sprint?", self.all, scope=everything)
        self.assertNotEqual(before.pop("trace"), after.pop("trace"))  # each asking has its own
        self.assertEqual(before, after)
        self.assertNotIn("scope_text", after)
        passages = search.search("What is a sprint?", *search.load_index(self.all))
        self.assertEqual([p["text"] for p in after["passages"]], [p["text"] for _, p in passages])

    def test_cited_lines_come_from_inside_the_scope(self):
        reply = server.ask("What is a sprint?", self.all, scope={"files": ["week7.pdf"], "pages": {"from": 2, "to": 2}})
        self.assertEqual((reply["status"], reply["source"], reply["page"]), ("supported", "week7.pdf", 2))
        self.assertIn(reply["quote"].split("\n")[0], lecture("standup"))
        self.assertEqual({(p["source"], p["page"]) for p in reply["passages"]}, {("week7.pdf", 2)})
        self.assertEqual(reply["scope_text"], "files: week7.pdf; page 2")
        self.assertEqual(server.load_history()[-1]["reply"]["scope_text"], reply["scope_text"])

    def test_the_cited_file_is_the_one_the_lines_came_from(self):
        results = [(1, {"source": name, "page": 1, "text": f"Week summary\nThe team calls its planned work a {word}."})
                   for name, word in (("a.pdf", "sprint"), ("b.pdf", "backlog"))]
        with mock.patch.object(answer, "chat", side_effect=["The team calls its planned work a backlog.", "YES"]):
            reply = answer.generate("What is the planned work called?", results)
        self.assertEqual((reply["status"], reply["source"]), ("supported", "b.pdf"))

    def test_empty_scope_drafts_nothing(self):
        empty = {"kinds": ["table"]}
        history = [{"question": "What is a sprint?", "answer": "Work."}]
        with mock.patch.object(search, "embed", side_effect=AssertionError("no model")):
            for reply in (server.ask("And that?", self.all, history, empty),
                          server.quiz(self.all, [], empty)):
                self.assertEqual(reply, {"scope_empty": True, "scope_text": "only table"})
        self.chat.assert_not_called()
        server.use_ollama.assert_not_called()
        self.assertEqual(server.load_history(), [])

    def test_a_damaged_history_is_reported_and_not_overwritten(self):
        path = self.data / "history.json"
        for damaged in ('[{"question": "What', "{}", "[5]", '[{"question": "q"}]'):
            path.write_text(damaged, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "history.json .* damaged"):
                server.load_history()
            reply = server.ask("What is a sprint?", self.all)
            self.assertEqual(reply["status"], "supported")
            self.assertIn("was not saved", reply["warnings"][-1])
            self.assertEqual(path.read_text(encoding="utf-8"), damaged)

    def test_words_the_rewrite_brings_in_need_support(self):
        # An earlier answer, from outside the scope, gets into the rewritten question.
        rewritten = "Why is a sprint limited to Zephyr budgeting?"
        history = [{"question": "What limits a sprint?", "answer": "Zephyr budgeting."}]
        for drafted in ("A sprint is limited to Zephyr budgeting.",
                        "A sprint is a fixed length of work that the team plans at the start, "
                        "limited to Zephyr budgeting.",
                        "Yes."):
            self.chat.side_effect = lambda instructions, message: (
                rewritten if instructions == answer.REWRITE else drafted)
            reply = server.ask("Why?", self.all, history, {"files": ["week1.pdf"]})
            self.assertEqual((reply["status"], reply["read_as"]), ("unverified", rewritten), drafted)

    def test_words_from_the_rewrite_do_not_raise_the_score(self):
        def passage(text):
            return [(1, {"page": 1, "text": text})]
        # The passage never mentions kanban, however many of the rewrite's words it holds.
        share, _ = support("Yes, kanban requires estimation.", "Does kanban require estimation?",
                           passage("Scrum requires estimation."), "Does kanban require it?")
        self.assertLess(share, MIN_SUPPORT)
        # "Zephyr" is made up: the sprint words the rewrite added must not outweigh it.
        claim = "A sprint backlog limits velocity using Zephyr estimates."
        found = passage("The sprint backlog limits velocity.\nTeams record estimates.")
        rewritten = "What do the sprint backlog estimates do?"
        plain, _ = support(claim, "What do they do?", found)
        share, _ = support(claim, rewritten, found, "What do they do?")
        self.assertLessEqual(share, plain)

    def test_a_rewritten_follow_up_that_the_scope_backs_is_supported(self):
        self.chat.side_effect = lambda instructions, message: (
            "What is a sprint?" if instructions == answer.REWRITE
            else "YES" if instructions == answer.VERIFY
            else "A sprint is a fixed length of work that the team plans at the start.")
        history = [{"question": "What is work?", "answer": "A sprint."}]
        reply = server.ask("And that one?", self.all, history, {"files": ["week1.pdf"]})
        self.assertEqual(reply["status"], "supported")

    def test_ask_and_quiz_say_when_a_kind_filter_leaves_out_unknown_notes(self):
        self.add("old.pdf", lecture("kanban"), lines=None, kinds=[[1, 1, "unknown"]])
        both = self.all + ["old.pdf"]
        left_out = "with no record of their kind, were left out by the kind filter: 1."
        for reply in (server.ask("What is a sprint?", both, scope={"kinds": ["text"]}),
                      server.quiz(both, [], {"kinds": ["text"]}),
                      server.ask("What is kanban?", both, scope={"files": ["old.pdf"], "kinds": ["text"]}),
                      server.quiz(both, [], {"files": ["old.pdf"], "kinds": ["text"]})):
            self.assertIn(left_out, " ".join(reply["warnings"]))
        self.assertIn(left_out, " ".join(server.load_history()[-1]["reply"].get("warnings", [left_out])))
        self.assertNotIn("warnings", server.ask("What is a sprint?", both, scope={"files": ["week1.pdf"], "kinds": ["text"]}))
        self.assertNotIn("warnings", server.ask("What is a sprint?", both))

    def test_duplicate_sources_keep_kind_warnings_without_duplicate_study_text(self):
        self.add("old.pdf", lecture("kanban"), lines=None, kinds=[[1, 1, "unknown"]])
        sources = ["old.pdf", "week1.pdf"] * 2
        passages, _, _, warnings = server.study_passages(sources, {"kinds": ["text"]}, None)
        self.assertEqual([p["page"] for p in passages], [1, 2])
        self.assertIn("left out by the kind filter: 2.", " ".join(warnings))

    def test_quiz_stays_inside_the_scope(self):
        random.seed(1)
        asked = []
        for _ in range(8):
            item = server.quiz(self.all, asked, {"files": ["week1.pdf"]})
            self.assertEqual((item["source"], item["scope_text"]), ("week1.pdf", "files: week1.pdf"))
            self.assertNotIn("retrospective", json.dumps(item))
            self.assertNotIn("standup", json.dumps(item))
            asked.append((item["source"], item["page"]))
        for call in self.chat.call_args_list:
            self.assertNotRegex(call.args[1], "retrospective|standup")

    def test_quiz_on_a_thin_scope_says_so(self):
        self.add("thin.pdf", "Too short to ask about.")
        with self.assertRaisesRegex(ValueError, "Could not make a checked question from this scope"):
            server.quiz(self.all + ["thin.pdf"], [], {"files": ["thin.pdf"]})
        self.chat.assert_not_called()

    def test_a_scope_that_cannot_be_honoured_is_refused(self):
        for scope in ({"sections": [{"file": "week1.pdf", "id": "gone-1"}]}, {"pages": {"from": 9, "to": 9}},
                      {"files": []}, {"files": ["removed.pdf"]}, {"kinds": ["video"]}):
            with self.assertRaises(ValueError, msg=scope):
                server.ask("What is a sprint?", self.all, scope=scope)
        self.chat.assert_not_called()

    def test_request_carries_the_scope(self):
        body = json.dumps({"question": "q", "sources": ["a"], "scope": {"kinds": ["text"]}})
        self.assertEqual(server.read_request("/api/ask", body)[3], {"kinds": ["text"]})
        self.assertEqual(server.read_request("/api/quiz", body.replace("question", "q"))[2], {"kinds": ["text"]})


if __name__ == "__main__":
    unittest.main()
