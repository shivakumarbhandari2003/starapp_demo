"""Cycle-wise goals (owner, 2026-12-07): a band's mandatory badges are split 50/50 over the year's two cycles (Cycle 1 Oct-Mar, Cycle 2 Apr-Sep), the Set Goals page says
how many to set, each Learning goal names its Power, a goal counts in the cycle's progress only once the reporting manager has verified it (the completion tick)."""
import json
import unittest

from starapp.app import StarAppController
from starapp.band_criteria import MIN_BADGES, POWERS, cycle_slot, cycle_slot_label, cycle_year_label, minimum_badges_text, split_badges, year_cycle_dates
from starapp.cycle_progress import cycle_progress_for, learning_plan
from starapp.storage import store

ME = "m_b1_1"                 # B1, reports to m_b2_1
MGR = "m_b2_1"
PDF_TOTALS = {"B1": 12, "B2": 10, "B3": 8, "B4": 6, "B5": 5, "B6": 0}      # "(12 total)" ... in the owner's PDF


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _page(c, view="c_goals"):
    c.handle_event("nav_cosmonaut", view)
    c.render()
    return c.last_rendered_regions["mainContentHtml"]


class TestTheSplit(unittest.TestCase):
    def test_every_band_is_split_in_two_equal_halves_of_the_pdf_minimums(self):
        for band, total in PDF_TOTALS.items():
            one, two = split_badges(band, 1), split_badges(band, 2)
            for p in POWERS:
                self.assertEqual(one[p] + two[p], MIN_BADGES[band][p], (band, p))      # nothing lost, nothing invented
                self.assertLessEqual(abs(one[p] - two[p]), 1, (band, p))
            self.assertEqual(sum(one.values()) + sum(two.values()), total)
            self.assertLessEqual(abs(sum(one.values()) - sum(two.values())), 1, band)

    def test_known_splits(self):
        self.assertEqual(split_badges("B2", 1), {"Tech": 2, "Domain": 2, "Leadership": 1})       # 10 = 5 + 5
        self.assertEqual(split_badges("B2", 2), {"Tech": 2, "Domain": 2, "Leadership": 1})
        self.assertEqual((sum(split_badges("B1", 1).values()), sum(split_badges("B1", 2).values())), (6, 6))
        self.assertEqual((sum(split_badges("B5", 1).values()), sum(split_badges("B5", 2).values())), (3, 2))   # an odd total: the extra badge is in cycle 1
        self.assertEqual(sum(split_badges("B6", 1).values()), 0)

    def test_the_pdf_sentence(self):
        self.assertEqual(minimum_badges_text("B1"), "Minimum badges: Tech 5, Domain 5, Leadership 2 (12 total). Each badge must score 75% or more within the agreed timeline.")
        self.assertIn("Tech 4, Domain 4, Leadership 2 (10 total)", minimum_badges_text("B2"))
        self.assertIn("Tech 3, Domain 3, Leadership 2 (8 total)", minimum_badges_text("B3"))
        self.assertIn("Tech 2, Domain 2, Leadership 2 (6 total)", minimum_badges_text("B4"))
        self.assertIn("Tech 2, Domain 2, Leadership 1 (5 total)", minimum_badges_text("B5"))
        self.assertEqual(minimum_badges_text("B6"), "No Learning weightage at this band. Badges are optional.")

    def test_cycle_slots(self):
        for d, slot in (("2026-04-01", 1), ("2026-07-01", 1), ("2026-09-30", 1), ("2026-10-01", 2), ("2026-12-01", 2), ("2027-03-31", 2)):
            self.assertEqual(cycle_slot(d), slot, d)
        self.assertEqual(cycle_slot_label(1), "H1 · Apr–Sep")
        self.assertEqual(cycle_slot_label(2), "H2 · Oct–Mar")
        self.assertEqual([cycle_year_label(d) for d in ("2026-04-01", "2026-12-01", "2027-03-31", "2027-04-01")], ["2026 - 2027", "2026 - 2027", "2026 - 2027", "2027 - 2028"])
        self.assertEqual(year_cycle_dates("2026 - 2027"), (("2026-04-01", "2026-09-30"), ("2026-10-01", "2027-03-31")))
        self.assertIsNone(year_cycle_dates("2026 - 2028"))


class TestGoalsFollowTheSplit(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()

    def tearDown(self):
        store.reset_to_seed()

    def _goal(self, me, power, title="Finish a badge"):
        me.handle_event("add_cosmonaut_goal", json.dumps({"category": "learning", "title": title, "power": power}))
        return store.get_goals(ME)[-1]

    def test_set_goals_says_how_many_to_set_and_asks_for_the_power(self):
        me = _login(ME)
        h = _page(me)
        plan = learning_plan(store, me.current_user, store.get_active_cycle_id())
        self.assertEqual(plan["total"], sum(split_badges("B1", cycle_slot(store.get_cycle(store.get_active_cycle_id()).start_date)).values()))
        self.assertNotIn("gl-plan", h)                                                          # the banner is gone: the plan still exists as data
        me.handle_event("open_goal_add_modal", "{}")                                            # the Power is asked in the Add popup
        me.render()
        self.assertIn('id="goal-power"', me.last_rendered_regions["modalHtml"])

    def test_a_learning_goal_keeps_its_power_and_a_bad_power_is_refused(self):
        me = _login(ME)
        g = self._goal(me, "Tech")
        self.assertEqual(g["criteria"], "Tech")
        before = len(store.get_goals(ME))
        me.handle_event("add_cosmonaut_goal", json.dumps({"category": "learning", "title": "Another badge", "power": "Magic"}))
        self.assertEqual((me.flash_type, len(store.get_goals(ME))), ("error", before))
        h = _page(me)
        self.assertIn(">Tech<", h)                                                              # the Power shows on the goal

    def test_progress_moves_only_when_the_manager_verifies_the_goal(self):
        me, mgr = _login(ME), _login(MGR)
        g = self._goal(me, "Tech")
        mgr.handle_event("approve_cosmonaut_goal", g["id"])
        me.handle_event("complete_cosmonaut_goal", json.dumps({"goal_id": g["id"], "note": "done", "file_name": "", "file_payload": ""}))
        cur = lambda: next(s for s in cycle_progress_for(store, store.get_user_by_id(ME))["slots"] if s["state"] == "current")
        self.assertEqual((cur()["learning"]["done_total"], cur()["pct"]), (0, 0))               # ticked, not verified yet
        self.assertIn("lgl-btn is-wait", _page(me))                                            # shown as Completed (amber), waiting for the manager
        mgr.handle_event("accept_cosmonaut_goal", g["id"])
        c = cur()
        self.assertEqual((c["learning"]["done"]["Tech"], c["learning"]["done_total"]), (1, 1))
        self.assertEqual(c["learning"]["pct"], round(100 / c["learning"]["target_total"]))
        self.assertEqual(c["pct"], round(c["weights"]["learning"] * c["learning"]["pct"] / sum(c["weights"].values())))   # weighted by the band
        self.assertIn("lgl-btn is-done", _page(me))                                             # Completed in green once verified

    def test_the_dashboard_has_the_year_picker_on_the_scope_switch_line_and_no_cycle_cards(self):
        c = _login(ME)
        h = _page(c, "c_insights")
        top = c.last_rendered_regions["topbarHtml"]
        self.assertNotIn('aria-label="Performance year"', top)                                      # the dropdowns are not in the top strip ...
        toolbar = h.split('class="db-toolbar"', 1)[1].split("db-kpis", 1)[0]                         # ... but on the line of the All / Learning / Earning / Contribution switch
        self.assertIn('aria-label="Performance year"', toolbar)
        self.assertIn('aria-label="Cycle of the performance year"', toolbar)
        self.assertIn(">Contribution<", toolbar)
        self.assertIn("Cycle progress", h)                                                          # the bar is a card of the Dashboard now
        self.assertNotIn("Cycle progress", top)
        self.assertNotIn("Progress by cycle", h)
        self.assertNotIn("bcr-lane", h)


class TestPerformanceYear(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.g = _login("guardian_1")

    def tearDown(self):
        store.reset_to_seed()

    def _save(self, year, **over):
        d = {"year": year, "h1_start": "", "h1_end": "", "h1_rating": "", "h2_start": "", "h2_end": "", "h2_rating": ""}
        d.update(over)
        self.g.handle_event("save_cycle_year", json.dumps(d))

    def test_saving_a_year_creates_h1_and_h2_not_started(self):
        before = {c.id for c in store.get_all_cycles()}
        active = store.get_active_cycle_id()
        self._save("2028 - 2029")
        self.assertEqual(self.g.flash_type, "success")
        new = sorted((c for c in store.get_all_cycles() if c.id not in before), key=lambda c: c.start_date)
        self.assertEqual([(c.name, c.code, c.start_date, c.end_date, c.status) for c in new],
                         [("2028 - 2029 · H1", "FY2028-2029-H1", "2028-04-01", "2028-09-30", "upcoming"), ("2028 - 2029 · H2", "FY2028-2029-H2", "2028-10-01", "2029-03-31", "upcoming")])
        self.assertEqual(store.get_active_cycle_id(), active)                                  # nothing started or closed
        self.assertTrue(all(c.rating_start and c.rating_end for c in new))

    def test_a_bad_year_saves_nothing_and_a_year_cannot_be_saved_twice(self):
        n = len(store.get_all_cycles())
        for year in ("2026 - 2028", "abc", "", "2026"):
            self._save(year)
            self.assertEqual(self.g.flash_type, "error", year)
        self._save("2029 - 2030", h2_end="2029-09-30")                                               # H2 must start Oct-Mar of the year: end before start is refused
        self._save("2029 - 2030", h2_start="2029-05-01")                                             # a start outside Oct-Mar is refused: H1 must not be left behind
        self.assertEqual(self.g.flash_type, "error")
        self.assertEqual(len(store.get_all_cycles()), n)
        self._save("2030 - 2031")
        self.assertEqual(len(store.get_all_cycles()), n + 2)
        self._save("2030 - 2031")
        self.assertEqual(self.g.flash_type, "error")
        self.assertEqual(len(store.get_all_cycles()), n + 2)

    def test_only_the_guardian_saves_a_year(self):
        c = _login(ME)
        n = len(store.get_all_cycles())
        c.handle_event("save_cycle_year", json.dumps({"year": "2031 - 2032"}))
        self.assertEqual(len(store.get_all_cycles()), n)

    def test_the_cycles_page_shows_only_the_picked_years_h1_and_h2(self):
        self._save("2028 - 2029")
        self.g.handle_event("nav_guardian", "g_cycles")
        self.g.render()
        h = self.g.last_rendered_regions["mainContentHtml"]
        self.assertIn('aria-label="Performance year"', h)
        self.assertIn("2026 - 2027", h)                                                        # the year of the cycle on screen
        self.assertNotIn("2028 - 2029 · H1", h)                                                # another year's cycles are not listed
        self.g.handle_event("select_cycle_year", "2028 - 2029")
        self.g.render()
        h = self.g.last_rendered_regions["mainContentHtml"]
        self.assertIn("2028 - 2029 · H1", h)
        self.assertIn("2028 - 2029 · H2", h)
        self.assertIn("H2 · Oct 01, 2028", h)
        self.assertNotIn("Cycle 1 - 2027", h)                                                  # the 2026 - 2027 cycles are hidden


if __name__ == "__main__":
    unittest.main()
