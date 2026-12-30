"""Contribution goals are picked from the Guardian's list (criteria, goal, points); the same one can be picked again and pays every time it is completed
and approved; only the Guardian edits the list, and cosmonauts see the change straight away."""
import json
import unittest

from starapp.app import StarAppController
from starapp.storage import store

ME = "m_b1_1"
MGR = "m_b2_1"
B6 = "m_b6_1"


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _approve(mgr, gid):
    mgr.handle_event("approve_cosmonaut_goal", gid)


def _complete(c, gid, note="Did it"):
    c.handle_event("complete_cosmonaut_goal", json.dumps({"goal_id": gid, "note": note, "file_name": "", "file_payload": ""}))


class TestContributionCatalog(unittest.TestCase):
    def clean(self):
        store.db.conn.execute("DELETE FROM contribution_catalog")                      # back to the 32 seeded goals, untouched
        store.db.conn.commit()
        store.db._seed_contribution_catalog()

    def setUp(self):
        store.reset_to_seed()
        self.clean()

    def tearDown(self):
        self.clean()
        store.reset_to_seed()

    def opt(self, name):
        return next(o for o in store.get_contribution_catalog(include_inactive=True) if o["name"] == name)

    def pick(self, me, *names):
        me.handle_event("add_contribution_goals", json.dumps({"ids": [self.opt(n)["id"] for n in names]}))

    def contribution_tab(self, c):
        c.handle_event("nav_cosmonaut", "c_goals")
        c.handle_event("select_goals_tab", "contribution")
        c.render()
        return c.last_rendered_regions["mainContentHtml"]

    def test_the_predefined_list_is_seeded_exactly(self):
        cat = store.get_contribution_catalog()
        self.assertEqual(len(cat), 32)
        by = {}
        for o in cat:
            by.setdefault(o["criteria"], []).append((o["name"], o["points"]))
        self.assertEqual([len(v) for v in by.values()], [10, 12, 10])
        self.assertEqual(list(by), ["Outcome Driven Capacity Enablement", "Sales Enablement", "Cost Deduction"])
        spot = {"Knowledge Sharing": 2, "Peer Learning": 1, "Workforce Planning": 8, "Deal Closure": 8, "RFP/RFI Support": 3, "Infrastructure Optimization": 8, "Effort Reduction": 3}
        for name, pts in spot.items():
            self.assertEqual(self.opt(name)["points"], pts, name)
        self.assertEqual(sum(o["points"] for o in cat), 127)
        store.db._seed_contribution_catalog()                                          # re-running never duplicates or overwrites
        self.assertEqual(len(store.get_contribution_catalog()), 32)

    def test_contribution_page_shows_everyone_with_taken_and_completed(self):
        g, me, m = _login("guardian_1"), _login(ME), _login(MGR)
        self.pick(me, "Knowledge Sharing", "Deal Closure", "Peer Learning")
        done = [x for x in store.get_goals(ME) if x["title"] in ("Knowledge Sharing", "Deal Closure")]
        for x in done:
            _approve(m, x["id"])
            _complete(me, x["id"])
            m.handle_event("accept_cosmonaut_goal", x["id"])
        g.handle_event("nav_guardian", "g_contribution")
        g.render()
        h = g.last_rendered_regions["mainContentHtml"]
        for gone in ("Contribution Module", "pays the points listed", "Untick a goal", "of 32 goals are available", "cc-group"):
            self.assertNotIn(gone, h, gone)                                          # the intro / eyebrow and the full list are not on this page
        self.assertIn("Saved Contributions", g.last_rendered_regions["topbarHtml"])      # the tools sit on the title's line
        for part in ("ID", "Name", "Band", "Required points", "Earned points", "Progress"):
            self.assertIn(part, h, part)
        row = [r for r in store.get_contribution_overview() if r["id"] == ME][0]
        self.assertEqual((row["band"], row["taken"], row["completed"]), ("B1", 3, 2))
        self.assertRegex(h, r'<td class="cc-id">emp\d+</td>')
        self.assertIn(f'<td class="cc-num">{row["points"]}</td>', h)                     # earned
        bands = {r["band"] for r in store.get_contribution_overview()}                  # every band is covered; people with nothing taken show 0 / 0
        self.assertEqual(bands, {"B1", "B2", "B3", "B4", "B5", "B6"})
        self.assertTrue(any(r["taken"] == 0 and r["completed"] == 0 for r in store.get_contribution_overview()))

    def test_band_filter_search_and_paging(self):
        g = _login("guardian_1")
        g.handle_event("nav_guardian", "g_contribution")
        g.render()
        h = g.last_rendered_regions["mainContentHtml"]
        self.assertEqual(h.count('class="cc-band"'), 25)                              # one page
        total = len(store.get_contribution_overview())
        self.assertIn(f"Show more ({total - 25} left)", h)
        g.handle_event("show_more_contributors", "{}")
        g.render()
        self.assertEqual(g.last_rendered_regions["mainContentHtml"].count('class="cc-band"'), min(50, total))
        g.handle_event("set_contribution_filter", json.dumps({"band": "B2", "q": ""}))
        g.render()
        h = g.last_rendered_regions["mainContentHtml"]
        self.assertEqual(h.count('class="cc-band"'), sum(1 for r in store.get_contribution_overview() if r["band"] == "B2"))
        self.assertNotIn('class="cc-band">B3<', h)
        g.handle_event("set_contribution_filter", json.dumps({"band": "all", "q": "aarav"}))
        g.render()
        self.assertIn("Aarav Sharma", g.last_rendered_regions["mainContentHtml"])
        g.handle_event("set_contribution_filter", json.dumps({"band": "all", "q": "zzz-nobody"}))
        g.render()
        self.assertIn("No one matches", g.last_rendered_regions["mainContentHtml"])
        g.handle_event("set_contribution_filter", json.dumps({"band": "BX", "q": "x" * 200}))
        self.assertEqual((g.contrib_band, len(g.contrib_q), g.contrib_limit), ("all", 60, 25))

    def test_saved_contributions_page_lists_everything_with_add_and_edit(self):
        g = _login("guardian_1")
        g.handle_event("nav_guardian", "g_contribution")
        g.handle_event("nav_guardian", "g_contribution_saved")
        self.assertEqual(g.current_view, "g_contribution_saved")
        g.render()
        h = g.last_rendered_regions["mainContentHtml"]
        for part in ("Outcome Driven Capacity Enablement", "Sales Enablement", "Cost Deduction", "Knowledge Sharing", "Workforce Planning", "Add contribution"):
            self.assertIn(part, h, part)
        self.assertEqual(h.count('type="checkbox"'), 32)
        self.assertEqual(h.count('class="btn-secondary cc-edit"'), 32)               # one Edit button per saved contribution
        for gone in ("Contribution Module", "pays the points listed"):
            self.assertNotIn(gone, h)
        g.handle_event("open_contribution_option_modal", "")
        self.assertEqual(g.active_modal, "contribution_option_modal")
        self.assertIn("Add a contribution", g.render_active_modal())
        oid = self.opt("Skill Development")["id"]
        g.handle_event("open_contribution_option_modal", oid)
        html = g.render_active_modal()
        for part in ("Edit contribution", "Skill Development", 'value="3"', "Available to cosmonauts", "Save changes"):
            self.assertIn(part, html, part)

    def test_edit_a_saved_contribution(self):
        g, me = _login("guardian_1"), _login(ME)
        self.pick(me, "Skill Development")                                              # picked at 3 points
        goal = store.get_goals(ME)[0]
        oid = self.opt("Skill Development")["id"]
        g.handle_event("save_contribution_option", json.dumps({"id": oid, "criteria": "Outcome Driven Capacity Enablement", "name": "Skill Development Programme", "points": 6, "active": True}))
        self.assertEqual(g.flash_type, "success")
        self.assertIsNone(g.active_modal)
        row = store.get_contribution_option(oid)
        self.assertEqual((row["name"], row["points"], row["active"]), ("Skill Development Programme", 6, 1))
        self.assertEqual((store.get_goal(goal["id"])["title"], store.get_goal(goal["id"])["point_value"]), ("Skill Development", 3))     # a goal already picked is untouched
        me.handle_event("open_contribution_picker", "{}")
        self.assertIn("Skill Development Programme", me.render_active_modal())
        g.handle_event("save_contribution_option", json.dumps({"id": oid, "criteria": "Outcome Driven Capacity Enablement", "name": "Peer Learning", "points": 6, "active": True}))
        self.assertEqual(g.flash_type, "warning")                                        # would duplicate another item
        g.handle_event("save_contribution_option", json.dumps({"id": oid, "criteria": "Outcome Driven Capacity Enablement", "name": "Skill Development Programme", "points": 6, "active": False}))
        self.assertEqual(store.get_contribution_option(oid)["active"], 0)
        g.handle_event("save_contribution_option", json.dumps({"id": "cc_missing", "criteria": "Valid", "name": "Valid name", "points": 3}))
        self.assertEqual(g.flash_type, "error")
        for who in (ME, MGR):                                                            # nobody else can open, edit or filter the Guardian pages
            u = _login(who)
            for action, payload in (("save_contribution_option", {"id": oid, "criteria": "Xxxxx", "name": "Hacked name", "points": 50}),
                                    ("open_contribution_option_modal", oid), ("set_contribution_filter", {"band": "B1"}), ("show_more_contributors", "{}")):
                u.handle_event(action, json.dumps(payload) if isinstance(payload, dict) else payload)
            self.assertNotEqual(u.active_modal, "contribution_option_modal")
        self.assertEqual(store.get_contribution_option(oid)["points"], 6)

    def test_only_the_guardian_adds_or_switches_goals(self):
        g = _login("guardian_1")
        g.handle_event("save_contribution_option", json.dumps({"criteria": "Sales Enablement", "name": "Webinar Hosting", "points": 4}))
        self.assertEqual(g.flash_type, "success")
        new = self.opt("Webinar Hosting")
        self.assertEqual((new["criteria"], new["points"], new["active"], new["created_by"]), ("Sales Enablement", 4, 1, "guardian_1"))
        g.handle_event("save_contribution_option", json.dumps({"criteria": "sales enablement", "name": "webinar hosting", "points": 9}))
        self.assertEqual(g.flash_type, "warning")                                       # duplicates (any case) are refused
        for bad in ({"criteria": "ab", "name": "Valid name", "points": 3}, {"criteria": "Valid", "name": "Valid name", "points": 0},
                    {"criteria": "Valid", "name": "Valid name", "points": 99}, {"criteria": "Valid", "name": "Valid name", "points": "x"}):
            g.handle_event("save_contribution_option", json.dumps(bad))
            self.assertEqual(g.flash_type, "error", bad)
        self.assertEqual(len(store.get_contribution_catalog()), 33)
        for who in (ME, MGR, B6):
            u = _login(who)
            u.handle_event("save_contribution_option", json.dumps({"criteria": "Sales Enablement", "name": "Hacked", "points": 50}))
            u.handle_event("toggle_contribution_option", new["id"])
        self.assertEqual(len(store.get_contribution_catalog()), 33)
        self.assertEqual(self.opt("Webinar Hosting")["active"], 1)
        g.handle_event("toggle_contribution_option", new["id"])
        self.assertEqual(self.opt("Webinar Hosting")["active"], 0)

    def test_a_new_goal_reaches_cosmonauts_and_a_switched_off_one_disappears(self):
        g, me = _login("guardian_1"), _login(ME)
        g.handle_event("save_contribution_option", json.dumps({"criteria": "Brand New Criteria", "name": "Podcast Guest", "points": 6}))
        me.handle_event("open_contribution_picker", "{}")
        self.assertEqual(me.active_modal, "contribution_picker")
        html = me.render_active_modal()
        self.assertIn("Brand New Criteria", html)
        self.assertIn("Podcast Guest", html)
        self.assertEqual(html.count('name="opt"'), 33)
        g.handle_event("toggle_contribution_option", self.opt("Podcast Guest")["id"])
        self.assertNotIn("Podcast Guest", me.render_active_modal())
        self.pick(me, "Podcast Guest")                                                   # a hand-made request for a hidden goal is refused
        self.assertEqual(store.get_goals(ME), [])

    def test_cosmonaut_picks_goals_they_go_to_the_manager_with_the_listed_points(self):
        me = _login(ME)
        h = self.contribution_tab(me)
        self.assertIn("Add contribution", h)
        self.assertNotIn("gl-form", h)                                                  # no free-text box for contributions
        self.assertIn("No contribution goals yet", h)
        me.handle_event("open_contribution_picker", "{}")
        modal = me.render_active_modal()
        self.assertEqual(modal.count('type="checkbox"'), 32)
        self.assertIn("Cost Deduction", modal)
        self.pick(me, "Knowledge Sharing", "Workforce Planning")
        self.assertEqual(me.flash_type, "success")
        self.assertIsNone(me.active_modal)
        goals = {g["title"]: g for g in store.get_goals(ME)}
        self.assertEqual({k: (v["status"], v["category"], v["point_value"], v["criteria"], v["manager_id"]) for k, v in goals.items()},
                         {"Knowledge Sharing": ("pending", "contribution", 2, "Outcome Driven Capacity Enablement", MGR),
                          "Workforce Planning": ("pending", "contribution", 8, "Outcome Driven Capacity Enablement", MGR)})
        self.assertTrue(all(g["catalog_id"] for g in goals.values()))
        self.assertTrue(any("Contribution goals awaiting approval" in n.title for n in store.get_notifications(MGR)))
        h = self.contribution_tab(me)
        self.assertIn("Knowledge Sharing", h)
        self.assertIn("Outcome Driven Capacity Enablement", h)                          # grouped by criteria
        self.assertIn("cg-parent", h)                                                    # the connected-dot tree: a parent per criteria
        self.assertIn("ctb-node", h)                                                     # one node per goal on the section's tree
        self.assertIn("ctb-elb", h)
        self.assertIn('8 points', h)
        self.assertIn('<span class="ctb-sv">0 / 10 points</span>', h)                    # the group's points
        self.assertIn('<b>0</b> / 5 points', h)                                           # the header total: out of the B1 band's Contribution points

    def test_approved_completed_and_paid_the_listed_points_again_and_again(self):
        me, m = _login(ME), _login(MGR)
        self.pick(me, "Workforce Planning")
        gid = store.get_goals(ME)[0]["id"]
        _approve(m, gid)
        _complete(me, gid, "Planned the headcount")
        self.assertEqual(store.goal_summary(ME)["points"], 0)
        m.handle_event("open_goal_verify_modal", gid)
        self.assertIn("Approve (+8 points)", m.render_active_modal())
        m.handle_event("accept_cosmonaut_goal", gid)
        row = store.get_goal(gid)
        self.assertEqual((row["status"], row["points"], row["point_value"]), ("accepted", 8, 8))
        self.assertTrue(any("+8" in n.title for n in store.get_notifications(ME)))
        for _ in range(2):                                                               # the very same task, again and again: every completion pays
            self.pick(me, "Workforce Planning")
        again = [g for g in store.get_goals(ME) if g["status"] == "pending"]
        self.assertEqual(len(again), 2)
        for g in again:
            _approve(m, g["id"])
            _complete(me, g["id"], "again")
            m.handle_event("accept_cosmonaut_goal", g["id"])
        s = store.goal_summary(ME)
        self.assertEqual((s["points"], s["possible"], s["accepted"], s["set_status"]), (24, 24, 3, "completed"))
        me.handle_event("open_contribution_picker", "{}")
        self.assertIn("picked 3x", me.render_active_modal())

    def test_points_are_a_snapshot_and_mix_with_learning_goals(self):
        me, m = _login(ME), _login(MGR)
        self.pick(me, "Peer Learning")
        goal = store.get_goals(ME)[0]
        store.db.conn.execute("UPDATE contribution_catalog SET points = 50 WHERE name = 'Peer Learning'")
        store.db.conn.commit()
        _approve(m, goal["id"])
        _complete(me, goal["id"], "ok")
        m.handle_event("accept_cosmonaut_goal", goal["id"])
        self.assertEqual(store.get_goal(goal["id"])["points"], 1)                        # a later change in the list does not touch a goal already picked
        me.handle_event("add_cosmonaut_goal", json.dumps({"category": "learning", "title": "Learn something"}))
        learn = [g for g in store.get_goals(ME) if g["category"] == "learning"][0]
        self.assertEqual(learn["point_value"], 10)
        s = store.goal_summary(ME)
        self.assertEqual((s["points"], s["possible"]), (1, 11))

    def test_free_text_contribution_and_bad_picks_are_refused(self):
        me = _login(ME)
        me.handle_event("add_cosmonaut_goal", json.dumps({"category": "contribution", "title": "Made up contribution"}))
        self.assertEqual(store.get_goals(ME), [])
        for ids in ([], ["cc_nope"], ["cc_001", "cc_nope"]):
            me.handle_event("add_contribution_goals", json.dumps({"ids": ids}))
            self.assertEqual(me.flash_type, "error", ids)
        self.assertEqual(store.get_goals(ME), [])
        g = _login("guardian_1")
        g.handle_event("add_contribution_goals", json.dumps({"ids": ["cc_001"]}))         # the Guardian does not set goals
        self.assertEqual(store.db.conn.execute("SELECT COUNT(*) FROM cosmonaut_goals").fetchone()[0], 0)

    def test_a_rejected_contribution_goal_is_resubmitted_without_renaming(self):
        me, m = _login(ME), _login(MGR)
        self.pick(me, "Technical Mentoring")
        gid = store.get_goals(ME)[0]["id"]
        m.handle_event("reject_cosmonaut_goal", json.dumps({"goal_id": gid, "note": "Not this cycle"}))
        me.handle_event("open_goal_resubmit_modal", gid)
        self.assertIn("readonly", me.render_active_modal())
        me.handle_event("resubmit_cosmonaut_goal", json.dumps({"goal_id": gid, "title": "Renamed by hand"}))
        row = store.get_goal(gid)
        self.assertEqual((row["status"], row["title"], row["point_value"]), ("pending", "Technical Mentoring", 3))

    def test_a_past_cycle_has_no_add_button(self):
        me = _login(ME)
        past = next(cy for cy in store.get_all_cycles() if cy.id != store.get_active_cycle_id())
        me.handle_event("select_cycle", past.id)
        self.assertNotIn("Add contribution", self.contribution_tab(me))
        me.handle_event("open_contribution_picker", "{}")
        self.assertIsNone(me.active_modal)

    def test_new_picks_land_under_their_own_criteria_node(self):
        g, me = _login("guardian_1"), _login(ME)
        self.pick(me, "Knowledge Sharing", "Deal Closure")
        g.handle_event("save_contribution_option", json.dumps({"criteria": "Brand New Criteria", "name": "Podcast Guest", "points": 6}))
        self.pick(me, "Podcast Guest", "Peer Learning")
        h = self.contribution_tab(me)
        parents = h.split('class="ctb-sec cg-parent"')[1:]
        self.assertEqual(len(parents), 3)                                                # Outcome Driven..., Sales Enablement, Brand New Criteria
        titles = [p.split('role="heading" aria-level="4">')[1].split("<")[0] for p in parents]
        self.assertEqual(titles, ["Outcome Driven Capacity Enablement", "Sales Enablement", "Brand New Criteria"])
        outcome, sales, new = parents
        self.assertIn("Knowledge Sharing", outcome)
        self.assertIn("Peer Learning", outcome)
        self.assertNotIn("Deal Closure", outcome)
        self.assertIn("Deal Closure", sales)
        self.assertIn("Podcast Guest", new)
        self.assertEqual(len(outcome.split('class="ctb-node')) - 1, 2)

    def test_the_database_keeps_contribution_goals_well_structured_and_indexed(self):
        me = _login(ME)
        self.pick(me, "Workforce Planning")
        row = store.db.conn.execute("SELECT category, criteria, catalog_id, point_value, detail FROM cosmonaut_goals").fetchone()
        self.assertEqual(tuple(row), ("contribution", "Outcome Driven Capacity Enablement", self.opt("Workforce Planning")["id"], 8, ""))
        names = {r[0] for r in store.db.conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertTrue({"idx_cosmonaut_goals_category", "idx_cosmonaut_goals_catalog", "idx_contribution_catalog_order"} <= names)
        plan = " ".join(r[3] for r in store.db.conn.execute(
            "EXPLAIN QUERY PLAN SELECT cosmonaut_id, COUNT(*), SUM(CASE WHEN status = 'accepted' THEN 1 ELSE 0 END) FROM cosmonaut_goals WHERE category = 'contribution' AND cycle_id = 'cycle_1' GROUP BY cosmonaut_id"))
        self.assertIn("idx_cosmonaut_goals_category", plan)                              # the Guardian's overview does not scan the table
        # a table from before the `criteria` column keeps its goals: criteria is back-filled from detail
        store.db.conn.execute("UPDATE cosmonaut_goals SET criteria = '', detail = 'Old criteria text'")
        store.db.conn.commit()
        store.db._ensure_goals_schema()
        self.assertEqual(store.db.conn.execute("SELECT criteria FROM cosmonaut_goals").fetchone()[0], "Old criteria text")

    def test_the_same_contribution_can_be_added_several_times_at_once(self):
        me, m = _login(ME), _login(MGR)
        po = self.opt("Process Optimization")["id"]
        me.handle_event("add_contribution_goals", json.dumps({"items": [{"id": po, "qty": 2}, {"id": self.opt("Peer Learning")["id"], "qty": 1}]}))
        self.assertEqual(me.flash_type, "success")
        self.assertIn("3 contribution goals", me.last_flash_message)
        goals = store.get_goals(ME)
        self.assertEqual(sorted(g["title"] for g in goals), ["Peer Learning", "Process Optimization", "Process Optimization"])
        self.assertEqual(len({g["id"] for g in goals}), 3)
        self.assertTrue(all(g["status"] == "pending" for g in goals))
        self.assertEqual(sum(g["point_value"] for g in goals), 5 + 5 + 1)                # each time is worth the listed points
        h = self.contribution_tab(me)
        self.assertIn("Time 1 of 2", h)
        self.assertIn("Time 2 of 2", h)
        self.assertEqual(h.count("Time 1 of"), 1)                                         # a single pick (Peer Learning) shows no counter
        # each time is approved, completed and paid on its own
        twice = [g for g in goals if g["title"] == "Process Optimization"]
        for g in twice:
            _approve(m, g["id"])
        _complete(me, twice[0]["id"], "first time")
        m.handle_event("accept_cosmonaut_goal", twice[0]["id"])
        s = store.goal_summary(ME)
        self.assertEqual((s["points"], s["possible"], s["accepted"]), (5, 11, 1))
        _complete(me, twice[1]["id"], "second time")
        m.handle_event("accept_cosmonaut_goal", twice[1]["id"])
        self.assertEqual(store.goal_summary(ME)["points"], 10)
        row = [r for r in store.get_contribution_overview() if r["id"] == ME][0]
        self.assertEqual((row["taken"], row["completed"]), (3, 2))                        # the Guardian's table counts every time
        me.handle_event("open_contribution_picker", "{}")
        self.assertIn("picked 2x", me.render_active_modal())

    def test_picker_has_a_times_stepper_and_validates_the_quantity(self):
        me = _login(ME)
        me.handle_event("open_contribution_picker", "{}")
        html = me.render_active_modal()
        self.assertEqual(html.count('name="qty"'), 32)
        self.assertIn("stepContributionQty", html)
        self.assertIn("items:items", html)
        po = self.opt("Process Optimization")["id"]
        for bad in (0, 11, "x", -1):
            me.handle_event("add_contribution_goals", json.dumps({"items": [{"id": po, "qty": bad}]}))
            self.assertEqual(me.flash_type, "error", bad)
        self.assertEqual(store.get_goals(ME), [])
        me.handle_event("add_contribution_goals", json.dumps({"items": [{"id": po, "qty": 10}, {"id": self.opt("Peer Learning")["id"], "qty": 10}, {"id": self.opt("Case Studies")["id"], "qty": 10}]}))
        self.assertEqual(me.flash_type, "success")                                       # 30 is the limit per cycle
        me.handle_event("add_contribution_goals", json.dumps({"items": [{"id": po, "qty": 1}]}))
        self.assertEqual(me.flash_type, "warning")
        self.assertEqual(store.count_goals(ME, "contribution"), 30)
        js = open("js/bridge.js", encoding="utf-8").read()
        self.assertIn("stepContributionQty(btn, delta)", js)

    def test_manager_window_shows_goals_on_the_connected_dot_tree_by_criteria(self):
        me, m = _login(ME), _login(MGR)
        me.handle_event("add_contribution_goals", json.dumps({"items": [{"id": self.opt("Process Optimization")["id"], "qty": 2}, {"id": self.opt("Knowledge Sharing")["id"], "qty": 1}]}))
        ks = [g for g in store.get_goals(ME) if g["title"] == "Knowledge Sharing"][0]
        _approve(m, ks["id"])
        _complete(me, ks["id"], "shared")
        m.handle_event("nav_cosmonaut", "c_reportees")
        m.handle_event("select_reportee", ME)
        m.handle_event("select_reportee_tab", "contribution")
        m.render()
        h = m.last_rendered_regions["mainContentHtml"]
        parents = h.split('class="ctb-sec cg-parent"')[1:]
        self.assertEqual([p.split('aria-level="4">')[1].split("<")[0] for p in parents], ["Outcome Driven Capacity Enablement", "Cost Deduction"])
        outcome, cost = parents
        self.assertEqual(len(cost.split('class="ctb-node')) - 1, 2)           # two times of Process Optimization on the tree
        self.assertIn("Time 1 of 2", cost)
        self.assertIn("Time 2 of 2", cost)
        self.assertEqual(cost.count("Approve</span>"), 2)                                    # pending: Approve + Reject on each
        self.assertEqual(cost.count("Reject</span>"), 2)
        self.assertIn("Review submission", outcome)                                           # submitted: one Review submission button
        self.assertIn('<b>1</b> to review', outcome)
        self.assertIn('<b>2</b> to review', cost)
        for gone in ("gl-item is-", "gl-state"):
            self.assertNotIn(gone, h.split('class="gl-tabs is-seg"')[1])                      # no flat rows any more
        m.handle_event("select_reportee_tab", "learning")                                    # Learning / Earning: one parent card for the section
        me.handle_event("add_cosmonaut_goal", json.dumps({"category": "learning", "title": "Read the DSP handbook"}))
        m.render()
        h = m.last_rendered_regions["mainContentHtml"]
        self.assertEqual(h.count('<details class="lgl-group"'), 1)                          # Learning: one Power group (the Learning goals are grouped by Power, not by criteria)
        self.assertIn("Learning Goals", h)
        self.assertIn("Read the DSP handbook", h)

    def test_the_bridge_updates_the_picker_summary(self):
        js = open("js/bridge.js", encoding="utf-8").read()
        self.assertIn("updateContributionPick(form)", js)


if __name__ == "__main__":
    unittest.main()
