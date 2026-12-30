"""
STARAPP 6-MONTH PERFORMANCE CYCLES & DUAL-ROLE APPRAISAL ENGINE
Manages 6-month cycle creation, participant enrollment, dual-role candidate performance
(both as Cosmonaut and as Reviewer), hike/compensation calculations, and cycle closure.
"""

import json
import datetime
from typing import List, Dict, Any, Optional, Tuple
from starapp.read_batch import batched_reads
from starapp.members import REMOVED, carry_over, excluded_ids
from starapp.models import (
    DEFAULT_CYCLE_ID,
    DEFAULT_HIKE_POLICY,
    PerformanceCycle,
    CycleEnrollment,
    CyclePerformanceAppraisal,
    Badge,
    User,
    add_six_months_iso,
    current_iso_timestamp,
)
from starapp.accounts import is_active
from starapp.mapping_data import BAND_CODES, get_higher_bands
from starapp.clock import today_ist_iso


def _next_band(band_code: str) -> str:
    if band_code in BAND_CODES:
        idx = BAND_CODES.index(band_code)
        if idx + 1 < len(BAND_CODES):
            return BAND_CODES[idx + 1]
    return ""


def _resolve_tier_and_hike(score: float, policy: Optional[Dict[str, Any]] = None, has_activity: bool = True) -> Tuple[str, float]:
    """Maps a 0-100 composite performance score to a rating tier and recommended hike %."""
    if not has_activity:
        return "Not Assessed", 0.0
    p = policy if isinstance(policy, dict) else DEFAULT_HIKE_POLICY
    slabs = p.get("slabs") or DEFAULT_HIKE_POLICY["slabs"]
    sorted_slabs = sorted(slabs, key=lambda s: float(s.get("min_score", 0.0)), reverse=True)
    for slab in sorted_slabs:
        if score >= float(slab.get("min_score", 0.0)):
            return str(slab.get("tier", "Meets Expectations")), float(slab.get("recommended_hike_pct", 0.0))
    return "Needs Development", 0.0


def _members_only(store: Any, cycle_id: str, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = excluded_ids(store, cycle_id)
    return [dict(r) for r in rows if r["user_id"] not in out]


def compute_cycle_candidate_performance(
    cycle_id: str,
    store: Any,
    users_override: Optional[List[User]] = None
) -> List[Dict[str, Any]]:
    """
    Public entry point. The full-cohort result (users_override is None) is memoised per cycle and
    recomputed only after the store / database actually changes, so navigating between Guardian pages
    does not redo the whole appraisal maths. Rows are returned as copies so callers may mutate them.
    """
    if hasattr(store, "_memoized"):
        def build():
            rows = _compute_cycle_candidate_performance_uncached(cycle_id, store, None)
            return rows, {r["user_id"]: r for r in rows}

        rows, by_uid = store._memoized(f"cycle_perf:{cycle_id}", build, extra=cycle_id, scope="learning")
        if users_override is None:
            return _members_only(store, cycle_id, rows)
        # A single user's row does not depend on anybody else's, so serve it from the cached cohort result
        # instead of regrouping every table of the cycle for one person (done on every cadet page view).
        if all(u.id in by_uid for u in users_override):
            ordered = sorted(
                users_override,
                key=lambda u: ({b: i for i, b in enumerate(BAND_CODES)}.get(getattr(u, "band", "B1"), 99), getattr(u, "name", ""))
            )
            return [dict(by_uid[u.id]) for u in ordered]
    rows = _compute_cycle_candidate_performance_uncached(cycle_id, store, users_override)
    return rows if users_override is not None else _members_only(store, cycle_id, rows)


@batched_reads()
def _compute_cycle_candidate_performance_uncached(
    cycle_id: str,
    store: Any,
    users_override: Optional[List[User]] = None
) -> List[Dict[str, Any]]:
    """
    Computes complete performance telemetry inside `cycle_id` for every candidate across BOTH roles:
      1. Performance as Cosmonaut (assigned badges, earned badges, 50-mark avg & rubric breakdown, first-attempt rate)
      2. Performance as Reviewer (badge reviews completed, projects authored/released, submissions graded, avg marks awarded)
    Combines them into a cycle composite score, tier, and recommended hike %.
    """
    cycle = store.get_cycle(cycle_id)
    policy = cycle.hike_policy if cycle else DEFAULT_HIKE_POLICY
    enrollments = {e.user_id: e for e in store.get_cycle_enrollments(cycle_id)}
    existing_appraisals = {a.cosmonaut_id: a for a in store.get_cycle_appraisals(cycle_id)}

    candidates = users_override if users_override is not None else store.get_all_cosmonauts()
    # Keep deterministic band -> name order
    band_rank = {b: i for i, b in enumerate(BAND_CODES)}
    candidates = sorted(candidates, key=lambda u: (band_rank.get(getattr(u, "band", "B1"), 99), getattr(u, "name", "")))

    cycle_badges = store.get_all_badges(cycle_id=cycle_id)
    badges_map = {b.id: b for b in cycle_badges}
    cycle_timelines = store.get_timelines_dict(cycle_id=cycle_id)
    cycle_mappings = store.get_band_mappings(cycle_id=cycle_id)
    cycle_requests = store.get_mapping_requests(cycle_id=cycle_id)
    cycle_prompts = store.get_reviewer_project_prompts(cycle_id=cycle_id)
    cycle_subs = store.get_all_submissions(cycle_id=cycle_id)
    cycle_asms = store.get_all_assessments(cycle_id=cycle_id)
    cycle_exts = store.get_all_extensions(cycle_id=cycle_id)

    # Query badge_reviewer_assignments for this cycle
    rev_assignments_by_user: Dict[str, List[Dict[str, Any]]] = {}
    if store.db and getattr(store.db, "conn", None):
        try:
            rows = store.db.conn.execute(
                "SELECT * FROM badge_reviewer_assignments WHERE cycle_id = ?",
                (cycle_id,)
            ).fetchall()
            for r in rows:
                d = dict(r)
                rev_assignments_by_user.setdefault(d.get("reviewer_id", ""), []).append(d)
        except Exception:
            pass

    # ----------------------------------------------------------------------------------
    # PERFORMANCE: group every cycle table by user ONCE. The previous implementation re-scanned
    # the full submission / assessment / timeline / mapping lists for each candidate (O(users x rows)),
    # which took ~50 s for 3,000 users. Grouped lookups make the whole computation O(users + rows).
    # ----------------------------------------------------------------------------------
    subs_by_cosmo: Dict[str, List[Any]] = {}
    subs_by_pair: Dict[Tuple[str, str], List[Any]] = {}
    for sub_row in cycle_subs:
        subs_by_cosmo.setdefault(sub_row.cosmonaut_id, []).append(sub_row)
        subs_by_pair.setdefault((sub_row.badge_id, sub_row.cosmonaut_id), []).append(sub_row)
    asms_by_cosmo: Dict[str, List[Any]] = {}
    reviewer_asms_by_uid: Dict[str, List[Any]] = {}
    for asm_row in cycle_asms:
        asms_by_cosmo.setdefault(asm_row.cosmonaut_id, []).append(asm_row)
        if getattr(asm_row, "assessor_role", "") == "reviewer":
            reviewer_asms_by_uid.setdefault(asm_row.reviewer_id, []).append(asm_row)
    exts_by_cosmo: Dict[str, List[Any]] = {}
    for ext_row in cycle_exts:
        exts_by_cosmo.setdefault(ext_row.cosmonaut_id, []).append(ext_row)

    badge_lookup: Dict[str, Any] = {}
    for b_row in cycle_badges:
        for key in (b_row.id, b_row.code, b_row.title):
            badge_lookup.setdefault(key, b_row)

    # Only published badges count as active assigned milestones (same rule as before, computed once).
    published_badge_ids = {b_row.id for b_row in cycle_badges if getattr(b_row, "is_published", False)}

    timeline_badges_by_cosmo: Dict[str, set] = {}
    completed_badges_by_cosmo: Dict[str, set] = {}
    pairs_by_reviewer: Dict[str, set] = {}
    for tl_row in cycle_timelines.values():
        if tl_row.badge_id in published_badge_ids:
            timeline_badges_by_cosmo.setdefault(tl_row.cosmonaut_id, set()).add(tl_row.badge_id)
            rid = getattr(tl_row, "reviewer_id", "")
            if rid:
                pairs_by_reviewer.setdefault(rid, set()).add((tl_row.badge_id, tl_row.cosmonaut_id))
        if getattr(tl_row, "status", "") == "completed":
            completed_badges_by_cosmo.setdefault(tl_row.cosmonaut_id, set()).add(tl_row.badge_id)

    mapped_badges_by_cosmo: Dict[str, set] = {}
    for m in cycle_mappings:
        m_b = m.get("badge_id") or m.get("badge")
        matched_b = badge_lookup.get(m_b)
        if matched_b and matched_b.id in published_badge_ids:
            for cid in m.get("cosmonauts", []):
                mapped_badges_by_cosmo.setdefault(cid, set()).add(matched_b.id)
        resolved_bid = matched_b.id if matched_b else m_b
        if resolved_bid and (resolved_bid in published_badge_ids or not matched_b):
            for rid in m.get("reviewers", []):
                bucket = pairs_by_reviewer.setdefault(rid, set())
                for cid in m.get("cosmonauts", []):
                    bucket.add((resolved_bid, cid))

    assigned_published_by_cosmo: Dict[str, set] = {}
    badges_by_reviewer: Dict[str, List[Any]] = {}
    for b_row in cycle_badges:
        if getattr(b_row, "is_published", False):
            for cid in getattr(b_row, "assigned_cosmonaut_ids", []):
                assigned_published_by_cosmo.setdefault(cid, set()).add(b_row.id)
        arid = getattr(b_row, "assigned_reviewer_id", "")
        if arid:
            badges_by_reviewer.setdefault(arid, []).append(b_row)

    prompts_by_reviewer: Dict[str, List[Any]] = {}
    for p_row in cycle_prompts:
        prompts_by_reviewer.setdefault(getattr(p_row, "reviewer_id", ""), []).append(p_row)
    requests_by_reviewer: Dict[str, List[Any]] = {}
    for r_row in cycle_requests:
        requests_by_reviewer.setdefault(r_row.get("reviewer_id"), []).append(r_row)

    results: List[Dict[str, Any]] = []

    for u in candidates:
        uid = u.id
        enr = enrollments.get(uid)
        band_code = (enr.band_code if enr else None) or getattr(u, "band", "B1") or "B1"
        base_salary = float(enr.base_salary) if enr else 0.0

        # ------------------------------------------------------------------
        # 1. AS COSMONAUT METRICS (within cycle_id)
        # ------------------------------------------------------------------
        assigned_badge_ids = set(timeline_badges_by_cosmo.get(uid, ()))
        assigned_badge_ids |= mapped_badges_by_cosmo.get(uid, set())
        assigned_badge_ids |= assigned_published_by_cosmo.get(uid, set())

        u_subs = subs_by_cosmo.get(uid, [])
        u_asms = asms_by_cosmo.get(uid, [])
        u_exts = exts_by_cosmo.get(uid, [])

        for s in u_subs:
            assigned_badge_ids.add(s.badge_id)

        badges_assigned = len(assigned_badge_ids)
        badges_submitted = len({s.badge_id for s in u_subs})
        total_attempts = len(u_subs)

        # Prefer Guardian final evaluations per badge; fall back to reviewer assessment if pending Guardian
        guardian_approved_asms = [
            a for a in u_asms
            if a.decision in ("approve", "approved") and getattr(a, "assessor_role", "guardian") == "guardian"
        ]
        earned_badge_ids = {a.badge_id for a in guardian_approved_asms}
        earned_badge_ids |= completed_badges_by_cosmo.get(uid, set())

        badges_earned = len(earned_badge_ids)
        first_attempt_passes = sum(1 for a in guardian_approved_asms if getattr(a, "attempt_number", 1) == 1)

        # Average marks across final Guardian marksheets (or latest per badge if not yet earned)
        eval_pool = guardian_approved_asms
        if not eval_pool and u_asms:
            # Use latest per badge if any evaluations exist
            by_badge: Dict[str, Any] = {}
            for a in sorted(u_asms, key=lambda x: getattr(x, "reviewed_at", "")):
                by_badge[a.badge_id] = a
            eval_pool = list(by_badge.values())

        if eval_pool:
            avg_marks = round(sum(a.total_marks for a in eval_pool) / len(eval_pool), 2)
            avg_percentage = round(sum(a.percentage for a in eval_pool) / len(eval_pool), 1)
            rubric_avgs = {
                "business": round(sum(a.business_understanding for a in eval_pool) / len(eval_pool), 1),
                "architecture": round(sum(a.architecture_report for a in eval_pool) / len(eval_pool), 1),
                "technical": round(sum(a.technical_knowledge for a in eval_pool) / len(eval_pool), 1),
                "presentation": round(sum(a.presentation for a in eval_pool) / len(eval_pool), 1),
                "qa": round(sum(a.qa for a in eval_pool) / len(eval_pool), 1),
            }
        else:
            avg_marks = 0.0
            avg_percentage = 0.0
            rubric_avgs = {"business": 0.0, "architecture": 0.0, "technical": 0.0, "presentation": 0.0, "qa": 0.0}

        cosmo_completion_pct = round((badges_earned / max(1, badges_assigned)) * 100.0, 1) if badges_assigned > 0 else 0.0
        cosmo_has_activity = bool(badges_assigned > 0 or total_attempts > 0 or len(eval_pool) > 0)
        if cosmo_has_activity:
            # 70% assessment marks % + 30% badge completion %
            cosmo_score = round((avg_percentage * 0.70) + (cosmo_completion_pct * 0.30), 1)
        else:
            cosmo_score = 0.0

        # ------------------------------------------------------------------
        # 2. AS REVIEWER METRICS (within cycle_id)
        # ------------------------------------------------------------------
        u_badge_assigns = list(rev_assignments_by_user.get(uid, []))
        assigned_review_badge_ids = {a["badge_id"] for a in u_badge_assigns}
        for b in badges_by_reviewer.get(uid, ()):
            if b.id not in assigned_review_badge_ids:
                assigned_review_badge_ids.add(b.id)
                u_badge_assigns.append({
                    "badge_id": b.id,
                    "status": "approved" if getattr(b, "workflow_status", "") == "approved" else (
                        "returned" if getattr(b, "workflow_status", "") == "returned" else "pending"
                    )
                })

        badge_reviews_assigned = len(u_badge_assigns)
        badge_reviews_completed = sum(1 for a in u_badge_assigns if a.get("status") in ("approved", "returned"))

        u_map_reqs = requests_by_reviewer.get(uid, [])
        mapping_invitations_total = len(u_map_reqs)
        mapping_invitations_accepted = sum(1 for r in u_map_reqs if r.get("status") == "accepted")

        # Cadets & badges mapped to this reviewer for cohort mentorship / project creation / grading (published badges)
        reviewer_mapped_pairs = pairs_by_reviewer.get(uid, set())

        u_prompts = prompts_by_reviewer.get(uid, [])
        projects_created = len(u_prompts)
        projects_released = sum(1 for p in u_prompts if getattr(p, "status", "") in ("released", "sent"))

        # Submissions assigned to this reviewer in cycle_id
        assigned_sub_ids = set()
        for pair in reviewer_mapped_pairs:
            for sub_row in subs_by_pair.get(pair, ()):
                assigned_sub_ids.add(sub_row.id)
        # Reviewer marksheets submitted by uid in cycle_id
        u_reviewer_asms = reviewer_asms_by_uid.get(uid, [])
        for a in u_reviewer_asms:
            assigned_sub_ids.add(a.submission_id)

        submissions_assigned_to_review = len(assigned_sub_ids)
        submissions_graded = len({a.submission_id for a in u_reviewer_asms})
        reviewer_avg_marks_given = round(
            sum(a.total_marks for a in u_reviewer_asms) / len(u_reviewer_asms), 2
        ) if u_reviewer_asms else 0.0

        # Reviewer execution task denominator: badge reviews + distinct mapped badges expecting projects + submissions to grade
        mapped_badge_count_for_proj = len({pair[0] for pair in reviewer_mapped_pairs})
        expected_proj_tasks = max(mapped_badge_count_for_proj, projects_created)
        total_rev_tasks = badge_reviews_assigned + expected_proj_tasks + submissions_assigned_to_review
        completed_rev_tasks = (
            badge_reviews_completed
            + min(expected_proj_tasks, projects_released)
            + min(submissions_assigned_to_review, submissions_graded)
        )
        reviewer_has_activity = bool(total_rev_tasks > 0 or mapping_invitations_total > 0 or projects_created > 0 or submissions_graded > 0)

        if total_rev_tasks > 0:
            reviewer_score = round((completed_rev_tasks / total_rev_tasks) * 100.0, 1)
        elif mapping_invitations_total > 0:
            reviewer_score = round((mapping_invitations_accepted / mapping_invitations_total) * 100.0, 1)
        else:
            reviewer_score = 0.0

        # ------------------------------------------------------------------
        # 3. COMBINED SCORE, TIER & HIKE CALCULATION
        # ------------------------------------------------------------------
        if cosmo_has_activity and reviewer_has_activity:
            w = policy.get("weights") or DEFAULT_HIKE_POLICY["weights"]
            cw = float(w.get("cosmonaut_marks_weight", 0.55)) + float(w.get("cosmonaut_completion_weight", 0.25))
            rw = float(w.get("reviewer_execution_weight", 0.20))
            denom = max(0.01, cw + rw)
            composite_score = round(((cosmo_score * cw) + (reviewer_score * rw)) / denom, 1)
        elif cosmo_has_activity:
            composite_score = cosmo_score
        elif reviewer_has_activity:
            composite_score = reviewer_score
        else:
            composite_score = 0.0

        has_any_activity = cosmo_has_activity or reviewer_has_activity
        tier, rec_hike_pct = _resolve_tier_and_hike(composite_score, policy, has_activity=has_any_activity)

        saved_app = existing_appraisals.get(uid)
        if saved_app:
            eff_base_salary = float(saved_app.base_salary) if saved_app.base_salary else base_salary
            approved_hike_pct = float(saved_app.approved_hike_pct)
            bonus_amount = float(saved_app.bonus_amount)
            rec_promo = saved_app.recommended_promotion_band
            remarks = saved_app.guardian_remarks
            app_status = saved_app.status
            finalized_by = saved_app.finalized_by
            finalized_at = saved_app.finalized_at
        else:
            eff_base_salary = base_salary
            approved_hike_pct = rec_hike_pct
            bonus_amount = 0.0
            rec_promo = _next_band(band_code) if (composite_score >= 85.0 and badges_earned > 0) else ""
            remarks = ""
            app_status = "preview"
            finalized_by = ""
            finalized_at = ""

        hike_amount = round(eff_base_salary * (approved_hike_pct / 100.0), 2) if eff_base_salary > 0 else 0.0
        new_salary = round(eff_base_salary + hike_amount, 2) if eff_base_salary > 0 else 0.0

        results.append({
            "cycle_id": cycle_id,
            "user_id": uid,
            "name": u.name,
            "avatar": u.avatar,
            "email": u.email,
            "band_code": band_code,
            "learning_track": getattr(u, "learning_track", ""),
            "role": getattr(u, "role", "cosmonaut"),
            "roles": list(getattr(u, "roles", [])),
            # As Cosmonaut
            "cosmo_has_activity": cosmo_has_activity,
            "badges_assigned": badges_assigned,
            "badges_submitted": badges_submitted,
            "badges_earned": badges_earned,
            "first_attempt_passes": first_attempt_passes,
            "total_attempts": total_attempts,
            "extensions_count": len(u_exts),
            "avg_marks": avg_marks,
            "avg_percentage": avg_percentage,
            "cosmo_completion_pct": cosmo_completion_pct,
            "cosmo_score": cosmo_score,
            "rubric_avgs": rubric_avgs,
            # As Reviewer
            "reviewer_has_activity": reviewer_has_activity,
            "badge_reviews_assigned": badge_reviews_assigned,
            "badge_reviews_completed": badge_reviews_completed,
            "mapping_invitations_total": mapping_invitations_total,
            "mapping_invitations_accepted": mapping_invitations_accepted,
            "mapped_cohorts_count": len(reviewer_mapped_pairs),
            "projects_created": projects_created,
            "projects_released": projects_released,
            "submissions_assigned_to_review": submissions_assigned_to_review,
            "submissions_graded": submissions_graded,
            "reviewer_avg_marks_given": reviewer_avg_marks_given,
            "reviewer_score": reviewer_score,
            # Overall & Appraisal
            "composite_score": composite_score,
            "performance_tier": tier,
            "base_salary": eff_base_salary,
            "recommended_hike_pct": rec_hike_pct,
            "approved_hike_pct": approved_hike_pct,
            "hike_amount": hike_amount,
            "new_salary": new_salary,
            "bonus_amount": bonus_amount,
            "recommended_promotion_band": rec_promo,
            "guardian_remarks": remarks,
            "status": app_status,
            "finalized_by": finalized_by,
            "finalized_at": finalized_at,
        })

    return results


def calculate_and_save_cycle_appraisals(
    cycle_id: str,
    store: Any,
    actor_id: str = "guardian_1",
    preserve_manual_overrides: bool = True
) -> List[CyclePerformanceAppraisal]:
    """Calculates dual-role performance & appraisal rows for all cycle members and persists them in SQLite."""
    rows = compute_cycle_candidate_performance(cycle_id, store)
    now_iso = current_iso_timestamp()
    saved: List[CyclePerformanceAppraisal] = []

    for r in rows:
        uid = r["user_id"]
        app_id = f"app_{cycle_id}_{uid}"
        existing = store.get_cycle_appraisal(cycle_id, uid)
        if existing and preserve_manual_overrides:
            # Keep manually adjusted hike/salary/remarks if already edited by Guardian
            base_sal = existing.base_salary if existing.base_salary > 0 else r["base_salary"]
            appr_hike = existing.approved_hike_pct if existing.status in ("adjusted", "finalized") else r["recommended_hike_pct"]
            promo_band = existing.recommended_promotion_band if existing.status in ("adjusted", "finalized") else r["recommended_promotion_band"]
            remarks = existing.guardian_remarks
            bonus = existing.bonus_amount
            status = "adjusted" if existing.status == "adjusted" else ("finalized" if existing.status == "finalized" else "calculated")
        else:
            base_sal = r["base_salary"]
            appr_hike = r["recommended_hike_pct"]
            promo_band = r["recommended_promotion_band"]
            remarks = r["guardian_remarks"]
            bonus = r["bonus_amount"]
            status = "calculated"

        hike_amt = round(base_sal * (appr_hike / 100.0), 2) if base_sal > 0 else 0.0
        new_sal = round(base_sal + hike_amt, 2) if base_sal > 0 else 0.0

        app_obj = CyclePerformanceAppraisal(
            id=app_id,
            cycle_id=cycle_id,
            cosmonaut_id=uid,
            band_code=r["band_code"],
            badges_assigned=r["badges_assigned"],
            badges_submitted=r["badges_submitted"],
            badges_earned=r["badges_earned"],
            first_attempt_passes=r["first_attempt_passes"],
            total_attempts=r["total_attempts"],
            avg_marks=r["avg_marks"],
            avg_percentage=r["avg_percentage"],
            cosmo_score=r["cosmo_score"],
            badge_reviews_assigned=r["badge_reviews_assigned"],
            badge_reviews_completed=r["badge_reviews_completed"],
            projects_created=r["projects_created"],
            projects_released=r["projects_released"],
            submissions_assigned_to_review=r["submissions_assigned_to_review"],
            submissions_graded=r["submissions_graded"],
            reviewer_avg_marks_given=r["reviewer_avg_marks_given"],
            reviewer_score=r["reviewer_score"],
            composite_score=r["composite_score"],
            performance_tier=r["performance_tier"],
            base_salary=base_sal,
            recommended_hike_pct=r["recommended_hike_pct"],
            approved_hike_pct=appr_hike,
            hike_amount=hike_amt,
            new_salary=new_sal,
            bonus_amount=bonus,
            recommended_promotion_band=promo_band,
            guardian_remarks=remarks,
            status=status,
            calculated_at=now_iso,
            finalized_by=existing.finalized_by if existing else "",
            finalized_at=existing.finalized_at if existing else "",
            details={
                "cosmo_completion_pct": r["cosmo_completion_pct"],
                "rubric_avgs": r["rubric_avgs"],
                "mapping_invitations_total": r["mapping_invitations_total"],
                "mapping_invitations_accepted": r["mapping_invitations_accepted"],
                "mapped_cohorts_count": r["mapped_cohorts_count"],
                "extensions_count": r["extensions_count"],
                "cosmo_has_activity": r["cosmo_has_activity"],
                "reviewer_has_activity": r["reviewer_has_activity"],
            },
        )
        store.save_cycle_appraisal(app_obj)
        saved.append(app_obj)

    cyc = store.get_cycle(cycle_id)
    if cyc and cyc.status == "active":
        cyc.status = "evaluating"
        store.save_cycle(cyc)

    store.add_activity(
        event_type="cycle_appraisals_calculated",
        actor_id=actor_id,
        actor_name="Guardian",
        cosmonaut_id="",
        badge_id="",
        summary=f"Calculated cycle performance (Cosmonaut + Reviewer) for {len(saved)} members in cycle '{cyc.name if cyc else cycle_id}'.",
        cycle_id=cycle_id
    )
    return saved


def finalize_and_close_cycle(cycle_id: str, store: Any, actor_id: str = "guardian_1", auto: bool = False) -> Tuple[bool, str]:
    """Finalizes cycle performance appraisals & compensation, locks the cycle (closed), and notifies candidates.
    `auto=True`: the cycle closed by itself after its end date (only the activity text differs)."""
    cyc = store.get_cycle(cycle_id)
    if not cyc:
        return False, f"Cycle '{cycle_id}' not found."
    if cyc.status == "closed":
        return False, f"Cycle '{cyc.name}' is already finalized and closed."
    if cyc.status == UPCOMING:
        return False, f"Cycle '{cyc.name}' has not started, so there is nothing to end."

    # Ensure calculations exist up to date
    appraisals = calculate_and_save_cycle_appraisals(cycle_id, store, actor_id=actor_id, preserve_manual_overrides=True)
    now_iso = current_iso_timestamp()

    for app_obj in appraisals:
        app_obj.status = "finalized"
        app_obj.finalized_by = actor_id
        app_obj.finalized_at = now_iso
        store.save_cycle_appraisal(app_obj)

        # Notify each active participant inside this cycle
        if app_obj.cosmo_score > 0 or app_obj.reviewer_score > 0:
            hike_note = f" Recommended Hike: +{app_obj.approved_hike_pct:.1f}%." if app_obj.approved_hike_pct > 0 else ""
            store.add_notification(
                recipient_id=app_obj.cosmonaut_id,
                title=f"Cycle Finalized: {cyc.name}",
                message=f"Your 6-month cycle performance appraisal is finalized (Overall Score: {app_obj.composite_score}/100, Tier: {app_obj.performance_tier}.{hike_note}). View it under Choose Cycle.",
                link_section="c_insights",
                event_type="cycle_finalized",
                related_badge_id="",
                cycle_id=cycle_id
            )

    cyc.status = "closed"
    cyc.closed_at = now_iso
    store.save_cycle(cyc)
    try:                                                    # what each person reached in this cycle is written once and never changed again
        from starapp.band_progress import freeze_cycle_results
        freeze_cycle_results(store, cycle_id)
    except Exception as exc:                                # closing the cycle must never fail because of the snapshot
        print(f"[Cycles] freezing the results of {cycle_id} failed: {exc!r}")

    store.add_activity(
        event_type="cycle_closed",
        actor_id=actor_id,
        actor_name="Guardian",
        cosmonaut_id="",
        badge_id="",
        summary=(f"Cycle '{cyc.name}' closed automatically after its end date ({cyc.start_date} → {cyc.end_date}); appraisals finalized." if auto
                 else f"Finalized and closed 6-month performance cycle '{cyc.name}' ({cyc.start_date} → {cyc.end_date})."),
        cycle_id=cycle_id
    )
    return True, f"Cycle '{cyc.name}' finalized & closed. You can now launch a new 6-month cycle."


def activate_cycle(cycle_id: str, store: Any, actor_id: str = "guardian_1") -> Tuple[bool, str, Optional[PerformanceCycle]]:
    """
    Sets `cycle_id` as the single Active 6-month cycle globally for all Cosmonauts & Reviewers.
    Any other currently active/evaluating cycle is cleanly closed/finalized first.
    """
    target = store.get_cycle(cycle_id)
    if not target:
        return False, f"Cycle '{cycle_id}' not found.", None
    if getattr(target, "status", "") == "closed":
        # an ended cycle is final: its data stays viewable, but it never runs again (create a new cycle instead)
        return False, f"Cycle '{target.name}' has ended and cannot be started again. You can still view it; create a new cycle to continue.", None
    if getattr(target, "status", "") == UPCOMING and not (getattr(target, "rating_start", "") and getattr(target, "rating_end", "")):
        # checked BEFORE anything is closed: a cycle without its 7-day rating window never starts (and never cuts the running one short)
        return False, f"Set the rating window of '{target.name}' (Edit cycle) before starting it.", None

    existing = store.get_all_cycles()
    closed_now: List[PerformanceCycle] = []
    for oc in existing:
        if oc.id != target.id and getattr(oc, "status", "") in ("active", "evaluating"):
            ok_close, err_close = finalize_and_close_cycle(oc.id, store, actor_id=actor_id)
            if not ok_close:
                oc.status = "closed"
                oc.closed_at = current_iso_timestamp()
                store.save_cycle(oc)
            closed_now.append(oc)

    was_upcoming = getattr(target, "status", "") == UPCOMING
    target.status = "active"
    target.closed_at = ""
    store.save_cycle(target)

    if was_upcoming and not store.get_cycle_enrollments(target.id):
        # first start of a saved cycle: carry the finalized salaries / promoted bands over from the cycle that came before it
        earlier = closed_now or sorted((c for c in store.get_all_cycles() if c.id != target.id and getattr(c, "status", "") == "closed"),
                                       key=lambda c: (getattr(c, "end_date", ""), getattr(c, "created_at", "")), reverse=True)
        _enroll_members(store, target, earlier[0] if earlier else None)

    # Ensure all active users are enrolled in the activated cycle
    existing_enr_uids = {e.user_id for e in store.get_cycle_enrollments(target.id)}
    now_iso = current_iso_timestamp()
    for u in store.get_all_users():
        if u.id not in existing_enr_uids and is_active(store, u.id):
            enr = CycleEnrollment(
                id=f"enr_{target.id}_{u.id}",
                cycle_id=target.id,
                user_id=u.id,
                cycle_role=getattr(u, "role", "cosmonaut") or "cosmonaut",
                band_code=getattr(u, "band", "B1") or "B1",
                track_code=getattr(u, "track_code", "") or "SD",
                base_salary=0.0,
                reporting_manager_id=getattr(u, "reporting_manager_id", "") or "",
                status="active",
                enrolled_at=now_iso,
            )
            store.save_cycle_enrollment(enr)

    if was_upcoming:
        carry_over(store, target)
    store.adopt_orphan_content(target.id)

    for enr in store.get_cycle_enrollments(target.id):          # everybody is told; the message opens Set Goals
        if enr.user_id in ("guardian_1", "admin") or enr.status == REMOVED:
            continue
        store.add_notification(
            recipient_id=enr.user_id, title=f"New cycle started: {target.name}",
            message=(f"It runs until {_nice(target.end_date)}. The rating window is {_nice(target.rating_start)} - {_nice(target.rating_end)}. "
                     "Set your goals for this cycle."),
            link_section="c_goals", event_type="cycle_started", related_badge_id="", cycle_id=target.id)

    store.add_activity(
        event_type="cycle_activated",
        actor_id=actor_id,
        actor_name="Guardian",
        cosmonaut_id="",
        badge_id="",
        summary=f"Activated 6-month cycle '{target.name}' ({target.start_date} → {target.end_date}) for all Cosmonauts & Reviewers.",
        cycle_id=target.id,
    )
    return True, f"'{target.name}' is now the Active cycle for all Cosmonauts & Reviewers.", target


def _enroll_members(store: Any, new_cycle: PerformanceCycle, prev_cycle: Optional[PerformanceCycle]) -> int:
    """Enrols the same people (same user ids) in `new_cycle`, carrying over the finalized salary and any promoted band from `prev_cycle`. Returns how many."""
    prev_appraisals = {}
    prev_enrollments = {}
    if prev_cycle:
        prev_appraisals = {a.cosmonaut_id: a for a in store.get_cycle_appraisals(prev_cycle.id)}
        prev_enrollments = {e.user_id: e for e in store.get_cycle_enrollments(prev_cycle.id)}

    try:                                                    # promotions the Guardian decided while the previous cycle was running come into force now
        from starapp.band_progress import apply_pending_moves
        apply_pending_moves(store)
    except Exception as exc:
        print(f"[Cycles] applying waiting promotions failed: {exc!r}")
    now_iso = current_iso_timestamp()
    enrolled_count = 0
    for u in store.get_all_users():
        if not is_active(store, u.id):
            continue
        prev_enr = prev_enrollments.get(u.id)
        prev_app = prev_appraisals.get(u.id)

        eff_band = getattr(u, "band", "B1") or "B1"
        eff_salary = prev_enr.base_salary if prev_enr else 0.0
        if prev_app:
            if prev_app.new_salary > 0:
                eff_salary = prev_app.new_salary
            elif prev_app.base_salary > 0:
                eff_salary = prev_app.base_salary
            # the appraisal's `recommended_promotion_band` (composite >= 85) is advice only: bands change ONLY through the Guardian's Promote (band_progress.promote_cosmonaut)

        enr = CycleEnrollment(
            id=f"enr_{new_cycle.id}_{u.id}",
            cycle_id=new_cycle.id,
            user_id=u.id,
            cycle_role=getattr(u, "role", "cosmonaut") or "cosmonaut",
            band_code=eff_band,
            track_code=getattr(prev_enr, "track_code", "") or "SD",
            base_salary=eff_salary,
            reporting_manager_id=getattr(u, "reporting_manager_id", "") or "",
            status="active",
            enrolled_at=now_iso,
        )
        store.save_cycle_enrollment(enr)
        enrolled_count += 1
    return enrolled_count


UPCOMING = "upcoming"           # saved but not started: invisible to cosmonauts, no data, no enrolment until the Guardian starts it
RATING_WINDOW_DAYS = 7          # the self / reporting-manager rating window: 7 days, picked by the Guardian, always inside the cycle


def _valid_iso(value: str) -> bool:
    try:
        datetime.date.fromisoformat(value)
        return True
    except Exception:
        return False


def _nice(iso: str) -> str:
    try:
        d = datetime.date.fromisoformat(iso[:10])
        return f"{d.day} {d.strftime('%b %Y')}"
    except Exception:
        return iso


def rating_window_end(rating_start: str) -> str:
    """Last day of the 7-day window that starts on `rating_start` (the first day counts: start + 6 days). '' when the start is not a date."""
    rs = (rating_start or "").strip()[:10]
    if not _valid_iso(rs):
        return ""
    return (datetime.date.fromisoformat(rs) + datetime.timedelta(days=RATING_WINDOW_DAYS - 1)).isoformat()


def rating_window_state(cyc: Any, today_iso: str) -> str:
    """Where the cycle's rating window stands today (IST date): 'none' (no window set), 'before', 'open' (today is one of its 7 days) or 'after'."""
    rs = (getattr(cyc, "rating_start", "") or "")[:10]
    re_ = (getattr(cyc, "rating_end", "") or "")[:10]
    if not (rs and re_):
        return "none"
    if today_iso < rs:
        return "before"
    if today_iso > re_:
        return "after"
    return "open"


def check_rating_window(start_date: str, end_date: str, rating_start: str) -> Tuple[bool, str, str]:
    """The rating window must be chosen and lie completely inside the cycle (start_date .. end_date, both ISO). Returns (ok, message, rating_end)."""
    rs = (rating_start or "").strip()[:10]
    if not _valid_iso(rs):
        return False, "Choose the first day of the 7-day rating window.", ""
    last_first_day = (datetime.date.fromisoformat(end_date[:10]) - datetime.timedelta(days=RATING_WINDOW_DAYS - 1)).isoformat()
    if last_first_day < start_date[:10]:
        return False, f"A cycle needs at least {RATING_WINDOW_DAYS} days to hold the {RATING_WINDOW_DAYS}-day rating window.", ""
    re_ = rating_window_end(rs)
    if rs < start_date[:10] or re_ > end_date[:10]:
        return False, (f"The {RATING_WINDOW_DAYS}-day rating window must lie inside the cycle: choose a first day between "
                       f"{_nice(start_date)} and {_nice(last_first_day)}."), ""
    return True, "", re_


def schedule_cycle(store: Any, name: str, code: str, start_date: str, end_date: str, created_by: str = "guardian_1", rating_start: str = "") -> Tuple[bool, str, Optional[PerformanceCycle]]:
    """Saves a new cycle WITHOUT starting it (status `upcoming`): a name, an id (code), a start / end date and the first day of the 7-day rating window
    (always inside the cycle). The Guardian starts it later with `activate_cycle`; nothing is enrolled and no other cycle changes until then."""
    name = " ".join((name or "").split())[:80]
    code = " ".join((code or "").split())[:24]
    start_clean = (start_date or "").strip()[:10]
    end_clean = (end_date or "").strip()[:10]
    if not name:
        return False, "Give the cycle a name.", None
    if not code:
        return False, "Give the cycle an id (for example C2-2027).", None
    if not (_valid_iso(start_clean) and _valid_iso(end_clean)):
        return False, "Choose both the start date and the end date.", None
    if end_clean <= start_clean:
        return False, "The end date must be after the start date.", None
    ok_w, msg_w, rating_end = check_rating_window(start_clean, end_clean, rating_start)
    if not ok_w:
        return False, msg_w, None
    existing = store.get_all_cycles()
    if any((c.code or "").strip().lower() == code.lower() for c in existing):
        return False, f"A cycle with the id '{code}' already exists. Use a different id.", None
    if any((c.name or "").strip().lower() == name.lower() for c in existing):
        return False, f"A cycle named '{name}' already exists. Use a different name.", None
    latest = max(existing, key=lambda c: (getattr(c, "start_date", ""), getattr(c, "created_at", ""))) if existing else None
    cyc = PerformanceCycle(
        id=f"cycle_{len(existing) + 1}_{int(datetime.datetime.now().timestamp())}",
        code=code, name=name, start_date=start_clean, end_date=end_clean, status=UPCOMING,
        created_by=created_by, created_at=current_iso_timestamp(), closed_at="", cloned_from_cycle_id="",
        hike_policy=(latest.hike_policy if latest and getattr(latest, "hike_policy", None) else dict(DEFAULT_HIKE_POLICY)), notes="",
        rating_start=rating_start.strip()[:10], rating_end=rating_end,
    )
    store.save_cycle(cyc)
    store.add_activity(event_type="cycle_scheduled", actor_id=created_by, actor_name="Guardian", cosmonaut_id="", badge_id="",
                       summary=f"Saved cycle '{cyc.name}' ({cyc.start_date} -> {cyc.end_date}), rating window {cyc.rating_start} -> {cyc.rating_end}; not started yet.", cycle_id=cyc.id)
    return True, f"Cycle '{cyc.name}' saved. Start it from the cycles page whenever you are ready.", cyc


def schedule_cycle_year(store: Any, year_label: str, halves: List[Dict[str, str]], created_by: str = "guardian_1") -> Tuple[bool, str, List[PerformanceCycle]]:
    """Saves a whole PERFORMANCE YEAR (e.g. '2026 - 2027') as its two half cycles, H1 (Apr-Sep) and H2 (Oct-Mar), both `upcoming`. `halves` = [H1, H2], each
    {start_date, end_date, rating_start}; blank dates default to the year's. Everything is checked BEFORE anything is saved, so a mistake in H2 never leaves H1 behind.
    The halves are named '2026 - 2027 \u00b7 H1' / '2026 - 2027 \u00b7 H2' (ids FY2026-2027-H1 / -H2) and each can be started from the cycles page."""
    from starapp.band_criteria import cycle_slot, cycle_year_label, year_cycle_dates
    defaults = year_cycle_dates(year_label)
    if not defaults:
        return False, "Choose the performance year as two years in a row, for example 2026 - 2027.", []
    label = cycle_year_label(defaults[0][0])
    if len(halves) != 2:
        return False, "A performance year has two cycles, H1 and H2.", []
    existing = store.get_all_cycles()
    plan = []
    for n, (half, (d_start, d_end)) in enumerate(zip(halves, defaults), 1):
        start, end = str(half.get("start_date") or d_start)[:10], str(half.get("end_date") or d_end)[:10]
        name, code = f"{label} \u00b7 H{n}", f"FY{label.replace(' ', '')}-H{n}"
        if not (_valid_iso(start) and _valid_iso(end)) or end <= start:
            return False, f"H{n}: choose a start date and an end date after it.", []
        if cycle_slot(start) != n or cycle_year_label(start) != label:
            return False, f"H{n} of {label} must start in {'Apr-Sep' if n == 1 else 'Oct-Mar'} of that year.", []
        rating = str(half.get("rating_start") or "") or (datetime.date.fromisoformat(end) - datetime.timedelta(days=RATING_WINDOW_DAYS - 1)).isoformat()    # blank = the last 7 days
        ok_w, msg_w, _re = check_rating_window(start, end, rating)
        if not ok_w:
            return False, f"H{n}: {msg_w}", []
        if any((c.code or "").strip().lower() == code.lower() or (c.name or "").strip().lower() == name.lower() for c in existing):
            return False, f"The performance year {label} already has its {'H1' if n == 1 else 'H2'} cycle.", []
        plan.append((name, code, start, end, rating))
    if plan[0][3] >= plan[1][2]:
        return False, "H1 must end before H2 starts.", []
    saved: List[PerformanceCycle] = []
    for name, code, start, end, rating in plan:
        ok, msg, cyc = schedule_cycle(store, name, code, start, end, created_by=created_by, rating_start=rating)
        if not ok or cyc is None:
            return False, msg, saved
        saved.append(cyc)
    return True, f"Performance year {label} saved with its two cycles, H1 and H2. Start each one from the cycles page when it is time.", saved


def update_cycle_dates(store: Any, cycle_id: str, end_date: str, rating_start: str, start_date: str = "", actor_id: str = "guardian_1",
                       today_iso: str = "") -> Tuple[bool, str, Optional[PerformanceCycle]]:
    """Guardian edit of a cycle that is not closed: move the 7-day rating window and / or change (extend) the end date. The window always stays inside the cycle.
    The start date can change only while the cycle has not started. A closed cycle is final and cannot be edited. Everybody enrolled is told when something changed."""
    cyc = store.get_cycle(cycle_id)
    if not cyc:
        return False, "Cycle not found.", None
    if cyc.status == "closed":
        return False, f"Cycle '{cyc.name}' has ended. A closed cycle is final and cannot be edited.", None
    today_iso = today_iso or today_ist_iso()
    new_start = (start_date or "").strip()[:10] or cyc.start_date[:10]
    new_end = (end_date or "").strip()[:10] or cyc.end_date[:10]
    new_rs = (rating_start or "").strip()[:10] or (cyc.rating_start or "")
    if not (_valid_iso(new_start) and _valid_iso(new_end)):
        return False, "Choose a valid start and end date.", None
    if new_start != cyc.start_date[:10] and cyc.status != UPCOMING:
        return False, "The start date of a cycle that has started cannot change.", None
    if new_end <= new_start:
        return False, "The end date must be after the start date.", None
    end_changed = new_end != cyc.end_date[:10]
    if end_changed and cyc.status != UPCOMING and new_end < today_iso:
        return False, f"The end date cannot be before today ({_nice(today_iso)}).", None
    ok_w, msg_w, new_re = check_rating_window(new_start, new_end, new_rs)
    if not ok_w:
        return False, msg_w, None
    window_changed = (new_rs, new_re) != (cyc.rating_start or "", cyc.rating_end or "")
    if window_changed and new_re < today_iso and cyc.status != UPCOMING:
        return False, "The rating window cannot be moved completely into the past.", None
    if not (end_changed or window_changed or new_start != cyc.start_date[:10]):
        return True, "Nothing to change.", cyc
    cyc.start_date, cyc.end_date, cyc.rating_start, cyc.rating_end = new_start, new_end, new_rs, new_re
    store.save_cycle(cyc)
    store.add_activity(event_type="cycle_updated", actor_id=actor_id, actor_name="Guardian", cosmonaut_id="", badge_id="",
                       summary=f"Updated cycle '{cyc.name}': {cyc.start_date} -> {cyc.end_date}, rating window {cyc.rating_start} -> {cyc.rating_end}.", cycle_id=cyc.id)
    if cyc.status in ("active", "evaluating"):
        for enr in store.get_cycle_enrollments(cyc.id):
            store.add_notification(
                recipient_id=enr.user_id, title=f"Cycle dates updated: {cyc.name}",
                message=f"The cycle now runs until {_nice(cyc.end_date)}. The rating window is {_nice(cyc.rating_start)} - {_nice(cyc.rating_end)}.",
                link_section="c_goals", event_type="cycle_updated", related_badge_id="", cycle_id=cyc.id)
    return True, f"'{cyc.name}' updated: ends {_nice(cyc.end_date)}, rating window {_nice(cyc.rating_start)} - {_nice(cyc.rating_end)}.", cyc


def close_overdue_cycles(store: Any, today_iso: str, actor_id: str = "guardian_1") -> List[PerformanceCycle]:
    """A cycle closes by itself the day after its end date (everywhere at once): the same finalisation as the Guardian's *Save cycle* (appraisals saved,
    people notified). Returns the cycles closed now. Idempotent: a closed cycle is never touched again."""
    closed: List[PerformanceCycle] = []
    for c in list(store.get_all_cycles()):
        end = (getattr(c, "end_date", "") or "")[:10]
        if getattr(c, "status", "") in ("active", "evaluating") and end and end < today_iso:
            ok, _msg = finalize_and_close_cycle(c.id, store, actor_id=actor_id, auto=True)
            if ok:
                closed.append(c)
    return closed


def cycles_still_running(store: Any, target_id: str, today_iso: str) -> List[PerformanceCycle]:
    """Open (active / evaluating) cycles other than `target_id` whose end date has not passed yet: starting the target now would cut them short."""
    return [c for c in store.get_all_cycles()
            if c.id != target_id and getattr(c, "status", "") in ("active", "evaluating") and (getattr(c, "end_date", "") or "")[:10] >= today_iso]


def create_new_six_month_cycle(
    store: Any,
    name: str,
    start_date: str,
    end_date: str = "",
    code: str = "",
    created_by: str = "guardian_1",
    clone_badges_from_cycle_id: str = "",
    auto_close_previous: bool = False,
    notes: str = "",
    hike_policy: Optional[Dict[str, Any]] = None,
    set_as_active: bool = True
) -> Tuple[bool, str, Optional[PerformanceCycle]]:
    """
    Creates a new 6-month cycle, enrolls the same cohort users (carrying over finalized
    new salaries & promoted bands if available), and keeps cycle data completely isolated.
    When `set_as_active=True`, it becomes the single active cycle for all Cosmonauts & Reviewers.
    """
    name = (name or "").strip()
    if not name:
        return False, "Please provide a cycle name (e.g., 'Cycle 2 (Jan–Jun 2027)').", None

    start_clean = (start_date or "").strip()[:10]
    if not start_clean:
        start_clean = datetime.date.today().isoformat()
    end_clean = (end_date or "").strip()[:10] or add_six_months_iso(start_clean, 6)
    if end_clean <= start_clean:
        return False, "Cycle End Date must be after Start Date.", None

    existing_cycles = store.get_all_cycles()
    open_cycles = [c for c in existing_cycles if c.status in ("active", "evaluating")]
    prev_cycle = open_cycles[0] if open_cycles else (existing_cycles[0] if existing_cycles else None)

    if set_as_active and open_cycles:
        if auto_close_previous:
            for oc in open_cycles:
                ok_close, err_close = finalize_and_close_cycle(oc.id, store, actor_id=created_by)
                if not ok_close:
                    return False, err_close, None
        else:
            return False, f"Active cycle '{open_cycles[0].name}' must be finalized/closed before creating a new cycle.", None

    idx_num = len(existing_cycles) + 1
    slug_base = f"cycle_{idx_num}_{int(datetime.datetime.now().timestamp())}"
    cycle_code = (code or "").strip() or f"C{idx_num}-{start_clean[:4]}"

    new_status = "active" if set_as_active else "closed"
    new_cycle = PerformanceCycle(
        id=slug_base,
        code=cycle_code,
        name=name,
        start_date=start_clean,
        end_date=end_clean,
        status=new_status,
        created_by=created_by,
        created_at=current_iso_timestamp(),
        closed_at="" if set_as_active else current_iso_timestamp(),
        cloned_from_cycle_id=clone_badges_from_cycle_id or "",
        hike_policy=hike_policy or (prev_cycle.hike_policy if prev_cycle else dict(DEFAULT_HIKE_POLICY)),
        notes=notes or ""
    )
    store.save_cycle(new_cycle)

    enrolled_count = _enroll_members(store, new_cycle, prev_cycle)

    # Optional: clone badge definitions cleanly as unpublished draft badges if requested
    cloned_count = 0
    if clone_badges_from_cycle_id:
        src_badges = store.get_all_badges(cycle_id=clone_badges_from_cycle_id)
        for src_b in src_badges:
            cloned_b = Badge(
                id=f"{new_cycle.id}__{src_b.id}",
                code=src_b.code,
                title=src_b.title,
                category=src_b.category,
                description=src_b.description,
                learning_outcomes=list(src_b.learning_outcomes),
                learning_topics=list(src_b.learning_topics),
                prerequisites=[],
                project_requirements=src_b.project_requirements,
                is_published=False,
                is_allocated=False,
                target_band=src_b.target_band,
                power=src_b.power,
                capability=src_b.capability,
                skill=src_b.skill,
                prompt_json=src_b.prompt_json,
                workflow_status="ready_for_review",
                creator_id=created_by,
                assigned_reviewer_id="",
                assigned_cosmonaut_ids=[],
                default_timeline={},
                passing_percentage=src_b.passing_percentage,
                cycle_id=new_cycle.id,
            )
            store.save_badge(cloned_b)
            cloned_count += 1

    store.add_activity(
        event_type="cycle_created",
        actor_id=created_by,
        actor_name="Guardian",
        cosmonaut_id="",
        badge_id="",
        summary=f"Launched new 6-month cycle '{new_cycle.name}' ({new_cycle.start_date} → {new_cycle.end_date}) with {enrolled_count} members.",
        details=f"Cloned badges: {cloned_count}" if cloned_count else "Fresh curriculum slate.",
        cycle_id=new_cycle.id
    )
    msg = f"6-Month Cycle '{new_cycle.name}' launched ({new_cycle.start_date} → {new_cycle.end_date}) with {enrolled_count} enrolled members"
    if cloned_count:
        msg += f" and {cloned_count} cloned badge drafts"
    return True, msg + ".", new_cycle


# ------------------------------------------------------------------------------------------------------------------------------
# Star metrics: a cycle is worth 100 stars, split between Learning / Earning / Contribution by the person's band (table `kra_weightages`)
# ------------------------------------------------------------------------------------------------------------------------------
STARS_PER_BADGE = 10


def _star_metric(actual: Optional[int], target: int) -> Dict[str, Any]:
    """One KRA: stars earned, stars needed (= the band's percentage of 100) and where that puts the person on the red -> green bar (capped at 100)."""
    if not target:
        return {"actual": actual, "target": 0, "pct": None, "over": False}
    if actual is None:
        return {"actual": None, "target": target, "pct": None, "over": False}
    return {"actual": actual, "target": target, "pct": min(100, int(round(actual * 100 / target))), "over": actual > target}


def compute_star_metrics(cycle_id: str, rows: List[Dict[str, Any]], store: Any) -> Dict[str, Dict[str, Any]]:
    """{user_id: {band, learning, earning, contribution, extra}} for the candidate rows of one cycle.
    Learning = badges earned x 10 points; Earning = 0 for now (nothing is built for it yet); Contribution = the points of the cycle's accepted Contribution goals
    (each pays its catalog points) against the band's target.
    Extra = the points from the review ledger (badge reviews and project reviews, valued in Choose Cycle > Metrics): no target, a bonus."""
    weights = store.get_kra_weightages(cycle_id)
    ids = [r["user_id"] for r in rows]
    goal_points = store.goal_points_by_user(cycle_id, ids if len(ids) < 50 else None)
    extras = store.extra_stars_by_user(cycle_id, ids if len(ids) < 50 else None)
    rates = store.get_extra_points(cycle_id)
    out: Dict[str, Dict[str, Any]] = {}
    from starapp import earning_index as _ei
    _cyc = store.get_cycle(cycle_id)
    _use_ei = _cyc is not None and _ei.uses_indexes(store.db.conn, _cyc)
    _today = None
    if _use_ei:
        from starapp.clock import today_ist_iso
        _today = today_ist_iso()
    for r in rows:
        uid = r["user_id"]
        w = weights.get(r.get("band_code", ""), {"learning": 0, "earning": 0, "contribution": 0})
        earn = 0
        if _use_ei:                                                   # Earning stars = the points of the band's RI / QI / PI indexes (out of the band's Earning share)
            earn = int(round(_ei.earning_breakdown(store.db.conn, r.get("band_code", ""), cycle_id, uid, _cyc.start_date, _cyc.end_date, _today)["pts"]))
        out[uid] = {"band": r.get("band_code", ""),
                    "learning": _star_metric(int(r.get("badges_earned", 0) or 0) * STARS_PER_BADGE, w["learning"]),
                    "earning": _star_metric(earn, w["earning"]),
                    "contribution": _star_metric(int(goal_points.get(uid, {}).get("contribution", 0)), w["contribution"]),
                    "extra": extras.get(uid, {"stars": 0, "badge_reviews": 0, "project_reviews": 0}),
                    "rates": rates}
    return out
