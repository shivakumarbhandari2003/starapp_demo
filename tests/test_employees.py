"""Guardian > Employees: only the Guardian, validated edits, deactivate instead of delete, temporary passwords and the Excel export."""
import io
import json
import unittest
import zipfile
from xml.etree import ElementTree

from starapp import employees as em
from starapp.app import StarAppController
from starapp.storage import store
from starapp.xlsx import workbook

ME, BOSS = "m_b2_4", "m_b3_6"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _login(uid):
    c = StarAppController()
    u = store.get_user_by_id(uid)
    c.handle_event("login", json.dumps({"email": u.email, "password": u.password or "123456789"}))
    return c


def _fields(person, **changed):
    data = {"id": person["id"], "name": person["name"], "email": person["email"], "band": person["band"], "track": person["track_code"],
            "manager_id": person["manager_id"], "bu_head_id": person["bu_head_id"]}
    if person["reviewer"]:
        data["reviewer"] = "on"
    return {**data, **changed}


def _sheet(content, n):
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        root = ElementTree.fromstring(z.read(f"xl/worksheets/sheet{n}.xml"))
    return [["".join(c.itertext()) for c in row.findall(f"{NS}c")] for row in root.iter(f"{NS}row")]


class TestEmployees(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()
        self.g = _login("guardian_1")
        self.g.handle_event("nav_guardian", "g_employees")

    def tearDown(self):
        store.reset_to_seed()

    def act(self, action, payload="{}", who=None):
        who = who or self.g
        who.handle_event(action, payload if isinstance(payload, str) else json.dumps(payload))
        who.render()
        return who.last_rendered_regions

    def test_the_page_lists_employees_only_and_filters(self):
        h = self.act("filter_employees", {"band": "all", "q": ""})["mainContentHtml"]
        self.assertIn("Employees</h2>", h)
        self.assertNotIn("guardian_1", h)
        self.assertEqual(len(em.employees(store)), sum(1 for p in em.employees(store) if p["emp_id"].startswith("emp")))
        h = self.act("filter_employees", {"band": "B2", "q": "nisha"})["mainContentHtml"]
        self.assertIn("Nisha Menon", h)
        self.assertEqual(h.count('class="cc-band"'), 1)

    def test_only_the_guardian_can_change_or_export(self):
        me = _login(ME)
        before = em.find(store, BOSS)
        self.act("save_employee", _fields(before, name="Hacked Person"), who=me)
        self.act("toggle_employee_status", BOSS, who=me)
        out = self.act("export_employees", who=me)
        self.assertEqual(em.find(store, BOSS), before)
        self.assertNotIn("base64", out.get("modalHtml", ""))

    def test_an_admin_account_cannot_be_edited(self):
        ok, why = em.update(store, self.g.current_user, "guardian_1", {"name": "X Y"})
        self.assertEqual((ok, why), (False, "Employee not found."))

    def test_an_edit_is_saved_logged_and_reaches_the_other_places(self):
        p = em.find(store, ME)
        self.act("save_employee", _fields(p, name="Nisha M Rao", email="nisha.rao@starapp.io"))
        now = em.find(store, ME)
        self.assertEqual((now["name"], now["email"]), ("Nisha M Rao", "nisha.rao@starapp.io"))
        self.assertEqual(store.get_user_by_id(ME).name, "Nisha M Rao")
        self.assertIn("Name: Nisha Menon -> Nisha M Rao", em.changes(store, ME)[0]["summary"])

    def test_bad_values_save_nothing(self):
        p, other = em.find(store, ME), em.find(store, BOSS)
        for bad in ({"name": ""}, {"name": "<b>x</b>"}, {"email": "nope"}, {"email": other["email"]}, {"band": "B9"}, {"track": "EXEC"},
                    {"manager_id": ME}, {"bu_head_id": BOSS}):
            ok, why = em.update(store, self.g.current_user, ME, _fields(p, **bad))
            self.assertFalse(ok, bad)
            self.assertTrue(why)
            self.assertEqual(em.find(store, ME), p, bad)

    def test_a_manager_loop_is_refused(self):
        boss = em.find(store, BOSS)
        ok, why = em.update(store, self.g.current_user, BOSS, _fields(boss, manager_id=ME))
        self.assertFalse(ok)
        self.assertIn("already reports", why)

    def test_a_band_change_waits_while_a_cycle_is_running(self):
        p = em.find(store, ME)
        ok, message = em.update(store, self.g.current_user, ME, _fields(p, band="B3"))
        self.assertTrue(ok, message)
        self.assertIn("next cycle", message)
        self.assertEqual(em.find(store, ME)["band"], "B2")
        self.assertEqual([m["to_band"] for m in store.get_band_moves(None, "pending") if m["user_id"] == ME], ["B3"])

    def test_deactivate_blocks_sign_in_and_ends_the_session_but_keeps_the_person(self):
        me = _login(ME)
        self.act("toggle_employee_status", ME)
        self.assertFalse(em.find(store, ME)["active"])
        self.assertEqual(store.authenticate_user(em.find(store, ME)["email"], "123456789")[0], None)
        me.handle_event("get_ui", "{}")
        self.assertIsNone(me.current_user)
        self.act("toggle_employee_status", ME)
        self.assertTrue(em.find(store, ME)["active"])

    def test_a_manager_with_people_cannot_be_deactivated(self):
        ok, why = em.set_active(store, self.g.current_user, BOSS, False)
        self.assertFalse(ok)
        self.assertIn("new manager", why)

    def test_add_an_employee(self):
        edit = self.act("edit_employee", BOSS)
        self.assertIn("em-edit-dialog", edit["modalHtml"])
        out = self.act("edit_employee", "new")
        self.assertIn("em-add", out["modalHtml"])                                        # a dialog, not the side panel
        self.assertNotIn("em-panel", out["mainContentHtml"])
        self.act("save_employee", {"id": "", "name": "Test Person", "email": "test.person@starapp.io", "band": "B1", "track": "SD", "manager_id": BOSS, "bu_head_id": "bu_head_1"})
        person = next(p for p in em.employees(store) if p["email"] == "test.person@starapp.io")
        self.assertEqual((person["emp_no"], person["manager_id"], person["bu_head_id"]), (len(em.employees(store)), BOSS, "bu_head_1"))
        self.assertIsNotNone(store.authenticate_user(person["email"], self.g.emp_secrets[0][2])[0])

    def test_the_export_holds_every_employee_and_matches_the_figures(self):
        sheets = em.export_sheets(store, store.get_active_cycle_id(), str)
        content = workbook(sheets)
        people = em.employees(store)
        rows = _sheet(content, 1)
        self.assertEqual(len(rows), len(people) + 1)
        head = rows[0]
        self.assertFalse([h for h in head if "password" in h.lower()])
        score = em.scores(store, store.get_active_cycle_id(), people)
        for row, p in zip(rows[1:], people):
            got = dict(zip(head, row))
            self.assertEqual((got["Emp ID"], got["Name"], got["Email"], got["Band"]), (p["emp_id"], p["name"], p["email"], p["band"]))
            self.assertEqual((got["Learning"], got["Earning target"], got["Total (of 100)"]),
                             (str(score[p["id"]]["learning"]), str(score[p["id"]]["earning_target"]), str(score[p["id"]]["total"])))
        for n, (_name, headings, body) in enumerate(sheets, 1):
            self.assertEqual(_sheet(content, n)[0], headings)
            self.assertTrue(all(len(r) == len(headings) for r in body), _name)
        self.assertIn("download=", self.act("export_employees")["modalHtml"])


if __name__ == "__main__":
    unittest.main()
