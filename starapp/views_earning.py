"""HTML of the Earning indexes: the BU Head's Revenue Index page, and (Set Goals / Direct Reports > Earning) the three fixed KPI cards with the window of the
chosen index. Styles: `.ei-*` in css/components.css; the red -> yellow -> green gauge is the Dashboard's `.sm-*` one."""
from __future__ import annotations

import datetime as _dt
from html import escape
from typing import Any, Dict, List, Optional

from starapp import earning_index as ei
from starapp.star_ui import star_color
from starapp.views_common import get_icon

D = "window.StarAppBridge.dispatchAction"
_KPI_ICON = {"RI": "analytics", "QI": "award", "PI": "clock"}


def _initials(name: str) -> str:
    return "".join(w[0] for w in str(name).split()[:2]).upper() or "?"


def _n(v: Optional[float], digits: int = 2) -> str:
    return "&ndash;" if v is None else f"{v:.{digits}f}".rstrip("0").rstrip(".") if digits else str(int(v))


def _pts(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".") if v % 1 else str(int(v))


def gauge(pts: float, weight: int, label: str, note: str = "") -> str:
    """The Dashboard's red -> green gauge for one index: points earned out of the band's share, the arrow and the percentage under it."""
    pct = int(round(min(1.0, pts / weight) * 100)) if weight else 0
    return (f'<div class="ei-gauge" title="{escape(label)}: {_pts(pts)} of {weight} ({pct}%)">'
            f'<div class="sm-nums"><b>{_pts(pts)}</b><span>/ {weight} stars</span>{note}</div>'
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


def _kpi_cards(items: List[Dict[str, Any]], tab: str, action: str) -> str:
    cards = []
    for it in items:
        k = it["key"]
        pct = int(round(min(1.0, it["pts"] / it["weight"]) * 100)) if it["weight"] else 0
        cards.append(
            f'<button type="button" class="ei-kpi{" is-on" if k == tab else ""}" aria-pressed="{"true" if k == tab else "false"}" onclick="{D}(\'{action}\', JSON.stringify({{value:\'{k}\'}}))">'
            f'<span class="ei-kpi-ico">{get_icon(_KPI_ICON[k], 18)}</span>'
            f'<span class="ei-kpi-txt"><b>{ei.INDEX_LABELS[k]}</b><small>{k} &middot; {it["weight"]} stars</small></span>'
            f'<span class="ei-kpi-val"><b>{_pts(it["pts"])}</b> / {it["weight"]}</span>'
            f'<span class="ei-kpi-line" style="--c:{star_color(pct)}"><i style="width:{pct}%"></i></span></button>')
    return f'<div class="ei-kpis">{"".join(cards)}</div>'


def _ri_window(conn: Any, person: Any, cycle: Any, prog: Dict[str, Any], names: Dict[str, str]) -> str:
    ri = ei.get_ri(conn, cycle.id, person.id)
    months = ei.cycle_months(cycle.start_date, cycle.end_date)
    tiles = "".join(
        f'<div class="ei-tile{" is-empty" if m["no"] not in ri["values"] else ""}"><span>{escape(m["label"])}</span><b>{_n(ri["values"].get(m["no"]))}</b></div>' for m in months)
    bu = names.get("bu") or "the BU Head"
    return f"""
        <div class="ei-win-head">{gauge(prog["pts"], prog["weight"], "Revenue Index")}
            <div class="ei-facts"><div class="ei-fact"><span>Target</span><b>{_n(ri["target"])}</b></div><div class="ei-fact"><span>Average so far</span><b>{_n(prog["avg"])}</b></div>
            <div class="ei-fact"><span>Months entered</span><b>{prog["months"]} / 6</b></div></div></div>
        <p class="ei-note">{escape(_ri_summary_line(ri, prog))} The target and the monthly values are set by {escape(bu)}.</p>
        <div class="ei-tiles">{tiles}</div>"""


def _qi_rate_chips(sub: Dict[str, Any], editable: bool) -> str:
    chips = []
    for n in range(1, ei.RATING_MAX + 1):
        chips.append(f'<button type="button" class="ei-rate{" is-on" if sub.get("rating") == n else ""}"{"" if editable else " disabled"} '
                     f'onclick="{D}(\'qi_rate\', JSON.stringify({{submission_id:\'{escape(sub["id"])}\', rating:{n}}}))">{n}</button>')
    return f'<div class="ei-rates" role="group" aria-label="Rating 1 to {ei.RATING_MAX}">{"".join(chips)}</div>'


def _qi_window(conn: Any, person: Any, cycle: Any, today: str, viewer: str, editable: bool, qi_period: int, prog: Dict[str, Any]) -> str:
    rows = ei.qi_rows(conn, cycle.id, person.id, cycle.start_date, cycle.end_date, today)
    out = []
    for r in rows:
        sub, k = r["sub"], r["no"]
        span = f'{_d_short(r["start"])} &ndash; {_d_short(r["end"])}'
        pills, action, body = [], "", ""
        if sub:
            if sub["rating"] is not None:
                pills.append(_pill(f'Rated {sub["rating"]}/{ei.RATING_MAX}', "is-done"))
            else:
                pills.append(_pill("Waiting for rating", "is-wait"))
            if sub["is_late"]:
                pills.append(_pill("Late"))
            file_btn = (f'<button type="button" class="gl-file" onclick="{D}(\'open_qi_file\', JSON.stringify({{value:\'{escape(sub["id"])}\'}}))">'
                        f'{get_icon("file_text", 13)}<span>{escape(sub["file_name"])}</span></button>') if sub["file_name"] else ""
            body = f'<div class="ei-sub">{f"<p>{escape(sub["note"])}</p>" if sub["note"] else ""}{file_btn}</div>'
            if viewer == "manager":
                body += _qi_rate_chips(sub, editable)
        elif r["state"] == "upcoming":
            pills.append(_pill("Upcoming"))
        elif r["overdue"]:
            pills.append(_pill("Not submitted", "is-wait"))
        else:
            pills.append(_pill("Open"))
        if viewer == "self" and editable and r["state"] == "open" and (not sub or sub["rating"] is None):
            label = "Edit" if sub else ("Submit late" if r["overdue"] else "Submit")
            action = f'<button type="button" class="btn-secondary ei-qbtn" onclick="{D}(\'qi_select_period\', JSON.stringify({{value:{0 if qi_period == k else k}}}))">{label}</button>'
            if qi_period == k:
                body += (f'<div class="ei-qform"><textarea id="qi-note" class="liquid-glass-control" rows="3" maxlength="1000" placeholder="What did you deliver? Add a note, an image or a document.">{escape(sub["note"]) if sub else ""}</textarea>'
                         f'<div class="ei-qform-row"><input id="qi-file" class="liquid-glass-control" type="file" accept="image/*,.pdf,.doc,.docx,.txt,.zip">'
                         f'<button type="button" class="btn-metal" onclick="window.StarAppBridge.submitQi({k})">{get_icon("send", 15)}<span>Send to {escape(names_mgr(person))}</span></button></div>'
                         f'<p id="qi-error" class="ei-err" hidden></p></div>')
        out.append(f'<div class="ei-qp is-{r["state"]}"><div class="ei-qp-head"><span class="ei-qp-no">{k}</span>'
                   f'<div class="ei-qp-txt"><b>Period {k}</b><small>{span}</small></div><div class="ei-qp-pills">{"".join(pills)}</div>{action}</div>{body}</div>')
    avg = "none rated yet" if prog["avg"] is None else f'average rating {prog["avg"]:.1f} / {ei.RATING_MAX}'
    return f"""
        <div class="ei-win-head">{gauge(prog["pts"], prog["weight"], "Quality Index")}
            <div class="ei-facts"><div class="ei-fact"><span>Submitted</span><b>{prog["submitted"]} / {prog["periods"]}</b></div><div class="ei-fact"><span>Rated</span><b>{prog["rated"]}</b></div>
            <div class="ei-fact"><span>Average</span><b>{"&ndash;" if prog["avg"] is None else f"{prog['avg']:.1f}"}</b></div></div></div>
        <p class="ei-note">One submission in each of the {prog["periods"]} periods of the cycle ({avg}). A period nobody submitted stays empty and is not in the average. Late submissions are accepted.</p>
        <div class="ei-qlist">{"".join(out)}</div>"""


def names_mgr(person: Any) -> str:
    return "your manager"


def _pi_form(day: _dt.date, rows: List[Dict[str, Any]], editable: bool) -> str:
    def row(r: Optional[Dict[str, Any]]) -> str:
        cat = r["category"] if r else ""
        h, m = (divmod(r["minutes"], 60) if r else ("", ""))
        opts = '<option value="" disabled' + ("" if cat else " selected") + '>Work</option>' + "".join(
            f'<option value="{c}"{" selected" if c == cat else ""}>{c}</option>' for c in ei.TS_CATEGORIES)
        return (f'<div class="ei-tr"><select class="liquid-glass-control liquid-glass-select" name="cat" aria-label="Kind of work">{opts}</select>'
                f'<input class="liquid-glass-control" name="h" type="number" min="0" max="23" inputmode="numeric" placeholder="h" value="{h}" aria-label="Hours">'
                f'<input class="liquid-glass-control" name="m" type="number" min="0" max="59" inputmode="numeric" placeholder="min" value="{m}" aria-label="Minutes">'
                f'<input class="liquid-glass-control" name="note" type="text" maxlength="300" placeholder="What did you do?" value="{escape(r["note"]) if r else ""}" aria-label="Note">'
                f'<button type="button" class="ei-x" aria-label="Remove row" onclick="window.StarAppBridge.piRemoveRow(this)">{get_icon("x", 14)}</button></div>')
    body = "".join(row(r) for r in rows) or row(None)
    dis = "" if editable else " disabled"
    return (f'<form class="ei-ts" id="pi-form" oninput="window.StarAppBridge.piTotal(this)" onsubmit="event.preventDefault(); window.StarAppBridge.submitTimesheet(\'{day.isoformat()}\');"><fieldset{dis}>'
            f'<div class="ei-ts-rows">{body}</div>'
            f'<div class="ei-ts-foot"><button type="button" class="btn-secondary" onclick="window.StarAppBridge.piAddRow(this)">{get_icon("plus", 14)}<span>Add row</span></button>'
            f'<span class="ei-ts-total" id="pi-total"></span>'
            f'<button type="submit" class="btn-metal">{get_icon("check", 15)}<span>Save timesheet</span></button></div>'
            f'<p id="pi-error" class="ei-err" hidden></p></fieldset></form>')


def _pi_window(conn: Any, person: Any, cycle: Any, today: str, viewer: str, editable: bool, pi_date: str, prog: Dict[str, Any]) -> str:
    s, e = ei._d(cycle.start_date), ei._d(cycle.end_date)
    t = ei.effective_today(s, e, today)
    summ = ei.pi_summary(conn, person.id, s, e)
    rating = ei.get_pi_rating(conn, cycle.id, person.id)
    opens, is_open = ei.pi_rating_window(e, t)
    by_cat = "".join(f'<span class="ei-cat"><b>{escape(c)}</b> {m // 60}h {m % 60:02d}m</span>' for c, m in sorted(summ["by_category"].items(), key=lambda kv: -kv[1])) or '<span class="ei-note">No time logged yet.</span>'
    facts = (f'<div class="ei-facts"><div class="ei-fact"><span>Days filled</span><b>{summ["days"]}</b></div>'
             f'<div class="ei-fact"><span>Total time</span><b>{summ["minutes"] // 60}h {summ["minutes"] % 60:02d}m</b></div>'
             f'<div class="ei-fact"><span>Manager rating</span><b>{rating["rating"] if rating else "&ndash;"}{"/" + str(ei.RATING_MAX) if rating else ""}</b></div></div>')
    head = f'<div class="ei-win-head">{gauge(prog["pts"], prog["weight"], "Productivity Index")}{facts}</div>'
    locked_note = f'<p class="ei-note">The rating is saved, so the timesheets are locked.</p>' if rating else ""
    if viewer == "self":
        allowed = [t - _dt.timedelta(days=i) for i in range(ei.PI_BACKFILL_DAYS + 1) if t - _dt.timedelta(days=i) >= s]
        try:
            sel = ei._d(pi_date) if pi_date else t
        except ValueError:
            sel = t
        if sel not in allowed:
            sel = t
        filled = {d for d, _m in summ["day_totals"]}
        chips = "".join(
            f'<button type="button" class="ei-day{" is-on" if d == sel else ""}{" is-filled" if d.isoformat() in filled else ""}" '
            f'onclick="{D}(\'pi_select_date\', JSON.stringify({{value:\'{d.isoformat()}\'}}))"><b>{"Today" if d == t else d.strftime("%a")}</b><span>{d.strftime("%d %b")}</span></button>' for d in allowed)
        form = _pi_form(sel, ei.pi_day_rows(conn, person.id, sel), editable and not rating)
        return (f'{head}<p class="ei-note">Fill one timesheet per day with the work you did and the time it took. You can fill today or any of the last {ei.PI_BACKFILL_DAYS} days. '
                f'Your reporting manager rates the Productivity Index once, in the last month of the cycle (from {opens.strftime("%d %b %Y")}).</p>{locked_note}'
                f'<div class="ei-days">{chips}</div>{form}<div class="ei-cats">{by_cat}</div>')
    # the manager: totals, the latest days (each opens its rows) and the one rating
    day_rows = []
    for d, mins in summ["day_totals"][:31]:
        rows = ei.pi_day_rows(conn, person.id, d)
        lines = "".join(f'<li><b>{escape(r["category"])}</b><span>{r["minutes"] // 60}h {r["minutes"] % 60:02d}m</span><i>{escape(r["note"])}</i></li>' for r in rows)
        day_rows.append(f'<details class="ei-dayrow"><summary><b>{ei._d(d).strftime("%a %d %b %Y")}</b><span>{mins // 60}h {mins % 60:02d}m</span></summary><ul>{lines}</ul></details>')
    chips = "".join(
        f'<button type="button" class="ei-rate{" is-on" if rating and rating["rating"] == n else ""}"{"" if (editable and is_open) else " disabled"} '
        f'onclick="{D}(\'pi_rate\', JSON.stringify({{cosmonaut_id:\'{escape(person.id)}\', rating:{n}}}))">{n}</button>' for n in range(1, ei.RATING_MAX + 1))
    rate_msg = (f'Give {escape(person.name)} one rating from 1 to {ei.RATING_MAX}.' if is_open
                else f'The rating opens on {opens.strftime("%d %b %Y")}, the last month of the cycle.')
    return (f'{head}<div class="ei-cats">{by_cat}</div>'
            f'<div class="ei-ratebox"><div><b>Productivity rating</b><p class="ei-note">{rate_msg}</p></div><div class="ei-rates" role="group" aria-label="Rating">{chips}</div></div>'
            f'<div class="ei-daylist">{"".join(day_rows) or "<p class=ei-note>No timesheet has been filled yet.</p>"}</div>')


def render_earning_panel(conn: Any, person: Any, cycle: Any, today: str, viewer: str, tab: str, editable: bool, qi_period: int = 0, pi_date: str = "",
                         names: Optional[Dict[str, str]] = None) -> str:
    """The Earning tab: the overall Earning gauge, the band's fixed KPI cards (RI / QI / PI) and the window of the chosen one.
    viewer = "self" (Set Goals: the cosmonaut) or "manager" (Direct Reports: the reporting manager rates)."""
    names = names or {}
    bd = ei.earning_breakdown(conn, person.band, cycle.id, person.id, cycle.start_date, cycle.end_date, today)
    items = bd["items"]
    if not items:
        return '<div class="gl-empty"><div class="gl-empty-title">No Earning indexes for this band.</div></div>'
    keys = [i["key"] for i in items]
    tab = tab if tab in keys else keys[0]
    prog = next(i for i in items if i["key"] == tab)
    action = "select_earning_index" if viewer == "self" else "select_reportee_earning_index"
    if tab == "RI":
        win = _ri_window(conn, person, cycle, prog, names)
    elif tab == "QI":
        win = _qi_window(conn, person, cycle, today, viewer, editable, qi_period, prog)
    else:
        win = _pi_window(conn, person, cycle, today, viewer, editable, pi_date, prog)
    ro = "" if editable else f'<div class="gl-readonly">{get_icon("lock", 15)}<span>This cycle is not active, so its Earning is view-only.</span></div>'
    return f"""
        <div class="ei-panel">
            <div class="ei-total"><div class="ei-total-txt"><b>Earning progress</b><small>{bd["pts"]:.1f} of {bd["weight"]} stars &middot; {len(items)} KPIs</small></div>{gauge(bd["pts"], bd["weight"], "Earning")}</div>
            {_kpi_cards(items, tab, action)}
            {ro}
            <section class="ei-window" aria-label="{escape(ei.INDEX_LABELS[tab])}"><div class="ei-win-title"><span class="ei-kpi-ico">{get_icon(_KPI_ICON[tab], 18)}</span><div role="heading" aria-level="3">{escape(ei.INDEX_LABELS[tab])}</div></div>{win}</section>
        </div>"""
