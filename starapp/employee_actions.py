"""The Guardian's Employees actions and what the page and its dialogs show. Mixed into `StarAppController`; every action here is listed in
`_GUARDIAN_ONLY_ACTIONS`."""
from typing import Any, Dict, Tuple

from starapp import employees as em
from starapp import views_employees as views
from starapp.clock import today_ist_iso
from starapp.storage import store
from starapp.views_common import format_ist
from starapp.xlsx import workbook

EMPLOYEE_ACTIONS = ("filter_employees", "show_more_employees", "edit_employee", "save_employee", "confirm_employee_status",
                    "toggle_employee_status",
                    "export_employees")
EMPLOYEE_MODALS = ("employee_confirm", "employee_password", "employee_export", "employee_add", "employee_edit")
_PAGE = 25


class EmployeeActions:
    """State: the band filter, search, page size, and what a dialog is about to show."""

    def _init_employee_state(self) -> None:
        self.emp_band: str = "all"
        self.emp_q: str = ""
        self.emp_limit: int = _PAGE
        self.emp_secrets: list = []                   # temporary passwords for the one dialog that shows them; never stored or sent in the session

    def execute_employee_action(self, action: str, payload: Any) -> None:
        text = str(payload if not isinstance(payload, dict) else "").strip().strip('"')
        data = payload if isinstance(payload, dict) else {}
        actor = self.current_user
        if action == "filter_employees":
            band = str(data.get("band", "all")).upper()
            self.emp_band = band if band in em.BANDS else "all"
            self.emp_q = " ".join(str(data.get("q", "")).split())[:60]
            self.emp_limit = _PAGE
        elif action == "show_more_employees":
            self.emp_limit = min(self.emp_limit + _PAGE, 1000)
        elif action == "edit_employee":
            if text == "new":
                self.active_modal, self.modal_payload = "employee_add", {}
            else:
                self.active_modal, self.modal_payload = "employee_edit", {"id": text}
        elif action == "save_employee":
            self._save_employee(actor, data)
        elif action == "toggle_employee_status":
            person = em.find(store, text)
            if person:
                ok, message = em.set_active(store, actor, text, not person["active"])
                self.set_flash(message, "success" if ok else "error")
            self.active_modal, self.modal_payload = None, {}
        elif action == "confirm_employee_status":
            self.active_modal, self.modal_payload = "employee_confirm", {"id": text}
        elif action == "export_employees":
            self.active_modal, self.modal_payload = "employee_export", {}

    def _show_passwords(self, people: list) -> None:
        self.emp_secrets = people
        self.active_modal, self.modal_payload = "employee_password", {"n": len(people)}

    def _save_employee(self, actor: Any, data: Dict[str, Any]) -> None:
        user_id = str(data.get("id", "")).strip()
        if user_id:
            ok, message = em.update(store, actor, user_id, data)
            if ok:
                self.active_modal, self.modal_payload = None, {}
        else:
            ok, message, new_id, password = em.create(store, actor, data)
            if ok:
                self._show_passwords([(em.find(store, new_id)["name"], em.find(store, new_id)["email"], password)])
        self.set_flash(message, "success" if ok else "error")

    # ------------------------------------------------------------------------------------------------------------------------------------ rendering
    def _employee_cycle(self, cycle_id: str) -> Tuple[str, str]:
        cycle = store.get_cycle(cycle_id) if cycle_id else None
        return (cycle.id, cycle.name) if cycle else ("", "no cycle yet")

    def _cycle_note(self, cycle_id: str, name: str) -> str:
        return f"{name} (not started)" if getattr(store.get_cycle(cycle_id), "status", "") == "upcoming" else name

    def render_employees(self, cycle_id: str) -> Tuple[str, str]:
        """(page, tools for the title's line)."""
        people = em.employees(store)
        needle = self.emp_q.lower()
        matches = [p for p in people if (self.emp_band == "all" or p["band"] == self.emp_band)
                   and (not needle or needle in f"{p['emp_id']} {p['name']} {p['email']}".lower())]
        shown = matches[:self.emp_limit]
        cid, cycle_name = self._employee_cycle(cycle_id)
        page = views.render_employees_page(shown, em.scores(store, cid, shown), len(matches), self._cycle_note(cid, cycle_name))
        return page, views.render_employee_tools(people, em.BANDS, self.emp_band, self.emp_q)

    def render_employee_modal(self, cycle_id: str) -> Tuple[str, str]:
        """(title, body) of the open Employees dialog."""
        kind, data = self.active_modal, self.modal_payload or {}
        if kind == "employee_add":
            return "Add employee", views.render_add_employee(em.BANDS, em.tracks(store), em.managers(store), em.bu_heads(store))
        if kind == "employee_password":
            return "Temporary password", views.render_password(self.emp_secrets)
        if kind == "employee_export":
            return "Export ready", self._employee_export()
        person = em.find(store, str(data.get("id", "")))
        if not person:
            return "Employee", "<p>Employee not found.</p>"
        if kind == "employee_edit":
            pending = next((m["to_band"] for m in store.get_band_moves(None, "pending") if m["user_id"] == person["id"]), "")
            return "Edit employee", views.render_edit_employee(person, em.BANDS, em.tracks(store), em.managers(store), em.bu_heads(store), pending)
        if person["active"]:
            return "Deactivate", views.render_confirm(f"Deactivate {person['name']}? They cannot sign in and are left out of new cycles. Their history is kept.",
                                                      "toggle_employee_status", person["id"], "Deactivate")
        return "Activate", views.render_confirm(f"Activate {person['name']}? They can sign in again and join new cycles.", "toggle_employee_status", person["id"], "Activate")

    def _employee_export(self) -> str:
        sheets = em.export_sheets(store, self._get_effective_cycle_id(), format_ist)
        summary = ", ".join(f"{name}: {len(rows)} rows" for name, _head, rows in sheets)
        return views.render_export(f"starapp_employees_{today_ist_iso()}.xlsx", workbook(sheets), f"All employees, without passwords. {summary}.")
