"""Back arrow only in the top strip; the controller keeps a forward trail that Back fills, Forward consumes and any new navigation empties."""
import unittest

from starapp.app import StarAppController


def _login(uid="m_b2_1"):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def _top(c):
    c.render()
    return c.last_rendered_regions["topbarHtml"]


class TestBackForward(unittest.TestCase):
    def test_forward_returns_to_the_page_back_left(self):
        c = _login()
        c.handle_event("nav_cosmonaut", "c_insights")
        c.handle_event("nav_cosmonaut", "c_goals")
        self.assertNotIn("app-global-fwd-btn", _top(c))                                                    # only Back is shown
        c.handle_event("go_back", "{}")
        self.assertEqual(c.current_view, "c_insights")
        c.handle_event("go_forward", "{}")
        self.assertEqual(c.current_view, "c_goals")
        c.handle_event("go_back", "{}")
        self.assertEqual(c.current_view, "c_insights")                                                   # Back again still works after a Forward

    def test_a_new_navigation_empties_the_forward_trail(self):
        c = _login()
        c.handle_event("nav_cosmonaut", "c_insights")
        c.handle_event("nav_cosmonaut", "c_goals")
        c.handle_event("go_back", "{}")
        c.handle_event("nav_cosmonaut", "c_reportees")
        c.handle_event("go_forward", "{}")
        self.assertEqual(c.current_view, "c_reportees")                                                  # Forward had nowhere to go

    def test_the_landing_page_has_no_back_button_other_pages_do(self):
        c = _login()
        self.assertEqual(c.current_view, "c_insights")
        self.assertNotIn("app-global-back-btn", _top(c))                                                  # the Dashboard is the landing page: nothing to go back to
        c.handle_event("nav_cosmonaut", "c_goals")
        self.assertIn("app-global-back-btn", _top(c))

    def test_forward_does_nothing_without_a_trail_and_the_arrows_sit_above_the_title(self):
        c = _login()
        c.handle_event("nav_cosmonaut", "c_goals")
        c.handle_event("go_forward", "{}")
        self.assertEqual(c.current_view, "c_goals")
        top = _top(c)
        self.assertLess(top.index("app-nav-pair"), top.index("app-strip-title"))                         # arrow first (a row above), then the title
        self.assertIn("dispatchAction(\x27go_back\x27", top)


if __name__ == "__main__":
    unittest.main()
