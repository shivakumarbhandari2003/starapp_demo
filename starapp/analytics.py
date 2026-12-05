"""
STARAPP ANALYTICS ENGINE & DATA ADAPTER
Computes standardized metrics, cohort aggregations, and diagnostic telemetry.
Guarantees strict data isolation between the actual Cosmonaut and demonstration profiles.
"""

import datetime
from typing import List, Dict, Any, Optional
from starapp.assessment import RUBRIC_CRITERIA, calculate_cosmonaut_score_summary
from starapp.models import User, Badge, ProjectSubmission, AssessmentMarksheet
from starapp.dashboard_demo import get_dashboard_demo_cosmonauts, get_demo_cosmonaut_by_id

def _parse_date(value: Any) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _derive_activity(
    submissions: List[ProjectSubmission],
    assessments: List[AssessmentMarksheet],
    timelines: List[Any],
    today: datetime.date,
) -> Dict[str, Any]:
    """Last-active date and next deadline computed from the cadet's REAL records (no fixed dates)."""
    stamps = [str(s.submitted_at)[:10] for s in submissions if getattr(s, "submitted_at", "")]
    stamps += [str(a.reviewed_at)[:10] for a in assessments if getattr(a, "reviewed_at", "")]
    last_dates = [d for d in (_parse_date(x) for x in stamps) if d]
    last_active = max(last_dates) if last_dates else None
    deadlines = sorted(
        d for d in (
            _parse_date(getattr(t, "submission_deadline", ""))
            for t in timelines if getattr(t, "status", "") not in ("completed",)
        ) if d
    )
    upcoming = next((d for d in deadlines if d >= today), deadlines[-1] if deadlines else None)
    return {
        "last_active": last_active.isoformat() if last_active else "N/A",
        "days_inactive": max(0, (today - last_active).days) if last_active else None,
        "upcoming_deadline": upcoming.isoformat() if upcoming else "N/A",
    }


def build_cosmonaut_analytics_record(
    actual_cosmo: User,
    assigned_badges: List[Badge],
    assessments: List[AssessmentMarksheet],
    submissions: List[ProjectSubmission],
    extensions: Optional[List[Any]] = None,
    timelines: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """
    Constructs a standardized analytics profile for a Cosmonaut
    strictly from their actual SQLite application records.
    """
    raw_approved = [a for a in assessments if a.decision == "approve"]
    # Deduplicate approved assessments per badge (Guardian final overrides Reviewer preliminary on same badge)
    approved_by_badge = {}
    for a in sorted(
        raw_approved,
        key=lambda x: (
            getattr(x, "attempt_number", 1),
            1 if getattr(x, "assessor_role", "") == "guardian" else 0,
            getattr(x, "reviewed_at", ""),
        ),
    ):
        approved_by_badge[a.badge_id] = a
    approved_asms = list(approved_by_badge.values())
    total_assigned = len(assigned_badges)
    completed_count = len(approved_asms)
    
    # Active badge determination
    completed_badge_ids = {a.badge_id for a in approved_asms}
    active_badges = [b for b in assigned_badges if b.id not in completed_badge_ids]
    active_b = active_badges[0] if active_badges else None

    # First attempt calculation
    # Eligible badges: any badge with at least one submission
    attempted_badge_ids = {s.badge_id for s in submissions}
    first_attempt_passes = sum(1 for a in approved_asms if a.attempt_number == 1)
    eligible_count = max(1, len(attempted_badge_ids))
    first_attempt_pct = round((first_attempt_passes / eligible_count) * 100.0, 1)

    # Resubmissions
    resub_count = sum(1 for s in submissions if s.attempt_number > 1)

    # Approved average marks
    if approved_asms:
        avg_marks = round(sum(a.total_marks for a in approved_asms) / len(approved_asms), 2)
        avg_pct = round((avg_marks / 50.0) * 100.0, 1)
    else:
        avg_marks = 0.0
        avg_pct = 0.0

    # Risk evaluation based on actual state
    pending_subs = [s for s in submissions if s.status == "pending"]
    pending_exts = [e for e in (extensions or []) if getattr(e, "status", "") == "pending"]

    if pending_exts:
        risk_status = "Needs Attention"
        risk_reason = "Milestone deadline extension request submitted and awaiting Guardian evaluation."
    elif pending_subs:
        risk_status = "On Track"
        risk_reason = f"Deliverable for {active_b.code if active_b else 'milestone'} submitted; currently under Guardian assessment."
    elif resub_count > 0 and not approved_asms:
        risk_status = "At Risk"
        risk_reason = "Resubmission requested on initial milestone deliverable requiring revision."
    else:
        risk_status = "On Track"
        risk_reason = f"{len(approved_asms)} milestone{'s' if len(approved_asms) != 1 else ''} certified ({avg_pct:.1f}% Average Assessment Score). Pacing on schedule."

    # Format assessment details strictly from actual approved assessments
    badge_map = {b.id: b for b in assigned_badges}
    asm_list = []
    approved_badge_ids = {a.badge_id for a in approved_asms}
    for a in approved_asms:
        badge_obj = badge_map.get(a.badge_id)
        b_title = badge_obj.title if badge_obj else a.badge_id
        asm_list.append({
            "id": a.id,
            "badge_id": a.badge_id,
            "badge_code": getattr(badge_obj, "code", a.badge_id.replace("badge_", "").upper()),
            "badge_title": b_title,
            "attempt_number": a.attempt_number,
            "decision": a.decision,
            "reviewed_at": a.reviewed_at[:10],
            "business_understanding": a.business_understanding,
            "architecture_report": a.architecture_report,
            "technical_knowledge": a.technical_knowledge,
            "presentation": a.presentation,
            "qa": a.qa,
            "total_marks": a.total_marks,
            "percentage": a.percentage
        })

    # Standing tier (Academic Performance Category)
    if not approved_asms:
        tier = "Enrolled"
        skills = []
        certifications = []
        strengths = []
        improvements = []
        risk_reason = "Enrolled in cohort curriculum. Awaiting initial deliverable submission."
        mentoring_plan = "Enrolled in active learning cohort. Awaiting submission of initial milestone deliverable."
    else:
        if avg_marks >= 45.0:
            tier = "Excellent Performance"
        elif avg_marks >= 40.0:
            tier = "Strong Performance"
        elif avg_marks >= 35.0:
            tier = "Developing Performance"
        else:
            tier = "Needs Support"

        # Verified Skills & Competencies (Derived from actual cleared milestone rubrics)
        skills = [
            {"name": a.get("badge_title", "Engineering"), "category": "Milestone Proficiency", "proficiency": "Mastered", "level_color": "#10B981", "pct": int(a.get("percentage", 100)), "rating": round(a.get("total_marks", 50.0) / 5.0, 1), "badge": a.get("badge_code", "")}
            for a in asm_list
        ]

        # Official Certifications (Verified Credentials from actual approved assessments)
        certifications = [
            {
                "code": a.get("badge_code", ""),
                "title": a.get("badge_title", ""),
                "credential_id": f"STAR-CERT-2026-{a.get('badge_code', '')}",
                "issued_at": a.get("reviewed_at", ""),
                "score": f"{a.get('total_marks', 0.0)} / 50.0 ({a.get('percentage', 0.0)}%)",
                "honors": "Honors with Distinction" if a.get("total_marks", 0.0) >= 45 else "Certified with Merit"
            }
            for a in asm_list
        ]

        strengths = [
            f"Demonstrated verified engineering proficiency in {a.get('badge_title', '')}."
            for a in asm_list
        ]

        improvements = [
            "Continue applying advanced architecture patterns to subsequent milestones."
        ]
        mentoring_plan = f"Guide cadet through {active_b.code if active_b else 'subsequent'} curriculum milestones."

    if pending_subs:
        last_activity_summary = f"Submitted deliverable package for {active_b.code if active_b else 'milestone'}"
    elif approved_asms:
        _last_badge = badge_map.get(approved_asms[-1].badge_id)
        last_activity_summary = f"Completed {getattr(_last_badge, 'code', '') or getattr(_last_badge, 'title', '') or 'a milestone'} evaluation"
    else:
        last_activity_summary = "Enrolled in cohort curriculum"

    if timelines is None:
        from starapp.storage import store as _store
        timelines = _store.get_timelines_for_cosmonaut(actual_cosmo.id)
    activity = _derive_activity(submissions, assessments, timelines, datetime.date.today())

    from starapp.storage import store as _profile_store
    _profile = _profile_store.profiles.get(actual_cosmo.id)

    return {
        "id": actual_cosmo.id,
        "name": actual_cosmo.name,
        "email": actual_cosmo.email,
        "avatar": actual_cosmo.avatar,
        "band": getattr(actual_cosmo, "band", "") or "",
        "track": getattr(actual_cosmo, "learning_track", "") or "",
        "batch": getattr(_profile, "batch_name", "") or "",
        "is_demo": False,
        "completed_count": completed_count,
        "total_assigned": total_assigned,
        "active_badge_id": active_b.id if active_b else "None",
        "active_badge_code": active_b.code if active_b else "N/A",
        "active_badge_title": active_b.title if active_b else "All Completed",
        "upcoming_deadline": activity["upcoming_deadline"],
        "deadline_status": "Attempt in Review" if pending_subs else "On Schedule",
        "last_active": activity["last_active"],
        "days_inactive": activity["days_inactive"],
        "last_activity_summary": last_activity_summary,
        "risk_status": risk_status,
        "risk_reason": risk_reason,
        "assessments": asm_list,
        "skills": skills,
        "certifications": certifications,
        "strengths": strengths,
        "improvements": improvements,
        "mentoring_plan": mentoring_plan,
        "submissions_count": len(submissions),
        "first_attempt_passes": first_attempt_passes,
        "first_attempt_eligible": eligible_count,
        "resubmission_count": resub_count,
        "average_marks": avg_marks,
        "average_percentage": avg_pct,
        "standing_tier": tier
    }

build_astraea_analytics_record = build_cosmonaut_analytics_record

def get_guardian_cohort_profiles(
    actual_cosmo: User,
    assigned_badges: List[Badge],
    assessments: List[AssessmentMarksheet],
    submissions: List[ProjectSubmission],
    extensions: Optional[List[Any]] = None
) -> List[Dict[str, Any]]:
    """
    Returns cohort profiles computed directly from SQLite users.
    """
    from starapp.storage import store
    primary = build_cosmonaut_analytics_record(
        actual_cosmo, assigned_badges, assessments, submissions, extensions,
        timelines=store.get_timelines_for_cosmonaut(actual_cosmo.id),
    )

    # The records of everybody else are identical for every viewer, so they are built once per data
    # change (learning scope) and shared, instead of once per page view per user.
    def build_all():
        records: Dict[str, Dict[str, Any]] = {}
        for c in store.get_all_cosmonauts():
            records[c.id] = build_cosmonaut_analytics_record(
                c,
                store.get_badges_for_cosmonaut(c.id),
                store.get_assessments_for_cosmonaut(c.id),
                store.get_submissions_for_cosmonaut(c.id),
                store.get_extensions_for_cosmonaut(c.id),
                timelines=store.get_timelines_for_cosmonaut(c.id),
            )
        return records

    everyone = store._memoized(
        f"cohort_profiles:{store.get_effective_read_cycle_id()}:{datetime.date.today().isoformat()}",
        build_all, scope="learning",
    )
    cohort = [primary]
    cohort.extend(rec for cid, rec in everyone.items() if cid != actual_cosmo.id)
    return cohort

_COHORT_ANALYTICS_CACHE: Dict[str, Any] = {}

def get_kpi_popover(metric_key: str, data: Dict[str, Any], scope: str = "cohort") -> Dict[str, str]:
    """
    Returns rich metadata for interactive hover popovers and tooltips.
    Includes Formula, Numerator/Denominator, Scope, Included/Excluded rules.
    """
    if scope == "cohort":
        popovers = {
            "enrolled_cadets": {
                "title": "Total Cohort Cosmonauts",
                "formula": "Count(Active Enrolled Cadets in Batch)",
                "numerator": f"{data.get('total_profiles', 0):,} Registered Profiles",
                "denominator": f"{data.get('cycle_name', 'Current Cycle')} Enrollment",
                "value": f"{data.get('total_profiles', 0):,} Cadets",
                "scope": f"Cohort Aggregate ({data.get('total_profiles', 0):,} Profiles)",
                "included": f"All active enrolled engineering cadets in {data.get('cycle_name', 'the current cycle')}",
                "excluded": "Graduated alumni, external auditors, or unassigned accounts",
                "insight": "Active training cohort size representing the total instructional footprint of the Academy."
            },
            "completion_rate": {
                "title": "Badge Completion Rate",
                "formula": "(Total Completed Badges / Total Assigned Badges) × 100",
                "numerator": f"{data.get('total_completed_badges', 0):,} Completed Badges across cohort",
                "denominator": f"{data.get('total_assigned_badges', 0):,} Total Assigned Badges ({data.get('total_profiles', 0):,} Cadets)",
                "value": f"{data.get('overall_completion_pct', 0.0):.1f}%",
                "scope": "Cohort Aggregate",
                "included": "All officially certified milestone pass marksheets",
                "excluded": "Active in-progress deliverables, drafts, and resubmissions",
                "insight": "Measures total curriculum completion across every badge assigned to the cohort in this cycle."
            },
            "weekly_velocity": {
                "title": "Weekly Completion Velocity",
                "formula": "Total Certified Badges / Active Curriculum Elapsed Weeks",
                "numerator": f"{data.get('total_completed_badges', 0):,} Certified Badges",
                "denominator": f"{data.get('weeks_elapsed', 1)} Active Curriculum Weeks",
                "value": f"{data.get('weekly_velocity', 0.0):.1f} badges / week",
                "scope": "Cohort Velocity",
                "included": "All final approved assessment submissions to date",
                "excluded": "Pending queue submissions and non-assessed milestones",
                "insight": "Average certifications per week since the cycle started (live figure, no baseline assumed)."
            },
            "average_score": {
                "title": "Average Assessment Score",
                "formula": "Sum(Approved Marksheet Scores) / Count(Approved Evaluations)",
                "numerator": f"{data.get('total_marks_sum', 0.0):.1f} Total Rubric Marks Awarded",
                "denominator": f"{data.get('eval_count', 0):,} Officially Evaluated Marksheets",
                "value": f"{data.get('average_score', 0.0):.1f} / 50.0 ({data.get('average_pct', 0.0):.1f}%)",
                "scope": "Cohort Aggregate",
                "included": "All final approved evaluations graded by Guardian (Rubric-50)",
                "excluded": "Pending deliverables awaiting review and rejected initial attempts",
                "insight": "Batch performance index reflects enterprise production readiness across distributed architecture rubrics."
            },
            "first_attempt": {
                "title": "First-Attempt Success Rate",
                "formula": "(Milestones Cleared on Attempt #1 / Attempted Milestones) × 100",
                "numerator": f"{data.get('total_passes', 0):,} First-Attempt Passes",
                "denominator": f"{data.get('total_eligible', 0):,} Total First Attempts Graded",
                "value": f"{data.get('first_attempt_rate', 0.0):.1f}%",
                "scope": "Cohort Aggregate",
                "included": "Initial submissions meeting the badge passing threshold (default 75% = 37.5/50) on Attempt #1",
                "excluded": "Attempt #2 and subsequent revision submissions",
                "insight": "High first-attempt success indicates high initial deliverable quality and clear prerequisite instructions."
            },
            "cadets_attention": {
                "title": "Cadets Requiring Attention",
                "formula": "Count(Cadets where Risk Status ∈ {'At Risk', 'Needs Attention', 'Monitor'})",
                "numerator": f"{data.get('requiring_attention', 0):,} Cadets Flagged",
                "denominator": f"{data.get('total_profiles', 0):,} Enrolled Cadets ({round(data.get('requiring_attention', 0) / max(1, data.get('total_profiles', 1)) * 100, 1)}% Cohort Risk Surface)",
                "value": f"{data.get('requiring_attention', 0):,} Cadets",
                "scope": "Intervention Queue",
                "included": (", ".join(data.get("flagged_names", [])) + (f" and {data.get('flagged_total', 0) - len(data.get('flagged_names', [])):,} more" if data.get("flagged_total", 0) > len(data.get("flagged_names", [])) else "")) or "No cadets are currently flagged",
                "excluded": f"{data.get('on_track_count', 0):,} Cadets with risk status 'On Track' in good standing",
                "insight": "Actionable intervention list enabling proactive Guardian mentoring before milestone deadlines lapse."
            },
            "pending_evals": {
                "title": "Pending Submissions Queue",
                "formula": "Count(Submitted Deliverables with Status = 'pending')",
                "numerator": f"{data.get('pending_evals', 0)} Deliverables Awaiting Review",
                "denominator": "Active Application Submission Queue",
                "value": f"{data.get('pending_evals', 0)} Pending",
                "scope": "Guardian Production Queue",
                "included": "Deliverable packages currently awaiting evaluation",
                "excluded": "Completed evaluations and certified milestones",
                "insight": "Clicking 'Evaluate Pending Deliverable' opens the live 50-mark rubric assessment viewport."
            }
        }
        return popovers.get(metric_key, {})
    else:
        # Individual Scope (e.g. Aarav Sharma or Selected Cadet)
        popovers = {
            "individual_badges": {
                "title": "Certified Roadmap Milestones",
                "formula": "Certified Badges / Total Assigned Curriculum Badges",
                "numerator": f"{data.get('completed_count', 0)} Approved Milestones",
                "denominator": f"{data.get('total_assigned', 0)} Assigned Milestones",
                "value": f"{data.get('completed_count', 0)} / {max(0, data.get('total_assigned', 0))} ({round((data.get('completed_count', 0)/max(1, data.get('total_assigned', 1)))*100, 1)}%)",
                "scope": f"Individual: {data.get('name', 'Cadet')}",
                "included": f"Officially verified badges: {', '.join([a.get('badge_code', '') for a in data.get('assessments', []) if a.get('decision') == 'approve']) or 'None'}",
                "excluded": "Milestones in development or pending review",
                "insight": f"Cadet has completed {round((data.get('completed_count', 0)/max(1, data.get('total_assigned', 1)))*100, 1)}% of assigned curriculum milestones."
            },
            "individual_score": {
                "title": "Average Assessment Score",
                "formula": "Sum(Approved Milestone Marks) / Count(Approved Milestones)",
                "numerator": f"{sum(a.get('total_marks', 0) for a in data.get('assessments', [])):.1f} Total Marks",
                "denominator": f"{len(data.get('assessments', []))} Evaluated Milestones",
                "value": f"{data.get('average_marks', 0.0):.1f} / 50.0 ({data.get('average_percentage', 0.0):.1f}%)",
                "scope": f"Individual: {data.get('name', 'Cadet')}",
                "included": "All final rubric marks awarded across cleared badges",
                "excluded": "Pending deliverable revisions",
                "insight": f"Academic standing: {data.get('standing_tier', 'Enrolled')}."
            },
            "individual_first_attempt": {
                "title": "First-Attempt Pass Rate",
                "formula": "(Milestones Cleared on Attempt #1 / Attempted Milestones) × 100",
                "numerator": f"{data.get('first_attempt_passes', 0)} First-Attempt Passes",
                "denominator": f"{data.get('first_attempt_eligible', 0)} Attempted Milestones",
                "value": f"{round((data.get('first_attempt_passes', 0)/max(1, data.get('first_attempt_eligible', 1)))*100, 1)}%",
                "scope": f"Individual: {data.get('name', 'Cadet')}",
                "included": "Passed on Attempt #1 across completed milestones",
                "excluded": "Resubmissions and ongoing deliverables",
                "insight": "Measures single-pass delivery performance against technical rubrics."
            },
            "individual_active_milestone": {
                "title": "Active Milestone Sprint",
                "formula": "Current Roadmap Node & Sprint State",
                "numerator": f"{data.get('active_badge_code', 'N/A')}",
                "denominator": f"Target: {data.get('upcoming_deadline', 'N/A')}",
                "value": f"{data.get('active_badge_code', 'N/A')} ({data.get('deadline_status', 'Enrolled')})",
                "scope": f"Individual: {data.get('name', 'Cadet')}",
                "included": "Milestone deliverable, code repository, and architecture design document",
                "excluded": "Locked roadmap milestones",
                "insight": f"Current sprint status: {data.get('deadline_status', 'Enrolled')}."
            }
        }
        return popovers.get(metric_key, {})
