"""Extra stars: +5 to a reviewer for every badge review they complete (approve or return), +3 per cosmonaut whose project review ended with the cosmonaut
earning the badge. Kept in the `star_events` ledger, re-derived from the review history, shown in the Guardian table and on the cosmonaut Dashboard."""
import unittest

from starapp.app import StarAppController
from starapp.cycles import compute_star_metrics
from starapp.storage import store

REVIEWER = "m_b2_1"
OTHER = "m_b2_2"
COSMO = "m_b1_1"
NOW = "2026-11-29T10:00:00+00:00"


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


class StarCase(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.cid = store.get_active_cycle_id()
        self.badges = [b.id for b in store.get_all_badges()][:3]
        for table in ("star_events", "badge_reviewer_assignments", "assessment_marksheets", "project_submissions"):    # a clean slate: only what a test adds counts
            store.db.conn.execute(f"DELETE FROM {table}")
        store.db.conn.commit()

    def tearDown(self):
        store.reset_to_seed()

    def assignment(self, badge, reviewer=REVIEWER, status="approved", cycle=None, aid=None):
        decided = NOW if status in ("approved", "returned") else ""
        store.db.conn.execute("INSERT INTO badge_reviewer_assignments (id, badge_id, reviewer_id, assigned_at, review_due_at, status, decided_at, cycle_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                              (aid or f"bra_{badge}_{reviewer}_{status}", badge, reviewer, NOW, NOW, status, decided, cycle or self.cid))
        store.db.conn.commit()

    def earned(self, badge, cosmo=COSMO, reviewer=REVIEWER, status="approved", sid=None, cycle=None):
        sid = sid or f"sub_{cosmo}_{badge}"
        store.db.conn.execute("INSERT OR REPLACE INTO project_submissions (id, badge_id, cosmonaut_id, attempt_number, submission_type, payload, file_name, submitted_at, status, cycle_id) VALUES (?, ?, ?, 1, 'project', '', '', ?, ?, ?)",
                              (sid, badge, cosmo, NOW, status, cycle or self.cid))
        for role, who in (("reviewer", reviewer), ("guardian", "guardian_1")):
            store.db.conn.execute("INSERT OR REPLACE INTO assessment_marksheets (id, submission_id, attempt_number, badge_id, cosmonaut_id, reviewer_id, reviewer_name, reviewed_at, decision, assessor_role, cycle_id) VALUES (?, ?, 1, ?, ?, ?, 'x', ?, 'approve', ?, ?)",
                                  (f"asm_{role}_{sid}", sid, badge, cosmo, who, NOW, role, cycle or self.cid))
        store.db.conn.commit()

    def stars(self, uid=REVIEWER, cycle=None):
        return store.extra_stars_by_user(cycle or self.cid).get(uid, {"stars": 0, "badge_reviews": 0, "project_reviews": 0})


class TestBadgeReviewStars(StarCase):
    def test_a_completed_badge_review_gives_five_stars_whether_approved_or_returned(self):
        self.assignment(self.badges[0], status="approved")
        self.assignment(self.badges[1], status="returned")
        self.assignment(self.badges[2], status="pending")                             # not decided yet: nothing
        store.sync_star_events()
        self.assertEqual(self.stars(), {"stars": 10, "badge_reviews": 2, "project_reviews": 0})

    def test_it_is_idempotent_and_never_double_counts(self):
        self.assignment(self.badges[0])
        self.assertEqual(store.sync_star_events(), (1, 0))
        self.assertEqual(store.sync_star_events(), (0, 0))
        self.assertEqual(self.stars()["stars"], 5)

    def test_each_reviewer_is_credited_and_the_cycle_is_kept(self):
        self.assignment(self.badges[0], reviewer=REVIEWER)
        self.assignment(self.badges[0], reviewer=OTHER, cycle="cycle_0")
        store.sync_star_events()
        self.assertEqual(self.stars(REVIEWER)["stars"], 5)
        self.assertEqual(self.stars(OTHER)["stars"], 0)                               # that one belongs to the other cycle
        self.assertEqual(self.stars(OTHER, "cycle_0")["stars"], 5)

    def test_the_decision_hook_awards_the_stars_at_once(self):
        def fake_approve(badge_id, reviewer_id, reviewer_name="", notes=""):
            self.assignment(badge_id, reviewer=reviewer_id)
            return True, "ok"
        store.db.approve_badge = fake_approve
        try:
            ok, _ = store.approve_badge(self.badges[0], REVIEWER)
        finally:
            del store.db.approve_badge                                                  # back to the class method
        self.assertTrue(ok)
        self.assertEqual(self.stars()["stars"], 5)


class TestProjectReviewStars(StarCase):
    def test_three_stars_per_cosmonaut_who_earned_the_badge(self):
        self.earned(self.badges[0], cosmo="m_b1_1")
        self.earned(self.badges[0], cosmo="m_b1_2")
        store.sync_star_events()
        self.assertEqual(self.stars(), {"stars": 6, "badge_reviews": 0, "project_reviews": 2})

    def test_nothing_until_the_badge_is_earned_and_the_guardian_never_gets_them(self):
        self.earned(self.badges[0], status="reviewer_assessed")
        self.earned(self.badges[1], status="retake_required", cosmo="m_b1_2")
        store.sync_star_events()
        self.assertEqual(self.stars()["stars"], 0)
        self.assertEqual(self.stars("guardian_1")["stars"], 0)

    def test_a_revoked_decision_takes_the_stars_back(self):
        self.earned(self.badges[0])
        store.sync_star_events()
        self.assertEqual(self.stars()["stars"], 3)
        store.db.conn.execute("UPDATE project_submissions SET status = 'reviewer_assessed' WHERE badge_id = ? AND cosmonaut_id = ?", (self.badges[0], COSMO))
        store.db.conn.commit()
        self.assertEqual(store.sync_star_events(), (0, 1))
        self.assertEqual(self.stars()["stars"], 0)

    def test_a_cosmonaut_counts_once_per_badge_even_with_several_marksheets(self):
        self.earned(self.badges[0])
        store.db.conn.execute("INSERT INTO assessment_marksheets (id, submission_id, attempt_number, badge_id, cosmonaut_id, reviewer_id, reviewer_name, reviewed_at, decision, assessor_role, cycle_id) VALUES ('asm_dup', ?, 2, ?, ?, ?, 'x', ?, 'approve', 'reviewer', ?)",
                              (f"sub_{COSMO}_{self.badges[0]}", self.badges[0], COSMO, REVIEWER, NOW, self.cid))
        store.db.conn.commit()
        store.sync_star_events()
        self.assertEqual(self.stars()["project_reviews"], 1)


class TestLedgerAndViews(StarCase):
    def test_the_ledger_is_constrained_and_rebuilt_after_a_reset(self):
        with self.assertRaises(Exception):
            store.db.conn.execute("INSERT INTO star_events (id, user_id, cycle_id, kind, stars) VALUES ('x', ?, ?, 'other', 5)", (REVIEWER, self.cid))
        store.db.conn.rollback()
        with self.assertRaises(Exception):
            store.db.conn.execute("INSERT INTO star_events (id, user_id, cycle_id, kind, stars) VALUES ('y', ?, ?, 'badge_review', 0)", (REVIEWER, self.cid))
        store.db.conn.rollback()
        store.reset_to_seed()
        self.assertEqual(store.sync_star_events(), (0, 0))                              # the reset already rebuilt it from the seed history

    def test_candidate_metrics_carry_the_extra_stars(self):
        self.assignment(self.badges[0])
        self.earned(self.badges[1])
        store.sync_star_events()
        m = compute_star_metrics(self.cid, [{"user_id": REVIEWER, "band_code": "B2", "badges_earned": 0}], store)[REVIEWER]
        self.assertEqual(m["extra"], {"stars": 8, "badge_reviews": 1, "project_reviews": 1})

    def test_guardian_table_shows_the_extra_stars_with_what_they_are_made_of(self):
        self.assignment(self.badges[0])
        self.assignment(self.badges[1], status="returned")
        self.earned(self.badges[2])
        store.sync_star_events()
        g = _login("guardian_1")
        g.handle_event("nav_guardian", "g_cycles")
        g.render()
        h = g.last_rendered_regions["mainContentHtml"]
        self.assertIn(">Extra points<", h)
        self.assertIn("<b>13</b><span>points</span>", h)                                 # 2 x 5 + 1 x 3
        self.assertIn("<b>2</b><span>badge reviews</span><em>+10</em>", h)
        self.assertIn("<b>1</b><span>project</span><em>+3</em>", h)

    def test_cosmonaut_dashboard_shows_the_cycle_stars_and_the_extra_stars(self):
        self.assignment(self.badges[0])
        self.earned(self.badges[1])
        store.sync_star_events()
        c = _login(REVIEWER)
        c.handle_event("nav_cosmonaut", "c_insights")
        c.render()
        h = c.last_rendered_regions["mainContentHtml"]
        for part in ("Cycle points", "Learning", "Earning", "Contribution", "Extra points: 8", "db-g-needle"):
            self.assertIn(part, h)
        for gone in ("Latest extra stars", "db-ev-chip", "share of the cycle", "Reviewed B1"):                         # no events strip, no explanation line
            self.assertNotIn(gone, h)
        for scope, target in (("learning", "/ 40 points"), ("contribution", "/ 20 points")):                         # the single gauge follows the scope: a B2's targets
            c.handle_event("set_dashboard_view", "scope=" + scope)
            c.render()
            self.assertIn(target, c.last_rendered_regions["mainContentHtml"], scope)


if __name__ == "__main__":
    unittest.main()
