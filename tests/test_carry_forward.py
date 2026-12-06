"""Unfinished badges of a closed cycle move on into the running cycle ("Previous cycle badges"); the closed cycle keeps only what was completed."""
import unittest

from starapp.app import StarAppController
from starapp.carry_forward import carry_forward_incomplete, carry_forward_if_needed, is_carried
from starapp.storage import store

OLD, NEW = "cycle_0", "cycle_1"          # seed: cycle_0 closed, cycle_1 active
UNFINISHED = ("m_b3_3", "c0_b3_ing")     # allotted in cycle_0, retake required: never earned
EARNED = ("m_b3_4", "c0_b3_ing")         # same badge, earned in cycle_0


def _login(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


class TestCarryForward(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()

    def tearDown(self):
        store.reset_to_seed()

    def test_unfinished_pair_moves_to_the_running_cycle_and_the_earned_one_stays(self):
        cos, bid = UNFINISHED
        self.assertEqual(store.get_timeline(bid, cos).cycle_id, OLD)
        _login(cos)                                                       # the first event / initialize carries
        self.assertEqual(store.get_timeline(bid, cos).cycle_id, NEW)
        self.assertEqual(store.get_timeline(EARNED[1], EARNED[0]).cycle_id, OLD)
        self.assertTrue(all(s.cycle_id == NEW for s in store.submissions.values() if (s.cosmonaut_id, s.badge_id) == UNFINISHED))

    def test_closed_cycle_shows_only_completed_and_the_running_cycle_lists_the_carried_one(self):
        cos, bid = UNFINISHED
        _login(cos)
        self.assertNotIn(bid, [b.id for b in store.get_badges_for_cosmonaut(cos, cycle_id=OLD)])
        mine = {b.id: b for b in store.get_badges_for_cosmonaut(cos, cycle_id=NEW)}
        self.assertIn(bid, mine)
        self.assertTrue(is_carried(store, mine[bid], NEW))
        self.assertIn(EARNED[1], [b.id for b in store.get_badges_for_cosmonaut(EARNED[0], cycle_id=OLD)])      # a completed badge stays in its cycle
        self.assertNotIn(EARNED[1], [b.id for b in store.get_badges_for_cosmonaut(EARNED[0], cycle_id=NEW)])

    def test_previous_cycle_badges_are_a_section_inside_the_badges_tab_not_a_tab_of_their_own(self):
        c = _login(UNFINISHED[0])
        self.assertEqual(c.cosmonaut_badges_tab, "badges")            # every sign-in lands on the Badges tab
        html = c.last_rendered_regions["mainContentHtml"]
        self.assertIn('class="cap-prev"', html)
        self.assertIn(f"open_cosmonaut_badge_page', '{UNFINISHED[1]}'", html)
        self.assertNotIn("select_badges_tab', 'previous", html)    # no separate tab
        other = _login("m_b1_1")                                      # nothing carried: no section
        self.assertNotIn('class="cap-prev"', other.last_rendered_regions["mainContentHtml"])

    def test_it_is_idempotent_and_never_touches_an_earned_pair(self):
        _login(UNFINISHED[0])
        self.assertEqual(carry_forward_incomplete(store, NEW), 0)
        self.assertEqual(carry_forward_if_needed(store), 0)
        self.assertEqual(store.get_timeline(EARNED[1], EARNED[0]).cycle_id, OLD)

    def test_a_closed_or_upcoming_cycle_receives_nothing(self):
        self.assertEqual(carry_forward_incomplete(store, OLD), 0)


if __name__ == "__main__":
    unittest.main()
