"""Per-section Points pill, the Cosmonaut Dashboard, and the Guardian's contribution ranking (highest points first, with the categories)."""
import json
import re
import unittest

from starapp.app import StarAppController
from starapp.storage import store

ME = "m_b1_1"
MGR = "m_b2_1"


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _earn(uid, mgr_uid, title, category="learning"):
    me, m = _login(uid), _login(mgr_uid)
    me.handle_event("add_cosmonaut_goal", json.dumps({"category": category, "title": title}))
    gid = store.get_goals(uid)[-1]["id"]
    m.handle_event("approve_cosmonaut_goal", gid)
    me.handle_event("complete_cosmonaut_goal", json.dumps({"goal_id": gid, "note": "done", "file_name": "", "file_payload": ""}))
    m.handle_event("accept_cosmonaut_goal", gid)
    return gid


def _clean_catalog():
    store.db.conn.execute("DELETE FROM contribution_catalog")
    store.db.conn.commit()
    store.db._seed_contribution_catalog()


class TestPointsPerSection(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        _clean_catalog()

    def tearDown(self):
        _clean_catalog()
        store.reset_to_seed()

    def test_each_section_shows_its_own_points(self):
        me, m = _login(ME), _login(MGR)
        _earn(ME, MGR, "Learn one thing", "learning")                                       # 10 learning points
        _earn(ME, MGR, "Earn one thing", "earning")
        _earn(ME, MGR, "Earn another", "earning")                                           # 20 earning points
        ids = [o["id"] for o in store.get_contribution_catalog() if o["name"] in ("Knowledge Sharing", "Workforce Planning")]
        me.handle_event("add_contribution_goals", json.dumps({"items": [{"id": i, "qty": 1} for i in ids]}))
        for g in [g for g in store.get_goals(ME) if g["category"] == "contribution" and g["title"] == "Workforce Planning"]:
            m.handle_event("approve_cosmonaut_goal", g["id"])
            me.handle_event("complete_cosmonaut_goal", json.dumps({"goal_id": g["id"], "note": "x", "file_name": "", "file_payload": ""}))
            m.handle_event("accept_cosmonaut_goal", g["id"])
        expect = {"learning": "10 / 10", "earning": "20 / 20", "contribution": "8 / 10"}      # contribution: 8 earned of 2 + 8 possible
        for tab, text in expect.items():
            me.handle_event("nav_cosmonaut", "c_goals")
            me.handle_event("select_goals_tab", tab)
            me.render()
            h = me.last_rendered_regions["mainContentHtml"]
            self.assertIn(f'<span class="gl-tab-count">{text}</span>', h, tab)
            self.assertIn(f"{tab.title()} points", h)
        s = store.goal_summary(ME)
        self.assertEqual((s["points"], s["possible"]), (38, 40))                              # the grand total is still kept, just not shown on one tab
        self.assertEqual(s["categories"]["earning"]["points"], 20)
        # the manager's window shows the open section's points too
        m.handle_event("nav_cosmonaut", "c_reportees")
        m.handle_event("select_reportee", ME)
        m.handle_event("select_reportee_tab", "earning")
        m.render()
        self.assertIn('<span class="gl-tab-count">20 / 20</span>', m.last_rendered_regions["mainContentHtml"])


class TestGuardianContributionRanking(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        _clean_catalog()

    def tearDown(self):
        _clean_catalog()
        store.reset_to_seed()

    def test_ranked_by_points_with_the_categories_they_came_from(self):
        pick = {o["name"]: o["id"] for o in store.get_contribution_catalog()}
        plan = {("m_b1_1", "m_b2_1"): [("Workforce Planning", 8), ("Peer Learning", 1)],            # 9 points: 8 + 1, one criteria
                ("m_b1_2", "m_b2_1"): [("Deal Closure", 8), ("Knowledge Sharing", 2), ("Process Optimization", 5)],     # 15 points in 3 criteria
                ("m_b1_3", "m_b2_2"): [("Case Studies", 2)]}                                           # 2 points
        for (uid, _mgr), items in plan.items():
            me, m = _login(uid), _login(store.resolve_goal_manager(uid))
            me.handle_event("add_contribution_goals", json.dumps({"items": [{"id": pick[n], "qty": 1} for n, _p in items]}))
            for g in store.get_goals(uid):
                m.handle_event("approve_cosmonaut_goal", g["id"])
                me.handle_event("complete_cosmonaut_goal", json.dumps({"goal_id": g["id"], "note": "x", "file_name": "", "file_payload": ""}))
                m.handle_event("accept_cosmonaut_goal", g["id"])
        rows = store.get_contribution_overview()
        self.assertEqual([r["id"] for r in rows[:3]], ["m_b1_2", "m_b1_1", "m_b1_3"])             # most points first
        self.assertEqual([r["points"] for r in rows[:3]], [15, 9, 2])
        self.assertEqual(rows[0]["categories"], [{"criteria": "Sales Enablement", "points": 8}, {"criteria": "Cost Deduction", "points": 5},
                                                 {"criteria": "Outcome Driven Capacity Enablement", "points": 2}])
        g = _login("guardian_1")
        g.handle_event("nav_guardian", "g_contribution")
        g.render()
        h = g.last_rendered_regions["mainContentHtml"]
        body = h.split("<tbody>")[1]
        order = [body.index(n) for n in ("Ananya Iyer", "Aarav Sharma", "Diya Chatterjee")]
        self.assertEqual(order, sorted(order))                                                      # inside a band: most points first
        bands_in_order = re.findall(r'class="cc-band">(B\d)<', body)
        self.assertEqual(bands_in_order, sorted(bands_in_order))                                    # the table runs B1 -> B6
        for part in ("Criteria stars", "cc-cr", "Sales Enablement", "Cost Deduction", "Outcome Driven Capacity Enablement", 'cc-points">15<', 'cc-rank is-top">1<', 'cc-rank is-top">3<'):
            self.assertIn(part, h, part)
        self.assertIn("/ 5 stars", h)                                                                # a B1's Contribution target
        by_id = {r["id"]: r for r in rows}
        self.assertEqual([x["criteria"] for x in by_id["m_b1_1"]["selected"]], ["Outcome Driven Capacity Enablement"])      # only what Aarav picked
        self.assertEqual(len(by_id["m_b1_2"]["selected"]), 3)
        self.assertEqual(by_id["m_b1_4"]["selected"] if "m_b1_4" in by_id else [], [])                                         # nothing picked: no lines
        self.assertIn("No contribution goals selected", h)
        self.assertNotIn("goals completed", h)                                                       # no per-criteria goal counts, no bars
        self.assertNotIn("cc-cr-bar", h)
        self.assertIn("/ 8 stars", h)                                                                # completed stars / selected stars
        self.assertIn("+10 extra", h)                                                                # 15 points against the target of 5 reads 5 / 5 + 10 extra
        g.handle_event("set_contribution_filter", json.dumps({"band": "B1", "q": ""}))
        g.render()
        self.assertNotIn('class="cc-band">B2<', g.last_rendered_regions["mainContentHtml"])


class TestCosmonautDashboard(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()

    def tearDown(self):
        store.reset_to_seed()

    def page(self, uid):
        c = _login(uid)
        c.handle_event("nav_cosmonaut", "c_insights")
        self.assertEqual(c.current_view, "c_insights")
        c.render()
        return c.last_rendered_regions["mainContentHtml"]

    def test_everyone_gets_the_core_insights_reviewers_and_managers_get_more(self):
        h = self.page("m_b1_1")
        for part in ("Dashboard", "Badges allocated", "Badges earned", "Average score", "Goal points", "First-try passes", "Badge journey", "Score by badge",
                     "Goals and points", "Contribution by category", "Learning goals", "Earning goals", "Contribution goals", "Rank in B1"):
            self.assertIn(part, h, part)
        self.assertNotIn("Upcoming deadlines", h)                                                    # removed
        self.assertNotIn("Recent activity", h)
        for part in ("As a reviewer", "Reviews taken", "Your recommendations", "Badge approval requests", "As a reporting manager", "Direct reports", "To approve",
                     "Goal completion per direct report"):
            self.assertIn(part, h, part)                                                             # the same dashboard for everybody (zeros / empty states where it does not apply yet)
        self.assertIn("Reviewer tools start at Band 2", h)
        self.assertIn("No one reports to you yet.", h)
        h = self.page(MGR)
        for part in ("As a reviewer", "Reviews taken", "Mapped cosmonauts", "Awaiting your marks", "Badge approvals", "Guardian agreement",
                     "Your recommendations", "As a reporting manager", "Direct reports", "To approve", "To evaluate", "Points awarded", "Goal completion per direct report"):
            self.assertIn(part, h, part)

    def test_numbers_come_from_the_data(self):
        gid = _earn(ME, MGR, "Dashboard goal", "learning")
        h = self.page(ME)
        self.assertIn('<div class="db-kpi-val">10<small> / 10</small></div>', h)                     # goal points
        self.assertIn("1 of 1 goals completed", h)
        self.assertIn("<svg", h)                                                                      # the charts are drawn
        self.assertIn("db-ring", h)                                                                    # each section card has its progress ring
        self.assertNotIn("Points earned this cycle", h)                                                # the headline strip is gone
        s = store.goal_summary(ME)
        self.assertEqual(s["points"], 10)
        self.assertEqual(store.goal_breakdown(ME)["by_status"]["learning"], {"accepted": 1})
        h = self.page(MGR)
        self.assertIn("1 / 1", h)                                                                     # the manager's per-report completion bar

    def test_reviewer_numbers(self):
        c = _login("m_b2_1")
        rows = [a for a in store.get_all_assessments() if a.reviewer_id == "m_b2_1" and a.assessor_role == "reviewer"]
        from starapp.views_dashboard import build_dashboard_data
        d = build_dashboard_data(c.current_user)
        self.assertEqual(d["reviewer"]["reviews"], len(rows))
        self.assertEqual(d["reviewer"]["cosmonauts_reviewed"], len({a.cosmonaut_id for a in rows}))

    def test_the_guardian_has_no_cosmonaut_dashboard(self):
        g = _login("guardian_1")
        g.handle_event("nav_cosmonaut", "c_insights")
        self.assertNotEqual(g.current_view, "c_insights")


if __name__ == "__main__":
    unittest.main()
