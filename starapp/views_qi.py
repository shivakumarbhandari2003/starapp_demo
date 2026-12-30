"""HTML of the Quality Index page (Set Goals for the cosmonaut, Direct Reports for the manager) and of its popup forms. Styles: `.qp-*` in css/components.css.
Forms are sent by StarAppBridge.qiSend: the form's data-action / data-fixed plus its named fields."""
from __future__ import annotations

import json
from html import escape
from typing import Any, Dict, Tuple

from starapp import earning_index as ei
from starapp import qi_plan
from starapp.views_common import empty_state, get_icon

D = "window.StarAppBridge.dispatchAction"
CAT_COLORS = {"Development": "#2563eb", "POC": "#7c3aed", "Meeting": "#d97706", "Upskilling": "#059669", "Idle": "#64748b"}


def _call(action: str, **payload: Any) -> str:
    return f"{D}('{action}', JSON.stringify({escape(json.dumps(payload))}))"


def _btn(label: str, action: str = "", cls: str = "btn-metal", icon: str = "", disabled: bool = False, **payload: Any) -> str:
    on = "" if disabled or not action else f' onclick="{_call(action, **payload)}"'
    return f'<button type="button" class="{cls} qp-btn"{on}{" disabled" if disabled else ""}>{get_icon(icon, 15) if icon else ""}<span>{label}</span></button>'


def _chip(text: str, kind: str = "") -> str:
    return f'<span class="qp-chip {kind}">{text}</span>'


def _cat(name: str) -> str:
    return f'<span class="qp-cat" style="--c:{CAT_COLORS.get(name, "#64748b")}">{escape(name)}</span>'


def _file(fid: str, name: str) -> str:
    return f'<button type="button" class="qp-file" title="{escape(name)}" onclick="{_call("open_qi_file", value=fid)}">{get_icon("file_text", 13)}<span>{escape(name)}</span></button>'


def _box(label: str, body: str) -> str:
    return f'<section class="qp-box"><span class="qp-lbl">{label}</span>{body}</section>'


def _row(t: Dict[str, Any], viewer: str, writable: bool, reviewable: bool, seen: Dict[str, str]) -> str:
    status, tid = t["status"], t["id"]
    proof = status in qi_plan.HAS_PROOF
    flag = seen.get(tid) or (t["flag"] if viewer == "manager" else "")
    note = escape(t["manager_comment"]) or "<em>&mdash;</em>"

    if status == "done":
        act = _chip("Accepted", "is-ok")
    elif viewer == "manager" and status == "sent" and reviewable:
        act = (_btn("Send back", "qi_form_open", "btn-secondary", kind="return", task_id=tid)
               + _btn("Approve", "qi_task_decide", icon="check", task_id=tid, decision="approve"))
    elif viewer == "manager" and status == "submitted":
        act = _chip("To review", "is-wait")                    # accepted or sent back from the View window, after seeing the proof
    elif viewer == "self" and writable and status in qi_plan.SENDABLE:
        act = _btn("Resend" if status == "returned" else "Send", "qi_task_send", icon="send", task_id=tid)
    elif viewer == "self" and writable and status in qi_plan.COMPLETABLE:
        act = _btn("Resubmit" if status == "redo" else "Complete", "qi_form_open", icon="check", kind="submit", task_id=tid)
    else:
        label = {"planned": "Not sent", "sent": "Awaiting approval", "returned": "Sent back", "approved": "Approved", "submitted": "Proof sent", "redo": "Sent back"}[status]
        act = _chip(label, "" if status == "planned" else ("is-ok" if status == "approved" else "is-wait"))
    edit = (f'<button type="button" class="qp-ico" title="Edit task" aria-label="Edit task" onclick="{_call("qi_form_open", kind="task", task_id=tid)}">{get_icon("edit", 15)}</button>'
            if viewer == "self" and writable else "<span></span>")
    mark = _chip("Edited", "is-wait") if flag else ""
    view = (_btn("View", "qi_form_open", "btn-metal" if viewer == "manager" and status == "submitted" and reviewable else "btn-secondary", "file_text",
                 kind="view", task_id=tid) if proof else "<em>Not submitted</em>")
    return (f'<div class="qp-row{" is-flag" if flag else ""}">{_cat(t["category"])}<div class="qp-task"><p>{escape(t["title"])} {mark}</p></div><div class="qp-files">{view}</div>'
            f'<div class="qp-mnote">{note}</div><div class="qp-act">{act}</div>{edit}</div>')


def _legacy(conn: Any, cycle_id: str, uid: str, month: int) -> str:
    """Entries sent before the monthly plan existed (two per month): kept and shown read only."""
    rows = conn.execute("SELECT id, note, file_name, rating FROM qi_submissions WHERE cycle_id = ? AND cosmonaut_id = ? AND period_no IN (?, ?) ORDER BY period_no",
                        (cycle_id, uid, month * 2 - 1, month * 2)).fetchall()
    items = "".join(f'<li><span>{escape(note or "")}</span>{_file(sid, fname) if fname else ""}{_chip(f"{rating}/{ei.RATING_MAX}", "is-ok") if rating is not None else ""}</li>'
                    for sid, note, fname, rating in rows)
    return f'<div class="qp-old"><b>Earlier entries</b><ul>{items}</ul></div>' if rows else ""


def render_qi_page(conn: Any, person: Any, cycle: Any, today: str, viewer: str, editable: bool, selected: int, seen: Dict[str, str]) -> Tuple[str, bool]:
    """(the page, whether New / Edited marks were cleared in the database)."""
    months = ei.cycle_months(cycle.start_date, cycle.end_date)
    cur = qi_plan.current_month(cycle.start_date, cycle.end_date, today)
    sel = selected if 1 <= selected <= len(months) else cur
    ratings = {r["no"]: r["sub"]["rating"] for r in ei.qi_rows(conn, cycle.id, person.id, cycle.start_date, cycle.end_date, today) if r["sub"] and r["sub"]["rating"] is not None}
    tabs = ""
    for m in months:
        n, on = m["no"], m["no"] == sel
        state = f"{ratings[n]:g}/{ei.RATING_MAX}" if n in ratings else ("Open" if n == cur and editable else ("" if n > cur else "Closed"))
        tabs += (f'<button type="button" class="gl-tab{" is-active" if on else ""}" role="tab" aria-selected="{"true" if on else "false"}" onclick="{D}(\'qi_select_period\', \'{n}\')">'
                 f'<span class="gl-tab-lbl">{escape(m["label"])}</span>'
                 + (f'<span class="gl-tab-count">{state}</span>' if state else "") + "</button>")

    label = months[sel - 1]["label"]
    name = months[sel - 1]["start"].strftime("%B")
    row = qi_plan.month_row(conn, cycle.id, person.id, sel)
    items = qi_plan.tasks(conn, cycle.id, person.id, sel)
    rating = row["rating"]
    cleared = False
    if viewer == "manager":
        items = [t for t in items if qi_plan.was_sent(t) or t["id"] in seen]     # drafts stay with the cosmonaut
        cleared = qi_plan.take_flags(conn, items, seen)
    writable = viewer == "self" and editable and sel == cur and rating is None
    reviewable = viewer == "manager" and editable and rating is None

    done = sum(t["status"] == "done" for t in items)
    summary = _chip(f"{done} of {len(items)} accepted", "is-ok" if done == len(items) else "") if items else ""
    head_act = _chip(f"Rated {rating}/{ei.RATING_MAX}", "is-ok") if rating is not None else ""
    if viewer == "manager" and editable and (rating is not None or qi_plan.ready_to_rate(items)):
        head_act += _btn(f"Rate {name}" if rating is None else "Edit rating", "qi_form_open", "btn-metal" if rating is None else "btn-secondary", "points",
                         kind="rate", month=sel, cosmonaut_id=person.id)

    body = "".join(_row(t, viewer, writable, reviewable, seen) for t in items)
    if not items:
        empty = ("Add the tasks you will work on this month." if writable else
                 (f"{label} has not started yet." if sel > cur else "No tasks for this month."))
        body = empty_state("clipboard", empty.rstrip("."))
    add = (f'<div class="qp-add">{_btn("Add task", "qi_form_open", "btn-secondary", "plus", kind="task", month=sel)}</div>' if writable else "")

    html = (f'<div class="qp-page"><div class="gl-tabs qi-months" role="tablist" aria-label="Months of the cycle">{tabs}</div>'
            f'<section class="qp-card"><header class="qp-head"><div class="qp-title" role="heading" aria-level="3">{name} tasks</div>{summary}<span class="qp-sp"></span>{head_act}</header>'
            f'<div class="qp-th"><span>Category</span><span>Task</span><span>Proof</span><span>Reporting manager note</span><span>Action</span><span></span></div>{body}{add}'
            f'{_legacy(conn, cycle.id, person.id, sel)}</section></div>')
    return html, cleared


# ------------------------------------------------------------------ popup forms
def _form(action: str, fixed: Dict[str, Any], fields: str, submit: str, extra: str = "", submit_attrs: str = "") -> str:
    return (f'<form class="qp-form" data-action="{action}" data-fixed="{escape(json.dumps(fixed))}" onsubmit="event.preventDefault(); window.StarAppBridge.qiSend(this, event.submitter);">'
            f'{fields}<p class="ei-err qp-err" role="alert" hidden></p><div class="qp-form-foot">{extra}<span class="qp-sp"></span>'
            f'<button type="button" class="btn-secondary qp-btn" onclick="{D}(\'close_modal\')">Cancel</button>'
            f'<button type="submit" class="btn-metal qp-btn"{submit_attrs}>{submit}</button></div></form>')


def _area(name: str, label: str, maxlen: int, placeholder: str, value: str = "", required: bool = True) -> str:
    return (f'<label class="qp-field"><span>{label}</span><textarea name="{name}" rows="4" maxlength="{maxlen}" placeholder="{placeholder}"{" required" if required else ""}>'
            f'{escape(value)}</textarea></label>')


def _category_dropdown(selected: str) -> str:
    opts = "".join(f'<label class="qp-opt" style="--c:{CAT_COLORS[c]}"><input type="radio" name="category" value="{c}"{" checked" if c == selected else ""} '
                   f'onchange="window.StarAppBridge.qiPickCategory(this)"><span>{c}</span></label>' for c in ei.TS_CATEGORIES)
    now = (f'<span class="qp-cat" style="--c:{CAT_COLORS[selected]}">{selected}</span>' if selected else '<span class="qp-ph">Select category</span>')
    return f'<div class="qp-field"><span>Category</span><details class="qp-dd"><summary>{now}{get_icon("chevron_down", 16)}</summary><div class="qp-menu">{opts}</div></details></div>'


def render_qi_form(conn: Any, cycle: Any, payload: Dict[str, Any], names: Dict[str, str]) -> Tuple[str, str]:
    """(title, body) of a popup: kind = task | submit | view | rate | return. The caller has checked that this person may open it."""
    kind, tid = payload.get("kind"), payload.get("task_id", "")
    t = qi_plan.task(conn, tid) if tid else None
    month = t["month_no"] if t else qi_plan.month_no(payload.get("month"))
    uid = t["cosmonaut_id"] if t else payload["cosmonaut_id"]
    name = ei.cycle_months(cycle.start_date, cycle.end_date)[month - 1]["start"].strftime("%B")
    if kind == "task":
        remove = (f'<button type="button" class="btn-secondary qp-btn is-danger" onclick="{_call("qi_task_delete", task_id=tid)}">{get_icon("trash", 14)}<span>Delete</span></button>'
                  if t and t["status"] != "done" else "")
        fields = _category_dropdown(t["category"] if t else "") + _area("title", "Task description", qi_plan.TITLE_MAX, "Describe the task&hellip;", t["title"] if t else "")
        return ("Edit task" if t else "Add task"), _form("qi_task_save", {"task_id": tid, "month": month}, fields, "Save" if t else "Add task", remove)
    if kind == "submit":
        fields = (f'<div class="qp-what">{_cat(t["category"])}<b>{escape(t["title"])}</b></div>'
                  f'<label class="qp-field"><span>Documents <small>up to {qi_plan.MAX_FILES} files, 5 MB in total</small></span><input type="file" name="files" multiple></label>'
                  + _area("note", "Note", qi_plan.NOTE_MAX, "What did you complete on this task?", t["note"], required=False))
        return "Complete task", _form("qi_task_submit", {"task_id": tid}, fields, "Submit to manager")
    if kind == "view":
        files = "".join(_file(x["id"], x["name"]) for x in next(x for x in qi_plan.tasks(conn, cycle.id, uid, month) if x["id"] == tid)["files"])
        by_manager = payload.get("by_manager")
        deciding = by_manager and t["status"] == "submitted" and qi_plan.month_row(conn, cycle.id, uid, month)["rating"] is None
        note = f'<p>{escape(t["note"])}</p>' if t["note"] else ""
        fields = (f'<div class="qp-what">{_cat(t["category"])}<b>{escape(t["title"])}</b></div>'
                  + _box("Submitted work", f'{note}<div class="qp-docs">{files or "<em>No documents attached</em>"}</div>'))
        if not deciding and t["manager_comment"]:
            fields += _box("Reporting manager note", f'<p>{escape(t["manager_comment"])}</p>')
        if not deciding:
            return "Task proof", fields
        fields += _area("comment", "Your note", qi_plan.COMMENT_MAX, "What do you think of this work?")
        back = '<button type="submit" class="btn-secondary qp-btn" name="decision" value="return">Send back</button>'
        return "Review proof", _form("qi_task_decide", {"task_id": tid}, fields, f'{get_icon("check", 14)}<span>Accept</span>', back,
                                     ' name="decision" value="approve"')
    if kind == "rate":
        row = qi_plan.month_row(conn, cycle.id, uid, month)
        scale = "".join(f'<label><input type="radio" name="rating" value="{n}" required{" checked" if row["rating"] == n else ""}><span>{n}</span></label>' for n in range(1, ei.RATING_MAX + 1))
        items = qi_plan.tasks(conn, cycle.id, uid, month)
        done = sum(x["status"] == "done" for x in items)
        fields = (f'<div class="qp-note"><b>{escape(names.get(uid, ""))}:</b> {done} of {len(items)} tasks accepted. Rating closes the month.</div>'
                  f'<fieldset class="qp-field"><legend>Rating</legend><div class="qp-scale">{scale}</div></fieldset>'
                  + _area("note", "Feedback", qi_plan.COMMENT_MAX, "Why this rating?", row["rating_note"], required=False))
        return f"Rate {name}", _form("qi_month_rate", {"month": month, "cosmonaut_id": uid}, fields, "Save rating")
    fields = _area("comment", "What has to change?", qi_plan.COMMENT_MAX, "Tell the cosmonaut what to fix&hellip;")
    return "Send back task", _form("qi_task_decide", {"task_id": tid, "decision": "return"}, fields, "Send back")
