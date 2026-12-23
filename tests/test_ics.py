"""The calendar file made from Important dates, on made-up lines."""
import datetime
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import dates  # noqa: E402
import ics  # noqa: E402
import server  # noqa: E402

NOW = datetime.datetime(2026, 3, 1, 8, 0, tzinfo=datetime.timezone.utc)


def added(*lines, name="a.pdf"):
    passages = [{"source": name, "page": n, "needs_check": False, "text": text,
                 "lines": [1, 1], "kinds": [[1, 1, "text"]]} for n, text in enumerate(lines, 1)]
    return {name: (Path("no-such-folder"), passages)}


def make(*lines):
    return ics.calendar(dates.collect(added(*lines), {}, NOW.date())["items"], NOW)


def unfolded(made):
    return made["text"].replace("\r\n ", "")


class Time(unittest.TestCase):
    def test_beside_the_date(self):
        for line, time in (("Due 12 March 2026, 23:59", (23, 59)), ("Due 12 March 2026 at 5pm", (17, 0)),
                           ("Submit by 11.59 p.m. on 12 March 2026", (23, 59)),
                           ("12 March 2026 (2359hrs) deadline", (23, 59)),
                           ("Due 12 March 2026 - 09:00", (9, 0)), ("Quiz 12 March 2026, 12pm", (12, 0))):
            self.assertEqual(ics.certain_time(line, "12 March 2026"), time, line)

    def test_not_certain(self):
        for line in ("Due 12 March 2026", "Due 12 March 2026 at 5:00", "Due 12 March 2026, 12am",
                     "Test 12 March 2026, 9am - 11am", "Test 12 March 2026 9:00-11:00",
                     "Test 9am to 11am, 12 March 2026", "Due 12 March 2026 23:59 UTC",
                     "Due 12 March 2026, 5pm London time", "Class at 2pm. Quiz on 12 March 2026",
                     "Due 12 March 2026 or ask before 5pm"):
            self.assertIsNone(ics.certain_time(line, "12 March 2026"), line)


class File(unittest.TestCase):
    def test_all_day_event_names_its_file_and_line(self):
        made = make("Assignment 1 due 12 March 2026; see page 3, part\\b")
        text = unfolded(made)
        self.assertEqual((made["saved"], made["check"], made["other"]), (1, 0, 0))
        self.assertIn("DTSTART;VALUE=DATE:20260312\r\nDTEND;VALUE=DATE:20260313\r\n", text)
        self.assertIn("SUMMARY:Assignment 1\r\n", text)
        self.assertIn("DESCRIPTION:From a.pdf\\, page 1:\\nAssignment 1 due 12 March 2026\\; "
                      "see page 3\\, part\\\\b\r\n", text)
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n"))

    def test_time_and_range(self):
        text = unfolded(make("Quiz 1: 12 March 2026, 2pm", "Exams 30 March - 2 April 2026"))
        self.assertIn("DTSTART:20260312T140000\r\n", text)
        self.assertIn("DTSTART;VALUE=DATE:20260330\r\nDTEND;VALUE=DATE:20260403\r\n", text)

    def test_left_out_and_counted(self):
        made = make("Quiz 1 on 5 May", "Quiz 2: 12 March 2026", "Quiz 2: 19 March 2026",
                    "Test in Week 9", "Founded 2 June 2001", "Lab due 6 May 2026")
        self.assertEqual((made["saved"], made["check"], made["other"]), (1, 4, 1))
        self.assertEqual(made["text"].count("BEGIN:VEVENT"), 1)

    def test_unsure_dates_stay_out(self):
        for line in ("Quiz 10 and 17 March 2026", "Tests 10 & 17 March 2026",
                     "Quiz March 10 and 17, 2026", "Exam 10, 11 and 12 March 2026",
                     "Exam 10, 11 March 2026", "No quiz on 12 March 2026",
                     "Quiz 1 cancelled: 12 March 2026", "Test postponed from 12 March 2026",
                     "The lab will not be held on 12 March 2026", "Due 12 March 2026 23:59 AoE",
                     "Due 12 March 2026 23:59 Pacific", "Due 12 March 2026 23:59 (+0800)",
                     "All deadlines are AoE.\nReport due 12 March 2026",
                     "Report due 12 March 2026 00:00", "Report due midnight, 12 March 2026"):
            made = make(line)
            self.assertEqual((made["saved"], made["check"]), (0, 1), line)

    def test_ordinary_lines_still_go_in(self):
        for line in ("Assignment 1 due 12 March 2026. No late submissions.",
                     "Submission Time: 12 March 2026, 23:59", "Quiz 1, 12 March 2026",
                     "Essay due 12 March 2026. Late work will not be accepted."):
            self.assertEqual(make(line)["saved"], 1, line)

    def test_several_days_are_not_a_range(self):
        for line in ("Quizzes 10 and 17 March 2026", "Quizzes March 10 and 17, 2026"):
            found = dates.collect(added(line), {}, NOW.date())["items"]
            self.assertEqual([(i["days"], "17" in i["written"] and "10" in i["written"]) for i in found],
                             [(None, True)], line)

    def test_two_times_are_not_one(self):
        for line in ("Quiz 12 March 2026, between 2 and 4pm", "Quiz between 2 and 4pm on 12 March 2026",
                     "Quiz 12 March 2026, 9 and 11am", "Quiz 12 March 2026, 9 or 11am"):
            self.assertIn("DTSTART;VALUE=DATE:20260312", unfolded(make(line)), line)

    def test_one_event_for_one_item(self):
        made = make("Quiz 1: 12 March 2026", "Quiz 1: 12 March 2026, 2pm", "Quiz 1: 12 March 2026")
        self.assertEqual((made["saved"], made["check"]), (1, 0))
        self.assertIn("DTSTART:20260312T140000", made["text"])
        self.assertIn("page 3", unfolded(made))
        self.assertEqual(make("Quiz 1: 12 March 2026, 1pm", "Quiz 1: 12 March 2026, 2pm")["check"], 2)

    def test_cancelled_on_another_page(self):
        made = make("Quiz 1: 12 March 2026", "There is no quiz on 12 March 2026")
        self.assertEqual((made["saved"], made["check"]), (0, 2))

    def test_long_lines_are_folded_and_ids_stay(self):
        line = "Project report due 12 March 2026 " + "é" * 100
        made = make(line)
        self.assertTrue(all(len(part.encode()) <= 75 for part in made["text"].split("\r\n")))
        self.assertIn(line, unfolded(made))
        self.assertEqual(made["text"], make(line)["text"])

    def test_the_server_names_the_file(self):
        with mock.patch.object(server, "notes", return_value=added("Quiz due 12 March 2030")), \
                mock.patch.object(server.subjects, "subject_of", return_value={}), \
                mock.patch.object(server.subjects, "view", return_value=[]):
            made = server.calendar_file()
        self.assertEqual((made["name"], made["saved"]), ("Important dates.ics", 1))


if __name__ == "__main__":
    unittest.main()
