"""Cycle ratings (StarApp 2.0): once per cycle every person rates themselves (SELF) and their reporting manager rates them (MANAGER), each as three whole
numbers from 1 to 5 - Learning, Earning, Contribution. Numbers only, no comment.

The rules, all decided here on the server (the buttons only mirror them):
* it can be done ONLY on the days of the cycle's 7-day rating window (IST dates, `cycles.rating_window_state` == 'open') of a running cycle;
* a person rates only themselves; only the person's CURRENT reporting manager gives the manager rating. People with nobody above them but the Guardian
  (B6, Guardian-managed) have the self rating only;
* a rating is written once and locked (a second submit is refused);
* the other side's rating stays hidden until the window has ended; the GUARDIAN sees every rating (who gave it and the numbers) at all times, from the moment it is given."""
from typing import Any, Dict, Optional, Tuple

from starapp.cycles import _nice, rating_window_state

KEYS = ("learning", "earning", "contribution")
LABELS = {"learning": "Learning", "earning": "Earning", "contribution": "Contribution"}
GUARDIAN_IDS = ("guardian_1", "admin")


def manager_of(store: Any, subject_id: str) -> str:
    """The reporting manager who gives the manager rating ('' when nobody above the person but the Guardian)."""
    m = store.resolve_goal_manager(subject_id)
    return "" if (not m or m in GUARDIAN_IDS or m == subject_id) else m


def rating_context(store: Any, cycle: Any, viewer_id: str, subject_id: str, today_iso: str) -> Dict[str, Any]:
    """What `viewer_id` may do and see about `subject_id`'s rating in `cycle`:
    role ('self' / 'manager' / ''), state ('none' / 'before' / 'open' / 'after' / 'closed'), mine, other (None while hidden), can_submit, why (when not)."""
    out: Dict[str, Any] = {"role": "", "state": "none", "mine": None, "other": None, "can_submit": False, "why": "", "has_manager": bool(manager_of(store, subject_id))}
    if cycle is None:
        out["why"] = "There is no cycle to rate."
        return out
    status = getattr(cycle, "status", "")
    state = "closed" if status == "closed" else rating_window_state(cycle, today_iso)
    out["state"] = state
    role = "self" if viewer_id == subject_id else ("manager" if (viewer_id and viewer_id == manager_of(store, subject_id)) else "")
    out["role"] = role
    ratings = {r["rater_role"]: r for r in store.get_cycle_ratings(cycle.id, subject_id)}
    if role:
        out["mine"] = ratings.get(role)
        other_role = "manager" if role == "self" else "self"
        if state in ("after", "closed"):                               # the window is over: both sides can see both
            out["other"] = ratings.get(other_role)
    if not role:
        out["why"] = "Only the person and their reporting manager can rate."
    elif status not in ("active", "evaluating"):
        out["why"] = "This cycle has ended, so its ratings are view-only."
    elif state == "none":
        out["why"] = "This cycle has no rating window."
    elif state == "before":
        out["why"] = f"The rating window opens on {_nice(cycle.rating_start)}."
    elif state == "after":
        out["why"] = "The rating window has ended."
    elif out["mine"]:
        out["why"] = "Already submitted: a rating is locked once it is sent."
    else:
        out["can_submit"] = True
    return out


def parse_values(payload: Dict[str, Any]) -> Tuple[Optional[Dict[str, int]], str]:
    vals: Dict[str, int] = {}
    for k in KEYS:
        raw = payload.get(k)
        try:
            n = int(str(raw).strip())
        except (TypeError, ValueError):
            return None, f"Give {LABELS[k]} a rating from 1 to 5."
        if n < 1 or n > 5 or str(raw).strip() != str(n):
            return None, f"{LABELS[k]} must be a whole number from 1 to 5."
        vals[k] = n
    return vals, ""


def submit_rating(store: Any, cycle: Any, viewer_id: str, subject_id: str, payload: Dict[str, Any], today_iso: str) -> Tuple[bool, str]:
    ctx = rating_context(store, cycle, viewer_id, subject_id, today_iso)
    if not ctx["can_submit"]:
        return False, ctx["why"] or "You cannot rate now."
    vals, err = parse_values(payload)
    if vals is None:
        return False, err
    if not store.save_cycle_rating(cycle.id, subject_id, ctx["role"], viewer_id, vals["learning"], vals["earning"], vals["contribution"]):
        return False, "Already submitted: a rating is locked once it is sent."
    subject = store.get_user_by_id(subject_id)
    who = "their own" if ctx["role"] == "self" else f"{getattr(subject, 'name', subject_id)}'s"
    store.add_activity(event_type="cycle_rating", actor_id=viewer_id, actor_name=getattr(store.get_user_by_id(viewer_id), "name", viewer_id), cosmonaut_id=subject_id,
                       badge_id="", summary=f"Gave {who} {ctx['role']} rating for '{cycle.name}'.", cycle_id=cycle.id)
    return True, "Your rating is saved. It is locked now and the other side sees it when the rating window ends." if ctx["role"] == "self" \
        else f"Your rating of {getattr(subject, 'name', subject_id)} is saved and locked."
