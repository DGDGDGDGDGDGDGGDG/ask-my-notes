import unittest

import guide


def passage(text, page=1):
    return {"source": "a.pdf", "page": page, "needs_check": False, "text": text}


class Rules(unittest.TestCase):
    def test_a_hedge_that_was_dropped(self):
        page = "Such repairs can wait for another summer, as some may not justify the noise or dust."
        self.assertTrue(guide.unhedged("They wait because they do not justify the dust.", page))
        self.assertFalse(guide.unhedged("Some may not justify the noise or dust.", page))
        self.assertIsNone(guide.backed("The repairs wait because they do not justify the dust.",
                                       [passage(page)]))

    def test_words_the_page_also_says_flatly_stay(self):
        page = "Guests can swim. The hotel stores bicycles. Bicycles may be stored outside."
        self.assertFalse(guide.unhedged("The hotel stores bicycles.", page))
        self.assertFalse(guide.unhedged("The exam is on 25 May.", "The exam is on 25 May in Hall 2."))

    def test_an_activity_step_is_not_a_rule(self):
        page = "Activity: Plan the garden (10 mins)\nUse the raised-bed method for new planting."
        self.assertTrue(guide.ruled("Gardens must follow the raised-bed method.", page))
        self.assertFalse(guide.ruled("The activity uses the raised-bed method.", page))
        self.assertTrue(guide.ruled("A garden must be planted with the raised-bed method.",
                                    page + "\nYou must work in pairs."))
        self.assertFalse(guide.ruled("Each group must work in pairs.", page + "\nEach group must work in pairs."))

    def test_rules_the_page_states(self):
        self.assertFalse(guide.ruled("A story should be small.", "A story should be small."))
        self.assertFalse(guide.ruled("A story should be small.", "A story must be small."))
        self.assertTrue(guide.ruled("A story must be small.", "A story should be small."))
        self.assertFalse(guide.ruled("Should Have items are not critical.", "S - Should Have\nNot critical."))


    def test_one_bullet_with_may_leaves_the_others(self):
        for mark in ("- ", ""):
            page = f"{mark}Orders may be cancelled\n{mark}Users log in with a password\n{mark}Reports list sales"
            self.assertFalse(guide.unhedged("Users log in with a password.", page))
            self.assertTrue(guide.unhedged("Orders are cancelled.", page))
        self.assertTrue(guide.unhedged("Old orders archive rows.", "Some old orders may\nArchive their rows."))

    def test_an_adverb_after_may(self):
        page = "A full scan may greatly slow down the server."
        self.assertTrue(guide.unhedged("Full scans slow down the server.", page))

    def test_names_and_descriptions_are_not_rules(self):
        self.assertFalse(guide.ruled("A must-have feature is planned first.", "M - Must Have\nPlanned first."))
        for page, claim in (("The work required to move a server.", "Teams must move the server."),
                            ("A menu users have to choose from.", "Users must choose from a menu.")):
            self.assertTrue(guide.ruled(claim, page))
        self.assertFalse(guide.ruled("The menu lists the dishes to choose from.", "A menu."))
        self.assertTrue(guide.ruled("Staff must wear badges.", "Staff are given badges."))

    def test_rules_in_other_words(self):
        for page in ("Wearing badges is mandatory for staff.", "Staff cannot enter without badges.",
                     "Staff always wear badges.", "Keep your badges visible, all staff."):
            self.assertFalse(guide.ruled("Staff must wear badges.", page), page)
        self.assertFalse(guide.ruled("Staff should wear badges.", "Badges are recommended for staff."))
        self.assertTrue(guide.ruled("Staff must wear badges.", "Badges are recommended for staff."))
        self.assertTrue(guide.ruled("Staff must wear badges.", "Lifts are always locked.\nStaff get badges."))


class Orders(unittest.TestCase):
    def test_an_instruction_after_a_label_backs_a_rule(self):
        for order in ("Do these first!", "Avoid these!"):
            page = f"Low shelf (easy reach): {order}"
            self.assertFalse(guide.ruled("Low shelf easy reach jars should be stocked.", page), order)
        self.assertTrue(guide.ruled("Low shelf easy reach jars should be stocked.",
                                    "Low shelf (easy reach): jars sit there."))

    def test_may_not_only_counts_against_a_line_that_says_not(self):
        page = "It may not be an exact match. Any overlap counts."
        self.assertFalse(guide.unhedged("An exact match or any overlap counts.", page))
        self.assertTrue(guide.unhedged("It is not an exact match.", page))


class Uncovered(unittest.TestCase):
    PAGE = ("Lifeboat drill\nEvery sailor checks the straps on a jacket before the boat "
            "leaves the harbour wall.")

    def test_a_page_with_no_line_is_quoted(self):
        other = "A flare is fired only when another vessel is close enough to notice its light."
        made = {"lines": [{"page": 1, "text": self.PAGE}], "left_out": 0}
        found = guide.uncovered([passage(self.PAGE), passage(other, 2)], made)
        self.assertEqual([(f["page"], f["quoted"], f["quote"]) for f in found], [(2, True, other)])

    def test_a_long_page_is_cut_and_can_still_be_found(self):
        text = "\n".join(f"Line {n} describes feature number {n} of the product." for n in range(60))
        found = guide.uncovered([passage(text)], {"lines": [], "left_out": 0})[0]
        self.assertTrue(found["text"].endswith(" [cut]"))
        self.assertIn(found["quote"], text)


if __name__ == "__main__":
    unittest.main()
