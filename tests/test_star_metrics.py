"""Star metrics: a cycle is worth 100 stars, split between Learning / Earning / Contribution by band (table kra_weightages, from the Guardian's table).
Learning = badges earned x 10 stars, Earning = accepted Earning goals (10 each), Contribution is stored but not calculated yet."""
import json
import unittest

from starapp.app import StarAppController
from starapp.cycles import compute_star_metrics
from starapp.storage import store

IMAGE_TABLE = {"B1": (65, 30, 5), "B2": (40, 40, 20), "B3": (40, 40, 20), "B4": (10, 70, 20), "B5": (10, 70, 20), "B6": (0, 70, 30)}   # the owner's table (database.KRA_SEED)


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _accept_goals(uid, category, n, points=10):
    for i in range(n):
        g = store.add_goal(f"g_{uid}_{category}_{i}", uid, category, f"{category} {i}", "2026-12-31")
        store.db.conn.execute("UPDATE cosmonaut_goals SET status = 'accepted', points = ? WHERE id = ?", (points, g["id"]))
    store.db.conn.commit()


class StarCase(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.cid = store.get_active_cycle_id()

    def tearDown(self):
        store.reset_to_seed()

    def metrics(self, band="B1", badges=0, uid="m_b1_1"):
        return compute_star_metrics(self.cid, [{"user_id": uid, "band_code": band, "badges_earned": badges}], store)[uid]


class TestWeightageTable(StarCase):
    def test_table_matches_the_guardians_image_and_sums_to_100(self):
        w = store.get_kra_weightages()
        self.assertEqual({b: (v["learning"], v["earning"], v["contribution"]) for b, v in w.items()}, IMAGE_TABLE)
        for b, v in w.items():
            self.assertEqual(v["learning"] + v["earning"] + v["contribution"], 100, b)

    def test_it_is_stored_in_the_database_and_survives_a_reset(self):
        rows = store.db.conn.execute("SELECT band, learning_pct, earning_pct, contribution_pct FROM kra_weightages ORDER BY band").fetchall()
        self.assertEqual([tuple(r) for r in rows], sorted((b, *v) for b, v in IMAGE_TABLE.items()))
        store.reset_to_seed()
        self.assertEqual(len(store.get_kra_weightages()), 6)

    def test_the_database_refuses_a_split_that_is_not_100(self):
        with self.assertRaises(Exception):
            store.db.conn.execute("INSERT INTO kra_weightages (band, learning_pct, earning_pct, contribution_pct) VALUES ('BX', 50, 50, 50)")
        store.db.conn.rollback()


class TestStarCalculation(StarCase):
    def test_learning_is_badges_times_ten_against_the_bands_target(self):
        m = self.metrics("B1", badges=3)["learning"]
        self.assertEqual((m["actual"], m["target"], m["pct"], m["over"]), (30, 65, 46, False))

    def test_earning_is_zero_for_now_even_with_accepted_earning_goals(self):
        _accept_goals("m_b1_1", "earning", 2)
        m = self.metrics("B1")["earning"]
        self.assertEqual((m["actual"], m["target"], m["pct"]), (0, 30, 0))

    def test_contribution_counts_the_points_of_accepted_contribution_goals_of_that_cycle(self):
        _accept_goals("m_b1_1", "contribution", 3, points=2)                                   # 6 points
        g = store.add_goal("g_open", "m_b1_1", "contribution", "Still open", "2026-12-31", point_value=5)   # pending: not counted
        _ = g
        _accept_goals("m_b1_1", "learning", 1)                                                    # another category: not counted
        m = self.metrics("B1")["contribution"]
        self.assertEqual((m["actual"], m["target"], m["pct"], m["over"]), (6, 5, 100, True))      # B1 needs 5 points; the bar caps at 100

    def test_contribution_for_a_later_band_is_a_share_of_its_own_target(self):
        _accept_goals("m_b2_1", "contribution", 1, points=4)
        m = self.metrics("B2", uid="m_b2_1")["contribution"]
        self.assertEqual((m["actual"], m["target"], m["pct"]), (4, 20, 20))

    def test_everything_starts_at_zero_and_extra_stars_too(self):
        r = self.metrics("B1", badges=2)
        self.assertEqual((r["contribution"]["actual"], r["contribution"]["target"], r["contribution"]["pct"]), (0, 5, 0))      # nothing accepted yet
        self.assertEqual(r["extra"], {"stars": 0, "badge_reviews": 0, "project_reviews": 0})
        self.assertNotIn("total", r)

    def test_the_bar_is_capped_at_100_but_the_real_stars_are_kept(self):
        m = self.metrics("B1", badges=8)["learning"]
        self.assertEqual((m["actual"], m["pct"], m["over"]), (80, 100, True))

    def test_b6_has_no_learning_target(self):
        r = self.metrics("B6", badges=2, uid="m_b6_1")
        self.assertEqual((r["learning"]["target"], r["learning"]["pct"]), (0, None))
        self.assertEqual(r["earning"]["target"], 70)


class TestCandidateTableAndMetricsDialog(StarCase):
    def setUp(self):
        super().setUp()
        self.g = _login("guardian_1")

    def page(self):
        self.g.handle_event("nav_guardian", "g_cycles")
        self.g.render()
        return self.g.last_rendered_regions["mainContentHtml"]

    def test_table_shows_only_name_and_the_star_metrics(self):
        h = self.page()
        for col in (">Candidate<", ">Learning<", ">Earning<", ">Contribution<", ">Extra points<"):
            self.assertIn(col, h)
        for gone in ("Learner Progress", "Reviewer Activity", "Composite &amp; Tier", ">Total stars<"):
            self.assertNotIn(gone, h)
        self.assertIn("/ 65 points", h)                                                   # a B1 candidate's Learning target
        self.assertIn("sm-bar", h)
        self.assertIn("sm-tag", h)                                                       # the glass percentage pill above the bar
        self.assertIn("sm-arrow", h)
        self.assertIn("/ 5 points", h)                                                    # a B1 candidate's Contribution target, shown as 0 on the same bar

    def test_metrics_button_sits_beside_the_band_dropdown(self):
        h = self.page()
        self.assertIn("open_cycle_metrics_modal", h)
        self.assertLess(h.index('aria-label="Filter by Band"'), h.index("cycle-metrics-btn"))

    def test_metrics_dialog_shows_the_weightage_table(self):
        self.page()
        self.g.handle_event("open_cycle_metrics_modal", "{}")
        self.g.render()
        h = self.g.last_rendered_regions["modalHtml"]
        for part in ("Metrics", ">B1<", ">B6<", ">Earning total<", "65%", "30%", "5%", "40%", "10%", "70%", "20%", "Badge review completed", "Project review, badge earned"):
            self.assertIn(part, h)
        for gone in ("Every cycle is worth", "30 points", "6.5 badges", "&middot;", "0% of the target", "mt-legend", "sum to 100% per band"):
            self.assertNotIn(gone, h)                                                        # the dialog is just the table

    def test_only_the_guardian_can_open_it(self):
        c = _login("m_b1_1")
        c.handle_event("open_cycle_metrics_modal", "{}")
        self.assertNotEqual(c.active_modal, "cycle_metrics_modal")



class TestCandidatePopupAndOverTarget(StarCase):
    def popup(self, uid="m_b1_1", badges=0):
        g = _login("guardian_1")
        import json
        g.handle_event("view_cycle_candidate_detail", json.dumps({"cycle_id": self.cid, "user_id": uid}))
        g.render()
        return g.last_rendered_regions["modalHtml"]

    def test_stars_above_the_target_read_as_target_of_target_plus_extra(self):
        from starapp.star_ui import star_cell
        html = star_cell({"actual": 80, "target": 65, "pct": 100, "over": True}, "Learning")
        self.assertIn("<b>65</b><span>/ 65 points</span>", html)
        self.assertIn("+15 extra", html)
        self.assertNotIn("+0 extra", star_cell({"actual": 20, "target": 65, "pct": 31, "over": False}, "Learning"))

    def test_popup_shows_only_the_three_metrics_and_the_two_review_sections(self):
        h = self.popup("m_b2_4")
        for part in ("Learning", "Earning", "Contribution", "Badge review points", "Project review points", "/ 40 points", "/ 20 points"):
            self.assertIn(part, h)
        for gone in ("Appraisal", "Rubric", "As reviewer", "As cosmonaut", "Base salary", "Promotion band", "Scores", "Save appraisal"):
            self.assertNotIn(gone, h)

    def test_popup_lists_what_earned_the_review_stars(self):
        badge = store.get_all_badges()[0].id
        store.db.conn.execute("INSERT INTO badge_reviewer_assignments (id, badge_id, reviewer_id, assigned_at, review_due_at, status, decided_at, cycle_id) VALUES ('bra_t', ?, 'm_b2_4', 'x', 'x', 'approved', '2026-11-28T08:00:00+00:00', ?)", (badge, self.cid))
        store.db.conn.commit()
        store.sync_star_events()
        h = self.popup("m_b2_4")
        self.assertIn("5 points per badge review", h)
        self.assertIn("3 points per cosmonaut who earned the badge", h)
        self.assertIn("asm-elbow", h)                                                    # the connected-dot tree of the goal pages
        self.assertIn("cg-card", h)
        self.assertIn(store.get_badge(badge).title, h)                                   # the badge NAME, not only its code
        self.assertIn("Badge reviewed", h)


if __name__ == "__main__":
    unittest.main()
