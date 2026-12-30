"""Editable band weightages (Choose Cycle > Metrics): validated, applied everywhere for running / upcoming cycles, frozen for ended ones."""
import json
import unittest

from starapp import earning_index as ei
from starapp import weightages
from starapp.app import StarAppController
from starapp.cycles import compute_cycle_candidate_performance, compute_star_metrics
from starapp.storage import store


def _login(uid):
    c = StarAppController()
    u = store.get_user_by_id(uid)
    c.handle_event("login", json.dumps({"email": u.email, "password": u.password or "123456789"}))
    return c


def _table(**bands):
    """The values in force as the editor sends them, with some bands replaced: B2=(learning, ri, qi, pi, contribution)."""
    table = {b: {p: w[p] for p in weightages.PARTS} for b, w in store.get_kra_weightages("").items()}
    for band, values in bands.items():
        table[band] = dict(zip(weightages.PARTS, values))
    return table


class TestWeightages(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.g = _login("guardian_1")
        self.cid = store.get_active_cycle_id()

    def save(self, table, who=None):
        who = who or self.g
        who.handle_event("save_weightages", json.dumps(table))
        who.render()

    def test_seeded_values_add_up_and_earning_is_its_three_parts(self):
        for band, w in store.get_kra_weightages("").items():
            self.assertEqual(w["learning"] + w["earning"] + w["contribution"], 100, band)
            self.assertEqual(w["ri"] + w["qi"] + w["pi"], w["earning"], band)

    def test_a_band_that_is_not_100_saves_nothing(self):
        before = store.get_kra_weightages("")
        for bad in ((40, 20, 10, 10, 25), (40, 20, 10, 10, "x"), (140, 0, 0, 0, 0), (40, 20, 10, 10, -20)):
            self.save(_table(B1=(70, 0, 20, 5, 5), B2=bad))
            self.assertEqual(store.get_kra_weightages(""), before, bad)
        self.save({"B1": dict(zip(weightages.PARTS, (70, 0, 20, 5, 5)))})                    # other bands missing
        self.assertEqual(store.get_kra_weightages(""), before)

    def test_only_the_guardian_can_change_them(self):
        before = store.get_kra_weightages("")
        me = _login("m_b2_4")
        self.save(_table(B2=(30, 20, 20, 10, 20)), who=me)
        self.assertEqual(store.get_kra_weightages(""), before)

    def test_a_change_reaches_the_targets_the_indexes_and_the_pages(self):
        self.save(_table(B1=(50, 10, 20, 10, 10), B2=(30, 25, 15, 5, 25)))
        self.assertEqual(store.get_kra_weightages("")["B2"], {"learning": 30, "earning": 45, "contribution": 25, "ri": 25, "qi": 15, "pi": 5})
        self.assertEqual(ei.weights("B2"), {"RI": 25, "QI": 15, "PI": 5})
        self.assertEqual(ei.active_indexes("B1"), ["RI", "QI", "PI"])                        # B1 now has a Revenue share
        rows = compute_cycle_candidate_performance(self.cid, store)
        stars = compute_star_metrics(self.cid, rows, store)
        b2 = next(v for v in stars.values() if v["band"] == "B2")
        self.assertEqual((b2["learning"]["target"], b2["earning"]["target"], b2["contribution"]["target"]), (30, 45, 25))
        self.g.handle_event("nav_guardian", "g_earning")
        self.g.render()
        self.assertIn("/ 45</td>", self.g.last_rendered_regions["mainContentHtml"])
        self.g.handle_event("nav_guardian", "g_contribution")
        self.g.render()
        self.assertIn('<td class="cc-num">25</td>', self.g.last_rendered_regions["mainContentHtml"])

    def test_an_ended_cycle_keeps_the_values_it_ended_with(self):
        old = store.get_kra_weightages("")
        store.db.conn.execute("UPDATE performance_cycles SET status = 'closed' WHERE id = ?", (self.cid,))
        store.db.conn.commit()
        self.save(_table(B2=(30, 25, 15, 5, 25)))
        self.save(_table(B2=(20, 30, 20, 5, 25)))                                            # a second change must not move it either
        self.assertEqual(store.get_kra_weightages(self.cid), old)
        self.assertEqual(ei.weights("B2", self.cid), {"RI": 20, "QI": 10, "PI": 10})
        self.assertEqual(store.get_kra_weightages("")["B2"]["earning"], 55)

    def test_a_restart_does_not_undo_an_edit(self):
        self.save(_table(B2=(40, 30, 10, 10, 10)))                                           # 40 / 50 / 10, the old split the upgrade step moved away from
        store.db._ensure_kra_weightages()
        self.assertEqual(store.get_kra_weightages("")["B2"], {"learning": 40, "earning": 50, "contribution": 10, "ri": 30, "qi": 10, "pi": 10})

    def test_the_window_shows_the_table_then_the_editor(self):
        self.g.handle_event("open_cycle_metrics_modal", "{}")
        self.g.render()
        self.assertIn("edit_weightages", self.g.last_rendered_regions["modalHtml"])
        self.g.handle_event("edit_weightages", "{}")
        self.g.render()
        h = self.g.last_rendered_regions["modalHtml"]
        self.assertEqual(h.count('class="mt-input"'), 30)                                     # six bands x five values
        self.assertEqual(h.count('data-extra='), 2)                                           # badge review and project review points
        self.assertIn("saveWeightages", h)

    def extra(self, badge_review, project_review):
        return {**_table(), "extra": {"badge_review": badge_review, "project_review": project_review}}

    def award(self, cycle_id):
        store.db.conn.execute("INSERT INTO star_events (id, user_id, cycle_id, kind, badge_id, cosmonaut_id, source_id, stars, earned_at) "
                              "VALUES (?, 'm_b2_4', ?, 'badge_review', 'x', '', ?, 5, '')", (f"se_{cycle_id}", cycle_id, cycle_id))

    def stars_in(self, cycle_id):
        return store.db.conn.execute("SELECT stars FROM star_events WHERE id = ?", (f"se_{cycle_id}",)).fetchone()[0]

    def test_extra_points_apply_to_the_running_cycle_and_not_to_an_ended_one(self):
        ended = next(c.id for c in store.get_all_cycles() if c.id != self.cid)
        store.db.conn.execute("UPDATE performance_cycles SET status = 'closed' WHERE id = ?", (ended,))
        self.award(self.cid)
        self.award(ended)
        self.save(self.extra(8, 4))
        self.assertEqual(store.get_extra_points(""), {"badge_review": 8, "project_review": 4})
        self.assertEqual(store.get_extra_points(ended), {"badge_review": 5, "project_review": 3})
        self.assertEqual((self.stars_in(self.cid), self.stars_in(ended)), (8, 5))

    def test_bad_extra_points_save_nothing(self):
        before = (store.get_kra_weightages(""), store.get_extra_points(""))
        for bad in ((101, 3), (-1, 3), ("x", 3), (5, "")):
            self.save({**self.extra(*bad), "B1": dict(zip(weightages.PARTS, (70, 0, 20, 5, 5)))})
            self.assertEqual((store.get_kra_weightages(""), store.get_extra_points("")), before, bad)


if __name__ == "__main__":
    unittest.main()
