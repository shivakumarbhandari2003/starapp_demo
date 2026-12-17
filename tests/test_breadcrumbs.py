"""Breadcrumbs of the top strip: levels inside Set Goals / Direct Reports / Badge Reviews / Create Badge, and the crumb_to action that climbs back up."""
import json
import re
import unittest

from starapp.app import StarAppController
from starapp.breadcrumbs import build_crumbs
from starapp.storage import store

NISHA = "m_b2_4"


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _strip(c):
    c.render()
    return c.last_rendered_regions["topbarHtml"]


def _labels(strip):
    return [re.sub(r"<[^>]+>", "", m).strip() for m in re.findall(r'<li><(?:button|span)[^>]*>(.*?)</(?:button|span)></li>', strip)]


class TestBreadcrumbs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        store.reset_to_seed()

    def test_set_goals_levels_and_climbing_back(self):
        c = _login(NISHA)
        c.handle_event("nav_cosmonaut", "c_goals")
        c.handle_event("select_goals_tab", "earning")
        strip = _strip(c)
        self.assertEqual(_labels(strip), ["Set Goals", "Earning Goals"])                          # the list of the three indexes
        self.assertIn("dispatchAction('crumb_to', 'goals_root')", strip)                          # every level above the current one is a link
        c.handle_event("select_earning_index", json.dumps({"value": "QI"}))
        strip = _strip(c)
        self.assertEqual(_labels(strip), ["Set Goals", "Earning Goals", "Quality Index"])
        self.assertIn('aria-current="page"', strip)
        self.assertIn("dispatchAction('crumb_to', 'goals_tab')", strip)         # "Earning Goals" is a link while an index is open
        c.handle_event("crumb_to", "goals_tab")
        self.assertEqual(c.earning_index_tab, "")
        self.assertEqual(_labels(_strip(c)), ["Set Goals", "Earning Goals"])

    def test_direct_reports_levels(self):
        mgr = _login(store.resolve_goal_manager(NISHA))
        mgr.handle_event("nav_cosmonaut", "c_reportees")
        mgr.handle_event("select_reportee", NISHA)
        mgr.handle_event("select_reportee_tab", "earning")
        mgr.handle_event("select_reportee_earning_index", json.dumps({"value": "QI"}))
        labels = _labels(_strip(mgr))
        self.assertEqual(labels[0], "Direct Reports")
        self.assertEqual(labels[1:], [store.get_user_by_id(NISHA).name, "Earning Goals", "Quality Index"])
        strip = _strip(mgr)
        for key in ("rep_root", "rep_person", "rep_tab"):
            self.assertIn(f"dispatchAction('crumb_to', '{key}')", strip)
        mgr.handle_event("crumb_to", "rep_person")
        self.assertEqual((mgr.reportee_tab, mgr.reportee_index_tab), ("learning", ""))
        self.assertEqual(_labels(_strip(mgr))[-1], "Learning Goals")

    def test_root_crumbs_go_to_the_home_of_the_page(self):
        c = _login(NISHA)
        c.handle_event("nav_cosmonaut", "c_goals")
        c.handle_event("select_goals_tab", "earning")
        c.handle_event("select_earning_index", json.dumps({"value": "QI"}))
        c.handle_event("crumb_to", "goals_root")
        self.assertEqual((c.cosmonaut_goals_tab, c.earning_index_tab), ("learning", ""))
        mgr = _login(store.resolve_goal_manager(NISHA))
        mgr.handle_event("nav_cosmonaut", "c_reportees")
        mgr.handle_event("select_reportee", NISHA)
        mgr.handle_event("select_reportee_tab", "earning")
        mgr.handle_event("crumb_to", "rep_root")
        self.assertEqual((mgr.reportee_tab, mgr.reportee_index_tab, mgr.reportee_menu), ("learning", "", True))

    def test_pages_without_levels_keep_a_plain_title(self):
        c = _login(NISHA)
        c.handle_event("nav_cosmonaut", "c_activity")
        strip = _strip(c)
        self.assertNotIn("app-crumbs", strip)
        self.assertEqual(len(build_crumbs(c, "Activity")), 1)

    def test_crumbs_are_escaped(self):
        from starapp.views_common import render_global_back_bar
        html = render_global_back_bar("x", [("A <b>", ("crumb_to", "k")), ("B & C", None)])
        self.assertNotIn("<b>", html)
        self.assertIn("A &lt;b&gt;", html)
        self.assertIn("B &amp; C", html)


if __name__ == "__main__":
    unittest.main()
