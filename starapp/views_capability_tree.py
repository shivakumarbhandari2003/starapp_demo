"""The Tree tab of the Badges page: a person's capabilities drawn as ONE tree (owner's design, docs/mockups/capabilities_motivation/capability_tree_glass.png).

Trunk = the person's band, the three main branches = the Powers (Tech, Domain, Leadership), every twig ends in a glass card with a capability. The data is the
same capability map as the Capabilities tab (`capabilities.build_capability_map`: only badges the Guardian certified count as earned), so the tree is redrawn from
the live data whenever the page renders: a badge approved today turns a locked card into an earned one (marked NEW for 14 days) and the Power's count moves.

Drawing: the roots, trunk, branches and twigs are ONE shape (a blurred union through an SVG filter, so every joint is a smooth fork, never a seam), painted with a
single bark gradient; the cards are plain SVG glass blocks laid out on fixed rows / columns so nothing overlaps."""
import datetime
import math
from html import escape
from typing import Any, Dict, List, Optional, Tuple

from starapp.band_criteria import BAND_LABELS, power_group
from starapp.clock import today_ist_iso

POWERS = ("Tech", "Domain", "Leadership")
COL = {"Tech": "#2563eb", "Domain": "#0e7490", "Leadership": "#7c3aed"}
SOFT = {"Tech": "#dbeafe", "Domain": "#cffafe", "Leadership": "#ede9fe"}
DEEP = {"Tech": "#1e40af", "Domain": "#155e75", "Leadership": "#5b21b6"}
ICON = {
    "Tech": '<path d="M16 18l6-6-6-6M8 6l-6 6 6 6"/>',
    "Domain": '<path d="M3 21h18M5 21V7l7-4 7 4v14M9 9h1M9 13h1M14 9h1M14 13h1"/>',
    "Leadership": '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
}
LOCK = '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>'

W = 1500                          # drawing width; the trunk stands at x = 750
CH = 42                           # card height
NEW_DAYS = 14                     # a capability earned in the last two weeks is marked NEW
MAX_LABEL = 18


# ----------------------------------------------------------------------------------------------------------------------------------------------- geometry
def _bez(c: Tuple, t: float) -> Tuple[float, float]:
    p0, p1, p2, p3 = c
    u = 1 - t
    return (u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
            u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1])


def _tang(c: Tuple, t: float) -> Tuple[float, float]:
    p0, p1, p2, p3 = c
    u = 1 - t
    dx = 3 * u * u * (p1[0] - p0[0]) + 6 * u * t * (p2[0] - p1[0]) + 3 * t * t * (p3[0] - p2[0])
    dy = 3 * u * u * (p1[1] - p0[1]) + 6 * u * t * (p2[1] - p1[1]) + 3 * t * t * (p3[1] - p2[1])
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def _tapered(c: Tuple, w0: float, w1: float, steps: int = 44, ease: float = 1.0) -> str:
    """A filled outline along a cubic curve whose width goes from w0 to w1 (a limb that thins out)."""
    left, right = [], []
    for i in range(steps + 1):
        t = i / steps
        x, y = _bez(c, t)
        tx, ty = _tang(c, t)
        w = (w0 + (w1 - w0) * (t ** ease)) / 2
        left.append((x - ty * w, y + tx * w))
        right.append((x + ty * w, y - tx * w))
    pts = left + right[::-1]
    return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + " Z"


_TECH = ((745, 664), (740, 585), (480, 585), (190, 425))
_BRANCH = {"Tech": _TECH, "Domain": tuple((W - x, y) for x, y in _TECH), "Leadership": ((750, 664), (750, 520), (750, 330), (750, 100))}


def _nearest_t(curve: Tuple, x: float) -> float:
    best, bt = 1e9, 0.0
    for k in range(401):
        t = k / 400
        d = abs(_bez(curve, t)[0] - x)
        if d < best:
            best, bt = d, t
    return bt


# ----------------------------------------------------------------------------------------------------------------------------------------------- data
def _label(name: str, limit: int = MAX_LABEL) -> str:
    return name if len(name) <= limit else name[:limit - 1].rstrip() + "…"


def collect(cmap: Dict[str, Any], today: Optional[str] = None) -> Dict[str, List[Dict[str, Any]]]:
    """{power: [capability, ...]} from the capability map: earned ones first, then the ones with only allotted (not yet earned) badges. 'Business' counts as Domain."""
    try:
        day = datetime.date.fromisoformat(today or today_ist_iso())
    except ValueError:
        day = datetime.date.today()
    out: Dict[str, Dict[str, Dict[str, Any]]] = {p: {} for p in POWERS}
    for pn in (cmap.get("root") or {}).get("children", []):
        power = power_group(pn.get("label"))
        if not power:
            continue
        for cn in pn.get("children", []):
            d = out[power].setdefault(cn["label"], {"name": cn["label"], "earned": 0, "pending": 0, "new": False})
            d["earned"] += int(cn.get("earned", 0))
            d["pending"] += int(cn.get("pending", 0))
            for sn in cn.get("children", []):
                for bn in sn.get("children", []):
                    b = bn.get("badge") or {}
                    if b.get("state") == "earned" and b.get("when"):
                        try:
                            if (day - datetime.date.fromisoformat(b["when"][:10])).days <= NEW_DAYS:
                                d["new"] = True
                        except ValueError:
                            pass
    return {p: sorted(out[p].values(), key=lambda d: (-d["earned"], -d["pending"], d["name"].lower())) for p in POWERS}


def _shown(power: str, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What fits on the tree: 5 cards per Power; one more would not fit, so the last slot says '+k more'. An empty Power gets a placeholder."""
    cap = 5
    if not items:
        return [{"name": "None yet", "earned": 0, "pending": 0, "new": False, "ghost": True}]
    if len(items) <= cap:
        return list(items)
    return list(items[:cap - 1]) + [{"name": f"+{len(items) - cap + 1} more", "earned": 0, "pending": 0, "new": False, "ghost": True, "more": True}]


def _width(item: Dict[str, Any]) -> float:
    return len(_label(item["name"], item.get("limit", MAX_LABEL))) * 7.6 + 98


def _layout(shown: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Fixed rows (Tech / Domain: one row above, one below the branch) and columns (Leadership: either side of the upright branch), so no two cards touch."""
    out: List[Dict[str, Any]] = []
    for power in ("Tech", "Domain"):
        items = shown[power]
        for row, (ytop, idxs, gap, near) in {"A": (380, (0, 2), 44, 690), "B": (650, (1, 3, 4), 26, 660)}.items():
            x = near if power == "Tech" else W - near
            row_items = [items[i] for i in idxs if i < len(items)]
            if sum(_width(d) for d in row_items) + gap * max(len(row_items) - 1, 0) > near - 235:      # would run into the Power card: shorten this row's names
                for d in row_items:
                    d["limit"] = 11
            for i in idxs:
                if i >= len(items):
                    continue
                w = _width(items[i])
                x0 = x - w if power == "Tech" else x
                out.append(dict(power=power, item=items[i], x=x0, y=ytop, w=w, anchor=(x0 + w / 2, ytop + CH if row == "A" else ytop), side="above" if row == "A" else "below"))
                x = x0 - gap if power == "Tech" else x0 + w + gap
    lead = shown["Leadership"]
    for i, cy in ((0, 150), (2, 240), (4, 330)):
        if i < len(lead):
            w = _width(lead[i])
            out.append(dict(power="Leadership", item=lead[i], x=660 - w, y=cy - CH / 2, w=w, anchor=(660, cy), side="left"))
    for i, cy in ((1, 195), (3, 285)):
        if i < len(lead):
            w = _width(lead[i])
            out.append(dict(power="Leadership", item=lead[i], x=840, y=cy - CH / 2, w=w, anchor=(840, cy), side="right"))
    return out


# ----------------------------------------------------------------------------------------------------------------------------------------------- drawing
def _glass(x: float, y: float, w: float, h: float, rx: float, off: bool = False) -> str:
    """A frosted-glass block: opaque base (a twig end never shows through), translucent gradient, hairline steel edge, white inner edge, top sheen, soft shadow."""
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{"#f2f6fb" if off else "#ffffff"}"/>'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="url(#{"ctGlassOff" if off else "ctGlass"})" stroke="rgba(122,150,190,{".38" if off else ".55"})" stroke-width="1.2" filter="url(#ctSoft)"/>'
            f'<rect x="{x + 1.6:.1f}" y="{y + 1.6:.1f}" width="{w - 3.2:.1f}" height="{h - 3.2:.1f}" rx="{rx - 1.5}" fill="none" stroke="#fff" stroke-opacity=".85" stroke-width="1"/>'
            f'<rect x="{x + 3:.1f}" y="{y + 3:.1f}" width="{w - 6:.1f}" height="{h * .42:.1f}" rx="{rx - 3}" fill="url(#ctSheen)" opacity=".7"/>')


def _card(c: Dict[str, Any]) -> str:
    item, power, x, y, w = c["item"], c["power"], c["x"], c["y"], c["w"]
    col, deep = COL[power], DEEP[power]
    cy = y + CH / 2
    name = escape(_label(item["name"], item.get("limit", MAX_LABEL)))
    earned = item["earned"] > 0 and not item.get("ghost")
    if earned:
        chip = str(item["earned"]) if item["earned"] < 100 else "99+"
        tip = f'{item["name"]}: {item["earned"]} badge{"s" if item["earned"] != 1 else ""} earned' + (f', {item["pending"]} on the way' if item["pending"] else "")
        s = (f'<g><title>{escape(tip)}</title>{_glass(x, y, w, CH, 14)}'
             f'<rect x="{x + 8:.1f}" y="{cy - 12:.1f}" width="32" height="24" rx="8" fill="{col}" fill-opacity=".13" stroke="{col}" stroke-opacity=".38" stroke-width="1"/>'
             f'<text x="{x + 24:.1f}" y="{cy + 4:.1f}" text-anchor="middle" font-size="11.5" font-weight="800" fill="{deep}">{chip}</text>'
             f'<text x="{x + 50:.1f}" y="{cy + 4.8:.1f}" font-size="13.5" font-weight="800" fill="#0f2747">{name}</text>'
             f'<circle cx="{x + w - 20:.1f}" cy="{cy:.1f}" r="10" fill="url(#ctOk)" stroke="#fff" stroke-width="1.6"/>'
             f'<path d="M{x + w - 25:.1f},{cy + .5:.1f} l3.6,3.7 l6.6,-7.5" stroke="#fff" stroke-width="2.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
        if item.get("new"):
            s += (f'<rect x="{x + w - 30:.1f}" y="{y - 12:.1f}" width="38" height="18" rx="9" fill="url(#ctOk)" stroke="#fff" stroke-width="1.4"/>'
                  f'<text x="{x + w - 11:.1f}" y="{y + .6:.1f}" text-anchor="middle" font-size="9.5" font-weight="800" fill="#fff">NEW</text>')
        return s + "</g>"
    tip = "No badge earned in this Power yet" if item.get("ghost") and not item.get("more") else (f'{item["name"]}: allotted, not earned yet' if not item.get("more") else "More capabilities: open the Capabilities tab")
    chip = "…" if item.get("more") else "–"
    icon = "" if item.get("more") else (f'<g transform="translate({x + w - 29:.1f},{cy - 9:.1f}) scale(.8)" stroke="#aebfd4" fill="none" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">{LOCK}</g>')
    return (f'<g><title>{escape(tip)}</title>{_glass(x, y, w, CH, 14, off=True)}'
            f'<rect x="{x + 8:.1f}" y="{cy - 12:.1f}" width="32" height="24" rx="8" fill="#dde6f1" fill-opacity=".7"/>'
            f'<text x="{x + 24:.1f}" y="{cy + 4:.1f}" text-anchor="middle" font-size="11.5" font-weight="800" fill="#9db0c7">{chip}</text>'
            f'<text x="{x + 50:.1f}" y="{cy + 4.8:.1f}" font-size="13.5" font-weight="800" fill="#9db0c7">{name}</text>{icon}</g>')


def _power_block(power: str, cx: float, cy: float, held: int, total: int) -> str:
    """The Power card at the tip of its main branch: gradient icon tile, name, count and a progress track."""
    w, h = 226, 78
    x, y = cx - w / 2, cy - h / 2
    frac = (held / total) if total else 0.0
    sub = f"{held} of {total} earned" if total else "Nothing earned yet"
    return (f'<g><title>{power}: {sub}</title>{_glass(x, y, w, h, 20)}'
            f'<rect x="{x + 14:.1f}" y="{y + 14:.1f}" width="50" height="50" rx="15" fill="url(#ctTile{power})" stroke="#fff" stroke-opacity=".8" stroke-width="1.4"/>'
            f'<g transform="translate({x + 26:.1f},{y + 26:.1f})" stroke="#fff" fill="none" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">{ICON[power]}</g>'
            f'<text x="{x + 76:.1f}" y="{y + 33:.1f}" font-size="21" font-weight="800" fill="#0f2747">{power}</text>'
            f'<text x="{x + 76:.1f}" y="{y + 51:.1f}" font-size="12.5" font-weight="700" fill="#3f5878">{sub}</text>'
            f'<rect x="{x + 76:.1f}" y="{y + 59:.1f}" width="{w - 94}" height="7" rx="3.5" fill="#d3e0f0" fill-opacity=".9"/>'
            f'<rect x="{x + 76:.1f}" y="{y + 59:.1f}" width="{(w - 94) * frac:.1f}" height="7" rx="3.5" fill="url(#ctTile{power})"/></g>')


_DEFS = (
    '<defs>'
    '<radialGradient id="ctGlow" cx="50%" cy="42%" r="60%"><stop offset="0" stop-color="#bfdbfe" stop-opacity=".7"/><stop offset="1" stop-color="#bfdbfe" stop-opacity="0"/></radialGradient>'
    '<linearGradient id="ctBark" gradientUnits="userSpaceOnUse" x1="0" y1="100" x2="0" y2="900"><stop offset="0" stop-color="#3a6fb8"/><stop offset=".5" stop-color="#1f4476"/><stop offset="1" stop-color="#0f2747"/></linearGradient>'
    '<filter id="ctGoo" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur in="SourceGraphic" stdDeviation="5" result="b"/>'
    '<feColorMatrix in="b" mode="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 24 -11"/></filter>'
    '<filter id="ctSoft" x="-20%" y="-30%" width="140%" height="190%"><feDropShadow dx="0" dy="3" stdDeviation="3" flood-color="#071629" flood-opacity=".16"/></filter>'
    '<filter id="ctBlur"><feGaussianBlur stdDeviation="30"/></filter>'
    '<linearGradient id="ctGlass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff" stop-opacity=".97"/><stop offset="1" stop-color="#e6f0fb" stop-opacity=".84"/></linearGradient>'
    '<linearGradient id="ctGlassOff" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f7fafd" stop-opacity=".82"/><stop offset="1" stop-color="#e9f0f8" stop-opacity=".62"/></linearGradient>'
    '<linearGradient id="ctSheen" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".85"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
    '<linearGradient id="ctOk" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4ade80"/><stop offset="1" stop-color="#10b981"/></linearGradient>'
    '<linearGradient id="ctTileTech" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#60a5fa"/><stop offset="1" stop-color="#1d4ed8"/></linearGradient>'
    '<linearGradient id="ctTileDomain" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#22d3ee"/><stop offset="1" stop-color="#0e7490"/></linearGradient>'
    '<linearGradient id="ctTileLeadership" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#a78bfa"/><stop offset="1" stop-color="#6d28d9"/></linearGradient>')


def _twig(c: Dict[str, Any]) -> str:
    """One twig, leaving its branch nearer the trunk than its card, sweeping out and running into the card's edge."""
    power, side = c["power"], c["side"]
    ax, ay = c["anchor"]
    if power == "Leadership":
        A = (750.0, ay + 34)
        sgn = -1 if side == "left" else 1
        end = (ax + sgn * 16, ay)
        c1 = (A[0] + sgn * 30, A[1] - 4)
        c2 = (end[0] - sgn * 46, end[1] + 22)
    else:
        curve = _BRANCH[power]
        lean = 70 if power == "Tech" else -70
        A = _bez(curve, _nearest_t(curve, ax + lean))
        up = side == "above"
        end = (ax, ay + (-16 if up else 16))
        dy = end[1] - A[1]
        out = -1 if power == "Tech" else 1
        c1 = (A[0] + out * 34, A[1] + dy * .12)
        c2 = (ax, end[1] - dy * .38)
    live = c["item"]["earned"] > 0 and not c["item"].get("ghost")
    return f'<path d="{_tapered((A, c1, c2, end), 24 if live else 17, 11 if live else 9, ease=.7)}"/>'


def _tree_svg(caps: Dict[str, List[Dict[str, Any]]], band: str, band_title: str) -> str:
    shown = {p: _shown(p, caps[p]) for p in POWERS}
    placed = _layout(shown)
    limbs = f'<path d="{_tapered(((750, 900), (738, 810), (762, 720), (750, 664)), 172, 74, ease=.8)}"/>'
    for c, w in ((((745, 872), (690, 888), (600, 882), (480, 902)), 38), (((755, 872), (810, 888), (900, 882), (1020, 902)), 38),
                 (((742, 878), (710, 896), (660, 900), (610, 912)), 24), (((758, 878), (790, 896), (840, 900), (890, 912)), 24)):
        limbs += f'<path d="{_tapered(c, w, 5)}"/>'
    for power, curve in _BRANCH.items():
        limbs += f'<path d="{_tapered(curve, 70 if power != "Leadership" else 62, 18, ease=.8)}"/>'
    limbs += "".join(_twig(c) for c in placed)
    s = _DEFS + f'<mask id="ctMask" maskUnits="userSpaceOnUse" x="-100" y="0" width="1700" height="960"><g filter="url(#ctGoo)" fill="#fff">{limbs}</g></mask></defs>'
    s += '<ellipse cx="750" cy="420" rx="640" ry="400" fill="url(#ctGlow)"/>'
    for power, (cx, cy, rx, ry) in {"Tech": (330, 480, 300, 190), "Domain": (1170, 480, 300, 190), "Leadership": (750, 200, 240, 160)}.items():
        s += f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="{COL[power]}" fill-opacity=".10" filter="url(#ctBlur)"/>'
    s += '<ellipse cx="750" cy="900" rx="430" ry="24" fill="#17345c" fill-opacity=".12"/><ellipse cx="750" cy="896" rx="260" ry="13" fill="#17345c" fill-opacity=".10"/>'
    s += '<rect x="-100" y="0" width="1700" height="960" fill="url(#ctBark)" mask="url(#ctMask)"/>'
    s += "".join(_card(c) for c in placed)
    for power, (cx, cy) in {"Tech": (115, 395), "Domain": (W - 115, 395), "Leadership": (750, 70)}.items():
        s += _power_block(power, cx, cy, sum(1 for d in caps[power] if d["earned"] > 0), len(caps[power]))
    s += (f'<text x="750" y="796" text-anchor="middle" font-size="58" font-weight="800" fill="#fff">{escape(band)}</text>'
          + (f'<text x="750" y="824" text-anchor="middle" font-size="12" font-weight="800" letter-spacing="1.6" fill="#e6f0fb">{escape(band_title.upper())}</text>' if band_title else ""))
    return s


def render_capability_tree(user: Any, cmap: Dict[str, Any]) -> str:
    """The Tree tab: the whole panel (title, legend, tree). `user` gives the band on the trunk; `cmap` is `capabilities.build_capability_map`."""
    caps = collect(cmap)
    band = str(getattr(user, "band", "") or "").upper() or "-"
    band_title = BAND_LABELS.get(band, {}).get("title", "")
    total = sum(1 for p in POWERS for d in caps[p] if d["earned"] > 0)
    label = f"Capability tree of {getattr(user, 'name', 'you')}: band {band}, {total} capabilit{'y' if total == 1 else 'ies'} earned."
    legend = ('<div class="ctree-legend"><span><i class="is-earned"></i>earned capability</span><span><i class="is-locked"></i>still to unlock</span>'
              '<span><i class="is-new"></i>new: just earned</span></div>')
    return (f'<section class="ctree" aria-label="Capability tree"><div class="ctree-top"><b>Your capability tree</b>'
            f'<span>Trunk = your band &middot; main branches = Powers &middot; twigs end in the capabilities you have earned</span>{legend}</div>'
            f'<div class="ctree-scroll"><svg class="ctree-svg" viewBox="-20 0 1540 940" role="img" aria-label="{escape(label)}">{_tree_svg(caps, band, band_title)}</svg></div></section>')
