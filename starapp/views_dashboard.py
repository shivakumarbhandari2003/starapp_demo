"""
Cosmonaut Dashboard: one professional page of insights for everybody in the Cosmonaut portal (not the Guardian) - badges, scores, goals and points, and, where
it applies, the reviewer's and the reporting manager's numbers. Pure HTML / SVG / CSS (no chart library), drawn in the liquid-glass style (`.db-*` in
css/components.css). `build_dashboard_data` collects the numbers (read-only), `render_cosmonaut_insights` draws them.
"""
import math
from html import escape
from typing import Any, Dict, List, Optional, Tuple

from starapp.models import DEFAULT_PASS_MARK
from starapp.band_criteria import POWERS
from starapp.band_progress import band_progress_for
from starapp.star_ui import render_cycle_progress, star_color, stars_tiles_html
from starapp.views_common import (
    get_icon,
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
                       "pass": float(getattr(b, "passing_percentage", DEFAULT_PASS_MARK) or DEFAULT_PASS_MARK), "attempt": a.attempt_number})
    final_scores = [x["pct"] for x in scores if x["final"]]
    first_attempt_passes = sum(1 for a in guardian_asms if (a.decision or "").lower() in ("approve", "approved") and a.attempt_number == 1)

    # the cycle's stars against the band's targets (Learning, Earning, Contribution gap) and the extra stars earned by reviewing
    from starapp.cycles import compute_star_metrics
    stars = compute_star_metrics(cid, [{"user_id": uid, "band_code": getattr(user, "band", "B1"), "badges_earned": states["earned"]}], store)[uid]
    summary = store.goal_summary(uid)
    breakdown = store.goal_breakdown(uid)
    rank = store.goal_points_rank(uid)

    data: Dict[str, Any] = {
        "user": user, "cycle": cycle, "allocated": len(badge_ids), "states": states, "scores": scores, "attempts": len(subs),
        "avg_score": round(sum(final_scores) / len(final_scores), 1) if final_scores else None, "first_attempt": first_attempt_passes,
        "goals": summary, "breakdown": breakdown, "rank": rank, "stars": stars,
    }
    return data


# ------------------------------------------------------------------------------------------------------------------------------------------
# drawing helpers
# ------------------------------------------------------------------------------------------------------------------------------------------
def _kpi(icon: str, label: str, value: str, tone: str = "") -> str:
    """A glass KPI tile: the icon chip, the title and the big value (nothing else)."""
    return (f'<div class="db-kpi{" is-" + tone if tone else ""}">'
            f'<div class="db-kpi-top"><span class="db-kpi-lbl">{escape(label)}</span><span class="db-kpi-ico">{get_icon(icon, 18)}</span></div>'
            f'<div class="db-kpi-val">{value}</div></div>')


def _panel(title: str, icon: str, body: str, cls: str = "", hint: str = "", head_extra: str = "") -> str:
    return (f'<section class="db-panel {cls}"><div class="db-panel-head"><span class="db-panel-ico">{get_icon(icon, 17)}</span>'
            f'<div class="db-panel-title" role="heading" aria-level="3">{escape(title)}</div>{f"<span class=\'db-panel-hint\'>{escape(hint)}</span>" if hint else ""}{head_extra}</div>'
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


PROGRESS_KINDS = (("learning", "Learning"), ("earning", "Earning"), ("contribution", "Contribution"))


def _progress_block(num: str, sub: str, pct: int, rows: List[Tuple[str, int, int, str]]) -> str:
    """The Global progress body: figure + caption, the star gauge, then one aligned row per part (name, bar, `done / total`)."""
    gauge = (f'<div class="sm-gauge gp-gauge" role="img" aria-label="Global progress {pct}%" style="--sm-c:{star_color(pct)}"><div class="sm-bar"></div>'
             f'<s class="sm-arrow" style="left:{pct}%"></s><em class="sm-tag" style="left:{pct}%"><u></u>{pct}%</em></div>')
    body = "".join(f'<div class="gp-row"><span class="gp-name" title="{escape(n)}">{escape(n)}</span><div class="gp-bar"><i style="width:{_pct(d, t)}%"></i></div>'
                   f'<b class="gp-n">{d} / {t}{escape(u)}</b></div>' for n, d, t, u in rows)
    return f'<div class="gp-head"><b>{num}</b><span>{sub}</span></div>{gauge}<div class="gp-rows">{body}</div>'


def _learning_progress(p: Dict[str, Any]) -> str:
    """The band's mandatory badges earned so far, over ALL cycles (`band_progress`), one row per Power."""
    if not p or p.get("status") == "none":
        return _empty("Your band has no mandatory badges.")
    if p["status"] == "top":
        return _empty(f"{p['band']} is the top band: there is no next band to work towards.")
    sub = (f'mandatory badges &middot; {escape(p["band"])} {escape(p["title"])} &rarr; {escape(p["next_band"])} {escape(p["next_title"])}')
    return _progress_block(f'{p["earned_total"]} / {p["need_total"]}', sub, int(p["pct"]), [(pw, p["earned"][pw], p["need"][pw], "") for pw in POWERS if p["need"].get(pw)])


def _goal_progress(store: Any, user_id: str, kind: str) -> str:
    """Earning: accepted goals over ALL cycles, one row per cycle. Contribution: points earned over ALL cycles, one row per criteria. Rejected goals do not count.
    Read straight from `cosmonaut_goals` on every render, so it moves the moment a manager accepts a goal."""
    conn = store.db.conn
    if kind == "earning":
        from starapp import earning_index as _ei
        cyc = store.get_cycle(store.get_effective_read_cycle_id())
        user = store.get_user_by_id(user_id)
        if cyc is not None and user is not None and _ei.uses_indexes(conn, cyc) and _ei.active_indexes(getattr(user, "band", "")):
            from starapp.clock import today_ist_iso
            bd = _ei.earning_breakdown(conn, user.band, cyc.id, user_id, cyc.start_date, cyc.end_date, today_ist_iso())
            fmt = lambda v: int(v) if float(v) == int(v) else round(float(v), 1)          # noqa: E731
            ri = next((i for i in bd["items"] if i["key"] == "RI"), None)
            bits = f' &middot; RI target {ri["target"]:g}, average {ri["avg"]:.2f}' if (ri and ri["target"] is not None and ri["avg"] is not None) else (f' &middot; RI target {ri["target"]:g}' if (ri and ri["target"] is not None) else "")
            return _progress_block(f'{fmt(bd["pts"])} / {bd["weight"]}', f'earning stars &middot; {escape(getattr(cyc, "name", "") or "")}{bits}', bd["pct"],
                                   [(_ei.INDEX_LABELS[i["key"]], fmt(i["pts"]), i["weight"], "") for i in bd["items"]])
        rows = conn.execute(
            "SELECT COALESCE(c.name, g.cycle_id), COUNT(*), SUM(CASE WHEN g.status = 'accepted' THEN 1 ELSE 0 END) FROM cosmonaut_goals g LEFT JOIN performance_cycles c ON c.id = g.cycle_id "
            "WHERE g.cosmonaut_id = ? AND g.category = 'earning' AND g.status != 'rejected' GROUP BY g.cycle_id ORDER BY MIN(COALESCE(c.start_date, '')) DESC", (user_id,)).fetchall()
        if not rows:
            return _empty("No earning goals yet.")
        done, total = sum(r[2] for r in rows), sum(r[1] for r in rows)
        return _progress_block(f"{done} / {total}", "earning goals completed &middot; all cycles", _pct(done, total), [(r[0], r[2], r[1], "") for r in rows])
    rows = conn.execute(
        "SELECT COALESCE(NULLIF(criteria, ''), 'Other'), COALESCE(SUM(point_value), 0), COALESCE(SUM(CASE WHEN status = 'accepted' THEN points ELSE 0 END), 0) FROM cosmonaut_goals "
        "WHERE cosmonaut_id = ? AND category = 'contribution' AND status != 'rejected' GROUP BY 1 ORDER BY 2 DESC", (user_id,)).fetchall()
    if not rows:
        return _empty("No contribution goals yet.")
    earned, possible = sum(r[2] for r in rows), sum(r[1] for r in rows)
    return _progress_block(f"{earned} / {possible}", "contribution points earned &middot; all cycles", _pct(earned, possible), [(r[0], r[2], r[1], " pts") for r in rows])


def _global_progress_panel(store: Any, user: Any, kind: str) -> str:
    """The Global progress panel: a dropdown (Learning / Earning / Contribution) picks what is shown; the choice is a server action, so the figures are always read from the database."""
    kind = kind if kind in dict(PROGRESS_KINDS) else "learning"
    body = _learning_progress(band_progress_for(store, user)) if kind == "learning" else _goal_progress(store, user.id, kind)
    opts = "".join(f'<option value="{k}"{" selected" if k == kind else ""}>{label}</option>' for k, label in PROGRESS_KINDS)
    select = ('<span class="liquid-select-wrapper gp-wrap"><select class="liquid-glass-control liquid-glass-select gp-sel" aria-label="Show progress of" '
              f'onchange="window.StarAppBridge.dispatchAction(\'select_dashboard_progress\', this.value)">{opts}</select></span>')
    return _panel("Global progress", "target", f'<div data-live-sync="progress">{body}</div>', head_extra=select)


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
def _stars_panel(d: Dict[str, Any]) -> str:
    """Cycle stars: Learning, Earning and Contribution against the band's targets on the red -> yellow -> green gauge, and the Extra stars from reviewing."""
    return _panel("Cycle stars", "star", stars_tiles_html(d["stars"]), "is-full")


def render_cosmonaut_insights(d: Dict[str, Any], cycle_picker_html: str = "", progress_kind: str = "learning") -> str:
    from starapp.storage import store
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
        _kpi("layers", "Badges allocated", str(d["allocated"]), "blue"),
        _kpi("award", "Badges earned", str(st["earned"]), "green"),
        _kpi("analytics", "Average score", avg, "violet"),
        _kpi("star", "Goal points", f"{g['points']}<small> / {g['possible']}</small>", "amber"),
        _kpi("target", "First-try passes", str(d["first_attempt"]), "cyan"),
        _kpi("clock", "In review", str(st["in_review"]), "orange" if st["in_review"] else "slate"),
    ])

    # badge journey
    journey = _donut([("Earned", st["earned"], GREEN), ("In review", st["in_review"], AMBER), ("Re-attempt", st["reattempt"], RED), ("In progress", st["in_progress"], BLUE)],
                     f"{_pct(st['earned'], d['allocated'])}%", "earned") if d["allocated"] else _empty("No badges are allocated to you yet.")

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
        f'<div class="db-grid is-one">{_stars_panel(d)}</div>',
        f'<div class="db-grid">{_panel("Badge journey", "award", journey)}{_global_progress_panel(store, user, progress_kind)}</div>',
        f'<div class="db-grid is-one">{goals_panel}</div>',
        f'<div class="db-grid is-one">{crit_panel}</div>',
    ]

    picker = f'<div class="gl-cycleline db-cycleline">{cycle_picker_html}</div>' if cycle_picker_html else ""
    picker = f'<div class="cap-toprow">{picker}{render_cycle_progress(store, user)}</div>'      # the picker and the cycle progress share one line
    return f'<div class="db-page"><h2 class="db-title">Dashboard</h2>{picker}{header}{"".join(sections)}</div>'
