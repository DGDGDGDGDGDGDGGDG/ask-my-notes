import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import answer  # noqa: E402

RESULTS = [(1, {"page": 3, "source": "a.pdf", "text": "The membrane controls what enters the cell."})]
QUESTION = "What does the membrane control?"
BACKED = "The membrane controls what enters the cell."


class SecondCheck(unittest.TestCase):
    def reply(self, *said):
        with mock.patch.object(answer, "chat", side_effect=list(said)) as chat:
            reply = answer.generate(QUESTION, RESULTS)
        self.assertEqual(chat.call_count, len(said))
        return reply

    def test_supported_needs_a_yes(self):
        for yes in ("YES", "Yes.", "**Yes**"):
            self.assertEqual(self.reply(BACKED, yes)["status"], "supported", yes)

    def test_anything_else_is_not_verified_and_no_other_draft_is_tried(self):
        for said in ("NO", "No, yes is wrong.", "Yesterday",
                     "Yes, but it is about a different step", "YES or NO", "I think so", ""):
            reply = self.reply(BACKED, said)
            self.assertEqual((reply["status"], reply["page"], reply["quote"]),
                             ("unverified", None, None), said)
            self.assertEqual(reply["unbacked"], {"spans": [], "reasons": ["second"]})

    def steps(self, *said):
        told = []
        with mock.patch.object(answer, "chat", side_effect=list(said)):
            answer.generate(QUESTION, RESULTS, step=told.append)
        return told

    def test_each_step_is_told_before_it_is_done(self):
        written = ["Writing an answer", "Checking the answer against your notes"]
        second = "Checking the answer a second time"
        self.assertEqual(self.steps(BACKED, "YES"), [*written, second])
        self.assertEqual(self.steps("The nucleus stores genes.", BACKED, "YES"),
                         [*written, "Trying the answer again", written[1], second])

    def test_an_answer_the_code_rejects_is_never_sent_to_be_confirmed(self):
        reply = self.reply("The nucleus stores genes.", "The nucleus stores genes.")
        self.assertEqual(reply["status"], "unverified")
        self.assertNotIn("second", reply["unbacked"]["reasons"])

    # The answer stands in the sentence after the one the question is worded like.
    BESIDE = [(1, {"page": 2, "source": "a.pdf",
                   "text": "Lock kinds\nOne kind is what we call a shared lock.\n"
                           "Many readers can hold it at once.\nNobody can write while it is held."})]
    ASKED, SAID = "Can anyone write while a shared lock is held?", "Nobody can write while it is held."

    def test_the_model_may_overrule_the_neighbouring_statement_rules(self):
        for reply, status, reasons in (("YES", "supported", None), ("NO", "unverified", ["mixed"])):
            with mock.patch.object(answer, "chat", side_effect=[self.SAID, self.SAID, reply]) as chat:
                result = answer.generate(self.ASKED, self.BESIDE)
            self.assertEqual((chat.call_count, result["status"]), (3, status))
            if reasons:
                self.assertEqual(result["unbacked"]["reasons"], reasons)
            else:
                self.assertEqual((result["page"], result["text"]), (2, self.SAID))

    def test_it_may_not_overrule_a_wrong_step(self):
        passage = [(1, {"page": 1, "text": "1. Wash the leaf.\n2. Dry it flat.\n3. Press it in a book."})]
        with mock.patch.object(answer, "chat", side_effect=["Dry it flat.", "Dry it flat."]) as chat:
            result = answer.generate("What is the third step?", passage)
        self.assertEqual((chat.call_count, result["status"]), (2, "unverified"))


if __name__ == "__main__":
    unittest.main()
