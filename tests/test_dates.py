"""Important dates on made-up passages. No converter, no model."""
import datetime
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import dates  # noqa: E402
import server  # noqa: E402

TODAY = datetime.date(2026, 3, 1)


def read(line):
    return [(d["written"], d["start"] and d["start"].isoformat()) for d in dates.dates_in(line)]


def flags(line):
    return " ".join(flag for d in dates.dates_in(line) for flag in d["flags"])


class Written(unittest.TestCase):
    def test_full_dates(self):
        for written in ("12 March 2026", "12th Mar 2026", "March 12, 2026", "12-Mar-2026",
                        "2026-03-12", "25/03/2026", "12 March, 2026", "Thursday, 12 March 2026"):
            [(text, start)] = read(f"Due {written}.")
            self.assertEqual(text, written)
            self.assertTrue(start.startswith("2026-03"), written)

    def test_nothing_is_filled_in(self):
        for line, why in (("Due 12 March", "No year"), ("Due 12 Mar '26", "two digits"),
                          ("Quiz in Week 9", "week number"), ("Submit next Friday", "Relative"),
                          ("Exams in March 2026", "No day"), ("Due on 12/3", "not clear"),
                          ("Due 03/04/2026", "not clear"), ("Test on 25/03", "No year")):
            [(_, start)] = read(line)
            self.assertIsNone(start, line)
            self.assertIn(why, flags(line), line)

    def test_impossible_and_wrong_weekday(self):
        self.assertIn("no such day", flags("Due 31 April 2026"))
        self.assertIn("no such day", flags("Due 30 February"))
        self.assertIn("weekday does not fit", flags("Due Monday, 12 March 2026"))
        self.assertNotIn("weekday", flags("Due Thursday, 12 March 2026"))

    def test_the_before_the_day(self):
        read = dates.dates_in("Due April the 2nd, 2027.")
        self.assertEqual([(d["written"], str(d["start"])) for d in read], [("April the 2nd, 2027", "2027-04-02")])
        read = dates.dates_in("Due Friday, the 2nd April 2027.")
        self.assertEqual([d["written"] for d in read], ["Friday, the 2nd April 2027"])
        self.assertEqual(dates.dates_in("You may the 2 of you submit."), [])
        self.assertEqual(dates.dates_in("In May the 1st group presents."), [])
        for line in ("April the 2nd-5th 2027", "April the 2nd and the 5th 2027"):
            self.assertEqual([d["written"] for d in dates.dates_in(line)], [line])

    def test_range_is_one_date(self):
        self.assertEqual(read("Exams 3–7 March 2026"), [("3–7 March 2026", "2026-03-03")])
        self.assertEqual(read("Exams March 3-7, 2026"), [("March 3-7, 2026", "2026-03-03")])

    def test_not_dates(self):
        for line in ("You may 3 times submit", "Version 3.1.4", "Scores 3/4 in the test",
                     "Test 1/2 of the marks", "In 2024 testing changed", "Chapter 12.3"):
            self.assertEqual(read(line), [], line)

    def test_names(self):
        for line, name in (("Quiz 2 on", "quiz 2"), ("Submit Assignment 1", "assignment 1"), ("Quiz 3: Friday", "quiz 3"),
                           ("Final exam", "final exam"), ("Project report due", "project report"),
                           ("Assignment 1 released", "assignment 1 (opens)"),
                           ("Quiz 1 and Quiz 2", None), ("Deadline", None)):
            self.assertEqual(dates.event(line), (True, name), line)
        self.assertEqual(dates.event("We met"), (False, None))


class Collected(unittest.TestCase):
    def collect(self, files, subject_of=None):
        added = {}
        for name, lines in files.items():
            passages = [{"source": name, "page": n, "needs_check": False, "text": text,
                         "lines": [1, text.count("\n") + 1],
                         "kinds": [[1, text.count("\n") + 1, "text"]]}
                        for n, text in enumerate(lines, 1)]
            added[name] = (Path("no-such-folder"), passages)
        return dates.collect(added, subject_of or {}, TODAY)["items"]

    def test_order_and_groups(self):
        items = self.collect({"a.pdf": [
            "Quiz 1 on 1 February 2026", "Quiz 3 on 20 April 2026", "Quiz 2 on 1 March 2026",
            "Test in Week 9", "Lab due 5 May", "Week 3: graphs", "Founded 2 June 2001"]})
        self.assertEqual([(i["written"], i["when"], i["other"]) for i in items], [
            ("1 March 2026", "upcoming", False), ("20 April 2026", "upcoming", False),
            ("5 May", "check", False), ("Week 9", "check", False),
            ("1 February 2026", "past", False), ("2 June 2001", "past", True)])

    def test_quote_is_the_source_line_and_heading_above_is_said(self):
        [item] = self.collect({"a.pdf": ["Intro\nMidterm test\n12 March 2026\nRoom 4"]})
        self.assertEqual(item["quote"], "Midterm test\n12 March 2026")
        self.assertEqual((item["item"], item["page"]), ("midterm", 1))
        self.assertIn(dates.ABOVE, item["flags"])

    def test_conflicts(self):
        items = self.collect({"a.pdf": ["Quiz 2: 12 March 2026"], "b.pdf": ["Quiz 2: 19 March"],
                              "c.pdf": ["Quiz 2: 12 March", "Quiz 3: 2 April"]})
        found = {(i["source"], i["written"]): [c["written"] for c in i["conflicts"]] for i in items}
        self.assertEqual(found[("a.pdf", "12 March 2026")], ["19 March"])
        self.assertEqual(found[("b.pdf", "19 March")], ["12 March 2026", "12 March"])
        self.assertEqual(found[("c.pdf", "2 April")], [])

    def test_other_subjects_do_not_conflict(self):
        items = self.collect({"a.pdf": ["Quiz 1: 12 March"], "b.pdf": ["Quiz 1: 19 March"]},
                             {"a.pdf": "one", "b.pdf": "two"})
        self.assertEqual([i["conflicts"] for i in items], [[], []])

    def test_two_dates_on_a_line(self):
        items = self.collect({"a.pdf": ["Quiz 1 is 3 March 2026 and Quiz 2 is 17 March 2026"]})
        self.assertEqual(len(items), 2)
        for item in items:
            self.assertIn(dates.SEVERAL, item["flags"])
            self.assertIsNone(item["item"])

    def test_picture_and_transcript_lines_are_marked(self):
        passage = {"source": "a.pdf", "page": 1, "needs_check": True, "text": "Quiz 1: 12 March",
                   "lines": [1, 1], "kinds": [[1, 1, "picture"]]}
        [item] = dates.collect({"a.pdf": (Path("x"), [passage])}, {}, TODAY)["items"]
        self.assertIn("picture or table", " ".join(item["flags"]))

    def test_the_server_keeps_to_the_subject(self):
        added = {name: (Path("x"), [{"source": name, "page": 1, "needs_check": False,
                                     "text": "Quiz due 12 March 2030"}]) for name in ("a.pdf", "b.pdf")}
        with mock.patch.object(server, "notes", return_value=added), \
                mock.patch.object(server.subjects, "files_of", return_value=["b.pdf"]), \
                mock.patch.object(server.subjects, "subject_of", return_value={"b.pdf": "s"}):
            self.assertEqual([i["source"] for i in server.important_dates("s")["items"]], ["b.pdf"])
            self.assertEqual(len(server.important_dates()["items"]), 2)


if __name__ == "__main__":
    unittest.main()


class Misread(unittest.TestCase):
    def test_an_item_number_is_not_a_first_day(self):
        for line, written, start in (
                ("Quiz 2 – 12 March 2026", "12 March 2026", "2026-03-12"),
                ("Assignment 1 - 28 February 2026", "28 February 2026", "2026-02-28"),
                ("Quiz 1 - March 12", "March 12", None),
                ("Quiz 1 - March 12, 2026", "March 12, 2026", "2026-03-12"),
                ("Quiz 1 March 12", "March 12", None),
                ("Quiz 1 and 2 March", "2 March", None)):
            self.assertEqual(read(line), [(written, start)], line)
            self.assertRegex(dates.event(dates._blanked(line, dates.dates_in(line)))[1], r" \d$", line)
        self.assertIn(dates.NUMBERED, flags("Quiz 2 – 12 March 2026"))
        self.assertIn(("12 March", None), read("Week 9 - 12 March"))

    def test_ranges_across_months_and_weekdays(self):
        self.assertEqual(read("Exams March 30 - April 2, 2026"),
                         [("March 30 - April 2, 2026", "2026-03-30")])
        self.assertEqual(read("Exams 28 December - 3 January 2027"),
                         [("28 December - 3 January 2027", "2026-12-28")])
        self.assertEqual(read("Break Mon 9 - Fri 13 March"), [("Mon 9 - Fri 13 March", None)])

    def test_clock_times_are_not_years(self):
        for line, written in (("Due 12 March 2000hrs", "12 March"),
                              ("Test 24 April 1900-2100", "24 April")):
            self.assertEqual(read(line), [(written, None)], line)
            self.assertIn("No year", flags(line))
        self.assertEqual(read("Due 12 March 2000"), [("12 March 2000", None)])
        self.assertIn(dates.CLOCK, flags("Due 12 March 2000"))

    def test_short_forms_are_listed_for_checking(self):
        for line, written in (("Deadline: 25/3", "25/3"), ("Quiz 1 | 25/3", "25/3"),
                              ("| Quiz 1 | 25/3 | 10% |", "25/3"), ("25/3", "25/3"),
                              ("due 12.03.26", "12.03.26"), ("due 12-03-26", "12-03-26"),
                              ("Quiz on Fri", "on Fri")):
            self.assertEqual(read(line), [(written, None)], line)
            self.assertTrue(flags(line), line)
        self.assertEqual(read("Due 12Mar2026"), [("12Mar2026", "2026-03-12")])
        self.assertEqual(read("Due 12 may 2026"), [("12 may 2026", "2026-05-12")])
        for line in ("Question 2 may be submitted", "Score: 8/10 in the test", "Support is 24/7"):
            self.assertEqual(read(line), [], line)

    def test_days_written_together(self):
        for written in ("12, 14 and 16 March", "March 9, 11 and 13"):
            self.assertEqual(read(f"Labs on {written}"), [(written, None)])
            self.assertIn(dates.TOGETHER, flags(written))
        self.assertEqual(read("Quizzes in weeks 5, 7 and 9"), [("weeks 5, 7 and 9", None)])
        self.assertEqual(read("Quiz 2, 12 March 2026"), [("12 March 2026", "2026-03-12")])


class Unsure(unittest.TestCase):
    collect = Collected.collect

    def test_one_of_two_days(self):
        for line in ("Quiz on 10 or 17 March 2026", "Quiz on 10 / 17 March 2026", "Quiz on March 10 or 17",
                     "Quiz on Tuesday 10 or Tuesday 17 March", "Quiz on the 10th or the 17th March 2026"):
            self.assertIn(dates.EITHER, flags(line) + flags(line), line)
        self.assertNotIn(dates.EITHER, flags("Due 12 March 2026 / 5pm"))

    def test_words_for_off_or_not_fixed(self):
        for end, flag in (("is called off", dates.CALLED_OFF), ("scrapped", dates.CALLED_OFF),
                          ("isn't on", dates.CALLED_OFF), ("- no project due", dates.CALLED_OFF),
                          ("(TBC)", dates.NOT_FIXED), ("tentative", dates.NOT_FIXED)):
            [item] = self.collect({"a.pdf": [f"Quiz 12 March 2030 {end}"]})
            self.assertIn(flag, item["flags"], end)

    def test_cancelled_on_a_line_without_a_date(self):
        def off(line):
            items = self.collect({"a.pdf": ["Quiz 1: 12 March 2030", line]})
            return dates.CALLED_OFF_ELSEWHERE in items[0]["flags"]

        for line in ("Quiz 1 has been cancelled.", "The quiz is called off.", "Quizzes 1 and 2 are scrapped."):
            self.assertTrue(off(line), line)
        for line in ("Quiz 2 has been cancelled.", "Missed quizzes will not be rescheduled.",
                     "If a quiz is cancelled, we will email you."):
            self.assertFalse(off(line), line)

    def test_midnight_and_zones(self):
        for end, flag in (("0:00", dates.MIDNIGHT), ("5pm JST", dates.ZONED), ("5pm CEST", dates.ZONED),
                          ("5pm NZDT", dates.ZONED), ("9:00 AM CT", dates.ZONED)):
            [item] = self.collect({"a.pdf": [f"Quiz due 12 March 2030 {end}"]})
            self.assertIn(flag, item["flags"], end)

    def test_not_wrongly_flagged(self):
        for end in ("No longer than 10 pages", "no presentation needed", "9:00 AM Central Hall",
                    "10:00 am Central Library", "no marks due to lateness"):
            [item] = self.collect({"a.pdf": [f"Report due 12 March 2030. {end}"]})
            self.assertEqual(item["flags"], [], end)


class Headings(unittest.TestCase):
    collect = Collected.collect

    def test_every_date_under_a_heading_counts(self):
        items = self.collect({"a.pdf": ["Exam dates\nCS1: 12 March\nCS2: 19 March\nRoom 4\n2 June 2001"]})
        self.assertEqual([(i["written"], i["other"], i["item"]) for i in items],
                         [("12 March", False, "exam"), ("19 March", False, None),
                          ("2 June 2001", True, None)])
        self.assertIn("Exam dates", " ".join(items[1]["flags"]))

    def test_ca_and_problem_sets(self):
        for line, name in (("CA1: 12 March", "CA 1"), ("Problem set 3: 4 April", "problem set 3")):
            [item] = self.collect({"a.pdf": [line]})
            self.assertEqual((item["item"], item["other"]), (name, False))
