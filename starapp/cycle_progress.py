"""Cycle-wise progress of one cosmonaut (owner's request 2026-12-07): the performance year (e.g. 26-27) has two cycles (H1 Apr-Sep, H2 Oct-Mar), a band's mandatory badges are split
50/50 between them (`band_criteria.split_badges`) and the person's progress is counted per cycle from the GOALS the reporting manager has verified:

* Learning     = accepted Learning goals / the badges this cycle asks for (each Learning goal names its Power: Tech, Domain or Leadership);
* Earning      = accepted Earning goals / Earning goals set (rejected ones do not count);
* Contribution = approved points / points of the Contribution goals set (rejected ones do not count).

The cycle's progress is the three percentages weighted by the band's weightages (Learning / Earning / Contribution), so it only moves when the manager accepts a goal.
Everything is derived from `cosmonaut_goals` (nothing is stored): one small grouped query per cycle."""
import datetime as _dt
from typing import Any, Dict, List, Optional

from starapp.band_criteria import POWERS, BAND_LABELS, cycle_slot, cycle_slot_label, power_group, split_badges

_SPAN_DAYS = 330          # a cycle of the other slot belongs to the same year when it starts within this many days of the shown one


def _days(iso: str) -> Optional[int]:
    try:
        return _dt.date.fromisoformat(str(iso)[:10]).toordinal()
    except (TypeError, ValueError):
        return None


def _pct(done: float, total: float) -> int:
    return int(round(min(1.0, done / total) * 100)) if total > 0 else 0


def _goal_counts(store: Any, user_id: str, cycle_id: str) -> Dict[str, Any]:
    """One grouped query: per category and Power (the `criteria` text of a Learning goal), goals set (not rejected), accepted goals and the points."""
    out: Dict[str, Any] = {"learning": {p: [0, 0] for p in POWERS}, "learning_other": [0, 0], "earning": [0, 0], "contribution": [0, 0, 0, 0]}
    rows = store.db.conn.execute(
        "SELECT category, criteria, status, COUNT(*), COALESCE(SUM(point_value), 0), COALESCE(SUM(points), 0) FROM cosmonaut_goals "
        "WHERE cosmonaut_id = ? AND cycle_id = ? AND status != 'rejected' GROUP BY category, criteria, status", (user_id, cycle_id)).fetchall()
    for cat, crit, status, n, value, pts in rows:
        done = n if status == "accepted" else 0
        if cat == "learning":
            slot = out["learning"].get(crit) or out["learning_other"]
            slot[0] += n
            slot[1] += done
        elif cat == "earning":
            out["earning"][0] += n
            out["earning"][1] += done
        elif cat == "contribution":
            c = out["contribution"]
            c[0] += n
            c[1] += done
            c[2] += value
            c[3] += pts if status == "accepted" else 0
    return out


def _earned_badges(store: Any, user_id: str, cycle_id: str, band: str) -> Dict[str, int]:
    """Badges of the person's band that the Guardian approved in this cycle, per Power: the Learning work that is finished even when no Learning goal was set for it."""
    rows = store.db.conn.execute(
        "SELECT COALESCE(p.power_name, ''), COUNT(DISTINCT m.badge_id) FROM assessment_marksheets m JOIN badges b ON b.id = m.badge_id "
        "LEFT JOIN badge_powers p ON p.badge_id = b.id WHERE m.cosmonaut_id = ? AND m.cycle_id = ? AND UPPER(b.target_band) = ? AND m.assessor_role = 'guardian' "
        "AND LOWER(m.decision) IN ('approve', 'approved') GROUP BY COALESCE(p.power_name, '')", (user_id, cycle_id, band)).fetchall()
    out: Dict[str, int] = {}
    for name, n in rows:
        group = power_group(name)
        if group:
            out[group] = out.get(group, 0) + int(n)
    return out


def _slot_progress(store: Any, user: Any, slot: int, cycle: Optional[Any], state: str) -> Dict[str, Any]:
    band = str(getattr(user, "band", "") or "").upper()
    cid = getattr(cycle, "id", "") if cycle is not None else ""
    if cid:
        enr = next((e for e in store.get_cycle_enrollments(cid) if e.user_id == user.id), None)
        band = str(getattr(enr, "band_code", "") or band).upper()
    w = store.get_kra_weightages().get(band, {"learning": 0, "earning": 0, "contribution": 0})
    g = _goal_counts(store, user.id, cid) if cid else _goal_counts_empty()
    target = split_badges(band, slot)
    target_total = sum(target.values())
    set_by = {p: g["learning"][p][0] for p in POWERS}
    earned = _earned_badges(store, user.id, cid, band) if cid else {}
    done_by = {p: max(g["learning"][p][1], earned.get(p, 0)) for p in POWERS}        # a verified goal and an earned badge are the same piece of work: count the larger
    learning_done = sum(min(done_by[p], target[p]) for p in POWERS) + g["learning_other"][1]
    learning_set = sum(set_by.values()) + g["learning_other"][0]
    e_set, e_done = g["earning"]
    c_set, c_done, c_possible, c_points = g["contribution"]
    earn_pct, earn_extra = _pct(e_done, e_set), {}
    if cycle is not None and cid:                                    # a running / new cycle measures Earning with the three fixed indexes (RI / QI / PI)
        from starapp import earning_index as _ei
        from starapp.clock import today_ist_iso
        if _ei.uses_indexes(store.db.conn, cycle):
            bd = _ei.earning_breakdown(store.db.conn, band, cid, user.id, cycle.start_date, cycle.end_date, today_ist_iso())
            if bd["items"]:
                earn_pct, earn_extra = bd["pct"], {"pts": bd["pts"], "weight": bd["weight"], "indexes": {i["key"]: i["pts"] for i in bd["items"]}}
    parts = {"learning": _pct(learning_done, target_total), "earning": earn_pct, "contribution": _pct(c_points, c_possible)}
    overall = int(round(sum(w[k] * parts[k] for k in parts) / sum(w.values()))) if sum(w.values()) else 0
    return {
        "slot": slot, "label": cycle_slot_label(slot), "state": state, "cycle_id": cid, "cycle_name": getattr(cycle, "name", "") if cycle is not None else "",
        "band": band, "title": BAND_LABELS.get(band, {}).get("title", ""), "weights": dict(w), "pct": overall,
        "learning": {"target": target, "target_total": target_total, "set": set_by, "done": done_by, "set_total": learning_set, "done_total": learning_done, "pct": parts["learning"]},
        "earning": {"set": e_set, "done": e_done, "pct": parts["earning"], **earn_extra},
        "contribution": {"set": c_set, "done": c_done, "points": c_points, "possible": c_possible, "pct": parts["contribution"]},
    }


def _goal_counts_empty() -> Dict[str, Any]:
    return {"learning": {p: [0, 0] for p in POWERS}, "learning_other": [0, 0], "earning": [0, 0], "contribution": [0, 0, 0, 0]}


def cycle_progress_for(store: Any, user: Any, cycle_id: Optional[str] = None) -> Dict[str, Any]:
    """{'slots': [cycle 1, cycle 2], 'current': slot} for a cosmonaut. The cycle on screen (the active one unless `cycle_id` is given) fills its slot; the other slot is the
    nearest cycle of that kind within a year (closed or not started yet), or empty when there is none."""
    shown = store.get_cycle(cycle_id or store.get_effective_read_cycle_id())
    if shown is None:
        return {"slots": [_slot_progress(store, user, s, None, "none") for s in (1, 2)], "current": 1}
    mine = cycle_slot(shown.start_date)
    other = 2 if mine == 1 else 1
    origin = _days(shown.start_date)
    best, best_gap = None, None
    for c in store.get_all_cycles():
        d = _days(c.start_date)
        # Cycle 2 follows Cycle 1 and Cycle 1 comes before Cycle 2: look forward from a Cycle 1, backward from a Cycle 2
        if c.id == shown.id or d is None or origin is None or cycle_slot(c.start_date) != other or not 0 < (d - origin if mine == 1 else origin - d) <= _SPAN_DAYS:
            continue
        if best_gap is None or abs(d - origin) < best_gap:
            best, best_gap = c, abs(d - origin)
    running = getattr(shown, "status", "") in ("active", "evaluating")
    by_slot = {mine: _slot_progress(store, user, mine, shown, "current" if running else "closed")}
    if best is not None:
        status = getattr(best, "status", "")
        by_slot[other] = _slot_progress(store, user, other, best, "closed" if status == "closed" else ("current" if status in ("active", "evaluating") else "next"))
    else:
        by_slot[other] = _slot_progress(store, user, other, None, "next" if other == 2 else "none")
    return {"slots": [by_slot[1], by_slot[2]], "current": mine}


def learning_plan(store: Any, user: Any, cycle_id: str) -> Dict[str, Any]:
    """What the Set Goals page asks for in Learning this cycle: the badges per Power for the cycle on screen, how many are already set and the next cycle's share."""
    prog = cycle_progress_for(store, user, cycle_id)
    me = next(s for s in prog["slots"] if s["slot"] == prog["current"])
    nxt = next(s for s in prog["slots"] if s["slot"] != prog["current"])
    return {"label": me["label"], "band": me["band"], "target": me["learning"]["target"], "set": me["learning"]["set"], "other_label": nxt["label"],
            "other_target": nxt["learning"]["target"], "total": me["learning"]["target_total"], "set_total": me["learning"]["set_total"]}
