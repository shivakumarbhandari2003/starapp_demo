"""
Cosmonaut "Badges" page = two tabs: Badges (the allotted badge cards) and Capabilities (this module: the expandable capability map).

The map is one nested <ul>/<li> tree drawn with CSS only (css/components.css, `.cap-*`) as an organisation chart: Powers on the first row, its powers on the next row,
then their capabilities, skills and badges, each row under its parent (on narrow screens the same tree is an indented top-to-bottom list). A node with children is a
<button>; js/bridge.js `toggleCapNode` opens / closes its branch and remembers it for the session. The renderer is generic: it draws whatever kind of node the data
holds, so new levels can be added later without touching the layout. Cards carry only a name (no codes, dates or descriptions).
"""
from html import escape
from typing import Any, Dict

from starapp.views_common import get_icon

_TONE = {"Domain": "violet", "Tech": "blue", "Leadership": "amber"}
_POWER_ICON = {"Domain": "compass", "Tech": "code", "Leadership": "flag"}
_KIND_ICON = {"root": "network", "power": "layers", "capability": "layers", "skill": "target", "badge": "award"}


def _plural(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def render_badges_tabs(active: str, n_badges: int, n_skills: int) -> str:
    tabs = []
    for key, label, icon, n, tip in (("badges", "Badges", "award", n_badges, "badges allotted"), ("capabilities", "Capabilities", "network", n_skills, "skills earned")):
        tabs.append(
            f'<button type="button" class="gl-tab{" is-active" if key == active else ""}" role="tab" aria-selected="{"true" if key == active else "false"}" '
            f'onclick="window.StarAppBridge.dispatchAction(\'select_badges_tab\', \'{key}\')">'
            f'<span class="gl-tab-ico">{get_icon(icon, 18)}</span><span class="gl-tab-lbl">{label}</span>'
            f'<span class="gl-tab-count" title="{n} {tip}">{n}</span></button>')
    return f'<div class="gl-tabs" role="tablist" aria-label="Badge sections">{"".join(tabs)}</div>'


def _counts(node: Dict[str, Any]) -> str:
    e, p = node["earned"], node["pending"]
    out = f'<span class="cap-count" title="{_plural(e, "badge")} earned">{e}</span>' if e else ""
    if p:
        out += f'<span class="cap-count is-pending" title="{_plural(p, "badge")} on the way">+{p}</span>'
    return f'<span class="cap-counts">{out}</span>' if out else ""


def _node_html(node: Dict[str, Any], tone: str) -> str:
    kind = node["kind"]
    if kind == "power":
        tone = _TONE.get(node["label"], "teal")
    earned_state = node["badge"]["state"] == "earned" if kind == "badge" else bool(node["earned"])
    cls = f"cap-item kind-{kind} tone-{tone} {'is-earned' if earned_state else 'is-pending'}"
    label = escape(node["label"])
    if kind == "badge":
        b = node["badge"]
        state_txt = "Earned" if b["state"] == "earned" else escape(b["label"])
        ico = get_icon("award" if b["state"] == "earned" else "clock", 16)
        return (f'<li class="{cls}" data-cap="{escape(node["id"])}">'
                f'<button type="button" class="cap-node cap-badge" title="{label} - {state_txt}" '
                f'onclick="window.StarAppBridge.dispatchAction(\'open_cosmonaut_badge_page\', \'{escape(b["id"])}\')">'
                f'<span class="cap-ico">{ico}</span><span class="cap-txt"><b>{label}</b></span></button></li>')
    total = node["earned"] + node["pending"]
    pct = int(round(100 * node["earned"] / total)) if total else 0
    icon = _POWER_ICON.get(node["label"], "layers") if kind == "power" else _KIND_ICON.get(kind, "layers")
    bar = f'<span class="cap-meter" title="{node["earned"]} of {total} earned"><i style="width:{pct}%"></i></span>' if kind in ("capability", "skill") and total else ""
    extra = _counts(node) if kind == "power" else bar
    inner = (f'<span class="cap-ico">{get_icon(icon, 19 if kind in ("root", "power") else 16)}</span>'
             f'<span class="cap-txt"><b>{label}</b>{extra}</span>')
    kids = node["children"]
    if not kids:
        return f'<li class="{cls}" data-cap="{escape(node["id"])}"><div class="cap-node">{inner}</div></li>'
    children = "".join(_node_html(c, tone) for c in kids)
    return (f'<li class="{cls}" data-cap="{escape(node["id"])}">'
            f'<button type="button" class="cap-node" aria-expanded="false" onclick="window.StarAppBridge.toggleCapNode(this)">{inner}'
            f'<span class="cap-chev">{get_icon("chevron_right", 14)}</span></button>'
            f'<ul class="cap-branch">{children}</ul></li>')


def render_capability_map(cmap: Dict[str, Any], name: str = "", user_id: str = "") -> str:
    s = cmap["summary"]
    if cmap["empty"]:
        return (f'<section class="cap-empty liquid-glass-card">{get_icon("network", 30)}<h3>Your capability map starts with your first badge</h3>'
                f'<p>When the Guardian allots a badge to you, the power, capability and skill it belongs to appear here. Earn the badge and the branch lights up.</p></section>')
    chips = "".join(
        f'<div class="cap-stat"><b>{n}</b><span>{lbl}</span></div>' for n, lbl in (
            (s["badges_earned"], "Badge earned" if s["badges_earned"] == 1 else "Badges earned"), (s["skills"], "Skill" if s["skills"] == 1 else "Skills"),
            (s["capabilities"], "Capability" if s["capabilities"] == 1 else "Capabilities"), (s["powers"], "Power" if s["powers"] == 1 else "Powers"),
            (s["badges_pending"], "On the way")))
    root_html = _node_html(cmap["root"], "blue")
    return f"""
    <section class="cap-hero" aria-label="Capability summary">
        <div class="cap-hero-txt"><div class="cap-hero-title" role="heading" aria-level="3">{escape(name + "'s" if name else "Your")} capability map</div>
            <p>Tap a node to open what is inside it.</p></div>
        <div class="cap-stats">{chips}</div>
    </section>
    <section class="cap-canvas liquid-glass-card" aria-label="Capability tree">
        <div class="cap-legend"><span class="cap-key is-earned"><i></i>Earned</span><span class="cap-key is-pending"><i></i>Allotted, to be earned</span><span class="cap-scroll-hint">Scroll sideways to see every branch</span></div>
        <div class="cap-tree" data-user="{escape(user_id)}"><div class="cap-tree-in"><ul class="cap-branch is-root">{root_html}</ul></div></div>
    </section>"""


def render_previous_cycle_section(grid_html: str, n: int) -> str:
    """Badges of a closed cycle that were not completed and moved on into this one (starapp/carry_forward.py): a section inside the Badges tab."""
    return (f'<section class="cap-prev" aria-label="Previous cycle badges"><h3 class="cap-prev-title">{get_icon("clock", 17)}<span>Previous cycle badges</span>'
            f'<span class="gl-tab-count" title="{n} not completed in a closed cycle">{n}</span></h3>{grid_html}</section>')


def render_badges_page(active_tab: str, n_badges: int, cmap: Dict[str, Any], badges_html: str, name: str = "", user_id: str = "", progress_html: str = "") -> str:
    body = badges_html if active_tab == "badges" else render_capability_map(cmap, name, user_id)
    return (f'<div class="gl-page cap-page"><h2 class="gl-page-title">Badges</h2>'
            f'{progress_html}'
            f'{render_badges_tabs(active_tab, n_badges, cmap["summary"]["skills"])}'
            f'<div class="cap-body" role="tabpanel">{body}</div></div>')
