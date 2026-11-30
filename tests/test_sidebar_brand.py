"""Guardian sidebar: the StarApp brand sits at the top (the star mark on the collapsed rail, STARAPP when it opens) and the options start below it."""
import unittest

from starapp.app import StarAppController
from starapp.storage import store


class TestGuardianSidebarBrand(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()

    def test_brand_is_the_first_thing_in_the_sidebar_and_the_nav_comes_after_it(self):
        c = StarAppController()
        c.initialize()
        c.handle_event("select_demo_account", "guardian_1")
        c.render()
        sb = c.last_rendered_regions["sidebarHtml"]
        self.assertIn("sidebar-brand", sb)
        self.assertIn(">StarApp 2.0</span>", sb)                                              # camel case, with the version, in one run
        self.assertIn("<svg", sb.split("sidebar-brand-name")[0])                           # the star mark
        self.assertLess(sb.index("sidebar-brand"), sb.index("sidebar-nav"))
        self.assertLess(sb.index("sidebar-brand"), sb.index("sidebar-header"))

    def test_the_login_page_says_starapp_2_0(self):
        c = StarAppController()
        c.initialize()
        html = c.render_login_view()
        self.assertIn(">StarApp 2.0</h1>", html)
        self.assertNotIn(">STARAPP</h1>", html)

    def test_the_cosmonaut_sidebar_is_unchanged(self):
        c = StarAppController()
        c.initialize()
        c.handle_event("select_demo_account", "m_b1_1")
        c.render()
        self.assertNotIn("sidebar-brand", c.last_rendered_regions["sidebarHtml"])


if __name__ == "__main__":
    unittest.main()
