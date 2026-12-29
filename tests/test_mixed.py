"""Wrong answers put together from true words of one passage."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from grounding import MIN_SUPPORT, support, unbacked  # noqa: E402
import grounding  # noqa: E402
import guide  # noqa: E402

QUALITY = ("Dairy tests\nSniffing checks that the milk has not turned sour.\n"
           "Weighing checks that the carton holds what the label promises.")
KINDS = ("Cheese shelf\nSoft cheese\nA young wheel that must be eaten within days.\n"
         "Hard cheese\nAn old block that keeps for many months.")
ROLES = ("Boat crew\nSkipper\n- plots the course by the tide tables.\n"
         "Deckhand\n- hauls the lines onto the quay.")
ORDER = "The design phase comes before the testing phase. Deployment follows testing."


RULES = ("Only moves made on the board count. Talking to a partner is never a move.\n"
         "For instance:\nAsking a friend for advice is NOT a move. It happens away from play.\n"
         "Sliding a tile IS a move. It changes the board.")
LEVELS = ("Such toppings are tasty yet not needed. Cooks often call them garnish. "
          "They are added only when the budget allows.")


def results(text):
    return [(1, {"source": "a.pdf", "page": 1, "needs_check": False, "text": text})]


class Mixed(unittest.TestCase):
    def backed(self, text, question, answer):
        return support(answer, question, results(text))[0] >= MIN_SUPPORT

    def test_one_terms_definition_given_for_another(self):
        for text, question, answer in (
                (QUALITY, "What does sniffing check?", "That the carton holds what the label promises."),
                (KINDS, "What is a soft cheese?", "An old block that keeps for many months."),
                (KINDS, "What is a hard cheese?", "A young wheel that must be eaten within days."),
                (ROLES, "What does the skipper do?", "Hauls the lines onto the quay.")):
            self.assertFalse(self.backed(text, question, answer), question)
            self.assertEqual(unbacked(answer, question, results(text))["reasons"], ["mixed"])

    def test_an_order_turned_round(self):
        self.assertFalse(self.backed(ORDER, "Which comes first?",
                                     "The testing phase comes before the design phase."))

    def test_right_answers_stay_supported(self):
        for text, question, answer in (
                (QUALITY, "What does sniffing check?", "That the milk has not turned sour."),
                (KINDS, "What is a soft cheese?", "A young wheel that must be eaten within days."),
                (KINDS, "What is a hard cheese?", "An old block that keeps for many months."),
                (ROLES, "What does the deckhand do?", "Hauls the lines onto the quay."),
                (ORDER, "What comes before testing?", "The design phase comes before the testing phase."),
                ("At rehearsal, the choir picks songs.", "What happens at rehearsal?",
                 "The choir picks songs at rehearsal.")):
            self.assertTrue(self.backed(text, question, answer), f"{question} {answer}")

    def test_a_reason_for_the_questions_own_not(self):
        question = "Why is \"Asking a friend for advice\" not a move?"
        self.assertTrue(self.backed(RULES, question, "It is not a move because it happens away from play "
                                    "rather than on the board."))
        # The notes say this one is a move, so a reason for why it is not must not pass.
        self.assertFalse(self.backed(RULES, "Why is \"Sliding a tile\" not a move?",
                                     "It is not a move because it changes the board."))
        self.assertFalse(self.backed(RULES, question, "It is not a move because it does not happen away from play."))

    def test_two_predicates_from_two_sentences(self):
        question = "What about these toppings?"
        self.assertTrue(self.backed(LEVELS, question, "These toppings are tasty yet not needed "
                                    "and are added only when the budget allows."))
        for answer in ("These toppings are not tasty but are budget and are added only when the budget allows.",
                       "These toppings are tasty but not often called garnish and are added only when the budget allows."):
            self.assertFalse(self.backed(LEVELS, question, answer), answer)

    def test_reworded_right_answers(self):
        for text, question, answer in (
                ("The light reactions produce ATP.", "Where is ATP made?",
                 "ATP is produced in the light reactions."),
                ("When income increases, demand rises.", "When does demand rise?",
                 "Demand rises when income increases.")):
            self.assertTrue(self.backed(text, question, answer), answer)

    def test_a_guide_line_with_another_verb(self):
        page = [{"source": "a.pdf", "page": 1, "needs_check": False,
                 "text": "The client sends a request to the server. The server returns a response to the client."}]
        self.assertIsNotNone(guide.backed("The client gets a response from the server.", page))

    def test_a_plural_in_ies(self):
        notes = ("Pastries\nServe each <filling> in a <shell> with a <glaze>.\n"
                 "Recipes list the oven heat for every tray.")
        answer = "Each filling is served in a shell with a glaze."
        self.assertTrue(self.backed(notes, "How are pastries served?", answer))
        self.assertTrue(self.backed("Cookies are stored by the browser.", "Where is a cookie stored?",
                                    "A cookie is stored by the browser."))

    def test_the_step_beside_the_one_asked_about(self):
        steps = "Build steps\n1. Compile the code.\n2. Run the unit tests.\n3. Package the program.\n4. Deploy the package."
        self.assertTrue(self.backed(steps, "What comes after the unit tests?", "Package the program."))
        self.assertTrue(self.backed(steps, "What is done before packaging the program?", "Run the unit tests."))
        self.assertFalse(self.backed(steps, "What comes after the unit tests?", "Compile the code."))

    def test_after_or_before_said_of_something_else(self):
        events = ("Film club\nScreening night\n- Members watch the chosen film with guests.\n"
                  "Debrief\n- Members talk over what to change.")
        for question in ("What does the screening do after the interval?",
                         "What happens in the screening next week?"):
            self.assertFalse(self.backed(events, question, "Members talk over what to change."), question)

    def test_rows_that_are_close(self):
        for text, question, answer in (
                ("Proposal due: week 3\nReport due: week 9\nProject report marks: 30",
                 "When is the project report due?", "Week 9"),
                ("Memory: 16 GB\nRAM speed: 3200 MHz", "How big is RAM?", "16 GB"),
                ("L1 cache: 32 KB\nL2 cache: 256 KB", "How big is the L2 cache?", "256 KB")):
            self.assertTrue(self.backed(text, question, answer), question)
        self.assertFalse(self.backed("L1 cache: 32 KB\nL2 cache: 256 KB", "How big is the L2 cache?", "32 KB"))

    def test_a_guide_line_naming_the_term_that_does_it(self):
        notes = ("A stack is a list where items are added and removed at one end.\n"
                 "Push adds an item to the top. Pop removes an item from the top.")
        page = [{"source": "a.pdf", "page": 1, "needs_check": False, "text": notes}]
        for line in ("A stack adds an item to the top with push.",
                     "A stack removes an item from the top with pop."):
            self.assertIsNotNone(guide.backed(line, page), line)
        for line in ("A stack adds an item to the top with pop.",
                     "A stack removes an item from the top with push.",
                     "Push removes an item from the top."):
            self.assertIsNone(guide.backed(line, page), line)

    def test_a_number_from_another_row(self):
        for text in ("Quiz 1: 10%\nProject: 40%\nFinal: 50%", "Quiz 1: 10%, Project: 40%, Final: 50%.",
                     "Part | Weight\nQuiz 1 | 10%\nProject | 40%\nFinal | 50%",
                     "Quiz 1\n10% of the grade\nProject\n40% of the grade\nFinal\n50% of the grade"):
            self.assertTrue(self.backed(text, "How much is the project worth?", "40%"), text)
            self.assertFalse(self.backed(text, "How much is the project worth?", "50%"), text)

    def test_a_row_in_another_unit_of_the_same_kind(self):
        for text, question, wrong, right in (
                ("Disk size: 512 GB\nCache size: 8 MB", "How big is the cache?", "512 GB", "8 MB"),
                ("Exam length: 2 hours\nQuiz length: 20 minutes", "How long is the quiz?",
                 "2 hours", "20 minutes"),
                ("Demo due: week 9\nReport due: 12 March", "When is the report due?",
                 "Week 9", "12 March"),
                ("Exam worth: 50%\nProject worth: 30 marks", "What is the project worth?",
                 "50%", "30 marks"),
                ("Archive size: 4 TB\nIndex size: 700 KB", "How large is the index?", "4 TB", "700 KB")):
            self.assertFalse(self.backed(text, question, wrong), question)
            self.assertTrue(self.backed(text, question, right), question)

    def test_a_row_in_a_unit_the_check_does_not_know(self):
        for text, question, wrong, right in (
                ("Disk size: 500 MB\nDisk speed: 90 MB/s", "What is the disk speed?", "500 MB", "90 MB/s"),
                ("Class size: 6 students\nTeam size: 4 people", "What is the team size?",
                 "6 students", "4 people"),
                ("Demo due: week 9\nReport due: 12/03", "When is the report due?", "Week 9", "12/03"),
                ("Memory: 16 GB\nClock speed: 3 GHz", "What is the clock speed?", "16 GB", "3 GHz")):
            self.assertFalse(self.backed(text, question, wrong), question)
            self.assertTrue(self.backed(text, question, right), question)

    def test_a_topic_named_in_one_sentence_and_answered_in_the_next(self):
        plants = ("Plants make their own food in the leaves. Light energy turns carbon dioxide "
                  "and water into glucose.")
        project = "The project is a website for a local club. Students work in groups of four."
        self.assertTrue(self.backed(plants, "How do plants make their own food?",
                                    "Light energy turns carbon dioxide and water into glucose."))
        self.assertTrue(self.backed(project, "How is the project for the club done?",
                                    "Students work in groups of four."))
        for text, question, answer in (
                ("Mitochondria release energy from sugar. Ribosomes make proteins.",
                 "What do mitochondria do?", "They make proteins."),
                ("Supervised learning is used for classification. Unsupervised learning is used "
                 "for clustering.", "What is supervised learning used for?",
                 "Unsupervised learning is used for clustering."),
                ("The telegraph carried messages over long distances. The railway moved coal from "
                 "the mines to the cities.", "What did the telegraph do?",
                 "The railway moved coal from the mines to the cities.")):
            self.assertFalse(self.backed(text, question, answer), answer)

    def test_a_guide_line_under_the_wrong_term(self):
        notes = ("Cohesion measures how closely the parts of a module belong together.\n"
                 "Coupling measures how much one module depends on another module.")
        page = [{"source": "a.pdf", "page": 1, "needs_check": False, "text": notes}]
        self.assertIsNone(guide.backed("Coupling measures how closely the parts of a module belong together.", page))
        self.assertIsNotNone(guide.backed("Cohesion measures how closely the parts of a module belong together.", page))


class Stray(unittest.TestCase):
    """What is said of one thing, given for another in running prose."""

    NET = ("A router forwards packets between networks. A switch connects devices inside one "
           "network. A firewall blocks unwanted traffic.")
    BIO = ("Arteries carry blood away from the heart and veins carry blood back to the heart. "
           "Capillaries let oxygen pass into the tissues.")

    def backed(self, text, question, answer):
        share, source = support(answer, question, [(1, {"page": 1, "text": text})])
        return source is not None and share >= MIN_SUPPORT

    def test_another_sentence_or_clause(self):
        for text, question, answer in (
                (self.NET, "What does a router do?", "It blocks unwanted traffic."),
                (self.NET, "Which device connects devices inside one network?", "A router."),
                (self.BIO, "What lets oxygen pass into the tissues?", "Arteries.")):
            self.assertFalse(self.backed(text, question, answer), question)

    def test_the_right_one(self):
        for text, question, answer in (
                (self.NET, "What does a router do?", "It forwards packets between networks."),
                (self.BIO, "What do capillaries do?", "They let oxygen pass into the tissues."),
                (self.BIO, "Why does oxygen reach the tissues?",
                 "Capillaries let oxygen pass into the tissues.")):
            self.assertTrue(self.backed(text, question, answer), question)


class Doers(unittest.TestCase):
    PARTS = ("Cell parts\nRibosomes assemble proteins from amino acids. The Golgi body packages proteins "
             "for export. Lysosomes break down worn out parts.")
    STEPS = "Deployment\n1. Build the image.\n2. Scan it for flaws.\n3. Push it to the registry."
    SORTS = "Merge sort is faster than bubble sort on large lists because it halves the input."

    def backed(self, text, question, answer):
        return support(answer, question, results(text))[0] >= MIN_SUPPORT

    def test_what_something_else_does(self):
        for text, question, answer in (
                (self.PARTS, "What do ribosomes do?", "They package proteins for export."),
                (self.PARTS, "What does the Golgi body do?", "It breaks down worn out parts."),
                (self.STEPS, "What is the third step?", "Scan it for flaws."),
                (self.SORTS, "Which is faster?", "Bubble sort is faster than merge sort.")):
            self.assertFalse(self.backed(text, question, answer), answer)

    def test_the_right_ones(self):
        for text, question, answer in (
                (self.PARTS, "What do ribosomes do?", "They assemble proteins from amino acids."),
                (self.STEPS, "What is the last step?", "Push it to the registry."),
                (self.SORTS, "Which is faster?", "Merge sort is faster than bubble sort."),
                ("A cache keeps copies. When full, the cache evicts the oldest. The collector evicts nothing.",
                 "What does a cache do?", "It evicts the oldest."),):
            self.assertTrue(self.backed(text, question, answer), answer)

    def test_only_a_subject_and_its_verb_are_judged(self):
        notes = ("The lexer splits source code into tokens. The parser mainly builds a tree. "
                 "The printer emits code.")
        for answer in ("It mainly splits source code into tokens.", "Splitting source code into tokens."):
            self.assertFalse(grounding.other_doer(answer, "What does the lexer do?", notes), answer)


class SavedCases(unittest.TestCase):
    """Made-up cases, no model. The counts are what the checks do today, misses included."""

    def test_counts(self):
        sets = json.loads((Path(__file__).parent / "fixtures" / "label_cases.json").read_text("utf-8"))
        # (right answers Supported, of), (wrong answers Supported, of)
        expected = {"written_before_the_checks": ((21, 21), (1, 16)),
                    "worded_to_trip": ((11, 13), (0, 0)),
                    "after_review": ((30, 36), (0, 6))}
        for name, cases in sets.items():
            got = []
            for kind in ("right", "wrong"):
                of = [c for c in cases if c["expected"] == kind]
                got.append((sum(support(c["answer"], c["question"], results(c["passage"]))[0] >= MIN_SUPPORT
                                for c in of), len(of)))
            self.assertEqual(tuple(got), expected[name], name)


class MadeConditionTest(unittest.TestCase):
    PAGE = ("These jobs are needed for the launch. If even one urgent job is not finished, "
            "the launch is cancelled.\nAsk whether the launch can happen without the job.")

    def test_words_of_one_rule_made_the_condition_of_something_else(self):
        self.assertTrue(grounding.made_condition(
            "A job is urgent if even one is not finished and the launch is cancelled.", self.PAGE))

    def test_the_rule_itself_and_other_conditions_pass(self):
        for claim in ("The launch is cancelled if even one urgent job is not finished.",
                      "A job is urgent when it is needed for the launch.",
                      "The launch is cancelled."):
            self.assertFalse(grounding.made_condition(claim, self.PAGE), claim)


if __name__ == "__main__":
    unittest.main()
