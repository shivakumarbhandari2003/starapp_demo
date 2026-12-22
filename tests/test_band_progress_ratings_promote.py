"""StarApp 2.0, phases 3-6 (owner's plan, memory/PLAN_V2_CYCLE_BAND_PROGRESS.md):
* the band criteria beside Set Goals;
* cycle ratings: three numbers 1-5, self + reporting manager, only inside the cycle's window, locked, the other side hidden until the window ends;
* the global band progress (Learning badges, per Power, carried across cycles, derived from the old data too);
* the Guardian-only Promote (immediate with no running cycle, otherwise pending until the next cycle), and the frozen per-cycle result.
"Today" is pinned by tests/run_tests.py (STARAPP_FAKE_TODAY=2026-12-05); tests that need another day patch it."""
import json
import os
import re
import unittest
from unittest import mock

from starapp import band_criteria
from starapp.app import StarAppController
from starapp.band_progress import (_progress_of, apply_pending_moves, band_progress_for, compute_band_progress, freeze_cycle_results, promote_cosmonaut)
from starapp.cycles import finalize_and_close_cycle, update_cycle_dates
from starapp.ratings import manager_of, parse_values, rating_context, submit_rating
from starapp.storage import store

GUARDIAN = "guardian_1"
COSMO = "m_b1_1"
B6 = "m_b6_1"
WINDOW_START, WINDOW_END = "2026-12-20", "2026-12-26"          # the seeded running cycle ends 2026-12-31
BEFORE, DURING, AFTER = "2026-12-05", "2026-12-22", "2026-12-28"


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _view(c, view, **_):
    c.handle_event("nav_guardian" if view.startswith("g_") else "nav_cosmonaut", view)
    c.render()
    return _whole(c)


def _whole(c):
    """The page body plus the top strip: Self Rate / Band criteria sit in the strip, on the title's line."""
    return c.last_rendered_regions["topbarHtml"] + c.last_rendered_regions["mainContentHtml"]


def _dashboard_strip(c):
    """The year / cycle dropdowns sit on the Dashboard's scope-switch line (and nowhere else)."""
    c.handle_event("nav_cosmonaut", "c_insights")
    c.render()
    return c.last_rendered_regions["mainContentHtml"]


def _modal(c):
    c.render()
    return c.last_rendered_regions["modalHtml"]


def _day(day):
    return mock.patch.dict(os.environ, {"STARAPP_FAKE_TODAY": day})


class Base(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.cid = store.get_active_cycle_id()
        ok, msg, _ = update_cycle_dates(store, self.cid, "2026-12-31", WINDOW_START, today_iso=BEFORE)
        self.assertTrue(ok, msg)
        self.g = _login(GUARDIAN)

    def tearDown(self):
        store.reset_to_seed()

    def close_everything(self):
        for c in store.get_all_cycles():
            if c.status in ("active", "evaluating"):
                self.assertTrue(finalize_and_close_cycle(c.id, store)[0])


# ====================================================================================================================== phase 3: criteria
class TestCriteriaData(unittest.TestCase):
    def test_every_band_adds_up(self):
        store.reset_to_seed()
        w = store.get_kra_weightages()
        for band in ("B1", "B2", "B3", "B4", "B5", "B6"):
            n_e, n_c = len(band_criteria.EARNING_KPIS[band]), len(band_criteria.CONTRIBUTION_KPIS[band])
            self.assertAlmostEqual(band_criteria.kpi_share(w[band]["earning"], n_e) * n_e, w[band]["earning"], places=1, msg=band)
            self.assertAlmostEqual(band_criteria.kpi_share(w[band]["contribution"], n_c) * n_c, w[band]["contribution"], places=1, msg=band)
            self.assertEqual(len(band_criteria.BADGE_SLOTS[band]), band_criteria.total_min_badges(band), band)
            for power in band_criteria.POWERS:
                self.assertEqual(sum(1 for _c, p, _n in band_criteria.BADGE_SLOTS[band] if p == power), band_criteria.min_badges(band)[power], (band, power))
        self.assertEqual(band_criteria.kpi_share(30, 5), 6.0)          # B1 Earning: 5 KPIs x 6.00 %
        self.assertEqual(band_criteria.kpi_share(70, 4), 17.5)         # B4 Earning: 4 KPIs x 17.50 %


class TestCriteriaBesideGoals(Base):
    def test_the_criteria_close_when_the_page_changes_or_an_index_opens(self):
        c = _login(COSMO)
        _view(c, "c_goals")
        c.handle_event("toggle_goals_criteria", "{}")
        c.render()
        self.assertTrue(c.goals_criteria_open)
        _view(c, "c_insights")                                                     # another page: closed
        self.assertFalse(c.goals_criteria_open)
        _view(c, "c_goals")
        self.assertFalse(c.goals_criteria_open)                                    # and still closed when we come back
        c.handle_event("toggle_goals_criteria", "{}")
        c.handle_event("select_goals_tab", "earning")
        c.render()
        self.assertTrue(c.goals_criteria_open)                                     # switching Learning / Earning / Contribution keeps it open
        c.handle_event("select_earning_index", json.dumps({"value": "QI"}))
        c.render()
        self.assertFalse(c.goals_criteria_open)                                    # inside an index it is closed

    def test_closed_by_default_and_the_toggle_opens_and_closes_it(self):
        c = _login(COSMO)
        h = _view(c, "c_goals")
        self.assertIn("Band criteria", h)
        self.assertNotIn('class="bc-panel"', h)
        c.handle_event("toggle_goals_criteria", "{}")
        c.render()
        h = _whole(c)
        self.assertIn('class="bc-panel"', h)
        self.assertIn('aria-pressed="true"', h)
        self.assertIn("gl-split is-split", h)
        self.assertIn("B1 &middot; Trainee", h)
        c.handle_event("toggle_goals_criteria", "{}")
        c.render()
        self.assertNotIn('class="bc-panel"', _whole(c))

    def test_the_panel_follows_the_section_the_person_is_on(self):
        c = _login(COSMO)
        c.handle_event("nav_cosmonaut", "c_goals")                                  # the Band criteria button lives on this page
        c.handle_event("toggle_goals_criteria", "{}")
        h = _view(c, "c_goals")
        self.assertIn("12 badges", h)                                   # B1: 5 Tech + 5 Domain + 2 Leadership
        self.assertIn("Minimum badges: Tech 5, Domain 5, Leadership 2 (12 total)", h)   # the PDF's sentence
        self.assertIn("6 of the 12 badges", h)                          # this cycle's half of the year's badges
        self.assertIn("Data &amp; Machine Foundations", h)
        self.assertIn("75%+", h)
        c.handle_event("select_goals_tab", "earning")
        c.render()
        h = _whole(c)
        self.assertIn("Project tasks within timelines", h)
        self.assertIn("Utilization %", h)
        self.assertIn("6%", h)                                          # each of the 5 B1 Earning KPIs
        c.handle_event("select_goals_tab", "contribution")
        c.render()
        h = _whole(c)
        self.assertIn("Participate in knowledge-sharing sessions", h)
        self.assertIn("1.25%", h)

    def test_the_role_order_comes_from_the_persons_track(self):
        b2 = next(u for u in store.get_all_cosmonauts() if u.band == "B2" and getattr(u, "learning_track", "") == "Solutions Designer")
        c = _login(b2.id)
        c.handle_event("nav_cosmonaut", "c_goals")                                  # the Band criteria button lives on this page
        c.handle_event("toggle_goals_criteria", "{}")
        h = _view(c, "c_goals")
        self.assertIn("Suggested order for a Solutions Designer", h)
        self.assertLess(h.index("Business &amp; Growth Context"), h.index("Process &amp; Performance"))
        self.assertIn("still required", h)                              # the order never removes a mandatory badge

    def test_b6_has_no_learning_requirement(self):
        c = _login(B6)
        c.handle_event("nav_cosmonaut", "c_goals")                                  # the Band criteria button lives on this page
        c.handle_event("toggle_goals_criteria", "{}")
        h = _view(c, "c_goals")
        self.assertIn("no Learning weightage at B6", h)
        self.assertNotIn("bc-slot", h)                                  # no mandatory badges are listed


# ====================================================================================================================== phase 4: ratings
class TestRatingRules(Base):
    def rate(self, who, subject, day, **vals):
        c = _login(who)
        with _day(day):
            c.handle_event("submit_cycle_rating", json.dumps({"user_id": subject, **vals}))
        return c

    def test_values_are_three_whole_numbers_from_1_to_5(self):
        for bad in ({}, {"learning": 4, "earning": 4}, {"learning": 0, "earning": 3, "contribution": 3}, {"learning": 6, "earning": 3, "contribution": 3},
                    {"learning": "x", "earning": 3, "contribution": 3}, {"learning": 3.5, "earning": 3, "contribution": 3}, {"learning": "", "earning": 3, "contribution": 3}):
            self.assertIsNone(parse_values(bad)[0], bad)
        self.assertEqual(parse_values({"learning": "5", "earning": 1, "contribution": 3})[0], {"learning": 5, "earning": 1, "contribution": 3})

    def test_only_inside_the_window(self):
        for day in (BEFORE, AFTER):
            c = self.rate(COSMO, COSMO, day, learning=4, earning=3, contribution=5)
            self.assertEqual(c.flash_type, "error", day)
            self.assertEqual(store.get_cycle_ratings(self.cid, COSMO), [], day)
        c = self.rate(COSMO, COSMO, DURING, learning=4, earning=3, contribution=5)
        self.assertEqual(c.flash_type, "success")
        row = store.get_cycle_rating(self.cid, COSMO, "self")
        self.assertEqual((row["learning"], row["earning"], row["contribution"], row["rater_id"]), (4, 3, 5, COSMO))
        for day in (WINDOW_START, WINDOW_END):                        # the first and the last day both count
            store.db.conn.execute("DELETE FROM cycle_ratings")
            store.db.conn.commit()
            self.assertEqual(self.rate(COSMO, COSMO, day, learning=1, earning=1, contribution=1).flash_type, "success", day)

    def test_locked_after_it_is_sent(self):
        self.rate(COSMO, COSMO, DURING, learning=4, earning=3, contribution=5)
        c = self.rate(COSMO, COSMO, DURING, learning=1, earning=1, contribution=1)
        self.assertEqual(c.flash_type, "error")
        self.assertIn("locked", c.last_flash_message)
        self.assertEqual(store.get_cycle_rating(self.cid, COSMO, "self")["learning"], 4)
        self.assertEqual(len(store.get_cycle_ratings(self.cid, COSMO)), 1)

    def test_nobody_rates_for_somebody_else(self):
        other = next(u.id for u in store.get_all_cosmonauts() if u.id not in (COSMO, manager_of(store, COSMO)) and u.band == "B1")
        self.assertEqual(self.rate(other, COSMO, DURING, learning=2, earning=2, contribution=2).flash_type, "error")
        self.assertEqual(self.rate(GUARDIAN, COSMO, DURING, learning=2, earning=2, contribution=2).flash_type, "error")
        self.assertEqual(store.get_cycle_ratings(self.cid, COSMO), [])

    def test_the_reporting_manager_rates_their_report(self):
        mgr = manager_of(store, COSMO)
        self.assertTrue(mgr)
        c = self.rate(mgr, COSMO, DURING, learning=5, earning=4, contribution=3)
        self.assertEqual(c.flash_type, "success")
        row = store.get_cycle_rating(self.cid, COSMO, "manager")
        self.assertEqual((row["learning"], row["rater_id"]), (5, mgr))
        self.assertIsNone(store.get_cycle_rating(self.cid, COSMO, "self"))     # it is not the person's own rating

    def test_people_with_nobody_above_them_have_the_self_rating_only(self):
        self.assertEqual(manager_of(store, B6), "")
        self.assertEqual(self.rate(B6, B6, DURING, learning=5, earning=5, contribution=5).flash_type, "success")
        ctx = rating_context(store, store.get_cycle(self.cid), GUARDIAN, B6, DURING)
        self.assertEqual(ctx["role"], "")

    def test_the_other_side_is_hidden_until_the_window_ends(self):
        mgr = manager_of(store, COSMO)
        self.rate(COSMO, COSMO, DURING, learning=4, earning=3, contribution=5)
        self.rate(mgr, COSMO, DURING, learning=2, earning=2, contribution=2)
        cyc = store.get_cycle(self.cid)
        mine = rating_context(store, cyc, COSMO, COSMO, DURING)
        self.assertEqual(mine["mine"]["learning"], 4)
        self.assertIsNone(mine["other"])                                         # the manager's rating is not shown yet
        self.assertIsNone(rating_context(store, cyc, mgr, COSMO, DURING)["other"])
        after = rating_context(store, cyc, COSMO, COSMO, AFTER)
        self.assertEqual(after["other"]["learning"], 2)
        self.assertEqual(rating_context(store, cyc, mgr, COSMO, AFTER)["other"]["learning"], 4)

    def test_nothing_can_be_rated_in_a_closed_cycle(self):
        self.close_everything()
        ctx = rating_context(store, store.get_cycle(self.cid), COSMO, COSMO, DURING)
        self.assertFalse(ctx["can_submit"])
        self.assertEqual(ctx["state"], "closed")
        self.assertFalse(submit_rating(store, store.get_cycle(self.cid), COSMO, COSMO, {"learning": 3, "earning": 3, "contribution": 3}, DURING)[0])

    def test_a_cycle_without_a_window_cannot_be_rated(self):
        store.db.conn.execute("UPDATE performance_cycles SET rating_start = '', rating_end = '' WHERE id = ?", (self.cid,))
        store.db.conn.commit()
        store.cycles.pop(self.cid, None)
        ctx = rating_context(store, store.get_cycle(self.cid), COSMO, COSMO, DURING)
        self.assertFalse(ctx["can_submit"])


class TestRatingScreens(Base):
    def test_the_rating_button_follows_the_window(self):
        c = _login(COSMO)
        with _day(BEFORE):
            h = _view(c, "c_goals")
            self.assertIn("bc-rate-btn", h)
            self.assertIn("disabled", h[h.index("bc-rate-btn"):h.index("bc-rate-btn") + 200])
            self.assertIn("opens on 20 Dec 2026", h)
        with _day(DURING):
            h = _view(c, "c_goals")
            self.assertIn("open_rating_modal", h)
            self.assertIn("Self Rate", h)
            self.assertNotIn("disabled", h[h.index("bc-rate-btn") - 40:h.index("Self Rate")])
        with _day(AFTER):
            h = _view(c, "c_goals")
            self.assertNotIn("Rate this cycle", h)                      # nothing new can be sent any more
            self.assertIn("View ratings", h)
            self.assertIn("The rating window has ended", h)

    def test_the_dialog_has_three_scales_and_the_cycle_data(self):
        c = _login(COSMO)
        with _day(DURING):
            c.handle_event("open_rating_modal", json.dumps({"user_id": COSMO}))
            m = _modal(c)
        self.assertEqual(c.active_modal, "cycle_rating")
        for k in ("learning", "earning", "contribution"):
            self.assertEqual(m.count(f'name="{k}"'), 5, k)
        self.assertIn("What the cycle shows", m)
        self.assertIn("badge", m)
        self.assertIn("Send rating", m)
        self.assertIn("locked", m)

    def test_sending_through_the_dialog_saves_and_closes_it(self):
        c = _login(COSMO)
        with _day(DURING):
            c.handle_event("open_rating_modal", json.dumps({"user_id": COSMO}))
            c.handle_event("submit_cycle_rating", json.dumps({"user_id": COSMO, "learning": "5", "earning": "4", "contribution": "3"}))
        self.assertIsNone(c.active_modal)
        self.assertEqual(c.flash_type, "success")
        with _day(DURING):
            h = _view(c, "c_goals")
        self.assertIn("Submitted and locked", h)
        self.assertEqual(len(store.get_cycle_ratings(self.cid, COSMO)), 1)

    def test_a_failed_send_keeps_the_dialog_open(self):
        c = _login(COSMO)
        with _day(DURING):
            c.handle_event("open_rating_modal", json.dumps({"user_id": COSMO}))
            c.handle_event("submit_cycle_rating", json.dumps({"user_id": COSMO, "learning": "5", "earning": "", "contribution": "3"}))
        self.assertEqual(c.flash_type, "error")
        self.assertEqual(c.active_modal, "cycle_rating")

    def test_the_manager_rates_from_direct_reports(self):
        mgr = manager_of(store, COSMO)
        m = _login(mgr)
        m.handle_event("select_reportee", COSMO)
        with _day(DURING):
            h = _view(m, "c_reportees")
            self.assertIn("Rate Aarav Sharma", h)
            m.handle_event("open_rating_modal", json.dumps({"user_id": COSMO}))
            self.assertEqual(m.active_modal, "cycle_rating")
            m.handle_event("submit_cycle_rating", json.dumps({"user_id": COSMO, "learning": 4, "earning": 4, "contribution": 4}))
        self.assertEqual(m.flash_type, "success")
        self.assertIsNotNone(store.get_cycle_rating(self.cid, COSMO, "manager"))

    def test_someone_else_cannot_even_open_the_dialog(self):
        other = next(u.id for u in store.get_all_cosmonauts() if u.id not in (COSMO, manager_of(store, COSMO)) and u.band == "B1")
        c = _login(other)
        with _day(DURING):
            c.handle_event("open_rating_modal", json.dumps({"user_id": COSMO}))
        self.assertNotEqual(c.active_modal, "cycle_rating")

    def test_guardian_sees_every_rating_at_all_times_the_other_side_only_after_the_window(self):
        c = _login(COSMO)
        with _day(DURING):
            c.handle_event("submit_cycle_rating", json.dumps({"user_id": COSMO, "learning": 4, "earning": 3, "contribution": 5}))
            h = _view(self.g, "g_cycles")
            self.assertIn("Self ratings", h)
            self.assertIn("cyc-stat", h)
            self.g.handle_event("view_cycle_candidate_detail", json.dumps({"cycle_id": self.cid, "user_id": COSMO}))
            m = _modal(self.g)
            self.assertIn("Self rating", m)                                                  # the Guardian sees the numbers at once, during the window
            self.assertIn("<b>5</b>", m)
            self.assertNotIn("shown when the window ends", m)
            self.assertIn("Not given yet", m)                                                # (the manager has not rated)
            mgr = _login(manager_of(store, COSMO))                                           # the manager does NOT see the self rating yet
            mgr.handle_event("open_rating_modal", json.dumps({"user_id": COSMO}))
            self.assertNotIn("<b>5</b>", _modal(mgr))                                        # (the rating form shows no number of the other side)
        with _day(AFTER):
            self.g.handle_event("view_cycle_candidate_detail", json.dumps({"cycle_id": self.cid, "user_id": COSMO}))
            m = _modal(self.g)
            self.assertIn("Self rating", m)
            self.assertIn("<b>5</b>", m)


# ====================================================================================================================== phase 5: progress
class TestProgressMath(unittest.TestCase):
    def test_counted_per_power_up_to_the_minimum(self):
        p = _progress_of("B2", {"Tech": 5, "Domain": 2, "Leadership": 0})
        self.assertEqual((p["earned"]["Tech"], p["earned"]["Domain"], p["earned"]["Leadership"]), (4, 2, 0))     # an 5th Tech badge adds nothing
        self.assertEqual((p["earned_total"], p["need_total"], p["pct"], p["stars"], p["stars_need"]), (6, 10, 60, 60, 100))
        self.assertEqual((p["status"], p["next_band"]), ("in_progress", "B3"))
        self.assertEqual(_progress_of("B2", {"Tech": 4, "Domain": 4, "Leadership": 2})["status"], "ready")
        self.assertEqual(_progress_of("B5", {"Tech": 2, "Domain": 2, "Leadership": 1})["pct"], 100)

    def test_top_band_and_off_ladder(self):
        self.assertEqual(_progress_of("B6", {"Tech": 9})["status"], "top")
        self.assertEqual(_progress_of("CEO", {})["status"], "none")
        self.assertEqual(_progress_of("B1", {})["pct"], 0)


class TestProgressFromTheData(Base):
    def earned_user(self):
        counts = store.db.conn.execute(
            "SELECT m.cosmonaut_id AS uid, COUNT(DISTINCT m.badge_id) n FROM assessment_marksheets m WHERE m.assessor_role = 'guardian' "
            "AND LOWER(m.decision) IN ('approve', 'approved') GROUP BY m.cosmonaut_id ORDER BY n DESC").fetchall()
        self.assertTrue(counts, "the seed has earned badges")
        return store.get_user_by_id(counts[0]["uid"])

    def test_old_data_counts_and_the_bulk_query_equals_the_single_one(self):
        users = store.get_all_cosmonauts()
        bulk = compute_band_progress(store, users)
        self.assertGreater(sum(p["earned_total"] for p in bulk.values()), 0)         # the seed's history already fills bars
        for u in users[:8]:
            self.assertEqual(bulk[u.id], band_progress_for(store, u))

    def test_a_badge_of_another_band_never_counts(self):
        u = self.earned_user()
        before = band_progress_for(store, u)
        self.assertGreater(before["earned_total"], 0)
        store.save_user_band_update(u.id, band_criteria.next_band(u.band) or u.band)
        after = band_progress_for(store, store.get_user_by_id(u.id))
        if band_criteria.next_band(u.band):
            self.assertEqual(after["earned_total"], 0)                                # the new band starts at zero

    def test_business_counts_as_domain(self):
        u = self.earned_user()
        row = store.db.conn.execute(
            "SELECT m.badge_id FROM assessment_marksheets m JOIN badges b ON b.id = m.badge_id WHERE m.cosmonaut_id = ? AND m.assessor_role = 'guardian' "
            "AND LOWER(m.decision) IN ('approve','approved') AND b.target_band = ? LIMIT 1", (u.id, u.band)).fetchone()
        store.db.conn.execute("UPDATE badge_powers SET power_name = 'Business' WHERE badge_id = ?", (row["badge_id"],))
        store.db.conn.commit()
        self.assertGreaterEqual(band_progress_for(store, u)["raw"]["Domain"], 1)

    def test_no_progress_card_on_the_landing_page_or_the_dashboard(self):
        c = _login(self.earned_user().id)
        for view in ("c_submission", "c_insights"):
            h = _view(c, view)
            self.assertNotIn("Progress by cycle", h)                                  # the cycle cards and the "Bx to By" bar are gone
            self.assertNotIn("bc-progress", h)
            self.assertNotIn("Previous cycle badges", h)

    def test_the_guardian_has_no_progress_card_and_b6_is_the_top_band(self):
        h = _view(_login(B6), "c_submission")
        self.assertNotIn("Progress by cycle", h)

    def test_only_the_guardian_can_promote(self):
        for action in ("open_promote_confirm", "promote_cosmonaut", "cancel_promotion"):
            c = _login(COSMO)
            c.handle_event(action, json.dumps({"user_id": COSMO}))
            self.assertEqual(store.get_user_by_id(COSMO).band, "B1", action)
            self.assertNotEqual(c.active_modal, "promote_confirm")
        self.assertEqual(store.get_band_moves(COSMO), [])

    def test_with_no_cycle_running_the_band_changes_now_and_progress_restarts(self):
        self.close_everything()
        before = band_progress_for(store, store.get_user_by_id(COSMO))
        self.g.handle_event("promote_cosmonaut", json.dumps({"user_id": COSMO}))
        self.assertEqual(self.g.flash_type, "success")
        u = store.get_user_by_id(COSMO)
        self.assertEqual(u.band, "B2")
        mv = store.get_band_moves(COSMO)
        self.assertEqual([(m["from_band"], m["to_band"], m["status"], m["decided_by"]) for m in mv], [("B1", "B2", "applied", GUARDIAN)])
        self.assertEqual(band_progress_for(store, u)["earned_total"], 0)
        self.assertEqual(band_progress_for(store, u)["band"], "B2")
        told = store.db.conn.execute("SELECT COUNT(*) FROM notifications WHERE recipient_id = ? AND title LIKE 'Promoted to B2%'", (COSMO,)).fetchone()[0]
        self.assertEqual(told, 1)                                       # the person is told
        self.assertEqual(before["band"], "B1")

    def test_the_button_has_no_gate_a_person_with_no_badges_can_be_promoted(self):
        self.close_everything()
        poor = next(u for u in store.get_all_cosmonauts() if u.band == "B1" and band_progress_for(store, u)["earned_total"] == 0)
        ok, msg, status = promote_cosmonaut(store, poor.id, GUARDIAN)
        self.assertTrue(ok, msg)
        self.assertEqual(status, "applied")

    def test_with_a_cycle_running_it_waits_for_the_next_cycle(self):
        ok, msg, status = promote_cosmonaut(store, COSMO, GUARDIAN)
        self.assertTrue(ok, msg)
        self.assertEqual(status, "pending")
        self.assertEqual(store.get_user_by_id(COSMO).band, "B1")                      # a band never changes under a running cycle
        self.assertEqual([m["status"] for m in store.get_band_moves(COSMO)], ["pending"])
        again = promote_cosmonaut(store, COSMO, GUARDIAN)
        self.assertFalse(again[0])                                                    # one waiting promotion at a time
        c = _login(COSMO)
        self.assertTrue(any("next cycle starts" in n.message for n in store.get_notifications(COSMO)))        # the person is told by notification
        # the next cycle starts: the waiting promotion comes into force and the person is enrolled in the new band
        self.g.handle_event("save_cycle", json.dumps({"name": "Next", "code": "NXT-27", "start_date": "2027-01-01", "end_date": "2027-06-30", "rating_start": "2027-06-23"}))
        nxt = next(c for c in store.get_all_cycles() if c.code == "NXT-27")
        self.g.handle_event("activate_cycle", json.dumps({"cycle_id": nxt.id, "confirmed": True}))
        self.assertEqual(store.get_user_by_id(COSMO).band, "B2")
        self.assertEqual([m["status"] for m in store.get_band_moves(COSMO)], ["applied"])
        enr = {e.user_id: e for e in store.get_cycle_enrollments(nxt.id)}
        self.assertEqual(enr[COSMO].band_code, "B2")
        old = {e.user_id: e for e in store.get_cycle_enrollments(self.cid)}
        self.assertEqual(old[COSMO].band_code, "B1")                                  # the past cycle keeps the band it was in

    def test_a_waiting_promotion_can_be_cancelled(self):
        promote_cosmonaut(store, COSMO, GUARDIAN)
        self.g.handle_event("cancel_promotion", json.dumps({"user_id": COSMO}))
        self.assertEqual(self.g.flash_type, "success")
        self.assertEqual([m["status"] for m in store.get_band_moves(COSMO)], ["cancelled"])
        self.assertEqual(apply_pending_moves(store), 0)
        self.assertEqual(store.get_user_by_id(COSMO).band, "B1")

    def test_there_is_no_promotion_from_the_top_band_or_for_the_guardian(self):
        for uid in (B6, GUARDIAN, "admin", "nobody"):
            ok, msg, _ = promote_cosmonaut(store, uid, GUARDIAN)
            self.assertFalse(ok, uid)
        self.assertEqual(store.get_band_moves(), [])

    def test_the_appraisals_old_recommendation_no_longer_moves_anybody(self):
        self.close_everything()
        bands = {u.id: u.band for u in store.get_all_cosmonauts()}
        self.g.handle_event("create_six_month_cycle", json.dumps({"name": "Plain", "code": "PL-27", "start_date": "2027-01-01", "end_date": "2027-06-30"}))
        self.assertEqual({u.id: u.band for u in store.get_all_cosmonauts()}, bands)

    def test_the_cycles_page_shows_promote_on_the_latest_cycle_only(self):
        h = _view(self.g, "g_cycles")
        self.assertIn("has-promote", h)
        self.assertIn("Band progress", h)
        self.assertIn("open_promote_confirm", h)
        self.assertNotIn(f"open_promote_confirm', JSON.stringify({{user_id:'{B6}'}})", h)        # B6: no next band, no button
        old = next(c for c in store.get_all_cycles() if c.id != self.cid and c.status == "closed")
        self.g.handle_event("select_cycle", old.id)
        self.g.render()
        self.assertNotIn("open_promote_confirm", _whole(self.g))

    def test_the_dialog_warns_when_badges_are_missing_but_lets_the_guardian_decide(self):
        self.g.handle_event("open_promote_confirm", json.dumps({"user_id": COSMO}))
        self.assertEqual(self.g.active_modal, "promote_confirm")
        m = _modal(self.g)
        self.assertIn("mandatory badges are not complete", m)
        self.assertIn("Promote to B2", m)
        self.assertIn("when the next cycle starts", m)
        self.close_everything()
        self.g.handle_event("open_promote_confirm", json.dumps({"user_id": COSMO}))
        self.assertIn("the band changes now", _modal(self.g))


class TestFrozenCycleResult(Base):
    def test_closing_a_cycle_freezes_every_persons_result_once(self):
        with _day(DURING):
            _login(COSMO).handle_event("submit_cycle_rating", json.dumps({"user_id": COSMO, "learning": 4, "earning": 3, "contribution": 5}))
        self.assertTrue(finalize_and_close_cycle(self.cid, store)[0])
        rows = {r["user_id"]: r for r in store.get_cycle_results(self.cid)}
        self.assertGreaterEqual(len(rows), 30)
        r = rows[COSMO]
        w = store.get_kra_weightages()["B1"]
        self.assertEqual((r["band"], r["learning_pct"], r["earning_pct"], r["contribution_pct"]), ("B1", w["learning"], w["earning"], w["contribution"]))
        self.assertEqual(json.loads(r["details_json"])["ratings"]["self"], {"learning": 4, "earning": 3, "contribution": 5})
        self.assertEqual(r["progress_need"], band_criteria.total_min_badges("B1"))
        # frozen: a second freeze (or a later change) never rewrites a row
        store.db.conn.execute("UPDATE cycle_results SET learning_stars = 777 WHERE cycle_id = ? AND user_id = ?", (self.cid, COSMO))
        store.db.conn.commit()
        self.assertEqual(freeze_cycle_results(store, self.cid), 0)
        self.assertEqual(store.get_cycle_result(self.cid, COSMO)["learning_stars"], 777)


def _start_next(g, name="Cycle 9", code="C9-2027"):
    g.handle_event("save_cycle", json.dumps({"name": name, "code": code, "start_date": "2027-01-01", "end_date": "2027-06-30", "rating_start": "2027-06-23"}))
    nxt = next(c for c in store.get_all_cycles() if c.code == code)
    g.handle_event("activate_cycle", json.dumps({"cycle_id": nxt.id, "confirmed": True}))
    return nxt


class TestSetGoalsLayout(Base):
    """Set Goals: cycle dropdown, Self Rate + Band criteria as pills in the tab row, the criteria in a 60 / 40 side column."""

    def test_self_rate_and_band_criteria_sit_in_the_tab_row_with_no_helper_text(self):
        c = _login(COSMO)
        with _day(DURING):
            h = _view(c, "c_goals")
        head = c.last_rendered_regions["topbarHtml"]
        for needle in ("Self Rate", "Band criteria"):
            self.assertIn(needle, head, needle)
        self.assertNotIn("cyp-sel", head)
        self.assertLess(head.index("Self Rate"), head.index("Band criteria"))
        self.assertEqual(head.count('class="gl-tab gl-act'), 2)
        tabs = h[h.index('<div class="gl-tabs is-seg"'):h.index('class="gl-split')]
        for needle in ("Learning Goals", "Earning Goals", "Contribution Goals"):
            self.assertIn(needle, tabs, needle)
        self.assertIn("ei-total-val", h[h.index('class="gl-panel-head"'):])         # the bold points total sits in the panel header
        for gone in ("Window open", "1 to 5 for Learning, Earning, Contribution</span>", "bc-rate-note", "Rate this cycle</span>"):
            self.assertNotIn(gone, h, gone)

    def test_self_rate_follows_the_window_without_extra_text(self):
        c = _login(COSMO)
        for day, enabled in ((BEFORE, False), (DURING, True), (AFTER, True)):
            with _day(day):
                h = _view(c, "c_goals")
            btn = h[h.index("bc-rate-btn") - 40:h.index("Self Rate")]
            self.assertEqual("disabled" in btn, not enabled, day)

    def test_the_criteria_open_in_a_side_column_and_close_again(self):
        c = _login(COSMO)
        h = _view(c, "c_goals")
        self.assertNotIn("is-split", h)
        self.assertNotIn("gl-split-side", h)
        c.handle_event("toggle_goals_criteria", "{}")
        c.render()
        h = _whole(c)
        self.assertIn('class="gl-split is-split"', h)
        self.assertLess(h.index("gl-split-main"), h.index('class="gl-panel"'))
        self.assertLess(h.index('class="gl-panel"'), h.index("gl-split-side"))     # goals on the left, criteria on the right
        self.assertLess(h.index("gl-split-side"), h.index('class="bc-panel"'))
        self.assertIn('aria-pressed="true"', h)
        self.assertIn("open_goal_add_modal", h)                                  # the Add goal button is still there beside the criteria
        c.handle_event("toggle_goals_criteria", "{}")
        c.render()
        h = _whole(c)
        self.assertNotIn("is-split", h)
        self.assertNotIn("bc-panel", h)
        self.assertIn('aria-pressed="false"', h)


class TestSetGoalsCyclePicker(Base):
    def test_the_picker_is_a_performance_year_and_a_cycle_dropdown(self):
        c = _login(COSMO)
        _start_next(self.g)
        h = _dashboard_strip(c)
        years = h[h.index('aria-label="Performance year"'):]
        years = years[:years.index("</select>")]
        self.assertTrue(all(re.fullmatch(r"\d{4} - \d{4}", o) for o in re.findall(r"<option[^>]*>(.*?)</option>", years)), years)      # years, not cycle names
        cyc = h[h.index('aria-label="Cycle of the performance year"'):]
        cyc = cyc[:cyc.index("</select>")]
        opts = re.findall(r"<option[^>]*>(.*?)</option>", cyc)
        self.assertTrue(all(o.startswith("H") and " &middot; " in o for o in opts), opts)                                  # "H1 · Apr–Sep · <cycle name>"
        self.assertIn(f'value="{store.get_active_cycle_id()}" selected', cyc)
        self.assertNotIn("cyp-btn", h)                                                                                      # dropdowns, not buttons

    def test_a_cycle_that_has_not_started_is_not_listed(self):
        self.g.handle_event("save_cycle", json.dumps({"name": "Later", "code": "LATER-1", "start_date": "2027-01-01", "end_date": "2027-06-30", "rating_start": "2027-06-23"}))
        h = _view(_login(COSMO), "c_goals")
        self.assertNotIn("Later", h)

    def test_choosing_a_previous_cycle_shows_its_own_goals_read_only(self):
        c = _login(COSMO)
        old = store.get_active_cycle_id()
        c.handle_event("add_cosmonaut_goal", json.dumps({"category": "learning", "title": "Finish the Signals modules"}))
        nxt = _start_next(self.g)
        h = _view(c, "c_goals")
        self.assertEqual(c.selected_cycle_id, nxt.id)
        self.assertNotIn("Finish the Signals modules", h)                          # the new cycle starts clean
        self.assertIn("open_goal_add_modal", h)                                    # a goal can be added in the running cycle
        c.handle_event("select_cycle", old)                                        # the dropdown's action
        c.render()
        h = _whole(c)
        self.assertEqual(c.selected_cycle_id, old)
        self.assertIn("Finish the Signals modules", h)                             # that cycle's goal is back, in its place
        self.assertIn("view-only", h)
        self.assertNotIn("open_goal_add_modal", h)                                 # nothing can be added to an ended cycle
        self.assertNotIn("Cycle ended", h)                                         # no chip any more: the dropdown says "(Previous)"
        self.assertNotIn("cyp-sel", h)                                                           # no dropdowns on Set Goals
        self.assertIn(f'value="{old}" selected', _dashboard_strip(c))                            # the Dashboard's cycle dropdown shows the chosen cycle
        c.handle_event("nav_cosmonaut", "c_goals")
        self.assertIn("Learning Goals", h)
        c.handle_event("select_cycle", nxt.id)                                     # back to the active cycle
        c.render()
        h = _whole(c)
        self.assertNotIn("Finish the Signals modules", h)
        self.assertIn("open_goal_add_modal", h)

    def test_the_points_and_ratings_come_from_the_chosen_cycle(self):
        c = _login(COSMO)
        old = store.get_active_cycle_id()
        with _day(DURING):
            c.handle_event("submit_cycle_rating", json.dumps({"user_id": COSMO, "learning": 4, "earning": 3, "contribution": 5}))
        _start_next(self.g)
        _view(c, "c_goals")
        c.handle_event("select_cycle", old)
        c.render()
        h = _whole(c)
        self.assertIn("Submitted and locked", h)                                   # the old cycle's own rating, still there
        c.handle_event("select_cycle", store.get_active_cycle_id())
        c.render()
        self.assertNotIn("Submitted and locked", _whole(c))

    def test_the_criteria_use_the_band_the_person_had_in_that_cycle(self):
        c = _login(COSMO)
        old = store.get_active_cycle_id()
        enr = next(e for e in store.get_cycle_enrollments(old) if e.user_id == COSMO)
        enr.band_code = "B3"                                                       # as if they were B3 in that cycle (the band later changed)
        store.save_cycle_enrollment(enr)
        _start_next(self.g)
        _view(c, "c_goals")
        c.handle_event("select_cycle", old)
        c.handle_event("toggle_goals_criteria", "{}")
        c.render()
        h = _whole(c)
        self.assertIn("B3 &middot; Expert", h)
        self.assertIn("8 badges", h)


if __name__ == "__main__":
    unittest.main()
