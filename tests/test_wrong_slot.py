"""What is written after one word of a pattern is not what is written after another."""
import unittest

import grounding

LAYOUTS = {
    "lines": ("Writing scenarios\nGiven [the starting state]\nWhen [the action taken]\nThen [the expected outcome]",
              "The action taken.", "The expected outcome."),
    "bullets": ("Writing scenarios\n- Given: the starting state of the system\n- When: the action the user takes\n"
                "- Then: the outcome that should follow",
                "The action the user takes.", "The outcome that should follow."),
    "one line": ("Scenario format\nGiven the starting state When the action is taken Then the expected outcome is seen.",
                 "The action is taken.", "Then the expected outcome is seen."),
    "table": ("Scenario format\n| Given | the starting state |\n| --- | --- |\n| When | the action taken |\n"
              "| Then | the expected outcome |",
              "The action taken", "Then the expected outcome."),
    "word alone": ("Scenario format\nGiven\nthe starting state\nWhen\nthe action taken\nThen\nthe expected outcome",
                   "The action taken", "The expected outcome"),
}


def backed(text, question, answer):
    share, _ = grounding.support(answer, question, [(1, {"text": text, "source": "a.pdf", "page": 1})])
    return share >= grounding.MIN_SUPPORT


class WrongSlot(unittest.TestCase):
    def test_the_part_after_another_word(self):
        for question in ("What goes after When?", 'What goes after "When" in the scenario format?',
                         "What do you write after the word When?", "What should go after 'When'?",
                         "What goes after the When line?"):
            for layout, (text, right, wrong) in LAYOUTS.items():
                with self.subTest(question=question, layout=layout):
                    self.assertTrue(backed(text, question, right))
                    self.assertFalse(backed(text, question, wrong))

    def test_a_phrase_before_the_question(self):
        text, right, wrong = LAYOUTS["lines"]
        for question in ("In the scenario format, what goes after When?",
                         "For a scenario what do you write after When?",
                         "According to the notes, what is written after When?",
                         "With the format, what goes after When?", "Following the format what goes after When?",
                         "As a tester, what goes after When?", "So what goes after When?",
                         "Which part goes after When?"):
            with self.subTest(question=question):
                self.assertTrue(backed(text, question, right))
                self.assertFalse(backed(text, question, wrong))

    def test_the_whole_pattern_is_not_rejected(self):
        self.assertTrue(backed(LAYOUTS["lines"][0], "What goes after When?",
                               "When the action is taken, then the expected outcome."))

    def test_the_next_item_of_a_list_is_not_rejected(self):
        self.assertTrue(backed("Making tea\n1. Boil the water\n2. Warm the pot\n3. Add the leaves",
                               "What goes after warm the pot?", "Add the leaves."))
        self.assertTrue(backed("Making tea\nBoiling\nWarming\nSteeping", "What goes after Warming?", "Steeping"))

    def test_a_page_that_only_names_the_pattern(self):
        for text in ("Use the Given-When-Then format.\nThe action follows the starting state.",
                     "Use the Given-When-\nThen format.\nThe action follows the starting state."):
            self.assertTrue(backed(text, "What goes after When?", "The action follows the starting state."))

    def test_a_numbered_list_elsewhere_on_the_page(self):
        text = LAYOUTS["lines"][0] + "\n1. Pick a story\n2. Write two scenarios"
        self.assertFalse(backed(text, "What goes after When?", "The expected outcome."))


if __name__ == "__main__":
    unittest.main()
