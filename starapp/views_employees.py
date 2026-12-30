"""Guardian > Employees: the table of everyone, the edit panel beside it and the dialogs. Rules and data live in `starapp.employees`."""
import base64
import json
from html import escape
from typing import Any, Dict, List, Optional, Tuple

from starapp.views_common import empty_state, get_icon

_XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _call(action: str, payload: str = "{}") -> str:
    """An onclick value that dispatches `action` with a fixed text payload."""
    return f"window.StarAppBridge.dispatchAction({escape(json.dumps(action))}, {escape(json.dumps(payload))})"


def _filter(band: str, query_js: str, band_js: str = "") -> str:
    return f"window.StarAppBridge.dispatchAction('filter_employees', JSON.stringify({{band:{band_js or escape(json.dumps(band))}, q:{query_js}}}))"


def _button(label: str, icon: str, action: str, payload: str = "{}", cls: str = "btn-secondary") -> str:
    return f'<button type="button" class="{cls} em-btn" onclick="{_call(action, payload)}">{get_icon(icon, 15)}<span>{label}</span></button>'


def _options(items: List[Tuple[str, str]], selected: str) -> str:
    return "".join(f'<option value="{escape(v)}"{" selected" if v == selected else ""}>{escape(label)}</option>' for v, label in items)


def render_employee_tools(people: List[Dict[str, Any]], bands: Tuple[str, ...], band: str, query: str) -> str:
    """Band dropdown, search, export / add: they sit on the title's own line."""
    counts = [("all", f"All bands ({len(people)})")] + [(b, f"Band {b} ({sum(1 for p in people if p['band'] == b)})") for b in bands]
    clear = (f'<button type="button" class="dr-clear" aria-label="Clear search" onclick="{_filter(band, escape(json.dumps("")))}">{get_icon("x", 14)}</button>') if query else ""
    return f"""
    <div class="cc-tools em-tools">
        <div class="liquid-select-wrapper cc-bandpick"><select class="liquid-glass-control liquid-glass-select" aria-label="Filter by Band"
            onchange="{_filter('', escape(json.dumps(query)), 'this.value')}">{_options(counts, band)}</select></div>
        <form class="dr-search cc-search" role="search" onsubmit="event.preventDefault(); {_filter(band, 'this.elements.q.value')}">
            <span class="dr-search-ico">{get_icon("search", 15)}</span>
            <input class="liquid-glass-control" name="q" type="text" maxlength="60" value="{escape(query)}" placeholder="Search name, ID or email" aria-label="Search employees" autocomplete="off">{clear}</form>
        {_button("Export", "download", "export_employees")}
        {_button("Add employee", "plus", "edit_employee", "new", "btn-metal")}
    </div>
    """


def _points(earned: Any, target: int) -> str:
    if not target:
        return '<td class="em-num"><span class="sm-dash">&ndash;</span></td>'
    pct = min(100, round(earned * 100 / target))
    return f'<td class="em-num"><b>{earned}</b> / {target}<span class="em-bar" aria-hidden="true"><i style="width:{pct}%"></i></span></td>'


def render_employees_page(shown: List[Dict[str, Any]], scores: Dict[str, Dict[str, Any]], total_matches: int, cycle_name: str) -> str:
    rows = ""
    for p in shown:
        s = scores[p["id"]]
        status = '<span class="em-status is-on">Active</span>' if p["active"] else '<span class="em-status">Inactive</span>'
        rows += f"""
            <tr>
                <td class="cc-id">{p["emp_id"]}</td>
                <td class="em-name"><b>{escape(p["name"])}</b><small title="{escape(p["email"])}">{escape(p["email"])}</small></td>
                <td><span class="cc-band">{escape(p["band"])}</span></td>
                <td class="em-manager">{escape(p["manager"]) or "&ndash;"}</td>
                {_points(s["learning"], s["learning_target"])}{_points(s["earning"], s["earning_target"])}{_points(s["contribution"], s["contribution_target"])}
                <td class="em-num"><b>{s["total"]}</b></td>
                <td>{status}</td>
                <td><button type="button" class="btn-secondary em-edit" aria-label="Edit {escape(p["name"])}" onclick="{_call("edit_employee", p["id"])}">{get_icon("edit", 14)}<span>Edit</span></button></td>
            </tr>"""
    if not shown:
        rows = '<tr><td colspan="10">' + empty_state("search", "No one matches") + '</td></tr>'
    more = (f'<button type="button" class="btn-secondary dr-more cc-more" onclick="{_call("show_more_employees")}">Show more ({total_matches - len(shown)} left)</button>'
            if total_matches > len(shown) else "")
    return f"""
    <div class="cc-page">
        <h2 class="cc-title">Employees</h2>
        <p class="em-period">Points: {escape(cycle_name)}</p>
            <div class="cc-table-wrap em-table-wrap">
                <table class="cc-table em-table">
                    <thead><tr><th>ID</th><th>Name</th><th>Band</th><th class="em-manager">Reporting manager</th><th>Learning</th><th>Earning</th><th>Contribution</th><th>Total</th><th>Status</th><th aria-label="Edit"></th></tr></thead>
                    <tbody>{rows}</tbody>
                </table>
            </div>
        {more}
    </div>
    """


def _employee_form(person: Optional[Dict[str, Any]], bands: Tuple[str, ...], tracks: Dict[str, str], managers: List[Dict[str, Any]],
                   heads: List[Dict[str, Any]], note: str, buttons: str) -> str:
    """The editable fields, for the Edit and Add dialogs."""
    p = person or {}
    uid = p.get("id", "")
    manager_items = [("", "No reporting manager")] + [(m["id"], f"{m['name']} ({m['band']})") for m in managers if m["id"] != uid]
    head_items = [("", "No BU head")] + [(h["id"], h["name"]) for h in heads]

    def field(label: str, control: str) -> str:
        return f'<label class="em-field"><span>{label}</span>{control}</label>'

    def text(name: str, kind: str, limit: int) -> str:
        return f'<input class="liquid-glass-control em-input" name="{name}" type="{kind}" required maxlength="{limit}" value="{escape(p.get(name, ""))}" autocomplete="off">'

    def select(name: str, items: List[Tuple[str, str]], value: str) -> str:
        return f'<select class="liquid-glass-control em-input" name="{name}">{_options(items, value)}</select>'

    note_html = f'<p class="em-note">{escape(note)}</p>' if note else ""
    return f"""
        <form class="em-form" onsubmit="event.preventDefault(); window.StarAppBridge.dispatchAction('save_employee', JSON.stringify(Object.fromEntries(new FormData(this))))">
            <input type="hidden" name="id" value="{escape(uid)}">
            {field("Full name", text("name", "text", 80))}
            {field("Email", text("email", "email", 190))}
            {field("Band", select("band", [(b, b) for b in bands], p.get("band", "B1")))}
            {field("Role", select("track", list(tracks.items()), p.get("track_code", "")))}
            {field("Reporting manager", select("manager_id", manager_items, p.get("manager_id", "")))}
            {field("BU head", select("bu_head_id", head_items, p.get("bu_head_id", "")))}
            {note_html}
            {buttons}
        </form>
    """


def _save_button(label: str) -> str:
    return f'<button type="submit" class="btn-metal em-btn em-save">{get_icon("check", 15)}<span>{label}</span></button>'


def render_add_employee(bands: Tuple[str, ...], tracks: Dict[str, str], managers: List[Dict[str, Any]], heads: List[Dict[str, Any]]) -> str:
    buttons = f'<div class="em-dialog-foot">{_button("Cancel", "x", "close_modal")}{_save_button("Add employee")}</div>'
    return f'<div class="em-dialog em-add">{_employee_form(None, bands, tracks, managers, heads, "", buttons)}</div>'


def render_edit_employee(person: Dict[str, Any], bands: Tuple[str, ...], tracks: Dict[str, str], managers: List[Dict[str, Any]],
                         heads: List[Dict[str, Any]], pending_band: str = "") -> str:
    uid = person["id"]
    note = f"Band {pending_band} applies when the next cycle starts." if pending_band else ""
    state = (_button("Deactivate", "lock", "confirm_employee_status", uid, "btn-secondary em-danger") if person["active"]
             else _button("Activate", "check", "confirm_employee_status", uid))
    buttons = f'<div class="em-dialog-foot"><span class="em-state">{state}</span>{_button("Cancel", "x", "close_modal")}{_save_button("Save changes")}</div>'
    who = escape(f"{person['emp_id']} · {person['name']} · {person['band']} {person['band_title']}")
    form = _employee_form({**person, "band": pending_band or person["band"]}, bands, tracks, managers, heads, note, buttons)
    return f'<div class="em-dialog em-edit-dialog"><p class="em-who">{who}</p>{form}</div>'


def render_confirm(message: str, action: str, user_id: str, label: str) -> str:
    return f"""
    <div class="em-dialog"><p>{escape(message)}</p>
        <div class="em-dialog-foot">{_button("Cancel", "x", "close_modal")}{_button(label, "check", action, user_id, "btn-metal")}</div></div>
    """


def render_password(people: List[Tuple[str, str, str]]) -> str:
    """Temporary passwords, shown once: (name, email, password)."""
    rows = "".join(f'<tr><td>{escape(n)}</td><td>{escape(e)}</td><td><code class="em-code">{escape(pw)}</code></td></tr>' for n, e, pw in people)
    return f"""
    <div class="em-dialog"><p><b>Copy these now.</b> They are not stored in readable form and cannot be shown again.</p>
        <div class="em-scroll"><table class="em-mini"><thead><tr><th>Name</th><th>Email</th><th>Temporary password</th></tr></thead><tbody>{rows}</tbody></table></div>
        <div class="em-dialog-foot">{_button("Done", "check", "close_modal", "{}", "btn-metal")}</div></div>
    """


def render_export(filename: str, content: bytes, summary: str) -> str:
    data = base64.b64encode(content).decode("ascii")
    return f"""
    <div class="em-dialog"><p>{escape(summary)}</p>
        <div class="em-dialog-foot">{_button("Close", "x", "close_modal")}
            <a class="btn-metal em-btn" download="{escape(filename)}" href="data:{_XLSX_TYPE};base64,{data}">{get_icon("download", 15)}<span>Download Excel</span></a></div></div>
    """
