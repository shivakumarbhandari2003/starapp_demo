"""
Drawing of the point metrics, shared by the Guardian cycle table and the cosmonaut Dashboard: the red -> yellow -> green gauge (a slim bar, an arrow under it
pointing at the position and a glass percentage pill under the arrow) and the Extra points cell. Styles: `.sm-*` in css/components.css.
"""
from html import escape
from typing import Any, Dict, Optional

from starapp.views_common import format_ist, get_icon


def star_color(pct: int) -> str:
    """The colour of the red -> yellow -> green ramp at `pct` (0 = red, 50 = yellow, 100 = green): the arrow and the pill take it so they match the bar."""
    stops = ((0, (239, 68, 68)), (25, (249, 115, 22)), (50, (250, 204, 21)), (75, (132, 204, 22)), (100, (34, 197, 94)))      # the stops of the bar's gradient
    p = max(0, min(100, pct))
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if p <= p1:
            t = (p - p0) / (p1 - p0)
            return "#%02x%02x%02x" % tuple(round(a + (b - a) * t) for a, b in zip(c0, c1))
    return "#22c55e"


def star_cell(m: Optional[Dict[str, Any]], label: str) -> str:
    """One KRA cell: `stars / target points`, then the gauge (a dash when the band has no target for this metric)."""
    if not m or not m.get("target"):
        return f'<div class="sm-cell is-na" title="{escape(label)} does not count for this band"><span class="sm-dash">&ndash;</span></div>'
    actual, target, pct = int(m.get("actual") or 0), int(m["target"]), int(m.get("pct") or 0)
    shown, extra = min(actual, target), max(0, actual - target)          # 80 points against a 65 target reads "65 / 65 points" + "+15 extra"
    over = " is-over" if extra else ""
    more = f'<i class="sm-over" title="{extra} points above the target">+{extra} extra</i>' if extra else ""
    return (f'<div class="sm-cell{over}" title="{escape(label)}: {actual} of {target} points ({pct}%)">'
            f'<div class="sm-nums"><b>{shown}</b><span>/ {target} points</span>{more}</div>'
            f'<div class="sm-gauge" role="img" aria-label="{escape(label)} {pct}%" style="--sm-c:{star_color(pct)}">'
            f'<div class="sm-bar"></div><s class="sm-arrow" style="left:{pct}%"></s>'
            f'<em class="sm-tag" style="left:{pct}%"><u></u>{pct}%</em></div></div>')


def extra_stars_cell(extra: Optional[Dict[str, int]]) -> str:
    """Extra points earned by reviewing (5 per badge review, 3 per cosmonaut whose project review ended with the badge earned) as a glass card:
    a gold point chip with the total, and one chip per source with its count and the points it brought."""
    e = extra or {}
    stars, br, pr = int(e.get("stars", 0)), int(e.get("badge_reviews", 0)), int(e.get("project_reviews", 0))
    if stars:
        chips = (f'<span class="sx-chip is-badge">{get_icon("award", 13)}<b>{br}</b><span>badge review{"" if br == 1 else "s"}</span><em>+{br * 5}</em></span>'
                 f'<span class="sx-chip is-project">{get_icon("clipboard", 13)}<b>{pr}</b><span>project{"" if pr == 1 else "s"}</span><em>+{pr * 3}</em></span>')
    else:
        chips = '<span class="sx-chip is-none"><span>No reviews yet</span></span>'
    return (f'<div class="sm-cell sx{"" if stars else " is-zero"}" title="Extra points: {stars} ({br} badge reviews x 5, {pr} cosmonauts x 3)">'
            f'<div class="sx-top"><span class="sx-ico">{get_icon("points", 15)}</span><div class="sx-num"><b>{stars}</b><span>points</span></div></div>'
            f'<div class="sx-chips">{chips}</div></div>')


def describe_star_events(store: Any, events: list) -> list:
    """Turns ledger rows into display items: {label, stars, at, kind}."""
    out = []
    for ev in events:
        b = store.get_badge(ev["badge_id"])
        who = store.get_user_by_id(ev["cosmonaut_id"]) if ev.get("cosmonaut_id") else None
        code = getattr(b, "code", ev["badge_id"])
        label = f"Reviewed {code}" if ev["kind"] == "badge_review" else f"{getattr(who, 'name', 'A cosmonaut')} earned {code}"
        out.append({"label": label, "stars": ev["stars"], "at": format_ist(ev["earned_at"], year=False) if ev.get("earned_at") else "", "kind": ev["kind"],
                    "badge": code, "badge_title": getattr(b, "title", "") or code, "who": getattr(who, "name", "") if who else ""})
    return out


def stars_tiles_html(st: Dict[str, Any]) -> str:
    """The cycle points of one person: Learning, Earning and Contribution on the gauge and the Extra points card."""
    weights = {k: st[k].get("target", 0) for k in ("learning", "earning", "contribution")}

    def tile(title: str, icon: str, weight: str, body: str) -> str:
        return (f'<div class="db-st"><div class="db-st-head"><span class="db-st-ico">{get_icon(icon, 16)}</span><span class="db-st-name">{title}</span>'
                f'<em>{weight}</em></div>{body}</div>')

    tiles = "".join([
        tile("Learning", "book", f'{weights["learning"]}%' if weights["learning"] else "&ndash;", star_cell(st["learning"], "Learning")),
        tile("Earning", "dollar", f'{weights["earning"]}%', star_cell(st["earning"], "Earning")),
        tile("Contribution", "users", f'{weights["contribution"]}%', star_cell(st["contribution"], "Contribution")),
        tile("Extra points", "award", "bonus", extra_stars_cell(st["extra"])),
    ])
    return f'<div class="db-sts">{tiles}</div>'


def render_cycle_progress(store: Any, user: Any) -> str:
    """'Cycle progress' of the cycle on screen: ONE bar, the same red -> green gauge as the point metrics, filled by the band's weighted result
    (Learning + Earning + Contribution, weights from the band's KRA row)."""
    from starapp.cycle_progress import cycle_progress_for
    prog = cycle_progress_for(store, user)
    me = next(s for s in prog["slots"] if s["slot"] == prog["current"])
    pct = int(me["pct"])
    sub = " &bull; ".join(escape(x) for x in (me["cycle_name"] or me["label"], f'{me["band"]} {me["title"]}'.strip()) if x)
    return (f'<section class="cpg" data-live-sync="cycle" aria-label="Cycle progress"><div class="cpg-head"><b>Cycle progress</b><span>{sub}</span></div>'
            f'<div class="sm-gauge cpg-gauge" role="img" aria-label="Cycle progress {pct}%" style="--sm-c:{star_color(pct)}">'
            f'<div class="sm-bar"></div><s class="sm-arrow" style="left:{pct}%"></s><em class="sm-tag" style="left:{pct}%"><u></u>{pct}%</em></div></section>')
