"""The Tree tab of the Badges page: the capability tree drawn from the same capability map as the Capabilities tab (real data, redrawn on every render)."""
import re
import unittest
from html import escape

from starapp.app import StarAppController
from starapp.capabilities import build_capability_map
from starapp.storage import store
from starapp.views_capability_tree import collect, render_capability_tree, NEW_DAYS

ME = "m_b1_1"


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _tree_page(c):
    c.handle_event("nav_cosmonaut", "c_submission")
    c.handle_event("select_badges_tab", "tree")
    c.render()
    return c.last_rendered_regions["mainContentHtml"]


class TestTreeTab(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()

    def tearDown(self):
        store.reset_to_seed()

    def test_the_tree_tab_sits_beside_capabilities_and_opens_the_tree(self):
        c = _login(ME)
        h = _tree_page(c)
        self.assertEqual(c.cosmonaut_badges_tab, "tree")
        top = c.last_rendered_regions["topbarHtml"]                                    # the tabs sit in the title strip
        self.assertEqual(top.count('role="tab"'), 3)
        self.assertRegex(top, r'class="gl-tab is-active"[^>]*>\s*<span class="gl-tab-ico">.*?Tree')
        self.assertIn('class="ctree-svg"', h)
        self.assertIn("Your capability tree", h)
        c.handle_event("select_badges_tab", "capabilities")
        c.render()
        self.assertNotIn("ctree-svg", c.last_rendered_regions["mainContentHtml"])      # the tree is drawn only while its tab is open
        c.handle_event("select_badges_tab", "nonsense")
        self.assertEqual(c.cosmonaut_badges_tab, "capabilities")

    def test_the_tree_shows_the_real_band_powers_and_capabilities(self):
        c = _login(ME)
        h = _tree_page(c)
        cmap = build_capability_map(store, ME)
        user = store.get_user_by_id(ME)
        self.assertIn(f">{user.band}</text>", h)                                       # the band stands on the trunk
        for p in ("Tech", "Domain", "Leadership"):
            self.assertIn(f">{p}</text>", h)
        caps = collect(cmap)
        earned = [d["name"] for p in caps for d in caps[p] if d["earned"]]
        self.assertTrue(earned)
        for name in earned:
            self.assertIn(f">{escape(name)}</text>", h)

    def test_a_capability_with_only_allotted_badges_is_a_locked_card_and_an_earned_one_is_not(self):
        user = store.get_user_by_id(ME)

        def cmap(earned_reasoning):
            return {"root": {"children": [{"id": "p", "kind": "power", "label": "Tech", "earned": 0, "pending": 1, "badge": None, "children": [
                {"id": "c", "kind": "capability", "label": "Reasoning", "earned": 1 if earned_reasoning else 0, "pending": 0 if earned_reasoning else 1, "badge": None, "children": []}]}]},
                "summary": {"capabilities": 1 if earned_reasoning else 0, "skills": 0}}
        locked = render_capability_tree(user, cmap(False))
        self.assertIn("Reasoning: allotted, not earned yet", locked)
        self.assertIn("Tech: 0 of 1 earned", locked)
        done = render_capability_tree(user, cmap(True))                                  # the Guardian approves the badge: the same page now draws it earned
        self.assertIn("Reasoning: 1 badge earned", done)
        self.assertIn("Tech: 1 of 1 earned", done)
        self.assertNotIn("allotted, not earned yet", done)

    def test_the_drawing_is_safe_and_one_shape(self):
        user = store.get_user_by_id(ME)
        cmap = build_capability_map(store, ME)
        cmap["root"]["children"].append({"id": "p:Tech2", "kind": "power", "label": "Tech", "earned": 1, "pending": 0, "badge": None,
                                         "children": [{"id": "c:x", "kind": "capability", "label": '<img src=x onerror=alert(1)>', "earned": 1, "pending": 0, "badge": None, "children": []}]})
        h = render_capability_tree(user, cmap)
        self.assertNotIn("<img", h)
        self.assertIn("&lt;img", h)
        self.assertEqual(h.count('<mask id="ctMask"'), 1)                               # trunk, branches and twigs are drawn as ONE masked shape

    def test_many_capabilities_never_overflow_the_tree(self):
        user = store.get_user_by_id(ME)
        cmap = {"root": {"children": [{"id": "p", "kind": "power", "label": "Tech", "earned": 9, "pending": 0, "badge": None, "children": [
            {"id": f"c{i}", "kind": "capability", "label": f"Skill set {i}", "earned": 1, "pending": 0, "badge": None, "children": []} for i in range(9)]}]},
            "summary": {"capabilities": 9, "skills": 0}}
        h = render_capability_tree(user, cmap)
        self.assertIn("+5 more", h)                                                     # 4 shown + "+5 more": the rest is on the Capabilities tab
        self.assertEqual(len(re.findall(r">Skill set \d</text>", h)), 4)

    def test_a_capability_earned_this_fortnight_is_marked_new(self):
        user = store.get_user_by_id(ME)
        cmap = {"root": {"children": [{"id": "p", "kind": "power", "label": "Tech", "earned": 1, "pending": 0, "badge": None, "children": [
            {"id": "c", "kind": "capability", "label": "Reasoning", "earned": 1, "pending": 0, "badge": None, "children": [
                {"id": "s", "kind": "skill", "label": "Predictive", "earned": 1, "pending": 0, "badge": None, "children": [
                    {"id": "b", "kind": "badge", "label": "B", "earned": 1, "pending": 0, "children": [], "badge": {"state": "earned", "when": "2026-12-06"}}]}]}]}]},
            "summary": {"capabilities": 1, "skills": 1}}
        self.assertTrue(collect(cmap, "2026-12-08")["Tech"][0]["new"])
        self.assertFalse(collect(cmap, "2027-03-01")["Tech"][0]["new"])
        self.assertEqual(NEW_DAYS, 14)


if __name__ == "__main__":
    unittest.main()
