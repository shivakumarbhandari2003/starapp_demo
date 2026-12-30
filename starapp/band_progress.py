"""Global band progress, promotion and the frozen per-cycle result (StarApp 2.0, owner's plan memory/PLAN_V2_CYCLE_BAND_PROGRESS.md).

GLOBAL PROGRESS (the bar a cosmonaut sees first): the badges of the person's CURRENT band that the Guardian approved - from any cycle, old data included -
counted per Power (Tech / Domain / Leadership) up to that Power's mandatory minimum (`band_criteria.MIN_BADGES`), divided by the band's total minimum.
1 badge = 10 stars, so B2 needs 10 badges = 100 points to move although one cycle only asks for its weightage share (40 stars = 4 badges). A badge of a lower
band never counts for a higher band. The bar is DERIVED from the earned-badge history (nothing to keep in step); after a promotion it restarts at 0.

PROMOTION: only the Guardian promotes (button always shown, no 100 % gate). It takes effect at once when no cycle is running, otherwise it waits (`pending`)
and is applied when the next cycle starts. Every move is kept in `band_moves`.

CYCLE RESULT: when a cycle closes, what each person reached in it (weights of their band, stars per metric, badges, progress, ratings) is written once into
`cycle_results` and never changed again."""
from typing import Any, Dict, Iterable, List, Optional, Tuple

from starapp.clock import today_ist_iso

from starapp.band_criteria import (BAND_LABELS, MIN_BADGES, POWERS, STARS_PER_BADGE, min_badges, next_band, power_group, total_min_badges)

EARNED_DECISIONS = ("approve", "approved")


def _earned_counts(store: Any, user_ids: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, Dict[str, int]]]:
    """{user_id: {band: {power: badges}}}: distinct badges with a Guardian-approved marksheet, grouped by the badge's own band and Power (Business counts as Domain)."""
    sql = ("SELECT m.cosmonaut_id AS uid, b.target_band AS band, COALESCE(p.power_name, '') AS power, COUNT(DISTINCT m.badge_id) AS n "
           "FROM assessment_marksheets m JOIN badges b ON b.id = m.badge_id LEFT JOIN badge_powers p ON p.badge_id = b.id "
           "WHERE m.assessor_role = 'guardian' AND LOWER(m.decision) IN ('approve', 'approved') ")
    args: List[Any] = []
    ids = list(user_ids) if user_ids is not None else None
    if ids is not None and 0 < len(ids) <= 500:
        sql += "AND m.cosmonaut_id IN (%s) " % ",".join("?" for _ in ids)
        args = ids
    sql += "GROUP BY m.cosmonaut_id, b.target_band, COALESCE(p.power_name, '')"
    out: Dict[str, Dict[str, Dict[str, int]]] = {}
    for r in store.db.conn.execute(sql, args).fetchall():
        group = power_group(r["power"])
        if not group:
            continue
        slot = out.setdefault(r["uid"], {}).setdefault(str(r["band"] or "").upper(), {})
        slot[group] = slot.get(group, 0) + int(r["n"])
    return out


def _progress_of(band: str, earned_by_power: Dict[str, int]) -> Dict[str, Any]:
    band = str(band or "").upper()
    need = min_badges(band)
    need_total = sum(need.values())
    counted = {p: min(int(earned_by_power.get(p, 0)), need[p]) for p in POWERS}
    earned_total = sum(counted.values())
    nb = next_band(band)
    if band not in MIN_BADGES:
        status = "none"                                   # CEO / not on the ladder
    elif not nb or need_total == 0:
        status = "top"                                    # B6: no next band, no mandatory badges
    elif earned_total >= need_total:
        status = "ready"
    else:
        status = "in_progress"
    label = BAND_LABELS.get(band, {})
    return {
        "band": band, "title": label.get("title", ""), "level": label.get("level", ""),
        "next_band": nb, "next_title": BAND_LABELS.get(nb, {}).get("title", ""),
        "need": need, "earned": counted, "raw": {p: int(earned_by_power.get(p, 0)) for p in POWERS},
        "earned_total": earned_total, "need_total": need_total,
        "pct": int(round(earned_total * 100 / need_total)) if need_total else 0,
        "stars": earned_total * STARS_PER_BADGE, "stars_need": need_total * STARS_PER_BADGE,
        "status": status,
    }


def compute_band_progress(store: Any, users: List[Any]) -> Dict[str, Dict[str, Any]]:
    """{user_id: progress} for the given users, in ONE grouped query (never one query per person)."""
    if not users:
        return {}
    counts = _earned_counts(store, [u.id for u in users])
    return {u.id: _progress_of(getattr(u, "band", ""), counts.get(u.id, {}).get(str(getattr(u, "band", "") or "").upper(), {})) for u in users}


def band_progress_for(store: Any, user: Any) -> Dict[str, Any]:
    return compute_band_progress(store, [user]).get(user.id) or _progress_of(getattr(user, "band", ""), {})


# ---------------------------------------------------------------------------------------------------------------------------------- promotion
def _running_cycle_ids(store: Any) -> List[str]:
    return [c.id for c in store.get_all_cycles() if getattr(c, "status", "") in ("active", "evaluating")]


def pending_move(store: Any, user_id: str) -> Optional[Dict[str, Any]]:
    rows = store.get_band_moves(user_id, "pending")
    return rows[-1] if rows else None


def pending_moves_by_user(store: Any) -> Dict[str, Dict[str, Any]]:
    return {m["user_id"]: m for m in store.get_band_moves(None, "pending")}


def can_be_promoted(store: Any, user: Any) -> Tuple[bool, str]:
    """(ok, why not): a cosmonaut on the ladder with a band above, without a promotion already waiting. The Guardian accounts are never promoted."""
    if user is None:
        return False, "Person not found."
    if user.id not in {u.id for u in store.get_all_cosmonauts()}:
        return False, f"{user.name} is not a cosmonaut, so there is no band to move."
    nb = next_band(getattr(user, "band", ""))
    if not nb:
        return False, f"{user.name} is in {getattr(user, 'band', '')}, the top band: there is no next band."
    if pending_move(store, user.id):
        return False, f"A promotion of {user.name} is already waiting for the next cycle."
    return True, ""


def promote_cosmonaut(store: Any, user_id: str, actor_id: str = "guardian_1", note: str = "") -> Tuple[bool, str, str]:
    """The Guardian promotes one person to the next band. Returns (ok, message, status) with status 'applied' or 'pending'.
    No cycle running -> the band changes now. A cycle running -> it is saved as pending and applied when the next cycle starts (a band never changes under a
    running cycle: that cycle's goals and targets were set for the old band)."""
    user = store.get_user_by_id(user_id)
    ok, why = can_be_promoted(store, user)
    if not ok:
        return False, why, ""
    old, new = str(user.band).upper(), next_band(user.band)
    running = _running_cycle_ids(store)
    cycle_id = running[0] if running else (store.get_active_cycle_id() or "")
    label = f"{new} {BAND_LABELS.get(new, {}).get('title', '')}".strip()
    if running:
        store.add_band_move(user.id, old, new, cycle_id, "pending", actor_id, note)
        store.add_notification(recipient_id=user.id, title="Promotion decided", message=f"You will move to {label} when the next cycle starts.",
                               link_section="c_submission", event_type="band_promotion_pending", related_badge_id="")
        store.add_activity(event_type="band_promotion_pending", actor_id=actor_id, actor_name="Guardian", cosmonaut_id=user.id, badge_id="",
                           summary=f"{user.name}: promotion {old} -> {new} decided; applies when the next cycle starts.", cycle_id=cycle_id)
        return True, f"{user.name} will move to {label} when the next cycle starts.", "pending"
    store.add_band_move(user.id, old, new, cycle_id, "applied", actor_id, note)
    store.save_user_band_update(user.id, new)
    store.add_notification(recipient_id=user.id, title=f"Promoted to {label}", message=f"You are now in {label}. Your band progress starts again from zero.",
                           link_section="c_submission", event_type="band_promotion", related_badge_id="")
    store.add_activity(event_type="band_promotion", actor_id=actor_id, actor_name="Guardian", cosmonaut_id=user.id, badge_id="",
                       summary=f"{user.name} promoted {old} -> {new}.", cycle_id=cycle_id)
    return True, f"{user.name} is now in {label}.", "applied"


def cancel_pending_promotion(store: Any, user_id: str, actor_id: str = "guardian_1") -> Tuple[bool, str]:
    mv = pending_move(store, user_id)
    if not mv:
        return False, "There is no promotion waiting for this person."
    store.set_band_move_status(mv["id"], "cancelled")
    user = store.get_user_by_id(user_id)
    store.add_activity(event_type="band_promotion_cancelled", actor_id=actor_id, actor_name="Guardian", cosmonaut_id=user_id, badge_id="",
                       summary=f"Promotion of {getattr(user, 'name', user_id)} ({mv['from_band']} -> {mv['to_band']}) cancelled before it applied.", cycle_id=mv.get("cycle_id", ""))
    return True, f"The waiting promotion of {getattr(user, 'name', user_id)} was cancelled."


def apply_pending_moves(store: Any) -> int:
    """Called when a cycle starts: every promotion that was waiting is applied (the person enters the new cycle in the new band). A move whose person is no
    longer in its `from_band` is dropped (cancelled). Returns how many were applied."""
    applied = 0
    for mv in store.get_band_moves(None, "pending"):
        user = store.get_user_by_id(mv["user_id"])
        if user is None or str(user.band).upper() != mv["from_band"]:
            store.set_band_move_status(mv["id"], "cancelled")
            continue
        store.save_user_band_update(user.id, mv["to_band"])
        store.set_band_move_status(mv["id"], "applied")
        label = f"{mv['to_band']} {BAND_LABELS.get(mv['to_band'], {}).get('title', '')}".strip()
        store.add_notification(recipient_id=user.id, title=f"Promoted to {label}", message=f"You are now in {label}. Your band progress starts again from zero.",
                               link_section="c_submission", event_type="band_promotion", related_badge_id="")
        applied += 1
    return applied


# --------------------------------------------------------------------------------------------------------------------------- the frozen cycle result
def freeze_cycle_results(store: Any, cycle_id: str) -> int:
    """Writes (once) what every cosmonaut reached in the cycle: the weights of their band, stars per metric, badges earned in it, where the global bar
    stood when it closed and both ratings. An existing row is never changed. Returns how many rows were written."""
    from starapp.cycles import compute_cycle_candidate_performance, compute_star_metrics
    rows = compute_cycle_candidate_performance(cycle_id, store)
    if not rows:
        return 0
    stars = compute_star_metrics(cycle_id, rows, store)
    users = [u for u in (store.get_user_by_id(r["user_id"]) for r in rows) if u is not None]
    prog = compute_band_progress(store, users)
    weights = store.get_kra_weightages(cycle_id)
    ratings: Dict[str, Dict[str, Any]] = {}
    for rt in store.get_cycle_ratings(cycle_id):
        ratings.setdefault(rt["user_id"], {})[rt["rater_role"]] = {"learning": rt["learning"], "earning": rt["earning"], "contribution": rt["contribution"]}
    out = []
    for r in rows:
        uid = r["user_id"]
        band = str(r.get("band_code") or "").upper()
        w = weights.get(band, {"learning": 0, "earning": 0, "contribution": 0})
        sm = stars.get(uid) or {}
        pg = prog.get(uid) or _progress_of(band, {})

        def actual(key: str) -> int:
            return int((sm.get(key) or {}).get("actual") or 0)
        out.append({
            "cycle_id": cycle_id, "user_id": uid, "band": band,
            "learning_pct": w["learning"], "earning_pct": w["earning"], "contribution_pct": w["contribution"],
            "learning_stars": actual("learning"), "earning_stars": actual("earning"), "contribution_stars": actual("contribution"),
            "badges_earned": int(r.get("badges_earned", 0) or 0),
            "progress_earned": pg["earned_total"], "progress_need": pg["need_total"],
            "details": {"ratings": ratings.get(uid, {}), "extra_stars": (sm.get("extra") or {}).get("stars", 0), "progress_by_power": pg["earned"],
                        "frozen_on": today_ist_iso()},
        })
    return store.save_cycle_results(out)
