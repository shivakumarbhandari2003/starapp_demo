"""
Cosmonaut Dashboard: one-screen page of insights for everybody in the Cosmonaut portal (not the Guardian) - compact KPI cards, gauge meters, donuts and smooth bar charts
in ONE format with a scope switch (All, Learning, Earning, Contribution) on top; the badge-score bars have their own outcome filter. All filters are server-side. Pure HTML / SVG / CSS (no chart library),
drawn in the liquid-glass style (`.db-*` in css/components.css). `build_dashboard_data` collects the numbers (read-only), `render_cosmonaut_insights` draws them.
"""
import math
import re
from html import escape
from typing import Any, Dict, List, Optional, Tuple

from starapp.models import DEFAULT_PASS_MARK
from starapp.band_criteria import POWERS
from starapp.band_progress import band_progress_for
from starapp.cycle_progress import month_progress, trend_series
from starapp.star_ui import cycle_progress_summary, star_color
from starapp.views_common import (empty_state, 
    get_icon,
)

GREEN = "#10b981"
BLUE = "#2563eb"
AMBER = "#f59e0b"
RED = "#dc2626"
VIOLET = "#7c3aed"
GREY = "#94a3b8"
MAX_BARS = 14                                   # the most columns a bar chart draws (the latest ones), so labels never collide
GOAL_KINDS = {"learning": ("Learning", "book", BLUE), "earning": ("Earning", "dollar", GREEN), "contribution": ("Contribution", "hand_heart", VIOLET)}
SCOPES = (("all", "All", ""), ("learning", "Learning", ""), ("earning", "Earning", ""), ("contribution", "Contribution", ""))
SCORE_FILTERS = (("all", "All", ""), ("passed", "Passed", ""), ("below", "Below pass", ""), ("provisional", "Provisional", ""))
DASHBOARD_VIEW_DEFAULT = {"scope": "all", "scores": "all"}
DASHBOARD_OPTIONS = {"scope": tuple(k for k, _l, _i in SCOPES), "scores": tuple(k for k, _l, _i in SCORE_FILTERS)}      # what the server accepts


def _pct(a: float, b: float) -> int:
    return int(round(a * 100 / b)) if b else 0


# ------------------------------------------------------------------------------------------------------------------------------------------
# data
# ------------------------------------------------------------------------------------------------------------------------------------------
def build_dashboard_data(user: Any, scope: str = "all", sample: bool = False) -> Dict[str, Any]:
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

    # the cycle's points against the band's targets (Learning, Earning, Contribution gap) and the extra points earned by reviewing
    from starapp.cycles import compute_star_metrics
    stars = compute_star_metrics(cid, [{"user_id": uid, "band_code": getattr(user, "band", "B1"), "badges_earned": states["earned"]}], store)[uid]
    summary = store.goal_summary(uid)

    from starapp.clock import today_ist_iso
    kinds = tuple(GOAL_KINDS) if scope == "all" else (scope,)
    months = month_progress(store, user, cycle, stars, kinds, today_ist_iso(), sample) if cycle is not None else []
    trend = trend_series(store, user, cycle, scope, today_ist_iso(), sample) if cycle is not None else None
    data: Dict[str, Any] = {
        "user": user, "cycle": cycle, "allocated": len(badge_ids), "states": states, "scores": scores, "attempts": len(subs),
        "avg_score": round(sum(final_scores) / len(final_scores), 1) if final_scores else None, "first_attempt": first_attempt_passes,
        "goals": summary, "stars": stars, "months": months, "trend": trend,
    }
    return data



def _progress_block(num: str, sub: str, pct: int, rows: List[Tuple[str, int, int, str]]) -> str:
    """The Global progress body: figure + caption, the point gauge, then one aligned row per part (name, bar, `done / total`)."""
    gauge = (f'<div class="sm-gauge gp-gauge" role="img" aria-label="Global progress {pct}%" style="--sm-c:{star_color(pct)}"><div class="sm-bar"></div>'
             f'<s class="sm-arrow" style="left:{pct}%"></s><em class="sm-tag" style="left:{pct}%"><u></u>{pct}%</em></div>')
    body = "".join(f'<div class="gp-row"><span class="gp-name" title="{escape(n)}">{escape(n)}</span><div class="gp-bar"><i style="width:{_pct(d, t)}%;background-size:{10000 / max(_pct(d, t), 1):.1f}% 100%"></i></div>'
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
            return _progress_block(f'{fmt(bd["pts"])} / {bd["weight"]}', f'earning points &middot; {escape(getattr(cyc, "name", "") or "")}{bits}', bd["pct"],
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


def _progress_panel(store: Any, user: Any, kind: str) -> str:
    """The progress of one section (Learning: mandatory badges, Earning: indexes, Contribution: criteria), read from the database on every render."""
    body = _learning_progress(band_progress_for(store, user)) if kind == "learning" else _goal_progress(store, user.id, kind)
    return _panel(f"{GOAL_KINDS[kind][0]} progress", GOAL_KINDS[kind][1], f'<div data-live-sync="progress">{body}</div>')


# ------------------------------------------------------------------------------------------------------------------------------------------
# drawing helpers: KPI cards, gauge meters, donut and smooth bar charts, filters
# ------------------------------------------------------------------------------------------------------------------------------------------
def _kpi(icon: str, label: str, value: str, tone: str) -> str:
    """A compact glass KPI card with exactly three things: the icon chip at the left, and beside it the title over the big value. `value` is trusted markup built from numbers
    by the caller; only the label is escaped."""
    return (f'<div class="db-kpi is-{tone}"><span class="db-kpi-ico">{get_icon(icon, 20)}</span>'
            f'<div class="db-kpi-body"><span class="db-kpi-lbl">{escape(label)}</span><div class="db-kpi-val">{value}</div></div></div>')


def _panel(title: str, icon: str, body: str, cls: str = "", hint: str = "", head_extra: str = "") -> str:
    return (f'<section class="db-panel {cls}"><div class="db-panel-head"><span class="db-panel-ico">{get_icon(icon, 15)}</span>'
            f'<div class="db-panel-title" role="heading" aria-level="3">{escape(title)}</div>{f"<span class=\'db-panel-hint\'>{escape(hint)}</span>" if hint else ""}{head_extra}</div>'
            f'<div class="db-panel-body">{body}</div></section>')


def _num(v: float) -> Any:
    return int(v) if float(v).is_integer() else round(float(v), 1)


GAUGE_ARC = "M 12 60 A 48 48 0 0 1 108 60"                # the dial: a half circle (radius 48, stroke 11) from the left end (0) over the top (50) to the right end (100)
GAUGE_STOPS = ((0, (239, 68, 68)), (8, (239, 68, 68)), (33, (249, 115, 22)), (50, (250, 204, 21)), (67, (132, 204, 22)), (92, (34, 197, 94)), (100, (34, 197, 94)))
"""The dial's colours as ONE smooth gradient in three equal thirds: reds up to 33, yellows 33 - 67 (pure yellow at 50), greens from 67 (the same stops as the colour bar, plus a short solid red / green at the ends)."""


def _gauge_color(pct: int) -> str:
    """The dial's colour at `pct` (the same ramp as the arc), for the status dot."""
    p = max(0, min(100, pct))
    for (p0, c0), (p1, c1) in zip(GAUGE_STOPS, GAUGE_STOPS[1:]):
        if p <= p1:
            t = (p - p0) / (p1 - p0)
            return "#%02x%02x%02x" % tuple(round(a + (b - a) * t) for a, b in zip(c0, c1))
    return "#22c55e"


GAUGE_GLOSS_ARC = "M 14.5 60 A 45.5 45.5 0 0 1 105.5 60"   # a thin highlight just inside the outer edge of the value arc


def _gauge_ticks() -> str:
    """Tick marks outside the dial at 0, 25, 50, 75 and 100."""
    out = []
    for p in (0, 25, 50, 75, 100):
        a = math.pi * (1 - p / 100)
        out.append(f'<line x1="{60 + 55 * math.cos(a):.2f}" y1="{60 - 55 * math.sin(a):.2f}" x2="{60 + 58 * math.cos(a):.2f}" y2="{60 - 58 * math.sin(a):.2f}"/>')
    return f'<g class="db-g-ticks">{"".join(out)}</g>'


def _gauge(pct: int, name: str, main: str, sub: str = "", live: str = "") -> str:
    """A glass gauge meter: the dial is one smooth red -> yellow -> green gradient in three equal thirds (`GAUGE_STOPS`, so a position always has the same colour), filled up to the value
    with a ramp-coloured glow behind it, a gloss line, a needle that swings to the value, tick marks, the percentage and what it measures. `main` / `sub` are trusted markup built from numbers by the caller."""
    pct = max(0, min(100, int(pct)))
    gid = "dbg-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    stops = "".join(f'<stop offset="{p}%" stop-color="rgb{c}"/>' for p, c in GAUGE_STOPS)
    dash = f'stroke-dasharray="{pct} 100"'
    value = f'<path class="db-g-glow" d="{GAUGE_ARC}" pathLength="100" stroke="url(#{gid})" {dash}/><path class="db-g-val" d="{GAUGE_ARC}" pathLength="100" stroke="url(#{gid})" {dash}/><path class="db-g-gloss" d="{GAUGE_GLOSS_ARC}" pathLength="100" {dash}/>' if pct else ""
    return (f'<div class="db-g" role="img" aria-label="{escape(name)} {pct}%" style="--gc:{_gauge_color(pct)}"{live}><div class="db-g-name">{escape(name)}</div>'
            f'<svg viewBox="0 0 120 76" aria-hidden="true"><defs><linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="12" y1="0" x2="108" y2="0">{stops}</linearGradient></defs>'
            f'<path class="db-g-track" d="{GAUGE_ARC}"/><path class="db-g-scale" d="{GAUGE_ARC}" stroke="url(#{gid})"/>{value}{_gauge_ticks()}'
            f'<g class="db-g-needle" style="--a:{pct * 1.8 - 90:.1f}deg"><path d="M 57.8 61 L 60 23 L 62.2 61 Z"/></g><circle class="db-g-hub" cx="60" cy="60" r="5.2"/><circle class="db-g-hub-core" cx="60" cy="60" r="1.9"/>'
            f'<text x="12" y="73" text-anchor="middle">0</text><text x="108" y="73" text-anchor="middle">100</text></svg>'
            f'<div class="db-g-num">{pct}<small>%</small></div>'
            f'<div class="db-g-sub"><i class="db-g-dot"></i><span>{main}{f"<small>{sub}</small>" if sub else ""}</span></div></div>')


def _gauge_na(name: str) -> str:
    return f'<div class="db-g is-na"><div class="db-g-name">{escape(name)}</div><div class="db-g-num">&ndash;</div><div class="db-g-sub">not counted for this band</div></div>'


def _point_gauge(m: Optional[Dict[str, Any]], name: str) -> str:
    """Learning / Earning / Contribution against the band's target points; points above the target read as '+N extra'."""
    if not m or not m.get("target"):
        return _gauge_na(name)
    actual, target = int(m.get("actual") or 0), int(m["target"])
    extra = max(0, actual - target)
    return _gauge(int(m.get("pct") or 0), name, f"{min(actual, target)} / {target} points", f"+{extra} extra" if extra else "")


def _cycle_gauge(store: Any, user: Any) -> str:
    cp = cycle_progress_summary(store, user)
    return _gauge(cp["pct"], "Cycle progress", cp["sub"], live=' data-live-sync="cycle"')


def _nice_max(v: float) -> int:
    """The chart's top value: a multiple of 4 (so the four grid steps are whole numbers) up to 20, then of 20."""
    step = 4 if v <= 20 else 20
    return max(4, -(-int(math.ceil(v)) // step) * step)


def _vbars(cols: List[Dict[str, Any]], vmax: float, label: str, mark: Optional[Tuple[float, str]] = None, axis: bool = True, xtitle: str = "", ytitle: str = "") -> str:
    """A smooth vertical bar chart in plain HTML: grid + axis, rounded bars that grow from the baseline, an optional dashed reference line, one tooltip per column
    (hover or keyboard focus). cols = [{label, tip, cls, bars: [{v, color, cls, lbl}]}]; `axis=False` drops the value axis (the bars carry their own labels); `xtitle` / `ytitle` name the axes."""
    grid = "".join(f'<i style="bottom:{p}%">{f"<span>{_num(vmax * p / 100)}</span>" if axis else ""}</i>' for p in (0, 25, 50, 75, 100))
    ref = f'<div class="db-vb-mark" style="bottom:{mark[0] * 100 / vmax:.1f}%"><span>{escape(mark[1])}</span></div>' if mark else ""
    plot, names = [], []
    for c in cols:
        bars = "".join(f'<span class="db-vb-bar" style="height:{min(100.0, b["v"] * 100 / vmax):.1f}%;--bc:{b["color"]}"><i class="db-vb-fill {b.get("cls", "")}"></i>'
                       f'{f"<em>{escape(str(b["lbl"]))}</em>" if b.get("lbl") is not None else ""}</span>' for b in c["bars"])
        plot.append(f'<div class="db-vb-col {c.get("cls", "")}" tabindex="0" role="img" aria-label="{escape(c["tip"].replace(chr(10), ", "), quote=True)}" data-tip="{escape(c["tip"], quote=True)}">{bars}</div>')
        names.append(f'<span class="{c.get("cls", "")}" title="{escape(c["label"], quote=True)}">{escape(c["label"])}</span>')
    titled = " has-titles" if (xtitle or ytitle) else ""
    yt = f'<div class="db-vb-yt" aria-hidden="true">{escape(ytitle)}</div>' if ytitle else ""
    xt = f'<div class="db-vb-xt" aria-hidden="true">{escape(xtitle)}</div>' if xtitle else ""
    return (f'<div class="db-vb{"" if axis else " is-bare"}{titled}" role="group" aria-label="{escape(label, quote=True)}">{yt}<div class="db-vb-plot"><div class="db-vb-grid" aria-hidden="true">{grid}</div>{ref}'
            f'<div class="db-vb-cols">{"".join(plot)}</div></div><div class="db-vb-x">{"".join(names)}</div>{xt}</div>')


def _chips(items: List[Tuple[str, str, str]]) -> str:
    """The chart legend: a swatch (with its texture for hatched marks), the name. Always present, so colour is never the only signal."""
    return '<div class="db-chips">' + "".join(f'<span class="db-chip"><i class="{cls}" style="background-color:{c}"></i>{escape(n)}</span>' for n, c, cls in items) + "</div>"


def _seg(label: str, key: str, options: Tuple[Tuple[str, str, str], ...], current: str) -> str:
    """A segmented control; a click is the server action `set_dashboard_view` ("key=value"), so the filter survives every re-render."""
    btns = "".join(f'<button type="button" class="db-seg-btn{" is-on" if k == current else ""}" aria-pressed="{"true" if k == current else "false"}" '
                   f'onclick="window.StarAppBridge.dispatchAction(\'set_dashboard_view\', \'{key}={k}\')">{get_icon(i, 15) if i else ""}<span>{escape(lbl)}</span></button>' for k, lbl, i in options)
    return f'<div class="db-seg-ctl" role="group" aria-label="{escape(label, quote=True)}">{btns}</div>'


def _empty(text: str) -> str:
    return empty_state("bar_chart", escape(text), small=True)


# ------------------------------------------------------------------------------------------------------------------------------------------
# charts of the page
# ------------------------------------------------------------------------------------------------------------------------------------------
def _score_kind(x: Dict[str, Any]) -> str:
    return "provisional" if not x["final"] else ("passed" if x["pct"] >= x["pass"] else "below")


def _smooth_path(pts: List[Tuple[float, float]]) -> str:
    """A smooth curve through the points (Catmull-Rom turned into cubic Beziers; the handles stay between the two neighbouring heights, so a curve never dips below a low
    point or rises above a high one)."""
    d = f"M {pts[0][0]:.2f} {pts[0][1]:.2f}"
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        lo, hi = min(p1[1], p2[1]), max(p1[1], p2[1])
        c1y = min(max(p1[1] + (p2[1] - p0[1]) / 6, lo), hi)
        c2y = min(max(p2[1] - (p3[1] - p1[1]) / 6, lo), hi)
        d += f" C {p1[0] + (p2[0] - p0[0]) / 6:.2f} {c1y:.2f} {p2[0] - (p3[0] - p1[0]) / 6:.2f} {c2y:.2f} {p2[0]:.2f} {p2[1]:.2f}"
    return d


def _scores_chart(d: Dict[str, Any], flt: str) -> str:
    """The latest evaluation of every scored badge, in order, as ONE smooth line over a soft gradient area (the value axis starts below the lowest score so the movement is
    visible), a dot per badge in its outcome colour (provisional = dashed ring), the pass mark as a dashed line and a tooltip per badge. Filtered by outcome."""
    if not d["scores"]:
        return _empty("No badge has been scored yet.")
    rows = [x for x in d["scores"] if flt == "all" or _score_kind(x) == flt][-MAX_BARS:]
    if not rows:
        return _empty("No badge matches this filter.")
    n = len(rows)
    lo = max(0, int(min(x["pct"] for x in rows) - 5) // 20 * 20)                 # 0, 20, 40, 60 or 80: four whole-number grid steps up to 100
    span = 100 - lo
    pos = lambda v: min(100.0, max(0.0, (v - lo) * 100 / span))                    # noqa: E731
    colour = {"passed": GREEN, "below": RED, "provisional": BLUE}
    grid = "".join(f'<i style="bottom:{p}%"><span>{_num(lo + span * p / 100)}</span></i>' for p in (0, 25, 50, 75, 100))
    ref = f'<div class="db-vb-mark" style="bottom:{pos(DEFAULT_PASS_MARK):.1f}%"><span>Pass {DEFAULT_PASS_MARK:g}%</span></div>' if lo <= DEFAULT_PASS_MARK else ""
    pts = [((i + 0.5) * 100 / n, 100 - pos(x["pct"])) for i, x in enumerate(rows)]
    shape = ""
    if n > 1:
        line = _smooth_path(pts)
        shape = (f'<path class="db-ac-area" d="{line} L {pts[-1][0]:.2f} 100 L {pts[0][0]:.2f} 100 Z" fill="url(#dbsc)"/><path class="db-ac-line" d="{line}" stroke="{BLUE}"/>')
    step = 1 if n <= 7 else (2 if n <= 14 else 3)                                  # label every 1st / 2nd / 3rd badge so the codes never collide
    cols, names = [], []
    for i, x in enumerate(rows):
        kind = _score_kind(x)
        tip = f'{x["code"]} - {x["title"]}\n{x["pct"]:g}% (pass mark {x["pass"]:g}%), attempt {x["attempt"]}{", provisional" if not x["final"] else ""}'
        cols.append(f'<div class="db-vb-col" tabindex="0" role="img" aria-label="{escape(tip.replace(chr(10), ", "), quote=True)}" data-tip="{escape(tip, quote=True)}">'
                    f'<i class="db-ac-dot{" is-prov" if kind == "provisional" else ""}" style="bottom:{pos(x["pct"]):.1f}%;--bc:{colour[kind]}"></i><em class="db-ac-val" style="bottom:{pos(x["pct"]):.1f}%">{x["pct"]:g}</em></div>')
        names.append(f'<span title="{escape(x["code"], quote=True)}">{escape(x["code"]) if i % step == 0 else ""}</span>')
    legend = _chips([("Passed", GREEN, ""), ("Below pass mark", RED, ""), ("Provisional (reviewer)", BLUE, "is-prov")])
    return (f'<div class="db-glass"><div class="db-vb has-titles is-area" role="group" aria-label="Score of each badge in percent"><div class="db-vb-yt" aria-hidden="true">Score (%)</div>'
            f'<div class="db-vb-plot"><div class="db-vb-grid" aria-hidden="true">{grid}</div>{ref}'
            f'<svg class="db-ac-svg" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="dbsc" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{BLUE}" stop-opacity="0.38"/><stop offset="1" stop-color="{BLUE}" stop-opacity="0.03"/></linearGradient></defs>{shape}</svg>'
            f'<div class="db-vb-cols">{"".join(cols)}</div></div><div class="db-vb-x">{"".join(names)}</div><div class="db-vb-xt" aria-hidden="true">Badge</div></div>{legend}</div>')


TREND_YTITLES = {"badges": "Badges (cumulative)", "points": "Points (cumulative)", "goals": "Goals (cumulative)", "%": "% of the maximum"}


def _trend_columns(trend: Dict[str, Any], colors: List[str], vmax: float) -> str:
    """The trend as grouped columns: one group per month of the cycle, one column per series, the value on top of each, a tooltip per month and the axes named. A month that
    has not begun keeps its place (dimmed label, no columns); a series without a value in a month (a gap) draws no column."""
    unit = trend["unit"]
    cols = []
    for i, m in enumerate(trend["months"]):
        lines = [m["full"] + {"now": " (this month)", "future": " (not started)", "sample": " (sample data)"}.get(m["state"], "")]
        bars = []
        for sr, color in zip(trend["series"], colors):
            v = sr["vals"][i]
            lines.append(f"{sr['name']}: {'-' if v is None else f'{_num(v)} {unit}'}")
            if v is not None:
                bars.append({"v": v, "color": color, "lbl": _num(v)})
        cols.append({"label": m["label"], "tip": "\n".join(lines), "cls": f'is-{m["state"]}', "bars": bars})
    return ('<div class="db-glass">' + _vbars(cols, vmax, f'{trend["title"]} by month of the cycle', xtitle="Month of the cycle", ytitle=TREND_YTITLES.get(unit, unit))
            + _chips([(sr["name"], color, "") for sr, color in zip(trend["series"], colors)]) + "</div>")


TREND_COLORS = {"all": (BLUE, GREEN), "learning": (BLUE, GREEN), "contribution": (AMBER, VIOLET)}          # the two series of a scope: set / submitted, then done / earned
INDEX_COLORS = {"RI": BLUE, "QI": AMBER, "PI": "#0891b2"}


def _trend_panel(d: Dict[str, Any], scope: str) -> str:
    """The panel beside the Cycle points chart, by scope: All = goals set / completed, Learning = the badges, Earning = the three indexes, Contribution = the contribution points."""
    tr = d["trend"]
    icon = "target" if scope == "all" else GOAL_KINDS[scope][1]
    if tr is None:
        return _panel("Goals progress", icon, _empty("No cycle is selected."))
    if not tr["series"]:
        return _panel(tr["title"], icon, _empty("This band has no Earning indexes this cycle."))
    if all(v is None for sr in tr["series"] for v in sr["vals"]):
        began = any(m["state"] != "future" for m in tr["months"])
        return _panel(tr["title"], icon, _empty("Nothing is recorded in this cycle yet." if began else "This cycle has not started yet."))
    top = max(v for sr in tr["series"] for v in sr["vals"] if v is not None)
    colors = [INDEX_COLORS[sr["key"]] for sr in tr["series"]] if scope == "earning" else list(TREND_COLORS[scope])
    return _panel(tr["title"], icon, _trend_columns(tr, colors, tr["vmax"] or _nice_max(top)))


# ------------------------------------------------------------------------------------------------------------------------------------------
# page: one screen
# ------------------------------------------------------------------------------------------------------------------------------------------
def _kpi_row(d: Dict[str, Any]) -> str:
    st, g = d["states"], d["goals"]
    avg = f"{d['avg_score']:g}%" if d["avg_score"] is not None else "&ndash;"
    review = st["in_review"]
    return '<div class="db-kpis is-5">' + "".join([
        _kpi("target", "Goal points", f"{g['points']}<small> / {g['possible']}</small>", "blue"),
        _kpi("award", "Badges earned", f"{st['earned']}<small> / {d['allocated']}</small>", "green"),
        _kpi("bar_chart", "Average score", avg, "violet"),
        _kpi("badge_check", "First-try passes", f"{d['first_attempt']}<small> / {st['earned']}</small>", "cyan"),
        _kpi("clock", "In review", str(review), "amber" if review else "slate"),
    ]) + "</div>"


def _month_chart(d: Dict[str, Any], scope: str) -> str:
    """Progress by month of the cycle: the share of the band's target reached by the end of each month. One bar per month for a single section, three grouped bars for All."""
    kinds = [k for k in GOAL_KINDS if scope in ("all", k) and (d["stars"].get(k) or {}).get("target")]
    if not kinds or not d["months"]:
        return _empty("This band has no point target for this selection.")
    if not any(v is not None for m in d["months"] for v in m["vals"].values()):
        return _empty("This cycle has not started yet.")
    single = len(kinds) == 1
    cols = []
    for m in d["months"]:
        lines = [m["full"] + {"now": " (this month)", "future": " (not started)", "sample": " (sample data)"}.get(m["state"], "")]
        bars = []
        for k in kinds:
            v = m["vals"].get(k)
            lines.append(f"{GOAL_KINDS[k][0]}: {'-' if v is None else f'{v}%'}")
            if v is not None:
                bars.append({"v": v, "color": GOAL_KINDS[k][2], "lbl": f"{v}%" if single else v})
        cols.append({"label": m["label"], "tip": "\n".join(lines), "cls": f'is-{m["state"]}', "bars": bars})
    legend = "" if single else _chips([(GOAL_KINDS[k][0], GOAL_KINDS[k][2], "") for k in kinds])
    return _vbars(cols, 100, "Share of the cycle target reached by the end of each month, in percent", axis=False) + legend


def _powers_list(d: Dict[str, Any]) -> str:
    """The three sections under the global gauge: name, percentage of the band's target and the points, one glass row each (a dash for a section the band does not count)."""
    rows = []
    for k, (label, _icon, color) in GOAL_KINDS.items():
        m = d["stars"].get(k) or {}
        if m.get("target"):
            pct, pts = f'{int(m.get("pct") or 0)}%', f'{min(int(m.get("actual") or 0), int(m["target"]))} / {int(m["target"])} pts'
        else:
            pct, pts = "&ndash;", "not counted"
        rows.append(f'<li style="--pc:{color}"><i class="db-pw-dot"></i><span class="db-pw-name">{label}</span><b>{pct}</b><small>{pts}</small></li>')
    return f'<ul class="db-pw" aria-label="Progress of each section">{"".join(rows)}</ul>'


def _scope_gauge(d: Dict[str, Any], store: Any, user: Any, scope: str) -> str:
    """All = the global Cycle progress gauge with its three sections underneath; one section = that section's own gauge."""
    if scope == "all":
        return f'{_cycle_gauge(store, user)}{_powers_list(d)}'
    return _point_gauge(d["stars"][scope], GOAL_KINDS[scope][0])


def _cycle_overview_panel(store: Any, user: Any) -> str:
    """All: the overall progress of the cycle on screen (the band-weighted result) and, as separate rows, the progress of its three sections: Learning and Earning (points out of the band's
    share; Earning from the indexes when the cycle has them) and Contribution (points earned / possible), each on the red -> green colour bar."""
    from starapp.cycle_progress import cycle_progress_for
    prog = cycle_progress_for(store, user)
    me = next(x for x in prog["slots"] if x["slot"] == prog["current"])
    lg, eg, cg, w = me["learning"], me["earning"], me["contribution"], me["weights"]
    share = lambda key, pct: (_num(round(w[key] * pct / 100, 1)), w[key], " pts")          # noqa: E731  a section's points out of the band's share, from its percentage
    rows = [("Learning", *share("learning", lg["pct"])),
            ("Earning", *((_num(eg["pts"]), eg["weight"], " pts") if "pts" in eg else share("earning", eg["pct"]))),
            ("Contribution", cg["points"], cg["possible"], " pts")]
    sub = " &middot; ".join(escape(x) for x in (me["cycle_name"] or me["label"], f'{me["band"]} {me["title"]}'.strip()) if x)
    return _panel("Overall cycle progress", "target", f'<div data-live-sync="progress">{_progress_block(f"{me["pct"]}%", sub, int(me["pct"]), rows)}</div>', "is-compact")


def _gauges_panel(d: Dict[str, Any], store: Any, user: Any, scope: str) -> str:
    """Cycle points: the month-by-month bar chart and, beside it, ONE gauge meter showing the same scope (All = the whole cycle's progress)."""
    extra = f"Extra points: {d['stars']['extra'].get('stars', 0)}" if scope == "all" else ""
    body = f'<div class="db-cp-wrap"><div class="db-cp"><div class="db-cp-chart">{_month_chart(d, scope)}</div><div class="db-cp-gauge">{_scope_gauge(d, store, user, scope)}</div></div></div>'
    return _panel("Cycle points", "points", body, hint=extra)


def render_cosmonaut_insights(d: Dict[str, Any], view: Optional[Dict[str, str]] = None, picker_html: str = "") -> str:
    """One screen of insight: the scope switch with the year / cycle dropdowns on the same line, the compact KPI row, the full-width Cycle points panel (monthly bar chart 2/3 + gauge 1/3) and two rows of bar charts / progress. The scope (All / Learning / Earning / Contribution) filters the gauges,
    the grouped-column trend panel (goals / badges / the three indexes / contribution points) and, beside it, All = the overall cycle progress with its three sections, Learning = the badge scores, Earning / Contribution = that section's progress. The name is hoisted into the top strip (app.py)."""
    from starapp.storage import store
    view = {**DASHBOARD_VIEW_DEFAULT, **(view or {})}
    user, scope = d["user"], view["scope"]
    if scope == "all":                                                          # the whole cycle: overall progress and each of the three sections
        left = _cycle_overview_panel(store, user)
    elif scope == "learning":                                                   # badges belong to Learning
        left = _panel("Badge scores", "analytics", _scores_chart(d, view["scores"]), head_extra=_seg("Show badges", "scores", SCORE_FILTERS, view["scores"]))
    else:
        left = _progress_panel(store, user, scope)
    goals = _trend_panel(d, scope)
    return (f'<div class="db-page is-fit"><h2 class="db-title">{escape(user.name)}</h2><div class="db-toolbar">{_seg("Show", "scope", SCOPES, scope)}<div class="db-toolbar-picker">{picker_html}</div></div>{_kpi_row(d)}'
            f'<div class="db-row">{_gauges_panel(d, store, user, scope)}</div><div class="db-row is-even">{left}{goals}</div></div>')
