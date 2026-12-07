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


def _save(g, name="Cycle 2", code="C2-2027", start="2027-01-01", end="2027-06-30", rating="2027-06-23"):
    g.handle_event("save_cycle", json.dumps({"name": name, "code": code, "start_date": start, "end_date": end, "rating_start": rating}))
    return next((c for c in store.get_all_cycles() if c.code == code), None)


class CycleCase(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.g = _login(GUARDIAN)

    def tearDown(self):
        store.reset_to_seed()


class TestSavingACycle(CycleCase):
    def test_new_cycle_dialog_is_a_performance_year_with_two_halves(self):
        self.g.handle_event("open_create_cycle_modal", "{}")
        self.g.render()
        h = self.g.last_rendered_regions["modalHtml"]
        for field in ("new-cycle-year", "new-h1-start", "new-h1-end", "new-h1-rating", "new-h2-start", "new-h2-end", "new-h2-rating"):
            self.assertIn(f'id="{field}"', h)
        for gone in ("new-cycle-notes", "new-cycle-clone", "new-cycle-auto-close", "Focus Goals", "Curriculum Setup", "Launch Cycle", "new-cycle-name"):
            self.assertNotIn(gone, h)
        self.assertEqual(h.count('class="gd-btn'), 6)                                  # both dates and the window's first day of each half open the glass calendar
        self.assertIn('data-gd-max="new-h1-end"', h)                                   # the window picker only offers days that keep the 7 days inside the half
        self.assertIn("Save year", h)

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


class TestEndCycle(CycleCase):
    """End Cycle: a button opens a dialog; "Save cycle" saves the appraisals and closes the cycle (Guardian only)."""

    def _open(self, cid=None):
        cid = cid or store.get_active_cycle_id()
        self.g.handle_event("open_cycle_end_confirm", json.dumps({"cycle_id": cid}))
        self.g.render()
        return cid

    def test_page_has_end_cycle_button_that_only_opens_the_dialog(self):
        self.g.handle_event("nav_guardian", "g_cycles")
        self.g.render()
        h = self.g.last_rendered_regions["mainContentHtml"]
        self.assertIn("End Cycle", h)
        self.assertNotIn("Finalize Cycle", h)
        cid = self._open()
        self.assertEqual(self.g.active_modal, "cycle_end_confirm")
        self.assertEqual(store.get_cycle(cid).status, "active")                          # opening the dialog changes nothing
        m = self.g.last_rendered_regions["modalHtml"]
        self.assertIn("Save cycle", m)
        self.assertIn("finalize_and_close_cycle", m)

    def test_cancel_leaves_the_cycle_running(self):
        cid = self._open()
        self.g.handle_event("close_modal", "{}")
        self.assertIsNone(self.g.active_modal)
        self.assertEqual(store.get_cycle(cid).status, "active")

    def test_save_cycle_saves_every_appraisal_and_closes_it(self):
        cid = self._open()
        self.g.handle_event("finalize_and_close_cycle", json.dumps({"cycle_id": cid}))
        cyc = store.get_cycle(cid)
        self.assertEqual(cyc.status, "closed")
        self.assertTrue(cyc.closed_at)
        self.assertIsNone(self.g.active_modal)
        self.assertEqual(self.g.flash_type, "success")
        apps = store.get_cycle_appraisals(cid)
        self.assertTrue(apps)
        self.assertTrue(all(a.status == "finalized" for a in apps))

    def test_a_new_cycle_can_be_saved_after_ending(self):
        cid = self._open()
        self.g.handle_event("finalize_and_close_cycle", json.dumps({"cycle_id": cid}))
        new = _save(self.g)
        self.assertIsNotNone(new)
        self.assertEqual(new.status, "upcoming")

    def test_cannot_end_a_cycle_that_is_not_running(self):
        cid = self._open()
        self.g.handle_event("finalize_and_close_cycle", json.dumps({"cycle_id": cid}))
        self.g.handle_event("open_cycle_end_confirm", json.dumps({"cycle_id": cid}))     # already closed
        self.assertNotEqual(self.g.active_modal, "cycle_end_confirm")
        self.assertEqual(self.g.flash_type, "error")
        up = _save(self.g)
        self.g.handle_event("open_cycle_end_confirm", json.dumps({"cycle_id": up.id}))   # saved, not started
        self.assertNotEqual(self.g.active_modal, "cycle_end_confirm")
        self.g.handle_event("finalize_and_close_cycle", json.dumps({"cycle_id": up.id}))
        self.assertEqual(store.get_cycle(up.id).status, "upcoming")
        self.assertEqual(self.g.flash_type, "error")

    def test_only_the_guardian_can_end_a_cycle(self):
        c = _login(COSMO)
        cid = store.get_active_cycle_id()
        for action in ("open_cycle_end_confirm", "finalize_and_close_cycle"):
            c.handle_event(action, json.dumps({"cycle_id": cid}))
            self.assertNotEqual(c.active_modal, "cycle_end_confirm")
            self.assertEqual(store.get_cycle(cid).status, "active")

    def test_an_ended_cycle_cannot_be_started_again_but_stays_viewable(self):
        cid = self._open()
        self.g.handle_event("finalize_and_close_cycle", json.dumps({"cycle_id": cid}))
        n_apps = len(store.get_cycle_appraisals(cid))
        for payload in (json.dumps({"cycle_id": cid}), json.dumps({"cycle_id": cid, "confirmed": True}), cid):
            self.g.handle_event("activate_cycle", payload)
            self.assertEqual(self.g.flash_type, "error")
            self.assertIn("cannot be started again", self.g.last_flash_message)
            self.assertIsNone(self.g.active_modal)                                        # no "Start anyway" dialog either
            self.assertEqual(store.get_cycle(cid).status, "closed")
        self.assertEqual(len(store.get_cycle_appraisals(cid)), n_apps)                   # nothing was recalculated
        # no Set Active anywhere, and the ended cycle can still be opened and read
        self.g.handle_event("nav_guardian", "g_cycles")
        self.g.handle_event("select_cycle", cid)
        self.g.render()
        h = self.g.last_rendered_regions["mainContentHtml"]
        self.assertNotIn("Set Active", h)
        self.assertNotIn("Set as active cycle", h)
        self.assertIn(store.get_cycle(cid).name, h)
        self.assertIn("Archived", h)

    def test_the_rest_route_also_refuses_an_ended_cycle(self):
        from starapp.cycles import activate_cycle
        cid = self._open()
        self.g.handle_event("finalize_and_close_cycle", json.dumps({"cycle_id": cid}))
        ok, msg, cyc = activate_cycle(cid, store, actor_id=GUARDIAN)
        self.assertFalse(ok)
        self.assertIsNone(cyc)
        self.assertEqual(store.get_cycle(cid).status, "closed")

    def test_a_cosmonaut_still_sees_the_ended_cycle_and_its_result(self):
        cid = self._open()
        self.g.handle_event("finalize_and_close_cycle", json.dumps({"cycle_id": cid}))
        c = _login(COSMO)
        c.handle_event("nav_cosmonaut", "c_choose_cycle")
        c.render()
        self.assertIn(store.get_cycle(cid).name, c.last_rendered_regions["mainContentHtml"])


if __name__ == "__main__":
    unittest.main()
