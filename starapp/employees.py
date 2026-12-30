"""Guardian > Employees: who the people are, what they have scored, and every change the Guardian may make to them.

All rules are enforced here (the page only asks): only employees can be edited (never an admin or BU Head account), values are validated, a band does
not change under a running cycle, and nobody is ever deleted - they are deactivated, so their history stays."""
import re
import secrets
import time
from typing import Any, Dict, List, Optional, Tuple

from starapp import earning_index as ei
from starapp.band_criteria import BAND_LABELS
from starapp.clock import today_ist_iso
from starapp.cycles import compute_cycle_candidate_performance, compute_star_metrics
from starapp.models import current_iso_timestamp

try:
    import bcrypt
except ImportError:                                  # the offline bundle has none: passwords cannot be set there
    bcrypt = None

BANDS = ("B1", "B2", "B3", "B4", "B5", "B6")
ACTIVE, INACTIVE = "active", "inactive"
_NOT_TRACKS = ("EXEC", "BU")
_NAME_RE = re.compile(r"^[^\W\d_][^\d<>@,;:\"\\/|=+*]{1,79}$")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
_FIELD_LABELS = {"name": "Name", "email": "Email", "band": "Band", "track": "Role", "manager_id": "Reporting manager", "bu_head_id": "BU head",
                 "reviewer": "Badge reviewer"}
_TEMP_PASSWORD_BYTES = 9
NO_HASHING = "Passwords can only be set on the server."


# ------------------------------------------------------------------------------------------------------------------------------------------ reading
def _rows(store: Any, sql: str, args: tuple = ()) -> List[Dict[str, Any]]:
    cur = store.db.conn.execute(sql, args)
    names = [c[0] for c in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def _natural(value: str) -> list:
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", value)]


def tracks(store: Any) -> Dict[str, str]:
    return {r["code"]: r["name"] for r in _rows(store, "SELECT code, name FROM learning_tracks ORDER BY name") if r["code"] not in _NOT_TRACKS}


def managers(store: Any) -> List[Dict[str, Any]]:
    """Who can be picked as a reporting manager: active employees and admins."""
    return _rows(store, "SELECT id, name, email, band FROM users WHERE status = ? AND primary_role IN ('cosmonaut', 'guardian') ORDER BY name", (ACTIVE,))


def bu_heads(store: Any) -> List[Dict[str, Any]]:
    return _rows(store, "SELECT id, name, email FROM users WHERE status = ? AND primary_role = ? ORDER BY name", (ACTIVE, ei.BU_HEAD_ROLE))


def employees(store: Any) -> List[Dict[str, Any]]:
    """Every employee (active or not), in ID order. `emp_no` matches the Earning and Contribution pages."""
    people = _rows(store, """
        SELECT u.id, u.name, u.email, u.band, u.track_code, u.status, u.created_at, u.reporting_manager_id AS manager_id,
               COALESCE(m.name, '') AS manager, COALESCE(m.email, '') AS manager_email,
               COALESCE(h.id, '') AS bu_head_id, COALESCE(h.name, '') AS bu_head,
               EXISTS (SELECT 1 FROM user_role_assignments a WHERE a.user_id = u.id AND a.role_id = 'badge_reviewer') AS reviewer
        FROM users u
        LEFT JOIN users m ON m.id = u.reporting_manager_id
        LEFT JOIN bu_head_map b ON b.cosmonaut_id = u.id
        LEFT JOIN users h ON h.id = b.bu_head_id
        WHERE u.primary_role = 'cosmonaut'""")
    names = tracks(store)
    for n, p in enumerate(sorted(people, key=lambda p: _natural(p["id"])), 1):
        p.update(emp_no=n, emp_id=f"emp{n}", track=names.get(p["track_code"], p["track_code"] or ""), manager_id=p["manager_id"] or "",
                 band_title=BAND_LABELS.get(p["band"], {}).get("title", ""), active=str(p["status"] or ACTIVE).lower() == ACTIVE, reviewer=bool(p["reviewer"]))
    return sorted(people, key=lambda p: p["emp_no"])


def find(store: Any, user_id: str) -> Optional[Dict[str, Any]]:
    return next((p for p in employees(store) if p["id"] == user_id), None)


def scores(store: Any, cycle_id: str, people: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{user id: points and targets in `cycle_id`} - the same figures Choose Cycle shows. Without a cycle: nothing earned, today's targets."""
    cycle = store.get_cycle(cycle_id) if cycle_id else None
    stars, rows = {}, {}
    if cycle:
        users = [u for u in (store.get_user_by_id(p["id"]) for p in people) if u]
        rows = {r["user_id"]: r for r in compute_cycle_candidate_performance(cycle_id, store, users)}
        stars = compute_star_metrics(cycle_id, list(rows.values()), store)
    weights = store.get_kra_weightages(cycle_id if cycle else "")
    out = {}
    for p in people:
        sm, row = stars.get(p["id"]) or {}, rows.get(p["id"]) or {}
        band = str(row.get("band_code") or p["band"]).upper()
        w = weights.get(band, {})
        one = {"band": band, "badges": int(row.get("badges_earned", 0) or 0), "extra": int((sm.get("extra") or {}).get("stars", 0))}
        for key in ("learning", "earning", "contribution"):
            one[key] = int((sm.get(key) or {}).get("actual") or 0)
            one[f"{key}_target"] = w.get(key, 0)
        parts = {}
        if cycle and ei.uses_indexes(store.db.conn, cycle):
            breakdown = ei.earning_breakdown(store.db.conn, band, cycle_id, p["id"], cycle.start_date, cycle.end_date, today_ist_iso())
            parts = {i["key"]: i["pts"] for i in breakdown["items"]}
        for key, weight in (("RI", "ri"), ("QI", "qi"), ("PI", "pi")):
            one[weight] = round(float(parts.get(key, 0)), 2)
            one[f"{weight}_target"] = w.get(weight, 0)
        one["total"] = sum(min(one[k], one[f"{k}_target"]) for k in ("learning", "earning", "contribution"))
        out[p["id"]] = one
    return out


def cycle_history(store: Any, people: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One entry per person per cycle that has started, newest cycle first. A person is listed only in cycles they were part of."""
    out = []
    for cycle in sorted(store.get_all_cycles(), key=lambda c: str(c.start_date), reverse=True):
        if cycle.status == "upcoming":
            continue
        enrolled = {e.user_id for e in store.get_cycle_enrollments(cycle.id)}
        inside = [p for p in people if p["id"] in enrolled]
        got = scores(store, cycle.id, inside)
        out += [{"person": p, "cycle": cycle, **got[p["id"]]} for p in inside]
    return out


def changes(store: Any, user_id: str = "") -> List[Dict[str, Any]]:
    """What the Guardian changed, newest first."""
    where, args = ("AND cosmonaut_id = ?", (user_id,)) if user_id else ("", ())
    return _rows(store, f"SELECT timestamp, actor_name, cosmonaut_id, summary FROM activity_events WHERE (event_type LIKE 'employee_%' OR event_type LIKE 'band_%') {where} "
                        "ORDER BY timestamp DESC", args)


def goals(store: Any, user_id: str = "") -> List[Dict[str, Any]]:
    where, args = ("WHERE g.cosmonaut_id = ?", (user_id,)) if user_id else ("", ())
    return _rows(store, f"""SELECT g.cosmonaut_id, COALESCE(c.name, '') AS cycle, g.category, g.criteria, g.title, g.status, g.points, g.point_value,
                                   g.created_at, COALESCE(d.name, '') AS decided_by, g.decision_note
                            FROM cosmonaut_goals g LEFT JOIN performance_cycles c ON c.id = g.cycle_id LEFT JOIN users d ON d.id = g.decided_by
                            {where} ORDER BY c.start_date DESC, g.category, g.created_at""", args)


def submissions(store: Any, user_id: str = "") -> List[Dict[str, Any]]:
    where, args = ("WHERE s.cosmonaut_id = ?", (user_id,)) if user_id else ("", ())
    return _rows(store, f"""SELECT s.cosmonaut_id, COALESCE(c.name, '') AS cycle, b.code, b.title, s.attempt_number, s.status, s.submitted_at
                            FROM project_submissions s JOIN badges b ON b.id = s.badge_id LEFT JOIN performance_cycles c ON c.id = s.cycle_id
                            {where} ORDER BY s.submitted_at DESC""", args)


# ------------------------------------------------------------------------------------------------------------------------------------------ writing
def _log(store: Any, actor: Any, user_id: str, event: str, summary: str) -> None:
    store.add_activity(event_type=event, actor_id=actor.id, actor_name=actor.name, cosmonaut_id=user_id, badge_id="", summary=summary)


def _initials(name: str) -> str:
    words = name.split()
    return (words[0][0] + (words[-1][0] if len(words) > 1 else words[0][1:2])).upper()


def _clean(store: Any, data: Dict[str, Any], user_id: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """Validates the editable fields for a new ("" id) or an existing employee. Returns (values, "") or (None, why not)."""
    name = " ".join(str(data.get("name", "")).split())
    email = str(data.get("email", "")).strip().lower()
    band = str(data.get("band", "")).strip().upper()
    track = str(data.get("track", "")).strip().upper()
    manager_id = str(data.get("manager_id", "")).strip()
    bu_head_id = str(data.get("bu_head_id", "")).strip()
    if not _NAME_RE.match(name):
        return None, "Enter a name of 2 to 80 letters."
    if not _EMAIL_RE.match(email):
        return None, "Enter a valid email address."
    if store.db.conn.execute("SELECT 1 FROM users WHERE (lower(email) = ? OR lower(username) = ?) AND id != ?", (email, email, user_id)).fetchone():
        return None, f"{email} already belongs to another account."
    if band not in BANDS:
        return None, "Choose a band from B1 to B6."
    if track not in tracks(store):
        return None, "Choose a track from the list."
    if manager_id:
        if manager_id == user_id or manager_id not in {m["id"] for m in managers(store)}:
            return None, "Choose an active reporting manager other than the person."
        above, seen = manager_id, set()
        while above and above not in seen:                        # nobody may end up reporting to someone who reports to them
            seen.add(above)
            row = store.db.conn.execute("SELECT reporting_manager_id FROM users WHERE id = ?", (above,)).fetchone()
            above = (row[0] or "") if row else ""
            if user_id and above == user_id:
                return None, "That manager already reports to this person."
    if bu_head_id and bu_head_id not in {h["id"] for h in bu_heads(store)}:
        return None, "Choose a BU head from the list."
    reviewer = str(data.get("reviewer", "")).strip().lower() in ("1", "true", "on", "yes")
    return {"name": name, "email": email, "band": band, "track": track, "manager_id": manager_id, "bu_head_id": bu_head_id, "reviewer": reviewer}, ""


def _set_bu_head(store: Any, user_id: str, bu_head_id: str) -> None:
    with store.db.conn:
        store.db.conn.execute("DELETE FROM bu_head_map WHERE cosmonaut_id = ?", (user_id,))
        if bu_head_id:
            store.db.conn.execute("INSERT INTO bu_head_map (cosmonaut_id, bu_head_id, assigned_at) VALUES (?, ?, ?)", (user_id, bu_head_id, current_iso_timestamp()))


def _set_reviewer(store: Any, user_id: str, band: str, on: bool) -> None:
    with store.db.conn:
        if on:
            store.db.conn.execute("INSERT OR IGNORE INTO user_role_assignments (user_id, role_id, assigned_at) VALUES (?, 'badge_reviewer', ?)", (user_id, current_iso_timestamp()))
            store.db.conn.execute("INSERT INTO badge_reviewer_qualifications (user_id, min_band, max_band, is_active) VALUES (?, 'B1', ?, 1) "
                                  "ON CONFLICT(user_id) DO UPDATE SET is_active = 1", (user_id, band))
        else:
            store.db.conn.execute("DELETE FROM user_role_assignments WHERE user_id = ? AND role_id = 'badge_reviewer'", (user_id,))
            store.db.conn.execute("UPDATE badge_reviewer_qualifications SET is_active = 0 WHERE user_id = ?", (user_id,))


def _set_track(store: Any, user_id: str, band: str, code: str) -> None:
    name = tracks(store)[code]
    with store.db.conn:
        store.db.conn.execute("UPDATE users SET track_code = ?, learning_track = ?, role = ? WHERE id = ?", (code, name, name, user_id))
        store.db.conn.execute("DELETE FROM user_band_memberships WHERE user_id = ?", (user_id,))
        store.db.conn.execute("INSERT INTO user_band_memberships (user_id, band_code, track_code, assigned_at) VALUES (?, ?, ?, ?)", (user_id, band, code, current_iso_timestamp()))


def _refresh_enrolments(store: Any, user_id: str, values: Dict[str, Any]) -> None:
    """Cycles not started yet take the new band, track and manager; a running one takes only the new manager; ended ones are history."""
    status = {c.id: c.status for c in store.get_all_cycles()}
    for cid, state in status.items():
        if state == "closed":
            continue
        for enr in store.get_cycle_enrollments(cid):
            if enr.user_id != user_id:
                continue
            enr.reporting_manager_id = values["manager_id"]
            if state == "upcoming":
                enr.band_code, enr.track_code = values["band"], values["track"]
            store.save_cycle_enrollment(enr)


def _change_band(store: Any, actor: Any, person: Dict[str, Any], band: str) -> str:
    """Now if no cycle is running, otherwise when the next one starts (the running cycle's goals were set for the old band)."""
    from starapp.band_progress import _running_cycle_ids
    for move in store.get_band_moves(None, "pending"):
        if move["user_id"] == person["id"]:
            store.set_band_move_status(move["id"], "cancelled")
    running = _running_cycle_ids(store)
    cycle_id = running[0] if running else (store.get_active_cycle_id() or "")
    old = person["band"]
    if old == band:
        return ""
    store.add_band_move(person["id"], old, band, cycle_id, "pending" if running else "applied", actor.id, "Changed in Employees")
    if running:
        return f"Band {old} -> {band} applies when the next cycle starts."
    store.save_user_band_update(person["id"], band)
    return f"Band changed {old} -> {band}."


def _refresh_cache(store: Any, user_id: str) -> None:
    """The cached `User` objects are the app's user list: update them in place."""
    row = _rows(store, "SELECT * FROM users WHERE id = ?", (user_id,))[0]
    roles = [r["role_id"] for r in _rows(store, "SELECT role_id FROM user_role_assignments WHERE user_id = ?", (user_id,))]
    cached = [u for u in store.users.values() if u.id == user_id] or [store.get_user_by_id(user_id)]
    for u in cached:
        for key in ("name", "email", "username", "avatar", "band", "learning_track", "reporting_manager_id", "reporting_manager_name", "reporting_manager_band", "password"):
            setattr(u, key, row[key])
        u.roles = roles or [u.role]
    store.mark_dirty()


def _temp_password() -> Tuple[str, str]:
    plain = secrets.token_urlsafe(_TEMP_PASSWORD_BYTES)
    return plain, bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def _insert(store: Any, actor: Any, values: Dict[str, Any]) -> Tuple[str, str]:
    user_id = f"u_{int(time.time() * 1000)}"
    plain, hashed = _temp_password()
    now = current_iso_timestamp()
    with store.db.conn:
        store.db.conn.execute(
            "INSERT INTO users (id, username, email, name, band, password, primary_role, avatar, status, is_demo, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'cosmonaut', ?, ?, 0, ?)",
            (user_id, values["email"], values["email"], values["name"], values["band"], hashed, _initials(values["name"]), ACTIVE, now))
        store.db.conn.execute("INSERT INTO user_role_assignments (user_id, role_id, assigned_at) VALUES (?, 'cosmonaut', ?)", (user_id, now))
    _set_track(store, user_id, values["band"], values["track"])
    store.get_user_by_id(user_id)
    store.set_reporting_manager(user_id, values["manager_id"])
    _set_bu_head(store, user_id, values["bu_head_id"])
    _set_reviewer(store, user_id, values["band"], values["reviewer"])
    _refresh_cache(store, user_id)
    _enrol_in_running_cycle(store, user_id, values)
    _log(store, actor, user_id, "employee_added", f"{values['name']} added in band {values['band']}.")
    return user_id, plain


def _enrol_in_running_cycle(store: Any, user_id: str, values: Dict[str, Any]) -> None:
    from starapp.models import CycleEnrollment
    for cycle in store.get_all_cycles():
        if cycle.status in ("active", "evaluating"):
            store.save_cycle_enrollment(CycleEnrollment(
                id=f"enr_{cycle.id}_{user_id}", cycle_id=cycle.id, user_id=user_id, cycle_role="cosmonaut", band_code=values["band"], track_code=values["track"],
                base_salary=0.0, reporting_manager_id=values["manager_id"], status=ACTIVE, enrolled_at=current_iso_timestamp()))


def create(store: Any, actor: Any, data: Dict[str, Any]) -> Tuple[bool, str, str, str]:
    """(ok, message, new user id, temporary password)."""
    if bcrypt is None:
        return False, NO_HASHING, "", ""
    values, why = _clean(store, data, "")
    if values is None:
        return False, why, "", ""
    user_id, password = _insert(store, actor, values)
    return True, f"{values['name']} was added.", user_id, password


def update(store: Any, actor: Any, user_id: str, data: Dict[str, Any]) -> Tuple[bool, str]:
    person = find(store, user_id)
    if not person:
        return False, "Employee not found."
    data = {"reviewer": "yes" if person["reviewer"] else "", **data}      # the form has no reviewer field: keep what the person has
    values, why = _clean(store, data, user_id)
    if values is None:
        return False, why
    pending = next((m["to_band"] for m in store.get_band_moves(None, "pending") if m["user_id"] == user_id), person["band"])
    before = {**person, "track": person["track_code"], "band": pending}
    changed = [k for k in _FIELD_LABELS if before[k] != values[k]]
    if not changed:
        return True, "Nothing to change."
    if "reviewer" in changed and not values["reviewer"] and store.db.conn.execute(
            "SELECT 1 FROM badge_reviewer_assignments WHERE reviewer_id = ? AND status = 'pending'", (user_id,)).fetchone():
        return False, "This person still has a badge review to finish. Reassign it first."
    with store.db.conn:
        store.db.conn.execute("UPDATE users SET name = ?, email = ?, username = CASE WHEN lower(username) = lower(email) THEN ? ELSE username END, avatar = ? WHERE id = ?",
                              (values["name"], values["email"], values["email"], _initials(values["name"]), user_id))
        store.db.conn.execute("UPDATE users SET reporting_manager_name = ? WHERE reporting_manager_id = ?", (values["name"], user_id))
    _set_track(store, user_id, person["band"], values["track"])
    if "manager_id" in changed:
        store.set_reporting_manager(user_id, values["manager_id"])
    if "bu_head_id" in changed:
        _set_bu_head(store, user_id, values["bu_head_id"])
    if "reviewer" in changed:
        _set_reviewer(store, user_id, person["band"], values["reviewer"])
    band_note = _change_band(store, actor, person, values["band"]) if "band" in changed else ""
    _refresh_cache(store, user_id)
    band_now = store.db.conn.execute("SELECT band FROM users WHERE id = ?", (user_id,)).fetchone()[0]
    _refresh_enrolments(store, user_id, {**values, "band": band_now})
    names = {u["id"]: u["name"] for u in _rows(store, "SELECT id, name FROM users")}

    def shown(key: str, value: Any) -> str:
        if key == "reviewer":
            return "yes" if value else "no"
        return names.get(value, "none") if key.endswith("_id") else str(value)

    detail = "; ".join(f"{_FIELD_LABELS[k]}: {shown(k, before[k])} -> {shown(k, values[k])}" for k in changed)
    _log(store, actor, user_id, "employee_updated", f"{values['name']}: {detail}.")
    return True, f"Changes to {values['name']} were saved. {band_note}".strip()


def set_active(store: Any, actor: Any, user_id: str, active: bool) -> Tuple[bool, str]:
    person = find(store, user_id)
    if not person:
        return False, "Employee not found."
    if not active:
        reportees = store.db.conn.execute("SELECT COUNT(*) FROM users WHERE reporting_manager_id = ? AND status = ?", (user_id, ACTIVE)).fetchone()[0]
        if reportees:
            return False, f"{person['name']} is the reporting manager of {reportees} people. Give them a new manager first."
    with store.db.conn:
        store.db.conn.execute("UPDATE users SET status = ? WHERE id = ?", (ACTIVE if active else INACTIVE, user_id))
    store.mark_dirty()
    word = "reactivated" if active else "deactivated"
    _log(store, actor, user_id, f"employee_{word}", f"{person['name']} {word}.")
    return True, f"{person['name']} was {word}."



# ------------------------------------------------------------------------------------------------------------------------------------------- export
def export_sheets(store: Any, cycle_id: str, when: Any) -> List[Tuple[str, List[str], List[list]]]:
    """Every employee's data as workbook sheets. `when` formats a stored UTC timestamp for reading. Passwords are never read."""
    people = employees(store)
    by_id = {p["id"]: p for p in people}
    cycle = store.get_cycle(cycle_id) if cycle_id else None
    now = scores(store, cycle.id if cycle else "", people)
    points = ["Learning", "Learning target", "Earning", "Earning target", "Contribution", "Contribution target", "Total (of 100)", "Extra points", "Badges earned"]
    parts = ["Revenue points", "Revenue target", "Quality points", "Quality target", "Time points", "Time target"]

    def scored(s: Dict[str, Any]) -> list:
        return [s["learning"], s["learning_target"], s["earning"], s["earning_target"], s["contribution"], s["contribution_target"], s["total"], s["extra"], s["badges"]]

    def split(s: Dict[str, Any]) -> list:
        return [s["ri"], s["ri_target"], s["qi"], s["qi_target"], s["pi"], s["pi_target"]]

    def who(user_id: str) -> list:
        return [by_id[user_id]["emp_id"], by_id[user_id]["name"]]

    directory = [[p["emp_id"], p["name"], p["email"], "Active" if p["active"] else "Inactive", p["band"], p["band_title"], p["track"], p["manager"], p["manager_email"],
                  p["bu_head"], "Yes" if p["reviewer"] else "No", when(p["created_at"]), cycle.name if cycle else "", *scored(now[p["id"]]), *split(now[p["id"]])]
                 for p in people]
    history = [[*who(h["person"]["id"]), h["cycle"].name, h["cycle"].status.title(), h["band"], *scored(h), *split(h)] for h in cycle_history(store, people)]
    goal_rows = [[*who(g["cosmonaut_id"]), g["cycle"], g["category"].title(), g["criteria"], g["title"], g["status"].replace("_", " ").title(), g["points"],
                  g["point_value"], when(g["created_at"]), g["decided_by"], g["decision_note"]] for g in goals(store) if g["cosmonaut_id"] in by_id]
    badge_rows = [[*who(s["cosmonaut_id"]), s["cycle"], s["code"], s["title"], s["attempt_number"], str(s["status"]).replace("_", " ").title(), when(s["submitted_at"])]
                  for s in submissions(store) if s["cosmonaut_id"] in by_id]
    log = [[when(c["timestamp"]), *(who(c["cosmonaut_id"]) if c["cosmonaut_id"] in by_id else ["", ""]), c["summary"], c["actor_name"]] for c in changes(store)]
    return [
        ("Employees", ["Emp ID", "Name", "Email", "Status", "Band", "Band title", "Role", "Reporting manager", "Manager email", "BU head", "Badge reviewer", "Added on",
                       "Cycle", *points, *parts], directory),
        ("Cycle history", ["Emp ID", "Name", "Cycle", "Cycle status", "Band in cycle", *points, *parts], history),
        ("Goals", ["Emp ID", "Name", "Cycle", "Type", "Criteria", "Goal", "Status", "Points earned", "Points possible", "Created", "Decided by", "Decision note"], goal_rows),
        ("Badge submissions", ["Emp ID", "Name", "Cycle", "Badge code", "Badge", "Attempt", "Status", "Submitted"], badge_rows),
        ("Changes", ["When", "Emp ID", "Name", "What changed", "By"], log),
    ]
