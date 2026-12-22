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
        expect = {"learning": "10 / 10", "contribution": "8 / 10"}      # contribution: 8 earned of 2 + 8 possible (Earning is the RI / QI / PI KPI panel now, no goal points)
        for tab, text in expect.items():
            me.handle_event("nav_cosmonaut", "c_goals")
            me.handle_event("select_goals_tab", tab)
            me.render()
            h = me.last_rendered_regions["mainContentHtml"]
            if tab == "learning":                                       # Learning shows the colour bar only
                self.assertIn(f'title="Learning points: {text.replace(" / ", " of ")}"', h)
                continue
            self.assertIn(f'title="{tab.title()} points: {text.replace(" / ", " of ")}"', h, tab)         # the header total: only the bold "8 / 10 points"
            self.assertIn(f'<b>{text.split(" / ")[0]}</b> / {text.split(" / ")[1]} points', h, tab)
        me.handle_event("select_goals_tab", "earning")
        me.render()
        self.assertIn("Earning progress", me.last_rendered_regions["mainContentHtml"])
        s = store.goal_summary(ME)
        self.assertEqual((s["points"], s["possible"]), (38, 40))                              # the grand total is still kept, just not shown on one tab
        self.assertEqual(s["categories"]["earning"]["points"], 20)
        # the manager's window shows the open section's points too
        m.handle_event("nav_cosmonaut", "c_reportees")
        m.handle_event("select_reportee", ME)
        m.handle_event("select_reportee_tab", "contribution")
        m.render()
        self.assertIn('<b>8</b> / 10 points', m.last_rendered_regions["mainContentHtml"])
        m.handle_event("select_reportee_tab", "earning")                                       # Earning: the RI / QI / PI panel, no goal points
        m.render()
        self.assertIn("Earning progress", m.last_rendered_regions["mainContentHtml"])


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
        for part in ("Criteria points", "cc-cr", "Sales Enablement", "Cost Deduction", "Outcome Driven Capacity Enablement", 'cc-points">15<', 'cc-rank is-top">1<', 'cc-rank is-top">3<'):
            self.assertIn(part, h, part)
        self.assertIn("/ 5 points", h)                                                                # a B1's Contribution target
        by_id = {r["id"]: r for r in rows}
        self.assertEqual([x["criteria"] for x in by_id["m_b1_1"]["selected"]], ["Outcome Driven Capacity Enablement"])      # only what Aarav picked
        self.assertEqual(len(by_id["m_b1_2"]["selected"]), 3)
        self.assertEqual(by_id["m_b1_4"]["selected"] if "m_b1_4" in by_id else [], [])                                         # nothing picked: no lines
        self.assertIn("No contribution goals selected", h)
        self.assertNotIn("goals completed", h)                                                       # no per-criteria goal counts, no bars
        self.assertNotIn("cc-cr-bar", h)
        self.assertIn("/ 8 points", h)                                                                # completed points / selected points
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
        for part in ("Badges earned", "Average score", "Goal points", "First-try passes", "In review", "Cycle points", "Cycle progress",
                     "Overall cycle progress", "Goals progress", "Learning", "Earning", "Contribution", "Extra points: 0"):
            self.assertIn(part, h, part)
        self.assertNotIn("Upcoming deadlines", h)                                                    # removed
        self.assertNotIn("Recent activity", h)
        for part in ("As a reviewer", "As a reporting manager", "Badge approval requests", "Goal completion per direct report"):
            self.assertNotIn(part, h, part)                                                          # removed on request (2026-12-08)

    def test_name_and_cycle_bar_share_the_title_line_and_five_kpi_cards(self):
        c = _login("m_b1_1")
        c.handle_event("nav_cosmonaut", "c_insights")
        c.render()
        main, top = c.last_rendered_regions["mainContentHtml"], c.last_rendered_regions["topbarHtml"]
        self.assertIn('<h2 class="app-title-hoisted db-title">' + store.get_user_by_id("m_b1_1").name + "</h2>", main)      # the person's name is the page title
        self.assertNotIn("cyp-sel", top)                                                                                  # the year / cycle dropdowns are on the scope switch's line, in the page
        self.assertIn("cyp-sel", main.split("db-kpis", 1)[0])
        self.assertIn("Cycle progress", main)                                                                             # the bar is a Dashboard card
        self.assertNotIn("Rank in", main)
        self.assertEqual(main.count('class="db-kpi '), 5)
        self.assertNotIn("db-hero", main)

    def test_numbers_come_from_the_data(self):
        gid = _earn(ME, MGR, "Dashboard goal", "learning")
        h = self.page(ME)
        self.assertIn('<div class="db-kpi-val">10<small> / 10</small></div>', h)                     # goal points
        for part in ("db-vb-yt", "Goals (cumulative)", "Month of the cycle", "Goals set", "Goals completed"):          # the goals trend: grouped columns with named axes and its two series
            self.assertIn(part, h, part)
        self.assertIn("<svg", h)                                                                      # the charts are drawn
        self.assertIn("db-g-needle", h)                                                                # the gauge meters
        self.assertNotIn("Points earned this cycle", h)                                                # the headline strip is gone
        s = store.goal_summary(ME)
        self.assertEqual(s["points"], 10)
        self.assertEqual(store.goal_breakdown(ME)["by_status"]["learning"], {"accepted": 1})

    def test_scope_switch_filters_the_dashboard_on_the_server_and_the_kpi_cards_have_no_meter(self):
        _earn(ME, MGR, "Dashboard goal", "learning")
        c = _login(ME)
        c.handle_event("nav_cosmonaut", "c_insights")

        def main():
            c.render()
            return c.last_rendered_regions["mainContentHtml"]
        h = main()
        for part in ("db-g-needle", "db-vb-col", 'aria-pressed="true"', "Overall cycle progress"):
            self.assertIn(part, h, part)
        self.assertNotIn("Badge scores", h)                                                            # on All the lower-left panel is the overall cycle progress ...
        ov = h.split("Overall cycle progress", 1)[1].split("Goals progress", 1)[0]
        for part in ("Learning", "Earning", "Contribution", "gp-gauge"):                               # ... with the three sections as separate rows
            self.assertIn(part, ov, part)
        for part in (">All<", ">Learning<", ">Earning<", ">Contribution<"):
            self.assertIn(part, h, part)                                                               # the four scope options on top
        self.assertEqual(h.count('class="db-g" role="img"'), 1)                                        # ONE gauge beside the monthly chart: All = Cycle progress
        pw = h.split('class="db-pw"', 1)[1].split("</ul>", 1)[0]                                       # All: the global gauge with its three sections under it
        for part in ("Learning", "Earning", "Contribution"):
            self.assertIn(part, pw, part)
        self.assertIn('aria-label="Cycle progress ', h)
        for part in ("Jul", "Aug", "Sep", "Oct", "Nov", "Dec"):
            self.assertIn(f'title="{part}">{part}</span>', h, part)                                     # the six months of the cycle
        self.assertNotIn("db-kpi-meter", h)                                                            # KPI cards carry no progress bar
        c.handle_event("set_dashboard_view", "scope=bogus")                                            # the server accepts only its own options
        c.handle_event("set_dashboard_view", "variant=points")
        self.assertEqual(c.dashboard_view, {"scope": "all", "scores": "all"})
        c.handle_event("set_dashboard_view", "scope=learning")
        h = main()
        self.assertEqual(h.count('class="db-g" role="img"'), 1)                                        # the gauge follows the scope
        self.assertIn('aria-label="Learning ', h)
        self.assertNotIn('aria-label="Cycle progress ', h)
        for part in ("Badge scores", "Badge progress", "Badges submitted", "Badges earned"):
            self.assertIn(part, h, part)                                                               # Learning: the badges
        c.handle_event("set_dashboard_view", "scope=earning")
        h = main()
        for part in ("Earning progress", "Earning indexes"):
            self.assertIn(part, h, part)                                                               # the badge scores give way to the section's own progress; the trend shows the indexes
        self.assertNotIn("Badge scores", h)
        c.handle_event("set_dashboard_view", "scope=contribution")
        h = main()
        self.assertIn("Contribution progress", h)
        self.assertIn("Contribution points", h)

    def test_the_monthly_chart_and_gauge_follow_the_scope(self):
        cid = store.get_effective_read_cycle_id()
        store.db.conn.execute(
            "INSERT INTO cosmonaut_goals (id, cosmonaut_id, category, title, status, created_at, updated_at, cycle_id, points, point_value, evaluated_at) "
            "VALUES ('g_month', ?, 'contribution', 'Monthly', 'accepted', '2026-07-01T00:00:00', '2026-08-10T00:00:00', ?, 2, 2, '2026-08-10T10:00:00')", (ME, cid))
        store.db.conn.commit()
        c = _login(ME)
        c.handle_event("nav_cosmonaut", "c_insights")
        c.handle_event("set_dashboard_view", "scope=contribution")
        c.render()
        h = c.last_rendered_regions["mainContentHtml"]
        self.assertEqual(h.count("<em>40%</em>"), 5)                                                   # 2 of the B1 target of 5 points: Aug to Dec (Dec = the gauge's figure)
        self.assertIn("<em>0%</em>", h)                                                                # July: nothing accepted yet
        self.assertIn("2 / 5 points", h)                                                               # the gauge shows the same section
        self.assertIn("Contribution: 40%", h)                                                          # tooltip
        self.assertNotIn("Learning: ", h)                                                              # only the chosen section is drawn
        c.handle_event("set_dashboard_view", "scope=all")
        c.render()
        h = c.last_rendered_regions["mainContentHtml"]
        for part in ("Learning: 0%", "Contribution: 40%", "db-chip"):
            self.assertIn(part, h, part)                                                               # All draws the sections together, with a legend

    def test_sample_bars_fill_only_the_not_yet_reached_may_june_july_in_demo_mode(self):
        from types import SimpleNamespace
        from starapp.cycle_progress import month_progress
        cycle = SimpleNamespace(id="sample_cycle", start_date="2027-04-01", end_date="2027-09-24", status="active")
        stars = {"band": "B1", "learning": {"target": 40, "pct": 50}, "earning": {"target": 0, "pct": None}, "contribution": {"target": 20, "pct": 20}}
        user = store.get_user_by_id(ME)
        real = month_progress(store, user, cycle, stars, ("learning", "contribution"), "2026-12-22")
        self.assertEqual([m["vals"]["learning"] for m in real], [50] + [None] * 5)                   # without demo mode the future months stay empty
        demo = month_progress(store, user, cycle, stars, ("learning", "contribution"), "2026-12-22", sample=True)
        self.assertEqual([m["state"] for m in demo], ["now", "sample", "sample", "sample", "future", "future"])      # Apr real; May, Jun, Jul sample; Aug, Sep empty
        self.assertEqual(demo[0]["vals"], real[0]["vals"])                                            # the real month is untouched
        samples = [m["vals"][k] for m in demo[1:4] for k in ("learning", "contribution")]
        self.assertTrue(all(25 <= v <= 95 for v in samples), samples)                                  # lows, highs and averages, not a wall of 100s
        self.assertGreater(len(set(samples)), 3, samples)                                              # they differ from month to month and section to section
        self.assertEqual(demo, month_progress(store, user, cycle, stars, ("learning", "contribution"), "2026-12-22", sample=True))      # repeatable

    def test_the_trend_follows_the_scope_and_the_dates_of_the_records(self):
        from starapp.cycle_progress import trend_series
        cid = store.get_effective_read_cycle_id()
        cycle, user = store.get_cycle(cid), store.get_user_by_id(ME)
        conn = store.db.conn
        for gid, status, created, evaluated, pts in (("g_t1", "accepted", "2026-07-10T09:00:00", "2026-08-10T09:00:00", 2), ("g_t2", "approved", "2026-09-05T09:00:00", "", 0)):
            conn.execute("INSERT INTO cosmonaut_goals (id, cosmonaut_id, category, title, status, created_at, updated_at, cycle_id, points, point_value, evaluated_at) "
                         "VALUES (?, ?, 'contribution', 'T', ?, ?, ?, ?, ?, 3, ?)", (gid, ME, status, created, created, cid, pts, evaluated))
        conn.execute("INSERT INTO pi_month_ratings (cycle_id, cosmonaut_id, month_no, rating, note, rated_by, rated_at) VALUES (?, ?, 2, 8, '', ?, '2026-08-30T09:00:00')", (cid, ME, MGR))
        conn.commit()
        today = "2026-12-22"
        con = trend_series(store, user, cycle, "contribution", today)
        by = {s["key"]: s["vals"] for s in con["series"]}
        self.assertEqual(by["set"], [3, 3, 6, 6, 6, 6])                                               # points set, cumulative: 3 in July, 3 more in September
        self.assertEqual(by["earned"], [0, 2, 2, 2, 2, 2])                                            # points earned, cumulative: 2 accepted in August
        self.assertEqual(con["unit"], "points")
        allg = trend_series(store, user, cycle, "all", today)
        self.assertEqual({s["key"]: s["vals"][1] for s in allg["series"]}, {"set": 1, "done": 1})      # goals set / completed by the end of August
        earn = trend_series(store, user, cycle, "earning", today)
        pi = next(s for s in earn["series"] if s["key"] == "PI")
        self.assertEqual(pi["vals"], [None, 80, None, None, None, None])                               # the manager's 8 / 10 in August, as a percentage
        self.assertEqual([s["key"] for s in earn["series"]], ["QI", "PI"])                             # a B1 is measured on two indexes only
        self.assertEqual(earn["vmax"], 100)
        learn = trend_series(store, user, cycle, "learning", today)
        self.assertEqual([s["key"] for s in learn["series"]], ["submitted", "earned"])
        c = _login(ME)
        c.handle_event("nav_cosmonaut", "c_insights")
        c.handle_event("set_dashboard_view", "scope=earning")
        c.render()
        h = c.last_rendered_regions["mainContentHtml"]
        self.assertIn("Quality Index: -", h)                                                          # a month without a rating is a gap, not a zero
        self.assertIn("Productivity Index: 80 %", h)

    def test_the_badge_score_filter_keeps_only_its_outcome(self):
        from starapp.views_dashboard import _scores_chart
        d = {"scores": [{"code": "P1", "title": "Passed", "pct": 90.0, "final": True, "pass": 75.0, "attempt": 1},
                        {"code": "B1", "title": "Below", "pct": 50.0, "final": True, "pass": 75.0, "attempt": 1},
                        {"code": "V1", "title": "Provisional", "pct": 80.0, "final": False, "pass": 75.0, "attempt": 1}]}
        for flt, shown, hidden in (("all", ("P1", "B1", "V1"), ()), ("passed", ("P1",), ("B1", "V1")), ("below", ("B1",), ("P1", "V1")), ("provisional", ("V1",), ("P1", "B1"))):
            h = _scores_chart(d, flt)
            for code in shown:
                self.assertIn(f">{code}</span>", h, (flt, code))
            for code in hidden:
                self.assertNotIn(f">{code}</span>", h, (flt, code))
        self.assertIn("is-prov", _scores_chart(d, "provisional"))                                      # provisional scores are hatched, not only tinted
        self.assertIn("No badge matches this filter.", _scores_chart({"scores": d["scores"][:1]}, "below"))

    def test_the_guardian_has_no_cosmonaut_dashboard(self):
        g = _login("guardian_1")
        g.handle_event("nav_cosmonaut", "c_insights")
        self.assertNotEqual(g.current_view, "c_insights")


if __name__ == "__main__":
    unittest.main()
