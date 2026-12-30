"""The band weightages the Guardian sets in Choose Cycle > Metrics: how a cycle's 100 points are split between Learning, Earning and Contribution, with
Earning itself the sum of Revenue (RI), Quality (QI) and Time Utilization (PI).

`kra_weightages` holds the values in force (running and upcoming cycles). An ENDED cycle keeps the values it had in `cycle_weightages`: they are copied
there by `save`, before anything is changed, so no hook on the many ways a cycle can end is needed.

The extra points for reviewing work the same way, in `extra_points` (cycle_id "" = in force)."""
import sqlite3
from typing import Any, Dict, Optional, Tuple

from starapp.read_batch import once

from starapp.models import current_iso_timestamp

BANDS = ("B1", "B2", "B3", "B4", "B5", "B6")
PARTS = ("learning", "ri", "qi", "pi", "contribution")          # what the Guardian types; together they are 100
KEYS = ("learning", "earning", "contribution", "ri", "qi", "pi")
_COLUMNS = ", ".join(f"{k}_pct" for k in KEYS)

# kind of `star_events` row -> (what it is for, what one award counts)
EXTRA_KINDS = {"badge_review": ("Badge review completed", "per badge reviewed"), "project_review": ("Project review, badge earned", "per cosmonaut")}
EXTRA_DEFAULTS = {"badge_review": 5, "project_review": 3}

# how each band's Earning share was split before it became editable; only used to fill a database from that time
_FIRST_SPLIT = {"B1": (0, 20, 10), "B2": (20, 10, 10), "B3": (20, 10, 10), "B4": (30, 30, 10), "B5": (30, 30, 10), "B6": (30, 30, 10)}


def ensure_schema(conn: Any) -> None:
    """Adds the three index columns and the ended-cycle table; fills a band that has an Earning share but no split yet."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(kra_weightages)").fetchall()}
    for col in ("ri_pct", "qi_pct", "pi_pct"):
        if col not in have:
            conn.execute(f"ALTER TABLE kra_weightages ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")
    unsplit = "ri_pct + qi_pct + pi_pct = 0"
    # 2026-12-14: B2 / B3 Earning is 40 % and the other 10 % moved to Contribution (was 40 / 50 / 10)
    conn.execute(f"UPDATE kra_weightages SET earning_pct = 40, contribution_pct = 20 WHERE band IN ('B2', 'B3') AND earning_pct = 50 AND contribution_pct = 10 AND {unsplit}")
    for band, (ri, qi, pi) in _FIRST_SPLIT.items():
        conn.execute(f"UPDATE kra_weightages SET ri_pct = ?, qi_pct = ?, pi_pct = ? WHERE band = ? AND earning_pct = ? AND {unsplit}", (ri, qi, pi, band, ri + qi + pi))
    conn.execute("CREATE TABLE IF NOT EXISTS cycle_weightages (cycle_id TEXT NOT NULL REFERENCES performance_cycles(id) ON DELETE CASCADE, band TEXT NOT NULL, "
                 + ", ".join(f"{k}_pct INTEGER NOT NULL" for k in KEYS) + ", PRIMARY KEY (cycle_id, band))")
    conn.execute("CREATE TABLE IF NOT EXISTS extra_points (cycle_id TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL, points INTEGER NOT NULL, PRIMARY KEY (cycle_id, kind))")
    for kind, points in EXTRA_DEFAULTS.items():
        conn.execute("INSERT OR IGNORE INTO extra_points (cycle_id, kind, points) VALUES ('', ?, ?)", (kind, points))


def read_points(conn: Any, cycle_id: str = "") -> Dict[str, int]:
    """{kind: points per award} that applies to `cycle_id` ("" = the values in force)."""
    return once((id(conn), "points", cycle_id), lambda: _read_points(conn, cycle_id))


def _read_points(conn: Any, cycle_id: str) -> Dict[str, int]:
    query = "SELECT kind, points FROM extra_points WHERE cycle_id = ?"
    try:
        rows = conn.execute(query, (cycle_id,)).fetchall() or conn.execute(query, ("",)).fetchall()
    except sqlite3.OperationalError:
        rows = []                                                # a database from before the table: the next start creates it
    return {**EXTRA_DEFAULTS, **{r[0]: int(r[1]) for r in rows}}


def points_by_cycle(conn: Any):
    """cycle_id -> {kind: points per award}, from ONE query (for work that spans many cycles)."""
    stored: Dict[str, Dict[str, int]] = {}
    for cycle_id, kind, points in conn.execute("SELECT cycle_id, kind, points FROM extra_points").fetchall():
        stored.setdefault(cycle_id, {})[kind] = int(points)
    return lambda cycle_id: {**EXTRA_DEFAULTS, **(stored.get(cycle_id) or stored.get("", {}))}


def parse_points(values: Any) -> Tuple[Optional[Dict[str, int]], str]:
    """Checks the extra points the Guardian sent: each a whole number from 0 to 100."""
    clean = {}
    for kind, (label, _unit) in EXTRA_KINDS.items():
        text = str(values.get(kind, "") if isinstance(values, dict) else "").strip()
        if not (text.isascii() and text.isdigit()) or int(text) > 100:
            return None, f"{label}: the points must be a whole number from 0 to 100."
        clean[kind] = int(text)
    return clean, ""


def read(conn: Any, cycle_id: str = "") -> Dict[str, Dict[str, int]]:
    """{band: {learning, earning, contribution, ri, qi, pi}} that applies to `cycle_id` ("" = the values in force)."""
    return once((id(conn), "weightages", cycle_id), lambda: _read(conn, cycle_id))


def _read(conn: Any, cycle_id: str) -> Dict[str, Dict[str, int]]:
    rows = conn.execute(f"SELECT band, {_COLUMNS} FROM cycle_weightages WHERE cycle_id = ?", (cycle_id,)).fetchall() if cycle_id else []
    rows = rows or conn.execute(f"SELECT band, {_COLUMNS} FROM kra_weightages").fetchall()
    return {r[0]: {k: int(r[i + 1]) for i, k in enumerate(KEYS)} for r in sorted(rows, key=lambda r: r[0])}


def parse(table: Any) -> Tuple[Optional[Dict[str, Dict[str, int]]], str]:
    """Checks what the Guardian sent: every band, five whole numbers 0-100 that add up to exactly 100. Returns (clean values, "") or (None, why not)."""
    clean = {}
    for band in BANDS:
        row = table.get(band) if isinstance(table, dict) else None
        if not isinstance(row, dict):
            return None, f"{band}: fill in every field."
        values = {}
        for part in PARTS:
            text = str(row.get(part, "")).strip()
            if not (text.isascii() and text.isdigit()) or int(text) > 100:
                return None, f"{band}: every value must be a whole number from 0 to 100."
            values[part] = int(text)
        total = sum(values.values())
        if total != 100:
            return None, f"{band}: Learning + Earning + Contribution is {total}%, it must be exactly 100%."
        values["earning"] = values["ri"] + values["qi"] + values["pi"]
        clean[band] = values
    return clean, ""


def save(conn: Any, table: Any) -> Tuple[bool, str]:
    """Puts new weightages (and the extra points, when `table` has "extra") in force for the running and upcoming cycles, re-valuing the points already awarded
    in them. Ended cycles are copied aside first and keep theirs. All or nothing."""
    clean, why = parse(table)
    if clean is None:
        return False, why
    extra = None
    if "extra" in table:
        extra, why = parse_points(table["extra"])
        if extra is None:
            return False, why
    now = current_iso_timestamp()
    with conn:
        conn.execute(f"INSERT OR IGNORE INTO cycle_weightages (cycle_id, band, {_COLUMNS}) "
                     f"SELECT c.id, k.band, {', '.join(f'k.{key}_pct' for key in KEYS)} FROM performance_cycles c CROSS JOIN kra_weightages k WHERE c.status = 'closed'")
        for band, values in clean.items():
            conn.execute(f"UPDATE kra_weightages SET {', '.join(f'{k}_pct = ?' for k in KEYS)}, updated_at = ? WHERE band = ?",
                         (*(values[k] for k in KEYS), now, band))
        if extra is not None:
            conn.execute("INSERT OR IGNORE INTO extra_points (cycle_id, kind, points) "
                         "SELECT c.id, p.kind, p.points FROM performance_cycles c CROSS JOIN extra_points p WHERE c.status = 'closed' AND p.cycle_id = ''")
            for kind, points in extra.items():
                conn.execute("UPDATE extra_points SET points = ? WHERE cycle_id = '' AND kind = ?", (points, kind))
                conn.execute("UPDATE star_events SET stars = ? WHERE kind = ? AND cycle_id NOT IN (SELECT id FROM performance_cycles WHERE status = 'closed')", (points, kind))
    return True, "Weightages saved for current and upcoming cycles. Ended cycles keep theirs."
