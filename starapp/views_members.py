"""The Cycle members dialog: everyone on the left who is not in the cycle, everyone in it on the right. Moving, filtering and searching happen in the
browser (`StarAppBridge.members`); only Start / Save talks to the server."""
from html import escape
from typing import Any, Dict, List, Set

from starapp.views_common import empty_state, get_icon


def _initials(name: str) -> str:
    words = name.split() or ["?"]
    return (words[0][:1] + (words[-1][:1] if len(words) > 1 else "")).upper()


def _row(person: Dict[str, Any], order: int, inside: bool) -> str:
    name = escape(person["name"])
    return (f'<li class="cm-row" data-id="{escape(person["id"])}" data-order="{order}" data-band="{escape(person["band"])}" '
            f'data-text="{escape((person["emp_id"] + " " + person["name"]).lower())}">'
            f'<i class="cm-av" aria-hidden="true">{escape(_initials(person["name"]))}</i>'
            f'<div class="cm-who"><b title="{name}">{name}</b><small>{escape(person["emp_id"])}</small></div>'
            f'<span class="cc-band">{escape(person["band"])}</span>'
            f'<button type="button" class="cm-move" data-cmd="move" aria-label="{"Remove" if inside else "Add"} {name}">{"&minus;" if inside else "+"}</button></li>')


def render_members_modal(cycle: Any, people: List[Dict[str, Any]], excluded: Set[str], bands: tuple) -> str:
    starting = cycle.status == "upcoming"
    outside = [_row(p, n, False) for n, p in enumerate(people) if p["id"] in excluded]
    inside = [_row(p, n, True) for n, p in enumerate(people) if p["id"] not in excluded]
    tabs = "".join(
        f'<button type="button" role="tab" class="cm-tab{" is-on" if b == "all" else ""}" data-cmd="band" data-band="{b}" aria-selected="{"true" if b == "all" else "false"}">'
        f'{"All" if b == "all" else b}<em>{len(people) if b == "all" else sum(p["band"] == b for p in people)}</em></button>' for b in ("all", *bands))

    def column(side: str, title: str, action: str, rows: List[str]) -> str:
        return (f'<section class="cm-col is-{side}" data-side="{side}"><header><span>{title} &middot; <b class="cm-n">{len(rows)}</b></span>'
                f'<button type="button" class="cm-all" data-cmd="all"{"" if rows else " disabled"}>{action}</button></header><ul>{"".join(rows)}</ul>'
                f'<div class="cm-none"{" hidden" if rows else ""}>{empty_state("users", "No one here", small=True)}</div></section>')

    def save(label: str, icon: str) -> str:
        return (f'<button type="button" class="btn-metal em-btn" data-cmd="save" data-cycle="{escape(cycle.id)}" data-start="{"1" if starting and label == "Start cycle" else ""}">'
                f'{get_icon(icon, 15)}<span>{label}</span></button>')

    buttons = (save("Save", "check") + save("Start cycle", "rocket")) if starting else save("Save", "check")
    return f"""
    <div class="cm" onclick="window.StarAppBridge.members(this, event.target)">
        <div class="cm-bar">
            <input type="search" class="liquid-glass-control cm-search" placeholder="Search name or ID" aria-label="Search name or ID" autocomplete="off"
                oninput="window.StarAppBridge.members(this.closest('.cm'))">
            <div class="cm-tabs" role="tablist" aria-label="Band">{tabs}</div>
        </div>
        <div class="cm-cols">{column("out", "Not in cycle", "Add all", outside)}{column("in", "In cycle", "Remove all", inside)}</div>
        <div class="cm-foot"><strong><span class="cm-total">{len(inside)}</span> in this cycle</strong>
            <button type="button" class="btn-secondary em-btn" data-cmd="close">{get_icon("x", 15)}<span>Cancel</span></button>{buttons}</div>
    </div>
    """
