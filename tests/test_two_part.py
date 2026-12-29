"""A question that asks two things is answered half by half. No model is used."""
import contextlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import answer  # noqa: E402
import server  # noqa: E402
import traces  # noqa: E402

PAGES = {page: {"page": page, "source": "a.pdf", "needs_check": False, "text": text}
         for page, text in ((1, "The membrane controls what enters the cell."),
                            (2, "The nucleus stores genes."))}
TWO = "What does a membrane control and what does a nucleus store?"
FIRST, SECOND = "What does a membrane control?", "What does a nucleus store?"


def split(question, reply):
    with mock.patch.object(answer, "chat", return_value=reply):
        return answer.split(question)


class SplitTest(unittest.TestCase):
    def test_two_separate_questions_are_split(self):
        self.assertEqual(split(TWO, f"{FIRST}\n{SECOND}"), [FIRST, SECOND])

    def test_a_single_question_or_a_list_is_never_shown_to_the_model(self):
        for question in (FIRST, "What is the order of push, peek and pop?",
                         "What happens when a test fails and is retried?",
                         "How does a tree store energy in the day and in the night?",
                         "Is a stack faster than a queue and why?"):
            with mock.patch.object(answer, "chat", side_effect=AssertionError):
                self.assertIsNone(answer.split(question))

    def test_halves_that_cannot_be_trusted_are_refused(self):
        question = "What is a heap and how is a queue built?"
        for reply in ("What is a heap?\nHow is it built?",  # points at something
                      "What is a binary heap?\nHow is a queue built?",  # a word not asked
                      question,  # one line
                      "What is a heap?\nWhat is a heap?"):
            self.assertIsNone(split(question, reply), reply)

    def test_a_half_that_lost_what_it_is_about_is_refused(self):
        for question, first, second in (
                ("Who was Ada and what was her work?", "Who was Ada?", "What was her work?"),
                ("What is mitosis and why is the process important?",
                 "What is mitosis?", "Why is the process important?"),
                ("What rule covers an unclear need and who must decide?",
                 "What rule covers an unclear need?", "Who must decide?"),
                ("When is the midterm and where is the venue?",
                 "When is the midterm?", "Where is the venue?"),
                ("In a heap, what is the root and what is the height?",
                 "In a heap, what is the root?", "What is the height?"),
                ("What is the worst case of quicksort and what is the best case?",
                 "What is the worst case of quicksort?", "What is the best case?"),
                ("What is a leaf and what is the depth in a decision tree?",
                 "What is a leaf?", "What is the depth in a decision tree?"),
                ("What is the pivot and what is the worst case in quicksort?",
                 "What is the pivot?", "What is the worst case in quicksort?"),
                ("What causes rust and how do you stop the damage?",
                 "What causes rust?", "How do you stop the damage?"),
                ("What is a stack and what does push do?",
                 "What is a stack?", "What does push do?"),
                ("What does rollback do in a transaction and what does a commit do?",
                 "What does rollback do in a transaction?", "What does a commit do?")):
            self.assertIsNone(split(question, f"{first}\n{second}"), question)

    def test_a_half_may_use_only_words_of_the_other(self):
        lines = ["What is a heap?", "How is a heap built?"]
        self.assertEqual(split("What is a heap and how is it built?", "\n".join(lines)), lines)

    def test_a_comparison_is_split_only_when_it_stays_whole(self):
        lines = ["What is a heap?", "How is a heap different from a queue?"]
        self.assertEqual(split("What is a heap and how is it different from a queue?",
                               "\n".join(lines)), lines)
        self.assertIsNone(split(
            "What is the difference between how a cat eats and how a dog eats?",
            "What is the difference between how a cat eats?\nHow does a dog eat?"))
        self.assertIsNone(split("How is a heap different from a queue and how is a queue used?",
                                "How is a heap used?\nHow is a queue used?"))


class AskTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        found = lambda question, *a: [(1, PAGES[1 if "membrane" in question else 2])]
        for target, name, value in (
                (server, "HISTORY", data / "history.json"), (server, "use_ollama", lambda: None),
                (server, "in_subject", lambda s, subject: s),
                (server, "scoped", lambda s, d: (None, None, False, [])),
                (server, "load_index", lambda *a: ([], [])), (server, "search", found),
                (server, "notes", lambda: {"a.pdf": (data, list(PAGES.values()))}),
                (traces, "_path", lambda: data / "traces.json")):
            patched = mock.patch.object(target, name, value)
            patched.start()
            self.addCleanup(patched.stop)

    def ask(self, question, *said, **kwargs):
        with mock.patch.object(answer, "chat", side_effect=list(said)), \
                contextlib.redirect_stderr(None):
            return server.ask(question, ["a.pdf"], **kwargs)

    def test_each_half_has_its_own_passages_citation_and_label(self):
        reply = self.ask(TWO, f"{FIRST}\n{SECOND}", PAGES[1]["text"], "YES",
                         "The nucleus stores ribosomes.", "The nucleus stores ribosomes.")
        first, second = reply["parts"]
        self.assertEqual((first["read_as"], first["status"], first["page"]), (FIRST, "supported", 1))
        self.assertEqual((second["read_as"], second["status"], second["page"]),
                         (SECOND, "unverified", None))
        self.assertEqual([[p["page"] for p in half["passages"]] for half in reply["parts"]],
                         [[1], [2]])
        self.assertEqual(reply["status"], "unverified")
        (saved,) = server.load_history()
        self.assertEqual((saved["question"], saved["reply"]), (TWO, reply))

    def test_a_question_that_is_not_split_is_answered_as_one(self):
        reply = self.ask(TWO, TWO, PAGES[1]["text"], "YES")
        self.assertNotIn("parts", reply)
        self.assertEqual(reply["page"], 1)

    def test_a_follow_up_keeps_the_words_the_rewrite_brought_in_under_check(self):
        with mock.patch.object(server, "generate", wraps=answer.generate) as generate:
            self.ask("And what about it and what does a nucleus store?", TWO,
                     f"{FIRST}\n{SECOND}", PAGES[1]["text"], "YES", PAGES[2]["text"], "YES",
                     history=[{"question": "a", "answer": "b"}])
        self.assertEqual({call.args[2] for call in generate.call_args_list},
                         {"And what about it and what does a nucleus store?"})


if __name__ == "__main__":
    unittest.main()
