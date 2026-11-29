"""Cycles: a new cycle is just a name, an id and two dates and is SAVED, not started; it is started later by the Guardian, with a warning when the
previous cycle has not ended yet. Saved cycles are invisible to cosmonauts."""
import json
import unittest

from starapp.app import StarAppController
from starapp.storage import store

GUARDIAN = "guardian_1"
COSMO = "m_b1_1"


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _save(g, name="Cycle 2", code="C2-2027", start="2027-01-01", end="2027-06-30"):
    g.handle_event("save_cycle", json.dumps({"name": name, "code": code, "start_date": start, "end_date": end}))
    return next((c for c in store.get_all_cycles() if c.code == code), None)


class CycleCase(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.g = _login(GUARDIAN)

    def tearDown(self):
        store.reset_to_seed()


class TestSavingACycle(CycleCase):
    def test_new_cycle_dialog_has_only_name_id_and_two_dates(self):
        self.g.handle_event("open_create_cycle_modal", "{}")
        self.g.render()
        h = self.g.last_rendered_regions["modalHtml"]
        for field in ("new-cycle-name", "new-cycle-code", "new-cycle-start", "new-cycle-end"):
            self.assertIn(f'id="{field}"', h)
        for gone in ("new-cycle-notes", "new-cycle-clone", "new-cycle-auto-close", "Focus Goals", "Curriculum Setup", "Launch Cycle"):
            self.assertNotIn(gone, h)
        self.assertEqual(h.count('class="gd-btn'), 2)                                  # both dates open the glass calendar
        self.assertIn("Save cycle", h)

    def test_saving_does_not_start_it_or_touch_the_running_cycle(self):
        before = store.get_active_cycle_id()
        cyc = _save(self.g)
        self.assertIsNotNone(cyc)
        self.assertEqual((cyc.status, cyc.name, cyc.code, cyc.start_date, cyc.end_date), ("upcoming", "Cycle 2", "C2-2027", "2027-01-01", "2027-06-30"))
        self.assertEqual(store.get_active_cycle_id(), before)
        self.assertEqual(store.get_cycle(before).status, "active")
        self.assertEqual(store.get_cycle_enrollments(cyc.id), [])                       # nobody enrolled until it starts
        self.assertEqual(self.g.flash_type, "success")
        self.assertIsNone(self.g.active_modal)

    def test_validation_keeps_the_dialog_open(self):
        self.g.handle_event("open_create_cycle_modal", "{}")
        n = len(store.get_all_cycles())
        for kw, text in ((dict(name=" "), "name"), (dict(code=""), "id"), (dict(start=""), "date"), (dict(end="2027-01-01"), "after"),
                         (dict(end="2026-12-31"), "after"), (dict(code=store.get_all_cycles()[0].code), "already exists"),
                         (dict(name=store.get_all_cycles()[0].name), "already exists")):
            _save(self.g, **kw)
            self.assertEqual(self.g.flash_type, "error", kw)
            self.assertIn(text, self.g.last_flash_message.lower(), kw)
            self.assertEqual(self.g.active_modal, "create_cycle_modal")
        self.assertEqual(len(store.get_all_cycles()), n)

    def test_only_the_guardian_can_save_or_start(self):
        c = _login(COSMO)
        c.handle_event("save_cycle", json.dumps({"name": "Evil", "code": "EV-1", "start_date": "2027-01-01", "end_date": "2027-06-30"}))
        self.assertFalse(any(x.code == "EV-1" for x in store.get_all_cycles()))
        cyc = _save(self.g)
        c.handle_event("activate_cycle", json.dumps({"cycle_id": cyc.id, "confirmed": True}))
        self.assertEqual(store.get_cycle(cyc.id).status, "upcoming")

    def test_cosmonauts_never_see_or_select_a_cycle_that_has_not_started(self):
        cyc = _save(self.g)
        c = _login(COSMO)
        c.handle_event("nav_cosmonaut", "c_choose_cycle")
        c.render()
        self.assertNotIn("Cycle 2", c.last_rendered_regions["mainContentHtml"])
        c.handle_event("select_cycle", cyc.id)
        self.assertNotEqual(c.selected_cycle_id, cyc.id)
        self.g.handle_event("select_cycle", cyc.id)                                      # not even the Guardian opens an empty one
        self.assertNotEqual(self.g.selected_cycle_id, cyc.id)

    def test_cycles_page_shows_it_as_not_started_with_a_start_button(self):
        cyc = _save(self.g)
        self.g.handle_event("nav_guardian", "g_cycles")
        self.g.render()
        h = self.g.last_rendered_regions["mainContentHtml"]
        self.assertIn("Not started", h)
        self.assertIn("Start cycle", h)
        self.assertIn(cyc.id, h)


class TestStartingACycle(CycleCase):
    def test_starting_before_the_previous_cycle_ends_warns_and_waits(self):
        cyc = _save(self.g)
        running = store.get_active_cycle_id()
        self.g.handle_event("activate_cycle", json.dumps({"cycle_id": cyc.id}))
        self.assertEqual(self.g.active_modal, "cycle_start_confirm")
        self.assertEqual(store.get_cycle(cyc.id).status, "upcoming")                     # nothing happened yet
        self.assertEqual(store.get_active_cycle_id(), running)
        self.g.render()
        h = self.g.last_rendered_regions["modalHtml"]
        self.assertIn("The previous cycle has not ended", h)
        self.assertIn(store.get_cycle(running).name, h)
        self.assertIn("Start anyway", h)
        self.g.handle_event("close_modal", "{}")                                          # Cancel leaves everything as it was
        self.assertEqual(store.get_cycle(cyc.id).status, "upcoming")

    def test_confirming_starts_it_closes_the_previous_and_enrols_everybody(self):
        cyc = _save(self.g)
        running = store.get_active_cycle_id()
        self.g.handle_event("activate_cycle", json.dumps({"cycle_id": cyc.id}))
        self.g.handle_event("activate_cycle", json.dumps({"cycle_id": cyc.id, "confirmed": True}))
        self.assertEqual(store.get_active_cycle_id(), cyc.id)
        self.assertEqual(store.get_cycle(cyc.id).status, "active")
        self.assertEqual(store.get_cycle(running).status, "closed")
        self.assertIsNone(self.g.active_modal)
        self.assertEqual(len(store.get_cycle_enrollments(cyc.id)), len(store.get_all_users()))
        c = _login(COSMO)
        c.handle_event("nav_cosmonaut", "c_choose_cycle")
        c.render()
        self.assertIn("Cycle 2", c.last_rendered_regions["mainContentHtml"])             # visible now

    def test_no_warning_once_the_previous_cycle_is_over(self):
        running = store.get_cycle(store.get_active_cycle_id())
        running.end_date = "2026-01-01"                                                    # it ended long ago
        store.save_cycle(running)
        cyc = _save(self.g, start="2027-01-01", end="2027-06-30")
        self.g.handle_event("activate_cycle", json.dumps({"cycle_id": cyc.id}))
        self.assertIsNone(self.g.active_modal)
        self.assertEqual(store.get_cycle(cyc.id).status, "active")
        self.assertEqual(store.get_cycle(running.id).status, "closed")

    def test_no_warning_when_nothing_is_running(self):
        for c in store.get_all_cycles():
            c.status = "closed"
            store.save_cycle(c)
        cyc = _save(self.g)
        self.g.handle_event("activate_cycle", json.dumps({"cycle_id": cyc.id}))
        self.assertIsNone(self.g.active_modal)
        self.assertEqual(store.get_active_cycle_id(), cyc.id)

    def test_the_old_launch_action_still_works_for_scripts(self):
        self.g.handle_event("create_six_month_cycle", json.dumps({"name": "Scripted", "start_date": "2027-01-01", "end_date": "2027-06-30", "code": "SCR-27",
                                                                   "set_as_active": True, "auto_close_previous": True}))
        self.assertEqual(store.get_cycle(store.get_active_cycle_id()).name, "Scripted")


class TestCandidateSearch(CycleCase):
    def page(self):
        self.g.handle_event("nav_guardian", "g_cycles")
        self.g.render()
        return self.g.last_rendered_regions["mainContentHtml"]

    def test_role_dropdown_is_gone_and_a_name_search_sits_beside_the_band_dropdown(self):
        h = self.page()
        self.assertNotIn("All Candidates", h)
        self.assertNotIn("Filter by Role Activity", h)
        self.assertIn('aria-label="Filter by Band"', h)
        self.assertIn('aria-label="Search candidates"', h)
        self.assertLess(h.index('aria-label="Filter by Band"'), h.index('aria-label="Search candidates"'))

    def test_search_filters_the_candidates_by_name_and_combines_with_the_band(self):
        self.page()
        self.g.handle_event("filter_cycle_performance", json.dumps({"band_filter": "all", "q": "tanvi"}))
        h = self.page()
        self.assertIn("Tanvi Shah", h)
        self.assertNotIn("Rohan Deshmukh", h)
        self.assertIn("Clear search", h)
        self.g.handle_event("filter_cycle_performance", json.dumps({"band_filter": "B1", "q": "tanvi"}))
        self.assertNotIn("Tanvi Shah", self.page())                                      # she is B3: band and search must both match
        self.g.handle_event("filter_cycle_performance", json.dumps({"band_filter": "all", "q": ""}))
        self.assertIn("Rohan Deshmukh", self.page())


if __name__ == "__main__":
    unittest.main()
