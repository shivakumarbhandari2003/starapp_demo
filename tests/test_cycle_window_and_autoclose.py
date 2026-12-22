"""StarApp 2.0, phases 1-2 (owner's plan, memory/PLAN_V2_CYCLE_BAND_PROGRESS.md):
* the 75 % pass mark and the band data (renamed bands, mandatory badges per Power);
* a cycle is saved WITH a 7-day rating window that lies inside it; the Guardian can move the window and change / extend the end date (never on a closed
  cycle); only the Guardian may do either;
* a cycle closes by itself the day after its end date (same finalisation as *Save cycle*), idempotent;
* cosmonauts see the end date and where the rating window stands (read-only) on Set Goals.
"Today" is pinned by tests/run_tests.py (STARAPP_FAKE_TODAY=2026-12-05)."""
import json
import os
import unittest
from unittest import mock

from starapp import band_criteria
from starapp.app import StarAppController
from starapp.clock import today_ist_iso
from starapp.cycles import (RATING_WINDOW_DAYS, check_rating_window, close_overdue_cycles, rating_window_end, rating_window_state,
                            update_cycle_dates)
from starapp.mapping_data import BANDS
from starapp.models import DEFAULT_PASS_MARK, Badge, PerformanceCycle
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


def _page(c, view):
    c.handle_event("nav_guardian" if view.startswith("g_") else "nav_cosmonaut", view)
    c.render()
    return c.last_rendered_regions["mainContentHtml"]


class Base(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.g = _login(GUARDIAN)

    def tearDown(self):
        store.reset_to_seed()


class TestClockIsPinnedForTests(unittest.TestCase):
    def test_today_follows_the_fake_day(self):
        self.assertEqual(today_ist_iso(), os.environ["STARAPP_FAKE_TODAY"][:10])
        with mock.patch.dict(os.environ, {"STARAPP_FAKE_TODAY": "2027-03-04"}):
            self.assertEqual(today_ist_iso(), "2027-03-04")


class TestPassMark75(Base):
    def test_default_is_75_everywhere(self):
        self.assertEqual(DEFAULT_PASS_MARK, 75.0)
        b = Badge("b", "T-1", "t", "c", "d", [], [], [], "p")                                 # a badge that does not say otherwise
        self.assertEqual(b.passing_percentage, 75.0)
        self.assertEqual(Badge.from_dict({"id": "b2", "code": "T-2", "title": "t"}).passing_percentage, 75.0)
        rows = store.db.conn.execute("SELECT DISTINCT passing_percentage FROM badges").fetchall()
        self.assertEqual({r[0] for r in rows}, {75.0})

    def test_migration_moves_old_70_percent_badges_once(self):
        db = store.db
        db.conn.execute("UPDATE badges SET passing_percentage = 70.0")
        db.conn.execute("DELETE FROM schema_version WHERE version >= 13")
        db.conn.commit()
        db._ensure_cycle_window_and_band_labels()
        self.assertEqual({r[0] for r in db.conn.execute("SELECT DISTINCT passing_percentage FROM badges")}, {75.0})
        # a later deliberate per-badge value is not touched again once version 13 is recorded
        db.conn.execute("INSERT OR IGNORE INTO schema_version (version, installed_at) VALUES (14, '2026-12-05T00:00:00+00:00')")
        db.conn.execute("UPDATE badges SET passing_percentage = 80.0 WHERE id = (SELECT id FROM badges LIMIT 1)")
        db.conn.commit()
        db._ensure_cycle_window_and_band_labels()
        self.assertIn(80.0, {r[0] for r in db.conn.execute("SELECT DISTINCT passing_percentage FROM badges")})


class TestBandData(Base):
    def test_bands_are_renamed_to_the_pdf_titles(self):
        want = {"B1": ("Foundational", "Trainee"), "B2": ("Applied", "Associate"), "B3": ("Independent", "Expert"),
                "B4": ("Advanced", "Lead"), "B5": ("Expert", "Architect"), "B6": ("Enterprise", "Principal")}
        for b in BANDS:
            self.assertEqual((b["level"], b["title"]), want[b["code"]], b["code"])
        rows = {r[0]: (r[2], r[1]) for r in store.db.conn.execute("SELECT code, title, level FROM bands")}
        for code, pair in want.items():
            self.assertEqual(rows[code], pair, code)

    def test_migration_renames_bands_in_an_existing_database_and_is_silent_when_done(self):
        db = store.db
        db.conn.execute("UPDATE bands SET title = 'Specialist', level = 'Intermediate' WHERE code = 'B2'")
        db.conn.commit()
        db._ensure_cycle_window_and_band_labels()
        self.assertEqual(db.conn.execute("SELECT title, level FROM bands WHERE code = 'B2'").fetchone()[:], ("Associate", "Applied"))
        before = db.conn.total_changes
        db._ensure_cycle_window_and_band_labels()
        self.assertEqual(db.conn.total_changes, before)                                  # nothing to change = nothing written

    def test_mandatory_badges_per_band(self):
        self.assertEqual({b: band_criteria.total_min_badges(b) for b in ("B1", "B2", "B3", "B4", "B5", "B6")},
                         {"B1": 12, "B2": 10, "B3": 8, "B4": 6, "B5": 5, "B6": 0})
        self.assertEqual(band_criteria.min_badges("B2"), {"Tech": 4, "Domain": 4, "Leadership": 2})
        self.assertEqual(band_criteria.stars_to_move("B2"), 100)                          # 10 badges x 10 stars
        self.assertEqual(band_criteria.next_band("B2"), "B3")
        self.assertEqual(band_criteria.next_band("B6"), "")
        self.assertEqual(band_criteria.power_group("Business"), "Domain")                 # the old extra power counts as Domain
        self.assertEqual(band_criteria.power_group("Tech"), "Tech")
        self.assertEqual(band_criteria.power_group("Cooking"), "")


class TestRatingWindowRules(unittest.TestCase):
    def test_window_is_seven_days_first_day_included(self):
        self.assertEqual(RATING_WINDOW_DAYS, 7)
        self.assertEqual(rating_window_end("2027-06-23"), "2027-06-29")
        self.assertEqual(rating_window_end("nonsense"), "")

    def test_must_lie_inside_the_cycle(self):
        ok, _msg, end = check_rating_window("2027-01-01", "2027-06-30", "2027-06-24")      # 24..30 = exactly the last 7 days
        self.assertTrue(ok)
        self.assertEqual(end, "2027-06-30")
        self.assertTrue(check_rating_window("2027-01-01", "2027-06-30", "2027-01-01")[0])  # the very first days are fine too
        for bad in ("2027-06-25", "2026-12-31", "2027-07-01"):
            ok, msg, _ = check_rating_window("2027-01-01", "2027-06-30", bad)
            self.assertFalse(ok, bad)
            self.assertIn("inside the cycle", msg)
        self.assertFalse(check_rating_window("2027-01-01", "2027-06-30", "")[0])
        self.assertIn("at least 7 days", check_rating_window("2027-01-01", "2027-01-05", "2027-01-01")[1])

    def test_state_before_open_after_none(self):
        c = PerformanceCycle("c", "C", rating_start="2026-12-10", rating_end="2026-12-16")
        self.assertEqual(rating_window_state(c, "2026-12-09"), "before")
        self.assertEqual(rating_window_state(c, "2026-12-10"), "open")
        self.assertEqual(rating_window_state(c, "2026-12-16"), "open")
        self.assertEqual(rating_window_state(c, "2026-12-17"), "after")
        self.assertEqual(rating_window_state(PerformanceCycle("c2", "C2"), "2026-12-10"), "none")


class TestSavingWithTheWindow(Base):
    def test_a_cycle_is_saved_with_its_window(self):
        cyc = _save(self.g)
        self.assertIsNotNone(cyc)
        self.assertEqual((cyc.status, cyc.rating_start, cyc.rating_end), ("upcoming", "2027-06-23", "2027-06-29"))
        row = store.db.conn.execute("SELECT rating_start, rating_end FROM performance_cycles WHERE id = ?", (cyc.id,)).fetchone()
        self.assertEqual(tuple(row), ("2027-06-23", "2027-06-29"))                           # persisted, not only in memory

    def test_the_window_is_required_and_must_fit(self):
        n = len(store.get_all_cycles())
        self.g.handle_event("open_create_cycle_modal", "{}")
        for rating, text in (("", "first day"), ("2027-06-27", "inside the cycle"), ("2026-12-20", "inside the cycle"), ("not-a-date", "first day")):
            _save(self.g, rating=rating)
            self.assertEqual(self.g.flash_type, "error", rating)
            self.assertIn(text, self.g.last_flash_message, rating)
            self.assertEqual(self.g.active_modal, "create_cycle_modal")                      # the dialog stays open
        self.assertEqual(len(store.get_all_cycles()), n)

    def test_the_dialog_pre_fills_the_last_seven_days(self):
        self.g.handle_event("open_create_cycle_modal", "{}")
        self.g.render()
        h = self.g.last_rendered_regions["modalHtml"]
        for half in ("h1", "h2"):
            self.assertIn(f'id="new-{half}-rating"', h)
            self.assertIn(f'id="new-{half}-rating-range"', h)
        self.assertIn("Rating window (7 days)", h)

    def test_a_cycle_without_a_window_never_starts_and_never_cuts_the_running_cycle_short(self):
        running = store.get_active_cycle_id()
        legacy = PerformanceCycle("legacy_up", "Legacy", code="LEG", start_date="2027-01-01", end_date="2027-06-30", status="upcoming")
        store.save_cycle(legacy)
        self.g.handle_event("activate_cycle", json.dumps({"cycle_id": "legacy_up", "confirmed": True}))
        self.assertEqual(self.g.flash_type, "error")
        self.assertIn("rating window", self.g.last_flash_message)
        self.assertEqual(store.get_cycle("legacy_up").status, "upcoming")
        self.assertEqual(store.get_cycle(running).status, "active")                          # the running cycle was not closed on the way


class TestEditingACycle(Base):
    def test_move_the_window_and_extend_the_end(self):
        cyc = _save(self.g)
        ok, msg, upd = update_cycle_dates(store, cyc.id, "2027-07-15", "2027-07-05", today_iso=today_ist_iso())
        self.assertTrue(ok, msg)
        self.assertEqual((upd.end_date, upd.rating_start, upd.rating_end), ("2027-07-15", "2027-07-05", "2027-07-11"))
        again = store.db.conn.execute("SELECT end_date, rating_start, rating_end FROM performance_cycles WHERE id = ?", (cyc.id,)).fetchone()
        self.assertEqual(tuple(again), ("2027-07-15", "2027-07-05", "2027-07-11"))

    def test_the_window_always_stays_inside(self):
        cyc = _save(self.g)
        for end, rating in (("2027-06-30", "2027-06-28"), ("2027-06-30", "2026-12-31"), ("2027-06-27", "2027-06-23")):
            ok, msg, _ = update_cycle_dates(store, cyc.id, end, rating, today_iso=today_ist_iso())
            self.assertFalse(ok, (end, rating))
            self.assertIn("inside the cycle", msg)
        self.assertEqual(store.get_cycle(cyc.id).rating_start, "2027-06-23")                  # nothing changed

    def test_the_end_date_cannot_move_before_today_once_running(self):
        running = store.get_cycle(store.get_active_cycle_id())
        ok, msg, _ = update_cycle_dates(store, running.id, "2026-12-01", running.rating_start or "2026-11-20", today_iso="2026-12-05")
        self.assertFalse(ok)
        self.assertIn("before today", msg)

    def test_the_start_date_is_fixed_once_the_cycle_has_started_but_not_before(self):
        running = store.get_cycle(store.get_active_cycle_id())
        ok, msg, _ = update_cycle_dates(store, running.id, running.end_date, "2026-12-20", start_date="2026-07-15", today_iso="2026-12-05")
        self.assertFalse(ok)
        self.assertIn("start date", msg)
        cyc = _save(self.g)
        ok, msg, upd = update_cycle_dates(store, cyc.id, "2027-07-31", "2027-07-20", start_date="2027-02-01", today_iso="2026-12-05")
        self.assertTrue(ok, msg)
        self.assertEqual(upd.start_date, "2027-02-01")

    def test_a_closed_cycle_cannot_be_edited(self):
        closed = next(c for c in store.get_all_cycles() if c.status == "closed")
        ok, msg, _ = update_cycle_dates(store, closed.id, "2030-01-01", "2029-12-01", today_iso="2026-12-05")
        self.assertFalse(ok)
        self.assertIn("final", msg)
        self.g.handle_event("open_edit_cycle_modal", json.dumps({"cycle_id": closed.id}))
        self.assertNotEqual(self.g.active_modal, "edit_cycle_modal")
        self.assertEqual(self.g.flash_type, "error")

    def test_dialog_flow_through_the_controller(self):
        running = store.get_active_cycle_id()
        self.g.handle_event("open_edit_cycle_modal", json.dumps({"cycle_id": running}))
        self.assertEqual(self.g.active_modal, "edit_cycle_modal")
        self.g.render()
        h = self.g.last_rendered_regions["modalHtml"]
        for needle in ('id="edit-cycle-end"', 'id="edit-cycle-rating"', "update_cycle", "Fixed once the cycle has started"):
            self.assertIn(needle, h)
        self.g.handle_event("update_cycle", json.dumps({"cycle_id": running, "end_date": "2027-01-20", "rating_start": "2027-01-10", "start_date": ""}))
        self.assertEqual(self.g.flash_type, "success")
        self.assertIsNone(self.g.active_modal)
        cyc = store.get_cycle(running)
        self.assertEqual((cyc.end_date, cyc.rating_start, cyc.rating_end), ("2027-01-20", "2027-01-10", "2027-01-16"))
        # an invalid change keeps the dialog open and nothing changes
        self.g.handle_event("open_edit_cycle_modal", json.dumps({"cycle_id": running}))
        self.g.handle_event("update_cycle", json.dumps({"cycle_id": running, "end_date": "2027-01-20", "rating_start": "2027-01-19"}))
        self.assertEqual(self.g.flash_type, "error")
        self.assertEqual(self.g.active_modal, "edit_cycle_modal")
        self.assertEqual(store.get_cycle(running).rating_start, "2027-01-10")

    def test_everyone_in_a_running_cycle_is_told(self):
        running = store.get_cycle(store.get_active_cycle_id())
        ok, msg, _ = update_cycle_dates(store, running.id, "2027-01-31", "2027-01-20", today_iso="2026-12-05", actor_id=GUARDIAN)
        self.assertTrue(ok, msg)
        titles = [n.title for n in store.get_notifications(COSMO, running.id)]
        self.assertTrue(any(t.startswith("Cycle dates updated") for t in titles))

    def test_only_the_guardian_can_open_or_save_an_edit(self):
        c = _login(COSMO)
        running = store.get_active_cycle_id()
        before = store.get_cycle(running).end_date
        c.handle_event("open_edit_cycle_modal", json.dumps({"cycle_id": running}))
        self.assertNotEqual(c.active_modal, "edit_cycle_modal")
        c.handle_event("update_cycle", json.dumps({"cycle_id": running, "end_date": "2031-01-01", "rating_start": "2030-12-01"}))
        self.assertEqual(store.get_cycle(running).end_date, before)

    def test_start_dialog_for_an_upcoming_cycle_offers_the_start_date(self):
        cyc = _save(self.g)
        self.g.handle_event("open_edit_cycle_modal", json.dumps({"cycle_id": cyc.id}))
        self.g.render()
        h = self.g.last_rendered_regions["modalHtml"]
        self.assertIn('class="gd-btn cy-date-btn" data-gd-input="edit-cycle-start"', h)


class TestAutomaticClose(Base):
    def test_a_cycle_closes_by_itself_the_day_after_its_end_date(self):
        running = store.get_cycle(store.get_active_cycle_id())
        running.end_date = "2026-12-05"                                                      # ends TODAY: still a working day
        store.save_cycle(running)
        self.assertEqual(close_overdue_cycles(store, "2026-12-05"), [])
        self.assertEqual(store.get_cycle(running.id).status, "active")
        closed = close_overdue_cycles(store, "2026-12-06")                                   # the next day
        self.assertEqual([c.id for c in closed], [running.id])
        cyc = store.get_cycle(running.id)
        self.assertEqual(cyc.status, "closed")
        self.assertTrue(cyc.closed_at)
        apps = store.get_cycle_appraisals(running.id)
        self.assertTrue(apps)
        self.assertTrue(all(a.status == "finalized" for a in apps))
        active_people = [a.cosmonaut_id for a in apps if a.cosmo_score > 0 or a.reviewer_score > 0]
        self.assertTrue(active_people)
        self.assertTrue(any(n.title.startswith("Cycle Finalized") for n in store.get_notifications(active_people[0], running.id)))

    def test_it_is_idempotent(self):
        running = store.get_cycle(store.get_active_cycle_id())
        running.end_date = "2026-12-01"
        store.save_cycle(running)
        self.assertEqual(len(close_overdue_cycles(store, "2026-12-05")), 1)
        n_events = len(store.get_activities(None, running.id))
        self.assertEqual(close_overdue_cycles(store, "2026-12-06"), [])
        self.assertEqual(len(store.get_activities(None, running.id)), n_events)             # nothing was written again

    def test_any_action_triggers_the_sweep(self):
        running = store.get_cycle(store.get_active_cycle_id())
        running.end_date = "2026-12-04"
        store.save_cycle(running)
        c = _login(COSMO)                                                                    # even a cosmonaut's sign-in closes it
        self.assertEqual(store.get_cycle(running.id).status, "closed")
        self.assertTrue(c.handle_event is not None)
        acts = [a for a in store.get_activities(None, running.id) if a.event_type == "cycle_closed"]
        self.assertIn("automatically", acts[-1].summary)

    def test_extending_the_end_date_before_the_day_after_keeps_it_open(self):
        running = store.get_cycle(store.get_active_cycle_id())
        running.end_date = "2026-12-05"
        store.save_cycle(running)
        ok, msg, _ = update_cycle_dates(store, running.id, "2027-01-15", "2027-01-05", today_iso="2026-12-05")
        self.assertTrue(ok, msg)
        self.assertEqual(close_overdue_cycles(store, "2026-12-06"), [])
        self.assertEqual(store.get_cycle(running.id).status, "active")

    def test_with_the_clock_moved_a_real_action_closes_the_seeded_cycle(self):
        running = store.get_active_cycle_id()
        self.assertEqual(store.get_cycle(running).end_date, "2026-12-31")
        with mock.patch.dict(os.environ, {"STARAPP_FAKE_TODAY": "2027-01-01"}):
            _login(GUARDIAN)
        self.assertEqual(store.get_cycle(running).status, "closed")

    def test_an_upcoming_cycle_is_never_closed_by_the_sweep(self):
        cyc = _save(self.g, start="2026-01-01", end="2026-06-30", rating="2026-06-24")      # dates already in the past, but it never started
        closed_ids = [c.id for c in close_overdue_cycles(store, "2027-01-01")]               # the seeded running cycle (ends 2026-12-31) closes, this one does not
        self.assertNotIn(cyc.id, closed_ids)
        self.assertEqual(store.get_cycle(cyc.id).status, "upcoming")


class TestWhatEveryoneSees(Base):
    def set_window(self, end="2026-12-31", rating="2026-12-20"):
        running = store.get_active_cycle_id()
        ok, msg, _ = update_cycle_dates(store, running, end, rating, today_iso="2026-12-05")
        self.assertTrue(ok, msg)

    def test_set_goals_has_no_cycle_chips_and_the_window_is_in_the_self_rate_tooltip(self):
        self.set_window()
        c = _login(COSMO)
        h = _page(c, "c_goals") + c.last_rendered_regions["topbarHtml"]               # the Self Rate button (and its tooltip) is in the title strip
        for gone in ("Cycle ends", "Cycle ended", "Rating opens", "Rating window open now", "Rating window ended"):
            self.assertNotIn(gone, h, gone)                                      # the two chips are gone: only the cycle dropdown is left
        self.assertNotIn("cyp-sel", h)                                           # the dropdowns moved to the Dashboard
        self.assertIn("opens on 20 Dec 2026", h)                                 # the window is told in the Self Rate tooltip
        for today, text in (("2026-12-22", "Rate this cycle"), ("2026-12-28", "The rating window has ended")):
            with mock.patch.dict(os.environ, {"STARAPP_FAKE_TODAY": today}):
                c.handle_event("nav_cosmonaut", "c_goals")
                c.render()
                self.assertIn(text, c.last_rendered_regions["topbarHtml"] + c.last_rendered_regions["mainContentHtml"], today)

    def test_guardian_cycles_page_shows_window_close_and_edit(self):
        self.set_window()
        h = _page(self.g, "g_cycles")
        self.assertNotIn("Rating window ", h)                                    # the date-range and rating-window chips are gone from the hero card
        self.assertIn("Closes automatically after this date", h)
        self.assertIn("31 Dec 2026", h)
        self.assertIn("open_edit_cycle_modal", h)
        self.assertIn("Edit Cycle", h)
        self.assertNotIn("closes by itself after", h)                                        # no reminder yet: 26 days left

    def test_reminder_in_the_last_week(self):
        self.set_window(end="2026-12-08", rating="2026-12-02")
        h = _page(self.g, "g_cycles")
        self.assertIn("This cycle closes by itself after 8 Dec 2026", h)
        self.assertIn("4 days left", h)

    def test_a_cycle_without_a_window_says_so_and_offers_edit(self):
        h = _page(self.g, "g_cycles")
        self.assertIn("No rating window set", h)

    def test_closed_cycle_has_no_edit_button(self):
        closed = next(c for c in store.get_all_cycles() if c.status == "closed")
        self.g.handle_event("select_cycle", closed.id)
        self.g.render()
        h = self.g.last_rendered_regions["mainContentHtml"]
        self.assertNotIn("Edit Cycle", h)
        self.assertNotIn("Closes automatically", h)


class TestNewCycleReachesEverybody(Base):
    """The Guardian starts a new cycle: people who are ALREADY signed in move to it on their next click, everybody is notified."""

    def start_next(self):
        old = store.get_active_cycle_id()
        nxt = _save(self.g, name="Cycle 3", code="C3-2027")
        self.g.handle_event("activate_cycle", json.dumps({"cycle_id": nxt.id, "confirmed": True}))
        self.assertEqual(store.get_active_cycle_id(), nxt.id)
        return old, nxt

    def test_a_signed_in_cosmonaut_moves_to_the_new_cycle_on_the_next_click(self):
        c = _login(COSMO)
        old = store.get_active_cycle_id()
        self.assertEqual(c.selected_cycle_id, old)
        old, nxt = self.start_next()
        h = _page(c, "c_goals")
        self.assertEqual(c.selected_cycle_id, nxt.id)
        self.assertIn("has started", c.last_flash_message)
        self.assertNotIn("not active", h)                                    # Set Goals is editable again (it was read-only on the closed cycle)
        c.handle_event("nav_cosmonaut", "c_insights")
        c.render()
        self.assertIn("Cycle 3", c.last_rendered_regions["mainContentHtml"])      # the Dashboard's dropdown shows the new cycle

    def test_a_reviewer_session_moves_too_and_the_guardian_does_not(self):
        rev = _login("m_b2_1")
        old, nxt = self.start_next()
        _page(rev, "c_badge_reviews")
        self.assertEqual(rev.selected_cycle_id, nxt.id)
        self.g.handle_event("select_cycle", old)
        self.g.handle_event("nav_guardian", "g_cycles")
        self.assertEqual(self.g.selected_cycle_id, old)                      # the Guardian looks wherever they chose

    def test_opening_an_old_cycle_on_purpose_is_respected_until_the_next_cycle_starts(self):
        c = _login(COSMO)
        old, nxt = self.start_next()
        _page(c, "c_goals")
        self.assertEqual(c.selected_cycle_id, nxt.id)
        c.handle_event("select_cycle", old)                                  # Choose Cycle -> the previous cycle
        _page(c, "c_goals")
        self.assertEqual(c.selected_cycle_id, old)                           # stays while Cycle 3 is the running one
        third = _save(self.g, name="Cycle 4", code="C4-2027", start="2027-07-01", end="2027-12-31", rating="2027-12-24")
        self.g.handle_event("activate_cycle", json.dumps({"cycle_id": third.id, "confirmed": True}))
        _page(c, "c_goals")
        self.assertEqual(c.selected_cycle_id, third.id)                      # a newer cycle started: the deliberate pick expires

    def test_everybody_gets_a_notification_that_opens_set_goals(self):
        old, nxt = self.start_next()
        for uid in (COSMO, "m_b2_1", "m_b6_1"):
            got = [n for n in store.get_notifications(uid, nxt.id) if n.title.startswith("New cycle started")]
            self.assertEqual(len(got), 1, uid)
            self.assertEqual(got[0].link_section, "c_goals")
            self.assertIn("rating window", got[0].message)
        self.assertEqual([n for n in store.get_notifications(GUARDIAN, nxt.id) if n.title.startswith("New cycle started")], [])


if __name__ == "__main__":
    unittest.main()
