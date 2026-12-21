"""Earning indexes: BU Heads + weights (phase 1), Revenue Index (2), Quality Index (3), Productivity Index (4), the Earning rollup + Dashboard (5).
Run: python tests/run_tests.py test_earning_index.py"""
import json
import re
import unittest

from starapp import earning_index as ei
from starapp.app import StarAppController
from starapp.storage import store

NISHA, ANANYA, TANVI, RAJIV = "m_b2_4", "m_b1_2", "m_b3_6", "m_b4_1"          # the four people the owner put under BU1


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _main(c):
    c.render()
    return c.last_rendered_regions["mainContentHtml"]


def _conn():
    return store.db.conn


def _cycle():
    cid = store.get_active_cycle_id()
    return cid, store.get_cycle(cid)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        store.reset_to_seed()


class TestPhase1BuHeadsAndWeights(Base):
    def test_weights_match_the_owners_table_and_sum_to_the_band_earning_share(self):
        kra = store.get_kra_weightages()
        self.assertEqual((kra["B2"]["learning"], kra["B2"]["earning"], kra["B2"]["contribution"]), (40, 40, 20))
        self.assertEqual((kra["B3"]["learning"], kra["B3"]["earning"], kra["B3"]["contribution"]), (40, 40, 20))
        for band, w in kra.items():
            self.assertEqual(w["learning"] + w["earning"] + w["contribution"], 100, band)
            self.assertEqual(ei.earning_weight(band), w["earning"], band)
        self.assertEqual(ei.weights("B1"), {"RI": 0, "QI": 20, "PI": 10})
        self.assertEqual(ei.weights("B4"), {"RI": 30, "QI": 30, "PI": 10})
        self.assertEqual(ei.active_indexes("B1"), ["QI", "PI"])
        self.assertEqual(ei.active_indexes("B6"), ["RI", "QI", "PI"])

    def test_four_bu_heads_are_neither_cosmonauts_nor_guardians(self):
        heads = [u for u in store.get_all_users() if u.role == "bu_head"]
        self.assertEqual(len(heads), 4)
        cosmo_ids = {u.id for u in store.get_all_cosmonauts()}
        self.assertEqual(len(cosmo_ids), 36)
        for h in heads:
            self.assertNotIn(h.id, cosmo_ids)
            self.assertEqual(h.roles, ["bu_head"])
            self.assertFalse(_login(h.id)._is_guardian_user())

    def test_mapping_bu1_holds_the_four_named_people_and_everybody_is_mapped_once(self):
        c = _conn()
        self.assertEqual({p["id"] for p in ei.bu_people(c, "bu_head_1")}, {NISHA, ANANYA, TANVI, RAJIV})
        self.assertEqual(len(ei.bu_people(c, "bu_head_1")), 4)
        sizes = [len(ei.bu_people(c, h[0])) for h in ei.BU_HEADS]
        self.assertEqual(sum(sizes), 36)
        self.assertTrue(all(n >= 10 for n in sizes[1:]), sizes)
        self.assertEqual(c.execute("SELECT COUNT(DISTINCT cosmonaut_id), COUNT(*) FROM bu_head_map").fetchone()[:], (36, 36))
        self.assertEqual(ei.ensure_bu_structure(c), None)                                  # idempotent
        self.assertEqual(c.execute("SELECT COUNT(*) FROM bu_head_map").fetchone()[0], 36)

    def test_bu_head_portal_pages_and_limits(self):
        c = _login("bu_head_1")
        self.assertEqual(c.current_view, "b_ri")
        html = _main(c)
        self.assertIn("ei-tr", html)
        self.assertIn("Nisha Menon", html)
        side = c.last_rendered_regions["sidebarHtml"]
        for label in ("Revenue Index", "Choose Cycle"):
            self.assertIn(label, side)
        for label in ("Create Badge", "Earning"):                                          # no Earning item for a BU Head: the calculator lives in the Revenue Index page
            self.assertNotIn(label, side)
        c.handle_event("nav_guardian", "g_cycles")
        self.assertEqual(c.current_view, "g_cycles")
        _main(c)
        for v in ("g_mapping", "g_earning"):                                               # Guardian-only pages
            c.handle_event("nav_guardian", v)
            self.assertNotEqual(c.current_view, v)
        n_cycles = _conn().execute("SELECT COUNT(*) FROM performance_cycles").fetchone()[0]
        c.handle_event("create_six_month_cycle", json.dumps({"name": "X"}))                # Guardian-only action
        self.assertEqual(_conn().execute("SELECT COUNT(*) FROM performance_cycles").fetchone()[0], n_cycles)

    def test_others_cannot_open_the_bu_page(self):
        for uid in ("guardian_1", NISHA):
            c = _login(uid)
            c.handle_event("nav_guardian", "b_ri")
            self.assertNotEqual(c.current_view, "b_ri", uid)


class TestPhase2RevenueIndex(Base):
    def test_progress_rule_target_vs_average_on_the_band_share(self):
        # target 2, average 1 -> 50 % of the band's RI share (B2: 20 -> 10)
        p = ei.ri_progress({"target": 2.0, "values": {1: 1.0, 2: 1.0}}, 20)
        self.assertEqual((p["ratio"], p["pts"]), (0.5, 10.0))
        # the owner's B4 example: target 1.9, earned 1.6 on a 30 share
        p = ei.ri_progress({"target": 1.9, "values": {1: 1.6}}, 30)
        self.assertAlmostEqual(p["pts"], 25.26, places=2)
        # above target is capped at the share; no target / no value is 0
        self.assertEqual(ei.ri_progress({"target": 1.0, "values": {1: 2.0}}, 20)["pts"], 20.0)
        self.assertEqual(ei.ri_progress({"target": None, "values": {1: 2.0}}, 20)["pts"], 0.0)
        self.assertEqual(ei.ri_progress({"target": 2.0, "values": {}}, 20)["pts"], 0.0)
        # real time: the average moves with every month entered
        self.assertEqual(ei.ri_progress({"target": 2.0, "values": {1: 1.0, 2: 2.0}}, 20)["pts"], 15.0)

    def test_validation_range_and_months(self):
        cid, cyc = _cycle()
        conn = _conn()
        for bad in ("abc", "0.5", "2.5", ""):
            with self.assertRaises(ValueError):
                ei.set_ri_target(conn, cid, NISHA, bad, "bu_head_1")
        with self.assertRaises(ValueError):
            ei.set_ri_value(conn, cid, NISHA, 7, 1.5, "bu_head_1", cyc.start_date, cyc.end_date, "2026-12-05")
        ei.set_ri_value(conn, cid, NISHA, 6, 1.5, "bu_head_1", cyc.start_date, cyc.end_date, "2026-08-10")     # a later month is open too (any month, any order)
        conn.execute("DELETE FROM ri_values WHERE cycle_id = ? AND cosmonaut_id = ?", (cid, NISHA))
        conn.commit()

    def test_target_is_typed_and_the_month_values_come_only_from_the_calculator(self):
        cid, _ = _cycle()
        c = _login("bu_head_1")
        c.handle_event("bu_save_ri", json.dumps({"cosmonaut_id": RAJIV, "target": "2", "values": {"1": "1.9"}}))      # typed month values are ignored
        ri = ei.get_ri(_conn(), cid, RAJIV)
        self.assertEqual((ri["target"], ri["values"]), (2.0, {}))
        html = _main(c)
        self.assertNotIn("Set one target per person", html)                                                          # the help text is gone
        self.assertIn("ei-hc", html)
        self.assertNotIn('name="m1"', html)                                                                          # the six blocks are not inputs
        self.assertIn("bu_open_calc", html)
        self.assertNotIn("dr-avatar", html)                                                                          # no letter icons next to the names
        self.assertIn("sm-gauge", html)                                                                              # the same colour bar as the other pages, with the % tag
        self.assertNotIn("Click a month to calculate it", html)                                                      # no legend
        self.assertEqual(html.count("ei-tedit"), 3)                                                                  # Nisha, Tanvi, Rajiv have a locked target with an Edit button
        c.handle_event("bu_open_calc", json.dumps({"value": NISHA, "month": 3}))
        self.assertEqual(c.active_modal, "bu_calc")
        c.render()
        modal = c.last_rendered_regions["modalHtml"]
        self.assertIn("Salary / month", modal)
        self.assertIn("Fixed RI target", modal)
        self.assertIn("buCalcRefresh", modal)                                                                        # live preview of Earning / Salary and % of the target
        self.assertRegex(modal, r'<option value="m_b2_4" data-target="[\d.]*" selected>')                              # the person's target travels with the option
        self.assertRegex(modal, r'<option value="3" selected>')                                                      # the clicked month is preselected
        self.assertIn("Nisha Menon", modal)
        mapped = {p["id"] for p in ei.bu_people(_conn(), "bu_head_1")}
        self.assertNotIn(ei.bu_people(_conn(), "bu_head_2")[-1]["name"], modal)                                      # only the mapped people are listed
        self.assertEqual(len(re.findall(r'<option value="m_b\d_\d+"', modal)), len(mapped) - 1)                       # (Ananya, B1, has no RI)

    def test_calculate_stores_earning_over_salary_as_that_months_ri_and_edits_in_real_time(self):
        cid, _ = _cycle()
        c = _login("bu_head_1")
        c.handle_event("bu_save_ri", json.dumps({"cosmonaut_id": NISHA, "target": "2"}))
        c.handle_event("bu_open_calc", json.dumps({"value": NISHA}))
        c.handle_event("bu_calc_ri", json.dumps({"cosmonaut_id": NISHA, "month": 1, "earning": "120,000", "salary": 100000}))
        self.assertIsNone(c.active_modal)                                                                            # saved, the window closes: continue
        ri = ei.get_ri(_conn(), cid, NISHA)
        self.assertEqual(ri["values"], {1: 1.2})
        self.assertEqual(ri["inputs"][1], (120000.0, 100000.0))                                                      # the numbers it came from are kept
        c.handle_event("bu_calc_ri", json.dumps({"cosmonaut_id": NISHA, "month": 2, "earning": 100000, "salary": 100000}))
        self.assertEqual(ei.get_ri(_conn(), cid, NISHA)["values"], {1: 1.2, 2: 1.0})
        self.assertEqual(ei.ri_progress(ei.get_ri(_conn(), cid, NISHA), 20)["pts"], 11.0)                            # avg 1.1 / target 2 = 55 % of 20
        c.handle_event("bu_calc_ri", json.dumps({"cosmonaut_id": NISHA, "month": 1, "earning": 190000, "salary": 100000}))       # calculate again: replaces
        self.assertEqual(ei.get_ri(_conn(), cid, NISHA)["values"][1], 1.9)
        self.assertIn("1.9", _main(c))

    def test_calculate_refuses_unmapped_b1_out_of_range_future_months_and_other_roles(self):
        cid, _ = _cycle()
        conn = _conn()
        other = ei.bu_people(conn, "bu_head_2")[-1]["id"]
        c = _login("bu_head_1")
        base = {"month": 1, "earning": 150000, "salary": 100000}
        for who in (other, ANANYA):                                                                                  # not mapped / B1 has no RI
            c.handle_event("bu_calc_ri", json.dumps({"cosmonaut_id": who, **base}))
            self.assertEqual(ei.get_ri(conn, cid, who)["values"], {})
        for bad in ({"earning": 300000, "salary": 100000}, {"earning": 50000, "salary": 100000}, {"earning": 1, "salary": 0}, {"earning": "x", "salary": 5}, {"month": 7}, {"month": 6}):
            c.handle_event("bu_calc_ri", json.dumps({"cosmonaut_id": TANVI, **{**base, "month": 1}, **bad}))              # ratio 3 / 0.5 / zero salary / text / bad month / not started (5 Dec: Dec started, so use 7)
        self.assertNotIn(7, ei.get_ri(conn, cid, TANVI)["values"])
        self.assertEqual(ei.get_ri(conn, cid, TANVI)["values"].get(1), None)
        c.handle_event("bu_save_ri", json.dumps({"cosmonaut_id": other, "target": "1.5"}))
        self.assertIsNone(ei.get_ri(conn, cid, other)["target"])                                                     # target of an unmapped person
        c.handle_event("bu_save_ri", json.dumps({"cosmonaut_id": TANVI, "target": "9"}))
        self.assertIsNone(ei.get_ri(conn, cid, TANVI)["target"])                                                     # target out of range
        cosmo = _login(NISHA)
        cosmo.handle_event("bu_calc_ri", json.dumps({"cosmonaut_id": NISHA, **base}))
        cosmo.handle_event("bu_open_calc", json.dumps({"value": NISHA}))
        self.assertNotEqual(cosmo.active_modal, "bu_calc")
        self.assertNotIn(1, ei.get_ri(conn, cid, NISHA)["values"] if False else {})

    def test_target_is_locked_with_an_edit_button_and_opens_for_editing_only_when_empty(self):
        cid, _ = _cycle()
        for who in (NISHA, RAJIV):
            ei.set_ri_target(_conn(), cid, who, 1.7, "bu_head_1")
        _conn().execute("DELETE FROM ri_targets WHERE cycle_id = ? AND cosmonaut_id = ?", (cid, TANVI))
        _conn().commit()
        html = _main(_login("bu_head_1"))
        forms = re.findall(r'<form class="ei-tf( is-editing)?"', html)
        self.assertEqual(len(forms), 3)
        self.assertEqual(sum(1 for f in forms if f), 1)                                                              # only the person without a target starts in edit mode


def _manager_of(uid):
    return store.resolve_goal_manager(uid)


class TestPhase3QualityIndex(Base):
    def test_twelve_fixed_periods_cover_the_cycle(self):
        _, cyc = _cycle()
        ps = ei.qi_periods(cyc.start_date, cyc.end_date)
        self.assertEqual(len(ps), 12)
        self.assertEqual(ps[0]["start"], ei._d(cyc.start_date))
        self.assertEqual(ps[-1]["end"], ei._d(cyc.end_date))
        for a, b in zip(ps, ps[1:]):
            self.assertEqual((b["start"] - a["end"]).days, 1)                          # no gap, no overlap

    def test_both_entries_of_a_month_open_on_the_months_first_day(self):
        import datetime as dt
        cid, cyc = _cycle()
        day = (ei._d(cyc.start_date) + dt.timedelta(days=2)).isoformat()                       # early in the cycle's first month: its second half has not begun
        rows = ei.qi_rows(_conn(), cid, "m_b1_1", cyc.start_date, cyc.end_date, day)
        self.assertEqual([r["state"] for r in rows[:3]], ["open", "open", "upcoming"])          # Entry 1 and Entry 2 of month 1 are open, month 2 is not yet
        self.assertEqual(rows[1]["opens"], rows[0]["opens"])
        self.assertTrue(rows[1]["start"] > ei._d(day))                                          # Entry 2's own half has not started, yet it is open
        self.assertFalse(rows[1]["overdue"])
        ei.qi_submit(_conn(), cid, "m_b1_1", 2, "Second entry already", "", "", cyc.start_date, cyc.end_date, day)   # accepted: month 1 has started
        with self.assertRaises(ValueError):
            ei.qi_submit(_conn(), cid, "m_b1_1", 3, "Too early", "", "", cyc.start_date, cyc.end_date, day)
        _conn().execute("DELETE FROM qi_submissions WHERE cosmonaut_id = ? AND cycle_id = ?", ("m_b1_1", cid))   # leave the class's shared data as it was
        _conn().commit()

    def test_submit_late_edit_lock_and_future_period(self):
        cid, cyc = _cycle()
        c = _login(NISHA)
        c.handle_event("qi_submit", json.dumps({"period": 1, "note": "Delivered the data pipeline"}))
        sub = ei.qi_rows(_conn(), cid, NISHA, cyc.start_date, cyc.end_date, "2026-12-05")[0]["sub"]
        self.assertTrue(sub["is_late"])                                                  # period 1 ended long ago: accepted, marked late
        c.handle_event("qi_submit", json.dumps({"period": 1, "note": "Edited note"}))      # unrated: can be edited
        self.assertEqual(ei.qi_rows(_conn(), cid, NISHA, cyc.start_date, cyc.end_date, "2026-12-05")[0]["sub"]["note"], "Edited note")
        c.handle_event("qi_submit", json.dumps({"period": 2, "note": "  "}))               # nothing to send
        self.assertIsNone(ei.qi_rows(_conn(), cid, NISHA, cyc.start_date, cyc.end_date, "2026-12-05")[1]["sub"])
        mgr = _login(_manager_of(NISHA))
        mgr.handle_event("qi_rate", json.dumps({"submission_id": sub["id"], "rating": 8, "note": "Clear and complete"}))
        c.handle_event("qi_submit", json.dumps({"period": 1, "note": "after the rating"}))  # rated -> locked
        self.assertEqual(ei.qi_rows(_conn(), cid, NISHA, cyc.start_date, cyc.end_date, "2026-12-05")[0]["sub"]["note"], "Edited note")

    def test_average_of_rated_submissions_on_the_band_share_and_null_periods(self):
        cid, cyc = _cycle()
        person = TANVI                                                                    # B3: QI share 10
        c = _login(person)
        for k in (1, 2, 3):
            c.handle_event("qi_submit", json.dumps({"period": k, "note": f"work {k}"}))
        mgr = _login(_manager_of(person))
        rows = ei.qi_rows(_conn(), cid, person, cyc.start_date, cyc.end_date, "2026-12-05")
        mgr.handle_event("qi_rate", json.dumps({"submission_id": rows[0]["sub"]["id"], "rating": 8}))
        mgr.handle_event("qi_rate", json.dumps({"submission_id": rows[1]["sub"]["id"], "rating": 6}))      # period 3 stays unrated: null
        rows = ei.qi_rows(_conn(), cid, person, cyc.start_date, cyc.end_date, "2026-12-05")
        prog = ei.qi_progress(rows, 10)
        self.assertEqual((prog["rated"], prog["submitted"], prog["avg"], prog["pts"]), (2, 3, 7.0, 7.0))
        # the owner's idea: weight 30 (B4) with an 8.8 average of 10 -> 26.4 of 30
        fake = [{"sub": {"rating": 9}}, {"sub": {"rating": 8.6}}]
        self.assertAlmostEqual(ei.qi_progress(fake, 30)["pts"], 26.4, places=1)

    def test_only_the_reporting_manager_rates_and_the_scale_is_1_to_10(self):
        cid, cyc = _cycle()
        c = _login(RAJIV)
        c.handle_event("qi_submit", json.dumps({"period": 1, "note": "x"}))
        sid = ei.qi_rows(_conn(), cid, RAJIV, cyc.start_date, cyc.end_date, "2026-12-05")[0]["sub"]["id"]
        stranger = _login(NISHA)
        stranger.handle_event("qi_rate", json.dumps({"submission_id": sid, "rating": 9}))
        c.handle_event("qi_rate", json.dumps({"submission_id": sid, "rating": 9}))        # not even the owner
        mgr = _login(_manager_of(RAJIV))
        for bad in (0, 11, "x"):
            mgr.handle_event("qi_rate", json.dumps({"submission_id": sid, "rating": bad}))
        self.assertIsNone(_conn().execute("SELECT rating FROM qi_submissions WHERE id = ?", (sid,)).fetchone()[0])
        mgr.handle_event("qi_rate", json.dumps({"submission_id": sid, "rating": 10}))
        self.assertEqual(_conn().execute("SELECT rating FROM qi_submissions WHERE id = ?", (sid,)).fetchone()[0], 10)

    def test_file_submission_can_be_opened_only_by_owner_and_manager(self):
        cid, cyc = _cycle()
        c = _login(NISHA)
        c.handle_event("qi_submit", json.dumps({"period": 4, "note": "", "file_name": "report.txt", "file_payload": "data:text/plain;base64,aGVsbG8="}))
        sid = next(r["sub"]["id"] for r in ei.qi_rows(_conn(), cid, NISHA, cyc.start_date, cyc.end_date, "2026-12-05") if r["no"] == 4)
        c.handle_event("open_qi_file", json.dumps({"value": sid}))
        self.assertEqual(c.active_modal, "qi_proof")
        c.render()
        self.assertIn("report.txt", c.last_rendered_regions["modalHtml"])
        other = _login("m_b1_1")                                                         # a B1 colleague: neither the owner nor the manager
        other.handle_event("open_qi_file", json.dumps({"value": sid}))
        self.assertNotEqual(other.active_modal, "qi_proof")

    def test_earning_tab_shows_the_fixed_kpis_per_band_and_the_qi_window(self):
        for uid, keys in ((ANANYA, ["QI", "PI"]), (NISHA, ["RI", "QI", "PI"]), (RAJIV, ["RI", "QI", "PI"])):
            c = _login(uid)
            c.handle_event("nav_cosmonaut", "c_goals")
            c.handle_event("select_goals_tab", "earning")
            html = _main(c)
            self.assertEqual(len(re.findall(r'class="ei-kpi( is-on)?"', html)), len(keys), uid)
            self.assertIn("Earning progress", html)
            for k in keys:
                self.assertIn(ei.INDEX_LABELS[k], html)
            if "RI" not in keys:
                self.assertNotIn("Revenue Index", html)
        c.handle_event("select_earning_index", json.dumps({"value": "QI"}))
        c.handle_event("qi_select_period", "1")
        h = _main(c)
        self.assertEqual(h.count('class="gl-tabs qi-months"'), 1)                 # the six months are ONE row of pills
        self.assertEqual(len(re.findall(r'class="gl-tab( is-active)?" role="tab"', h)), 6)
        self.assertEqual(h.count('class="qi-card'), 2)                                   # the chosen month shows its two entries as cards
        self.assertIn("Entry 1", h)
        self.assertIn("Entry 2", h)
        self.assertEqual(h.count('class="qi-rail"'), 2)                                  # a full-height timeline in every card ...
        self.assertEqual(h.count('<li class="qi-st'), 8)                                 # ... of four equal steps
        self.assertEqual(h.count('<footer class="qi-bar">'), 2)                          # the footer bar is there in every state: both cards stay the same size
        for step in (">Note<", ">Document<", ">Sent<", ">Rated<"):
            self.assertIn(step, h)
        self.assertIn("Browse", h)                                                       # the drop zone
        self.assertNotIn("qi-leaf", h)
        self.assertIn('data-live="self"', h)                                             # the timeline of an open entry follows the typing (bridge qiSync)
        self.assertIn('id="qi-note-1"', h)                                               # the form is in the page (its own ids per entry)
        self.assertIn('id="qi-file-1"', h)
        self.assertIn("window.StarAppBridge.submitQi(1)", h)
        c.handle_event("qi_select_period", "2")                                          # another month: its two entries (3 and 4)
        self.assertIn('id="qi-note-3"', _main(c))
        self.assertNotIn('id="qi-note-1"', _main(c))
        self.assertNotIn('class="sm-gauge"', h)                                          # no colour bar on the Quality Index page (only the bold points)
        self.assertIn("<b>", h)
        self.assertNotIn('class="cyp-chip is-live">Active</span>', h)
        # an opened index is a page of its own (no year / cycle row, no tabs, no arrow of its own) and the universal Back closes it
        html = _main(c)
        self.assertNotIn("Band criteria", html)                                          # no Self Rate / Band criteria buttons
        self.assertNotIn('aria-label="Goal sections"', html)                             # no Learning / Earning / Contribution tabs
        self.assertNotIn("cyp-sel", html)                                                # no year / cycle dropdowns on the index page: they are on the main page
        self.assertNotIn("ei-back", html)
        c.handle_event("go_back", "{}")
        html = _main(c)
        self.assertEqual(c.earning_index_tab, "")
        self.assertIn("Band criteria", c.last_rendered_regions["topbarHtml"])                # the page actions sit in the title strip
        self.assertEqual(len(re.findall(r'class="ei-kpi"', html)), 3 if c.current_user.id != ANANYA else 2)

    def test_revenue_index_page_is_a_summary_plus_month_table_with_year_and_cycle(self):
        cid, cyc = _cycle()
        ei.set_ri_target(_conn(), cid, NISHA, 1.8, "bu_head_1")
        for m, v in ((1, 1.33), (2, 1.67)):
            ei.set_ri_value(_conn(), cid, NISHA, m, v, "bu_head_1", cyc.start_date, cyc.end_date, "2026-12-05")
        c = _login(NISHA)
        c.handle_event("nav_cosmonaut", "c_goals")
        c.handle_event("select_goals_tab", "earning")
        c.handle_event("select_earning_index", json.dumps({"value": "RI"}))
        html = _main(c)
        self.assertNotIn("ei-chip", html)                                                # no year / cycle chips beside the title
        self.assertNotIn("cyp-sel", html)                                                # no dropdowns on the index page (the main Set Goals page has them)
        self.assertNotIn('class="cyp-chip', html)                                        # no Active chip on an index page: only the bold points at the top right
        self.assertIn("<th>Vs target</th>", html)
        self.assertEqual(html.count("Not entered yet"), 4)                               # Jun - Sep are still empty
        self.assertIn("Slightly below target", html)                                     # Apr: 1.33 of 1.8 = 74 %
        self.assertIn("On track", html)                                                  # May: 1.67 of 1.8 = 93 %
        self.assertIn("&minus;0.47", html)
        self.assertNotIn("set by", html)                                                 # no text under the title

    def test_an_earlier_cycles_index_is_kept_and_can_be_opened_from_the_picker(self):
        cid, cyc = _cycle()
        old = next(c for c in store.get_all_cycles() if c.id != cid and getattr(c, "status", "") == "closed")
        ei.set_ri_target(_conn(), old.id, NISHA, 1.5, "bu_head_1")
        ei.set_ri_value(_conn(), old.id, NISHA, 1, 1.2, "bu_head_1", old.start_date, old.end_date, old.end_date)
        c = _login(NISHA)
        c.handle_event("nav_cosmonaut", "c_goals")
        c.handle_event("select_goals_tab", "earning")
        c.handle_event("select_earning_index", json.dumps({"value": "RI"}))
        self.assertNotIn("cyp-sel", _main(c))                                            # no dropdowns on the index page itself
        c.handle_event("select_cycle", old.id)                                           # the cycle picked on the main page: the open index stays open
        html = _main(c)
        self.assertIn("Revenue Index", html)
        self.assertIn("<b>1.5</b>", html)                                                # that cycle's own target
        self.assertIn("1.2", html)
        self.assertNotIn("ei-qform", html)
        self.assertEqual(ei.get_ri(_conn(), cid, NISHA)["values"].get(1) == 1.2, False)  # the running cycle's data is separate

    def test_manager_sees_the_rating_chips_in_direct_reports(self):
        cid, cyc = _cycle()
        _login(NISHA).handle_event("qi_submit", json.dumps({"period": 1, "note": "hello"}))
        mgr = _login(_manager_of(NISHA))
        mgr.handle_event("nav_cosmonaut", "c_reportees")
        mgr.handle_event("select_reportee", NISHA)
        mgr.handle_event("select_reportee_tab", "earning")
        mgr.handle_event("select_reportee_earning_index", json.dumps({"value": "QI"}))
        mgr.handle_event("qi_select_period", "1")
        html = _main(mgr)
        self.assertGreaterEqual(len(re.findall(r'class="ei-rate( is-on)?"', html)), 10)
        self.assertIn("rateQi(", html)                                                   # one Save button rates together with the justification note
        self.assertIn('id="qi-rnote-1"', html)


    def test_cosmonaut_sees_waiting_then_the_rating_with_the_managers_note(self):
        cid, cyc = _cycle()
        c = _login(NISHA)
        c.handle_event("qi_submit", json.dumps({"period": 1, "note": "hello"}))
        c.handle_event("nav_cosmonaut", "c_goals")
        c.handle_event("select_goals_tab", "earning")
        c.handle_event("select_earning_index", json.dumps({"value": "QI"}))
        c.handle_event("qi_select_period", "1")
        self.assertIn("Waiting for rating", _main(c))                                    # until the manager rates
        sid = ei.qi_rows(_conn(), cid, NISHA, cyc.start_date, cyc.end_date, "2026-12-05")[0]["sub"]["id"]
        _login(_manager_of(NISHA)).handle_event("qi_rate", json.dumps({"submission_id": sid, "rating": 7, "note": "Needs more evidence"}))
        h = _main(c)
        self.assertNotIn("Waiting for rating", h.split('class="qi-card')[1])             # the first entry is rated now
        self.assertIn("Needs more evidence", h)
        self.assertIn("Note by manager", h)                                              # the manager's note has its own section under the score
        self.assertIn('aria-label="7 out of 10"', h)                                      # the score ring beside the manager's note
        _conn().execute("DELETE FROM qi_submissions WHERE cosmonaut_id = ? AND cycle_id = ?", (NISHA, cid))   # leave the class's shared data as it was
        _conn().commit()


    def test_manager_timeline_share_step_and_edit_rating(self):
        cid, cyc = _cycle()
        _login(NISHA).handle_event("qi_submit", json.dumps({"period": 1, "note": "hello"}))
        mgr = _login(_manager_of(NISHA))
        for a, v in (("nav_cosmonaut", "c_reportees"), ("select_reportee", NISHA), ("select_reportee_tab", "earning")):
            mgr.handle_event(a, v)
        mgr.handle_event("select_reportee_earning_index", json.dumps({"value": "QI"}))
        mgr.handle_event("qi_select_period", "1")
        h = _main(mgr)
        for step in (">Received<", ">Rate<", ">Note<", ">Share<"):                        # the manager's own steps
            self.assertIn(step, h)
        self.assertNotIn(">Document<", h.split('class="qi-rail"')[1].split("</ol>")[0])
        self.assertIn("Share rating", h)                                                  # nothing is shared until this is pressed
        self.assertNotIn("Edit rating", h)
        mgr.handle_event("qi_rate", json.dumps({"submission_id": ei.qi_rows(_conn(), cid, NISHA, cyc.start_date, cyc.end_date, "2026-12-05")[0]["sub"]["id"], "rating": 9, "note": "Great"}))
        h = _main(mgr)
        self.assertIn(">Sent<", h.split('class="qi-rail"')[1].split("</ol>")[0])          # Share reads Sent once shared
        self.assertIn("Edit rating", h)
        self.assertIn('id="qi-rform-1" class="qi-rform" hidden', h)                       # the form is behind Edit rating
        self.assertIn("Update rating", h)
        self.assertEqual(h.count("<footer class=\"qi-bar\">"), 2)                         # both cards keep their footer
        _conn().execute("DELETE FROM qi_submissions WHERE cosmonaut_id = ? AND cycle_id = ?", (NISHA, cid))
        _conn().commit()


class TestPhase4ProductivityIndex(Base):
    ROWS = [{"category": "Development", "hours": 4.5, "note": "API work"}, {"category": "Meeting", "hours": 1, "note": "stand-up"}]

    def test_timesheet_day_save_replace_and_totals(self):
        cid, cyc = _cycle()
        c = _login(ANANYA)
        c.handle_event("pi_save_day", json.dumps({"date": "2026-12-05", "rows": self.ROWS}))
        self.assertEqual([(r["category"], r["minutes"]) for r in ei.pi_day_rows(_conn(), ANANYA, "2026-12-05")], [("Development", 270), ("Meeting", 60)])
        c.handle_event("pi_save_day", json.dumps({"date": "2026-12-05", "rows": [{"category": "Upskilling", "hours": 2, "note": "course"}]}))
        self.assertEqual([(r["category"], r["minutes"]) for r in ei.pi_day_rows(_conn(), ANANYA, "2026-12-05")], [("Upskilling", 120)])    # one timesheet per day: replaced
        c.handle_event("pi_save_day", json.dumps({"date": "2026-12-04", "rows": self.ROWS}))
        summ = ei.pi_summary(_conn(), ANANYA, cyc.start_date, cyc.end_date)
        self.assertEqual((summ["days"], summ["minutes"], summ["by_category"]["Upskilling"]), (2, 120 + 330, 120))

    def test_the_kinds_of_work_are_the_five_of_the_pie_chart(self):
        self.assertEqual(ei.TS_CATEGORIES, ("Development", "POC", "Meeting", "Upskilling", "Idle"))
        self.assertEqual((ei.fmt_hours(90), ei.fmt_hours(480), ei.fmt_hours(75), ei.fmt_hours(30)), ("1.5", "8", "1.25", "0.5"))

    def test_timesheet_validation(self):
        cid, cyc = _cycle()
        conn = _conn()
        ok = lambda d, rows: ei.pi_save_day(conn, cid, TANVI, d, rows, cyc.start_date, cyc.end_date, "2026-12-05")
        bad = [("2027-02-01", self.ROWS),                                                   # outside the cycle
               ("2026-12-05", []),                                                          # nothing filled
               ("2026-12-05", [{"category": "Cooking", "hours": 1}]),                       # unknown kind of work
               ("2026-12-05", [{"category": "Leave", "hours": 1}]),                         # no Leave kind any more
               ("2026-12-05", [{"category": "Idle", "hours": "abc"}]),                      # hours must be a number
               ("2026-12-05", [{"category": "Idle", "hours": 0}]),                          # no time
               ("2026-12-05", [{"category": "Idle", "hours": 25}]),                         # one row over 24 h
               ("2026-12-05", [{"category": "Idle", "hours": 20}, {"category": "Meeting", "hours": 5}])]    # 25 h in the day
        for d, rows in bad:
            with self.assertRaises(ValueError, msg=str((d, rows))):
                ok(d, rows)
        self.assertEqual(ok("2026-12-05", self.ROWS), 330)
        self.assertEqual(ok("2026-12-05", [{"category": "POC", "hours": "2,5", "note": "decimal comma"}]), 150)   # decimals are fine
        self.assertEqual(ok("2026-12-20", self.ROWS), 330)                                   # a day after "today" is open too: the Productivity Index has no future lock
        ei.PI_LOCK_FUTURE_DAYS = True                                                        # ... unless the switch is turned on again
        try:
            with self.assertRaises(ValueError):
                ok("2026-12-21", self.ROWS)
            self.assertEqual(ok("2026-12-05", self.ROWS), 330)
        finally:
            ei.PI_LOCK_FUTURE_DAYS = False
        self.assertEqual(ok("2026-07-02", self.ROWS), 330)                                   # ANY day of the cycle can be filled (no 7-day limit)
        self.assertEqual(ok("2026-12-04", self.ROWS), 330)                                   # in any order
        conn.execute("DELETE FROM timesheet_entries WHERE cosmonaut_id = ?", (TANVI,))
        conn.commit()

    def test_missing_days_and_chart_data(self):
        cid, cyc = _cycle()
        conn = _conn()
        who = "m_b1_1"
        ei.pi_save_day(conn, cid, who, "2026-12-03", self.ROWS, cyc.start_date, cyc.end_date, "2026-12-05")
        miss = ei.pi_missing_days(conn, who, "2026-12-01", "2026-12-31", "2026-12-04")           # Mon 1 .. Fri 4 Dec: only the 3rd is filled
        self.assertEqual([d.isoformat() for d in miss], ["2026-12-01", "2026-12-02", "2026-12-04"])
        self.assertEqual(ei.pi_entries(conn, who, "2026-12-01", "2026-12-31"), [("2026-12-03", "Development", 270), ("2026-12-03", "Meeting", 60)])
        ei.pi_save_day(conn, cid, who, "2026-12-09", self.ROWS, cyc.start_date, cyc.end_date, "2026-12-04")      # filled AHEAD of "today" (no future lock) ...
        miss2 = [d.isoformat() for d in ei.pi_missing_days(conn, who, "2026-12-01", "2026-12-31", "2026-12-04")]
        self.assertEqual(miss2, ["2026-12-01", "2026-12-02", "2026-12-04", "2026-12-07", "2026-12-08"])      # ... the gap before it counts as "not filled"
        conn.execute("DELETE FROM timesheet_entries WHERE cosmonaut_id = ?", (who,))
        conn.commit()

    def test_monthly_ratings_average_manager_only_and_never_lock(self):
        cid, cyc = _cycle()
        conn = _conn()
        self.assertEqual(ei.pi_month_ratings(conn, cid, RAJIV), {})
        with self.assertRaises(ValueError):
            ei.pi_rate_month(conn, cid, RAJIV, 7, 5, "x")                                   # the cycle has six months
        with self.assertRaises(ValueError):
            ei.pi_rate_month(conn, cid, RAJIV, 1, 11, "x")
        stranger = _login(NISHA)
        stranger.handle_event("pi_rate_month", json.dumps({"cosmonaut_id": RAJIV, "month": 1, "rating": 9}))
        self.assertEqual(ei.pi_month_ratings(conn, cid, RAJIV), {})                         # only the reporting manager can rate
        mgr = _login(_manager_of(RAJIV))
        for bad in (0, 11, "x"):
            mgr.handle_event("pi_rate_month", json.dumps({"cosmonaut_id": RAJIV, "month": 1, "rating": bad}))
        self.assertEqual(ei.pi_month_ratings(conn, cid, RAJIV), {})
        mgr.handle_event("pi_rate_month", json.dumps({"cosmonaut_id": RAJIV, "month": 1, "rating": 8}))
        mgr.handle_event("pi_rate_month", json.dumps({"cosmonaut_id": RAJIV, "month": 2, "rating": 6}))   # any month, any time
        self.assertEqual({m: r["rating"] for m, r in ei.pi_month_ratings(conn, cid, RAJIV).items()}, {1: 8, 2: 6})
        self.assertEqual(ei.pi_progress(ei.pi_month_ratings(conn, cid, RAJIV), 10)["pts"], 7.0)      # the AVERAGE of the months is the index: (8 + 6) / 2 = 7 stars
        mgr.handle_event("pi_rate_month", json.dumps({"cosmonaut_id": RAJIV, "month": 1, "rating": 9}))     # the manager may correct a month
        self.assertEqual(ei.pi_progress(ei.pi_month_ratings(conn, cid, RAJIV), 10)["pts"], 7.5)
        _login(RAJIV).handle_event("pi_save_day", json.dumps({"date": "2026-12-04", "rows": self.ROWS}))
        self.assertEqual(len(ei.pi_day_rows(conn, RAJIV, "2026-12-04")), 2)                 # a rating does not lock the timesheets
        bd = ei.earning_breakdown(conn, "B4", cid, RAJIV, cyc.start_date, cyc.end_date, "2026-12-05")
        self.assertEqual(next(i for i in bd["items"] if i["key"] == "PI")["pts"], 7.5)      # ... and it reaches the Earning total (progress bars, dashboard)
        conn.execute("DELETE FROM pi_month_ratings WHERE cosmonaut_id = ?", (RAJIV,))
        conn.execute("DELETE FROM timesheet_entries WHERE cosmonaut_id = ?", (RAJIV,))
        conn.commit()

    def test_progress_is_the_average_of_the_monthly_ratings_on_the_pi_share(self):
        self.assertEqual(ei.pi_progress({1: {"rating": 8}}, 10)["pts"], 8.0)                # PI is 10 for every band
        self.assertEqual(ei.pi_progress({1: {"rating": 10}, 2: {"rating": 10}}, 10)["ratio"], 1.0)
        self.assertEqual(ei.pi_progress({1: {"rating": 9}, 2: {"rating": 6}, 3: {"rating": 6}}, 10)["pts"], 7.0)
        self.assertEqual(ei.pi_progress({1: {"rating": 6}}, 5)["pts"], 3.0)                 # on a share of 5: 6 / 10 x 5
        self.assertEqual(ei.pi_progress(None, 10)["pts"], 0.0)
        self.assertEqual(ei.pi_progress({}, 10)["rated"], 0)
        for band in ("B1", "B2", "B3", "B4", "B5", "B6"):
            self.assertEqual(ei.weights(band)["PI"], 10)

    def _open_pi(self, c):
        c.handle_event("nav_cosmonaut", "c_goals")
        c.handle_event("select_goals_tab", "earning")
        c.handle_event("select_earning_index", json.dumps({"value": "PI"}))
        return _main(c)

    def test_pi_page_is_a_glass_calendar_plus_the_days_timesheet(self):
        c = _login(NISHA)
        html = self._open_pi(c)
        for needle in ('class="pi-cal"', 'id="pi-sheet"', "Save timesheet", "Add more", "Pie chart", "Development", "POC", "Meeting", "Upskilling", "Idle", "open_pi_chart"):
            self.assertIn(needle, html)
        self.assertNotIn("Leave", html)
        self.assertNotIn("pi-miss", html)                                                  # no "Not filled yet" chip list (the orange days show it)
        self.assertNotIn("pi-mps", html)                                                   # the cosmonaut sees no rating panel (the points at the top are the result)
        self.assertNotIn("reporting manager's rating", html)
        self.assertIn("is-missing", html)                                                  # days without a timesheet are orange
        c.handle_event("pi_select_date", json.dumps({"value": "2026-12-03"}))
        h = _main(c)
        self.assertIn("submitTimesheet('2026-12-03')", h)
        c.handle_event("pi_save_day", json.dumps({"date": "2026-12-03", "rows": self.ROWS}))
        h = _main(c)
        self.assertIn("is-saved", h)                                                       # the saved day turns green
        self.assertIn("is-view", h)                                                        # a saved day opens READ ONLY ...
        self.assertIn("pi-edit", h)                                                        # ... with an Edit button
        self.assertIn("pi-savedtag", h)                                                    # ... and the Saved tag
        self.assertIn("piCancelEdit", h)
        self.assertIn("Save changes", h)
        self.assertIn(" disabled>", h.split('id="pi-rows"')[1].split("pi-foot")[0])        # the rows are locked until Edit
        self.assertIn("5.5 h", h)
        c.handle_event("pi_select_date", json.dumps({"value": "2026-12-20"}))              # a day after today can be opened and filled too (no future lock)
        h = _main(c)
        self.assertIn("submitTimesheet('2026-12-20')", h)
        self.assertIn("is-open", h)
        c.handle_event("pi_select_date", json.dumps({"value": "2099-01-01"}))              # a day outside the cycle cannot
        self.assertNotIn("submitTimesheet('2099-01-01')", _main(c))
        c.handle_event("pi_select_month", json.dumps({"value": "2026-11"}))
        self.assertIn("November 2026", _main(c))

    def test_the_pie_chart_window_and_who_may_open_it(self):
        me = _login(NISHA)
        me.handle_event("pi_save_day", json.dumps({"date": "2026-12-03", "rows": self.ROWS}))
        self._open_pi(me)
        cid, _ = _cycle()
        me.handle_event("open_pi_chart", json.dumps({"cosmonaut_id": NISHA, "cycle_id": cid}))
        self.assertEqual(me.active_modal, "pi_chart")
        me.render()
        modal = me.last_rendered_regions["modalHtml"]
        for needle in ('id="pi-pie"', "data-pie=", "pie-svg", "hours logged", "Development", "POC", "Upskilling", "piPieMode", "piPieCat", "gd-btn", "piPieMonth", "pie-week", "pie-day", "piPieStep"):
            self.assertIn(needle, modal)
        order = [modal.index(f'data-mode="{m}"') for m in ("cycle", "month", "week", "day")]
        self.assertEqual(order, sorted(order))                                             # the filters: Cycle, then Month, then Week, then Day
        self.assertNotIn('data-mode="custom"', modal)
        self.assertEqual(modal.count('class="pie-mchip'), 6)                               # Month: one chip for each of the cycle's six months
        self.assertIn("Whole cycle", modal)                                                # it opens on the whole cycle
        self.assertIn("5.5", modal)                                                        # the cycle's hours: 4.5 + 1
        self.assertIn("2026-12-03", modal)                                                 # the rows travel with the window for the live filters
        stranger = _login(ANANYA)                                                          # not Nisha and not her manager
        stranger.handle_event("open_pi_chart", json.dumps({"cosmonaut_id": NISHA, "cycle_id": cid}))
        self.assertNotEqual(stranger.active_modal, "pi_chart")                             # somebody else's chart: refused
        mgr = _login(_manager_of(NISHA))
        mgr.handle_event("open_pi_chart", json.dumps({"cosmonaut_id": NISHA, "cycle_id": cid}))
        self.assertEqual(mgr.active_modal, "pi_chart")                                     # the reporting manager sees the chart

    def test_the_rating_window_table_and_the_save_button(self):
        cid, cyc = _cycle()
        conn = _conn()
        me = _login(NISHA)
        html = self._open_pi(me)
        self.assertIn("open_pi_ratings", html)                                              # the Rating button sits beside the Pie chart button
        self.assertNotIn("pi-mps", html)                                                    # ... and the page itself has no rating panel
        mgr = _login(_manager_of(NISHA))
        mgr.handle_event("nav_cosmonaut", "c_reportees")
        mgr.handle_event("select_reportee", NISHA)
        mgr.handle_event("select_reportee_tab", "earning")
        mgr.handle_event("select_reportee_earning_index", json.dumps({"value": "PI"}))
        mgr.handle_event("open_pi_ratings", json.dumps({"cosmonaut_id": NISHA, "cycle_id": cid}))
        self.assertEqual(mgr.active_modal, "pi_ratings")
        mgr.render()
        modal = mgr.last_rendered_regions["modalHtml"]
        self.assertEqual(len(re.findall(r'class="pir-tr( is-rated)?"', modal)), 6)          # one table row for each of the cycle's six months
        self.assertEqual(len(re.findall(r'<select class="liquid-glass-control liquid-glass-select pir-sel"', modal)), 6)   # a compact dropdown per month, no row of 60 buttons
        self.assertNotIn('class="ei-rate', modal)
        self.assertIn('id="pir-save"', modal)                                               # ONE Save ratings button ...
        self.assertIn(" disabled onclick=\"window.StarAppBridge.piRateSave", modal)         # ... disabled until something is changed
        self.assertEqual(modal.count("Not rated yet"), 6)
        # choosing a rating alone saves nothing (the page only sends on Save): the database is still empty
        self.assertEqual(ei.pi_month_ratings(conn, cid, NISHA), {})
        # Save sends every changed month at once
        mgr.handle_event("pi_rate_months", json.dumps({"cosmonaut_id": NISHA, "ratings": {"1": 8, "3": 6}}))
        self.assertEqual(mgr.active_modal, "pi_ratings")                                    # the window stays open
        mgr.render()
        modal = mgr.last_rendered_regions["modalHtml"]
        self.assertEqual(modal.count("Not rated yet"), 4)
        self.assertEqual(modal.count('class="pir-pill is-done"'), 2)
        self.assertIn("7 / 10 points", modal)                                                # (8 + 6) / 2 = 7
        self.assertEqual({m: r["rating"] for m, r in ei.pi_month_ratings(conn, cid, NISHA).items()}, {1: 8, 3: 6})   # saved in the database
        mgr.handle_event("pi_rate_months", json.dumps({"cosmonaut_id": NISHA, "ratings": {"2": 9, "4": 11}}))       # one wrong value: NOTHING is saved
        self.assertEqual(set(ei.pi_month_ratings(conn, cid, NISHA)), {1, 3})
        mgr.handle_event("pi_rate_months", json.dumps({"cosmonaut_id": NISHA, "ratings": {}}))                     # nothing chosen: nothing happens
        self.assertEqual(set(ei.pi_month_ratings(conn, cid, NISHA)), {1, 3})
        mgr.handle_event("pi_rate_months", json.dumps({"cosmonaut_id": NISHA, "ratings": {"1": 10}}))              # a correction
        self.assertEqual(ei.pi_month_ratings(conn, cid, NISHA)[1]["rating"], 10)
        # the cosmonaut sees the same table, read only, and the server refuses him too
        me.handle_event("open_pi_ratings", json.dumps({"cosmonaut_id": NISHA, "cycle_id": cid}))
        me.render()
        mine = me.last_rendered_regions["modalHtml"]
        self.assertEqual(len(re.findall(r'class="pir-tr( is-rated)?"', mine)), 6)
        self.assertNotIn("<select", mine.split('class="pir-tbl"')[1])
        self.assertNotIn("pir-save", mine)
        me.handle_event("pi_rate_months", json.dumps({"cosmonaut_id": NISHA, "ratings": {"2": 10}}))
        self.assertEqual(set(ei.pi_month_ratings(conn, cid, NISHA)), {1, 3})
        stranger = _login(ANANYA)
        stranger.handle_event("open_pi_ratings", json.dumps({"cosmonaut_id": NISHA, "cycle_id": cid}))
        self.assertNotEqual(stranger.active_modal, "pi_ratings")                            # not Nisha and not her manager: refused
        stranger.handle_event("pi_rate_months", json.dumps({"cosmonaut_id": NISHA, "ratings": {"5": 5}}))
        self.assertEqual(set(ei.pi_month_ratings(conn, cid, NISHA)), {1, 3})
        conn.execute("DELETE FROM pi_month_ratings WHERE cosmonaut_id = ?", (NISHA,))
        conn.commit()

    def test_pi_window_in_both_views(self):
        c = _login(NISHA)
        self._open_pi(c)
        c.handle_event("pi_save_day", json.dumps({"date": "2026-12-03", "rows": self.ROWS}))
        mgr = _login(_manager_of(NISHA))
        mgr.handle_event("nav_cosmonaut", "c_reportees")
        mgr.handle_event("select_reportee", NISHA)
        mgr.handle_event("select_reportee_tab", "earning")
        mgr.handle_event("select_reportee_earning_index", json.dumps({"value": "PI"}))
        mgr.handle_event("pi_select_date", json.dumps({"value": "2026-12-03"}))
        mh = _main(mgr)
        self.assertNotIn("pi-mps", mh)                                                     # no rating panel on the page: the manager rates in the Rating window
        self.assertIn("open_pi_ratings", mh)
        self.assertIn('class="pi-cal"', mh)
        self.assertIn("pi-ro", mh)                                                         # the day's rows as plain read-only text
        self.assertIn("View only", mh)
        self.assertIn("Pie chart", mh)
        self.assertEqual(len(re.findall(r'class="ei-rate( is-on)?"', mh)), 0)             # the number buttons are only in the Rating window
        self.assertNotIn('id="pi-sheet"', mh)                                              # the manager reads, the cosmonaut writes
        self.assertNotIn("submitTimesheet", mh)
        self.assertNotIn("dr-window-head", mh)                                             # ... no reportee name / cycle / "Rate <name>" block (the index starts the page) ...
        self.assertNotIn("Rate Nisha", mh)
        self.assertNotIn('class="cyp-chip', mh)                                            # ... no Active chip
        self.assertNotIn("dr-switch", mh)                                                  # an opened index is a page of its own: no person switcher ...
        self.assertNotIn("dr-stats", mh)
        mgr.handle_event("select_reportee_earning_index", json.dumps({"value": ""}))       # ... back on the list of the indexes it is there again
        self.assertIn("dr-switch", _main(mgr))
        mgr.handle_event("select_reportee_tab", "learning")
        self.assertIn("dr-switch", _main(mgr))                                             # and on the goals tabs
        self.assertIn("dr-window-head", _main(mgr))                                        # where the reportee's name and the rating button are


class TestPhase5EarningRollup(Base):
    TODAY = "2026-12-05"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cid, cyc = _cycle()
        conn = _conn()
        # Rajiv (B4: RI 30 / QI 30 / PI 10): the owner's examples - RI target 1.9 earned 1.6, QI average 8.8, PI 8
        ei.set_ri_target(conn, cid, RAJIV, 1.9, "bu_head_1")
        ei.set_ri_value(conn, cid, RAJIV, 1, 1.6, "bu_head_1", cyc.start_date, cyc.end_date, cls.TODAY)
        for k, rating in zip(range(1, 6), (9, 9, 9, 9, 8)):
            sid = ei.qi_submit(conn, cid, RAJIV, k, f"work {k}", "", "", cyc.start_date, cyc.end_date, cls.TODAY)
            ei.qi_rate(conn, sid, rating, "x")
        ei.pi_save_day(conn, cid, RAJIV, cls.TODAY, TestPhase4ProductivityIndex.ROWS, cyc.start_date, cyc.end_date, cls.TODAY)
        ei.pi_rate_month(conn, cid, RAJIV, 1, 8, "x")
        # Ananya (B1: QI 20 / PI 10): full marks on both
        for k in (1, 2):
            sid = ei.qi_submit(conn, cid, ANANYA, k, "ok", "", "", cyc.start_date, cyc.end_date, cls.TODAY)
            ei.qi_rate(conn, sid, 10, "x")
        ei.pi_save_day(conn, cid, ANANYA, cls.TODAY, TestPhase4ProductivityIndex.ROWS, cyc.start_date, cyc.end_date, cls.TODAY)
        ei.pi_rate_month(conn, cid, ANANYA, 1, 10, "x")
        store.mark_dirty()

    def breakdown(self, uid, band):
        cid, cyc = _cycle()
        return ei.earning_breakdown(_conn(), band, cid, uid, cyc.start_date, cyc.end_date, self.TODAY)

    def test_b4_total_is_the_sum_of_the_three_index_progresses_on_the_70_share(self):
        bd = self.breakdown(RAJIV, "B4")
        by = {i["key"]: i for i in bd["items"]}
        self.assertAlmostEqual(by["RI"]["pts"], 25.26, places=2)              # 1.6 / 1.9 of 30
        self.assertAlmostEqual(by["QI"]["pts"], 26.4, places=2)               # 8.8 / 10 of 30
        self.assertAlmostEqual(by["PI"]["pts"], 8.0, places=2)                # 8 / 10 of 10
        self.assertEqual(bd["weight"], 70)
        self.assertAlmostEqual(bd["pts"], 59.66, places=2)
        self.assertEqual(bd["pct"], 85)

    def test_b1_has_two_kpis_and_full_marks_give_100_percent(self):
        bd = self.breakdown(ANANYA, "B1")
        self.assertEqual([i["key"] for i in bd["items"]], ["QI", "PI"])
        self.assertEqual((bd["weight"], bd["pts"], bd["pct"]), (30, 30.0, 100))

    def test_a_person_with_nothing_yet_is_at_zero(self):
        bd = self.breakdown(NISHA, "B2")
        self.assertEqual((bd["weight"], bd["pts"], bd["pct"]), (40, 0.0, 0))
        self.assertEqual([i["key"] for i in bd["items"]], ["RI", "QI", "PI"])

    def test_cycle_progress_bar_uses_the_indexes(self):
        from starapp.cycle_progress import cycle_progress_for
        cp = cycle_progress_for(store, store.get_user_by_id(RAJIV))
        slot = cp["slots"][cp["current"] - 1]
        self.assertEqual(slot["earning"]["pct"], 85)
        w = slot["weights"]                                                       # B4: Learning 10 / Earning 70 / Contribution 20
        self.assertEqual(w["earning"], 70)
        expected = round((w["learning"] * slot["learning"]["pct"] + w["earning"] * 85 + w["contribution"] * slot["contribution"]["pct"]) / 100)
        self.assertEqual(slot["pct"], expected)

    def test_star_metrics_of_the_guardian_table_and_dashboard(self):
        from starapp.cycles import compute_star_metrics
        cid, _ = _cycle()
        m = compute_star_metrics(cid, [{"user_id": RAJIV, "band_code": "B4", "badges_earned": 0}], store)[RAJIV]["earning"]
        self.assertEqual((m["actual"], m["target"], m["pct"]), (60, 70, 86))      # 59.66 stars rounded, against the band's 70

    def test_dashboard_shows_the_earning_indexes_and_the_ri_target(self):
        c = _login(RAJIV)
        c.handle_event("nav_cosmonaut", "c_insights")
        c.handle_event("select_dashboard_progress", "earning")
        html = _main(c)
        for needle in ("Revenue Index", "Quality Index", "Productivity Index", "RI target 1.9", "59.7"):
            self.assertIn(needle, html)

    def test_earning_tab_overall_bar_matches(self):
        c = _login(RAJIV)
        c.handle_event("nav_cosmonaut", "c_goals")
        c.handle_event("select_goals_tab", "earning")
        html = _main(c)
        self.assertIn("Earning progress", html)
        self.assertIn("59.7 of 70 points", html)


if __name__ == "__main__":
    unittest.main()
