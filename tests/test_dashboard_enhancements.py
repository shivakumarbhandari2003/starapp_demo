import unittest
import json
from starapp.app import StarAppController, store
from starapp.dashboard_demo import get_dashboard_demo_cosmonauts, get_demo_cosmonaut_by_id
from starapp.analytics import get_guardian_cohort_profiles

class TestDashboardEnhancements(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.app = StarAppController()

    def test_strict_data_isolation(self):
        """Verify synthetic mock cadets are removed and all users are real SQLite entries."""
        real_user_ids = set(store.users.keys())
        self.assertIn("guardian_1", real_user_ids)
        self.assertIn("cosmo_1", real_user_ids)
        # All 36 corporate hierarchy employees exist in SQLite
        self.assertGreaterEqual(len(real_user_ids), 36)

        # Synthetic demo profiles list is empty
        demos = get_dashboard_demo_cosmonauts()
        self.assertEqual(len(demos), 0)

        # Verify login view contains Email+Password inputs and 6-band + CEO Guardian Quick Login pills
        login_html = self.app.render_login_view()
        self.assertIn('id="login-email"', login_html)
        self.assertIn('id="login-password"', login_html)
        self.assertIn("Ananya Iyer", login_html)
        self.assertIn("Nisha Menon", login_html)
        self.assertIn("Tanvi Shah", login_html)
        self.assertIn("Rajiv Menon", login_html)
        self.assertIn("Anirudh Krishnan", login_html)
        self.assertIn("Devika Narayanan", login_html)
        self.assertIn("Arjun Mehta", login_html)
        self.assertIn("CEO · Guardian", login_html)

    def test_cosmonaut_dashboard_personalization_and_privacy(self):
        """Verify Aarav Sharma sees his actual data and zero fake demo data."""
        self.app.handle_event("select_demo_account", "cosmo_1")
        self.assertEqual(self.app.current_user.id, "cosmo_1")
        self.assertEqual(self.app.current_view, "c_submission")
        self.app.handle_event("nav_cosmonaut", "c_dashboard")
        self.assertEqual(self.app.current_view, "c_dashboard")

        html = self.app.render()

        # 1. Personal Header & Identity
        self.assertIn("Welcome back, Aarav Sharma", html)
        self.assertIn("Batch: <strong>Orion-24</strong>", html)
        self.assertIn("Arjun Mehta", html)

        # 2. Actual KPIs (clean initial SQLite state: 0 completed out of assigned, 0.0 avg score)
        self.assertIn("0 / 0", html)  # 0 completed out of 0 assigned in clean seed
        self.assertIn("0.0", html)   # 0.0 / 50 score across approved badges
        self.assertIn("Enrolled", html)
        self.assertIn("Average Assessment Score", html)

        # Personal Interactive Tooltips and Popovers
        self.assertIn("metric-info-trigger", html)
        self.assertIn("glass-tooltip-popover", html)
        self.assertIn("has-glass-tooltip", html)

        # 3. Personalized Next Action Card
        self.assertIn("YOUR NEXT ACTION", html)

        # 4. Batch Leaderboard
        self.assertIn("Academic Leaderboard", html)

        # 5. Milestone Performance & Sections
        self.assertIn("Verified Skills & Competency Matrix", html)
        self.assertNotIn("ING-104", html)
        self.assertNotIn("GOV-101", html)

        # 6. Guardian Control Restrictions: No scope selector dropdown
        self.assertNotIn("Analytics Scope Selector", html)

    def test_the_old_batch_overview_dashboard_is_gone(self):
        """The Guardian "Batch Overview" button and the old Academy Command Center page (g_dashboard) are removed."""
        import starapp.views_guardian as vg
        self.app.handle_event("select_demo_account", "guardian_1")
        self.assertEqual(self.app.current_view, "g_cycles")
        self.assertFalse(hasattr(vg, "render_guardian_dashboard"))
        self.assertNotIn("g_dashboard", self.app._GUARDIAN_VIEWS)
        self.app.handle_event("nav_guardian", "g_learning")
        html = self.app.render()
        self.assertIn("Select Band Workspace", html)
        self.assertNotIn("Batch Overview", html)
        self.assertNotIn("g_dashboard", html)
        self.app.handle_event("nav_guardian", "g_dashboard")                         # a stale link can no longer open it
        self.assertNotEqual(self.app.current_view, "g_dashboard")
        self.assertNotIn("Academy Command Center", self.app.render())


if __name__ == "__main__":
    unittest.main()
