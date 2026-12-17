"""HTML of the Earning indexes: the BU Head's Revenue Index page, and (Set Goals / Direct Reports > Earning) the three fixed KPI cards with the window of the
chosen index. Styles: `.ei-*` in css/components.css; the red -> yellow -> green gauge is the Dashboard's `.sm-*` one."""
from __future__ import annotations

import datetime as _dt
from html import escape
from typing import Any, Dict, List, Optional

from starapp import earning_index as ei
from starapp.star_ui import star_color
from starapp.views_common import format_ist, get_icon

D = "window.StarAppBridge.dispatchAction"
_KPI_ICON = {"RI": "bar_chart", "QI": "badge_check", "PI": "gauge"}


def _n(v: Optional[float], digits: int = 2) -> str:
    return "&ndash;" if v is None else f"{v:.{digits}f}".rstrip("0").rstrip(".") if digits else str(int(v))


def _pts(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".") if v % 1 else str(int(v))


def gauge(pts: float, weight: int, label: str, note: str = "") -> str:
    """The Dashboard's red -> green gauge for one index: points earned out of the band's share, the arrow and the percentage under it."""
    pct = int(round(min(1.0, pts / weight) * 100)) if weight else 0
    return (f'<div class="ei-gauge" title="{escape(label)}: {_pts(pts)} of {weight} ({pct}%)">'
            f'<div class="sm-nums"><b>{_pts(pts)}</b><span>/ {weight} points</span>{note}</div>'
            f'<div class="sm-gauge" role="img" aria-label="{escape(label)} {pct}%" style="--sm-c:{star_color(pct)};--p:{pct}%">'
            f'<div class="sm-bar"></div><s class="sm-arrow" style="left:{pct}%"></s>'
            f'<em class="sm-tag" style="left:{pct}%"><u></u>{pct}%</em></div></div>')


def _ri_summary_line(ri: Dict[str, Any], prog: Dict[str, Any]) -> str:
    if ri.get("target") is None:
        return "No target set yet."
    if prog["avg"] is None:
        return f"Target {_n(ri['target'])}. No monthly value yet."
    return f"Average {_n(prog['avg'])} of target {_n(ri['target'])} over {prog['months']} month{'s' if prog['months'] != 1 else ''}."


# ------------------------------------------------------------------ BU Head page
def _pbar(pct: int) -> str:
    """The compact red -> green bar of a table cell: the marker sits at the percentage."""
    return f'<div class="ei-pbar" style="--c:{star_color(pct)}" role="img" aria-label="{pct}%"><i style="left:{pct}%"></i></div>'


def render_bu_ri_page(bu_head: Any, people: List[Dict[str, Any]], conn: Any, cycle: Any, today: str, editable: bool, selected: str = "") -> str:
    """The BU Head's page as a month matrix: one row per mapped person - the fixed RI target (shown locked, an Edit button unlocks it), six month cells coloured
    by how close the month's RI is to the target (click a cell to calculate / recalculate that month) and the progress on the band's RI share."""
    num = ei.bu_number(bu_head.id)
    if cycle is None:
        return '<div class="gl-empty"><div class="gl-empty-title">No running cycle</div></div>'
    months = ei.cycle_months(cycle.start_date, cycle.end_date)
    t = ei.effective_today(cycle.start_date, cycle.end_date, today)
    with_ri = [p for p in people if ei.weights(p["band"])["RI"]]
    targets_set = sum(1 for p in with_ri if ei.get_ri(conn, cycle.id, p["id"])["target"] is not None)
    head = ('<div class="ei-tr ei-th"><span>Person</span><span>Fixed RI</span>' + "".join(f'<span class="ei-c">{escape(m["label"])}</span>' for m in months) + '<span class="ei-r">Progress</span></div>')
    rows = []
    for p in people:
        w = ei.weights(p["band"])["RI"]
        who = f'<div class="ei-who"><span class="dr-card-txt"><b>{escape(p["name"])}</b><small>{escape(p["band"])} &middot; {escape(p["role"])}</small></span></div>'
        if not w:
            rows.append(f'<div class="ei-tr">{who}<span class="ei-na">{escape(p["band"])} has no Revenue Index.</span></div>')
            continue
        ri = ei.get_ri(conn, cycle.id, p["id"])
        prog = ei.ri_progress(ri, w)
        pct = int(round(prog["ratio"] * 100))
        target = ri["target"]
        dis = "" if editable else " disabled"
        # the fixed RI: locked value + Edit; empty -> straight in edit mode
        tv = "" if target is None else format(target, "g")
        save = (f"event.preventDefault();{D}('bu_save_ri',JSON.stringify({{cosmonaut_id:'{escape(p['id'])}',target:this.elements['t'].value}}));")
        tcell = (f'<form class="ei-tf{" is-editing" if target is None else ""}" data-orig="{tv}" onsubmit="{save}">'
                 f'<b class="ei-tv">{tv or "&ndash;"}</b>'
                 f'<input class="liquid-glass-control ei-tin" name="t" type="number" step="0.01" min="{ei.RI_MIN:g}" max="{ei.RI_MAX:g}" inputmode="decimal" value="{tv}" placeholder="{ei.RI_MIN:g}-{ei.RI_MAX:g}" aria-label="RI target of {escape(p["name"])}"{dis}>'
                 f'<button type="button" class="ei-ib ei-tedit" aria-label="Edit the RI target" title="Edit"{dis} onclick="window.StarAppBridge.buEditTarget(this)">{get_icon("edit", 14)}</button>'
                 f'<button type="submit" class="ei-ib ei-tsave" aria-label="Save the RI target" title="Save"{dis}>{get_icon("check", 14)}</button>'
                 f'<button type="button" class="ei-ib ei-tcancel" aria-label="Cancel" title="Cancel" onclick="window.StarAppBridge.buCancelTarget(this)">{get_icon("x", 14)}</button></form>')
        cells, first_empty = [], True
        for m in months:
            v = ri["values"].get(m["no"])
            open_calc = f"{D}('bu_open_calc', JSON.stringify({{value:'{escape(p['id'])}', month:{m['no']}}}))"
            if v is not None:
                c = star_color(int(min(1.0, v / target) * 100)) if target else "#9db7d5"
                e_s = ri["inputs"].get(m["no"])
                tip = f"Earning {e_s[0]:,.0f} / Salary {e_s[1]:,.0f}. Click to recalculate." if e_s else "Click to recalculate."
                cells.append(f'<button type="button" class="ei-hc is-done" data-m="{escape(m["label"])}" style="background:{c}26;border-color:{c}80" title="{escape(tip)}"{dis} onclick="{open_calc}">{v:g}</button>' if editable
                             else f'<span class="ei-hc is-done" data-m="{escape(m["label"])}" style="background:{c}26;border-color:{c}80">{v:g}</span>')
            elif editable:                                     # every month of a running cycle can be calculated, in any order
                cells.append(f'<button type="button" class="ei-hc is-add" data-m="{escape(m["label"])}" title="Calculate {escape(m["label"])}" onclick="{open_calc}">{get_icon("plus", 13)}{"<span>Calculate</span>" if first_empty else ""}</button>')
                first_empty = False
            else:
                cells.append(f'<span class="ei-hc is-lock" data-m="{escape(m["label"])}">&ndash;</span>')
        rows.append(f'<div class="ei-tr">{who}{tcell}{"".join(cells)}'
                    f'<div class="ei-pg">{gauge(prog["pts"], w, "Revenue Index")}</div></div>')
    cname = escape(getattr(cycle, "name", "") or "")
    return f"""
    <div class="ei-page">
        <h2 class="gl-page-title">Revenue Index</h2>
        <div class="ei-bar">
            <span class="dr-stat"><b>BU {num}</b> {escape(bu_head.name)}</span>
            <span class="dr-stat"><b>{len(people)}</b> people</span>
            <span class="dr-stat{" is-wait" if targets_set < len(with_ri) else ""}"><b>{targets_set}/{len(with_ri)}</b> targets set</span>
            <span class="dr-stat ei-cycle">{cname}</span>
        </div>
        <div class="ei-tbl"><div class="ei-tbl-in">{head}{"".join(rows)}</div></div>
    </div>"""


def render_bu_calc_modal(people: List[Dict[str, Any]], selected_id: str, cycle: Any, conn: Any, today: str, month: int = 0) -> str:
    """The Calculate window of a BU Head: the Guardian's Earning calculator (Person, Month, Earning, Salary / month -> Earning / Salary) with ONLY the BU Head's
    mapped people in the list, the person's fixed RI target shown beside it and a live preview of the result. Calculate stores the result as that person's
    Revenue Index of that month (`bu_calc_ri`)."""
    t = ei.effective_today(cycle.start_date, cycle.end_date, today)
    months = ei.cycle_months(cycle.start_date, cycle.end_date)
    cands = [p for p in people if ei.weights(p["band"])["RI"]]
    popts = ""
    for p in cands:
        tg = ei.get_ri(conn, cycle.id, p["id"])["target"]
        popts += (f'<option value="{escape(p["id"])}" data-target="{"" if tg is None else format(tg, "g")}"{" selected" if p["id"] == selected_id else ""}>'
                  f'{escape(p["name"])} ({escape(p["band"])})</option>')
    first = next((p for p in cands if p["id"] == selected_id), cands[0] if cands else None)
    tg0 = ei.get_ri(conn, cycle.id, first["id"])["target"] if first else None
    mopts = "".join(f'<option value="{m["no"]}"{" selected" if m["no"] == month else ""}>{escape(m["label"])}</option>' for m in months)
    return f"""
    <div class="sd-wrap"><div class="ea ea-modal" id="earning-calc" data-ri-min="{ei.RI_MIN:g}" data-ri-max="{ei.RI_MAX:g}">
        <section class="ea-card" aria-label="Revenue Index calculator">
            <div class="ea-grid">
                <div class="liquid-form-group">
                    <label class="liquid-form-label" for="ea-person">Person</label>
                    <div class="liquid-select-wrapper"><select id="ea-person" class="liquid-glass-control liquid-glass-select" required onchange="window.StarAppBridge.buCalcRefresh()">{popts}</select></div>
                </div>
                <div class="liquid-form-group">
                    <label class="liquid-form-label" for="ea-month">Month <em>{escape(getattr(cycle, "name", "") or "")}</em></label>
                    <div class="liquid-select-wrapper"><select id="ea-month" class="liquid-glass-control liquid-glass-select" onchange="window.StarAppBridge.buCalcRefresh()"><option value="">Select a month</option>{mopts}</select></div>
                </div>
                <div class="liquid-form-group">
                    <label class="liquid-form-label" for="ea-earning">Earning</label>
                    <input id="ea-earning" class="liquid-glass-control" type="text" inputmode="decimal" autocomplete="off" placeholder="Enter the earning value" oninput="window.StarAppBridge.buCalcRefresh()">
                </div>
                <div class="liquid-form-group">
                    <label class="liquid-form-label" for="ea-salary">Salary / month</label>
                    <input id="ea-salary" class="liquid-glass-control" type="text" inputmode="decimal" autocomplete="off" placeholder="Enter the salary per month" oninput="window.StarAppBridge.buCalcRefresh()">
                </div>
            </div>
            <div class="ei-calcinfo">
                <div class="ei-ci"><span>Fixed RI target</span><b id="ea-target">{"&ndash;" if tg0 is None else format(tg0, "g")}</b></div>
                <div class="ei-ci"><span>Earning &divide; Salary</span><b id="ea-live">&ndash;</b></div>
                <div class="ei-ci"><span>Of the target</span><b id="ea-live-pct">&ndash;</b></div>
            </div>
            <p class="ei-note">The result is saved as the person's Revenue Index of that month (between {ei.RI_MIN:g} and {ei.RI_MAX:g}). Calculating a month again replaces it.</p>
            <div class="ea-actions">
                <p class="ea-error" id="ea-error" role="alert" hidden></p>
                <button type="button" class="btn-metal ea-calc" onclick="window.StarAppBridge.buCalculate()">{get_icon("analytics", 16)}<span>Calculate</span></button>
            </div>
        </section>
    </div></div>"""


# ------------------------------------------------------------------ Earning tab: the three fixed KPI cards + the window of the chosen index
uses_indexes = ei.uses_indexes


def _pill(text: str, cls: str = "") -> str:
    return f'<span class="dr-pill {cls}">{text}</span>'


def _d_short(d: _dt.date) -> str:
    return d.strftime("%d %b")


def _gauge_only(pct: int, label: str) -> str:
    """The dashboard gauge (red -> green bar, arrow, % tag under it) without any text beside it."""
    return (f'<span class="sm-gauge" role="img" aria-label="{escape(label)} {pct}%" style="--sm-c:{star_color(pct)}">'
            f'<span class="sm-bar"></span><s class="sm-arrow" style="left:{pct}%"></s><em class="sm-tag" style="left:{pct}%"><u></u>{pct}%</em></span>')


def _bar(pts: float, weight: int, label: str) -> str:
    """Earned / weightage ("25.3 / 30 points") and the dashboard gauge at ONE fixed width: the three index rows of the list use it, so their bars line up
    (same width, same right edge)."""
    pct = int(round(min(1.0, pts / weight) * 100)) if weight else 0
    return f'<span class="ei-nums"><b>{_pts(pts)}</b> / {weight} points</span><span class="ei-g">{_gauge_only(pct, label)}</span>'


def _kpi_cards(items: List[Dict[str, Any]], action: str) -> str:
    """The list view: the KPIs as a connected-dot tree, one slim row per KPI - its name, earned / weightage, the small bar and an arrow. Clicking a row opens that index on its own page."""
    rows = []
    for it in items:
        k = it["key"]
        pct = int(round(min(1.0, it["pts"] / it["weight"]) * 100)) if it["weight"] else 0
        rows.append(
            f'<div class="asm-tree-cosmo-branch"><span class="asm-elbow" aria-hidden="true"></span>'
            f'<button type="button" class="ei-kpi" onclick="{D}(\'{action}\', JSON.stringify({{value:\'{k}\'}}))" aria-label="Open {escape(ei.INDEX_LABELS[k])}" title="{escape(ei.INDEX_LABELS[k])}: {_pts(it["pts"])} of {it["weight"]} ({pct}%)">'
            f'<span class="ei-kpi-ico">{get_icon(_KPI_ICON[k], 24)}</span>'
            f'<span class="ei-kpi-txt"><b>{ei.INDEX_LABELS[k]}</b></span>'
            f'{_bar(it["pts"], it["weight"], ei.INDEX_LABELS[k])}'
            f'<span class="ei-kpi-go">{get_icon("chevron_right", 18)}</span></button></div>')
    # the connected-dot tree of the Reviewer Requests / Assessment pages: one line down the left, an elbow and a dot into each index
    return f'<div class="ei-kpis rv-tree is-flat"><div class="asm-tree-cosmo-list ei-tree">{"".join(rows)}</div></div>'


def _detail_top(icon: str, title: str, right: str, actions: str = "") -> str:
    """The top of an opened index: just the points (and the Productivity Index's Pie chart / Rating buttons) at the right - the name of the index is already in the
    breadcrumb of the top strip ("Set Goals > Earning Goals > Quality Index"), so it is not repeated here. The year / cycle are chosen on the main Set Goals / Direct
    Reports page, not again on every index."""
    bar = (f'<div class="ei-headbar is-row">{actions}<div class="ei-hb-col">{right}</div></div>' if actions else f'<div class="ei-headbar">{right}</div>')
    return f'<div class="ei-top is-slim"><h3 class="ei-sr-title">{escape(title)}</h3>{bar}</div>'


def _head(icon: str, title: str, right: str = "", tip: str = "") -> str:
    """The panel heading: icon + title at the top left, `right` (the stars, with the Active / Closed chip under them) at the top right. An opened index has
    no Back arrow of its own: the universal Back button of the top bar closes it (controller `go_back`)."""
    right_html = f'<div class="ei-headbar" title="{escape(tip)}">{right}</div>' if right else ""
    return (f'<div class="gl-panel-head ei-head"><span class="gl-panel-ico">{get_icon(icon, 18)}</span>'
            f'<div class="gl-panel-txt ei-ttl"><div class="gl-panel-title" role="heading" aria-level="3">{escape(title)}</div></div>{right_html}</div>')


def _ri_status(v: Optional[float], target: Optional[float]) -> str:
    if v is None:
        return '<span class="eir-pill is-off">Not entered yet</span>'
    if not target:
        return '<span class="eir-pill">Target not set</span>'
    pct = v / target * 100
    return ('<span class="eir-pill is-ok">On track</span>' if pct >= 90 else
            '<span class="eir-pill is-near">Slightly below target</span>' if pct >= 70 else '<span class="eir-pill is-low">Below target</span>')


def _ri_window(conn: Any, person: Any, cycle: Any, prog: Dict[str, Any], names: Dict[str, str]) -> str:
    """The Revenue Index page: the gauge + the key figures in a left column and the month table (value, difference from the target, progress, status) on the right."""
    ri = ei.get_ri(conn, cycle.id, person.id)
    months = ei.cycle_months(cycle.start_date, cycle.end_date)
    target, avg = ri["target"], prog["avg"]
    pct = int(round(prog["pts"] / prog["weight"] * 100)) if prog["weight"] else 0
    gap = "&ndash;" if (avg is None or target is None) else f"{avg - target:+.2f}".replace("-", "&minus;")
    kv = (f'<div class="eir-kv"><span>Fixed RI target</span><b>{_n(target)}</b></div><div class="eir-kv"><span>Average so far</span><b>{_n(avg)}</b></div>'
          f'<div class="eir-kv"><span>Gap to target</span><b>{gap}</b></div><div class="eir-kv"><span>Months entered</span><b>{prog["months"]} / {len(months)}</b></div>')
    rows = []
    for m in months:
        v = ri["values"].get(m["no"])
        if v is None:
            rows.append(f'<tr><td class="eir-m">{escape(m["label"])}</td><td>&ndash;</td><td>&ndash;</td><td><span class="eir-track"></span></td><td>{_ri_status(None, target)}</td></tr>')
            continue
        mp = int(round(min(1.0, v / target) * 100)) if target else 0
        diff = "&ndash;" if not target else f"{v - target:+.2f}".replace("-", "&minus;")
        rows.append(f'<tr><td class="eir-m">{escape(m["label"])}</td><td class="eir-v">{v:g}</td><td>{diff}</td>'
                    f'<td><span class="eir-track"><i style="width:{mp}%;background:{star_color(mp)}"></i></span><em>{mp}%</em></td><td>{_ri_status(v, target)}</td></tr>')
    return f"""
        <div class="eir">
            <div class="eir-side"><div class="eir-card"><div class="eir-lbl">Progress</div><div class="eir-gauge">{_gauge_only(pct, "Revenue Index")}</div></div>
                <div class="eir-card">{kv}</div></div>
            <div class="eir-card eir-tcard"><table class="eir-tbl"><thead><tr><th>Month</th><th>RI value</th><th>Vs target</th><th>Progress</th><th>Status</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
        </div>"""


def _qi_short(iso: Any) -> str:
    """'2026-07-14T10:42:00+00:00' -> '14 Jul' (IST); '' when empty."""
    return format_ist(iso, year=False).split(",")[0] if iso else ""


def _qi_ring(v: int, size: int = 66) -> str:
    """The score as a ring with the number inside (navy on a pale track)."""
    r = size / 2 - 7
    c = 2 * 3.14159 * r
    return (f'<svg class="qi-ring" width="{size}" height="{size}" viewBox="0 0 {size} {size}" role="img" aria-label="{v} out of {ei.RATING_MAX}">'
            f'<circle cx="{size / 2}" cy="{size / 2}" r="{r}" fill="none" stroke="#dbe7f5" stroke-width="7"/>'
            f'<circle cx="{size / 2}" cy="{size / 2}" r="{r}" fill="none" stroke="#17345c" stroke-width="7" stroke-linecap="round" stroke-dasharray="{c * v / ei.RATING_MAX:.1f} {c:.1f}" '
            f'transform="rotate(-90 {size / 2} {size / 2})"/><text x="50%" y="53%" text-anchor="middle" dominant-baseline="middle" font-family="var(--font-family-mono)" '
            f'font-weight="800" font-size="{size * 0.3:.0f}" fill="#071629">{v}</text></svg>')


def _qi_group(icon: str, title: str, right: str, body: str, grow: bool = False) -> str:
    """A field group: a tinted title bar (icon, title, a note at the right) over its content. `grow`: the one group of the card that takes the spare height."""
    return (f'<section class="qi-fg{" is-grow" if grow else ""}"><div class="qi-fh">{get_icon(icon, 14)}<span>{title}</span><span class="qi-fr">{right}</span></div>'
            f'<div class="qi-fb">{body}</div></section>')


def _qi_file_card(sub: Dict[str, Any]) -> str:
    ext = (sub["file_name"].rsplit(".", 1)[-1] if "." in sub["file_name"] else "file")[:4].upper()
    return (f'<div class="qi-file"><span class="qi-ft">{get_icon("file_text", 20)}</span><div class="qi-fi"><b title="{escape(sub["file_name"])}">{escape(sub["file_name"])}</b>'
            f'<span>{ext} &middot; sent {_qi_short(sub["submitted_at"])}</span></div>'
            f'<button type="button" class="qi-view" onclick="{D}(\'open_qi_file\', JSON.stringify({{value:\'{escape(sub["id"])}\'}}))">{get_icon("eye", 14)}<span>View</span></button></div>')


def _qi_dropzone(k: int, replace: bool) -> str:
    hint = "Choose a new file to replace it" if replace else "PDF, image, DOC or ZIP &middot; 5 MB max"
    return (f'<label class="qi-dz" ondragover="event.preventDefault(); this.classList.add(\'is-over\')" ondragleave="this.classList.remove(\'is-over\')" '
            f'ondrop="window.StarAppBridge.qiDrop(event, {k})">'
            f'<input id="qi-file-{k}" type="file" accept="image/*,.pdf,.doc,.docx,.txt,.zip" onchange="window.StarAppBridge.qiPick(this)">'
            f'<span class="qi-dzi">{get_icon("upload", 22)}</span><span class="qi-dzt"><b>Drop a file or browse</b><small class="qi-dzn" data-empty="{hint}">{hint}</small></span>'
            f'<span class="qi-dzb">{get_icon("paperclip", 14)}<span>Browse</span></span></label>')


def _qi_rate_form(sub: Dict[str, Any], k: int, hidden: bool = False) -> str:
    """The reporting manager's rating: a 1-10 scale to pick and a justification note; the footer's button saves both together (picking a number saves nothing)."""
    cur = sub.get("rating")
    chips = "".join(f'<button type="button" class="ei-rate{" is-on" if cur == n else ""}" aria-pressed="{"true" if cur == n else "false"}" '
                    f'onclick="window.StarAppBridge.pickQiRating(this, {n})">{n}</button>' for n in range(1, ei.RATING_MAX + 1))
    return (f'<div id="qi-rform-{k}" class="qi-rform"{" hidden" if hidden else ""}>'
            f'<div id="qi-rates-{k}" class="ei-rates qi-rates" role="group" aria-label="Rating 1 to {ei.RATING_MAX}" data-value="{cur or ""}">{chips}</div>'
            f'<label class="qi-lbl" for="qi-rnote-{k}">Note / justification</label>'
            f'<textarea id="qi-rnote-{k}" class="liquid-glass-control" rows="3" maxlength="300" oninput="window.StarAppBridge.qiSync(this.closest(\'.qi-card\'))" placeholder="Why this rating? The cosmonaut will see it.">{escape(sub.get("rating_note") or "")}</textarea>'
            f'<p id="qi-error-{k}" class="ei-err" hidden></p></div>')


def _qi_rating_view(sub: Dict[str, Any], who: str) -> str:
    """The rating read only, side by side: at the left the score (ring, the 10-segment bar, who gave it), at the right the justification in a section of its own
    (it scrolls inside itself only when the note is very long)."""
    v = int(sub["rating"])
    why = sub.get("rating_note") or ""
    meter = "".join(f'<i class="{"is-on" if n <= v else ""}"></i>' for n in range(1, ei.RATING_MAX + 1))
    return (f'<div class="qi-rated"><div class="qi-rscore" title="{v} out of {ei.RATING_MAX}">{_qi_ring(v, 64)}<div class="qi-meter" aria-hidden="true">{meter}</div>'
            f'<b>{escape(who)}</b></div>'
            f'<div class="qi-rnote"><span class="qi-rnl">{get_icon("chat", 18)}{"Your note" if who == "You" else "Note by manager"}</span><p>{escape(why) if why else "No note was added."}</p></div></div>')


def _qi_wait(title: str, text: str, idle: bool = False) -> str:
    return f'<div class="qi-wait{" is-idle" if idle else ""}">{get_icon("clock", 20)}<div><b>{title}</b><span>{text}</span></div></div>'


def _qi_steps(viewer: str, sub: Optional[Dict[str, Any]], rated: bool, can_edit: bool) -> str:
    """The timeline of an entry (four equal sections, full height). Cosmonaut: Note, Document, Sent, Rated. Reporting manager: Received, Rate, Note, Share (which
    reads Sent once the rating is shared). A done step carries its date; the current one is ringed."""
    sent, rated_at = (sub or {}).get("submitted_at"), (sub or {}).get("rated_at")
    if viewer == "manager":
        labels = ["Received", "Rate", "Note", "Sent" if rated else "Share"]
        if rated:
            states, dates = ["done"] * 4, [sent, rated_at, rated_at, rated_at]
        elif sub:
            states, dates = ["done", "cur", "todo", "todo"], [sent, "", "", ""]
        else:
            states, dates = ["cur", "todo", "todo", "todo"], [""] * 4
    else:
        labels = ["Note", "Document", "Sent", "Rated"]
        if rated:
            states, dates = ["done"] * 4, [sent, sent if sub["file_name"] else "", sent, rated_at]
        elif sub:
            states, dates = ["done", "done", "done", "cur"], [sent, sent if sub["file_name"] else "", sent, ""]
        else:
            states, dates = ["cur" if can_edit else "todo", "todo", "todo", "todo"], [""] * 4
    items = []
    for i, (label, st, when) in enumerate(zip(labels, states, dates), 1):
        mark = get_icon("check", 14) if st == "done" else str(i)
        cap = f"<small>{_qi_short(when)}</small>" if when else ("<small>No file</small>" if label == "Document" and st == "done" else "")
        items.append(f'<li class="qi-st is-{st}"><span class="qi-dot">{mark}</span><div><b>{label}</b>{cap}</div></li>')
    return f'<ol class="qi-rail" aria-label="Progress of this entry">{"".join(items)}</ol>'


def _qi_entry(r: Dict[str, Any], k_in_month: int, mgr: str, viewer: str, editable: bool) -> str:
    """One entry as a card: a full-height timeline on the left; at the right the Note, the Document and the Rating as field groups; a footer bar with the action.
    Cosmonaut: write a note, drop a document, Send. Reporting manager: the cosmonaut's note and document, then the rating with its justification, Share rating.
    Both cards of a month are the same size whatever their state (the footer bar is always there)."""
    sub, k = r["sub"], r["no"]
    rated = bool(sub and sub["rating"] is not None)
    span = f'{_d_short(r["start"])} &ndash; {_d_short(r["end"])}'
    pills = []
    if rated:
        pills.append(_pill(f'{"Sent" if viewer == "manager" else "Rated"} {sub["rating"]}/{ei.RATING_MAX}', "is-done"))
    elif sub:
        pills.append(_pill("To rate" if viewer == "manager" else "Waiting for rating", "is-wait"))
    elif r["state"] == "upcoming":
        pills.append(_pill("Upcoming"))
    elif r["overdue"]:
        pills.append(_pill("Not submitted", "is-wait"))
    else:
        pills.append(_pill("Open"))
    if sub and sub["is_late"]:
        pills.append(_pill("Late"))
    can_edit = viewer == "self" and editable and r["state"] == "open" and not rated
    note_txt = (sub or {}).get("note") or ""
    sent_on = _qi_short(sub["submitted_at"]) if sub else ""
    file_card = _qi_file_card(sub) if sub and sub["file_name"] else ""
    if can_edit:
        note = _qi_group("edit", "Note", f'<span id="qi-cnt-{k}">{len(note_txt)}</span> / 1000',
                         f'<textarea id="qi-note-{k}" class="liquid-glass-control" rows="5" maxlength="1000" oninput="window.StarAppBridge.qiCount(this, {k})" '
                         f'placeholder="What did you deliver? Add a note.">{escape(note_txt)}</textarea><span class="qi-hint">Tell your manager what you delivered.</span>', grow=True)
        doc = _qi_group("paperclip", "Document", "optional", f'{file_card}{_qi_dropzone(k, bool(file_card))}<p id="qi-error-{k}" class="ei-err" hidden></p>', grow=True)
        rating = _qi_group("points", "Rating", "", _qi_rating_view(sub, mgr) if rated else (_qi_wait("Waiting for rating", f"{escape(mgr)} has not rated this yet.") if sub
                           else _qi_wait("Not rated yet", "The rating opens once the entry is sent.", True)))
        bar = (f'<span class="qi-bl">{get_icon("user", 14)}<span>{"Sent " + sent_on + " &middot; " if sub else ""}Goes to {escape(mgr)}</span></span>'
               f'<button type="button" class="btn-metal qi-btn" onclick="window.StarAppBridge.submitQi({k})">{get_icon("send", 15)}<span>{"Update entry" if sub else "Send entry"}</span></button>')
    else:
        who_lbl = "Cosmonaut&rsquo;s note" if viewer == "manager" else "Note"
        if r["state"] == "upcoming" and not sub:
            note_body = f'<p class="qi-text">This entry opens on {_d_short(r["opens"])}.</p>'
        else:
            note_body = f'<p class="qi-text">{escape(note_txt) if note_txt else "No note was sent."}</p>'
        note = _qi_group("edit", who_lbl, f"Sent {sent_on}" if sub else "", note_body)
        doc = _qi_group("paperclip", "Document", "1 file" if file_card else "", file_card or '<p class="qi-text">No document was sent.</p>')
        if viewer == "manager":
            if sub and editable:
                body = (_qi_rating_view(sub, "You") if rated else "") + _qi_rate_form(sub, k, hidden=rated)
                rating = _qi_group("points", "Your rating", f"Saved {_qi_short(sub['rated_at'])}" if rated else f"1 to {ei.RATING_MAX}", body, grow=True)
                if rated:
                    bar = (f'<span class="qi-bl">{get_icon("send", 14)}<span>Shared with the cosmonaut &middot; {_qi_short(sub["rated_at"])}</span></span>'
                           f'<button type="button" id="qi-edit-{k}" class="qi-btn is-out" onclick="window.StarAppBridge.editQiRating({k})">{get_icon("edit", 14)}<span>Edit rating</span></button>'
                           f'<button type="button" id="qi-upd-{k}" class="btn-metal qi-btn" hidden onclick="window.StarAppBridge.rateQi(\'{escape(sub["id"])}\', {k})">{get_icon("send", 15)}<span>Update rating</span></button>')
                else:
                    bar = (f'<span class="qi-bl"><span>Shared with the cosmonaut once you press Share.</span></span>'
                           f'<button type="button" class="btn-metal qi-btn" onclick="window.StarAppBridge.rateQi(\'{escape(sub["id"])}\', {k})">{get_icon("send", 15)}<span>Share rating</span></button>')
            else:
                rating = _qi_group("points", "Your rating", "", _qi_rating_view(sub, "You") if rated else _qi_wait("Nothing to rate yet", "The cosmonaut has not sent this entry.", True), grow=True)
                bar = f'<span class="qi-bl"><span>{"Shared with the cosmonaut" if rated else "Waiting for the cosmonaut"}</span></span>'
        else:
            rating = _qi_group("points", "Rating", f"{escape(mgr)} &middot; {_qi_short(sub['rated_at'])}" if rated else "",
                               _qi_rating_view(sub, mgr) if rated else (_qi_wait("Waiting for rating", f"{escape(mgr)} has not rated this yet.") if sub
                               else _qi_wait("Not rated yet", "The rating opens once the entry is sent.", True)), grow=True)
            if rated:
                bar = f'<span class="qi-bl">{get_icon("lock", 14)}<span>Rated by {escape(mgr)} &middot; locked</span></span><span class="qi-tag">Sent {sent_on}</span>'
            elif sub:
                bar = f'<span class="qi-bl">{get_icon("clock", 14)}<span>Waiting for {escape(mgr)}</span></span><span class="qi-tag">Sent {sent_on}</span>'
            elif r["state"] == "upcoming":
                bar = f'<span class="qi-bl"><span>Opens {_d_short(r["opens"])}</span></span>'
            else:
                bar = '<span class="qi-bl"><span>Not submitted</span></span>'
    live = "self" if can_edit else ("mgr" if viewer == "manager" and sub and editable and not rated else "")      # the timeline of these cards follows the typing / picking (bridge.js qiSync)
    return (f'<article class="qi-card{" is-rated" if rated else ""}" data-k="{k}" data-live="{live}" data-sent="{1 if sub else 0}" data-file="{1 if sub and sub["file_name"] else 0}"><header class="qi-ch"><h4 class="qi-ct">Entry {k_in_month}</h4>'
            f'<span class="qi-span">{get_icon("calendar", 13)}{span}</span><span class="qi-cp">{"".join(pills)}</span></header>'
            f'<div class="qi-main">{_qi_steps(viewer, sub, rated, can_edit)}<div class="qi-cb">{note}{doc}{rating}</div></div>'
            f'<footer class="qi-bar">{bar}</footer></article>')


def _qi_window(conn: Any, person: Any, cycle: Any, today: str, viewer: str, editable: bool, qi_period: int, prog: Dict[str, Any]) -> str:
    """The Quality Index page: the cycle's six months as one row of pills; the chosen month shows its two entries (12 in all) side by side as cards of the same
    size (see _qi_entry)."""
    from starapp.storage import store as _store
    mid = _store.resolve_goal_manager(person.id)
    mrow = conn.execute("SELECT name FROM users WHERE id = ?", (mid,)).fetchone() if mid else None
    mgr = mrow[0] if mrow else "your manager"
    rows = ei.qi_rows(conn, cycle.id, person.id, cycle.start_date, cycle.end_date, today)
    months = ei.cycle_months(cycle.start_date, cycle.end_date)
    t = ei.effective_today(cycle.start_date, cycle.end_date, today)
    sel = qi_period if 1 <= qi_period <= len(months) else next((m["no"] for m in months if m["start"] <= t <= m["end"]), 1)
    tabs = []
    for m in months:
        pair = rows[(m["no"] - 1) * 2: m["no"] * 2]
        sent = sum(1 for r in pair if r["sub"])
        waiting = sum(1 for r in pair if r["sub"] and r["sub"]["rating"] is None)
        on = m["no"] == sel
        tabs.append(
            f'<button type="button" class="gl-tab{" is-active" if on else ""}" role="tab" aria-selected="{"true" if on else "false"}" '
            f'onclick="{D}(\'qi_select_period\', \'{m["no"]}\')"><span class="gl-tab-ico">{get_icon("calendar", 18)}</span><span class="gl-tab-lbl">{escape(m["label"])}</span>'
            f'<span class="gl-tab-count" title="{sent} of {len(pair)} sent{f", {waiting} waiting for rating" if waiting else ""}">{sent}/{len(pair)}</span></button>')
    pair = rows[(sel - 1) * 2: sel * 2]
    cards = "".join(_qi_entry(r, i, mgr, viewer, editable) for i, r in enumerate(pair, 1))
    return f"""
        <div class="qi-page">
            <div class="gl-tabs qi-months" role="tablist" aria-label="Months of the cycle">{"".join(tabs)}</div>
            <div class="qi-entries">{cards}</div>
        </div>"""


# ------------------------------------------------------------------ Productivity Index: glass calendar + timesheet rows + the pie chart window
PI_CATS = (("Development", "code", "#2563eb", "#60a5fa"), ("POC", "flask", "#7c3aed", "#a78bfa"), ("Meeting", "users", "#d97706", "#fbbf24"),
           ("Upskilling", "grad_cap", "#059669", "#34d399"), ("Idle", "coffee", "#64748b", "#cbd5e1"))
_PI_CAT = {c[0]: c for c in PI_CATS}


def _nice(d: Any) -> str:
    d = ei._d(d)
    return f"{d.day} {d.strftime('%b %Y')}"


def _cat_chip(cat: str) -> str:
    c = _PI_CAT.get(cat) or (cat, "clock", "#64748b", "#cbd5e1")
    return f'<span class="pi-cat"><span class="pi-cico" style="background:linear-gradient(135deg,{c[3]},{c[2]})">{get_icon(c[1], 14)}</span>{escape(cat)}</span>'


def pi_donut_svg(totals: Dict[str, int], uid: str = "pie") -> str:
    """The glass donut: one arc per kind of work (hours), a frosted ring and a glossy highlight, the total hours in the middle. The same geometry is drawn by
    bridge.js `piDonutSvg` when the filters of the pie chart window change."""
    import math
    total = sum(max(0, int(totals.get(c[0], 0))) for c in PI_CATS)
    r, sw, cx, cy = 88, 34, 125, 125
    circ = 2 * math.pi * r
    defs = "".join(f'<linearGradient id="{uid}g{i}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c[3]}"/><stop offset="1" stop-color="{c[2]}"/></linearGradient>' for i, c in enumerate(PI_CATS))
    defs += (f'<radialGradient id="{uid}gl" cx="30%" cy="22%" r="80%"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".55" stop-color="#fff" stop-opacity=".25"/><stop offset="1" stop-color="#fff" stop-opacity=".05"/></radialGradient>'
             f'<linearGradient id="{uid}rim" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset="1" stop-color="#9db7d5" stop-opacity=".4"/></linearGradient>'
             f'<filter id="{uid}sh" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="8" stdDeviation="7" flood-color="#0b2447" flood-opacity=".22"/></filter>')
    track = (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="rgba(255,255,255,.65)" stroke-width="{sw + 10}"/>'
             f'<circle cx="{cx}" cy="{cy}" r="{r + sw / 2 + 5}" fill="none" stroke="url(#{uid}rim)" stroke-width="1.5"/>'
             f'<circle cx="{cx}" cy="{cy}" r="{r - sw / 2 - 5}" fill="none" stroke="url(#{uid}rim)" stroke-width="1.5"/>')
    segs, off = "", 0.0
    if total:
        for i, c in enumerate(PI_CATS):
            m = max(0, int(totals.get(c[0], 0)))
            if not m:
                continue
            ln = m / total * circ
            seg = max(ln - 3.0, 1.0)
            segs += (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="url(#{uid}g{i})" stroke-width="{sw}" stroke-dasharray="{seg:.2f} {circ - seg:.2f}" '
                     f'stroke-dashoffset="{-off:.2f}" transform="rotate(-90 {cx} {cy})" opacity=".94"/>')
            off += ln
    gloss = f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="url(#{uid}gl)" stroke-width="{sw}" opacity=".55"/>'
    hole = (f'<circle cx="{cx}" cy="{cy}" r="{r - sw / 2 - 8}" fill="rgba(255,255,255,.78)" stroke="#fff" stroke-width="2"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r - sw / 2 - 8}" fill="url(#{uid}gl)" opacity=".5"/>')
    txt = (f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-family="Consolas,monospace" font-size="34" font-weight="800" fill="#000">{ei.fmt_hours(total)}</text>'
           f'<text x="{cx}" y="{cy + 22}" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-size="13" font-weight="700" fill="#000">hours logged</text>')
    return f'<svg class="pie-svg" viewBox="0 0 250 250" role="img" aria-label="Hours by kind of work"><defs>{defs}</defs><g filter="url(#{uid}sh)">{track}</g>{segs}{gloss}{hole}{txt}</svg>'


def pi_legend(totals: Dict[str, int]) -> str:
    total = sum(max(0, int(totals.get(c[0], 0))) for c in PI_CATS)
    rows = ""
    for name, _ico, c1, c2 in PI_CATS:
        m = max(0, int(totals.get(name, 0)))
        pct = round(m * 100 / total) if total else 0
        rows += (f'<div class="pie-lg"><span class="pie-dot" style="background:linear-gradient(135deg,{c2},{c1})"></span><span class="pie-ln">{name}</span>'
                 f'<span class="pie-lh">{ei.fmt_hours(m)} h</span><span class="pie-lp">{pct}%</span><span class="pie-lb"><i style="width:{pct}%;background:linear-gradient(90deg,{c2},{c1})"></i></span></div>')
    return rows


def _pi_calendar(sel: _dt.date, mon: _dt.date, s: _dt.date, e: _dt.date, t: _dt.date, day_min: Dict[str, int], horizon: Optional[_dt.date] = None) -> str:
    """The glass month calendar: saved days green (with their hours), working days up to today (or the last filled day) without a timesheet orange, the other days of the cycle open (white),
    weekends dashed, days outside the cycle locked. With PI_LOCK_FUTURE_DAYS on, days after today are locked too."""
    horizon = horizon or t                                           # working days up to here without a timesheet are "not filled" (orange)
    first = mon.replace(day=1)
    nxt = (first.replace(day=28) + _dt.timedelta(days=4)).replace(day=1)
    start = first - _dt.timedelta(days=first.weekday())
    weeks = ((nxt - start).days + 6) // 7
    prev_ok = first > s.replace(day=1)
    next_ok = nxt <= e
    pm = (first - _dt.timedelta(days=1)).strftime("%Y-%m")
    nm = nxt.strftime("%Y-%m")
    cells = ""
    for i in range(weeks * 7):
        d = start + _dt.timedelta(days=i)
        if d.month != first.month:
            cells += '<span class="pi-cc is-off"></span>'
            continue
        iso = d.isoformat()
        if d < s or d > e or (ei.PI_LOCK_FUTURE_DAYS and d > t):
            cells += f'<span class="pi-cc is-future" title="{"Outside the cycle" if (d < s or d > e) else "Future days cannot be filled"}"><b>{d.day}</b>{get_icon("lock", 13)}</span>'
            continue
        mins = day_min.get(iso)
        cls = ["pi-cc"]
        if mins:
            cls.append("is-saved")
            body = f'<b>{d.day}</b><span class="pi-ct">{ei.fmt_hours(mins)} h</span>'
        elif d.weekday() >= 5:
            cls.append("is-weekend")
            body = f'<b>{d.day}</b><small>Weekend</small>'
        elif d <= horizon:
            cls.append("is-missing")
            body = f'<b>{d.day}</b><small>{"Pending" if d == t else "Not filled"}</small>'
        else:
            cls.append("is-open")
            body = f'<b>{d.day}</b><small>Open</small>'
        if d == sel:
            cls.append("is-sel")
        if d == t:
            body += '<i class="pi-td" title="Today"></i>'
        cells += (f'<button type="button" class="{" ".join(cls)}" aria-label="{d.strftime("%A %d %B %Y")}" onclick="{D}(\'pi_select_date\', JSON.stringify({{value:\'{iso}\'}}))">{body}</button>')
    nav = lambda ok, val, ico, lab: (f'<button type="button" class="pi-nav" aria-label="{lab}" onclick="{D}(\'pi_select_month\', JSON.stringify({{value:\'{val}\'}}))"{"" if ok else " disabled"}>{get_icon(ico, 16)}</button>')
    legend = ('<div class="pi-key"><span><i class="k-saved"></i>Saved</span><span><i class="k-missing"></i>Not filled yet</span><span><i class="k-open"></i>Open</span><span><i class="k-sel"></i>Selected</span>'
              '<span><i class="k-weekend"></i>Weekend</span><span><i class="k-future"></i>Outside the cycle</span></div>')
    return (f'<div class="pi-cal"><div class="pi-cal-h">{nav(prev_ok, pm, "chevron_left", "Previous month")}<b class="pi-cal-m">{first.strftime("%B %Y")}</b>{nav(next_ok, nm, "chevron_right", "Next month")}'
            f'<span class="pi-lockpill">{get_icon("calendar", 13)}Cycle {_nice(s)} &ndash; {_nice(e)}</span></div>'
            f'<div class="pi-wd"><span>Mon</span><span>Tue</span><span>Wed</span><span>Thu</span><span>Fri</span><span>Sat</span><span>Sun</span></div><div class="pi-cg">{cells}</div>{legend}</div>')


def _pi_row(cat: str = "", hours: str = "", note: str = "", locked: bool = False) -> str:
    dis = " disabled" if locked else ""
    opts = '<option value="" disabled' + ("" if cat else " selected") + '>Work type</option>' + "".join(
        f'<option value="{c}"{" selected" if c == cat else ""}>{c}</option>' for c in ei.TS_CATEGORIES)
    return (f'<div class="pi-row"><select name="cat" class="liquid-glass-control liquid-glass-select" aria-label="Work type"{dis}>{opts}</select>'
            f'<input name="h" class="liquid-glass-control" type="number" min="0" max="{ei.TS_MAX_HOURS}" step="0.25" inputmode="decimal" placeholder="Hours" value="{escape(hours)}" aria-label="Hours"{dis}>'
            f'<input name="note" class="liquid-glass-control" type="text" maxlength="300" placeholder="What did you do?" value="{escape(note)}" aria-label="Note"{dis}>'
            f'<button type="button" class="pi-x" aria-label="Remove this row" onclick="window.StarAppBridge.piRemoveRow(this)">{get_icon("x", 15)}</button></div>')


def _pi_sheet(conn: Any, person: Any, sel: _dt.date, t: _dt.date, can_edit: bool, viewer: str, saved_mins: int) -> str:
    """The timesheet of the chosen day: editable rows (work type, hours, note) with Add more / Save for the cosmonaut, plain read-only rows for the manager."""
    rows = ei.pi_day_rows(conn, person.id, sel)
    pills = ('<span class="pill-today">Today</span>' if sel == t else "") + (
        f'<span class="pi-st is-saved">Saved &middot; {ei.fmt_hours(saved_mins)} h</span>' if saved_mins else '<span class="pi-st is-missing">Not filled yet</span>')
    head = f'<div class="pi-sh"><span class="ei-kpi-ico pi-shico">{get_icon("calendar", 17)}</span><b>{sel.strftime("%a, %d %b %Y")}</b>{pills}</div>'
    if not can_edit:
        if not rows:
            body = '<p class="pi-empty">No timesheet was filled for this day.</p>'
        else:
            body = "".join(f'<div class="pi-ro"><span>{_cat_chip(r["category"])}</span><b class="pi-h">{ei.fmt_hours(r["minutes"])} h</b><span class="pi-n">{escape(r["note"]) or "&ndash;"}</span></div>' for r in rows)
            body += f'<div class="pi-foot is-ro"><span class="pi-total"><b>{ei.fmt_hours(saved_mins)} h</b> on this day</span></div>'
        lock = f'<span class="pi-viewonly">{get_icon("lock", 13)}View only</span>' if viewer == "manager" else ""
        return f'<div class="pi-sheet">{head.replace("</div>", lock + "</div>", 1) if lock else head}{body}</div>'
    hint = ""
    if not saved_mins and sel < t:
        hint = f'<div class="pi-hint">{get_icon("alert_triangle", 17)}<span><b>{sel.strftime("%a %d %b")} was not filled.</b> You can add it now. Days can be filled in any order.</span></div>'
    saved = bool(saved_mins)
    rws = "".join(_pi_row(r["category"], ei.fmt_hours(r["minutes"]), r["note"], locked=saved) for r in rows) or _pi_row()
    iso = sel.isoformat()
    # a saved day opens READ ONLY (Edit + "Saved"); Edit unlocks the rows (Cancel + Save). A day with nothing saved is editable at once.
    acts = ((f'<button type="button" class="btn-secondary pi-edit" onclick="window.StarAppBridge.piEdit()">{get_icon("edit", 15)}<span>Edit</span></button>'
             f'<span class="pi-savedtag">{get_icon("check", 15)}<span>Saved</span></span>'
             f'<button type="button" class="btn-secondary pi-cancel" onclick="window.StarAppBridge.piCancelEdit(\'{iso}\')"><span>Cancel</span></button>') if saved else "")
    save_label = "Save changes" if saved else "Save timesheet"
    return (f'<div class="pi-sheet {"is-view" if saved else "is-editing"}" id="pi-sheet">{head}{hint}<div class="pi-colh"><span>Work type</span><span>Hours</span><span>Note</span><span></span></div>'
            f'<div id="pi-rows" oninput="window.StarAppBridge.piTotal()">{rws}</div>'
            f'<div class="pi-foot"><button type="button" class="btn-secondary pi-add" onclick="window.StarAppBridge.piAddRow()">{get_icon("plus", 15)}<span>Add more</span></button>'
            f'<span class="pi-total" id="pi-total">{f"<b>{ei.fmt_hours(saved_mins)} h</b> on this day" if saved_mins else ""}</span>'
            f'<div class="pi-acts">{acts}<button type="button" class="btn-metal pi-save" onclick="window.StarAppBridge.submitTimesheet(\'{iso}\')">{get_icon("check", 15)}<span>{save_label}</span></button></div></div>'
            f'<p id="pi-error" class="ei-err" hidden></p></div>')


def _pi_window(conn: Any, person: Any, cycle: Any, today: str, viewer: str, editable: bool, pi_date: str, pi_month: str, prog: Dict[str, Any]) -> str:
    """The Productivity Index page: the glass calendar at the left (green = saved, orange = not filled), the day's timesheet at the right. The cosmonaut fills any
    day of the cycle in any order; the reporting manager sees every month and all of it, and rates each month 1-10 (the average is the index)."""
    s, e = ei._d(cycle.start_date), ei._d(cycle.end_date)
    t = ei.effective_today(s, e, today)
    summ = ei.pi_summary(conn, person.id, s, e)
    day_min = dict(summ["day_totals"])
    ratings = ei.pi_month_ratings(conn, cycle.id, person.id)
    hi = t if ei.PI_LOCK_FUTURE_DAYS else e                         # the last day that can be opened
    try:
        sel = ei._d(pi_date) if pi_date else t
    except ValueError:
        sel = t
    if not (s <= sel <= hi):
        sel = t
    try:
        mon = _dt.date.fromisoformat((pi_month or "")[:7] + "-01") if pi_month else sel.replace(day=1)
    except ValueError:
        mon = sel.replace(day=1)
    mon = min(max(mon, s.replace(day=1)), e.replace(day=1))
    can_edit = viewer == "self" and editable
    sheet = _pi_sheet(conn, person, sel, t, can_edit, viewer, day_min.get(sel.isoformat(), 0))
    extra = ""
    horizon = ei.pi_horizon(conn, person.id, s, e, t)
    return (f'<div class="pi-page"><div class="pi-grid"><div class="pi-left">{_pi_calendar(sel, mon, s, e, t, day_min, horizon)}</div>'
            f'<div class="pi-right">{sheet}{extra}</div></div></div>')


def render_pi_ratings_modal(conn: Any, person: Any, cycle: Any, viewer: str = "self", editable: bool = False) -> str:
    """The Rating window: a clean table with EVERY month of the cycle (days filled, hours logged, the rating) and the average that is the Productivity Index. The reporting
    manager (`viewer` = "manager", cycle running) picks a rating 1-10 for any month in a compact dropdown; NOTHING is saved until he presses Save ratings, which sends
    every changed month at once (`pi_rate_months`). The cosmonaut sees the same table, read only."""
    months = ei.cycle_months(cycle.start_date, cycle.end_date)
    ratings = ei.pi_month_ratings(conn, cycle.id, person.id)
    stats = ei.pi_month_stats(conn, person.id, cycle.start_date, cycle.end_date)
    prog = ei.pi_progress(ratings, ei.weights(getattr(person, "band", ""))["PI"] or 10)
    avg = "&ndash;" if prog["rating"] is None else f'{prog["rating"]:.1f}'.rstrip("0").rstrip(".")
    pct = int(round(prog["ratio"] * 100))
    can_rate = viewer == "manager" and editable
    names: Dict[str, str] = {}
    rows = ""
    for m in months:
        st, r = stats.get(m["no"], {"days": 0, "minutes": 0}), ratings.get(m["no"])
        if can_rate:
            opts = ('<option value="" disabled selected>Rate</option>' if not r else "") + "".join(
                f'<option value="{n}"{" selected" if r and r["rating"] == n else ""}>{n}</option>' for n in range(1, ei.RATING_MAX + 1))
            cell = (f'<select class="liquid-glass-control liquid-glass-select pir-sel" data-month="{m["no"]}" data-orig="{r["rating"] if r else ""}" '
                    f'aria-label="Rating for {escape(m["label"])}" onchange="window.StarAppBridge.piRateChange(this)">{opts}</select>')
        else:
            cell = f'<span class="pir-val">{r["rating"]}<small>/ {ei.RATING_MAX}</small></span>' if r else '<span class="pir-val is-none">&ndash;</span>'
        if r:
            by = r["rated_by"]
            if by and by not in names:
                row = conn.execute("SELECT name FROM users WHERE id = ?", (by,)).fetchone()
                names[by] = row[0] if row else by
            state = (f'<span class="pir-pill is-done">{get_icon("check", 13)}Rated</span>'
                     f'<small>{escape(names.get(by, ""))}{" &middot; " if names.get(by) else ""}{escape(format_ist(r["rated_at"], year=False))}</small>')
        else:
            state = '<span class="pir-pill">Not rated yet</span>'
        rows += (f'<tr class="pir-tr{" is-rated" if r else ""}"><td><b>{escape(m["label"])}</b></td><td class="pir-n">{st["days"]}</td><td class="pir-n">{ei.fmt_hours(st["minutes"])} h</td>'
                 f'<td class="pir-c">{cell}</td><td><div class="pir-state">{state}</div></td></tr>')
    if can_rate:
        foot = (f'<div class="pir-actions"><span class="pir-dirty" id="pir-dirty">Choose a rating for a month, then press Save ratings.</span>'
                f'<button type="button" class="btn-metal pir-save" id="pir-save" disabled onclick="window.StarAppBridge.piRateSave(\'{escape(person.id)}\')">{get_icon("check", 15)}<span>Save ratings</span></button></div>')
    else:
        foot = f'<p class="pir-foot">{get_icon("clock", 14)}<span>Your reporting manager rates every month from 1 to {ei.RATING_MAX}. The average of the rated months is your Productivity Index.</span></p>'
    return f"""
    <div class="pir-wrap" id="pir-wrap">
        <div class="pir-sum">
            <div class="pir-big"><span>Average</span><b>{avg}</b></div>
            <div class="pir-fig"><b>{_pts(prog["pts"])} / {prog["weight"]} points</b><span>{prog["rated"]} of {len(months)} months rated. Months without a rating are not counted.</span>
                <div class="pir-total"><span class="pir-bar is-lg"><i style="width:{pct}%;background:{star_color(pct)}"></i></span><em>{pct}%</em></div></div>
        </div>
        <div class="pir-tblw"><table class="pir-tbl"><thead><tr><th>Month</th><th class="pir-n">Days filled</th><th class="pir-n">Hours</th><th class="pir-c">Rating</th><th>Status</th></tr></thead><tbody>{rows}</tbody></table></div>
        {foot}
    </div>"""


def render_pi_chart_modal(conn: Any, person: Any, cycle: Any, today: str) -> str:
    """The pie chart window: the glass donut of the hours per kind of work and the filters, in this order: Cycle (the whole cycle), Month (pick one of the cycle's
    months), Week (pick a week), Day (pick a date on the glass calendar), plus the kinds of work. Every control redraws the chart at once in the browser
    (bridge.js `piPie*`) until the window is closed; all the cycle's timesheet rows travel with the window (`data-pie`)."""
    import json
    s, e = ei._d(cycle.start_date), ei._d(cycle.end_date)
    t = ei.effective_today(s, e, today)
    entries = ei.pi_entries(conn, person.id, s, e)
    totals: Dict[str, int] = {}
    for _d, c, m in entries:
        totals[c] = totals.get(c, 0) + m
    data = json.dumps({"start": s.isoformat(), "end": e.isoformat(), "entries": entries, "cats": [c[0] for c in PI_CATS]}, separators=(",", ":"))
    months = ei.cycle_months(s, e)
    cur_month = next((m for m in months if m["start"] <= t <= m["end"]), months[0])
    mchips = "".join(
        f'<button type="button" class="pie-mchip{" is-on" if m["no"] == cur_month["no"] else ""}" data-month="{m["start"].strftime("%Y-%m")}" onclick="window.StarAppBridge.piPieMonth(this)">'
        f'<b>{escape(m["label"][:3])}</b><small>{m["start"].year}</small></button>' for m in months)
    mon0 = s - _dt.timedelta(days=s.weekday())
    weeks, cur_week, d, n = [], None, mon0, 1
    while d <= e:
        lo, hi = max(d, s), min(d + _dt.timedelta(days=6), e)
        weeks.append((d, f"Week {n} · {lo.day} {lo.strftime('%b')} – {hi.day} {hi.strftime('%b %Y')}"))
        if d <= t <= d + _dt.timedelta(days=6):
            cur_week = d
        d += _dt.timedelta(days=7)
        n += 1
    cur_week = cur_week or mon0
    wopts = "".join(f'<option value="{w.isoformat()}"{" selected" if w == cur_week else ""}>{escape(lab)}</option>' for w, lab in weeks)
    modes = "".join(f'<button type="button" class="pie-mode{" is-on" if k == "cycle" else ""}" data-mode="{k}" onclick="window.StarAppBridge.piPieMode(this)">{lab}</button>'
                    for k, lab in (("cycle", "Cycle"), ("month", "Month"), ("week", "Week"), ("day", "Day")))
    cats = "".join(f'<button type="button" class="pie-cat is-on" data-cat="{c[0]}" onclick="window.StarAppBridge.piPieCat(this)" aria-pressed="true">'
                   f'<span class="pi-cico" style="background:linear-gradient(135deg,{c[3]},{c[2]})">{get_icon(c[1], 12)}</span>{c[0]}</button>' for c in PI_CATS)
    step = lambda dlt, lab, ico: f'<button type="button" class="pie-step" aria-label="{lab}" onclick="window.StarAppBridge.piPieStep({dlt})">{get_icon(ico, 16)}</button>'
    day_pick = (f'<span class="gd-field"><input type="hidden" id="pie-day" value="{t.isoformat()}">'
                f'<button type="button" class="gd-btn" data-gd-input="pie-day" data-gd-min="pie-cstart" data-gd-max="pie-cend" onclick="window.StarAppBridge.openDatePicker(this)" aria-label="Choose a day">'
                f'<span class="gd-label">{escape(_nice(t))}</span>{get_icon("calendar", 16)}</button></span>')
    return f"""
    <div class="pie-wrap" id="pi-pie" data-pie="{escape(data, quote=True)}">
        <input type="hidden" id="pie-cstart" value="{s.isoformat()}"><input type="hidden" id="pie-cend" value="{e.isoformat()}">
        <div class="pie-filters">
            <div class="pie-seg" role="group" aria-label="Period">{modes}</div>
            <div class="pie-dates">
                <span class="pie-months" id="pie-month-wrap" hidden role="group" aria-label="Month">{mchips}</span>
                <span class="pie-weeks" id="pie-week-wrap" hidden>{step(-1, "Previous week", "chevron_left")}<select id="pie-week" class="liquid-glass-control liquid-glass-select" aria-label="Week" onchange="window.StarAppBridge.piPieRefresh()">{wopts}</select>{step(1, "Next week", "chevron_right")}</span>
                <span class="pie-days" id="pie-day-wrap" hidden>{step(-1, "Previous day", "chevron_left")}{day_pick}{step(1, "Next day", "chevron_right")}</span>
                <span class="pie-range" id="pie-range">Whole cycle &middot; {_nice(s)} &ndash; {_nice(e)}</span>
            </div>
            <div class="pie-cats" role="group" aria-label="Kinds of work">{cats}</div>
        </div>
        <div class="pie-body"><div class="pie-chart glass-donut" id="pie-chart">{pi_donut_svg(totals)}</div><div class="pie-legend" id="pie-legend">{pi_legend(totals)}</div></div>
    </div>"""


def render_earning_panel(conn: Any, person: Any, cycle: Any, today: str, viewer: str, tab: str, editable: bool, qi_period: int = 0, pi_date: str = "",
                         names: Optional[Dict[str, str]] = None, pi_month: str = "") -> str:
    """The Earning tab. List view (tab = ""): the heading with the overall Earning bar on its right and one slim row per KPI (name, small bar, arrow).
    Clicking a row opens that index on its own page (tab = RI | QI | PI). The year / cycle are chosen on the main page. viewer = "self" (Set Goals) or "manager" (Direct Reports)."""
    names = names or {}
    bd = ei.earning_breakdown(conn, person.band, cycle.id, person.id, cycle.start_date, cycle.end_date, today)
    items = bd["items"]
    if not items:
        return '<div class="gl-empty"><div class="gl-empty-title">No Earning indexes for this band.</div></div>'
    action = "select_earning_index" if viewer == "self" else "select_reportee_earning_index"
    ro = "" if editable else f'<div class="gl-readonly">{get_icon("lock", 15)}<span>This cycle is not active, so its Earning is view-only.</span></div>'
    keys = [i["key"] for i in items]
    if tab not in keys:                                                  # the list of the three indexes
        pct = int(round(min(1.0, bd["pts"] / bd["weight"]) * 100)) if bd["weight"] else 0
        return f"""
        <div class="ei-panel is-list">
            {_head("dollar", "Earning Goals", f'<span class="ei-total-val" role="status" aria-label="Earning progress"><b>{_pts(bd["pts"])}</b> / {bd["weight"]} points</span>', tip=f"Earning progress: {bd['pts']:.1f} of {bd['weight']} points ({pct}%)")}
            {ro}
            {_kpi_cards(items, action)}
        </div>"""
    prog = next(i for i in items if i["key"] == tab)
    if tab == "RI":
        win = _ri_window(conn, person, cycle, prog, names)
    elif tab == "QI":
        win = _qi_window(conn, person, cycle, today, viewer, editable, qi_period, prog)
    else:
        win = _pi_window(conn, person, cycle, today, viewer, editable, pi_date, pi_month, prog)
    live_chip = ""                                                       # no Active / Closed chip on any index page: only the bold points at the top right
    stars_right = (f'<span class="ei-total-val" role="status" aria-label="{escape(ei.INDEX_LABELS[tab])} points"><b>{_pts(prog["pts"])}</b> / {prog["weight"]} points</span>' if tab in ("RI", "QI", "PI") else "")
    actions = (f'<button type="button" class="btn-secondary pi-pie-btn" onclick="{D}(\'open_pi_chart\', JSON.stringify({{cosmonaut_id:\'{escape(person.id)}\', cycle_id:\'{escape(cycle.id)}\'}}))">'
               f'{get_icon("pie_chart", 16)}<span>Pie chart</span></button>'
               f'<button type="button" class="btn-secondary pi-pie-btn" onclick="{D}(\'open_pi_ratings\', JSON.stringify({{cosmonaut_id:\'{escape(person.id)}\', cycle_id:\'{escape(cycle.id)}\'}}))">'
               f'{get_icon("star", 16)}<span>Rating</span></button>') if tab == "PI" else ""
    return f"""
        <div class="ei-panel is-detail{" is-qi" if tab == "QI" else (" is-pi" if tab == "PI" else "")}">
            {_detail_top(_KPI_ICON[tab], ei.INDEX_LABELS[tab], stars_right + live_chip, actions)}
            {ro}
            <section class="ei-window{" is-bare" if tab in ("RI", "QI", "PI") else ""}" aria-label="{escape(ei.INDEX_LABELS[tab])}">{win}</section>
        </div>"""
