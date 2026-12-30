"""Cycle members: the Guardian chooses who takes part; everyone else keeps their data but is left out of that cycle."""
import json
import unittest

from starapp import employees as em
from starapp import members
from starapp.app import StarAppController
from starapp.cycles import activate_cycle, compute_cycle_candidate_performance, schedule_cycle
from starapp.storage import store


def _login(uid):
    c = StarAppController()
    u = store.get_user_by_id(uid)
    c.handle_event("login", json.dumps({"email": u.email, "password": u.password or "123456789"}))
    return c


class TestCycleMembers(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.g = _login("guardian_1")
        self.cid = store.get_active_cycle_id()
        self.staff = [p["id"] for p in em.employees(store) if p["active"]]
        self.out = "m_b1_2"
        self.stay = [i for i in self.staff if i != self.out]

    def tearDown(self):
        store.reset_to_seed()

    def act(self, action, payload=None, who=None):
        who = who or self.g
        who.handle_event(action, json.dumps(payload or {}))
        who.render()
        return who

    def choose(self, ids, cycle_id=None, **extra):
        return self.act("save_cycle_members", {"cycle_id": cycle_id or self.cid, "members": ids, **extra})

    def counted(self, cycle_id=None):
        return {r["user_id"] for r in compute_cycle_candidate_performance(cycle_id or self.cid, store)}

    def later(self, month="04"):
        ok, why, cycle = schedule_cycle(store, f"Later {month}", f"LATER-{month}", f"2031-{month}-01", f"2031-{month}-28", created_by="guardian_1", rating_start=f"2031-{month}-22")
        self.assertTrue(ok, why)
        return cycle

    def test_the_dialog_lists_every_employee_in_one_of_the_two_lists(self):
        self.choose(self.stay)
        body = self.act("open_cycle_members", {"cycle_id": self.cid}).last_rendered_regions["modalHtml"]
        left, right = body.split('data-side="in"')
        self.assertIn(f'data-id="{self.out}"', left)
        self.assertNotIn(f'data-id="{self.out}"', right)
        self.assertEqual(body.count('class="cm-row"'), len(self.staff))

    def test_a_removed_person_is_not_counted_and_comes_back_when_added_again(self):
        self.assertIn(self.out, self.counted())
        goals = len(store.get_goals(self.out, self.cid))
        self.choose(self.stay)
        self.assertNotIn(self.out, self.counted())
        self.assertEqual(len(store.get_goals(self.out, self.cid)), goals)                     # nothing is deleted
        self.choose(self.staff)
        self.assertIn(self.out, self.counted())

    def test_the_employees_page_still_lists_everyone(self):
        self.choose(self.stay)
        self.assertIn(self.out, [p["id"] for p in em.employees(store)])

    def test_only_the_guardian_can_choose(self):
        self.act("save_cycle_members", {"cycle_id": self.cid, "members": []}, who=_login(self.out))
        self.assertTrue(members.is_member(store, self.cid, self.out))

    def test_an_empty_choice_and_unknown_ids_change_nothing(self):
        self.choose([])
        self.choose(["guardian_1", "nobody"])
        self.assertEqual(members.excluded_ids(store, self.cid), set())

    def test_a_removed_person_cannot_add_goals(self):
        self.choose(self.stay)
        me = _login(self.out)
        before = len(store.get_goals(self.out, self.cid))
        self.act("add_cosmonaut_goal", {"category": "earning", "title": "Nope"}, who=me)
        self.assertEqual(len(store.get_goals(self.out, self.cid)), before)
        self.act("nav_cosmonaut", who=me)
        me.handle_event("nav_cosmonaut", "c_goals")
        self.assertIn("not in this cycle", me.last_rendered_regions["mainContentHtml"])

    def test_an_ended_cycle_cannot_be_changed(self):
        cycle = store.get_cycle(self.cid)
        cycle.status = "closed"
        store.save_cycle(cycle)
        self.choose(self.stay)
        self.assertEqual(members.excluded_ids(store, self.cid), set())

    def test_the_next_cycle_starts_with_the_previous_choice_and_can_be_changed(self):
        self.choose(self.stay)
        nxt = self.later()
        self.assertEqual(members.default_excluded(store, nxt), {self.out})
        self.choose(self.staff, cycle_id=nxt.id)
        self.assertEqual(members.default_excluded(store, store.get_cycle(nxt.id)), set())
        self.assertEqual(members.excluded_ids(store, self.cid), {self.out})                  # the earlier cycle keeps its own list

    def test_starting_without_opening_the_dialog_still_carries_the_choice_over(self):
        self.choose(self.stay)
        nxt = self.later()
        ok, why, _ = activate_cycle(nxt.id, store)
        self.assertTrue(ok, why)
        self.assertNotIn(self.out, self.counted(nxt.id))

    def test_start_saves_the_choice_and_starts_the_cycle(self):
        nxt = self.later()
        self.choose(self.stay, cycle_id=nxt.id, start=True)
        if self.g.active_modal == "cycle_start_confirm":                                     # another cycle is still running
            self.act("activate_cycle", {"cycle_id": nxt.id, "confirmed": True})
        self.assertEqual(store.get_cycle(nxt.id).status, "active")
        self.assertNotIn(self.out, self.counted(nxt.id))

    def test_a_new_employee_is_not_added_to_the_running_cycle(self):
        ok, why, new_id, _pw = em.create(store, store.get_user_by_id("guardian_1"),
                                         {"name": "New Person", "email": "new.person@starapp.io", "band": "B1", "track": "SD"})
        self.assertTrue(ok, why)
        self.assertFalse(members.is_member(store, self.cid, new_id))


if __name__ == "__main__":
    unittest.main()
