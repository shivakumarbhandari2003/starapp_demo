"""A cycle keeps its own data: a new cycle starts empty, an old cycle keeps what happened in it (unfinished work included), nothing moves between cycles."""
import json
import unittest

from starapp.app import StarAppController
from starapp.storage import store

OLD, RUNNING = "cycle_0", "cycle_1"      # seed: cycle_0 closed, cycle_1 active
UNFINISHED = ("m_b3_3", "c0_b3_ing")     # allotted in cycle_0, never earned


def _login(uid, cycle=None):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    if cycle:
        c.handle_event("select_cycle", cycle)
    return c


class TestCycleIsolation(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()

    def tearDown(self):
        store.reset_to_seed()

    def test_unfinished_pair_stays_in_its_own_cycle_after_sign_in(self):
        cos, bid = UNFINISHED
        _login(cos)
        self.assertEqual(store.get_timeline(bid, cos).cycle_id, OLD)
        self.assertTrue(all(s.cycle_id == OLD for s in store.submissions.values() if (s.cosmonaut_id, s.badge_id) == UNFINISHED))
        self.assertIn(bid, [b.id for b in store.get_badges_for_cosmonaut(cos, cycle_id=OLD)])
        self.assertNotIn(bid, [b.id for b in store.get_badges_for_cosmonaut(cos, cycle_id=RUNNING)])

    def test_a_new_cycle_shows_no_badge_or_review_of_an_older_cycle(self):
        old_titles = {b.title for b in store.get_all_badges(cycle_id=OLD)} | {b.title for b in store.get_all_badges(cycle_id=RUNNING)}
        guardian = _login("guardian_1")
        guardian.handle_event("finalize_and_close_cycle", json.dumps({"cycle_id": RUNNING}))
        guardian.handle_event("create_six_month_cycle", json.dumps({"name": "Next", "code": "NXT", "start_date": "2027-01-01", "notes": ""}))
        new_id = guardian.selected_cycle_id
        self.assertNotIn(new_id, (OLD, RUNNING))
        self.assertEqual(store.get_all_badges(cycle_id=new_id), [])
        for uid in (UNFINISHED[0], "m_b1_1", "m_b2_4"):
            self.assertEqual(store.get_badges_for_cosmonaut(uid, cycle_id=new_id), [])
            c = _login(uid)
            for view in ("c_submission", "c_badge_reviews", "c_requests", "c_project_requests", "c_badge_review_history", "c_results"):
                c.handle_event("nav_cosmonaut", view)
                c.render()
                html = c.last_rendered_regions.get("mainContentHtml", "")
                self.assertEqual([t for t in old_titles if t and t in html], [], f"{uid}/{view} shows an older cycle's badge")

    def test_the_previous_cycle_still_shows_its_own_data(self):
        cos, bid = UNFINISHED
        c = _login(cos, OLD)
        c.handle_event("nav_cosmonaut", "c_submission")
        c.render()
        self.assertIn(store.get_badge(bid).title, c.last_rendered_regions["mainContentHtml"])

    def test_repair_puts_rows_an_older_version_moved_back_home_and_is_idempotent(self):
        cos, bid = UNFINISHED
        db = store.db
        for table in ("badge_timelines", "project_submissions", "assessment_marksheets"):
            db.conn.execute(f"UPDATE {table} SET cycle_id = ? WHERE badge_id = ? AND cosmonaut_id = ?", (RUNNING, bid, cos))
        db.conn.commit()
        self.assertGreaterEqual(db._restore_carried_cycles(), 1)
        for table in ("badge_timelines", "project_submissions", "assessment_marksheets"):
            self.assertEqual(db.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE badge_id = ? AND cosmonaut_id = ? AND cycle_id != ?", (bid, cos, OLD)).fetchone()[0], 0)
        self.assertEqual(db._restore_carried_cycles(), 0)


if __name__ == "__main__":
    unittest.main()
