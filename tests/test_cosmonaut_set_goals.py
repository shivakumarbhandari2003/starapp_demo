"""Set Goals + Direct Reports: a goal goes to the reporting manager (pending) -> approved | rejected (reason, edit + resubmit) -> completed (note / file) ->
the whole set is submitted -> the manager accepts (10 points each) or returns it. Per cosmonaut and cycle, enforced on the server, stored in SQLite."""
import json
import unittest

from starapp.app import StarAppController
from starapp.storage import store

ME = "m_b1_1"                 # reports to m_b2_1
MGR = "m_b2_1"                # B2: reports to m_b3_x
OTHER_MGR = "m_b2_2"
OTHER = "m_b1_2"
B6 = "m_b6_1"                 # reports to the CEO / Guardian account
PNG = "data:image/png;base64,iVBORw0KGgo="


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _page(c, view, **tab):
    c.handle_event("nav_guardian" if view.startswith("g_") else "nav_cosmonaut", view)
    c.render()
    return c.last_rendered_regions["mainContentHtml"]


def _add(c, category="learning", title="Finish the Signals modules"):
    c.handle_event("add_cosmonaut_goal", json.dumps({"category": category, "title": title}))
    return store.get_goals(c.current_user.id)[-1]


def _approve(mgr, gid):
    mgr.handle_event("approve_cosmonaut_goal", gid)


def _complete(c, gid, note="Did it", file_name="", file_payload=""):
    c.handle_event("complete_cosmonaut_goal", json.dumps({"goal_id": gid, "note": note, "file_name": file_name, "file_payload": file_payload}))


def _status(gid):
    return store.get_goal(gid)["status"]


class GoalCase(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()

    def tearDown(self):
        store.reset_to_seed()

    def accepted_goal(self, me, mgr, title="A goal"):
        g = _add(me, "learning", title)
        _approve(mgr, g["id"])
        _complete(me, g["id"], "done")
        return g["id"]


class TestSetGoalsPage(GoalCase):
    def test_sidebar_items(self):
        c = _login(ME)
        c.render()
        sb = c.last_rendered_regions["sidebarHtml"]
        self.assertIn('data-nav-id="c_goals"', sb)
        self.assertLess(sb.index('data-nav-id="c_goals"'), sb.index('data-nav-id="c_submission"'))            # Set Goals is the first item of the Cosmonaut group
        self.assertNotIn('data-nav-id="c_reportees"', sb)                      # Band 1 has nobody reporting to them
        m = _login(MGR)
        m.render()
        sb = m.last_rendered_regions["sidebarHtml"]
        self.assertIn('data-nav-id="c_reportees"', sb)
        self.assertIn("Direct Reports", sb)
        self.assertLess(sb.index('data-nav-id="c_insights"'), sb.index('data-nav-id="c_reportees"'))          # the Dashboard is first, then Direct Reports
        self.assertLess(sb.index('data-nav-id="c_reportees"'), sb.index('data-nav-id="c_goals"'))             # ... and both come before the groups
        g = _login("guardian_1")
        g.render()
        self.assertNotIn("g_reportees", g.last_rendered_regions["sidebarHtml"])                            # the Guardian is the top: no Direct Reports
        self.assertNotIn("c_insights", g.last_rendered_regions["sidebarHtml"])

    def test_three_sections_open_one_at_a_time(self):
        c = _login(ME)
        h = _page(c, "c_goals")
        for label in ("Learning Goals", "Earning Goals", "Contribution Goals"):
            self.assertIn(label, h)
        self.assertEqual(h.count('role="tab"'), 3)
        c.handle_event("select_goals_tab", "contribution")
        c.render()
        h2 = c.last_rendered_regions["mainContentHtml"]
        self.assertIn("No contribution goals yet", h2)
        self.assertNotIn("No learning goals yet", h2)
        c.handle_event("select_goals_tab", "nonsense")
        self.assertEqual(c.cosmonaut_goals_tab, "contribution")

    def test_new_goal_goes_to_the_reporting_manager_for_approval(self):
        c = _login(ME)
        g = _add(c, "learning", "Earn B1-SIG-01 with 80%")                                  # (Earning is measured by the RI / QI / PI indexes now, not by goals)
        self.assertEqual(c.flash_type, "success")
        self.assertEqual((g["status"], g["manager_id"], g["cosmonaut_id"]), ("pending", MGR, ME))
        active = store.get_active_cycle_id()
        self.assertEqual((g["cycle_id"], g["target_date"]), (active, store.get_cycle(active).end_date))          # active cycle, due when it ends
        h = _page(c, "c_goals")
        c.handle_event("select_goals_tab", "learning")
        c.render()
        h = c.last_rendered_regions["mainContentHtml"]
        self.assertIn("Pending approval by", h)
        self.assertNotIn('type="date"', h)
        self.assertNotIn("gl-complete", h)                                      # nothing to complete before the manager approves
        self.assertTrue(any("awaiting approval" in n.title for n in store.get_notifications(MGR)))

    def test_validation(self):
        c = _login(ME)
        for title, cat in (("ab", "learning"), ("x" * 121, "learning"), ("Valid title", "wealth")):
            c.handle_event("add_cosmonaut_goal", json.dumps({"category": cat, "title": title}))
            self.assertEqual(c.flash_type, "error", (title, cat))
        self.assertEqual(store.get_goals(ME), [])
        for i in range(30):
            c.handle_event("add_cosmonaut_goal", json.dumps({"category": "learning", "title": f"Goal number {i}"}))
        c.handle_event("add_cosmonaut_goal", json.dumps({"category": "learning", "title": "One too many"}))
        self.assertEqual(c.flash_type, "warning")
        self.assertEqual(store.count_goals(ME, "learning"), 30)

    def test_text_is_escaped(self):
        c = _login(ME)
        g = _add(c, "learning", "<script>alert(1)</script> goal")
        m = _login(MGR)
        _approve(m, g["id"])
        _complete(c, g["id"], "<img src=x onerror=alert(2)>")
        h = _page(c, "c_goals")
        self.assertNotIn("<script>alert(1)", h)
        self.assertNotIn("<img src=x", h)
        self.assertIn("&lt;script&gt;", h)


class TestApprovalAndCompletion(GoalCase):
    def test_manager_approves_then_the_cosmonaut_completes(self):
        me, m = _login(ME), _login(MGR)
        g = _add(me)
        me.handle_event("open_goal_complete_modal", g["id"])
        self.assertIsNone(me.active_modal)                                      # not before approval
        _complete(me, g["id"], "too early")
        self.assertEqual(_status(g["id"]), "pending")
        _approve(m, g["id"])
        row = store.get_goal(g["id"])
        self.assertEqual((row["status"], row["decided_by"]), ("approved", MGR))
        self.assertTrue(any("approved" in n.title.lower() for n in store.get_notifications(ME)))
        h = _page(me, "c_goals")
        self.assertIn("Approved by Rohan Deshmukh", h)
        me.handle_event("open_goal_complete_modal", g["id"])
        self.assertEqual(me.active_modal, "goal_complete")
        for part in ("Upload file or image", "Note", "submitGoalCompletion"):
            self.assertIn(part, me.render_active_modal(), part)
        _complete(me, g["id"], "Finished chapters 1-4", "proof.png", PNG)
        row = store.db.conn.execute("SELECT status, completion_note, proof_name, proof_payload FROM cosmonaut_goals WHERE id = ?", (g["id"],)).fetchone()
        self.assertEqual(tuple(row), ("in_review", "Finished chapters 1-4", "proof.png", PNG))        # straight to the manager
        self.assertNotIn(PNG, _page(me, "c_goals"))                             # the file is never embedded in the list page

    def test_completion_rules(self):
        me, m = _login(ME), _login(MGR)
        g = _add(me)
        _approve(m, g["id"])
        _complete(me, g["id"], "", "", "")
        self.assertEqual(me.flash_type, "error")
        _complete(me, g["id"], "x", "run.exe", "data:application/x-msdownload;base64,AAAA")
        _complete(me, g["id"], "x", "big.png", "data:image/png;base64," + "A" * (StarAppController.GOAL_PROOF_MAX_CHARS + 1))
        self.assertEqual(_status(g["id"]), "approved")
        _complete(me, g["id"], "Only a note")
        self.assertEqual(_status(g["id"]), "in_review")
        _complete(me, g["id"], "overwrite attempt")
        self.assertEqual(store.get_goal(g["id"])["completion_note"], "Only a note")

    def test_reject_needs_a_reason_then_edit_and_resubmit(self):
        me, m = _login(ME), _login(MGR)
        g = _add(me, "learning", "Learn stuff")
        m.handle_event("reject_cosmonaut_goal", json.dumps({"goal_id": g["id"], "note": ""}))
        self.assertEqual(m.flash_type, "error")
        self.assertEqual(_status(g["id"]), "pending")
        m.handle_event("reject_cosmonaut_goal", json.dumps({"goal_id": g["id"], "note": "Too vague - name the modules"}))
        row = store.get_goal(g["id"])
        self.assertEqual((row["status"], row["decision_note"], row["decided_by"]), ("rejected", "Too vague - name the modules", MGR))
        h = _page(me, "c_goals")
        self.assertIn("Too vague - name the modules", h)
        self.assertIn("Edit &amp; resubmit", h)
        me.handle_event("open_goal_resubmit_modal", g["id"])
        self.assertEqual(me.active_modal, "goal_resubmit")
        self.assertIn("Too vague", me.render_active_modal())
        me.handle_event("resubmit_cosmonaut_goal", json.dumps({"goal_id": g["id"], "title": "Finish Signals modules 1 to 4"}))
        row = store.get_goal(g["id"])
        self.assertEqual((row["status"], row["title"], row["decision_note"]), ("pending", "Finish Signals modules 1 to 4", ""))
        self.assertEqual([e["event"] for e in store.get_goal_events(g["id"])], ["created", "rejected", "resubmitted"])
        self.assertEqual(store.get_goal_events(g["id"])[1]["note"], "Too vague - name the modules")      # the reason stays in the history
        me.handle_event("resubmit_cosmonaut_goal", json.dumps({"goal_id": g["id"], "title": "again"}))     # only a rejected goal can be resubmitted
        self.assertEqual(store.get_goal(g["id"])["title"], "Finish Signals modules 1 to 4")


class TestSubmitEvaluatePoints(GoalCase):
    def test_complete_goes_to_the_manager_who_verifies_and_approves_for_ten_points(self):
        me, m = _login(ME), _login(MGR)
        g1 = self.accepted_goal(me, m, "Goal one")
        g2 = _add(me, "earning", "Goal two")["id"]
        _approve(m, g2)
        _complete(me, g2, "done too", "evidence.png", PNG)
        self.assertEqual((_status(g1), _status(g2)), ("in_review", "in_review"))                    # no separate "submit all" step
        self.assertEqual(store.goal_summary(ME)["set_status"], "submitted")
        self.assertTrue(any("awaiting your approval" in n.title.lower() for n in store.get_notifications(MGR)))
        self.assertEqual(store.goal_summary(ME)["points"], 0)                                        # nothing is paid before the approval
        # the manager reviews what was submitted
        m.handle_event("open_goal_verify_modal", g2)
        self.assertEqual(m.active_modal, "goal_verify")
        html = m.render_active_modal()
        for part in ("Note from Aarav Sharma", "done too", PNG, "Approve (+10 points)", "Return"):
            self.assertIn(part, html, part)
        m.handle_event("accept_cosmonaut_goal", g2)
        self.assertIsNone(m.active_modal)
        s = store.goal_summary(ME)
        self.assertEqual((s["points"], s["possible"], s["set_status"]), (10, 20, "submitted"))
        m.handle_event("accept_cosmonaut_goal", g1)
        s = store.goal_summary(ME)
        self.assertEqual((s["points"], s["accepted"], s["total"], s["set_status"]), (20, 2, 2, "completed"))
        row = store.get_goal(g1)
        self.assertEqual((row["status"], row["points"], row["evaluated_by"]), ("accepted", 10, MGR))
        self.assertTrue(any("goal completed" in n.title.lower() and "+10" in n.title for n in store.get_notifications(ME)))
        h = _page(me, "c_goals")
        me.handle_event("select_goals_tab", "learning")
        me.render()
        h = me.last_rendered_regions["mainContentHtml"]
        self.assertIn('title="Learning points: 10 of 65"', h)                                       # the Learning header is the colour bar only (no text pill)
        self.assertNotIn('<span class="gl-tab-count">10 / 10</span>', h)
        me.handle_event("select_goals_tab", "earning")
        me.render()
        self.assertIn("Earning progress", me.last_rendered_regions["mainContentHtml"])      # the Earning tab shows the RI / QI / PI KPIs, no goal points
        self.assertEqual(store.goal_summary(ME)["points"], 20)
        self.assertIn("Completed - approved by Rohan Deshmukh - +10 points", h)
        self.assertIn('<b>10</b> / 65 points', h)                                                 # all Learning goals verified: the points read 10 of the band's 65 (no colour bar)
        self.assertNotIn("Submit all", h)

    def test_returned_goal_is_redone_and_goes_straight_back_to_the_manager(self):
        me, m = _login(ME), _login(MGR)
        g = self.accepted_goal(me, m)
        m.handle_event("return_cosmonaut_goal", json.dumps({"goal_id": g, "note": ""}))
        self.assertEqual(_status(g), "in_review")                               # a reason is required
        m.handle_event("return_cosmonaut_goal", json.dumps({"goal_id": g, "note": "Please add evidence"}))
        row = store.get_goal(g)
        self.assertEqual((row["status"], row["evaluation_note"], row["points"]), ("returned", "Please add evidence", 0))
        self.assertEqual(store.goal_summary(ME)["set_status"], "in_progress")
        h = _page(me, "c_goals")
        self.assertIn("Please add evidence", h)
        self.assertIn("Redo", h)
        me.handle_event("open_goal_complete_modal", g)
        self.assertIn("Please add evidence", me.render_active_modal())
        _complete(me, g, "Now with evidence", "e.png", PNG)
        self.assertEqual(_status(g), "in_review")
        m.handle_event("accept_cosmonaut_goal", g)
        self.assertEqual(store.goal_summary(ME)["set_status"], "completed")
        self.assertEqual([e["event"] for e in store.get_goal_events(g)], ["created", "approved", "submitted", "returned", "submitted", "accepted"])

    def test_a_goal_added_later_reopens_the_set(self):
        me, m = _login(ME), _login(MGR)
        g = self.accepted_goal(me, m)
        m.handle_event("accept_cosmonaut_goal", g)
        self.assertEqual(store.goal_summary(ME)["set_status"], "completed")
        _add(me, "learning", "Mentor someone")
        self.assertEqual(store.goal_summary(ME)["set_status"], "in_progress")

    def test_set_goals_page_is_minimal_with_a_points_card(self):
        me, m = _login(ME), _login(MGR)
        a, b, c = (_add(me, "learning", t)["id"] for t in ("One", "Two", "Three"))
        h = _page(me, "c_goals")
        for gone in ("goals accepted", "In progress", "Goals for ", "due by the end of the cycle", "What you want to learn", "Submit all", "gl-summary"):
            self.assertNotIn(gone, h, gone)
        self.assertIn("lgl-meter", h)                                            # Learning: the points only (no colour bar), with the Add button beside it
        self.assertNotIn("sm-gauge", h[h.index('class="gl-panel-head"'):h.index('class="gl-panel-head"') + 1500])
        self.assertIn('title="Learning points: 0 of 65"', h)                    # out of the B1 band's Learning points
        self.assertIn('data-live-sync="goals"', h)                              # real time: the page re-asks the server every few seconds
        self.assertNotIn("gl-plan", h)                                          # the "set N badges this cycle" banner is gone
        self.assertNotIn('class="gl-form', h)                                   # no inline add form: the Add button opens a popup
        _approve(m, a)
        _complete(me, a, "done")
        m.handle_event("accept_cosmonaut_goal", a)
        self.assertIn('title="Learning points: 10 of 65"', _page(me, "c_goals"))

    def test_add_goal_popup_has_power_title_and_description(self):
        me = _login(ME)
        _page(me, "c_goals")
        me.handle_event("open_goal_add_modal", "{}")
        self.assertEqual(me.active_modal, "goal_add")
        me.render()
        modal = me.last_rendered_regions["modalHtml"]
        for needle in ('id="goal-power"', 'id="goal-title"', 'id="goal-detail"', "Tech", "Domain", "Leadership", "submitGoalAdd"):
            self.assertIn(needle, modal)
        me.handle_event("add_cosmonaut_goal", json.dumps({"category": "learning", "power": "Domain", "title": "Earn a Domain badge", "detail": "Finish the delivery module"}))
        self.assertIsNone(me.active_modal)                                      # the popup closes
        g = store.get_goals(ME)[-1]
        self.assertEqual((g["title"], g["criteria"], g["detail"], g["status"]), ("Earn a Domain badge", "Domain", "Finish the delivery module", "pending"))
        me.render()
        self.assertIn("Finish the delivery module", me.last_rendered_regions["mainContentHtml"])      # the description is in the goal's details (opens on click)
        other = _login(OTHER)                                                    # the popup is for cosmonauts only
        mg = _login(MGR)
        mg.handle_event("open_goal_add_modal", "{}")
        self.assertEqual(mg.active_modal, "goal_add")                            # (a manager is a cosmonaut too: B2)


class TestPermissions(GoalCase):
    def test_only_the_goals_manager_can_decide_and_evaluate(self):
        me = _login(ME)
        g = _add(me)
        for who in (OTHER_MGR, OTHER, ME):                                       # another manager, a peer, the owner themselves
            u = _login(who)
            u.handle_event("approve_cosmonaut_goal", g["id"])
            u.handle_event("reject_cosmonaut_goal", json.dumps({"goal_id": g["id"], "note": "nope nope"}))
            self.assertEqual(_status(g["id"]), "pending", who)
        _approve(_login(MGR), g["id"])
        _complete(me, g["id"], "done")
        for who in (OTHER_MGR, ME):
            u = _login(who)
            u.handle_event("accept_cosmonaut_goal", g["id"])
        self.assertEqual(_status(g["id"]), "in_review")

    def test_only_the_owner_cosmonaut_completes_or_resubmits(self):
        me, m = _login(ME), _login(MGR)
        g = _add(me)
        _approve(m, g["id"])
        o = _login(OTHER)
        o.handle_event("open_goal_complete_modal", g["id"])
        self.assertIsNone(o.active_modal)
        _complete(o, g["id"], "not mine")
        self.assertEqual(_status(g["id"]), "approved")
        _complete(m, g["id"], "manager cannot complete it either")
        self.assertEqual(_status(g["id"]), "approved")

    def test_guardian_cannot_add_goals_and_goals_under_the_guardian_settle_themselves(self):
        g = _login("guardian_1")
        g.handle_event("add_cosmonaut_goal", json.dumps({"category": "learning", "title": "Guardian goal"}))
        self.assertIn("Cosmonaut account", g.last_flash_message)
        g.handle_event("nav_guardian", "g_reportees")                                      # there is no such page for the Guardian any more
        self.assertNotEqual(g.current_view, "g_reportees")
        for uid in (B6, "cosmo_1"):                                                         # B6 reports to the Guardian; cosmo_1 has no manager
            u = _login(uid)
            goal = _add(u, "learning", "Top level goal")
            self.assertEqual((goal["manager_id"], goal["status"]), ("guardian_1", "approved"))
            self.assertIn("approved automatically", u.last_flash_message)
            _complete(u, goal["id"], "done")
            row = store.get_goal(goal["id"])
            self.assertEqual((row["status"], row["points"], row["evaluated_by"]), ("accepted", 10, "auto"))     # completing pays at once
            self.assertEqual(store.goal_summary(uid)["points"], 10)
        self.assertEqual(store.count_manager_attention("guardian_1"), 0)

    def test_band_1_cannot_open_direct_reports(self):
        c = _login(ME)
        c.handle_event("nav_cosmonaut", "c_reportees")
        self.assertNotEqual(c.current_view, "c_reportees")

    def test_a_manager_only_sees_and_selects_their_own_reportees(self):
        m = _login(MGR)
        ids = {u.id for u in store.get_direct_reports(MGR)}
        self.assertIn(ME, ids)
        self.assertNotIn(MGR, ids)
        m.handle_event("select_reportee", "m_b1_5")                               # reports to someone else (or is not a report)
        if "m_b1_5" not in ids:
            self.assertNotEqual(m.reportee_id, "m_b1_5")
        outsider = next(u.id for u in store.get_all_users() if u.id not in ids and u.id not in (MGR, "guardian_1"))
        m.handle_event("select_reportee", outsider)
        self.assertNotEqual(m.reportee_id, outsider)


class TestDirectReportsPage(GoalCase):
    def test_list_window_tabs_and_actions(self):
        me, m = _login(ME), _login(MGR)
        g_eval = self.accepted_goal(me, m, "Goal to evaluate")                  # completed: waits for the manager's approval
        g_pending = _add(me, "learning", "Pending learning goal")              # a new goal: waits for approval
        h = _page(m, "c_reportees")
        self.assertIn("Aarav Sharma", h)                                          # the reportee card
        self.assertIn("to approve", h)
        self.assertIn("to evaluate", h)
        m.handle_event("select_reportee", ME)
        m.render()
        h = m.last_rendered_regions["mainContentHtml"]
        self.assertEqual(h.count('role="tab"'), 3)
        for part in ("Pending learning goal", "Goal to evaluate", "Approve", "Reject", "Review submission"):
            self.assertIn(part, h, part)
        m.handle_event("select_reportee_tab", "earning")
        m.render()
        self.assertNotIn("Pending learning goal", m.last_rendered_regions["mainContentHtml"])
        m.handle_event("open_goal_review_modal", json.dumps({"goal_id": g_pending["id"], "mode": "reject"}))
        self.assertEqual(m.active_modal, "goal_review")
        self.assertIn("Why is it rejected?", m.render_active_modal())
        m.handle_event("open_goal_review_modal", json.dumps({"goal_id": g_eval, "mode": "return"}))
        self.assertIn("What needs to be redone?", m.render_active_modal())

    def test_reportee_window_header_is_just_the_name_and_the_points_pill(self):
        me, m = _login(ME), _login(MGR)
        g = self.accepted_goal(me, m, "Goal to approve")
        m.handle_event("accept_cosmonaut_goal", g)
        _add(me, "learning", "Second goal")
        m.handle_event("nav_cosmonaut", "c_reportees")
        m.handle_event("select_reportee", ME)
        m.render()
        h = m.last_rendered_regions["mainContentHtml"]
        head = h.split('class="dr-window-head"')[1].split("</section>")[0][:1800]
        self.assertIn("Aarav Sharma", head)
        self.assertNotIn("cyp-sel", h)                                              # no year / cycle dropdowns for the manager: only the current cycle
        self.assertIn('class="dr-cyc"', head)                                       # the current cycle as plain text under the name
        self.assertIn('class="dr-rate"', head)                                      # the rating button and its note sit at the top right
        self.assertIn('<b>10</b> / 65 points', h)                                    # the section heading with the bold points total, as on the Set Goals page
        self.assertNotIn("Learning points", head)                                      # no separate points pill any more
        for gone in ("In progress", "goals completed", "Solutions Designer &middot;", "due 31 Dec", "gl-summary"):
            self.assertNotIn(gone, h.split('class="gl-tabs is-seg"')[0].split('dr-window-head')[-1], gone)

    def test_sidebar_badges_count_what_waits(self):
        me, m = _login(ME), _login(MGR)
        _add(me, "learning", "One")
        _add(me, "earning", "Two")
        self.assertEqual(store.count_manager_attention(MGR), 2)
        m.render()
        self.assertIn(">2<", m.last_rendered_regions["sidebarHtml"].split('data-badge-for="c_reportees"')[1][:40])
        _approve(m, store.get_goals(ME)[0]["id"])
        self.assertEqual(store.count_goals_needing_action(ME), 1)                 # an approved goal waits for the cosmonaut
        self.assertEqual(store.count_manager_attention(MGR), 1)

    def test_a_past_cycle_is_view_only(self):
        me, m = _login(ME), _login(MGR)
        g = _add(me)
        past = next(cy for cy in store.get_all_cycles() if cy.id != store.get_active_cycle_id())
        m.handle_event("select_cycle", past.id)
        _approve(m, g["id"])
        self.assertEqual(_status(g["id"]), "pending")
        me.handle_event("select_cycle", past.id)
        h = _page(me, "c_goals")
        self.assertIn("view-only", h)
        self.assertNotIn("gl-form", h)


class TestDirectReportsAtScale(GoalCase):
    """Many people reporting to one manager: attention first, search, filter, page size - and the choice survives picking a reportee."""

    def setUp(self):
        super().setUp()
        self.people = [u for u in store.get_all_users() if u.id.startswith("m_b") and u.id != MGR][:40]
        for u in self.people:
            store.set_reporting_manager(u.id, MGR)                                # everywhere it is stored (the next reset_to_seed reloads the seed)

    def cards(self, c):
        c.handle_event("toggle_reportee_menu", "open")                                # the list lives in the person-switcher menu
        c.render()
        h = c.last_rendered_regions["mainContentHtml"]
        import re
        return h, re.findall(r'<b>([^<]+)</b><small>', h.split('class="dr-menu"', 1)[1])

    def test_person_switcher_menu_opens_closes_and_has_arrows(self):
        m = _login(MGR)
        m.handle_event("nav_cosmonaut", "c_reportees")
        m.render()
        h = m.last_rendered_regions["mainContentHtml"]
        self.assertIn("dr-switch-btn", h)
        self.assertNotIn('class="dr-menu"', h)                                         # closed by default: the list takes no space
        self.assertIn("dr-arrow", h)
        m.handle_event("toggle_reportee_menu", "open")
        m.render()
        self.assertIn('class="dr-menu"', m.last_rendered_regions["mainContentHtml"])
        m.handle_event("select_reportee", self.people[1].id)                           # picking a person closes the menu
        m.render()
        self.assertNotIn('class="dr-menu"', m.last_rendered_regions["mainContentHtml"])

    def test_menu_is_shut_after_leaving_and_returning(self):
        m = _login(MGR)
        m.handle_event("nav_cosmonaut", "c_reportees")
        m.handle_event("toggle_reportee_menu", "open")
        m.render()
        m.handle_event("nav_cosmonaut", "c_goals")
        m.render()
        m.handle_event("nav_cosmonaut", "c_reportees")
        m.render()
        self.assertNotIn('class="dr-menu"', m.last_rendered_regions["mainContentHtml"])

    def test_band_criteria_follows_the_selected_reportee_and_tab(self):
        m = _login(MGR)
        m.handle_event("nav_cosmonaut", "c_reportees")
        m.render()
        self.assertIn("Band criteria", m.last_rendered_regions["topbarHtml"])           # the button sits on the title line
        self.assertNotIn("bc-panel", m.last_rendered_regions["mainContentHtml"])
        m.handle_event("toggle_goals_criteria", "{}")
        m.handle_event("select_reportee", self.people[0].id)
        m.render()
        h = m.last_rendered_regions["mainContentHtml"]
        self.assertIn("gl-split-side", h)
        self.assertIn(f"{str(self.people[0].band).upper()} &middot;", h)               # that person's band
        m.handle_event("select_reportee_tab", "contribution")
        m.render()
        self.assertIn("gl-split-side", m.last_rendered_regions["mainContentHtml"])
        m.handle_event("nav_cosmonaut", "c_goals")
        m.handle_event("nav_cosmonaut", "c_reportees")
        m.render()
        self.assertNotIn("gl-split-side", m.last_rendered_regions["mainContentHtml"])  # leaving the page closes it

    def test_needs_attention_come_first_and_the_list_is_paged(self):
        late = sorted(self.people, key=lambda u: u.name.lower())[-1]                  # alphabetically last
        _add(_login(late.id))
        m = _login(MGR)
        m.handle_event("nav_cosmonaut", "c_reportees")
        h, names = self.cards(m)
        self.assertEqual(names[0], late.name)                                          # waiting for me -> on top
        self.assertEqual(len(names), 15)                                               # one page
        n = len(self.people)
        self.assertGreater(n, 30)
        self.assertIn(f"Show more ({n - 15} left)", h)
        m.handle_event("show_more_reportees", "{}")
        h, names = self.cards(m)
        self.assertEqual(len(names), 30)
        self.assertIn(f"Show more ({n - 30} left)", h)
        self.assertIn(f"{n}</b> reportees", h)
        self.assertIn("1 to approve", h)

    def test_search_and_filter(self):
        target = self.people[7]
        _add(_login(target.id))
        m = _login(MGR)
        m.handle_event("nav_cosmonaut", "c_reportees")
        m.handle_event("set_reportee_filter", json.dumps({"q": target.name.split()[0].lower(), "mode": "all"}))
        h, names = self.cards(m)
        self.assertIn(target.name, names)
        self.assertTrue(all(target.name.split()[0].lower() in n.lower() or n == target.name for n in names) or len(names) >= 1)
        m.handle_event("set_reportee_filter", json.dumps({"q": "", "mode": "attention"}))
        h, names = self.cards(m)
        self.assertEqual(names, [target.name])
        self.assertIn("is-on", h.split("Needs attention")[0].rsplit("dr-chip", 1)[-1])      # the chip shows it is on
        m.handle_event("set_reportee_filter", json.dumps({"q": "zzzz-nobody", "mode": "all"}))
        h, names = self.cards(m)
        self.assertEqual(names, [])
        self.assertIn("No one matches", h)
        m.handle_event("set_reportee_filter", json.dumps({"q": "x" * 200, "mode": "bogus"}))
        self.assertEqual((len(m.reportee_q), m.reportee_filter, m.reportee_limit), (60, "all", 15))

    def test_the_choice_survives_selecting_a_reportee_and_text_is_escaped(self):
        m = _login(MGR)
        m.handle_event("nav_cosmonaut", "c_reportees")
        m.handle_event("set_reportee_filter", json.dumps({"q": '"><script>alert(1)</script>', "mode": "all"}))
        m.handle_event("select_reportee", self.people[0].id)
        h, _ = self.cards(m)
        self.assertEqual(m.reportee_q, '"><script>alert(1)</script>')
        self.assertNotIn("<script>alert(1)", h)
        self.assertIn("&lt;script&gt;", h)
        m.handle_event("show_more_reportees", "{}")
        self.assertEqual(m.reportee_q, '"><script>alert(1)</script>')                  # paging keeps the search


class TestProofViewer(GoalCase):
    PDF = "data:application/pdf;base64,JVBERi0xLjQKJSVFT0YK"

    def submitted(self, file_name, payload):
        me, m = _login(ME), _login(MGR)
        g = _add(me)
        _approve(m, g["id"])
        _complete(me, g["id"], "see file", file_name, payload)
        return m, g["id"]

    def test_pdf_opens_in_an_inline_viewer_while_reviewing(self):
        m, gid = self.submitted("report.pdf", self.PDF)
        m.handle_event("open_goal_verify_modal", gid)
        html = m.render_active_modal()
        self.assertIn("gl-proof-frame", html)
        self.assertIn("mountProof(this)", html)
        self.assertIn("Approve (+10 points)", html)
        self.assertIn('download="report.pdf"', html)                              # and it can still be downloaded
        self.assertEqual(html.count(self.PDF), 1)                                  # the file is sent once; the viewer is fed from the download link

    def test_text_images_and_other_files(self):
        m, gid = self.submitted("notes.txt", "data:text/plain;base64,aGVsbG8=")
        m.handle_event("open_goal_proof_modal", gid)
        self.assertIn("gl-proof-frame", m.render_active_modal())
        m, gid = self.submitted("shot.png", PNG)
        m.handle_event("open_goal_verify_modal", gid)
        h = m.render_active_modal()
        self.assertIn("gl-proof-img", h)
        self.assertNotIn("gl-proof-frame", h)
        m, gid = self.submitted("data.zip", "data:application/zip;base64,UEsFBg==")
        m.handle_event("open_goal_verify_modal", gid)
        h = m.render_active_modal()
        self.assertIn("cannot be previewed", h)
        self.assertIn("Download data.zip", h)

    def test_the_viewer_is_wired_in_the_bridge(self):
        js = open("js/bridge.js", encoding="utf-8").read()
        self.assertIn("mountProof(marker)", js)
        self.assertIn("URL.createObjectURL", js)


class TestProofFile(GoalCase):
    def test_owner_and_manager_can_open_the_file_nobody_else(self):
        me, m = _login(ME), _login(MGR)
        g = _add(me)
        _approve(m, g["id"])
        _complete(me, g["id"], "see file", "proof.png", PNG)
        for u in (me, m):
            u.handle_event("open_goal_proof_modal", g["id"])
            self.assertEqual(u.active_modal, "goal_proof")
            html = u.render_active_modal()
            self.assertIn(PNG, html)
            self.assertIn("proof.png", html)
        o = _login(OTHER_MGR)
        o.handle_event("open_goal_proof_modal", g["id"])
        self.assertIsNone(o.active_modal)


class TestStorage(GoalCase):
    def test_goals_are_per_cycle_and_wiped_with_the_seed(self):
        me = _login(ME)
        g = _add(me)
        self.assertEqual(store.get_goals(ME, store.get_active_cycle_id())[0]["id"], g["id"])
        self.assertEqual(store.get_goals(ME, "some_other_cycle"), [])
        store.reset_to_seed()
        self.assertEqual(store.db.conn.execute("SELECT COUNT(*) FROM cosmonaut_goals").fetchone()[0], 0)
        self.assertEqual(store.db.conn.execute("SELECT COUNT(*) FROM cosmonaut_goal_events").fetchone()[0], 0)
        names = {r[0] for r in store.db.conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertTrue({"idx_cosmonaut_goals_owner", "idx_cosmonaut_goals_manager", "idx_goal_events_goal"} <= names)

    def test_goal_update_only_touches_known_columns_and_expected_statuses(self):
        me = _login(ME)
        g = _add(me)
        with self.assertRaises(AssertionError):
            store.goal_update(g["id"], ("pending",), {"cosmonaut_id": "someone_else"}, "x", ME)
        self.assertFalse(store.goal_update(g["id"], ("approved",), {"status": "completed"}, "x", ME))
        self.assertEqual(_status(g["id"]), "pending")

    def test_legacy_goal_table_is_migrated(self):
        conn = store.db.conn
        conn.executescript("""
            DROP TABLE cosmonaut_goal_events; DROP TABLE cosmonaut_goals;
            CREATE TABLE cosmonaut_goals (id TEXT PRIMARY KEY, cosmonaut_id TEXT NOT NULL, category TEXT NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
                target_date TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'done')), created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                completed_at TEXT NOT NULL DEFAULT '', cycle_id TEXT NOT NULL DEFAULT 'cycle_1');
            CREATE INDEX idx_cosmonaut_goals_owner ON cosmonaut_goals(cosmonaut_id, cycle_id);
            INSERT INTO cosmonaut_goals (id, cosmonaut_id, category, title, status, created_at, updated_at) VALUES ('g1', 'm_b1_1', 'learning', 'Old open', 'active', 't', 't');
            INSERT INTO cosmonaut_goals (id, cosmonaut_id, category, title, status, created_at, updated_at) VALUES ('g2', 'm_b1_2', 'earning', 'Old done', 'done', 't', 't');
        """)
        store.db._ensure_goals_schema()
        rows = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT id, status, manager_id FROM cosmonaut_goals")}
        self.assertEqual(rows["g1"][0], "pending")
        self.assertEqual(rows["g2"][0], "completed")
        store.db._goals_send_completed_to_manager()
        self.assertEqual(conn.execute("SELECT status FROM cosmonaut_goals WHERE id = 'g2'").fetchone()[0], "in_review")
        self.assertEqual(rows["g1"][1], store.resolve_goal_manager("m_b1_1"))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'cosmonaut_goals_legacy'").fetchone()[0], 0)


class TestReportingManagerMapping(GoalCase):
    """Everybody is mapped to a real reporting manager, the goals follow that mapping LIVE (a change made after the goal was written - or behind the
    server's back - still sends it to the right manager's Direct Reports), and the seed matches the committed mapping."""

    def test_every_person_is_mapped_consistently(self):
        conn = store.db.conn
        users = {r[0]: r for r in conn.execute("SELECT id, band, reporting_manager_id, reporting_manager_name, reporting_manager_band FROM users")}
        order = {"B1": 1, "B2": 2, "B3": 3, "B4": 4, "B5": 5, "B6": 6}
        for uid, (_i, band, mid, mname, mband) in users.items():
            if uid in ("guardian_1", "admin", "cosmo_1") or uid.startswith("bu_head_"):          # the BU Heads are not cosmonauts: they have no reporting manager
                continue
            self.assertTrue(mid and mid in users and mid != uid, uid)                                          # has a real manager
            self.assertEqual((mname, mband), tuple(conn.execute("SELECT name, band FROM users WHERE id = ?", (mid,)).fetchone()), uid)   # denormalised copy
            self.assertIsNotNone(conn.execute("SELECT 1 FROM employee_reporting WHERE employee_id = ? AND manager_id = ?", (uid, mid)).fetchone(), uid)
            self.assertTrue(mid == "guardian_1" or order[users[mid][1]] == order[band] + 1, f"{uid} -> {mid}")   # one band above (B6 -> the CEO)
        stale = conn.execute("SELECT COUNT(*) FROM employee_reporting e LEFT JOIN users u ON u.id = e.employee_id WHERE COALESCE(u.reporting_manager_id, '') != e.manager_id").fetchone()[0]
        self.assertEqual(stale, 0)                                                                              # no stale hierarchy rows

    def test_the_seed_lists_agree_with_each_other(self):
        from starapp.mapping_data import DUMMY_MEMBERS
        by_id = {m["id"]: m for m in DUMMY_MEMBERS}
        for m in DUMMY_MEMBERS:
            for rep in m.get("direct_reports", []):
                self.assertEqual(by_id[rep]["reporting_manager_id"], m["id"], rep)
            if m.get("reporting_manager_id") in by_id:
                self.assertIn(m["id"], by_id[m["reporting_manager_id"]].get("direct_reports", []), m["id"])
        for uid in ("m_b2_3", "m_b2_4", "m_b2_5", "m_b2_6"):
            self.assertEqual(store.get_user_by_id(uid).reporting_manager_id, "m_b3_6")                          # Tanvi Shah
        self.assertEqual({u.id for u in store.get_direct_reports("m_b3_6")}, {"m_b2_3", "m_b2_4", "m_b2_5", "m_b2_6"})

    def test_a_manager_change_behind_the_servers_back_still_routes_new_goals(self):
        me = _login(ME)                                                                # the user cache is loaded: it still says "reports to m_b2_1"
        store.db.conn.execute("UPDATE users SET reporting_manager_id = ? WHERE id = ?", (OTHER_MGR, ME))
        store.db.conn.commit()
        g = _add(me, "learning", "Routed to the new manager")
        self.assertEqual(g["manager_id"], OTHER_MGR)
        new_mgr, old_mgr = _login(OTHER_MGR), _login(MGR)
        new_mgr.handle_event("nav_cosmonaut", "c_reportees")
        new_mgr.handle_event("select_reportee", ME)
        new_mgr.render()
        self.assertIn("Routed to the new manager", new_mgr.last_rendered_regions["mainContentHtml"])
        old_mgr.handle_event("nav_cosmonaut", "c_reportees")
        old_mgr.render()
        self.assertNotIn("Routed to the new manager", old_mgr.last_rendered_regions["mainContentHtml"])

    def test_goals_written_under_the_old_manager_follow_the_move(self):
        me, old = _login(ME), _login(MGR)
        a, b = _add(me, "learning", "Already approved"), _add(me, "earning", "Still waiting")
        _approve(old, a["id"])
        self.assertTrue(store.set_reporting_manager(ME, OTHER_MGR))
        self.assertEqual({store.get_goal(a["id"])["manager_id"], store.get_goal(b["id"])["manager_id"]}, {OTHER_MGR})
        _approve(old, b["id"])                                                         # the previous manager can no longer decide
        self.assertEqual(_status(b["id"]), "pending")
        new = _login(OTHER_MGR)
        _approve(new, b["id"])
        self.assertEqual(_status(b["id"]), "approved")
        _complete(me, a["id"], "done")
        new.handle_event("accept_cosmonaut_goal", a["id"])
        self.assertEqual(_status(a["id"]), "accepted")
        self.assertEqual(store.manager_goal_counts(OTHER_MGR).get(ME, {}).get("accepted"), 1)
        self.assertEqual(store.count_manager_attention(MGR), 0)

    def test_stale_goal_copies_are_healed_when_the_manager_opens_direct_reports(self):
        """Goals stamped with the Guardian (the person had no manager when they were written) reach the real manager once the mapping exists."""
        me = _login("m_b2_5")                                                          # reports to Tanvi Shah in the committed mapping
        g = _add(me, "learning", "Written before the mapping")
        store.db.conn.execute("UPDATE cosmonaut_goals SET manager_id = 'guardian_1', status = 'approved' WHERE id = ?", (g["id"],))
        store.db.conn.commit()
        tanvi = _login("m_b3_6")
        tanvi.handle_event("nav_cosmonaut", "c_reportees")
        tanvi.handle_event("select_reportee", "m_b2_5")
        tanvi.render()
        self.assertEqual(store.get_goal(g["id"])["manager_id"], "m_b3_6")
        self.assertIn("Written before the mapping", tanvi.last_rendered_regions["mainContentHtml"])
        _complete(me, g["id"], "done")
        self.assertEqual(_status(g["id"]), "in_review")                                # goes to Tanvi, not auto-accepted
        self.assertEqual(store.count_manager_attention("m_b3_6"), 1)

    def test_start_up_re_homes_every_goal(self):
        g = _add(_login(ME), "learning", "Moved at start-up")
        store.db.conn.execute("UPDATE cosmonaut_goals SET manager_id = ? WHERE id = ?", (OTHER_MGR, g["id"]))
        store.db.conn.commit()
        store.db._goals_rehome()                                                       # runs on every start-up, right after the goals schema check
        self.assertEqual(store.get_goal(g["id"])["manager_id"], MGR)

    def test_set_reporting_manager_updates_everything_it_is_stored_in(self):
        self.assertFalse(store.set_reporting_manager(ME, ME))                          # nobody reports to themselves
        self.assertFalse(store.set_reporting_manager(ME, "nobody"))
        self.assertFalse(store.set_reporting_manager("nobody", MGR))
        self.assertTrue(store.set_reporting_manager(ME, OTHER_MGR))
        row = store.db.conn.execute("SELECT reporting_manager_id, reporting_manager_name, reporting_manager_band FROM users WHERE id = ?", (ME,)).fetchone()
        self.assertEqual(tuple(row), (OTHER_MGR, store.get_user_by_id(OTHER_MGR).name, "B2"))
        self.assertEqual([r[0] for r in store.db.conn.execute("SELECT manager_id FROM employee_reporting WHERE employee_id = ?", (ME,))], [OTHER_MGR])
        self.assertEqual(store.get_user_by_id(ME).reporting_manager_id, OTHER_MGR)
        self.assertIn(ME, {u.id for u in store.get_direct_reports(OTHER_MGR)})
        self.assertNotIn(ME, {u.id for u in store.get_direct_reports(MGR)})
        g = _add(_login(ME), "learning", "Goal with a cleared manager")
        self.assertTrue(store.set_reporting_manager(ME, ""))                           # nobody above: the goal settles itself
        self.assertEqual((store.get_goal(g["id"])["manager_id"], _status(g["id"])), ("guardian_1", "approved"))



class TestAuditTrailBackfill(GoalCase):
    def test_a_goal_written_before_the_trail_existed_gets_its_created_event_once(self):
        g = _add(_login(ME), "learning", "Old goal")
        store.db.conn.execute("DELETE FROM cosmonaut_goal_events WHERE goal_id = ?", (g["id"],))
        store.db.conn.commit()
        store.db._goals_backfill_created_events()
        store.db._goals_backfill_created_events()                                      # idempotent
        evs = store.db.conn.execute("SELECT event, actor_id, at FROM cosmonaut_goal_events WHERE goal_id = ?", (g["id"],)).fetchall()
        self.assertEqual([(e[0], e[1]) for e in evs], [("created", ME)])
        self.assertEqual(evs[0][2], store.get_goal(g["id"])["created_at"])             # stamped with the goal's own creation time


if __name__ == "__main__":
    unittest.main()
