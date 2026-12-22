"""StarApp 2.0 views: the band criteria panel (beside Set Goals), the global band-progress card, the cycle rating button / dialog, and the Guardian's Promote
dialog / table cell. Flat liquid-glass (`.bc-*` in css/components.css), no chart library; the progress bar is the same red -> green point gauge every cosmonaut
is measured with (`star_ui.star_cell`)."""
from html import escape
from typing import Any, Dict, List, Optional

from starapp.band_criteria import (BAND_LABELS, BADGE_SLOTS, CLIENT_OUTCOME_KRAS, CONTRIBUTION_KPIS, EARNING_KPIS, GOAL_PATTERN, POWERS, ROLE_FOCUS, ROLE_NAMES,
                                   STARS_PER_BADGE, cycle_slot, cycle_slot_label, cycle_year_label, kpi_share, minimum_badges_text, role_order, split_badges)
from starapp.cycles import _nice
from starapp.ratings import KEYS, LABELS
from starapp.star_ui import star_cell
from starapp.views_common import get_icon

_TAB_TITLES = {"learning": "Learning", "earning": "Earning", "contribution": "Contribution"}


def _num(x: float) -> str:
    return f"{x:g}"


# ============================================================================================================== criteria beside Set Goals
def _pill(extra_cls: str, icon: str, label: str, title: str, onclick: str = "", disabled: bool = False, badge: str = "", pressed: Optional[bool] = None) -> str:
    """A pill with exactly the look of the Learning / Earning / Contribution tabs (`.gl-tab`), used for Self Rate and Band criteria."""
    attrs = f' aria-pressed="{"true" if pressed else "false"}"' if pressed is not None else ""
    attrs += ' disabled aria-disabled="true"' if disabled else f' onclick="{onclick}"'
    return (f'<button type="button" class="gl-tab gl-act {extra_cls}{" is-active" if pressed else ""}" title="{escape(title)}"{attrs}>'
            f'<span class="gl-tab-ico">{get_icon(icon, 18)}</span><span class="gl-tab-lbl">{escape(label)}</span>{badge}</button>')


def render_criteria_toggle(is_open: bool) -> str:
    """Band criteria: opens the criteria in a side column (60 % goals / 40 % criteria); pressing it again closes it."""
    return _pill("bc-toggle", "target", "Band criteria", "Hide the criteria of your band" if is_open else "Show the criteria of your band beside your goals",
                 "window.StarAppBridge.dispatchAction('toggle_goals_criteria', '{}')", pressed=bool(is_open))


def render_self_rate_button(ctx: Dict[str, Any], subject_id: str) -> str:
    """Self Rate: same pill as the goal tabs. Enabled on the rating-window days; a check mark once sent; afterwards it opens the ratings read-only. The reason
    it is not available is in its tooltip (no helper text next to it)."""
    onclick = f"window.StarAppBridge.dispatchAction('open_rating_modal', JSON.stringify({{user_id:'{escape(subject_id)}'}}))"
    state, mine = ctx["state"], ctx.get("mine")
    if ctx["can_submit"]:
        return _pill("bc-rate-btn", "star", "Self Rate", "Rate this cycle: 1 to 5 for Learning, Earning and Contribution", onclick)
    if mine:
        return _pill("bc-rate-btn", "star", "Self Rate", "Submitted and locked. Open to view", onclick, badge=f'<span class="gl-tab-count" aria-hidden="true">{get_icon("check", 13)}</span>')
    if state in ("after", "closed"):
        return _pill("bc-rate-btn", "star", "Self Rate", f"View ratings. {ctx.get('why') or ''}".strip(), onclick)
    return _pill("bc-rate-btn", "lock", "Self Rate", ctx.get("why") or "Rating is not open", disabled=True)


def render_goal_add_button(tab: str, editable: bool) -> str:
    """Set Goals: the Add button of the Learning (Add goal) and Contribution (Add contribution) sections, shown in the title strip right of Band criteria."""
    if not editable or tab not in ("learning", "contribution"):
        return ""
    action, label = ("open_goal_add_modal", "Add goal") if tab == "learning" else ("open_contribution_picker", "Add contribution")
    return f'<button type="button" class="btn-metal lgl-add" onclick="window.StarAppBridge.dispatchAction(\'{action}\', \'{{}}\')">{get_icon("plus", 15)}<span>{label}</span></button>'


def render_goal_actions(*buttons: str) -> str:
    """Self Rate + Band criteria, in the same line as the Learning / Earning / Contribution pills."""
    inner = "".join(b for b in buttons if b)
    return f'<div class="gl-acts" role="group" aria-label="Rating and band criteria">{inner}</div>' if inner else ""


def render_year_cycle_picker(cycles: List[Any], selected_id: str, with_chip: bool = True, compact: bool = False, year_caption: str = "Performance year", icons: bool = True) -> str:
    """Set Goals and Dashboard: two dropdowns. 'Performance year' (2026 - 2027 ...) and 'Cycle' = the cycles created for that year, e.g. 'H1 - Apr-Sep - Cycle 1 (Jul-Dec 2026)'.
    Choosing a year opens its ongoing cycle (or, for a finished year, its last one); choosing a cycle opens it. Both use the `select_cycle` action, so the choice
    filters every cosmonaut page (they all read the same effective cycle). Cycles that have not started are never offered."""
    started = [c for c in cycles if getattr(c, "status", "") != "upcoming"]
    if not started:
        return ""
    by_year: Dict[str, List[Any]] = {}
    for c in sorted(started, key=lambda c: str(c.start_date)):
        by_year.setdefault(cycle_year_label(c.start_date) or "-", []).append(c)

    def current_of(year: str) -> Any:
        running = [c for c in by_year[year] if getattr(c, "status", "") in ("active", "evaluating")]
        return (running or by_year[year][-1:])[0]

    shown = next((c for c in started if c.id == selected_id), None) or max(started, key=lambda c: str(c.start_date))
    year = cycle_year_label(shown.start_date) or "-"
    year_opts = "".join(f'<option value="{escape(current_of(y).id)}"{" selected" if y == year else ""}>{escape(y)}</option>' for y in sorted(by_year, reverse=True))
    cycle_opts = "".join(f'<option value="{escape(c.id)}"{" selected" if c.id == shown.id else ""}>{escape(cycle_slot_label(cycle_slot(c.start_date)))} &middot; {escape(c.name)}</option>'
                         for c in by_year[year])

    def field(cap: str, icon: str, aria: str, opts: str, wrap_cls: str = "") -> str:
        fit = ""                                                                            # compact: the CSS shrink-wraps each dropdown to its longest option
        ico = f'<span class="cyp-ico">{get_icon(icon, 16)}</span>' if icons else ""
        return (f'<label class="cyp-year">{ico}<span class="cyp-cap">{cap}</span>'
                f'<span class="liquid-select-wrapper cyp-wrap {wrap_cls}"{fit}><select class="liquid-glass-control liquid-glass-select cyp-sel" aria-label="{aria}" '
                f'onchange="window.StarAppBridge.dispatchAction(\'select_cycle\', this.value)">{opts}</select></span></label>')

    live = getattr(shown, "status", "") in ("active", "evaluating")
    chip = f'<span class="cyp-chip {"is-live" if live else "is-ended"}">{"Active" if live else "Closed"}</span>'
    return (f'<div class="cyp{" is-fit" if compact else ""}">{field(year_caption, "calendar", "Performance year", year_opts)}'
            f'{field("Cycle", "clock", "Cycle of the performance year", cycle_opts, "is-cycle")}{chip if with_chip else ""}</div>')


def render_band_criteria_panel(band: str, track: str, tab: str, weights: Dict[str, int], slot: int = 1) -> str:
    """The owner's PDF for THIS person's band, laid out like an official document: a title block, the weightage table, then ONE numbered section for the
    open tab (1 Learning, 2 Earning, 3 Contribution) made of aligned tables. Shown beside the goal form so goals can be matched to it."""
    band = str(band or "").upper()
    lab = BAND_LABELS.get(band, {})
    tab = tab if tab in _TAB_TITLES else "learning"
    w = weights.get(tab, 0)
    wl, we, wc = weights.get("learning", 0), weights.get("earning", 0), weights.get("contribution", 0)
    num = {"learning": 1, "earning": 2, "contribution": 3}[tab]
    ON = ' class="is-on"'

    head = (f'<header class="bc-dhead"><div class="bc-kicker">Band criteria</div>'
            f'<div class="bc-dtitle" role="heading" aria-level="3">{escape(band)} &middot; {escape(lab.get("title", ""))}<small>{escape(lab.get("level", ""))}</small></div>'
            f'<p class="bc-dprof">{escape(lab.get("proficiency", ""))}</p></header>')
    weight_table = ('<table class="bc-wt" aria-label="Weightages of your band"><thead><tr>'
                    + "".join(f'<th scope="col"{ON if k == tab else ""}>{_TAB_TITLES[k]}</th>' for k in ("learning", "earning", "contribution"))
                    + '</tr></thead><tbody><tr>'
                    + "".join(f'<td{ON if k == tab else ""}>{v}%</td>' for k, v in (("learning", wl), ("earning", we), ("contribution", wc)))
                    + '</tr></tbody></table>')

    def kv(rows: List[Any]) -> str:
        return '<table class="bc-kv"><tbody>' + "".join(f'<tr><th scope="row">{escape(k)}</th><td>{v}</td></tr>' for k, v in rows) + '</tbody></table>'

    sec_title = f'<h4 class="bc-sh"><span class="bc-sn">{num}</span>{_TAB_TITLES[tab]} criteria ({w}%)</h4>'
    body = ""
    if tab == "learning":
        slots = BADGE_SLOTS.get(band, [])
        if not slots:
            body = f'<p class="bc-note">There is no Learning weightage at {escape(band)}: badges are optional. Choose the ones that support your enterprise priorities.</p>'
        else:
            need = {p: sum(1 for _c, pw, _n in slots if pw == p) for p in POWERS}
            total = len(slots)
            this, other = split_badges(band, slot), split_badges(band, 2 if slot == 1 else 1)
            nb = BAND_LABELS.get(f"B{int(band[1:]) + 1}", {}) if band[1:].isdigit() and int(band[1:]) < 6 else {}
            facts = kv([
                ("This cycle", f"{cycle_slot_label(slot)}: {sum(this.values())} of the {total} badges (Tech {this['Tech']}, Domain {this['Domain']}, Leadership {this['Leadership']}); "
                               f"the other {sum(other.values())} are set in the next cycle"),
                (f"To move up{(' to ' + nb.get('title', '')) if nb else ''}",
                 f"{total} badges: {need['Tech']} Tech, {need['Domain']} Domain, {need['Leadership']} Leadership, over your two cycles"),
                ("Pass mark", "75%+ on each badge, within the agreed timeline"),
            ])
            split_rows = "".join(
                f'<tr><th scope="row">{p}</th><td{ON if slot == 1 else ""}>{split_badges(band, 1)[p]}</td><td{ON if slot == 2 else ""}>{split_badges(band, 2)[p]}</td><td>{need[p]}</td></tr>'
                for p in POWERS)
            split_tbl = (f'<h5 class="bc-sub">{num}.2 Badges to set in each cycle</h5><div class="bc-table-wrap"><table class="bc-dt bc-split" aria-label="Badges per cycle">'
                         f'<thead><tr><th scope="col">Power</th><th scope="col"{ON if slot == 1 else ""}>{escape(cycle_slot_label(1))}</th><th scope="col"{ON if slot == 2 else ""}>{escape(cycle_slot_label(2))}</th>'
                         f'<th scope="col">Year</th></tr></thead><tbody>{split_rows}</tbody>'
                         f'<tfoot><tr><th scope="row">Total</th><td{ON if slot == 1 else ""}>{sum(split_badges(band, 1).values())}</td><td{ON if slot == 2 else ""}>{sum(split_badges(band, 2).values())}</td>'
                         f'<td>{total}</td></tr></tfoot></table></div>'
                         f'<p class="bc-fine">The minimum of each Power is shared equally between the two cycles; when it is odd, the extra badge goes to Cycle 1 or Cycle 2 in turn so the two cycles stay equal.</p>')
            rows, n = [], 0
            for p in POWERS:
                if not need[p]:
                    continue
                rows.append(f'<tr class="bc-grp"><th colspan="3" scope="colgroup">{p}<em>{need[p]} badge{"s" if need[p] != 1 else ""}</em></th></tr>')
                for c, pw, name in slots:
                    if pw == p:
                        n += 1
                        rows.append(f'<tr class="bc-slot"><td class="c-no">{n}</td><td>{escape(name)}</td><td class="c-code">{escape(c)}</td></tr>')
            badges = (f'<h5 class="bc-sub">{num}.3 Mandatory badges</h5><div class="bc-table-wrap"><table class="bc-dt"><thead><tr><th class="c-no" scope="col">No.</th>'
                      f'<th scope="col">Badge</th><th class="c-code" scope="col">Capabilities</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
                      f'<p class="bc-fine">Period achievement = badges earned with 75%+ within time &divide; badges allocated.</p>')
            order = role_order(band, track)
            role_html = ""
            if order:
                role = ROLE_NAMES.get(str(track).upper(), "your role")
                art = "an" if role[:1].lower() in "aeiou" else "a"
                orows = "".join(f'<tr><td class="c-no">{i}</td><td>{escape(nme)}</td><td class="c-code">{escape(c)}</td></tr>' for i, (c, nme) in enumerate(order, 1))
                role_html = (f'<h5 class="bc-sub">{num}.4 Suggested order for {art} {escape(role)}</h5>'
                             f'<p class="bc-fine is-first">{escape(ROLE_FOCUS.get(str(track).upper(), ""))}</p>'
                             f'<div class="bc-table-wrap"><table class="bc-dt"><thead><tr><th class="c-no" scope="col">Order</th><th scope="col">Badge</th>'
                             f'<th class="c-code" scope="col">Capabilities</th></tr></thead><tbody>{orows}</tbody></table></div>'
                             f'<p class="bc-fine">A guide only: every mandatory badge above is still required.</p>')
            body = f'<p class="bc-note is-first">{escape(minimum_badges_text(band))}</p><h5 class="bc-sub">{num}.1 Summary</h5>{facts}{split_tbl}{badges}{role_html}'
    else:
        kpis = (EARNING_KPIS if tab == "earning" else CONTRIBUTION_KPIS).get(band, [])
        share = kpi_share(w, len(kpis))
        facts = kv([("Weightage", f"{w}% of your cycle"), ("KPIs", f"{len(kpis)}, each carrying {_num(share)}%")])
        rows = "".join(f'<tr><td class="c-no">{i}</td><td>{escape(k)}</td><td>{escape(m)}</td><td class="c-share">{_num(share)}%</td></tr>' for i, (k, m) in enumerate(kpis, 1))
        table = (f'<div class="bc-table-wrap"><table class="bc-table bc-dt is-kpi"><thead><tr><th class="c-no" scope="col">No.</th><th scope="col">KPI</th>'
                 f'<th scope="col">Measured by</th><th class="c-share" scope="col">Share</th></tr></thead><tbody>{rows}</tbody>'
                 f'<tfoot><tr><td></td><td colspan="2">Total</td><td class="c-share">{_num(round(share * len(kpis), 2))}%</td></tr></tfoot></table></div>')
        if tab == "earning":
            notes = '<p class="bc-fine">Earning targets are agreed with your manager or BU leader; do not invent them. Earning is not scored automatically yet.</p>'
        else:
            notes = ('<p class="bc-fine">Contribution is chosen from the list the Guardian maintains (Add contribution). Points are earned only when the task is done, '
                     'the outcome is shown and your manager approves it.</p>')
        if band in ("B4", "B5", "B6"):
            notes += f'<p class="bc-fine">Client outcomes to consider at {escape(band)}: {escape(CLIENT_OUTCOME_KRAS)}.</p>'
        body = f'<h5 class="bc-sub">{num}.1 Summary</h5>{facts}<h5 class="bc-sub">{num}.2 KPIs</h5>{table}{notes}'
    foot = f'<footer class="bc-dfoot">{get_icon("edit", 14)}<span>{escape(GOAL_PATTERN)}. Share the measure, the timeline and the evidence so your manager can approve it.</span></footer>'
    return f'<section class="bc-panel" aria-label="Band criteria"><div class="bc-doc">{head}{weight_table}{sec_title}{body}{foot}</div></section>'


# ============================================================================================================== global band progress
def render_progress_mini(p: Dict[str, Any]) -> str:
    """A compact version for the Guardian's table cell."""
    if not p or p.get("status") == "none":
        return '<span class="bc-mini-none">&ndash;</span>'
    if p["status"] == "top":
        return f'<div class="bc-mini"><b>{escape(p["band"])}</b><span>top band</span></div>'
    return (f'<div class="bc-mini" title="{p["earned_total"]} of {p["need_total"]} mandatory badges of {escape(p["band"])}">'
            f'<div class="bc-mini-top"><b>{p["earned_total"]} / {p["need_total"]}</b><span>{escape(p["band"])} &rarr; {escape(p["next_band"])}</span></div>'
            f'<div class="bc-mini-bar"><i style="width:{p["pct"]}%"></i></div></div>')


def render_promote_cell(user_id: str, name: str, p: Dict[str, Any], pending: Optional[Dict[str, Any]], promotable: bool) -> str:
    """Progress + the Promote button (always shown unless there is no next band; only the Guardian can use it - the server decides)."""
    mini = render_progress_mini(p)
    if pending:
        act = (f'<div class="bc-pend"><span>{get_icon("clock", 13)}Waiting: {escape(pending["to_band"])} at next cycle</span>'
               f'<button type="button" class="bc-linkbtn" onclick="event.stopPropagation(); window.StarAppBridge.dispatchAction(\'cancel_promotion\', JSON.stringify({{user_id:\'{escape(user_id)}\'}}))">Cancel</button></div>')
    elif promotable:
        act = (f'<button type="button" class="btn-metal bc-promote" onclick="event.stopPropagation(); window.StarAppBridge.dispatchAction(\'open_promote_confirm\', '
               f'JSON.stringify({{user_id:\'{escape(user_id)}\'}}))" title="Promote {escape(name)} to {escape(p.get("next_band", ""))}">{get_icon("award", 14)}<span>Promote</span></button>')
    else:
        act = ""
    return f'<div class="bc-pcell">{mini}{act}</div>'


def render_promote_confirm_modal(user: Any, p: Dict[str, Any], running_cycle_name: str = "") -> str:
    nb, lab = p["next_band"], BAND_LABELS.get(p["next_band"], {})
    gauge = star_cell({"actual": p["stars"], "target": p["stars_need"], "pct": p["pct"], "over": False}, "Band progress")
    short = ""
    if p["status"] != "ready":
        left = p["need_total"] - p["earned_total"]
        short = (f'<div class="rc-note is-warn"><strong>The mandatory badges are not complete</strong>'
                 f'<span>{escape(user.name)} has {p["earned_total"]} of {p["need_total"]} mandatory badges of {escape(p["band"])} ({left} to go). You can still promote: the decision is yours.</span></div>')
    when = (f'A cycle is running ({escape(running_cycle_name)}), so the move waits and is applied when the next cycle starts.' if running_cycle_name
            else "No cycle is running, so the band changes now.")
    return f"""
    <div class="cy-warn bc-promote-dlg">
        <div class="bc-promote-who"><b>{escape(user.name)}</b><span>{escape(p["band"])} &middot; {escape(p["title"])} <i>&rarr;</i> {escape(nb)} &middot; {escape(lab.get("title", ""))}</span></div>
        <div class="bc-pg-gauge">{gauge}</div>
        {short}
        <p class="cy-warn-text">{escape(when)} Their band progress starts again from zero in {escape(nb)}. Past cycles keep the band they were in. A promotion that has already been applied cannot be undone.</p>
        <div class="cy-new-foot">
            <button type="button" class="btn-secondary" onclick="window.StarAppBridge.dispatchAction('close_modal', '{{}}')">Cancel</button>
            <button type="button" class="btn-metal cy-save" onclick="window.StarAppBridge.dispatchAction('promote_cosmonaut', JSON.stringify({{user_id:'{escape(user.id)}'}}))">{get_icon("award", 15)}<span>Promote to {escape(nb)}</span></button>
        </div>
    </div>"""


# ============================================================================================================== ratings
def _scores_line(r: Optional[Dict[str, Any]]) -> str:
    if not r:
        return '<span class="bc-none">not given</span>'
    return "".join(f'<span class="bc-rv"><small>{LABELS[k]}</small><b>{int(r[k])}</b></span>' for k in KEYS)


def render_candidate_ratings(ratings: Dict[str, Any], self_name: str, manager_name: str, seen: bool = True) -> str:
    """The Guardian's candidate dialog: the self rating and the reporting manager's rating SIDE BY SIDE, one card each: the average of the three as a ring and
    one bar per metric (1 to 5). `seen` False = the numbers are still hidden (not the Guardian, window not over)."""
    def card(role: str, title: str, hint: str) -> str:
        r = ratings.get(role)
        if r and seen:
            avg = sum(int(r[k]) for k in KEYS) / len(KEYS)
            rows = "".join(f'<div class="cd-mb"><span>{LABELS[k]}</span><div class="cd-bar"><i style="width:{int(r[k]) * 20}%"></i></div><b>{int(r[k])}</b></div>' for k in KEYS)
            body = (f'<div class="cd-rc is-{role}"><div class="cd-ring" style="--p:{avg / 5 * 100:.1f}%" role="img" aria-label="Average {avg:.1f} of 5" title="Average of the three"><b>{avg:.1f}</b></div>'
                    f'<div class="cd-mbs">{rows}</div></div>')
        elif r:
            body = '<div class="cd-rate-empty">Submitted, shown when the rating window ends</div>'
        else:
            body = '<div class="cd-rate-empty">Not given yet</div>'
        return (f'<section class="cd-sec"><div class="cd-sec-head"><span class="cd-sec-ico">{get_icon("star", 16)}</span><h4>{title}</h4><span class="cd-sec-hint">{hint}</span></div>'
                f'<div class="cd-sec-body">{body}</div></section>')
    return ('<div class="cd-two cd-rate-pair">' + card("self", "Self rating", f"by {escape(self_name)}")
            + card("manager", "Manager rating", (f"by {escape(manager_name)}" if manager_name else "no reporting manager")) + '</div>')


def render_rating_controls(ctx: Dict[str, Any], subject_id: str, subject_name: str = "", own: bool = True) -> str:
    """The Rating button (Set Goals: 'Rate this cycle' / Direct Reports: 'Rate <name>') and the state chip next to it. Enabled only on the window days."""
    if not ctx.get("role"):
        return ""
    state, mine = ctx["state"], ctx.get("mine")
    who = "this cycle" if own else subject_name
    pay = f"JSON.stringify({{user_id:'{escape(subject_id)}'}})"
    if ctx["can_submit"]:
        return (f'<span class="bc-rate"><button type="button" class="btn-metal bc-rate-btn" onclick="window.StarAppBridge.dispatchAction(\'open_rating_modal\', {pay})">'
                f'{get_icon("star", 15)}<span>Rate {escape(who)}</span></button></span>')
    if mine or state in ("after", "closed"):
        label = "View ratings" if (state in ("after", "closed") or mine) else "Rating"
        return (f'<span class="bc-rate"><button type="button" class="btn-secondary bc-rate-btn" onclick="window.StarAppBridge.dispatchAction(\'open_rating_modal\', {pay})">'
                f'{get_icon("star", 15)}<span>{label}</span></button>'
                f'<span class="bc-rate-note">{"Submitted and locked" if mine else "The rating window has ended"}</span></span>')
    note = ctx.get("why") or "Rating is not open"
    if state == "before":
        note = note.replace("opens on", "opens on")
    return (f'<span class="bc-rate"><button type="button" class="btn-secondary bc-rate-btn" disabled aria-disabled="true" title="{escape(note)}">'
            f'{get_icon("lock", 14)}<span>Rate {escape(who)}</span></button><span class="bc-rate-note">{escape(note)}</span></span>')


def render_rating_modal(ctx: Dict[str, Any], subject: Any, cycle: Any, summary_html: str = "") -> str:
    own = ctx["role"] == "self"
    title = "your" if own else f"{escape(subject.name)}'s"
    head = (f'<div class="bc-rate-head"><b>Rating of {title} cycle: {escape(cycle.name)}</b>'
            f'<span>Rating window {escape(_nice(cycle.rating_start or ""))} to {escape(_nice(cycle.rating_end or ""))} &middot; three numbers from 1 (lowest) to 5 (highest)</span></div>')
    data = f'<div class="bc-rate-data"><div class="bc-rate-data-h">What the cycle shows</div>{summary_html}</div>' if summary_html else ""
    if ctx["can_submit"]:
        rows = ""
        for k in KEYS:
            rows += (f'<div class="bc-scale-row"><span class="bc-scale-l">{LABELS[k]}</span><div class="bc-scale" role="radiogroup" aria-label="{LABELS[k]}">'
                     + "".join(f'<label class="bc-pick"><input type="radio" name="{k}" value="{n}"><span>{n}</span></label>' for n in range(1, 6)) + '</div></div>')
        js = ("event.preventDefault(); var f=this; function v(n){var e=f.querySelector('input[name='+n+']:checked'); return e ? e.value : ''}; "
              f"window.StarAppBridge.dispatchAction('submit_cycle_rating', JSON.stringify({{user_id:'{escape(subject.id)}', learning:v('learning'), earning:v('earning'), contribution:v('contribution')}}));")
        return (f'<form class="bc-rate-form" onsubmit="{js}">{head}{data}{rows}'
                f'<p class="cy-new-note">Once you send it, it is locked. {"Your manager sees it when the rating window ends." if own else "The person sees it when the rating window ends."}</p>'
                f'<div class="cy-new-foot"><button type="button" class="btn-secondary" onclick="window.StarAppBridge.dispatchAction(\'close_modal\', \'{{}}\')">Cancel</button>'
                f'<button type="submit" class="btn-metal cy-save">{get_icon("check", 15)}<span>Send rating</span></button></div></form>')
    mine_label = "Your rating" if own else "Your rating of them"
    other_label = "Your manager's rating" if own else "Their own rating"
    other_html = ""
    if ctx.get("other") or ctx["state"] in ("after", "closed"):
        other_html = f'<div class="bc-rate-line"><span>{other_label}</span><div>{_scores_line(ctx.get("other"))}</div></div>'
    elif ctx["state"] in ("open", "before"):
        other_html = '<div class="bc-rate-line is-hidden"><span>The other side</span><div><span class="bc-none">hidden until the rating window ends</span></div></div>'
    return (f'<div class="bc-rate-form">{head}{data}<div class="bc-rate-line"><span>{mine_label}</span><div>{_scores_line(ctx.get("mine"))}</div></div>{other_html}'
            f'<p class="cy-new-note">{escape(ctx.get("why") or "")}</p>'
            f'<div class="cy-new-foot"><button type="button" class="btn-secondary" onclick="window.StarAppBridge.dispatchAction(\'close_modal\', \'{{}}\')">Close</button></div></div>')


def render_rating_summary(metrics: Dict[str, Any], badges_earned: int) -> str:
    """The cycle's numbers next to the rating: the three point gauges and the badges earned."""
    cells = "".join(f'<div class="bc-sum"><div class="bc-sum-h">{LABELS[k]}</div>{star_cell(metrics.get(k), LABELS[k])}</div>' for k in KEYS)
    return f'<div class="bc-sums">{cells}</div><div class="bc-sum-foot">{get_icon("award", 14)}<span>{badges_earned} badge{"s" if badges_earned != 1 else ""} earned in this cycle</span></div>'
