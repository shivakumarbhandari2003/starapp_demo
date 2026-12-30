"""Cycle-wise progress of one cosmonaut (owner's request 2026-12-07): the performance year (e.g. 26-27) has two cycles (H1 Apr-Sep, H2 Oct-Mar), a band's mandatory badges are split
50/50 between them (`band_criteria.split_badges`) and the person's progress is counted per cycle from the GOALS the reporting manager has verified:

* Learning     = accepted Learning goals / the badges this cycle asks for (each Learning goal names its Power: Tech, Domain or Leadership);
* Earning      = accepted Earning goals / Earning goals set (rejected ones do not count);
* Contribution = approved points / points of the Contribution goals set (rejected ones do not count).

The cycle's progress is the three percentages weighted by the band's weightages (Learning / Earning / Contribution), so it only moves when the manager accepts a goal.
Everything is derived from `cosmonaut_goals` (nothing is stored): one small grouped query per cycle."""
import datetime as _dt
import zlib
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
    w = store.get_kra_weightages(cid or "").get(band, {"learning": 0, "earning": 0, "contribution": 0})
    g = _goal_counts(store, user.id, cid) if cid else _goal_counts_empty()
    target = split_badges(band, slot)
    target_total = sum(target.values())
    set_by = {p: g["learning"][p][0] for p in POWERS}
    earned = _earned_badges(store, user.id, cid, band) if cid else {}
    done_by = {p: max(g["learning"][p][1], earned.get(p, 0)) for p in POWERS}        # a verified goal and an earned badge are the same piece of work: count the larger
    learning_done = sum(min(done_by[p], target[p]) for p in POWERS) + g["learning_other"][1]
    learning_set = sum(set_by.values()) + g["learning_other"][0]
    e_set, e_done = g["earning"]
    c_set, c_done, _, c_points = g["contribution"]
    earn_pct, earn_extra = _pct(e_done, e_set), {}
    if cycle is not None and cid:                                    # a running / new cycle measures Earning with the three fixed indexes (RI / QI / PI)
        from starapp import earning_index as _ei
        from starapp.clock import today_ist_iso
        if _ei.uses_indexes(store.db.conn, cycle):
            bd = _ei.earning_breakdown(store.db.conn, band, cid, user.id, cycle.start_date, cycle.end_date, today_ist_iso())
            if bd["items"]:
                earn_pct, earn_extra = bd["pct"], {"pts": bd["pts"], "weight": bd["weight"], "indexes": {i["key"]: i["pts"] for i in bd["items"]}}
    parts = {"learning": _pct(learning_done, target_total), "earning": earn_pct, "contribution": _pct(c_points, w["contribution"])}
    overall = int(round(sum(w[k] * parts[k] for k in parts) / sum(w[k] for k in parts))) if sum(w[k] for k in parts) else 0
    return {
        "slot": slot, "label": cycle_slot_label(slot), "state": state, "cycle_id": cid, "cycle_name": getattr(cycle, "name", "") if cycle is not None else "",
        "band": band, "title": BAND_LABELS.get(band, {}).get("title", ""), "weights": {k: w[k] for k in parts}, "pct": overall,
        "learning": {"target": target, "target_total": target_total, "set": set_by, "done": done_by, "set_total": learning_set, "done_total": learning_done, "pct": parts["learning"]},
        "earning": {"set": e_set, "done": e_done, "pct": parts["earning"], **earn_extra},
        "contribution": {"set": c_set, "done": c_done, "points": c_points, "possible": w["contribution"], "pct": parts["contribution"]},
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


SAMPLE_MONTHS = ("May", "Jun", "Jul")          # the calendar months that get sample bars when a caller asks for them (the app does not)


SAMPLE_RANGE = (25, 95)            # the lowest and highest sample bar, so the chart shows lows, highs and averages instead of a wall of 100s


def _sample_value(user_id: str, kind: str, month_no: int) -> int:
    """A repeatable pseudo-random value (SAMPLE_RANGE) for one person, section and month: it differs from month to month and section to section, and a reload never changes it."""
    lo, hi = SAMPLE_RANGE
    return lo + zlib.crc32(f"{user_id}|{kind}|{month_no}".encode()) % (hi - lo + 1)


def _month_frame(cycle: Any, today: str) -> Any:
    """(months, last, status): the six month buckets of the cycle and the index of the latest month that has begun (-1 for an upcoming cycle). The cycle's own status decides
    whether it runs; its dates only place "today" inside it."""
    from starapp import earning_index as _ei
    months = _ei.cycle_months(cycle.start_date, cycle.end_date)
    status = getattr(cycle, "status", "")
    t = _ei.effective_today(cycle.start_date, cycle.end_date, today)
    last = -1 if status == "upcoming" else max((i for i, m in enumerate(months) if m["start"] <= t), default=-1)
    return months, last, status


def month_progress(store: Any, user: Any, cycle: Any, stars: Dict[str, Any], kinds: Any, today: str, sample: bool = False) -> List[Dict[str, Any]]:
    """The six months of the cycle, each with the percentage of the band's target reached by the END of that month, per section in `kinds` (cumulative, so it only
    moves when a badge is approved / a goal is accepted / an index is entered): [{no, label, state: past|now|future, vals: {kind: pct | None}}].
    Learning = badges approved by the Guardian x STARS_PER_BADGE, Contribution = accepted goal points, Earning = the RI / QI / PI progress using only the data up to that month.
    The latest month reached shows the figure of `stars` (the same number as the gauge), earlier months can never exceed it for Learning / Contribution.
    `sample` (demo mode only) fills the months of SAMPLE_MONTHS that have not happened yet with varied SAMPLE bars (flagged `sample: True`, never stored) so the chart can be seen with data."""
    from starapp import earning_index as _ei
    from starapp.band_criteria import STARS_PER_BADGE
    conn, uid, cid = store.db.conn, user.id, cycle.id
    months, last, status = _month_frame(cycle, today)
    kinds = [k for k in kinds if (stars.get(k) or {}).get("target")]
    dated: Dict[str, List[Any]] = {}
    if "learning" in kinds:
        dated["learning"] = [(str(r[1])[:10], STARS_PER_BADGE) for r in conn.execute(
            "SELECT badge_id, MIN(reviewed_at) FROM assessment_marksheets WHERE cosmonaut_id = ? AND assessor_role = 'guardian' AND LOWER(decision) IN ('approve', 'approved') GROUP BY badge_id", (uid,))]
    if "contribution" in kinds:
        dated["contribution"] = [(str(r[0])[:10], int(r[1] or 0)) for r in conn.execute(
            "SELECT COALESCE(NULLIF(evaluated_at, ''), NULLIF(decided_at, ''), updated_at), points FROM cosmonaut_goals WHERE cosmonaut_id = ? AND cycle_id = ? AND category = 'contribution' AND status = 'accepted'", (uid, cid))]
    band = str(stars.get("band") or getattr(user, "band", "") or "").upper()
    w = _ei.weights(band, cid)
    use_index = "earning" in kinds and _ei.uses_indexes(conn, cycle)
    ri, qi, pi = ((_ei.get_ri(conn, cid, uid), _ei.qi_rows(conn, cid, uid, cycle.start_date, cycle.end_date, today), _ei.pi_month_ratings(conn, cid, uid)) if use_index else (None, None, None))
    out, prev = [], {}
    for i, m in enumerate(months):
        end_iso, vals = m["end"].isoformat(), {}
        for k in kinds:
            final = int(stars[k].get("pct") or 0)
            if i > last:
                vals[k] = None
            elif i == last:
                vals[k] = final
            elif k == "earning":
                if use_index and w:
                    ri_m = {**ri, "values": {n: v for n, v in ri["values"].items() if n <= m["no"]}}
                    pts = (_ei.ri_progress(ri_m, w["RI"])["pts"] if w["RI"] else 0) + (_ei.qi_progress(qi[:m["no"]], w["QI"])["pts"] if w["QI"] else 0) \
                        + (_ei.pi_progress({n: r for n, r in pi.items() if n <= m["no"]}, w["PI"])["pts"] if w["PI"] else 0)
                    vals[k] = _pct(pts, sum(w.values()))
                else:
                    vals[k] = None
            else:
                got = sum(p for d, p in dated[k] if d <= end_iso)
                vals[k] = min(final, _pct(got, stars[k]["target"]))
        prev.update({k: v for k, v in vals.items() if v is not None})
        is_sample = sample and m["start"].strftime("%b") in SAMPLE_MONTHS and i > last and all(v is None for v in vals.values()) and status != "upcoming" and bool(prev)
        if is_sample:
            vals = {k: _sample_value(uid, k, m["no"]) for k in kinds if k in prev}
        state = "sample" if is_sample else ("now" if i == last and status in ("active", "evaluating") else ("past" if i <= last else "future"))
        out.append({"no": m["no"], "label": m["start"].strftime("%b"), "full": m["start"].strftime("%b %Y"), "state": state, "sample": is_sample, "vals": vals})
    return out

def _cumulative(rows: List[Any], end_iso: str) -> float:
    """The sum of the weights of the dated rows that fall on or before `end_iso` (ISO dates compare as text)."""
    return sum(w for d, w in rows if d <= end_iso)


def _sample_between(user_id: str, tag: str, month_no: int, lo: int, hi: int) -> int:
    return lo + zlib.crc32(f"{user_id}|{tag}|{month_no}".encode()) % (hi - lo + 1)


def trend_series(store: Any, user: Any, cycle: Any, scope: str, today: str, sample: bool = False) -> Dict[str, Any]:
    """The monthly trend the Dashboard draws as an area chart, by scope: {title, unit, vmax (None = pick), months: [{no, label, full, state, sample}], series: [{key, name, vals}]}.
    All = goals set vs completed, Learning = badges submitted vs earned, Contribution = contribution points set vs earned (cumulative counts at the end of each month);
    Earning = the band's RI / QI / PI indexes, each as a percentage of its maximum (the month's Revenue value over the target, the month's average Quality rating and
    the manager's Productivity rating, out of 10). A month that has not begun is None. `sample` (demo mode) fills SAMPLE_MONTHS like `month_progress` does."""
    from starapp import earning_index as _ei
    conn, uid, cid = store.db.conn, user.id, cycle.id
    months, last, status = _month_frame(cycle, today)
    n = len(months)
    frame = [{"no": m["no"], "label": m["start"].strftime("%b"), "full": m["start"].strftime("%b %Y"), "state": "future", "sample": False} for m in months]
    for i in range(last + 1):
        frame[i]["state"] = "past"
    if last >= 0 and status in ("active", "evaluating"):
        frame[last]["state"] = "now"
    sample_slots = [i for i in range(last + 1, n) if sample and last >= 0 and status != "upcoming" and months[i]["start"].strftime("%b") in SAMPLE_MONTHS]
    for i in sample_slots:
        frame[i].update(state="sample", sample=True)
    out: Dict[str, Any] = {"months": frame, "series": [], "unit": "", "vmax": None, "title": ""}

    def cumulative(key_a: str, name_a: str, key_b: str, name_b: str, wide: List[Any], done: List[Any], unit: str, title: str) -> None:
        """Two cumulative series: `wide` (set / submitted) and `done` (completed / earned), the second never above the first."""
        a: List[Any] = [None] * n
        b: List[Any] = [None] * n
        for i in range(last + 1):
            end_iso = months[i]["end"].isoformat()
            b[i] = _cumulative(done, end_iso)
            a[i] = max(_cumulative(wide, end_iso), b[i])
        for i in sample_slots:
            b[i] = (b[i - 1] or 0) + _sample_between(uid, scope + "d", months[i]["no"], 0, 2)
            a[i] = max((a[i - 1] or 0) + _sample_between(uid, scope + "w", months[i]["no"], 0, 2), b[i])
        out.update(title=title, unit=unit, series=[{"key": key_a, "name": name_a, "vals": a}, {"key": key_b, "name": name_b, "vals": b}])

    if scope == "learning":
        earned = [(str(r[1])[:10], 1) for r in conn.execute(
            "SELECT badge_id, MIN(reviewed_at) FROM assessment_marksheets WHERE cosmonaut_id = ? AND assessor_role = 'guardian' AND LOWER(decision) IN ('approve', 'approved') GROUP BY badge_id", (uid,))]
        submitted = [(str(r[1])[:10], 1) for r in conn.execute("SELECT badge_id, MIN(submitted_at) FROM project_submissions WHERE cosmonaut_id = ? GROUP BY badge_id", (uid,))]
        cumulative("submitted", "Badges submitted", "earned", "Badges earned", submitted, earned, "badges", "Badge progress")
    elif scope == "contribution":
        goals = conn.execute("SELECT status, created_at, COALESCE(NULLIF(evaluated_at, ''), NULLIF(decided_at, ''), updated_at), COALESCE(points, 0), COALESCE(point_value, 0) FROM cosmonaut_goals "
                             "WHERE cosmonaut_id = ? AND cycle_id = ? AND category = 'contribution' AND status != 'rejected'", (uid, cid)).fetchall()
        cumulative("set", "Points set", "earned", "Points earned", [(str(g[1])[:10], g[4]) for g in goals],
                   [(str(g[2])[:10], g[3]) for g in goals if g[0] == "accepted"], "points", "Contribution points")
    elif scope == "earning":
        out.update(title="Earning indexes", unit="%", vmax=100)
        band = str(getattr(user, "band", "") or "").upper()
        active = _ei.active_indexes(band) if _ei.uses_indexes(conn, cycle) else []
        ri, qi, pi = _ei.get_ri(conn, cid, uid), _ei.qi_rows(conn, cid, uid, cycle.start_date, cycle.end_date, today), _ei.pi_month_ratings(conn, cid, uid)
        for key in active:
            vals: List[Any] = [None] * n
            for i in range(last + 1):
                no = months[i]["no"]
                if key == "RI":
                    v = ri["values"].get(no)
                    vals[i] = min(100, round(v * 100 / ri["target"])) if (v is not None and ri.get("target")) else None
                elif key == "QI":
                    rated = [r["sub"]["rating"] for r in qi if r["no"] == no and r.get("sub") and r["sub"].get("rating") is not None]
                    vals[i] = round(sum(rated) * 10 / len(rated)) if rated else None
                else:
                    vals[i] = pi[no]["rating"] * 10 if no in pi else None
            for i in sample_slots:
                vals[i] = _sample_between(uid, key, months[i]["no"], 40, 95)
            out["series"].append({"key": key, "name": _ei.INDEX_LABELS[key], "vals": vals})
    else:
        goals = conn.execute("SELECT status, created_at, COALESCE(NULLIF(evaluated_at, ''), NULLIF(decided_at, ''), updated_at) FROM cosmonaut_goals WHERE cosmonaut_id = ? AND cycle_id = ? AND status != 'rejected'", (uid, cid)).fetchall()
        cumulative("set", "Goals set", "done", "Goals completed", [(str(g[1])[:10], 1) for g in goals], [(str(g[2])[:10], 1) for g in goals if g[0] == "accepted"], "goals", "Goals progress")
    return out
