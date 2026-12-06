# -*- coding: utf-8 -*-
"""Badges that were allotted in a cycle that has closed and were NOT completed move on with the person into the running cycle.

A closed cycle then shows only what was completed in it; the unfinished (badge, cosmonaut) pairs live in the running cycle (their timeline, attempts and
marksheets change cycle) and appear on the cosmonaut's Badges page under "Previous cycle badges" (the badge itself still belongs to its old cycle:
`badge.cycle_id != cycle`). Idempotent; never touches a pair that was earned, and never deletes anything.
"""
from typing import Any, Dict, Set, Tuple

_APPROVED = ("approve", "approved")
_SKIPPED_TIMELINE_STATUSES = ("completed", "locked")


def _earned_pairs(store: Any) -> Set[Tuple[str, str]]:
    """(cosmonaut, badge) pairs that were earned in ANY cycle: an approved attempt or approved marksheet."""
    done = {(s.cosmonaut_id, s.badge_id) for s in store.submissions.values() if s.status == "approved"}
    done |= {(a.cosmonaut_id, a.badge_id) for a in store.assessments.values() if a.decision in _APPROVED}
    return done


def carry_forward_incomplete(store: Any, to_cycle_id: str) -> int:
    """Moves every unfinished pair of an earlier closed cycle into `to_cycle_id` (a running cycle). Returns how many pairs moved."""
    target = store.get_cycle(to_cycle_id)
    if not target or getattr(target, "status", "") not in ("active", "evaluating"):
        return 0
    closed_before = {c.id for c in store.get_all_cycles()
                     if getattr(c, "status", "") == "closed" and (c.start_date or "") < (target.start_date or "")}
    if not closed_before:
        return 0
    earned = _earned_pairs(store)
    moves = [t for t in list(store.timelines.values())
             if t.cycle_id in closed_before and t.status not in _SKIPPED_TIMELINE_STATUSES and (t.cosmonaut_id, t.badge_id) not in earned]
    if not moves:
        return 0
    pairs = {(t.cosmonaut_id, t.badge_id) for t in moves}
    with store.db.conn:
        for t in moves:
            store.db.conn.execute("UPDATE badge_timelines SET cycle_id = ? WHERE badge_id = ? AND cosmonaut_id = ?", (to_cycle_id, t.badge_id, t.cosmonaut_id))
            t.cycle_id = to_cycle_id
        for s in store.submissions.values():
            if (s.cosmonaut_id, s.badge_id) in pairs and s.cycle_id != to_cycle_id:
                store.db.conn.execute("UPDATE project_submissions SET cycle_id = ? WHERE id = ?", (to_cycle_id, s.id))
                s.cycle_id = to_cycle_id
        for a in store.assessments.values():
            if (a.cosmonaut_id, a.badge_id) in pairs and a.cycle_id != to_cycle_id:
                store.db.conn.execute("UPDATE assessment_marksheets SET cycle_id = ? WHERE id = ?", (to_cycle_id, a.id))
                a.cycle_id = to_cycle_id
    store._invalidate_indexes()
    store.mark_dirty()
    return len(pairs)


def is_carried(store: Any, badge: Any, cycle_id: str) -> bool:
    """True when `badge` belongs to an older cycle but is part of `cycle_id` (carried forward)."""
    return bool(badge) and (getattr(badge, "cycle_id", "") or "") != cycle_id


def carry_forward_if_needed(store: Any) -> int:
    """The per-click hook: runs the carry-forward once for every (running cycle, set of closed cycles) it has not seen yet, then costs a dict lookup."""
    active_id = store.get_active_cycle_id()
    closed = tuple(sorted(c.id for c in store.get_all_cycles() if getattr(c, "status", "") == "closed"))
    key = (active_id, closed)
    if getattr(store, "_carry_forward_key", None) == key:
        return 0
    moved = carry_forward_incomplete(store, active_id)
    store._carry_forward_key = key
    return moved
