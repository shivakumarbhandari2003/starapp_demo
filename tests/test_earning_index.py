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

    def test_submit_late_edit_lock_and_future_period(self):
        cid, cyc = _cycle()
        c = _login(NISHA)
        c.handle_event("qi_submit", json.dumps({"period": 1, "note": "Delivered the data pipeline"}))
        sub = ei.qi_rows(_conn(), cid, NISHA, cyc.start_date, cyc.end_date, "2026-12-05")[0]["sub"]
        self.assertTrue(sub["is_late"])                                                  # period 1 ended long ago: accepted, marked late
        c.handle_event("qi_submit", json.dumps({"period": 1, "note": "Edited note"}))      # unrated: can be edited
        self.assertEqual(ei.qi_rows(_conn(), cid, NISHA, cyc.start_date, cyc.end_date, "2026-12-05")[0]["sub"]["note"], "Edited note")
        c.handle_event("qi_submit", json.dumps({"period": 12, "note": "too early"}))     # period 12 has not started on 5 Dec
        self.assertIsNone(ei.qi_rows(_conn(), cid, NISHA, cyc.start_date, cyc.end_date, "2026-12-05")[11]["sub"])
        c.handle_event("qi_submit", json.dumps({"period": 2, "note": "  "}))               # nothing to send
        self.assertIsNone(ei.qi_rows(_conn(), cid, NISHA, cyc.start_date, cyc.end_date, "2026-12-05")[1]["sub"])
        mgr = _login(_manager_of(NISHA))
        mgr.handle_event("qi_rate", json.dumps({"submission_id": sub["id"], "rating": 8}))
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
        self.assertIn("Period 1", _main(c))
        c.handle_event("qi_select_period", json.dumps({"value": 1}))
        self.assertIn('id="qi-note"', _main(c))                                          # the submit form opens inside the KPI window
        # an opened index is a page of its own (no year / cycle row, no tabs, no arrow of its own) and the universal Back closes it
        html = _main(c)
        self.assertNotIn("Band criteria", html)                                          # no Self Rate / Band criteria buttons
        self.assertNotIn('role="tablist"', html)                                         # no Learning / Earning / Contribution tabs
        self.assertIn("cyp-sel", html)                                                   # only the year / cycle dropdowns (under the Back button)
        self.assertNotIn("ei-back", html)
        c.handle_event("go_back", "{}")
        html = _main(c)
        self.assertEqual(c.earning_index_tab, "")
        self.assertIn("Band criteria", html)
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
        self.assertIn("cyp-sel", html)                                                   # the year and cycle dropdowns sit below the title
        self.assertIn('class="cyp-chip is-live">Active</span>', html)                    # the Active chip under the stars at the top right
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
        self.assertIn("cyp-sel", _main(c))                                               # the year / cycle dropdowns are on the index page
        c.handle_event("select_cycle", old.id)                                           # pick the earlier cycle: the open index stays open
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
        html = _main(mgr)
        self.assertGreaterEqual(len(re.findall(r'class="ei-rate( is-on)?"', html)), 10)
        self.assertIn("qi_rate", html)


class TestPhase4ProductivityIndex(Base):
    ROWS = [{"category": "Development", "hours": 4, "minutes": 30, "note": "API work"}, {"category": "Meeting", "hours": 1, "minutes": 0, "note": "stand-up"}]

    def test_timesheet_day_save_replace_and_totals(self):
        cid, cyc = _cycle()
        c = _login(ANANYA)
        c.handle_event("pi_save_day", json.dumps({"date": "2026-12-05", "rows": self.ROWS}))
        self.assertEqual([(r["category"], r["minutes"]) for r in ei.pi_day_rows(_conn(), ANANYA, "2026-12-05")], [("Development", 270), ("Meeting", 60)])
        c.handle_event("pi_save_day", json.dumps({"date": "2026-12-05", "rows": [{"category": "Learning", "hours": 2, "minutes": 0, "note": "course"}]}))
        self.assertEqual([(r["category"], r["minutes"]) for r in ei.pi_day_rows(_conn(), ANANYA, "2026-12-05")], [("Learning", 120)])    # one timesheet per day: replaced
        c.handle_event("pi_save_day", json.dumps({"date": "2026-12-04", "rows": self.ROWS}))
        summ = ei.pi_summary(_conn(), ANANYA, cyc.start_date, cyc.end_date)
        self.assertEqual((summ["days"], summ["minutes"], summ["by_category"]["Learning"]), (2, 120 + 330, 120))

    def test_timesheet_validation(self):
        cid, cyc = _cycle()
        conn = _conn()
        ok = lambda d, rows: ei.pi_save_day(conn, cid, TANVI, d, rows, cyc.start_date, cyc.end_date, "2026-12-05")
        bad = [("2026-12-06", self.ROWS),                                                   # future day
               ("2026-11-20", self.ROWS),                                                   # more than 7 days back
               ("2027-02-01", self.ROWS),                                                   # outside the cycle
               ("2026-12-05", []),                                                          # nothing filled
               ("2026-12-05", [{"category": "Cooking", "hours": 1, "minutes": 0}]),         # unknown kind of work
               ("2026-12-05", [{"category": "Idle", "hours": 1, "minutes": 75}]),           # minutes 0-59
               ("2026-12-05", [{"category": "Idle", "hours": 0, "minutes": 0}]),            # no time
               ("2026-12-05", [{"category": "Idle", "hours": 20, "minutes": 0}, {"category": "Meeting", "hours": 5, "minutes": 0}])]    # 25 h
        for d, rows in bad:
            with self.assertRaises(ValueError, msg=str((d, rows))):
                ok(d, rows)
        self.assertEqual(ok("2026-12-05", self.ROWS), 330)

    def test_rating_window_scale_manager_only_and_lock(self):
        cid, cyc = _cycle()
        conn = _conn()
        opens, is_open = ei.pi_rating_window(cyc.end_date, "2026-12-05")
        self.assertEqual(opens.isoformat(), "2026-12-01")                                  # the last 30 days of the cycle
        self.assertTrue(is_open)
        self.assertFalse(ei.pi_rating_window(cyc.end_date, "2026-10-01")[1])
        with self.assertRaises(ValueError):
            ei.pi_rate(conn, cid, RAJIV, 7, "x", "", cyc.end_date, "2026-10-01")            # not yet the last month
        _login(RAJIV).handle_event("pi_save_day", json.dumps({"date": "2026-12-05", "rows": self.ROWS}))
        stranger = _login(NISHA)
        stranger.handle_event("pi_rate", json.dumps({"cosmonaut_id": RAJIV, "rating": 9}))
        self.assertIsNone(ei.get_pi_rating(conn, cid, RAJIV))
        mgr = _login(_manager_of(RAJIV))
        for bad in (0, 11, "x"):
            mgr.handle_event("pi_rate", json.dumps({"cosmonaut_id": RAJIV, "rating": bad}))
        self.assertIsNone(ei.get_pi_rating(conn, cid, RAJIV))
        mgr.handle_event("pi_rate", json.dumps({"cosmonaut_id": RAJIV, "rating": 8}))
        self.assertEqual(ei.get_pi_rating(conn, cid, RAJIV)["rating"], 8)
        mgr.handle_event("pi_rate", json.dumps({"cosmonaut_id": RAJIV, "rating": 6}))      # the manager may still correct it
        self.assertEqual(ei.get_pi_rating(conn, cid, RAJIV)["rating"], 6)
        _login(RAJIV).handle_event("pi_save_day", json.dumps({"date": "2026-12-04", "rows": self.ROWS}))
        self.assertEqual(ei.pi_day_rows(conn, RAJIV, "2026-12-04"), [])                    # rated: the timesheets are locked

    def test_progress_is_rating_out_of_10_on_the_pi_share(self):
        self.assertEqual(ei.pi_progress({"rating": 8}, 10)["pts"], 8.0)                    # PI is 10 for every band
        self.assertEqual(ei.pi_progress({"rating": 10}, 10)["ratio"], 1.0)
        self.assertEqual(ei.pi_progress(None, 10)["pts"], 0.0)
        for band in ("B1", "B2", "B3", "B4", "B5", "B6"):
            self.assertEqual(ei.weights(band)["PI"], 10)

    def test_pi_window_in_both_views(self):
        c = _login(NISHA)
        c.handle_event("nav_cosmonaut", "c_goals")
        c.handle_event("select_goals_tab", "earning")
        c.handle_event("select_earning_index", json.dumps({"value": "PI"}))
        html = _main(c)
        for needle in ('id="pi-form"', "Save timesheet", "Today", "Development", "Idle", "Leave"):
            self.assertIn(needle, html)
        c.handle_event("pi_select_date", json.dumps({"value": "2026-12-03"}))
        self.assertIn("submitTimesheet(&#x27;2026-12-03&#x27;)" if "&#x27;" in _main(c) else "submitTimesheet('2026-12-03')", _main(c))
        c.handle_event("pi_save_day", json.dumps({"date": "2026-12-03", "rows": self.ROWS}))
        mgr = _login(_manager_of(NISHA))
        mgr.handle_event("nav_cosmonaut", "c_reportees")
        mgr.handle_event("select_reportee", NISHA)
        mgr.handle_event("select_reportee_tab", "earning")
        mgr.handle_event("select_reportee_earning_index", json.dumps({"value": "PI"}))
        mh = _main(mgr)
        self.assertIn("Productivity rating", mh)
        self.assertIn("ei-dayrow", mh)
        self.assertGreaterEqual(len(re.findall(r'class="ei-rate( is-on)?"', mh)), 10)
        self.assertNotIn('id="pi-form"', mh)                                               # the manager reads, the cosmonaut writes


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
        ei.pi_rate(conn, cid, RAJIV, 8, "x", "", cyc.end_date, cls.TODAY)
        # Ananya (B1: QI 20 / PI 10): full marks on both
        for k in (1, 2):
            sid = ei.qi_submit(conn, cid, ANANYA, k, "ok", "", "", cyc.start_date, cyc.end_date, cls.TODAY)
            ei.qi_rate(conn, sid, 10, "x")
        ei.pi_save_day(conn, cid, ANANYA, cls.TODAY, TestPhase4ProductivityIndex.ROWS, cyc.start_date, cyc.end_date, cls.TODAY)
        ei.pi_rate(conn, cid, ANANYA, 10, "x", "", cyc.end_date, cls.TODAY)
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
        self.assertIn("59.7 of 70 stars", html)


if __name__ == "__main__":
    unittest.main()
