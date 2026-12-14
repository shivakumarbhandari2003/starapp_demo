"""Earning = three fixed indexes per band: Revenue Index (RI), Quality Index (QI) and Productivity Index (PI).

Every band has ONE KPI per index (B1 has no RI), each worth a fixed share of the band's Earning weightage:

    band   Earning   RI   QI   PI
    B1       30 %     -   20   10
    B2/B3    40 %    20   10   10
    B4-B6    70 %    30   30   10

* RI - the BU Head sets one target per mapped person and enters one value (RI_MIN..RI_MAX) per month; progress = average of the entered months / target
  (capped at 100 %) x the band's RI share.
* QI - the cosmonaut sends one note / image / document in each of 12 fixed periods of the cycle (late is allowed); the reporting manager rates each 1-10;
  progress = average rating / 10 x the band's QI share. A period nobody submitted or rated is empty (null) and is not in the average.
* PI - the cosmonaut fills one timesheet per day (several rows: work type, hours + minutes, note); in the last month of the cycle the reporting manager gives
  one rating 1-10; progress = rating / 10 x the band's PI share.

Everything here works on a sqlite connection, so the controller, the views, the tests and the demo-data script share one set of rules.
"""
from __future__ import annotations

import calendar
import datetime as _dt
import uuid
from typing import Any, Dict, List, Optional, Tuple

from starapp.models import current_iso_timestamp

# ---------------------------------------------------------------- constants
INDEX_KEYS = ("RI", "QI", "PI")
INDEX_LABELS = {"RI": "Revenue Index", "QI": "Quality Index", "PI": "Productivity Index"}
INDEX_WEIGHTS: Dict[str, Dict[str, int]] = {
    "B1": {"RI": 0, "QI": 20, "PI": 10},
    "B2": {"RI": 20, "QI": 10, "PI": 10},
    "B3": {"RI": 20, "QI": 10, "PI": 10},
    "B4": {"RI": 30, "QI": 30, "PI": 10},
    "B5": {"RI": 30, "QI": 30, "PI": 10},
    "B6": {"RI": 30, "QI": 30, "PI": 10},
}
RI_MIN, RI_MAX = 1.0, 2.0              # the RI value range for now (target and monthly values)
QI_PERIODS = 12                        # fixed number of submissions per cycle
RATING_MAX = 10
PI_WINDOW_DAYS = 30                    # the PI rating opens for the last month of the cycle
PI_BACKFILL_DAYS = 7                   # a timesheet can be filled for today or up to 7 days back
TS_CATEGORIES = ("Development", "Meeting", "Learning", "Support", "Idle", "Leave")
BU_HEAD_ROLE = "bu_head"
BU_MAX_FILE_CHARS = 7_000_000          # ~5 MB file as base64

# the four BU Heads (users of their own kind: not cosmonauts, not Guardians); BU1 holds the four people the owner named
BU_HEADS = (
    ("bu_head_1", "harish.venkat@starapp.io", "Harish Venkataraman", "HV"),
    ("bu_head_2", "sunita.kulkarni@starapp.io", "Sunita Kulkarni", "SK"),
    ("bu_head_3", "arvind.nair@starapp.io", "Arvind Nair", "AN"),
    ("bu_head_4", "priya.malhotra@starapp.io", "Priya Malhotra", "PM"),
)
BU1_NAMED = ("Ananya Iyer", "Nisha Menon", "Tanvi Shah", "Rajiv Menon")

DDL = """
CREATE TABLE IF NOT EXISTS bu_head_map (
    cosmonaut_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    bu_head_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    assigned_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_bu_head_map_head ON bu_head_map(bu_head_id);
CREATE TABLE IF NOT EXISTS ri_targets (
    cycle_id TEXT NOT NULL,
    cosmonaut_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    target REAL NOT NULL,
    set_by TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (cycle_id, cosmonaut_id)
);
CREATE TABLE IF NOT EXISTS ri_values (
    cycle_id TEXT NOT NULL,
    cosmonaut_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    month_no INTEGER NOT NULL,
    value REAL NOT NULL,
    entered_by TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT '',
    earning REAL,
    salary REAL,
    PRIMARY KEY (cycle_id, cosmonaut_id, month_no)
);
CREATE TABLE IF NOT EXISTS qi_submissions (
    id TEXT PRIMARY KEY,
    cycle_id TEXT NOT NULL,
    cosmonaut_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    period_no INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    file_name TEXT NOT NULL DEFAULT '',
    file_payload TEXT NOT NULL DEFAULT '',
    submitted_at TEXT NOT NULL DEFAULT '',
    is_late INTEGER NOT NULL DEFAULT 0,
    rating INTEGER,
    rated_by TEXT NOT NULL DEFAULT '',
    rated_at TEXT NOT NULL DEFAULT '',
    rating_note TEXT NOT NULL DEFAULT '',
    UNIQUE (cycle_id, cosmonaut_id, period_no)
);
CREATE TABLE IF NOT EXISTS timesheet_entries (
    id TEXT PRIMARY KEY,
    cosmonaut_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    work_date TEXT NOT NULL,
    category TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_timesheet_person_day ON timesheet_entries(cosmonaut_id, work_date);
CREATE TABLE IF NOT EXISTS pi_ratings (
    cycle_id TEXT NOT NULL,
    cosmonaut_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    rated_by TEXT NOT NULL DEFAULT '',
    rated_at TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (cycle_id, cosmonaut_id)
);
"""
EARNING_TABLES = ("pi_ratings", "timesheet_entries", "qi_submissions", "ri_values", "ri_targets", "bu_head_map")   # child tables first (used by clear_all_tables)


# ---------------------------------------------------------------- weights
def weights(band: str) -> Dict[str, int]:
    return dict(INDEX_WEIGHTS.get(str(band or "").upper(), {"RI": 0, "QI": 0, "PI": 0}))


def active_indexes(band: str) -> List[str]:
    """The indexes a band is measured on (B1: QI + PI only), in display order."""
    w = weights(band)
    return [k for k in INDEX_KEYS if w.get(k, 0) > 0]


def earning_weight(band: str) -> int:
    return sum(weights(band).values())


# ---------------------------------------------------------------- dates
def _d(s: Any) -> _dt.date:
    return s if isinstance(s, _dt.date) else _dt.date.fromisoformat(str(s)[:10])


def _add_months(d: _dt.date, n: int) -> _dt.date:
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    return _dt.date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def cycle_months(start: Any, end: Any) -> List[Dict[str, Any]]:
    """The six month buckets of a cycle (the last one ends on the cycle's end date): [{no, start, end, label}]."""
    s, e = _d(start), _d(end)
    out = []
    for i in range(6):
        ms = _add_months(s, i)
        me = e if i == 5 else _add_months(s, i + 1) - _dt.timedelta(days=1)
        out.append({"no": i + 1, "start": ms, "end": min(me, e), "label": ms.strftime("%b %Y")})
    return out


def qi_periods(start: Any, end: Any) -> List[Dict[str, Any]]:
    """The 12 fixed submission windows of a cycle (equal slices of its length, about two weeks each)."""
    s, e = _d(start), _d(end)
    length = max(1, (e - s).days + 1)
    out = []
    for k in range(1, QI_PERIODS + 1):
        ps = s + _dt.timedelta(days=((k - 1) * length) // QI_PERIODS)
        pe = s + _dt.timedelta(days=(k * length) // QI_PERIODS - 1)
        out.append({"no": k, "start": ps, "end": max(ps, pe)})
    return out


def effective_today(start: Any, end: Any, today: Any) -> _dt.date:
    """Today, held inside the cycle: before it starts the cycle's first day counts as today, after it ends its last day does."""
    s, e, t = _d(start), _d(end), _d(today)
    return min(max(t, s), e)


def _now() -> str:
    return current_iso_timestamp()


# ---------------------------------------------------------------- schema + BU Heads
def ensure_schema(conn: Any) -> None:
    conn.executescript(DDL)
    for col in ("earning REAL", "salary REAL"):                      # the numbers the RI was calculated from (tables made before the calculator)
        try:
            conn.execute(f"ALTER TABLE ri_values ADD COLUMN {col}")
        except Exception:
            pass
    conn.commit()


def ensure_bu_structure(conn: Any) -> None:
    """Idempotent: the BU Head role, the four BU Head users and the mapping of every cosmonaut to a BU Head.
    BU1 holds Ananya Iyer, Nisha Menon, Tanvi Shah and Rajiv Menon; everybody else is shared out over BU2-BU4 (by id, round-robin, so it never changes)."""
    ensure_schema(conn)
    now = _now()
    conn.execute("INSERT OR IGNORE INTO system_roles (id, name, description) VALUES (?, 'BU Head', 'Business-unit head: sets the Revenue Index targets and values of the people mapped to the unit')", (BU_HEAD_ROLE,))
    for uid, email, name, avatar in BU_HEADS:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, email, name, role, learning_track, track_code, band, password, primary_role, avatar, status, is_demo, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'Business Unit', 'BU', 'CEO', '123456789', ?, ?, 'active', 0, ?)",
            (uid, email, email, name, BU_HEAD_ROLE, BU_HEAD_ROLE, avatar, now))
        conn.execute("INSERT OR IGNORE INTO user_role_assignments (user_id, role_id, assigned_at) VALUES (?, ?, ?)", (uid, BU_HEAD_ROLE, now))
    people = [(r[0], r[1]) for r in conn.execute(
        "SELECT u.id, u.name FROM users u WHERE u.band IN ('B1','B2','B3','B4','B5','B6') AND EXISTS "
        "(SELECT 1 FROM user_role_assignments a WHERE a.user_id = u.id AND a.role_id = 'cosmonaut') ORDER BY u.id").fetchall()]
    mapped = {r[0] for r in conn.execute("SELECT cosmonaut_id FROM bu_head_map").fetchall()}
    rest = [p for p in people if p[1] not in BU1_NAMED]
    rest_slot = {pid: BU_HEADS[1 + i % 3][0] for i, (pid, _n) in enumerate(rest)}
    for pid, name in people:
        if pid in mapped:
            continue
        head = BU_HEADS[0][0] if name in BU1_NAMED else rest_slot[pid]
        conn.execute("INSERT OR IGNORE INTO bu_head_map (cosmonaut_id, bu_head_id, assigned_at) VALUES (?, ?, ?)", (pid, head, now))
    conn.commit()


def bu_head_of(conn: Any, cosmonaut_id: str) -> str:
    row = conn.execute("SELECT bu_head_id FROM bu_head_map WHERE cosmonaut_id = ?", (cosmonaut_id,)).fetchone()
    return row[0] if row else ""


def bu_people(conn: Any, bu_head_id: str) -> List[Dict[str, Any]]:
    """The people mapped to a BU Head: [{id, name, band, role}], by band then name."""
    rows = conn.execute(
        "SELECT u.id, u.name, u.band, u.role FROM bu_head_map m JOIN users u ON u.id = m.cosmonaut_id WHERE m.bu_head_id = ? ORDER BY u.band, u.name", (bu_head_id,)).fetchall()
    return [{"id": r[0], "name": r[1], "band": r[2], "role": r[3]} for r in rows]


def bu_number(bu_head_id: str) -> int:
    for i, h in enumerate(BU_HEADS, 1):
        if h[0] == bu_head_id:
            return i
    return 0


# ---------------------------------------------------------------- RI
def _num(value: Any, label: str) -> float:
    try:
        v = round(float(str(value).strip()), 2)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number.")
    if not (RI_MIN <= v <= RI_MAX):
        raise ValueError(f"{label} must be between {RI_MIN:g} and {RI_MAX:g}.")
    return v


def set_ri_target(conn: Any, cycle_id: str, cosmonaut_id: str, value: Any, by: str) -> float:
    v = _num(value, "The RI target")
    conn.execute(
        "INSERT INTO ri_targets (cycle_id, cosmonaut_id, target, set_by, updated_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(cycle_id, cosmonaut_id) DO UPDATE SET target = excluded.target, set_by = excluded.set_by, updated_at = excluded.updated_at",
        (cycle_id, cosmonaut_id, v, by, _now()))
    conn.commit()
    return v


def calc_ri(earning: Any, salary: Any) -> float:
    """The Revenue Index of a month = Earning / Salary per month (the calculator's rule), to 2 decimals, inside RI_MIN..RI_MAX."""
    try:
        e, s = float(str(earning).replace(",", "").strip()), float(str(salary).replace(",", "").strip())
    except (TypeError, ValueError):
        raise ValueError("Enter the earning and the salary per month as numbers.")
    if s <= 0 or e < 0:
        raise ValueError("The salary per month must be more than zero.")
    return _num(round(e / s, 2), "Earning / Salary")


def set_ri_value(conn: Any, cycle_id: str, cosmonaut_id: str, month_no: int, value: Any, by: str, cycle_start: Any, cycle_end: Any, today: Any,
                 earning: Optional[float] = None, salary: Optional[float] = None) -> float:
    v = _num(value, "The RI value")
    months = cycle_months(cycle_start, cycle_end)
    try:
        m = int(month_no)
    except (TypeError, ValueError):
        raise ValueError("Pick a month of the cycle.")
    if not 1 <= m <= 6:
        raise ValueError("Pick a month of the cycle.")
    conn.execute(
        "INSERT INTO ri_values (cycle_id, cosmonaut_id, month_no, value, entered_by, updated_at, earning, salary) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(cycle_id, cosmonaut_id, month_no) DO UPDATE SET value = excluded.value, entered_by = excluded.entered_by, updated_at = excluded.updated_at, "
        "earning = excluded.earning, salary = excluded.salary",
        (cycle_id, cosmonaut_id, m, v, by, _now(), earning, salary))
    conn.commit()
    return v


def get_ri(conn: Any, cycle_id: str, cosmonaut_id: str) -> Dict[str, Any]:
    row = conn.execute("SELECT target FROM ri_targets WHERE cycle_id = ? AND cosmonaut_id = ?", (cycle_id, cosmonaut_id)).fetchone()
    vals, inputs = {}, {}
    for m, v, e, s in conn.execute("SELECT month_no, value, earning, salary FROM ri_values WHERE cycle_id = ? AND cosmonaut_id = ?", (cycle_id, cosmonaut_id)).fetchall():
        vals[int(m)] = float(v)
        if e is not None and s is not None:
            inputs[int(m)] = (float(e), float(s))
    return {"target": float(row[0]) if row else None, "values": vals, "inputs": inputs}


def ri_progress(ri: Dict[str, Any], weight: int) -> Dict[str, Any]:
    """progress = (average of the entered months / target, at most 1) x the band's RI share. No target or no value yet: 0."""
    vals = list((ri.get("values") or {}).values())
    avg = (sum(vals) / len(vals)) if vals else None
    target = ri.get("target")
    ratio = min(1.0, avg / target) if (avg is not None and target) else 0.0
    return {"key": "RI", "weight": weight, "target": target, "avg": avg, "months": len(vals), "ratio": ratio, "pts": round(ratio * weight, 2)}


# ---------------------------------------------------------------- QI
def qi_rows(conn: Any, cycle_id: str, cosmonaut_id: str, cycle_start: Any, cycle_end: Any, today: Any, with_payload: bool = False) -> List[Dict[str, Any]]:
    """The 12 periods of a cycle with the submission (if any) of one person: state is open / upcoming, `sub` is None while it is null."""
    subs = {}
    for r in conn.execute(
            "SELECT id, period_no, note, file_name, submitted_at, is_late, rating, rated_by, rated_at, rating_note, "
            f"{'file_payload' if with_payload else chr(39) + chr(39)} FROM qi_submissions WHERE cycle_id = ? AND cosmonaut_id = ?", (cycle_id, cosmonaut_id)).fetchall():
        subs[int(r[1])] = {"id": r[0], "note": r[2], "file_name": r[3], "submitted_at": r[4], "is_late": bool(r[5]), "rating": r[6],
                           "rated_by": r[7], "rated_at": r[8], "rating_note": r[9], "file_payload": r[10]}
    t = effective_today(cycle_start, cycle_end, today)
    out = []
    for p in qi_periods(cycle_start, cycle_end):
        out.append({**p, "state": "open" if p["start"] <= t else "upcoming", "overdue": t > p["end"], "sub": subs.get(p["no"])})
    return out


def qi_submit(conn: Any, cycle_id: str, cosmonaut_id: str, period_no: Any, note: str, file_name: str, file_payload: str,
              cycle_start: Any, cycle_end: Any, today: Any) -> str:
    try:
        k = int(period_no)
    except (TypeError, ValueError):
        raise ValueError("Pick a period.")
    if not 1 <= k <= QI_PERIODS:
        raise ValueError("Pick a period.")
    note = " ".join(str(note or "").split())[:1000]
    file_name, file_payload = str(file_name or "")[:200], str(file_payload or "")
    if len(file_payload) > BU_MAX_FILE_CHARS:
        raise ValueError("That file is too large (5 MB maximum).")
    if not note and not (file_name and file_payload):
        raise ValueError("Add a note, an image or a document.")
    period = qi_periods(cycle_start, cycle_end)[k - 1]
    t = effective_today(cycle_start, cycle_end, today)
    if period["start"] > t:
        raise ValueError("That period has not started yet.")
    row = conn.execute("SELECT id, rating FROM qi_submissions WHERE cycle_id = ? AND cosmonaut_id = ? AND period_no = ?", (cycle_id, cosmonaut_id, k)).fetchone()
    late = 1 if t > period["end"] else 0
    if row:
        if row[1] is not None:
            raise ValueError("This submission is already rated, so it is locked.")
        conn.execute("UPDATE qi_submissions SET note = ?, file_name = ?, file_payload = ?, submitted_at = ?, is_late = ? WHERE id = ?",
                     (note, file_name, file_payload, _now(), late, row[0]))
        sid = row[0]
    else:
        sid = "qi_" + uuid.uuid4().hex[:12]
        conn.execute("INSERT INTO qi_submissions (id, cycle_id, cosmonaut_id, period_no, note, file_name, file_payload, submitted_at, is_late) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (sid, cycle_id, cosmonaut_id, k, note, file_name, file_payload, _now(), late))
    conn.commit()
    return sid


def qi_rate(conn: Any, submission_id: str, rating: Any, by: str, note: str = "") -> Dict[str, Any]:
    try:
        r = int(str(rating).strip())
    except (TypeError, ValueError):
        raise ValueError(f"The rating must be a whole number from 1 to {RATING_MAX}.")
    if not 1 <= r <= RATING_MAX:
        raise ValueError(f"The rating must be a whole number from 1 to {RATING_MAX}.")
    row = conn.execute("SELECT cycle_id, cosmonaut_id FROM qi_submissions WHERE id = ?", (submission_id,)).fetchone()
    if not row:
        raise ValueError("That submission does not exist.")
    conn.execute("UPDATE qi_submissions SET rating = ?, rated_by = ?, rated_at = ?, rating_note = ? WHERE id = ?",
                 (r, by, _now(), " ".join(str(note or "").split())[:300], submission_id))
    conn.commit()
    return {"cycle_id": row[0], "cosmonaut_id": row[1]}


def qi_file(conn: Any, submission_id: str) -> Optional[Dict[str, Any]]:
    r = conn.execute("SELECT id, cosmonaut_id, note, file_name, file_payload FROM qi_submissions WHERE id = ?", (submission_id,)).fetchone()
    return {"id": r[0], "owner": r[1], "note": r[2], "name": r[3], "payload": r[4]} if r and r[4] else None


def qi_owner(conn: Any, submission_id: str) -> str:
    row = conn.execute("SELECT cosmonaut_id FROM qi_submissions WHERE id = ?", (submission_id,)).fetchone()
    return row[0] if row else ""


def qi_progress(rows: List[Dict[str, Any]], weight: int) -> Dict[str, Any]:
    """progress = (average rating of the rated submissions / 10) x the band's QI share; unsubmitted / unrated periods stay null."""
    ratings = [r["sub"]["rating"] for r in rows if r.get("sub") and r["sub"].get("rating") is not None]
    avg = (sum(ratings) / len(ratings)) if ratings else None
    ratio = (avg / RATING_MAX) if avg is not None else 0.0
    return {"key": "QI", "weight": weight, "avg": avg, "rated": len(ratings), "submitted": sum(1 for r in rows if r.get("sub")), "periods": len(rows),
            "ratio": ratio, "pts": round(ratio * weight, 2)}


# ---------------------------------------------------------------- PI
def pi_day_rows(conn: Any, cosmonaut_id: str, work_date: Any) -> List[Dict[str, Any]]:
    return [{"category": r[0], "minutes": int(r[1]), "note": r[2]} for r in conn.execute(
        "SELECT category, minutes, note FROM timesheet_entries WHERE cosmonaut_id = ? AND work_date = ? ORDER BY created_at, id", (cosmonaut_id, _d(work_date).isoformat())).fetchall()]


def get_pi_rating(conn: Any, cycle_id: str, cosmonaut_id: str) -> Optional[Dict[str, Any]]:
    r = conn.execute("SELECT rating, note, rated_by, rated_at FROM pi_ratings WHERE cycle_id = ? AND cosmonaut_id = ?", (cycle_id, cosmonaut_id)).fetchone()
    return {"rating": int(r[0]), "note": r[1], "rated_by": r[2], "rated_at": r[3]} if r else None


def pi_save_day(conn: Any, cycle_id: str, cosmonaut_id: str, work_date: Any, rows: List[Dict[str, Any]], cycle_start: Any, cycle_end: Any, today: Any, force: bool = False) -> int:
    """Saves the whole timesheet of one day (replaces the day's rows). Returns the day's total minutes. `force` skips the back-fill limit (demo data only)."""
    try:
        day = _d(work_date)
    except (TypeError, ValueError):
        raise ValueError("Pick a valid date.")
    s, e = _d(cycle_start), _d(cycle_end)
    t = effective_today(s, e, today)
    if not (s <= day <= e):
        raise ValueError("That date is outside the cycle.")
    if not force:
        if day > t:
            raise ValueError("A timesheet cannot be filled for a future day.")
        if (t - day).days > PI_BACKFILL_DAYS:
            raise ValueError(f"A timesheet can be filled for today or up to {PI_BACKFILL_DAYS} days back.")
        if get_pi_rating(conn, cycle_id, cosmonaut_id):
            raise ValueError("Your Productivity rating is saved, so the timesheets are locked.")
    clean, total = [], 0
    for r in (rows or [])[:20]:
        cat = str((r or {}).get("category", "")).strip()
        try:
            mins = int(r.get("hours") or 0) * 60 + int(r.get("minutes") or 0) if "hours" in r or "minutes" in r else int(r.get("total_minutes") or 0)
        except (TypeError, ValueError):
            raise ValueError("Hours and minutes must be numbers.")
        if not cat and mins == 0:
            continue
        if cat not in TS_CATEGORIES:
            raise ValueError("Pick the kind of work for every row.")
        if mins <= 0 or int(r.get("minutes") or 0) < 0 or int(r.get("hours") or 0) < 0 or int(r.get("minutes") or 0) > 59:
            raise ValueError("Every row needs a time (hours 0-23, minutes 0-59).")
        total += mins
        clean.append((cat, mins, " ".join(str(r.get("note", "")).split())[:300]))
    if not clean:
        raise ValueError("Add at least one row with the work and its time.")
    if total > 24 * 60:
        raise ValueError("A day cannot have more than 24 hours.")
    conn.execute("DELETE FROM timesheet_entries WHERE cosmonaut_id = ? AND work_date = ?", (cosmonaut_id, day.isoformat()))
    now = _now()
    for i, (cat, mins, note) in enumerate(clean):
        conn.execute("INSERT INTO timesheet_entries (id, cosmonaut_id, work_date, category, minutes, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     ("ts_" + uuid.uuid4().hex[:12], cosmonaut_id, day.isoformat(), cat, mins, note, f"{now}#{i:02d}"))
    conn.commit()
    return total


def pi_summary(conn: Any, cosmonaut_id: str, cycle_start: Any, cycle_end: Any) -> Dict[str, Any]:
    """Totals of a cycle's timesheets: days filled, minutes per kind of work, and the per-day totals (newest first)."""
    s, e = _d(cycle_start).isoformat(), _d(cycle_end).isoformat()
    by_cat: Dict[str, int] = {}
    days: Dict[str, int] = {}
    for d, cat, mins in conn.execute("SELECT work_date, category, minutes FROM timesheet_entries WHERE cosmonaut_id = ? AND work_date BETWEEN ? AND ?", (cosmonaut_id, s, e)).fetchall():
        by_cat[cat] = by_cat.get(cat, 0) + int(mins)
        days[d] = days.get(d, 0) + int(mins)
    return {"days": len(days), "minutes": sum(days.values()), "by_category": by_cat, "day_totals": sorted(days.items(), reverse=True)}


def pi_rating_window(cycle_end: Any, today: Any) -> Tuple[_dt.date, bool]:
    """(the day the PI rating opens, is it open today): the last PI_WINDOW_DAYS days of the cycle."""
    opens = _d(cycle_end) - _dt.timedelta(days=PI_WINDOW_DAYS)
    return opens, _d(today) >= opens


def pi_rate(conn: Any, cycle_id: str, cosmonaut_id: str, rating: Any, by: str, note: str, cycle_end: Any, today: Any) -> int:
    try:
        r = int(str(rating).strip())
    except (TypeError, ValueError):
        raise ValueError(f"The rating must be a whole number from 1 to {RATING_MAX}.")
    if not 1 <= r <= RATING_MAX:
        raise ValueError(f"The rating must be a whole number from 1 to {RATING_MAX}.")
    opens, is_open = pi_rating_window(cycle_end, today)
    if not is_open:
        raise ValueError(f"The Productivity rating opens on {opens.strftime('%d %b %Y')}, the last month of the cycle.")
    conn.execute(
        "INSERT INTO pi_ratings (cycle_id, cosmonaut_id, rating, note, rated_by, rated_at) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(cycle_id, cosmonaut_id) DO UPDATE SET rating = excluded.rating, note = excluded.note, rated_by = excluded.rated_by, rated_at = excluded.rated_at",
        (cycle_id, cosmonaut_id, r, " ".join(str(note or "").split())[:300], by, _now()))
    conn.commit()
    return r


def pi_progress(rating: Optional[Dict[str, Any]], weight: int) -> Dict[str, Any]:
    r = rating["rating"] if rating else None
    ratio = (r / RATING_MAX) if r is not None else 0.0
    return {"key": "PI", "weight": weight, "rating": r, "ratio": ratio, "pts": round(ratio * weight, 2)}


def uses_indexes(conn: Any, cycle: Any) -> bool:
    """The Earning tab shows the fixed index KPIs for a running / upcoming cycle and for any cycle that already holds index data (older cycles keep their goal list)."""
    if cycle is None:
        return False
    if getattr(cycle, "status", "") in ("active", "evaluating", "upcoming"):
        return True
    cid = cycle.id
    for t in ("ri_targets", "qi_submissions", "pi_ratings"):
        if conn.execute(f"SELECT 1 FROM {t} WHERE cycle_id = ? LIMIT 1", (cid,)).fetchone():
            return True
    return False


# ---------------------------------------------------------------- the Earning rollup
def earning_breakdown(conn: Any, band: str, cycle_id: str, cosmonaut_id: str, cycle_start: Any, cycle_end: Any, today: Any) -> Dict[str, Any]:
    """The whole Earning KRA of one person in a cycle: one entry per active index and the total (points out of the band's Earning weightage + percent)."""
    w = weights(band)
    items = []
    if w["RI"]:
        items.append(ri_progress(get_ri(conn, cycle_id, cosmonaut_id), w["RI"]))
    if w["QI"]:
        items.append(qi_progress(qi_rows(conn, cycle_id, cosmonaut_id, cycle_start, cycle_end, today), w["QI"]))
    if w["PI"]:
        items.append(pi_progress(get_pi_rating(conn, cycle_id, cosmonaut_id), w["PI"]))
    total_w = sum(i["weight"] for i in items)
    pts = round(sum(i["pts"] for i in items), 2)
    return {"band": band, "weight": total_w, "pts": pts, "pct": int(round(pts / total_w * 100)) if total_w else 0, "items": items}
