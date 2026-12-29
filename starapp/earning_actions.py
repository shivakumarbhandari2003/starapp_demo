"""Controller actions of the Earning indexes (RI / QI / PI). Every rule is checked here on the server, never just by hiding a button:

* the BU Head only touches the people mapped to them (RI target + monthly values);
* a cosmonaut only writes their own QI submissions and timesheets;
* a reporting manager only rates their own direct reports.
Writes happen in the active cycle only (the controller already refuses every non-safe action in a closed cycle).
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict

from starapp import earning_index as ei
from starapp import qi_plan
from starapp.storage import store

_log = logging.getLogger(__name__)

QI_WRITE_ACTIONS = frozenset({"qi_form_open", "qi_task_save", "qi_task_delete", "qi_task_send", "qi_task_submit", "qi_task_decide", "qi_month_rate"})

EARNING_ACTIONS = QI_WRITE_ACTIONS | frozenset({
    "bu_save_ri", "bu_open_calc", "bu_calc_ri", "bu_select_person",
    "select_earning_index", "select_reportee_earning_index",
    "qi_select_period", "open_qi_file",
    "pi_select_date", "pi_select_month", "pi_save_day", "pi_rate_month", "pi_rate_months", "open_pi_chart", "open_pi_ratings",
})


def _payload(p: Any) -> Dict[str, Any]:
    if isinstance(p, str):
        s = p.strip()
        if s.startswith("{"):
            try:
                p = json.loads(s)
            except Exception:
                p = {}
        else:
            return {"value": s.strip('"')}
    return p if isinstance(p, dict) else {}


def is_bu_head(user: Any) -> bool:
    return bool(user) and (getattr(user, "role", "") == ei.BU_HEAD_ROLE or ei.BU_HEAD_ROLE in (getattr(user, "roles", None) or []))


def cycle_context(cycle_id: str = ""):
    """(cycle id, cycle) of the cycle the earning indexes are measured in: the one the page shows (default: the active one)."""
    cid = cycle_id or store.get_effective_read_cycle_id()
    return cid, store.get_cycle(cid)


def manages(manager: Any, cosmonaut_id: str) -> bool:
    return bool(manager) and any(u.id == cosmonaut_id for u in store.get_direct_reports(manager.id))


def _handle_qi(ctrl: Any, action: str, p: Dict[str, Any], user: Any, conn: Any, cyc: Any, cid: str, today: str, writable: Any, fail: Any) -> None:
    """A cosmonaut writes only their own current month; a manager only decides for their direct reports. `qi_form_open` checks the same before a popup opens."""
    from starapp.app import ActionDenied
    opening = action == "qi_form_open"
    kind = str(p.get("kind") or "") if opening else ""
    if kind == "view":                                  # reading is allowed in any month and cycle state
        try:
            t = qi_plan.task(conn, p.get("task_id"))
        except ValueError as e:
            return fail(str(e))
        by_manager = t["cosmonaut_id"] != user.id
        if by_manager and not manages(user, t["cosmonaut_id"]):
            raise ActionDenied("You can only view your own or your direct reports' proof.")
        if t["status"] in qi_plan.HAS_PROOF:           # also from a past cycle, then read-only
            ctrl.active_modal = "qi_form"
            ctrl.modal_payload = {"kind": "view", "task_id": t["id"], "month": t["month_no"], "cosmonaut_id": t["cosmonaut_id"],
                                  "cycle_id": t["cycle_id"], "by_manager": by_manager and t["cycle_id"] == cid}
        return
    if not writable():
        return
    try:
        t = qi_plan.task(conn, p.get("task_id")) if p.get("task_id") else None
        by_manager = action in ("qi_task_decide", "qi_month_rate") or kind in ("rate", "return")
        owner = t["cosmonaut_id"] if t else (str(p.get("cosmonaut_id") or "") if by_manager else user.id)
        if t and t["cycle_id"] != cid:
            raise ValueError("That task belongs to another cycle.")
        if by_manager:
            if not owner or not manages(user, owner):
                raise ActionDenied("You can only review your direct reports.")
        else:
            if owner != user.id or not ei.weights(getattr(user, "band", ""))["QI"] or is_bu_head(user):
                raise ActionDenied("You can only change your own Quality Index.")
        month = t["month_no"] if t else qi_plan.month_no(p.get("month"))
        if not by_manager and month != qi_plan.current_month(cyc.start_date, cyc.end_date, today):
            raise ValueError("Only the current month can be changed.")

        if opening:
            if kind not in ("task", "submit", "rate", "return") or (kind in ("submit", "return") and not t):
                return
            ctrl.active_modal = "qi_form"
            ctrl.modal_payload = {"kind": kind, "task_id": t["id"] if t else "", "month": month, "cosmonaut_id": owner}
            return

        approve = p.get("decision") == "approve"
        note_for, message, done = "", "", ""
        if action == "qi_task_save":
            event = qi_plan.save_task(conn, cid, owner, month, p.get("category"), p.get("title"), t["id"] if t else "")
            done = "Task saved."
            if event:
                note_for, message = "manager", f"{user.name} edited a Quality Index task."
        elif action == "qi_task_delete":
            if not t:
                raise ValueError("That task does not exist.")
            done = "Task deleted."
            if qi_plan.delete_task(conn, t):
                note_for, message = "manager", f"{user.name} removed a Quality Index task."
        elif action == "qi_task_send":
            if not t:
                raise ValueError("That task does not exist.")
            qi_plan.send_task(conn, t)
            note_for, message, done = "manager", f"{user.name} sent a Quality Index task for your approval.", "Task sent to your reporting manager."
        elif action == "qi_task_submit":
            if not t:
                raise ValueError("That task does not exist.")
            qi_plan.submit_task(conn, t, p.get("note"), p.get("files"))
            note_for, message, done = "manager", f"{user.name} completed a Quality Index task: check the proof.", "Proof sent to your reporting manager."
        elif action == "qi_task_decide":
            if not t:
                raise ValueError("That task does not exist.")
            status = qi_plan.decide_task(conn, t, approve, p.get("comment"))
            done, message = {"approved": ("Task approved.", "A Quality Index task was approved."),
                             "done": ("Proof accepted.", "Your Quality Index task proof was accepted."),
                             "returned": ("Task sent back.", "A Quality Index task was sent back to you."),
                             "redo": ("Proof sent back.", "A Quality Index task proof was sent back to you.")}[status]
            note_for = "owner"
        elif action == "qi_month_rate":
            qi_plan.rate_month(conn, cid, owner, month, p.get("rating"), user.id, p.get("note"))
            note_for, message, done = "owner", "Your manager rated your Quality Index month.", "Rating saved."
    except ValueError as e:
        return fail(str(e))

    store.mark_dirty()
    ctrl.active_modal = None
    ctrl.set_flash(done, "success")
    if note_for:
        to = owner if note_for == "owner" else store.resolve_goal_manager(owner)
        try:
            store.add_notification(to, "Quality Index", message, link_section="c_goals" if note_for == "owner" else "c_reportees")
        except Exception:
            _log.exception("Quality Index notification failed")


def handle(ctrl: Any, action: str, payload: Any) -> None:
    from starapp.app import ActionDenied
    user = ctrl.current_user
    if user is None:
        raise ActionDenied("Sign in first.")
    p = _payload(payload)
    conn = store.db.conn
    active_cid = store.get_active_cycle_id()
    cyc = store.get_cycle(active_cid)
    today = ctrl._today_ist_iso()

    def fail(msg: str) -> None:
        ctrl.set_flash(msg, "error")

    def writable() -> bool:
        if not cyc or getattr(cyc, "status", "") not in ("active", "evaluating"):
            fail("There is no running cycle to save this in.")
            return False
        return True

    # ---------------- navigation (view state only)
    if action == "select_earning_index":
        if p.get("value") in ei.INDEX_KEYS or p.get("value") == "":      # "" = back to the list of the three indexes
            ctrl.earning_index_tab = p["value"]
        return
    if action == "select_reportee_earning_index":
        if p.get("value") in ei.INDEX_KEYS or p.get("value") == "":
            ctrl.reportee_index_tab = p["value"]
            ctrl.qi_seen = {}                                        # the New / Edited marks were for the last visit
        return
    if action == "qi_select_period":
        try:
            ctrl.qi_period = max(0, min(6, int(p.get("value") or 0)))
        except (TypeError, ValueError):
            ctrl.qi_period = 0
        return
    if action == "pi_select_date":
        v = str(p.get("value") or "")[:10]
        try:
            ei._d(v)
            ctrl.pi_date = v
        except ValueError:
            pass
        return
    if action == "pi_select_month":
        v = str(p.get("value") or "")[:7]
        try:
            ei._d(v + "-01")
            ctrl.pi_month = v
        except ValueError:
            pass
        return
    if action == "open_pi_ratings":                                  # the Rating window: all months' ratings (self or the manager of that person)
        owner = str(p.get("cosmonaut_id") or user.id)
        if not (owner == user.id or manages(user, owner)):
            raise ActionDenied("You can only see the ratings of your own timesheets or your direct reports'.")
        ctrl.active_modal = "pi_ratings"
        ctrl.modal_payload = {"cosmonaut_id": owner, "cycle_id": str(p.get("cycle_id") or "")}
        return
    if action == "open_pi_chart":                                    # the pie chart window: your own timesheets, or a direct report's (read only)
        owner = str(p.get("cosmonaut_id") or user.id)
        if not (owner == user.id or manages(user, owner)):
            raise ActionDenied("You can only see the pie chart of your own timesheets or your direct reports'.")
        ctrl.active_modal = "pi_chart"
        ctrl.modal_payload = {"cosmonaut_id": owner, "cycle_id": str(p.get("cycle_id") or "")}
        return
    if action == "open_qi_file":
        sid = str(p.get("value") or "")
        found = ei.qi_file(conn, sid)
        owner = found["owner"] if found else ""
        if not owner or not (owner == user.id or manages(user, owner) or ctrl._is_guardian_user()):
            raise ActionDenied("You cannot open this file.")
        ctrl.active_modal = "qi_proof"
        ctrl.modal_payload = {"sid": sid}
        return
    if action == "bu_select_person":
        if is_bu_head(user):
            ctrl.bu_selected_id = str(p.get("value") or "")
        return

    # ---------------- BU Head: the RI target of a mapped person, and the monthly RI the calculator works out
    def bu_person(allow_no_ri: bool = False):
        """The mapped person of this BU Head the action is about ('' payload -> denied), or None after a flash."""
        if not is_bu_head(user):
            raise ActionDenied("Only a BU Head can set the Revenue Index.")
        cid = str(p.get("cosmonaut_id") or p.get("value") or "")
        person = store.get_user_by_id(cid)
        if not person or ei.bu_head_of(conn, cid) != user.id:
            raise ActionDenied("That person is not mapped to your business unit.")
        if not ei.weights(getattr(person, "band", ""))["RI"]:
            fail(f"{person.name} is in {person.band}, which has no Revenue Index.")
            return None
        return person

    if action == "bu_save_ri":                                   # the target only: the monthly values come from the calculator
        person = bu_person()
        if person is None or not writable():
            return
        try:
            ei.set_ri_target(conn, active_cid, person.id, p.get("target"), user.id)
        except ValueError as e:
            return fail(str(e))
        store.mark_dirty()
        return ctrl.set_flash(f"Saved the Revenue Index target of {person.name}.", "success")

    if action == "bu_open_calc":
        person = bu_person()
        if person is None or not writable():
            return
        try:
            month = int(p.get("month") or 0)
        except (TypeError, ValueError):
            month = 0
        ctrl.active_modal = "bu_calc"
        ctrl.modal_payload = {"cosmonaut_id": person.id, "month": month if 1 <= month <= 6 else 0}
        return

    if action == "bu_calc_ri":                                   # Earning / Salary per month of the chosen month, calculated and stored here
        person = bu_person()
        if person is None or not writable():
            return
        try:
            month = int(p.get("month") or 0)
            value = ei.calc_ri(p.get("earning"), p.get("salary"))
            ei.set_ri_value(conn, active_cid, person.id, month, value, user.id, cyc.start_date, cyc.end_date, today, float(str(p.get("earning")).replace(",", "")), float(str(p.get("salary")).replace(",", "")))
        except ValueError as e:
            return fail(str(e))
        store.mark_dirty()
        ctrl.active_modal = None
        label = ei.cycle_months(cyc.start_date, cyc.end_date)[month - 1]["label"]
        ctrl.set_flash(f"Revenue Index {value:g} saved for {person.name}, {label}.", "success")
        try:
            store.add_notification(person.id, "Revenue Index updated", f"{user.name} saved your Revenue Index for {label}.", link_section="c_goals")
        except Exception:
            pass
        return

    # ---------------- Quality Index: the monthly plan (rules in qi_plan.py)
    if action in QI_WRITE_ACTIONS:
        return _handle_qi(ctrl, action, p, user, conn, cyc, active_cid, today, writable, fail)

    if action == "pi_save_day":
        if not ei.weights(getattr(user, "band", ""))["PI"] or getattr(user, "role", "") == ei.BU_HEAD_ROLE:
            raise ActionDenied("Timesheets are for cosmonauts.")
        if not writable():
            return
        try:
            total = ei.pi_save_day(conn, active_cid, user.id, p.get("date"), p.get("rows") or [], cyc.start_date, cyc.end_date, today)
        except ValueError as e:
            return fail(str(e))
        store.mark_dirty()
        ctrl.pi_date = str(p.get("date") or "")[:10]
        ctrl.set_flash(f"Timesheet saved: {ei.fmt_hours(total)} h on {ei._d(ctrl.pi_date).strftime('%d %b %Y')}.", "success")
        return

    if action == "pi_rate_months":                                   # the Save button of the Rating window: every month the manager changed, saved together
        cid = str(p.get("cosmonaut_id") or "")
        if not cid or not manages(user, cid):
            raise ActionDenied("You can only rate your direct reports.")
        if not writable():
            return
        try:
            n = ei.pi_rate_months(conn, active_cid, cid, p.get("ratings") or {}, user.id)
        except ValueError as e:
            return fail(str(e))
        store.mark_dirty()
        ctrl.set_flash(f"Ratings saved ({n} month{'s' if n != 1 else ''}).", "success")
        return
    if action == "pi_rate_month":                                    # the reporting manager rates ONE month of a direct report, 1-10; the average of the months is the index
        cid = str(p.get("cosmonaut_id") or "")
        if not cid or not manages(user, cid):
            raise ActionDenied("You can only rate your direct reports.")
        if not writable():
            return
        try:
            ei.pi_rate_month(conn, active_cid, cid, p.get("month"), p.get("rating"), user.id, p.get("note", ""))
        except ValueError as e:
            return fail(str(e))
        store.mark_dirty()
        ctrl.set_flash("Monthly rating saved.", "success")
        return
