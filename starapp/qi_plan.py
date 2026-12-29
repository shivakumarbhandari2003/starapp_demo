"""The Quality Index tasks of a month and their rules (tables in earning_index.DDL).

Each task goes on its own: added, sent for approval, approved, completed with proof, then accepted by the reporting manager. The month gets one 1-10
rating from the manager, which closes it. Editing a task that was already sent puts it back to be sent again and marks it Edited for the manager once.
Who may call what is checked in earning_actions; every state rule is here.

Statuses: planned (not sent) > sent > approved (to be done) > submitted (proof sent) > done. `returned` = plan refused, `redo` = proof refused.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, List

from starapp import earning_index as ei
from starapp.models import current_iso_timestamp as _now

SENDABLE = ("planned", "returned")             # waiting for the cosmonaut to (re)send it for approval
COMPLETABLE = ("approved", "redo")             # approved work waiting for the cosmonaut's proof
AWAITING_MANAGER = ("sent", "submitted")
HAS_PROOF = ("submitted", "redo", "done")     # there is something to view
# status -> (status when the manager accepts, status when the manager sends it back)
DECISIONS = {"sent": ("approved", "returned"), "submitted": ("done", "redo")}
TITLE_MAX, NOTE_MAX, COMMENT_MAX = 200, 1000, 300
MAX_TASKS, MAX_FILES = 30, 5


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def month_no(value: Any) -> int:
    try:
        m = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError("Pick a month of the cycle.")
    if not 1 <= m <= 6:
        raise ValueError("Pick a month of the cycle.")
    return m


def current_month(start: Any, end: Any, today: Any) -> int:
    """The month of the cycle today falls in: the only one the cosmonaut can write in."""
    t = ei.effective_today(start, end, today)
    return next((m["no"] for m in ei.cycle_months(start, end) if m["start"] <= t <= m["end"]), 1)


def month_row(conn: Any, cycle_id: str, uid: str, month: int) -> Dict[str, Any]:
    r = conn.execute("SELECT rating, rated_by, rated_at, rating_note FROM qi_months WHERE cycle_id = ? AND cosmonaut_id = ? AND month_no = ?",
                     (cycle_id, uid, month)).fetchone()
    return dict(zip(("rating", "rated_by", "rated_at", "rating_note"), r or (None, "", "", "")))


def _set_month(conn: Any, cycle_id: str, uid: str, month: int, rating: int, by: str = "", note: str = "") -> None:
    conn.execute("INSERT INTO qi_months (cycle_id, cosmonaut_id, month_no, rating, rated_by, rated_at, rating_note) VALUES (?, ?, ?, ?, ?, ?, ?) "
                 "ON CONFLICT(cycle_id, cosmonaut_id, month_no) DO UPDATE SET rating = excluded.rating, rated_by = excluded.rated_by, "
                 "rated_at = excluded.rated_at, rating_note = excluded.rating_note", (cycle_id, uid, month, rating, by, _now(), note))


def _open_month(conn: Any, cycle_id: str, uid: str, month: int) -> None:
    if month_row(conn, cycle_id, uid, month)["rating"] is not None:
        raise ValueError("This month is already rated, so it is closed.")


_TASK_COLS = ("id", "cycle_id", "cosmonaut_id", "month_no", "category", "title", "status", "note", "manager_comment", "flag")


def tasks(conn: Any, cycle_id: str, uid: str, month: int) -> List[Dict[str, Any]]:
    """The month's tasks in the order they were added, each with the names of its files."""
    out = [dict(zip(_TASK_COLS, r), files=[]) for r in conn.execute(
        f"SELECT {', '.join(_TASK_COLS)} FROM qi_tasks WHERE cycle_id = ? AND cosmonaut_id = ? AND month_no = ? ORDER BY created_at, rowid", (cycle_id, uid, month)).fetchall()]
    by_id = {t["id"]: t for t in out}
    if by_id:
        marks = ", ".join("?" * len(by_id))
        for fid, tid, name in conn.execute(f"SELECT id, task_id, file_name FROM qi_task_files WHERE task_id IN ({marks}) ORDER BY rowid", tuple(by_id)).fetchall():
            by_id[tid]["files"].append({"id": fid, "name": name})
    return out


def task(conn: Any, task_id: Any) -> Dict[str, Any]:
    r = conn.execute(f"SELECT {', '.join(_TASK_COLS)} FROM qi_tasks WHERE id = ?", (str(task_id or ""),)).fetchone()
    if not r:
        raise ValueError("That task does not exist.")
    return dict(zip(_TASK_COLS, r))


def was_sent(t: Dict[str, Any]) -> bool:
    """Whether the manager has ever seen this task."""
    return t["status"] != "planned" or t["flag"] == "edited"


def save_task(conn: Any, cycle_id: str, uid: str, month: int, category: Any, title: Any, task_id: str = "") -> str:
    """Adds or edits a task. Returns 'edited' when the manager had already been sent it and must be told, else ''."""
    category, title = str(category or ""), _text(title, TITLE_MAX)
    if category not in ei.TS_CATEGORIES:
        raise ValueError("Pick a category.")
    if not title:
        raise ValueError("Describe the task.")
    _open_month(conn, cycle_id, uid, month)
    event = ""
    if task_id:
        old = task(conn, task_id)
        if (old["category"], old["title"]) == (category, title):
            return ""
        event = "edited" if was_sent(old) else ""
        # an edited task no longer matches what was approved or completed, so it starts again
        conn.execute("UPDATE qi_tasks SET category = ?, title = ?, status = 'planned', manager_comment = '', flag = ? WHERE id = ?", (category, title, event, task_id))
    else:
        count = conn.execute("SELECT COUNT(*) FROM qi_tasks WHERE cycle_id = ? AND cosmonaut_id = ? AND month_no = ?", (cycle_id, uid, month)).fetchone()[0]
        if count >= MAX_TASKS:
            raise ValueError(f"A month can hold at most {MAX_TASKS} tasks.")
        conn.execute("INSERT INTO qi_tasks (id, cycle_id, cosmonaut_id, month_no, category, title, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     ("qt_" + uuid.uuid4().hex[:12], cycle_id, uid, month, category, title, _now()))
    conn.commit()
    return event


def delete_task(conn: Any, t: Dict[str, Any]) -> bool:
    """Removes a task that is not accepted yet. Returns True when the manager must be told."""
    _open_month(conn, t["cycle_id"], t["cosmonaut_id"], t["month_no"])
    if t["status"] == "done":
        raise ValueError("An accepted task cannot be deleted.")
    conn.execute("DELETE FROM qi_task_files WHERE task_id = ?", (t["id"],))
    conn.execute("DELETE FROM qi_tasks WHERE id = ?", (t["id"],))
    conn.commit()
    return was_sent(t)


def send_task(conn: Any, t: Dict[str, Any]) -> None:
    """Sends one task to the manager for approval."""
    _open_month(conn, t["cycle_id"], t["cosmonaut_id"], t["month_no"])
    if t["status"] not in SENDABLE:
        raise ValueError("That task has already been sent.")
    conn.execute("UPDATE qi_tasks SET status = 'sent', manager_comment = '' WHERE id = ?", (t["id"],))
    conn.commit()


def submit_task(conn: Any, t: Dict[str, Any], note: Any, files: Any) -> None:
    """Completes one approved task with its proof (note and / or files); new files replace the ones sent before."""
    _open_month(conn, t["cycle_id"], t["cosmonaut_id"], t["month_no"])
    if t["status"] not in COMPLETABLE:
        raise ValueError("A task can be completed once your manager has approved it, and only once.")
    note = _text(note, NOTE_MAX)
    clean = [(str(f.get("name") or "")[:200], str(f.get("payload") or "")) for f in (files or []) if isinstance(f, dict)]
    if len(clean) > MAX_FILES:
        raise ValueError(f"Attach at most {MAX_FILES} files.")
    if any(not name or not payload.startswith("data:") for name, payload in clean):
        raise ValueError("One of the files could not be read.")
    if sum(len(payload) for _, payload in clean) > ei.BU_MAX_FILE_CHARS:
        raise ValueError("The files are too large (5 MB in total).")
    had_files = conn.execute("SELECT 1 FROM qi_task_files WHERE task_id = ? LIMIT 1", (t["id"],)).fetchone()
    if not note and not clean and not had_files:
        raise ValueError("Add a note or a file.")
    if clean:
        conn.execute("DELETE FROM qi_task_files WHERE task_id = ?", (t["id"],))
        conn.executemany("INSERT INTO qi_task_files (id, task_id, file_name, file_payload) VALUES (?, ?, ?, ?)",
                         [("qf_" + uuid.uuid4().hex[:12], t["id"], name, payload) for name, payload in clean])
    conn.execute("UPDATE qi_tasks SET status = 'submitted', note = ?, manager_comment = '', submitted_at = ? WHERE id = ?", (note, _now(), t["id"]))
    conn.commit()


def decide_task(conn: Any, t: Dict[str, Any], approve: bool, comment: Any = "") -> str:
    """The manager's answer to a task sent for approval or to its proof; returns the new status."""
    _open_month(conn, t["cycle_id"], t["cosmonaut_id"], t["month_no"])
    if t["status"] not in DECISIONS:
        raise ValueError("That task is not waiting for you.")
    comment = _text(comment, COMMENT_MAX)
    if not approve and not comment:
        raise ValueError("Say what has to change.")
    status = DECISIONS[t["status"]][0 if approve else 1]
    if status == "done" and not comment:
        raise ValueError("Add a note on the proof before accepting it.")
    kept = "" if status == "approved" else comment          # the note on a plan approval is not shown, the one on the proof is
    conn.execute("UPDATE qi_tasks SET status = ?, manager_comment = ?, decided_at = ? WHERE id = ?", (status, kept, _now(), t["id"]))
    conn.commit()
    return status


def ready_to_rate(items: List[Dict[str, Any]]) -> bool:
    """At least one task accepted and nothing waiting for the manager's answer."""
    return any(t["status"] == "done" for t in items) and not any(t["status"] in AWAITING_MANAGER for t in items)


def rate_month(conn: Any, cycle_id: str, uid: str, month: int, rating: Any, by: str, note: Any = "") -> None:
    """The manager's rating of the month; it can be corrected later."""
    try:
        r = int(str(rating).strip())
    except (TypeError, ValueError):
        r = 0
    if not 1 <= r <= ei.RATING_MAX:
        raise ValueError(f"The rating must be a whole number from 1 to {ei.RATING_MAX}.")
    if month_row(conn, cycle_id, uid, month)["rating"] is None and not ready_to_rate(tasks(conn, cycle_id, uid, month)):
        raise ValueError("Rate the month once a task is accepted and none is waiting for your answer.")
    _set_month(conn, cycle_id, uid, month, r, by, _text(note, COMMENT_MAX))
    conn.commit()


def take_flags(conn: Any, rows: List[Dict[str, Any]], seen: Dict[str, str]) -> bool:
    """Shows the manager the New / Edited marks once: they are remembered in `seen` for this visit and cleared in the database. True if something was cleared."""
    fresh = [t for t in rows if t["flag"]]
    for t in fresh:
        seen[t["id"]] = t["flag"]
        conn.execute("UPDATE qi_tasks SET flag = '' WHERE id = ?", (t["id"],))
    if fresh:
        conn.commit()
    return bool(fresh)
