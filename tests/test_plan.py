"""Revision plan, on made-up notes. No model is called."""
import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dates  # noqa: E402
import mindmap  # noqa: E402
import plan  # noqa: E402

TODAY = datetime.date(2027, 3, 1)


def listed(*lines, source="rivers.pdf", subject_of=None):
    """The Important dates of one made-up page per line."""
    passages = [{"source": source, "page": n, "text": line, "needs_check": False}
                for n, line in enumerate(lines, 1)]
    with mock.patch.object(dates.find, "hard_pages", return_value=set()):
        return dates.collect({source: (Path("."), passages)}, subject_of or {}, TODAY)["items"]


def tree(*titles, missed, source="rivers.pdf"):
    notes = [{"source": source, "page": n, "title": title, "text": "made up"}
             for n, title in enumerate(titles, 1)]
    files = {source: {"pages": len(titles), "sections": {"method": "none", "sections": []}}}
    return mindmap.build(notes, files, [(source, page) for page in missed])


def build(items=(), branches=(), due=(), later=(), subject_of=None, names=None):
    return plan.build(TODAY, list(items), list(branches), list(due), list(later),
                      subject_of or {}, names or {})


def topics(made):
    """{date: [(topic, gone over again)]}"""
    return {day["date"]: [(t["name"], t["again"]) for t in day["topics"]]
            for day in made["days"] if day["topics"]}


class Plan(unittest.TestCase):
    def test_weak_topics_are_placed_before_the_test_and_gone_over_the_day_before(self):
        made = build(listed("Midterm test on 5 March 2027."),
                     tree("Deltas", "Meanders", "Silt", missed=[2, 2, 3]))
        self.assertEqual({"2027-03-01": [("Meanders", False)], "2027-03-02": [("Silt", False)],
                          "2027-03-04": [("Meanders", True), ("Silt", True)]}, topics(made))
        test = made["days"][-1]
        self.assertEqual(("2027-03-05", "5 March 2027"), (test["date"], test["tests"][0]["written"]))
        self.assertEqual("5 March 2027", made["subjects"][0]["test"]["written"])

    def test_more_topics_than_days_are_shared_out(self):
        made = build(listed("Quiz on 3 March 2027."),
                     tree("Deltas", "Meanders", "Silt", missed=[1, 2, 3]))
        self.assertEqual([("Deltas", False), ("Silt", False)], topics(made)["2027-03-01"])
        self.assertEqual([("Meanders", False), ("Deltas", True), ("Silt", True)], topics(made)["2027-03-02"])

    def test_an_unsure_date_is_listed_and_not_planned_around(self):
        made = build(listed("Quiz on 5 March.", "The final exam on 9 March 2027 may be moved.",
                            "Test in week 7."), tree("Deltas", missed=[1]))
        self.assertIsNone(made["subjects"][0]["test"])
        self.assertEqual(["5 March", "9 March 2027", "week 7"], sorted(
            (item["written"] for item in made["unsure"]), key=["5 March", "9 March 2027", "week 7"].index))
        self.assertFalse([day for day in made["days"] if day["tests"]])
        self.assertEqual({"2027-03-01": [("Deltas", False)]}, topics(made))

    def test_two_dates_for_one_test_are_both_unsure(self):
        made = build(listed("Midterm on 5 March 2027.", "Midterm on 12 March 2027."))
        self.assertEqual(2, len(made["unsure"]))
        self.assertEqual([], made["subjects"])

    def test_a_hand_in_or_sign_up_date_is_not_a_test(self):
        made = build(listed("Submit the test report by 5 March 2027.",
                            "Exam registration closes 6 March 2027.", "Lab test on 8 March 2027."))
        self.assertEqual("8 March 2027", made["subjects"][0]["test"]["written"])
        self.assertEqual(["2027-03-05", "2027-03-06"],
                         [day["date"] for day in made["days"] if day["dates"]])

    def test_a_line_that_only_mentions_a_test_is_unsure(self):
        for line in ("Midterm revision lecture on 4 March 2027.", "Practice quiz on 4 March 2027.",
                     "Consultation for the final exam: 4 March 2027.", "Exam solutions uploaded 4 March 2027.",
                     "Midterm marks will be out by 4 March 2027.", "Quiz 1 review session, 4 March 2027",
                     "Exam appeal closes 4 March 2027.", "The quiz covers lectures up to 4 March 2027.",
                     "Last updated 4 March 2027: exam format", "Make-up quiz on 4 March 2027."):
            made = build(listed(line), tree("Deltas", missed=[1]))
            self.assertEqual((["4 March 2027"], None), ([u["written"] for u in made["unsure"]],
                                                        made["subjects"][0]["test"]), line)
            self.assertFalse([day for day in made["days"] if day["tests"]], line)

    def test_real_test_lines_are_still_planned_around(self):
        for line in ("Midterm test on 4 March 2027.", "Final exam (60%, 100 marks): 4 March 2027, 2pm.",
                     "Quiz 1 in lecture on 4 March 2027.", "Midterm: 4 March 2027, covers all lectures so far.",
                     "Written test on 4 March 2027.", "Quiz 2 due 4 March 2027.",
                     "Practical exam on 4 March 2027.", "Final assessment 4 March 2027, open book."):
            made = build(listed(line))
            self.assertEqual("4 March 2027", made["subjects"][0]["test"]["written"], line)
            self.assertEqual([], made["unsure"], line)

    def test_a_test_with_something_to_hand_in_is_unsure_and_nothing_is_planned_after_it(self):
        made = build(listed("Final exam (60%) on 4 March 2027, project 40%."),
                     tree(*"ABCDE", missed=[1, 2, 3, 4, 5]))
        self.assertEqual(["4 March 2027"], [u["written"] for u in made["unsure"]])
        self.assertEqual(["2027-03-04"], [d["date"] for d in made["days"] if d["dates"]])
        self.assertEqual("2027-03-03", max(topics(made)))
        self.assertEqual("4 March 2027", made["subjects"][0]["maybe"]["written"])

    def test_after_a_test_today_topics_go_before_the_next_one(self):
        made = build(listed("Quiz 1 on 1 March 2027.", "Midterm on 6 March 2027."),
                     tree("Deltas", "Meanders", "Silt", missed=[1, 2, 3]))
        self.assertEqual(["2027-03-01", "2027-03-02", "2027-03-03", "2027-03-05"], sorted(topics(made)))
        subject = made["subjects"][0]
        self.assertEqual(("1 March 2027", "6 March 2027"),
                         (subject["now"]["written"], subject["test"]["written"]))

    def test_an_exam_week_already_begun_spreads_topics_over_what_is_left(self):
        made = build(listed("Exams 27 February - 4 March 2027."),
                     tree("Deltas", "Meanders", "Silt", missed=[1, 2, 3]))
        self.assertEqual(["2027-03-01", "2027-03-02", "2027-03-03"], sorted(topics(made)))
        self.assertIsNone(made["subjects"][0]["test"])

    def test_each_subject_has_its_own_test(self):
        subject_of = {"rivers.pdf": "a", "stars.pdf": "b"}
        items = listed("Quiz on 3 March 2027.", source="rivers.pdf", subject_of=subject_of)
        made = build(items, tree("Deltas", missed=[1]) + tree("Comets", missed=[1], source="stars.pdf"),
                     subject_of=subject_of, names={"a": "Rivers", "b": "Stars"})
        self.assertEqual([("Rivers", "3 March 2027"), ("Stars", None)],
                         [(s["name"], s["test"] and s["test"]["written"]) for s in made["subjects"]])

    def test_cards_are_counted_on_the_day_they_are_due(self):
        made = build(due=[{}, {}], later=[{"days": 3}, {"days": 3}, {"days": 40}])
        self.assertEqual([("2027-03-01", 2), ("2027-03-04", 2)],
                         [(day["date"], day["cards"]) for day in made["days"]])

    def test_a_missed_page_of_a_section_with_no_topic_is_still_planned(self):
        notes = [{"source": "rivers.pdf", "page": n, "title": t, "text": "made up"}
                 for n, t in enumerate(["Erosion", "Banks", None], 1)]
        files = {"rivers.pdf": {"pages": 3, "sections": {"method": "none", "sections": [
            {"id": "e", "name": "Erosion", "first_page": 1, "last_page": 3}]}}}
        branches = mindmap.build(notes, files, [("rivers.pdf", 1), ("rivers.pdf", 2)])
        self.assertEqual([("Banks", [2]), ("Erosion", [1])],
                         [(t["name"], t["pages"]) for t in plan.weak_topics(branches)])


class Server(unittest.TestCase):
    def test_the_plan_is_made_without_a_model_and_survives_damaged_cards(self):
        import search
        import server
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(server, "use_ollama", side_effect=AssertionError("model used")):
            data = Path(folder)
            notes = data / "rivers"
            notes.mkdir(parents=True)
            exam = TODAY.replace(year=datetime.date.today().year + 1)
            (notes / "passages.json").write_text(json.dumps([
                {"source": "rivers.pdf", "page": 1, "needs_check": False,
                 "text": f"Final exam on 5 March {exam.year}."}]), encoding="utf-8")
            (data / "weak_cards.json").write_text("not json", encoding="utf-8")
            with mock.patch.object(search, "DATA", data), mock.patch.object(server, "DATA", data), \
                    mock.patch.object(server.practice, "DATA", data), \
                    mock.patch.object(server.subjects, "DATA", data), \
                    mock.patch.object(server.find, "DATA", data):
                made = server.revision_plan(["rivers.pdf"])
        self.assertEqual(f"5 March {exam.year}", made["subjects"][0]["test"]["written"])
        self.assertIn("could not be read", made["warnings"][0])


if __name__ == "__main__":
    unittest.main()
