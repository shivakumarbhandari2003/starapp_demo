"""Controller actions of the Earning indexes (RI / QI / PI). Every rule is checked here on the server, never just by hiding a button:

* the BU Head only touches the people mapped to them (RI target + monthly values);
* a cosmonaut only writes their own QI submissions and timesheets;
* a reporting manager only rates their own direct reports.
Writes happen in the active cycle only (the controller already refuses every non-safe action in a closed cycle).
"""
from __future__ import annotations

import json
from typing import Any, Dict

from starapp import earning_index as ei
from starapp.storage import store

EARNING_ACTIONS = frozenset({
    "bu_save_ri", "bu_open_calc", "bu_calc_ri", "bu_select_person",
    "select_earning_index", "select_reportee_earning_index",
    "qi_submit", "qi_rate", "qi_select_period", "open_qi_file",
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
        return
    if action == "qi_select_period":
        try:
            ctrl.qi_period = max(0, min(ei.QI_PERIODS, int(p.get("value") or 0)))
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
        owner = ei.qi_owner(conn, sid)
        if not owner or not (owner == user.id or manages(user, owner) or ctrl._is_guardian_user()):
            raise ActionDenied("You cannot open this file.")
        if not ei.qi_file(conn, sid):
            return ctrl.set_flash("There is no file to show for this submission.", "info")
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

    # ---------------- cosmonaut: Quality Index submission
    if action == "qi_submit":
        if not ei.weights(getattr(user, "band", ""))["QI"] or getattr(user, "role", "") == ei.BU_HEAD_ROLE:
            raise ActionDenied("The Quality Index is for cosmonauts.")
        if not writable():
            return
        try:
            ei.qi_submit(conn, active_cid, user.id, p.get("period"), p.get("note", ""), p.get("file_name", ""), p.get("file_payload", ""), cyc.start_date, cyc.end_date, today)
        except ValueError as e:
            return fail(str(e))
        store.mark_dirty()
        ctrl.qi_period = 0
        ctrl.set_flash("Sent to your reporting manager.", "success")
        mgr = getattr(user, "reporting_manager_id", "") or ""
        if mgr:
            try:
                store.add_notification(mgr, "Quality Index submission", f"{user.name} sent a Quality Index submission to rate.", link_section="c_reportees")
            except Exception:
                pass
        return

    # ---------------- reporting manager: rate a QI submission / the PI
    if action == "qi_rate":
        owner = ei.qi_owner(conn, str(p.get("submission_id") or ""))
        if not owner or not manages(user, owner):
            raise ActionDenied("You can only rate the submissions of your direct reports.")
        if not writable():
            return
        try:
            ei.qi_rate(conn, p.get("submission_id"), p.get("rating"), user.id, p.get("note", ""))
        except ValueError as e:
            return fail(str(e))
        store.mark_dirty()
        ctrl.set_flash("Rating saved.", "success")
        return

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
