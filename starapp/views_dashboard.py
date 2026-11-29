"""
Cosmonaut Dashboard: one professional page of insights for everybody in the Cosmonaut portal (not the Guardian) - badges, scores, goals and points, and, where
it applies, the reviewer's and the reporting manager's numbers. Pure HTML / SVG / CSS (no chart library), drawn in the liquid-glass style (`.db-*` in
css/components.css). `build_dashboard_data` collects the numbers (read-only), `render_cosmonaut_insights` draws them.
"""
import math
from html import escape
from typing import Any, Dict, List, Optional, Tuple

from starapp.views_common import (
    get_icon, is_reviewer_band, reviewer_recommendation_key,
)

NAVY = "#17345c"
GREEN = "#10b981"
BLUE = "#2563eb"
AMBER = "#f59e0b"
RED = "#dc2626"
VIOLET = "#7c3aed"
GREY = "#94a3b8"


def _pct(a: float, b: float) -> int:
    return int(round(a * 100 / b)) if b else 0


# ------------------------------------------------------------------------------------------------------------------------------------------
# data
# ------------------------------------------------------------------------------------------------------------------------------------------
def build_dashboard_data(user: Any) -> Dict[str, Any]:
    from starapp.storage import store

    uid = user.id
    cid = store.get_effective_read_cycle_id()
    cycle = store.get_cycle(cid)
    badges = {b.id: b for b in store.get_badges_for_cosmonaut(uid)}
    timelines = store.get_timelines_for_cosmonaut(uid)
    subs = sorted(store.get_submissions_for_cosmonaut(uid), key=lambda s: (s.badge_id, s.attempt_number))
    asms = store.get_assessments_for_cosmonaut(uid)
    guardian_asms = [a for a in asms if getattr(a, "assessor_role", "") != "reviewer"]
    earned_ids = {a.badge_id for a in guardian_asms if (a.decision or "").lower() in ("approve", "approved")}
    badge_ids = list(dict.fromkeys([t.badge_id for t in timelines] + list(badges)))

    # where every allocated badge stands
    latest_sub: Dict[str, Any] = {}
    for s in subs:
        latest_sub[s.badge_id] = s
    states = {"earned": 0, "in_review": 0, "reattempt": 0, "in_progress": 0}
    for bid in badge_ids:
        sub = latest_sub.get(bid)
        if bid in earned_ids:
            states["earned"] += 1
        elif sub is not None and sub.status in ("pending", "submitted", "reviewer_assessed"):
            states["in_review"] += 1
        elif sub is not None and sub.status in ("retake_required", "resubmission_requested", "rejected"):
            states["reattempt"] += 1
        else:
            states["in_progress"] += 1

    # latest evaluation per badge (the Guardian's when decided, else the reviewer's: provisional)
    scores: List[Dict[str, Any]] = []
    for bid in badge_ids:
        mine = sorted([a for a in asms if a.badge_id == bid], key=lambda a: (a.attempt_number, a.assessor_role != "reviewer"))
        if not mine:
            continue
        a = mine[-1]
        b = badges.get(bid) or store.get_badge(bid)
        scores.append({"code": getattr(b, "code", bid), "title": getattr(b, "title", bid), "pct": float(a.percentage or 0), "final": a.assessor_role != "reviewer",
                       "pass": float(getattr(b, "passing_percentage", 70.0) or 70.0), "attempt": a.attempt_number})
    final_scores = [x["pct"] for x in scores if x["final"]]
    first_attempt_passes = sum(1 for a in guardian_asms if (a.decision or "").lower() in ("approve", "approved") and a.attempt_number == 1)

    summary = store.goal_summary(uid)
    breakdown = store.goal_breakdown(uid)
    rank = store.goal_points_rank(uid)

    data: Dict[str, Any] = {
        "user": user, "cycle": cycle, "allocated": len(badge_ids), "states": states, "scores": scores, "attempts": len(subs),
        "avg_score": round(sum(final_scores) / len(final_scores), 1) if final_scores else None, "first_attempt": first_attempt_passes,
        "goals": summary, "breakdown": breakdown, "rank": rank,
    }

    # as a reviewer
    data["is_reviewer"] = is_reviewer_band(getattr(user, "band", ""))
    mapped = store.get_timelines_for_reviewer(uid)
    mine = [a for a in store.get_all_assessments() if a.reviewer_id == uid and getattr(a, "assessor_role", "") == "reviewer"]
    recs = {"approve": 0, "resubmit": 0, "reject": 0}
    agree = decided = 0
    for a in mine:
        key = reviewer_recommendation_key(a)
        if key in recs:
            recs[key] += 1
        g = next((x for x in store.get_all_assessments_for_submission(a.submission_id) if getattr(x, "assessor_role", "") != "reviewer"), None)
        if g is not None and key:
            decided += 1
            want = {"approve": ("approve", "approved"), "resubmit": ("resubmission_requested",), "reject": ("rejected", "reject")}.get(key, ())
            agree += 1 if (g.decision or "").lower() in want else 0
    waiting = [s for s in store.get_reviewer_submissions(uid) if s.status in ("pending", "submitted")]
    approvals = store.get_badge_review_requests_for_user(uid)
    appr_counts = {"approved": 0, "pending": 0, "returned": 0}
    for r in approvals:
        st = (r.get("assignment_status") or "").lower()
        if st in appr_counts:
            appr_counts[st] += 1
    data["reviewer"] = {
        "mapped_cosmonauts": len({t.cosmonaut_id for t in mapped}), "mapped_badges": len({t.badge_id for t in mapped}),
        "reviews": len(mine), "cosmonauts_reviewed": len({a.cosmonaut_id for a in mine}), "waiting": len(waiting),
        "avg_marks": round(sum(float(a.percentage or 0) for a in mine) / len(mine), 1) if mine else None, "recs": recs,
        "agreement": _pct(agree, decided) if decided else None, "approvals": appr_counts, "approvals_total": sum(appr_counts.values()),
    }

    # as a reporting manager
    reports = store.get_direct_reports(uid)
    data["reports"] = []
    if reports:
        counts = store.manager_goal_counts(uid)
        pts = store.manager_goal_points(uid)
        for u in reports:
            cn = counts.get(u.id, {})
            total = sum(cn.values())
            data["reports"].append({"name": u.name, "band": str(getattr(u, "band", "")), "total": total, "done": cn.get("accepted", 0), "to_approve": cn.get("pending", 0),
                                    "to_evaluate": cn.get("in_review", 0), "points": pts.get(u.id, 0)})
        data["reports"].sort(key=lambda r: (-(r["to_approve"] + r["to_evaluate"]), -r["points"], r["name"].lower()))
    return data


# ------------------------------------------------------------------------------------------------------------------------------------------
# drawing helpers
# ------------------------------------------------------------------------------------------------------------------------------------------
def _kpi(icon: str, label: str, value: str, sub: str = "", tone: str = "", pct: Any = None) -> str:
    """A glass KPI tile: label + icon chip on top, the big value, a sub-line and (when the number is a share of something) a progress meter."""
    meter = ""
    if pct is not None:
        p = max(0, min(100, int(round(pct))))
        meter = f'<div class="db-kpi-meter" role="img" aria-label="{p}%"><span style="width:{p}%"></span></div>'
    return (f'<div class="db-kpi{" is-" + tone if tone else ""}">'
            f'<div class="db-kpi-top"><span class="db-kpi-lbl">{escape(label)}</span><span class="db-kpi-ico">{get_icon(icon, 18)}</span></div>'
            f'<div class="db-kpi-val">{value}</div>'
            f'{f"<div class='db-kpi-sub'>{sub}</div>" if sub else ""}{meter}</div>')


def _panel(title: str, icon: str, body: str, cls: str = "", hint: str = "") -> str:
    return (f'<section class="db-panel {cls}"><div class="db-panel-head"><span class="db-panel-ico">{get_icon(icon, 17)}</span>'
            f'<div class="db-panel-title" role="heading" aria-level="3">{escape(title)}</div>{f"<span class=\'db-panel-hint\'>{escape(hint)}</span>" if hint else ""}</div>'
            f'<div class="db-panel-body">{body}</div></section>')


def _donut(segments: List[Tuple[str, float, str]], center: str, sub: str, size: int = 168, stroke: int = 20) -> str:
    r = (size - stroke) / 2
    circ = 2 * math.pi * r
    total = sum(v for _l, v, _c in segments) or 0
    cx = cy = size / 2
    parts = [f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#e3ecf7" stroke-width="{stroke}"/>']
    offset = 0.0
    for _label, v, color in segments:
        if v <= 0 or not total:
            continue
        length = circ * v / total
        gap = 2.5 if sum(1 for _l, x, _c in segments if x > 0) > 1 else 0
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" stroke-width="{stroke}" stroke-dasharray="{max(length - gap, 0.5):.2f} {circ - max(length - gap, 0.5):.2f}" '
                     f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {cx} {cy})" stroke-linecap="butt"/>')
        offset += length
    legend = "".join(f'<li style="--lc:{c}"><span class="db-dot"></span><span class="db-leg-lbl">{escape(l)}</span><b>{int(v) if float(v).is_integer() else v}</b>'
                     f'<span class="db-leg-bar"><i style="width:{(v * 100 / total) if total else 0:.1f}%"></i></span></li>' for l, v, c in segments)
    return (f'<div class="db-donut-wrap"><div class="db-donut" style="width:{size}px;height:{size}px"><svg viewBox="0 0 {size} {size}" width="{size}" height="{size}" role="img" aria-label="{escape(sub)}">{"".join(parts)}</svg>'
            f'<div class="db-donut-mid"><b>{center}</b><span>{escape(sub)}</span></div></div><ul class="db-legend">{legend}</ul></div>')


def _bars(rows: List[Dict[str, Any]], maxv: float, unit: str = "", marker: Optional[float] = None, wide: bool = False) -> str:
    out = []
    for r in rows:
        w = max(2, min(100, _pct(r["value"], maxv))) if r["value"] > 0 else 0
        mk = f'<span class="db-bar-mark" style="left:{min(100, marker)}%" title="Pass mark {marker:.0f}%"></span>' if marker else ""
        out.append(f'<div class="db-bar-row"><div class="db-bar-lbl" title="{escape(r.get("title", r["label"]))}">{escape(r["label"])}</div>'
                   f'<div class="db-bar"><span class="db-bar-fill" style="width:{w}%;background:{r.get("color", NAVY)}"></span>{mk}</div>'
                   f'<div class="db-bar-val">{escape(str(r["text"]))}{unit}</div></div>')
    return f'<div class="db-bars{" is-wide" if wide else ""}">{"".join(out)}</div>' if out else ""


def _scores(rows: List[Dict[str, Any]], pass_mark: Optional[float]) -> str:
    """One glass card per evaluated badge: code, title + attempt, status, the score bar (with the pass-mark tick) and the big percentage."""
    out = []
    for x in rows:
        if x["final"]:
            ok = x["pct"] >= x["pass"]
            color, state, label = (GREEN, "pass", "Passed") if ok else (AMBER, "below", "Below pass mark")
        else:
            color, state, label = GREY, "wait", "Awaiting the Guardian"
        mk = f'<span class="db-bar-mark" style="left:{min(100, x["pass"])}%" title="Pass mark {x["pass"]:.0f}%"></span>'
        out.append(f'<div class="db-sc is-{state}" style="--sc:{color}"><div class="db-sc-head"><span class="db-sc-code">{escape(x["code"])}</span>'
                   f'<span class="db-sc-title" title="{escape(x["title"])}">{escape(x["title"])} &middot; attempt {x["attempt"]}</span><span class="db-sc-state">{label}</span></div>'
                   f'<div class="db-sc-row"><div class="db-bar"><span class="db-bar-fill" style="width:{max(2, min(100, x["pct"]))}%;background:{color}"></span>{mk}</div>'
                   f'<b class="db-sc-pct">{x["pct"]:g}<small>%</small></b></div></div>')
    return f'<div class="db-scs">{"".join(out)}</div>'


def _stack(parts: List[Tuple[str, int, str]]) -> str:
    total = sum(n for _l, n, _c in parts)
    if not total:
        return '<div class="db-stack is-empty"><span>No goals yet</span></div>'
    segs = "".join(f'<span class="db-seg" style="width:{n * 100 / total:.2f}%;background:{c}" title="{escape(l)}: {n}"></span>' for l, n, c in parts if n)
    leg = "".join(f'<span class="db-chip"><i style="background:{c}"></i>{escape(l)} <b>{n}</b></span>' for l, n, c in parts if n)
    return f'<div class="db-stack">{segs}</div><div class="db-chips">{leg}</div>'


def _ring(pct: int, color: str, center: str, sub: str, size: int = 112, stroke: int = 11, track: str = "#e3ecf7") -> str:
    """A progress ring (percentage of the points possible) with the figures in the middle."""
    r = (size - stroke) / 2
    circ = 2 * math.pi * r
    cx = cy = size / 2
    length = circ * max(0, min(100, pct)) / 100
    arc = (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" stroke-dasharray="{length:.2f} {circ - length:.2f}" '
           f'transform="rotate(-90 {cx} {cy})"/>') if length > 0 else ""
    return (f'<div class="db-ring" style="width:{size}px;height:{size}px"><svg viewBox="0 0 {size} {size}" width="{size}" height="{size}" role="img" aria-label="{escape(sub)}">'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{track}" stroke-width="{stroke}"/>{arc}</svg>'
            f'<div class="db-ring-mid"><b>{center}</b><span>{escape(sub)}</span></div></div>')


def _pill(label: str, n: int, color: str) -> str:
    return f'<span class="db-pill"><i style="background:{color}"></i>{escape(label)}<b>{n}</b></span>'


def _empty(text: str) -> str:
    return f'<div class="db-empty">{escape(text)}</div>'


# ------------------------------------------------------------------------------------------------------------------------------------------
# page
# ------------------------------------------------------------------------------------------------------------------------------------------
def render_cosmonaut_insights(d: Dict[str, Any]) -> str:
    user = d["user"]
    cyc = d["cycle"]
    st = d["states"]
    g = d["goals"]
    rk = d["rank"]
    initials = "".join(w[0] for w in str(user.name).split()[:2]).upper() or "?"
    cyc_txt = escape(getattr(cyc, "name", "") or "")

    header = f"""
    <div class="db-hero">
        <span class="db-avatar">{escape(initials)}</span>
        <div class="db-hero-txt"><div class="db-hero-name">{escape(user.name)}</div>
            <div class="db-hero-sub">{escape(str(getattr(user, "band", "")))} &middot; {escape(str(getattr(user, "learning_track", "") or getattr(user, "role", "")))}{(" &middot; " + cyc_txt) if cyc_txt else ""}</div></div>
        <div class="db-hero-badge" title="Your goal points compared with everybody in {escape(rk['band'])} this cycle">
            <span>Rank in {escape(rk['band'])}</span><b>{("#" + str(rk['rank'])) if rk['points'] else "&ndash;"}</b><small>{("of " + str(rk['people'])) if rk['points'] else "no points yet"} &middot; avg {rk['average']:g} pts</small></div>
    </div>"""

    avg = f"{d['avg_score']:g}%" if d["avg_score"] is not None else "&ndash;"
    kpis = "".join([
        _kpi("layers", "Badges allocated", str(d["allocated"]), f"{d['attempts']} attempt{'s' if d['attempts'] != 1 else ''} submitted", "blue"),
        _kpi("award", "Badges earned", str(st["earned"]), f"{_pct(st['earned'], d['allocated'])}% of allocated", "green", _pct(st["earned"], d["allocated"])),
        _kpi("analytics", "Average score", avg, "Guardian-approved evaluations", "violet", d["avg_score"] if d["avg_score"] is not None else 0),
        _kpi("star", "Goal points", f"{g['points']}<small> / {g['possible']}</small>", f"{g['accepted']} of {g['total']} goals completed", "amber", _pct(g["points"], g["possible"])),
        _kpi("target", "First-try passes", str(d["first_attempt"]), "badges earned on the first try", "cyan", _pct(d["first_attempt"], d["allocated"])),
        _kpi("clock", "In review", str(st["in_review"]), f"{st['reattempt']} to re-attempt", "orange" if st["in_review"] else "slate"),
    ])

    # badge journey
    journey = _donut([("Earned", st["earned"], GREEN), ("In review", st["in_review"], AMBER), ("Re-attempt", st["reattempt"], RED), ("In progress", st["in_progress"], BLUE)],
                     f"{_pct(st['earned'], d['allocated'])}%", "earned") if d["allocated"] else _empty("No badges are allocated to you yet.")
    pass_mark = d["scores"][0]["pass"] if d["scores"] else None
    scores = (_scores(d["scores"], pass_mark) + '<div class="db-note"><i class="is-pass"></i>pass mark &nbsp; <i class="is-grey"></i>awaiting the Guardian</div>') if d["scores"] else _empty("Scores appear once a deliverable is evaluated.")

    # goals and points: one card per section with its own ring and status pills
    labels = {"learning": ("Learning", "book", BLUE), "earning": ("Earning", "dollar", GREEN), "contribution": ("Contribution", "users", VIOLET)}
    cards = []
    for key, (label, icon, color) in labels.items():
        cat = g["categories"].get(key, {"total": 0, "accepted": 0, "points": 0, "possible": 0})
        bs = d["breakdown"]["by_status"].get(key, {})
        pills = "".join([
            _pill("Completed", bs.get("accepted", 0), GREEN) if bs.get("accepted") else "",
            _pill("In review", bs.get("in_review", 0) + bs.get("completed", 0), AMBER) if (bs.get("in_review", 0) + bs.get("completed", 0)) else "",
            _pill("In progress", bs.get("approved", 0), BLUE) if bs.get("approved") else "",
            _pill("Pending", bs.get("pending", 0), GREY) if bs.get("pending") else "",
            _pill("Needs rework", bs.get("rejected", 0) + bs.get("returned", 0), RED) if (bs.get("rejected", 0) + bs.get("returned", 0)) else "",
        ])
        pct = _pct(cat["points"], cat["possible"])
        body = (f'<div class="db-gc-body">{_ring(pct, color, f"{pct}%", "of points")}<div class="db-gc-side"><div class="db-gc-pts"><b>{cat["points"]}</b><span> / {cat["possible"]} pts</span></div>'
                f'<div class="db-gc-goals">{cat["accepted"]} of {cat["total"]} goals completed</div></div></div><div class="db-pills">{pills}</div>') if cat["total"] else \
               f'<div class="db-gc-none"><span class="db-gc-none-ico">{get_icon(icon, 22)}</span><span>No {label.lower()} goals yet</span></div>'
        cards.append(f'<div class="db-gc" style="--db-c:{color}"><div class="db-gc-head"><span class="db-gc-ico">{get_icon(icon, 16)}</span><span class="db-gc-name">{label} goals</span></div>{body}</div>')
    goals_panel = _panel("Goals and points", "target", f'<div class="db-gcs">{"".join(cards)}</div>', "is-full")

    # contribution by category: the connected-dot tree (a category per branch) beside the share of the points earned
    crit = d["breakdown"]["criteria"]
    palette = [VIOLET, BLUE, GREEN, AMBER, RED, NAVY]
    branches = []
    for i, x in enumerate(crit):
        pct = _pct(x["points"], x["possible"])
        state = "accepted" if x["possible"] and x["points"] >= x["possible"] else ("pending" if x["points"] else "approved")
        branches.append(f"""
            <div class="asm-tree-cosmo-branch is-{state}">
                <span class="asm-elbow" aria-hidden="true"></span>
                <div class="cg-card">
                    <div class="gl-item-main">
                        <div class="gl-item-title">{escape(x["criteria"])}</div>
                        <div class="db-cat-bar"><span style="width:{pct}%;background:{palette[i % len(palette)]}"></span></div>
                        <div class="gl-chips"><span class="gl-chip">{x["taken"]} taken</span><span class="gl-chip is-good">{x["done"]} completed</span><span class="gl-chip">{pct}% earned</span></div>
                    </div>
                    <div class="cg-side"><span class="cg-pts{" is-earned" if x["points"] else ""}">{x["points"]} <small>/ {x["possible"]} pts</small></span></div>
                </div>
            </div>""")
    earned_total = sum(x["points"] for x in crit)
    share = (_donut([(x["criteria"], x["points"], palette[i % len(palette)]) for i, x in enumerate(crit) if x["points"] > 0], f"{earned_total}", "points earned", size=150, stroke=18)
             if earned_total else '<div class="db-empty">Points appear here once your manager approves a contribution.</div>')
    crit_body = (f'<div class="db-cat-layout"><div class="db-cat-tree"><div class="rv-tree is-flat"><div class="asm-tree-cosmo-list cg-tree">{"".join(branches)}</div></div></div>'
                 f'<div class="db-cat-share"><div class="db-cat-share-title">Share of points earned</div>{share}</div></div>') if crit else \
               _empty("Pick contribution goals to see your points by category.")
    crit_panel = _panel("Contribution by category", "users", crit_body, "is-full", hint=f"{sum(x['taken'] for x in crit)} taken, {sum(x['done'] for x in crit)} done")

    sections = [
        f'<div class="db-kpis is-6">{kpis}</div>',
        f'<div class="db-grid">{_panel("Badge journey", "award", journey)}{_panel("Score by badge", "analytics", scores)}</div>',
        f'<div class="db-grid is-one">{goals_panel}</div>',
        f'<div class="db-grid is-one">{crit_panel}</div>',
    ]

    # reviewer
    rv = d["reviewer"]
    recs = rv["recs"]
    tot_rec = sum(recs.values())
    verdicts = (("Give Badge", recs["approve"], GREEN, "award", "approve"), ("Re-attempt", recs["resubmit"], AMBER, "refresh", "resubmit"), ("Reject", recs["reject"], RED, "x", "reject"))
    rec_stack = "".join(f'<span class="db-seg" style="width:{n * 100 / tot_rec:.2f}%;background:{col}" title="{lbl}: {n}"></span>' for lbl, n, col, _i, _k in verdicts if n) if tot_rec else ""
    tiles = "".join(f'<div class="db-vt is-{k}" style="--db-c:{col}"><div class="db-vt-top"><span class="db-vt-ico">{get_icon(ico, 16)}</span><span class="db-vt-lbl">{lbl}</span></div>'
                    f'<div class="db-vt-val"><b>{n}</b><em>{_pct(n, tot_rec)}%</em></div><div class="db-vt-bar"><span style="width:{_pct(n, tot_rec)}%"></span></div></div>' for lbl, n, col, ico, k in verdicts)
    rec_panel_body = (f'<div class="db-rec"><div class="db-rec-sum"><div class="db-rec-total"><b>{tot_rec}</b><span>review{"s" if tot_rec != 1 else ""} with a recommendation</span></div>'
                      f'<div class="db-stack">{rec_stack}</div></div><div class="db-vts">{tiles}</div></div>') if tot_rec else _empty("Your recommendations appear after your first review.")
    ap = rv["approvals"]
    rv_kpis = "".join([
        _kpi("clipboard", "Reviews taken", str(rv["reviews"]), f"{rv['cosmonauts_reviewed']} cosmonaut{'s' if rv['cosmonauts_reviewed'] != 1 else ''} reviewed", "blue"),
        _kpi("users", "Mapped cosmonauts", str(rv["mapped_cosmonauts"]), f"across {rv['mapped_badges']} badge{'s' if rv['mapped_badges'] != 1 else ''}", "violet"),
        _kpi("clock", "Awaiting your marks", str(rv["waiting"]), "submissions to assess", "orange" if rv["waiting"] else "slate"),
        _kpi("analytics", "Average marks given", (f"{rv['avg_marks']:g}%" if rv["avg_marks"] is not None else "&ndash;"), "of the 50-mark rubric", "cyan", rv["avg_marks"] or 0),
        _kpi("shield", "Badge approvals", f"{ap['approved']}<small> / {rv['approvals_total']}</small>", f"{ap['pending']} pending, {ap['returned']} returned", "green", _pct(ap["approved"], rv["approvals_total"])),
        _kpi("check_circle", "Guardian agreement", (f"{rv['agreement']}%" if rv["agreement"] is not None else "&ndash;"), "your recommendation = the final decision", "green" if (rv["agreement"] or 0) >= 70 else "slate", rv["agreement"] or 0),
    ])
    sections.append(f'<div class="db-band"><span>As a reviewer</span>{"" if d["is_reviewer"] else "<em>Reviewer tools start at Band 2</em>"}</div><div class="db-kpis is-6">{rv_kpis}</div>')
    a_total = rv["approvals_total"]
    rate = _pct(ap["approved"], a_total)
    ap_rows = "".join(f'<div class="db-ap-row" style="--db-c:{col}"><span class="db-ap-ico">{get_icon(ico, 15)}</span><div class="db-ap-main"><div class="db-ap-line"><span class="db-ap-lbl">{lbl}</span><b>{n}</b></div>'
                      f'<span class="db-ap-bar"><span style="width:{_pct(n, a_total)}%"></span></span></div></div>'
                      for lbl, n, col, ico in (("Approved", ap["approved"], GREEN, "check"), ("Pending", ap["pending"], AMBER, "clock"), ("Returned", ap["returned"], RED, "refresh")))
    callout = (f'<div class="db-ap-call"><span class="db-ap-call-ico">{get_icon("bell", 15)}</span><span><b>{ap["pending"]}</b> badge{"s" if ap["pending"] != 1 else ""} waiting for your decision</span></div>' if ap["pending"]
               else f'<div class="db-ap-call is-clear"><span class="db-ap-call-ico">{get_icon("check_circle", 15)}</span><span>All caught up &ndash; nothing is waiting for your decision</span></div>')
    ap_body = (f'<div class="db-ap"><div class="db-ap-top"><div class="db-ap-gauge">{_ring(rate, GREEN, f"{rate}%", "approved", size=124, stroke=12)}</div>'
               f'<div class="db-ap-rows">{ap_rows}</div></div>{callout}</div>') if a_total else _empty("No badge approval requests yet.")
    sections.append(f'<div class="db-grid">{_panel("Your recommendations", "shield", rec_panel_body)}{_panel("Badge approval requests", "clipboard", ap_body, hint=f"{a_total} request" + ("s" if a_total != 1 else ""))}</div>')

    # manager
    reports = d.get("reports") or []
    tot_goals = sum(r["total"] for r in reports)
    tot_done = sum(r["done"] for r in reports)
    mg_kpis = "".join([
        _kpi("users", "Direct reports", str(len(reports)), f"{tot_goals} goals set", "blue"),
        _kpi("check_circle", "To approve", str(sum(r["to_approve"] for r in reports)), "new goals waiting", "orange" if any(r["to_approve"] for r in reports) else "slate"),
        _kpi("eye", "To evaluate", str(sum(r["to_evaluate"] for r in reports)), "submissions waiting", "violet" if any(r["to_evaluate"] for r in reports) else "slate"),
        _kpi("star", "Points awarded", str(sum(r["points"] for r in reports)), f"{_pct(tot_done, tot_goals)}% of their goals completed", "amber", _pct(tot_done, tot_goals)),
    ])
    rep_rows = [{"label": r["name"], "value": r["done"], "text": f"{r['done']} / {r['total']}", "color": GREEN} for r in reports[:10]]
    rep_max = max([r["total"] for r in reports] or [1])
    sections.append(f'<div class="db-band"><span>As a reporting manager</span>{"" if reports else "<em>Fills in when people report to you</em>"}</div><div class="db-kpis">{mg_kpis}</div>')
    sections.append(f'<div class="db-grid is-one">{_panel("Goal completion per direct report", "users", _bars(rep_rows, rep_max, "", wide=True) if reports else _empty("No one reports to you yet."), hint="completed / set")}</div>')

    return f'<div class="db-page"><h2 class="db-title">Dashboard</h2>{header}{"".join(sections)}</div>'
