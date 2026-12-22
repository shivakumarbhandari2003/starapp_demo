"""Badges page = Badges | Capabilities tabs. The Capabilities tab is an expandable Powers -> Power -> Capability -> Skill -> Badge map built only from the badges
visible to the cosmonaut: earned (certified by the Guardian, any cycle) and allotted-but-not-earned (dotted, only while their cycle is not closed)."""
import unittest
from types import SimpleNamespace

from starapp.app import StarAppController
from starapp.capabilities import build_capability_map
from starapp.storage import store
from starapp.views_capabilities import render_capability_map

UID = "m_b1_1"


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _login_on_map(uid):
    """Signs in (lands on the Badges tab) and opens the Capabilities tab."""
    c = _login(uid)
    c.handle_event("nav_cosmonaut", "c_submission")          # the landing page is the Dashboard; the map lives on the Badges page
    c.handle_event("select_badges_tab", "capabilities")
    return c


def _find(node, node_id):
    if node["id"] == node_id:
        return node
    for c in node["children"]:
        hit = _find(c, node_id)
        if hit:
            return hit
    return None


class CapabilityCase(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.cid = store.get_active_cycle_id()
        for table in ("badge_timelines", "assessment_marksheets", "project_submissions"):
            store.db.conn.execute(f"DELETE FROM {table} WHERE cosmonaut_id = ?", (UID,))
        store.db.conn.commit()
        # three published badges with three DIFFERENT power / capability / skill paths, whatever the seed holds
        paths = [("Domain", "Data & Machine", "Hardware"), ("Tech", "Reasoning", "Predictive"), ("Domain", "Action", "Agents")]
        rows = store.db.conn.execute("SELECT id, title FROM badges ORDER BY id LIMIT 3").fetchall()
        self.assertEqual(len(rows), 3)
        self.badges = []
        for r, (pw, cap, sk) in zip(rows, paths):
            store.db.conn.execute("UPDATE badges SET is_published = 1 WHERE id = ?", (r["id"],))
            store.db.conn.execute("INSERT INTO badge_powers (badge_id, power_name) VALUES (?, ?) ON CONFLICT(badge_id) DO UPDATE SET power_name = excluded.power_name", (r["id"], pw))
            store.db.conn.execute("INSERT INTO badge_capabilities (badge_id, capability_name, is_custom) VALUES (?, ?, 0) ON CONFLICT(badge_id) DO UPDATE SET capability_name = excluded.capability_name", (r["id"], cap))
            store.db.conn.execute("INSERT INTO badge_skills (badge_id, skill_name, is_custom) VALUES (?, ?, 0) ON CONFLICT(badge_id) DO UPDATE SET skill_name = excluded.skill_name", (r["id"], sk))
            self.badges.append(SimpleNamespace(id=r["id"], title=r["title"], power=pw, capability=cap, skill=sk))
        store.db.conn.commit()

    def tearDown(self):
        store.reset_to_seed()

    def timeline(self, badge, status, cycle=None):
        store.db.conn.execute("INSERT INTO badge_timelines (badge_id, cosmonaut_id, status, cycle_id, actual_award_date, expected_award_date) VALUES (?, ?, ?, ?, ?, ?)",
                              (badge.id, UID, status, cycle or self.cid, "2026-11-30" if status == "completed" else "", "2026-12-20"))
        store.db.conn.commit()


class TestCapabilityData(CapabilityCase):
    def test_earned_and_allotted_badges_form_the_tree_and_nothing_else_does(self):
        a, b, c = self.badges[:3]
        self.timeline(a, "completed")
        self.timeline(b, "active")                                                   # allotted, not earned yet -> dotted
        m = build_capability_map(store, UID)                                         # c is not allotted to this person -> not in the map
        self.assertEqual((m["summary"]["badges_earned"], m["summary"]["badges_pending"]), (1, 1))
        leaf_a = _find(m["root"], f"b:{a.id}")
        leaf_b = _find(m["root"], f"b:{b.id}")
        self.assertEqual(leaf_a["badge"]["state"], "earned")
        self.assertEqual(leaf_b["badge"]["state"], "pending")
        self.assertIsNone(_find(m["root"], f"b:{c.id}"))
        chain = [f"p:{a.power}", f"c:{a.power}|{a.capability}", f"s:{a.power}|{a.capability}|{a.skill}", f"b:{a.id}"]
        node = m["root"]
        for node_id in chain:                                                         # Powers -> power -> capability -> skill -> badge
            node = next(ch for ch in node["children"] if ch["id"] == node_id)
        self.assertEqual(node["kind"], "badge")

    def test_a_pending_branch_is_dotted_and_an_earned_one_is_solid(self):
        a, b = self.badges[:2]
        self.timeline(a, "completed")
        self.timeline(b, "active")
        m = build_capability_map(store, UID)
        sk_a = _find(m["root"], f"s:{a.power}|{a.capability}|{a.skill}")
        sk_b = _find(m["root"], f"s:{b.power}|{b.capability}|{b.skill}")
        self.assertEqual((sk_a["earned"], sk_a["pending"]), (1, 0))
        self.assertEqual((sk_b["earned"], sk_b["pending"]), (0, 1))
        html = render_capability_map(m, "Test")
        self.assertIn("kind-skill", html)
        self.assertIn("is-pending", html)
        self.assertIn("is-earned", html)

    def test_earned_badges_of_a_closed_cycle_stay_but_unearned_ones_of_it_do_not(self):
        a, b = self.badges[:2]
        self.timeline(a, "completed", cycle="cycle_0")
        self.timeline(b, "active", cycle="cycle_0")                                  # allotted in the closed cycle and never earned: not a future badge
        m = build_capability_map(store, UID)
        self.assertEqual((m["summary"]["badges_earned"], m["summary"]["badges_pending"]), (1, 0))
        self.assertIsNone(_find(m["root"], f"b:{b.id}"))

    def test_a_person_with_no_badges_has_an_empty_map(self):
        m = build_capability_map(store, UID)
        self.assertTrue(m["empty"])
        self.assertEqual(m["summary"]["badges_earned"], 0)
        self.assertIn("starts with your first badge", render_capability_map(m))

    def test_the_renderer_draws_any_future_node_kind_and_depth(self):
        node = lambda i, k, kids=(), **kw: {"id": i, "kind": k, "label": i, "earned": 1, "pending": 0, "children": list(kids), "badge": None, **kw}
        deep = node("p:X", "power", [node("c:X|Y", "capability", [node("s:X|Y|Z", "skill", [node("t:topic", "topic", [node("t:sub", "subtopic")])])])])
        html = render_capability_map({"root": node("root", "root", [deep]), "empty": False,
                                      "summary": {"badges_earned": 1, "badges_pending": 0, "skills": 1, "capabilities": 1, "powers": 1}})
        for kind in ("kind-power", "kind-capability", "kind-skill", "kind-topic", "kind-subtopic"):
            self.assertIn(kind, html)
        self.assertEqual(html.count("toggleCapNode"), 5)                              # every node that has children is a toggle button (root, power, capability, skill, topic); leaves are not


class TestBadgesPage(CapabilityCase):
    def test_a_cosmonaut_lands_on_the_badges_tab_and_can_switch_tabs(self):
        self.timeline(self.badges[0], "completed")
        c = _login(UID)
        self.assertEqual(c.current_view, "c_insights")                                   # the landing page is the Dashboard ...
        c.handle_event("nav_cosmonaut", "c_submission")                                   # ... the Badges page opens on the Badges tab
        c.render()
        self.assertEqual(c.cosmonaut_badges_tab, "badges")
        h = c.last_rendered_regions["mainContentHtml"]
        self.assertNotIn("cap-tree", h)
        self.assertRegex(c.last_rendered_regions["topbarHtml"], r'class="gl-tab is-active"[^>]*>\s*<span class="gl-tab-ico">.*?Badges')      # the tabs sit in the title strip
        c.handle_event("select_badges_tab", "capabilities")
        h2 = c.last_rendered_regions["mainContentHtml"]
        for part in ('class="gl-page cap-page"', "cap-tree", "capability map", "kind-power", self.badges[0].power):
            self.assertIn(part, h2)
        self.assertRegex(c.last_rendered_regions["topbarHtml"], r'class="gl-tab is-active"[^>]*>\s*<span class="gl-tab-ico">.*?Capabilities')
        c.handle_event("select_badges_tab", "nonsense")                                # an unknown tab is ignored
        self.assertEqual(c.cosmonaut_badges_tab, "capabilities")

    def test_every_sign_in_starts_on_the_badges_tab(self):
        c = _login(UID)
        c.handle_event("select_badges_tab", "capabilities")
        c.handle_event("logout", "")
        c.handle_event("select_demo_account", UID)
        self.assertEqual(c.cosmonaut_badges_tab, "badges")

    def test_the_map_shows_only_the_signed_in_persons_own_badges(self):
        self.timeline(self.badges[0], "completed")
        h = _login_on_map(UID).last_rendered_regions["mainContentHtml"]
        self.assertIn(self.badges[0].title, h)
        self.assertNotIn(self.badges[1].title, h)

    def test_a_badge_leaf_opens_the_badge_page(self):
        self.timeline(self.badges[0], "completed")
        c = _login_on_map(UID)
        h = c.last_rendered_regions["mainContentHtml"]
        self.assertIn(f"open_cosmonaut_badge_page', '{self.badges[0].id}'", h)
        c.handle_event("open_cosmonaut_badge_page", self.badges[0].id)
        self.assertEqual(c.current_view, "c_badge_detail")


class TestPerPersonMap(CapabilityCase):
    OTHER = "m_b1_2"

    def setUp(self):
        super().setUp()
        for table in ("badge_timelines", "assessment_marksheets", "project_submissions"):
            store.db.conn.execute(f"DELETE FROM {table} WHERE cosmonaut_id = ?", (self.OTHER,))
        store.db.conn.commit()

    def test_every_cosmonaut_gets_their_own_map(self):
        a, b, c = self.badges[:3]
        self.timeline(a, "completed")
        self.timeline(b, "active")                                                   # m_b1_1: one earned, one allotted
        store.db.conn.execute("INSERT INTO badge_timelines (badge_id, cosmonaut_id, status, cycle_id, actual_award_date) VALUES (?, ?, 'completed', ?, '2026-11-30')", (c.id, self.OTHER, self.cid))
        store.db.conn.commit()                                                       # m_b1_2: a different badge earned
        mine, theirs = build_capability_map(store, UID), build_capability_map(store, self.OTHER)
        self.assertEqual((mine["summary"]["badges_earned"], mine["summary"]["badges_pending"]), (1, 1))
        self.assertEqual((theirs["summary"]["badges_earned"], theirs["summary"]["badges_pending"]), (1, 0))
        self.assertIsNotNone(_find(mine["root"], f"b:{a.id}"))
        self.assertIsNone(_find(mine["root"], f"b:{c.id}"))
        self.assertIsNotNone(_find(theirs["root"], f"b:{c.id}"))
        self.assertIsNone(_find(theirs["root"], f"b:{a.id}"))
        h1, h2 = _login_on_map(UID).last_rendered_regions["mainContentHtml"], _login_on_map(self.OTHER).last_rendered_regions["mainContentHtml"]
        self.assertIn(f'data-user="{UID}"', h1)
        self.assertIn(f'data-user="{self.OTHER}"', h2)                               # the remembered open nodes are kept per person
        self.assertIn(a.title, h1)
        self.assertNotIn(a.title, h2)
        self.assertIn(c.title, h2)

    def test_earning_a_badge_changes_the_map_on_the_next_render(self):
        a = self.badges[0]
        self.timeline(a, "active")
        c = _login_on_map(UID)
        before = c.last_rendered_regions["mainContentHtml"]
        self.assertIn("is-pending", before)
        self.assertEqual(build_capability_map(store, UID)["summary"]["badges_earned"], 0)
        store.db.conn.execute("UPDATE badge_timelines SET status = 'completed', actual_award_date = '2026-12-01' WHERE badge_id = ? AND cosmonaut_id = ?", (a.id, UID))
        store.db.conn.commit()
        c.render()
        after = c.last_rendered_regions["mainContentHtml"]
        self.assertEqual(build_capability_map(store, UID)["summary"]["badges_earned"], 1)
        self.assertNotEqual(before, after)
        self.assertNotIn("is-pending", after.split('class="cap-tree"')[1])           # the allotted branch became an earned one

    def test_the_guardian_has_no_capability_map(self):
        self.assertTrue(build_capability_map(store, "guardian_1")["empty"])


if __name__ == "__main__":
    unittest.main()
