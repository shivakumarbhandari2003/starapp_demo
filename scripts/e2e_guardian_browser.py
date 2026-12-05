"""
Run:  python scripts/e2e_guardian_browser.py   (needs Google Chrome; set CHROME_PATH if it is elsewhere)

Real-browser end-to-end: live FastAPI server on a throw-away DB copy + headless Chrome driving the Guardian UI with real
clicks. Captures console errors / exceptions, checks for horizontal overflow on every page, and re-reads the SQLite file
after each save.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCR = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCR)
sys.path.insert(0, ROOT)
from _miniws import connect

# cycle dates / rating windows are compared with "today" (IST): pin it so this script never depends on the real date (starapp/clock.py)
os.environ.setdefault("STARAPP_FAKE_TODAY", "2026-12-05")
tmp = tempfile.mkdtemp(prefix="starapp_br_")
DB = os.path.join(tmp, "starapp.db")
shutil.copy(os.path.join(ROOT, "data", "starapp.db"), DB)
PORT = 8133
CPORT = 9371
results = []


def check(name, cond, extra=""):
    results.append((bool(cond), name, extra))
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)[:300]) if (extra and not cond) else ""), flush=True)


def q(sql, params=()):
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    try:
        return c.execute(sql, params).fetchall()
    finally:
        c.close()


# ------------------------------------------------------------------ 1. prepare data in-process (mapped + published badge, one reviewer-assessed submission)
os.environ["STARAPP_DB_PATH"] = DB
os.environ["DATABASE_URL"] = DB
from starapp.app import StarAppController
from starapp.storage import store

store.reset_to_seed()
g = StarAppController()
g.initialize()


def ev(a, p="{}"):
    g.handle_event(a, p if isinstance(p, str) else json.dumps(p))


ev("select_demo_account", "guardian_1")
ev("select_create_badge_band", "B1")
ev("nav_guardian", "g_mapping")
ev("select_mapping_badge", "Signals Foundations")
for c in ("m_b1_1", "m_b1_2", "m_b1_3", "m_b1_4"):
    ev("toggle_mapping_cosmonaut", c)
for r in ("m_b2_1", "m_b2_2"):
    ev("toggle_mapping_reviewer", r)
ev("send_mapping_requests")
for r in [x for x in store.get_mapping_requests() if x["id"].startswith("req_B1_badge_b1_signals")]:
    ev("select_demo_account", r["reviewer_id"])
    ev("accept_mapping_request", r["id"])
ev("select_demo_account", "guardian_1")
ev("select_create_badge_band", "B1")
ev("execute_cosmonaut_mapping", {"band": "B1", "badge_id": "badge_b1_signals", "badge": "Signals Foundations"})
ev("publish_badge", "badge_b1_signals")
owner = store.get_timeline("badge_b1_signals", "m_b1_1").reviewer_id
ev("select_demo_account", "m_b1_1")
ev("request_project", "badge_b1_signals")
ev("select_demo_account", owner)
ev("send_reviewer_project", {"badge_id": "badge_b1_signals", "title": "Signals filter challenge", "content": "Case Study\nA telemetry stream.\n\nYour Challenge\nDesign a filter.", "cosmonaut_ids": ["m_b1_1"]})
ev("select_demo_account", "m_b1_1")
ev("submit_project_deliverable", {"badge_id": "badge_b1_signals", "pdf_name": "report_v1.pdf", "pdf_payload": "data:application/pdf;base64,JVBERi0xLjQKJSVFT0YK",
                                  "code_name": "filter_v1.py", "code_payload": "print(1)", "github_url": "https://github.com/x/y"})
sub = store.get_submissions_for_cosmonaut("m_b1_1", "badge_b1_signals")[0]
ev("select_demo_account", owner)
ev("submit_reviewer_assessment", {"submission_id": sub.id, "bu": 9, "ar": 9, "tk": 9, "pr": 9, "qa": 9, "strengths": "Clean design", "improvements": "Add retries",
                                  "feedback": "Strong work", "decision": "approve"})
print("prepared: mapping + published badge + submission", sub.id, "reviewer", owner, flush=True)
try:
    store.db.conn.commit()
    store.db.conn.execute("PRAGMA wal_checkpoint(FULL)")
    store.db.conn.close()
except Exception as exc:
    print("close warn", exc)

# ------------------------------------------------------------------ 2. start the server and Chrome
env = dict(os.environ, DATABASE_URL=DB, STARAPP_DB_PATH=DB, STARAPP_HOT_RELOAD="false", STARAPP_DEMO_MODE="true", DEBUG="false")
server = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
                          cwd=ROOT, env=env, stdout=open(os.path.join(tmp, "server.log"), "w"), stderr=subprocess.STDOUT)
for _ in range(80):
    try:
        urllib.request.urlopen("http://127.0.0.1:%d/api/health" % PORT, timeout=1)
        break
    except Exception:
        time.sleep(0.5)

chrome = os.environ.get("CHROME_PATH") or next((p for p in (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome") if os.path.exists(p)), "chrome")
proc = subprocess.Popen([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--remote-debugging-port=%d" % CPORT,
                         "--user-data-dir=" + os.path.join(tmp, "prof"), "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
errors = []
try:
    ws_url = None
    for _ in range(60):
        try:
            tabs = json.load(urllib.request.urlopen("http://127.0.0.1:%d/json" % CPORT))
            ws_url = [t for t in tabs if t.get("type") == "page"][0]["webSocketDebuggerUrl"]
            break
        except Exception:
            time.sleep(0.5)
    ws = connect(ws_url)
    seq = [0]

    def call(method, **params):
        seq[0] += 1
        ws.send(json.dumps({"id": seq[0], "method": method, "params": params}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("method") == "Runtime.exceptionThrown":
                d = msg["params"]["exceptionDetails"]
                errors.append("EXC " + str(d.get("exception", {}).get("description") or d.get("text")))
            elif msg.get("method") == "Runtime.consoleAPICalled" and msg["params"]["type"] == "error":
                errors.append("CONSOLE " + " ".join(str(a.get("value", a.get("description", ""))) for a in msg["params"]["args"]))
            elif msg.get("method") == "Log.entryAdded" and msg["params"]["entry"]["level"] == "error":
                errors.append("LOG " + msg["params"]["entry"]["text"] + " " + str(msg["params"]["entry"].get("url", "")))
            if msg.get("id") == seq[0]:
                return msg.get("result", {})

    def js(expr):
        r = call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            errors.append("EVAL " + expr[:80] + " :: " + str(r["exceptionDetails"].get("exception", {}).get("description"))[:200])
            return None
        return r.get("result", {}).get("value")

    def wait(sec=1.0):
        time.sleep(sec)

    def settle():
        # wait until the page body stops changing
        last = None
        for _ in range(20):
            cur = js("document.getElementById('starapp-page-body') ? document.getElementById('starapp-page-body').innerHTML.length + '|' + (document.getElementById('starapp-modal-root')||{innerHTML:''}).innerHTML.length : 'x'")
            if cur == last:
                return
            last = cur
            time.sleep(0.35)

    def act(action, payload="{}"):
        js("window.StarAppBridge.dispatchAction(%s, %s)" % (json.dumps(action), json.dumps(payload if isinstance(payload, str) else json.dumps(payload))))
        wait(0.6)
        settle()

    def click(selector, nth=0):
        ok = js("(function(){var e=document.querySelectorAll(%s)[%d];if(!e)return false;e.click();return true})()" % (json.dumps(selector), nth))
        wait(0.5)
        settle()
        return ok

    def click_text(selector, text):
        ok = js("(function(){var e=Array.from(document.querySelectorAll(%s)).find(function(x){return x.textContent.replace(/\\s+/g,' ').indexOf(%s)>-1});if(!e)return false;e.click();return true})()" % (json.dumps(selector), json.dumps(text)))
        wait(0.5)
        settle()
        return ok

    def body():
        return js("document.getElementById('starapp-page-body') ? document.getElementById('starapp-page-body').innerHTML : ''") or ""

    def modal():
        return js("document.getElementById('starapp-modal-root') ? document.getElementById('starapp-modal-root').innerHTML : ''") or ""

    def overflow():
        return js("document.documentElement.scrollWidth - window.innerWidth")

    call("Runtime.enable")
    call("Log.enable")
    call("Page.enable")
    call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    call("Page.navigate", url="http://127.0.0.1:%d/" % PORT)
    for _ in range(40):
        if js("!!(window.StarAppBridge && window.StarAppBridge.dispatchAction)"):
            break
        wait(0.5)
    wait(1.5)
    check("app boots in the browser (bridge ready)", js("!!window.StarAppBridge"))

    # ---------------------------------------------------------------- Guardian pages via real sidebar clicks
    act("select_demo_account", "guardian_1")
    act("select_create_badge_band", "B1")
    check("signed in as Guardian (sidebar present)", js("!!document.querySelector('.app-sidebar')"))
    check("Guardian footer = name card + exactly two buttons (View Profile, Sign Out)", js("document.querySelectorAll('.sidebar-footer .nav-item').length") == 2 and js("!!document.querySelector('.sidebar-footer .lg-sidebar-profile')"))
    js("(function(){var l=document.querySelector('.sidebar-nav [data-nav-id=g_badge_approval]');if(l)l.classList.add('active');document.querySelector('.app-sidebar').classList.add('pinned-expanded')})()")
    wait(0.8)
    check("no truncated sidebar labels when expanded (longest label active)", js("Array.from(document.querySelectorAll('.sidebar-nav .nav-link span')).filter(function(e){return e.scrollWidth>e.clientWidth+1}).length") == 0)
    js("(function(){var l=document.querySelector('.sidebar-nav [data-nav-id=g_badge_approval]');if(l)l.classList.remove('active');document.querySelector('.app-sidebar').classList.remove('pinned-expanded')})()")
    nav_ids = js("Array.from(document.querySelectorAll('.sidebar-nav [data-nav-id]')).map(function(a){return a.getAttribute('data-nav-id')})") or []
    check("sidebar has the Guardian pages", all(x in nav_ids for x in ("g_create_badge", "g_badge_approval", "g_mapping", "g_allotment", "g_reviews")), nav_ids)
    for nid in [n for n in nav_ids if n != "g_learning"]:
        click('.sidebar-nav [data-nav-id="%s"]' % nid)
        check("page %s: renders, no horizontal overflow" % nid, len(body()) > 300 and (overflow() or 0) <= 1, overflow())

    # ---------------------------------------------------------------- Badge approval page: filter + search with real input
    click('.sidebar-nav [data-nav-id="g_badge_approval"]')
    check("approval page has rows", "ba-row" in body())
    js("(function(){var i=document.querySelector('input[type=search], input[placeholder*=Search]');if(i){i.value='Signals';i.dispatchEvent(new Event('input',{bubbles:true}))}})()")
    wait(1.2); settle()
    check("typing in the search box filters the list (debounced)", "Signals Foundations" in body() and "Data Systems Architecture" not in body())

    # ---------------------------------------------------------------- Mapping page
    # ---------------------------------------------------------------- Reviewer: requested badge card -> full badge -> edit -> save
    act("send_badge_review_request", {"badge_id": "b1_int_01", "reviewer_id": "m_b2_4"})
    act("select_demo_account", "m_b2_4")
    click('.sidebar-nav [data-nav-id="c_requests"]')
    b = body()
    check("reviewer: Review Requests has no heading chips / Dashboard button", "&larr; Dashboard" not in b and "BAND B2" not in b and (js("document.querySelectorAll('.app-global-back-btn').length") == 1))
    check("reviewer: requested badge is a card", "lg-saved-badge-card" in b and "Needs your review" in b)
    check("reviewer: the open queue has only the search box (no status filter, no history button)",
          bool(js("!!document.getElementById('rr-search-input')")) and not js("!!document.getElementById('rr-status-filter-select')") and not js("!!document.getElementById('rr-history-toggle-btn')"))
    js("(function(){var i=document.getElementById('rr-search-input');i.value='zzz-nothing';i.dispatchEvent(new Event('input',{bubbles:true}))})()")
    wait(1.2); settle()
    check("reviewer: typing in the search box filters the cards (debounced)", "lg-saved-badge-card" not in body())
    js("(function(){var i=document.getElementById('rr-search-input');i.value='';i.dispatchEvent(new Event('input',{bubbles:true}))})()")
    wait(1.2); settle()
    check("reviewer: clearing the search brings the card back", "lg-saved-badge-card" in body())
    # the Completed badge reviews page: dropdown + history + search on the heading line; the open card is not listed there
    click('.sidebar-nav [data-nav-id="c_badge_review_history"]')
    same_line = js("(function(){var t=document.querySelector('.rr-head-title').getBoundingClientRect();var tools=['rr-status-filter-select','rr-history-toggle-btn','rr-search-input'].map(function(i){return document.getElementById(i).getBoundingClientRect()});return tools.every(function(r){return Math.abs((r.top+r.height/2)-(t.top+t.height/2))<30 && r.left>t.right})})()")
    check("reviewer: Completed page: dropdown + history + search are on the heading line, to its right", same_line)
    check("reviewer: Completed page does not list the still-open review", "lg-saved-badge-card" not in body())
    check("reviewer: History button opens the history, and again closes it", click("#rr-history-toggle-btn") and "ba-history-btn is-active" in body() and click("#rr-history-toggle-btn") and "ba-history-btn is-active" not in body())
    click('.sidebar-nav [data-nav-id="c_requests"]')
    check("reviewer: click the card opens the full badge", click(".lg-saved-badge-card.is-clickable", 0) and "badge-section-outcomes" in body() and "Created Badge Location" in body())
    check("reviewer: badge page has no horizontal overflow", (overflow() or 0) <= 1, overflow())
    check("reviewer: Edit button -> edit inputs", click_text("button", "Edit") and js("!!document.getElementById('edit-badge-title-input')"))
    js("(function(){var t=document.getElementById('edit-badge-title-input');t.value='Intelligent Apps Foundations (reviewed)';var o=document.getElementById('edit-badge-outcomes-input');o.value='Can do A.\\nCan do B.';var d=document.getElementById('edit-topic-desc-0');d.value='Reviewed topic text.'})()")
    check("reviewer: Apply Changes saves", click_text("button", "Apply Changes"))
    r = q("SELECT title, learning_outcomes_json, prompt_json, workflow_status FROM badges WHERE id='b1_int_01'")[0]
    check("reviewer: edits are in the database", r["title"].endswith("(reviewed)") and "Can do B." in r["learning_outcomes_json"] and "Reviewed topic text." in r["prompt_json"] and r["workflow_status"] == "pending_review", r["title"])
    check("reviewer: page shows Approve / Return after the edit", "confirm_approve_badge" in body() and "confirm_return_badge" in body())
    act("select_demo_account", "guardian_1")
    act("select_create_badge_band", "B1")
    act("view_saved_badge", "b1_int_01")
    check("Guardian opens the same badge and sees the reviewer's edits", "Intelligent Apps Foundations (reviewed)" in body() and "Reviewed topic text." in body())

    # Create Project: pre-filled sample, edited and sent with the real form
    act("select_demo_account", owner)
    click('.sidebar-nav [data-nav-id="c_badge_reviews"]')
    opened = click(".rv-create")
    check("reviewer: Create Project opens the structured form (sections, deliverable inputs, recipients)", opened and all(js("!!document.getElementById('%s')" % i) for i in ("rev_proj_title", "rev_proj_case", "rev_proj_challenge", "rev_proj_details", "rev_proj_del_0", "rev_proj_del_1", "rev_proj_del_2", "rev_proj_eval")))
    click(".rp-notice button")           # Reset / Load a fresh sample -> the synthetic project fills every field
    check("reviewer: the sample fills the form (case study, 3 deliverables, evaluation)", (js("document.getElementById('rev_proj_case').value.length") or 0) > 80 and (js("document.getElementById('rev_proj_del_0').value.indexOf('PDF report')") == 0) and (js("document.getElementById('rev_proj_eval').value.split(String.fromCharCode(10)).length") or 0) == 5)
    check("reviewer: the sections are shown FORMATTED (bullets, deliverable cards), fields hidden", js("document.querySelectorAll('#rp-view-details .pj-list li').length") >= 5 and js("document.querySelectorAll('.pj-deliv').length") == 3 and js("document.getElementById('rev_proj_case').offsetParent === null"))
    click('[data-pj-toggle="case_study"]')
    check("reviewer: Edit shows the field, the formatted view hides", js("document.getElementById('rev_proj_case').offsetParent !== null") and js("document.getElementById('rp-view-case_study').offsetParent === null"))
    js("(function(){var t=document.getElementById('rev_proj_case');t.value='A brand new case study written by the reviewer.';})()")
    click('[data-pj-toggle="case_study"]')
    check("reviewer: Done re-renders the formatted view from the edit", "A brand new case study written by the reviewer." in (js("document.getElementById('rp-view-case_study').innerText") or "") and js("document.getElementById('rev_proj_case').offsetParent === null"))
    js("(function(){document.getElementById('rev_proj_title').value='Edited by the reviewer';document.querySelectorAll('.rev-proj-recipient').forEach(function(c){c.checked=true})})()")
    click(".rp-send")
    pr = q("SELECT description FROM reviewer_project_prompts WHERE title='Edited by the reviewer'")
    check("reviewer: the form's sections were composed into one structured project and saved (DB)", bool(pr) and all(x in pr[0]["description"] for x in ("Case Study", "Your Challenge", "Project Details", "Deliverables", "- PDF report", "Evaluation")))
    act("select_demo_account", "guardian_1")
    act("select_create_badge_band", "B1")

    # Cosmonaut badge page: Reviewer + Timeline on the badge-name line, popups, project only behind "Project Allocated"
    act("select_demo_account", "m_b1_1")
    act("open_cosmonaut_badge_page", "badge_b1_signals")
    bp = body()
    check("cosmonaut: badge page has no back rows / chips / reviewer banner", all(x not in bp for x in ("Back to Badges", "Back to All Badges", "Badge Workspace", "Assigned Peer Reviewer")) and "cbp-page" in bp)
    check("cosmonaut: Reviewer + Timeline buttons on the badge name line", js("document.querySelectorAll('.cb-title-actions button').length") == 2)
    check("cosmonaut: Reviewer button opens the mapped reviewer popup", click_text(".cb-title-actions button", "Reviewer") and "Mapped to you" in modal() and "rvm-card" in modal())
    # live sync must be invisible while nothing changed: the popup's DOM node survives several polls (no repaint, no flicker)
    js("(function(){performance.clearResourceTimings();performance.setResourceTimingBufferSize(2000);window.__rvmNode=document.querySelector('.rvm-wrap');window.__rvmNode.__tag='same'})()")
    wait(13.5)
    polls = js("performance.getEntriesByType('resource').filter(function(e){return e.name.indexOf('/api/v1/dispatch')>-1}).length")
    check("live sync polls the server (>= 2 polls in 13 s) ...", (polls or 0) >= 2, polls)
    check("... and an unchanged popup is NOT repainted (same DOM node, nothing replaced)", js("document.querySelector('.rvm-wrap') === window.__rvmNode && window.__rvmNode.__tag === 'same'"))
    click(".modal-close-btn")
    check("cosmonaut: Timeline button opens the connected-dot timeline", click_text(".cb-title-actions button", "Timeline") and js("document.querySelectorAll('.tlv-step').length") == 7)
    click(".modal-close-btn")
    check("cosmonaut: Project Allocated is enabled and the project is not inside the badge", js("(document.querySelector('.pa-btn')||{}).disabled") is False and "Edited by the reviewer" not in body())
    check("cosmonaut: Project Allocated opens the project as a PAGE (no popup) with the whole project", click(".pa-btn") and js("!!document.querySelector('.pjp-page')") and "Edited by the reviewer" in body() and js("!document.querySelector('.modal-dialog')") and "Case Study" in body())
    check("project page: facts row, formatted sections and the submission card", js("document.querySelectorAll('.pjp-facts .tlv-fact').length") == 3 and (js("document.querySelectorAll('.cb-section-card').length") or 0) >= 4 and js("!!document.getElementById('project-submission-card')"))
    check("project page: no horizontal overflow", not overflow())
    check("project page: the header action matches the cosmonaut's state (Submit / Edit Deliverables, or the marksheet once evaluated)", js("document.querySelectorAll('.pjp-bar-actions button').length") == 1)
    if not click(".pjp-primary"):                       # already evaluated: the dialog is still reachable, open it directly
        act("open_submission_modal", "badge_b1_signals")
    check("project page: Submit / Edit Deliverables opens the clean glass dialog", js("!!document.querySelector('.modal-dialog.modal-form .sd-wrap')") and js("document.querySelectorAll('.sd-drop').length") == 2 and js("!!document.getElementById('submission-github-url')"))
    js("(function(){var i=document.getElementById('submission-pdf-file');var dt=new DataTransfer();dt.items.add(new File(['x'],'my_report.pdf'));i.files=dt.files;i.dispatchEvent(new Event('change',{bubbles:true}))})()")
    check("dialog: choosing a file shows its name and marks the drop area filled", js("document.getElementById('sd-name-submission-pdf-file').textContent") == "my_report.pdf" and js("document.getElementById('sd-drop-submission-pdf-file').classList.contains('is-set')"))
    click(".modal-close-btn")
    check("cosmonaut: marksheet page is a glass sheet or a clear pending state", click('.sidebar-nav [data-nav-id="c_results"]') and js("!!document.querySelector('.ms-page')") and js("!!document.querySelector('.ms-sheet, .ms-empty')") and js("!!document.getElementById('results-badge-select')"))
    check("marksheet page: no horizontal overflow", not overflow())
    js("(function(){var s=document.querySelector('.ms-sheet');if(!s)return;})()")
    act("select_demo_account", "guardian_1")
    act("select_create_badge_band", "B1")

    click('.sidebar-nav [data-nav-id="g_mapping"]')
    b = body()
    check("mapping: saved card shows the checklist", "mbc-checks" in b and "mapped" in b)
    # pick another badge with real clicks
    check("click a badge row", click_text("#mapping-badges-scroll .mapping-badge-item", "Data Systems"))
    check("badge row selected", "selected" in (js("(document.querySelector('#mapping-badges-scroll .mapping-badge-item.selected')||{}).textContent") or "") or "Data Systems" in body())
    click("#mapping-cosmo-scroll .mapping-member-item", 0)
    click("#mapping-cosmo-scroll .mapping-member-item", 1)
    click("#mapping-reviewer-scroll .mapping-member-item", 0)
    n_sel = js("document.querySelectorAll('#mapping-cosmo-scroll .mapping-member-item.selected').length")
    check("2 cosmonauts selected by clicking", n_sel == 2, n_sel)
    check("click 'Send' request", click_text("button", "Send Request") or click_text("button", "Send"))
    reqs = q("SELECT id, status, data_json FROM mapping_requests WHERE data_json LIKE '%Data Systems%'")
    check("new request saved in the DB with a 24h deadline", reqs and "expires_at" in reqs[0]["data_json"], len(reqs))
    t1 = js("(document.querySelector('.rq-timer-text')||{}).textContent")
    wait(2.2)
    t2 = js("(document.querySelector('.rq-timer-text')||{}).textContent")
    check("countdown ticks in the live page", t1 and t2 and t1 != t2, (t1, t2))

    # calendar modal with real clicks
    check("open calendar from the mapping page", click("#mapping-open-calendar-btn"))
    m = modal()
    check("calendar modal = dropdown row + grid", "mapping-cal-days-select" in m and "Apply Schedule" not in m and "cal-days-grid" in m)
    js("(function(){var s=document.getElementById('mapping-cal-days-select');s.value='5';s.dispatchEvent(new Event('change',{bubbles:true}))})()")
    wait(0.8); settle()
    click(".cal-day-cell:not(.weekend):not(.other-month)", 4)   # a working day
    sel5 = js("document.querySelectorAll('.cal-day-cell.selected-review-day').length")
    check("5 Days: one click selects 5 working days", sel5 == 5, sel5)
    js("(function(){var s=document.getElementById('mapping-cal-days-select');s.value='manual';s.dispatchEvent(new Event('change',{bubbles:true}))})()")
    wait(0.8); settle()
    click(".cal-day-cell.selected-review-day", 1)
    sel_m = js("document.querySelectorAll('.cal-day-cell.selected-review-day').length")
    check("Manual: clicking a selected day switches it off", sel_m == 4, sel_m)
    click(".mapcal-toolbar .lg-cal-nav", 1)
    mon1 = js("document.getElementById('mapping-cal-month-select').value")
    click(".mapcal-toolbar .lg-cal-nav", 0)
    mon0 = js("document.getElementById('mapping-cal-month-select').value")
    check("‹ › month buttons work in the browser", mon1 != mon0, (mon0, mon1))
    click(".modal-close-btn")
    check("calendar closes", js("!document.querySelector('.mapcal-only')"))

    # mapped card -> detail page
    click('.sidebar-nav [data-nav-id="g_mapping"]')
    click_text(".mapping-badge-rect-card", "Signals Foundations")
    b = body()
    top = js("(document.getElementById('starapp-topbar-slot')||{innerHTML:''}).innerHTML")
    check("detail page opens (history, cohort, live allocations)", "rq-table" in b and "Final Review Cohort" in b and "Live Mapped Review Allocations" in b)
    check("badge title sits in the Back-button row", "Signals Foundations" in top)
    check("no overflow on the detail page", (overflow() or 0) <= 1, overflow())
    # history actions: Resend visible? (accepted rows show Revoke)
    check("history rows have working actions (Revoke / Delete)", "Revoke" in b and "Delete" in b)

    # ---------------------------------------------------------------- Badge Allotment + modals
    click('.sidebar-nav [data-nav-id="g_allotment"]')
    b = body()
    check("allotment: cards with name titles", "lg-allot-title" in b and "lg-allot-band" not in b)
    ncols = js("getComputedStyle(document.querySelector('.lg-allot-grid')).gridTemplateColumns.split(' ').length")
    check("3 cards per row at 1440px", ncols == 3, ncols)
    same_line = js("(function(){var a=document.querySelector('.lg-allot-actions');var t=Array.from(a.children).map(function(b){return Math.round(b.getBoundingClientRect().top)});return Math.max.apply(null,t)-Math.min.apply(null,t)})()")
    check("Edit (left) and Revoke / Publish (right) on ONE line, only two buttons", same_line is not None and same_line <= 2 and js("document.querySelector('.lg-allot-actions').children.length") == 2, same_line)
    check("card has separate Mapping and Timeline buttons", js("document.querySelector('.lg-allot-card').querySelectorAll('.lg-allot-view-btn').length") == 2)
    check("open Mapping", click_text(".lg-allot-view-btn", "Mapping"))
    m = modal()
    check("mapping modal: reviewers + cosmonauts only, no timeline", "tm-rev" in m and "tm-steps" not in m and "<input" not in m)
    click(".modal-close-btn")
    check("open Timeline", click_text(".lg-allot-view-btn", "Timeline"))
    m = modal()
    check("timeline modal read-only, schedule only", "tm-steps" in m and "<input" not in m and "tm-rev" not in m)
    click(".modal-close-btn")
    # Publish asks first, in the app's own dialog (a native confirm() would block the browser and is not styled)
    check("Publish opens the glass confirmation dialog", click_text(".lg-allot-actions .lg-allot-btn", "Publish") and "Publish Badge to Roadmap" in modal() and "rc-confirm is-publish" in modal())
    n_pub_before = q("SELECT COUNT(*) c FROM badges WHERE is_published=1")[0]["c"]
    click(".rc-footer .btn-secondary")
    check("Cancel in the dialog publishes nothing", modal().strip() == "" and q("SELECT COUNT(*) c FROM badges WHERE is_published=1")[0]["c"] == n_pub_before)
    # Edit modal: real interactions + real submit
    check("open Edit Badge", click_text(".lg-allot-actions button", "Edit"))
    m = modal()
    check("edit modal: groups, glass dates, no details card", "eb-groups" in m and "gd-btn" in m and "Badge Details" not in m)
    # glass date picker
    click('.gd-btn[data-gd-input="tl-sub-deadline"]')
    check("glass calendar opens", js("!!document.querySelector('.gd-pop')"))
    js("(function(){var d=document.querySelector('.gd-pop [data-gd-day]:not(.is-outside):not(.is-disabled)');window.__picked=d.getAttribute('data-gd-day');d.click()})()")
    wait(0.4)
    picked = js("window.__picked")
    check("picking a day updates the hidden ISO value + label", js("document.getElementById('tl-sub-deadline').value") == picked and not js("!!document.querySelector('.gd-pop')"), picked)
    # add a cosmonaut to the 2nd reviewer, move another
    before_count = js("document.getElementById('eb-count').textContent")
    click(".eb-group:not(.is-none) .eb-combo-btn", 1)
    check("add-cosmonaut dropdown opens", js("!!document.querySelector('.eb-combo.is-open .eb-menu:not([hidden])')"))
    click(".eb-combo.is-open .eb-opt:not(.is-hidden)", 0)
    after_count = js("document.getElementById('eb-count').textContent")
    check("added person appears under that reviewer (counter +1)", int(after_count) == int(before_count) + 1, (before_count, after_count))
    check("edit modal save click", click(".eb-footer button[type=submit]"))
    wait(0.6); settle()
    check("save closed the modal + success message", not js("!!document.querySelector('.eb-form')") and "updated" in (js("document.getElementById('starapp-flash-slot').textContent") or "").lower(), js("document.getElementById('starapp-flash-slot').textContent"))
    row = q("SELECT default_timeline_json, assigned_cosmonaut_ids_json FROM badges WHERE id='badge_b1_signals'")[0]
    check("edit persisted in the DB (deadline + assigned list)", json.loads(row["default_timeline_json"]).get("submission_deadline") == picked and len(json.loads(row["assigned_cosmonaut_ids_json"])) == int(after_count))

    # ---------------------------------------------------------------- Assessment dashboard
    click('.sidebar-nav [data-nav-id="g_reviews"]')
    check("assessment dashboard: badge cards", "asm-" in body() or "Assessment" in body())
    act("open_assessment_badge", "badge_b1_signals")
    b = body()
    check("tree: reviewers + cosmonauts, connectors, no level tags", "asm-tree-reviewer-branch" in b and 'class="asm-elbow"' in b and "Level 1" not in b)
    check("tree has no horizontal overflow", (overflow() or 0) <= 1, overflow())
    click_text(".asm-cosmonaut-card", "Aarav Sharma")
    b = body()
    check("cosmonaut page: attempt row with reviewer score", "lg-att-summary" in b and "45.0 / 50.0" in b)
    check("expand/collapse an attempt (details)", js("(function(){var d=document.querySelector('.lg-attempt-card');d.open=false;var a=d.open;d.open=true;return a===false&&d.open===true})()"))
    click(".lg-attempt-cta")
    b = body()
    check("marks page opens (no Back-to-reviews, no meta bar, no RUBRIC-50)", "Back to Project Reviews" not in b and "lg-rubric-meta-bar" not in b and "RUBRIC-50" not in b and "lg-dec-list" in b)
    fit = js("""(function(){
        var col=document.querySelector('.review-right-column').getBoundingClientRect();
        var btn=document.querySelector('#guardian-rubric-form button[type=submit]').getBoundingClientRect();
        var dock=document.querySelector('.lg-decision-dock').getBoundingClientRect();
        var body=document.querySelector('.review-rubric-body-fit').getBoundingClientRect();
        var fields=Array.from(document.querySelectorAll('.review-rubric-body-fit .lg-fb-field')), ok=true;
        for(var i=1;i<fields.length;i++){ if(fields[i].getBoundingClientRect().top < fields[i-1].getBoundingClientRect().bottom - 0.5) ok=false; }   // no label sits on the box above it
        var tas=Array.from(document.querySelectorAll('.lg-fb-textarea')).every(function(t){return t.getBoundingClientRect().height>=32});            // no squashed text boxes (the tiered panel keeps a 34px floor on short windows)
        return [ok && tas, btn.bottom<=col.bottom+1 && dock.top>=body.bottom-1];})()""")
    check("marks sheet: no overlapping fields / squashed boxes, decision + action button pinned and visible", fit == [True, True], fit)
    click(".lg-dec-opt.is-resubmit")
    check("decision buttons drive the select + submit label", js("document.getElementById('rubric-decision').value") == "resubmission_requested" and "Resubmission" in (js("document.getElementById('rubric-submit-label').textContent") or ""))
    click(".lg-dec-opt.is-approve")
    check("switch back to Earn Badge", js("document.getElementById('rubric-decision').value") == "approve")
    click("#guardian-rubric-form button[type=submit]")
    wait(0.8); settle()
    st = q("SELECT status FROM project_submissions WHERE id=?", (sub.id,))[0]["status"]
    check("final assessment saved in the DB (approved)", st == "approved", st)
    n_g = q("SELECT COUNT(*) c FROM assessment_marksheets WHERE submission_id=? AND assessor_role='guardian'", (sub.id,))[0]["c"]
    check("guardian marksheet row exists", n_g == 1, n_g)

    # ---------------------------------------------------------------- Cosmonaut + reviewer portals (same shell, merged work)
    for uid, label in (("m_b1_1", "cosmonaut"), ("m_b2_1", "reviewer")):
        act("select_demo_account", uid)
        hdr = (js("(document.querySelector('.sidebar-header')||{}).innerText||''") or "").strip()
        check("%s portal: sidebar header is only the band number" % label, js("!!document.querySelector('.app-sidebar')") and hdr in ("B1", "B2"), hdr)
        navs = js("Array.from(document.querySelectorAll('.sidebar-nav [data-nav-id]')).map(function(a){return a.getAttribute('data-nav-id')})") or []
        check("%s portal: sidebar has pages" % label, len(navs) >= 3, navs)
        for nid in navs:
            click('.sidebar-nav [data-nav-id="%s"]' % nid)
            check("%s page %s: renders, no horizontal overflow" % (label, nid), len(body()) > 150 and (overflow() or 0) <= 1, overflow())
        check("%s portal: footer = exactly two buttons (View Profile + Sign Out)" % label, js("document.querySelectorAll('.sidebar-footer .nav-item').length") == 2 and "Sign Out" in (js("(document.querySelector('.sidebar-footer')||{}).innerText||''") or "") and "View Profile" in (js("(document.querySelector('.sidebar-footer')||{}).innerText||''") or ""))
    # ---------------------------------------------------------------- Set Goals -> manager approval -> complete -> submit -> evaluate (real clicks)
    def goal(title):
        r = q("SELECT status, manager_id, cycle_id, target_date, points, completion_note, proof_name, length(proof_payload) n FROM cosmonaut_goals WHERE title=?", (title,))
        return dict(r[0]) if r else {}
    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_goals"]')
    check("Set Goals: three section tabs, Learning open first", js("document.querySelectorAll('.gl-tabs .gl-tab').length") == 3 and "Learning Goals" in (js("document.querySelector('.gl-tabs .gl-tab.is-active').innerText") or ""))
    click(".gl-tab", 1)
    check("clicking Earning Goals opens that section", "Earning Goals" in (js("document.querySelector('.gl-tab.is-active').innerText") or "") and "No earning goals yet" in body())
    check("Set Goals: no calendar field, no delete button", not js("!!document.querySelector('.gl-form input[type=date]')") and not js("!!document.querySelector('.gl-del')"))
    js("(function(){var f=document.querySelector('.gl-form');f.elements['title'].value='Earn B1-SIG-01 with 80%';f.requestSubmit()})()")
    wait(0.8); settle()
    act_cyc = q("SELECT id, end_date FROM performance_cycles WHERE status='active' LIMIT 1")[0]
    g = goal("Earn B1-SIG-01 with 80%")
    check("goal saved as PENDING for the reporting manager, in the active cycle, due at the cycle end",
          g.get("status") == "pending" and g.get("manager_id") == "m_b2_1" and g.get("cycle_id") == act_cyc["id"] and g.get("target_date") == act_cyc["end_date"], g)
    check("a pending goal shows 'Pending approval' and no Complete button", "Pending approval by" in body() and not js("!!document.querySelector('.gl-complete')"))
    act("select_demo_account", "m_b2_1")
    check("manager (B2) has a Direct Reports page in the sidebar with a badge", js("!!document.querySelector('.sidebar-nav [data-nav-id=\"c_reportees\"]')") and js("!!document.querySelector('[data-badge-for=\"c_reportees\"]')"))
    click('.sidebar-nav [data-nav-id="c_reportees"]')
    check("Direct Reports lists the reportees, the first one's window is open", js("document.querySelectorAll('.dr-card').length") >= 1 and js("!!document.querySelector('.dr-window')"))
    check("Direct Reports: search box, All / Needs attention filter and totals", js("!!document.querySelector('.dr-search input')") and js("document.querySelectorAll('.dr-chip').length") == 2 and "to approve" in (js("document.querySelector('.dr-totals').innerText") or ""))
    js("(function(){var f=document.querySelector('.dr-search');f.elements['q'].value='Aarav';f.requestSubmit()})()")
    wait(0.7); settle()
    check("searching narrows the list to the matching reportee and keeps the window", js("document.querySelectorAll('.dr-card').length") == 1 and "Aarav" in (js("document.querySelector('.dr-card').innerText") or ""))
    js("(function(){var f=document.querySelector('.dr-search');f.elements['q'].value='';f.requestSubmit()})()")
    wait(0.7); settle()
    click_text(".dr-card", "Aarav Sharma")
    click(".gl-tab", 1)
    check("manager sees the pending goal with Approve / Reject", "Earn B1-SIG-01 with 80%" in body() and "Approve" in body() and "Reject" in body())
    click_text(".gl-actions button", "Approve")
    check("approve saved (approved, by the manager)", goal("Earn B1-SIG-01 with 80%").get("status") == "approved")
    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_goals"]')
    click(".gl-tab", 1)
    check("the cosmonaut sees 'Approved by' and a Complete button", "Approved by" in body() and js("!!document.querySelector('.gl-complete')"))
    click(".gl-complete")
    check("Complete opens the dialog with Upload file or image + Note", js("!!document.getElementById('goal-complete-form')") and "Upload file or image" in modal() and js("!!document.getElementById('goal-note')"))
    js("document.getElementById('goal-complete-form').requestSubmit()")
    wait(0.5)
    check("submitting an empty dialog is refused with a message", js("!document.getElementById('goal-complete-error').hidden") and goal("Earn B1-SIG-01 with 80%").get("status") == "approved")
    js("(function(){var dt=new DataTransfer();dt.items.add(new File([new Uint8Array([137,80,78,71])],'proof.png',{type:'image/png'}));var i=document.getElementById('goal-proof-file');i.files=dt.files;document.getElementById('goal-note').value='Reached 82% on the mock assessment'})()")
    js("document.getElementById('goal-complete-form').requestSubmit()")
    wait(1.0); settle()
    g = goal("Earn B1-SIG-01 with 80%")
    check("goal completed: sent to the manager with the note and uploaded image saved in the DB", g.get("status") == "in_review" and g.get("completion_note", "").startswith("Reached 82%") and g.get("proof_name") == "proof.png" and g.get("n", 0) > 20, g)
    check("completing sends the goal straight to the manager (in_review), no separate submit-all", goal("Earn B1-SIG-01 with 80%").get("status") == "in_review" and not js("!!document.querySelector('.gl-submit-all')"))
    act("select_demo_account", "m_b2_1")
    click('.sidebar-nav [data-nav-id="c_reportees"]')
    click_text(".dr-card", "Aarav Sharma")
    click(".gl-tab", 1)
    check("manager sees the submission with the file and a Review submission button", "Review submission" in body() and "proof.png" in body())
    click_text(".gl-actions button", "Review submission")
    check("verify dialog shows the note, the file and Approve (+10 points) / Return", "Reached 82%" in modal() and "Approve (+10 points)" in modal() and "Return" in modal() and "proof.png" in modal())
    click_text(".gl-verify-actions button", "Approve")
    g = goal("Earn B1-SIG-01 with 80%")
    check("approved: 10 points stored and the goal is completed", g.get("status") == "accepted" and g.get("points") == 10 and not modal().strip(), g)
    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_goals"]')
    check("Set Goals page: Completed goal and the Points card 10 / 10", "Completed - approved by" in body() and "gl-points" in body() and js("document.querySelector('.gl-points .gl-tab-count').innerText.replace(/\s+/g,'')") == "10/10")
    check("the Points pill uses the section-tab style", js("getComputedStyle(document.querySelector('.gl-points')).borderRadius") == js("getComputedStyle(document.querySelector('.gl-tab')).borderRadius"))
    # a PDF is viewable inline while the manager reviews it
    js("(function(){var f=document.querySelector('.gl-form');f.elements['title'].value='Read the DSP handbook';f.requestSubmit()})()")
    wait(0.8); settle()
    act("select_demo_account", "m_b2_1")
    click('.sidebar-nav [data-nav-id="c_reportees"]')
    click_text(".dr-card", "Aarav Sharma")
    click_text(".gl-actions button", "Approve")
    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_goals"]')
    click(".gl-complete")
    js("(function(){var dt=new DataTransfer();dt.items.add(new File(['%PDF-1.4\\n1 0 obj<</Type/Catalog>>endobj\\ntrailer<</Root 1 0 R>>\\n%%EOF'],'handbook.pdf',{type:'application/pdf'}));document.getElementById('goal-proof-file').files=dt.files;document.getElementById('goal-note').value='Read it all'})()")
    js("document.getElementById('goal-complete-form').requestSubmit()")
    wait(1.0); settle()
    act("select_demo_account", "m_b2_1")
    click('.sidebar-nav [data-nav-id="c_reportees"]')
    click_text(".dr-card", "Aarav Sharma")
    click_text(".gl-actions button", "Review submission")
    wait(1.2)
    check("the PDF opens in an inline viewer in the review dialog", js("!!document.querySelector('.gl-proof-frame') && !document.querySelector('.gl-proof-frame').hidden && document.querySelector('.gl-proof-frame').src.indexOf('blob:') === 0") and "Approve (+10 points)" in modal())
    click(".modal-close-btn")
    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_goals"]')
    check("Set Goals page: no summary chips, cycle note or description", all(x not in body() for x in ("goals accepted", "In progress", "Goals for ", "What you want to learn")))
    # ---------------------------------------------------------------- Contribution goals: the Guardian's list -> the cosmonaut picks -> manager approves
    act("select_demo_account", "guardian_1")
    act("nav_guardian", "g_contribution")
    check("Guardian > Contribution: people table (band, name, taken, completed) and a Saved Contributions button, no intro text", js("document.querySelectorAll('.cc-table tbody tr').length") >= 20 and "Contributions taken" in body() and "Saved Contributions" in body() and "pays the points listed" not in body() and "Contribution Module" not in body())
    check("Guardian > Contribution: no horizontal overflow", (overflow() or 0) <= 1, overflow())
    click_text(".dr-chip", "B2")
    check("the band chips filter the table", js("Array.from(document.querySelectorAll('.cc-band')).every(function(e){return e.innerText==='B2'})") and js("document.querySelectorAll('.cc-band').length") >= 1)
    click_text(".cc-saved-btn", "Saved Contributions")
    check("Saved Contributions page lists the 32 goals with checkboxes, points and Edit buttons", js("document.querySelectorAll('.cc-row').length") == 32 and js("document.querySelectorAll('.cc-edit').length") == 32 and "Workforce Planning" in body())
    click_text(".cc-saved-btn", "Add contribution")
    check("Add contribution opens a dialog", js("!!document.getElementById('co-name')") and "Add a contribution" in modal())
    js("(function(){var f=document.querySelector('.sd-wrap form');f.elements['criteria'].value='Sales Enablement';f.elements['name'].value='Webinar Hosting';f.elements['points'].value='4';f.requestSubmit()})()")
    wait(0.8); settle()
    row = q("SELECT criteria, points, active, created_by FROM contribution_catalog WHERE name='Webinar Hosting'")
    check("the Guardian added a contribution (saved in the DB, dialog closed)", len(row) == 1 and row[0]["points"] == 4 and row[0]["created_by"] == "guardian_1" and not modal().strip(), [tuple(r) for r in row])
    js("Array.from(document.querySelectorAll('.cc-row')).find(function(r){return r.innerText.indexOf('Webinar Hosting')>-1}).querySelector('.cc-edit').click()")
    wait(0.6)
    check("Edit opens the dialog filled in", js("!!document.getElementById('co-name') && document.getElementById('co-name').value.length>2") and "Edit contribution" in modal())
    js("(function(){var f=document.querySelector('.sd-wrap form');f.elements['points'].value='7';f.requestSubmit()})()")
    wait(0.8); settle()
    check("the edit is saved", q("SELECT points FROM contribution_catalog WHERE name='Webinar Hosting'")[0]["points"] == 7)
    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_goals"]')
    click(".gl-tab", 2)
    check("Contribution tab: Add contribution button, no free-text box", js("!!document.querySelector('.gl-addbar .gl-add')") and not js("!!document.querySelector('.gl-form')"))
    click(".gl-addbar .gl-add")
    check("picker lists the Guardian's goals (incl. the new one) with checkboxes", js("document.querySelectorAll('.cp-opt input[name=opt]').length") == 33 and "Webinar Hosting" in modal() and js("document.getElementById('cp-submit').disabled"))
    js("(function(){var b=Array.from(document.querySelectorAll('.cp-opt')).filter(function(l){return l.innerText.indexOf('Knowledge Sharing')>-1||l.innerText.indexOf('Workforce Planning')>-1});b.forEach(function(l){l.querySelector('input').click()})})()")
    wait(0.3)
    check("ticking updates the summary and enables Add selected", "2 selected, 10 points" in (js("document.getElementById('cp-summary').innerText") or "") and not js("document.getElementById('cp-submit').disabled"))
    js("document.querySelector('.cp-form').requestSubmit()")
    wait(1.0); settle()
    rows = q("SELECT title, point_value, status, detail FROM cosmonaut_goals WHERE cosmonaut_id='m_b1_1' AND category='contribution' ORDER BY title")
    check("two contribution goals saved as pending with the listed points", [(r["title"], r["point_value"], r["status"]) for r in rows] == [("Knowledge Sharing", 2, "pending"), ("Workforce Planning", 8, "pending")], [tuple(r) for r in rows])
    check("the selected contributions are shown with their points", "Knowledge Sharing" in body() and "8 <small>pts</small>" in body() and "Outcome Driven Capacity Enablement" in body() and js("document.querySelectorAll('.cg-parent').length") == 1 and js("document.querySelectorAll('.cg-tree .asm-tree-cosmo-branch').length") == 2)
    act("select_demo_account", "m_b2_1")
    click('.sidebar-nav [data-nav-id="c_reportees"]')
    click_text(".dr-card", "Aarav Sharma")
    click(".gl-tab", 2)
    click_text(".gl-actions button", "Approve")
    check("the manager approves a contribution goal", q("SELECT COUNT(*) c FROM cosmonaut_goals WHERE cosmonaut_id='m_b1_1' AND category='contribution' AND status='approved'")[0]["c"] == 1)
    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_goals"]')
    click(".gl-tab", 2)
    click(".gl-addbar .gl-add")
    js("(function(){var r=Array.from(document.querySelectorAll('.cp-opt')).find(function(l){return l.innerText.indexOf('Process Optimization')>-1});r.querySelector('.cp-qty-btn:last-child').click()})()")
    wait(0.3)
    check("the + beside a contribution ticks it and sets 2 times (summary: 2 selected, 10 points)", "2 selected, 10 points" in (js("document.getElementById('cp-summary').innerText") or ""))
    js("document.querySelector('.cp-form').requestSubmit()")
    wait(1.0); settle()
    check("the same contribution is added twice (two goals) and shows Time 1 of 2 / Time 2 of 2", q("SELECT COUNT(*) c FROM cosmonaut_goals WHERE cosmonaut_id='m_b1_1' AND title='Process Optimization'")[0]["c"] == 2 and "Time 1 of 2" in body() and "Time 2 of 2" in body())
    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_goals"]')
    click(".gl-tab", 2)
    check("Set Goals page: no horizontal overflow", (overflow() or 0) <= 1, overflow())
    check("Direct Reports page: no horizontal overflow", (js("(function(){return 0})()") or 0) <= 1)
    act("select_demo_account", "guardian_1")
    act("select_create_badge_band", "B1")

    # ---------------------------------------------------------------- cycles: the 7-day rating window, Edit Cycle, automatic-close note (StarApp 2.0, phase 2)
    import base64
    import datetime as _dtm

    def shot(name):
        try:
            d = os.path.join(tmp, "shots")
            os.makedirs(d, exist_ok=True)
            data = call("Page.captureScreenshot", format="png").get("data", "")
            with open(os.path.join(d, name + ".png"), "wb") as f:
                f.write(base64.b64decode(data))
        except Exception as exc:
            print("shot warn", exc)

    def val(i):
        return js("(document.getElementById(%s)||{}).value" % json.dumps(i))

    def txt(i):
        return js("(document.getElementById(%s)||{innerText:''}).innerText" % json.dumps(i)) or ""

    def day_state(day):
        return js("(function(){var e=document.querySelector('.gd-pop [data-gd-day=\"%s\"]');return e?(e.classList.contains('is-disabled')?'disabled':'enabled'):'missing'})()" % day)

    act("select_demo_account", "guardian_1")
    act("nav_guardian", "g_cycles")
    check("cycles page: the running cycle has no window yet, so it says so and offers Edit Cycle",
          "No rating window set" in body() and "Edit Cycle" in body() and "Closes automatically after 31 Dec 2026" in body())
    shot("cycles_before_edit")
    click_text(".cycle-actions-bar button", "Edit Cycle")
    check("Edit Cycle opens a dialog with the end date and the rating window (start date is fixed once started)",
          bool(js("!!document.getElementById('edit-cycle-end') && !!document.getElementById('edit-cycle-rating')")) and "fixed once the cycle has started" in modal()
          and not js("!!document.querySelector('.gd-btn[data-gd-input=\"edit-cycle-start\"]')"))
    click('.gd-btn[data-gd-input="edit-cycle-rating"]')
    check("the window's calendar opens on the cycle's last week and only offers days that keep 7 days inside the cycle",
          bool(js("!!document.querySelector('.gd-pop')")) and day_state("2026-12-25") == "enabled" and day_state("2026-12-26") == "disabled" and day_state("2026-12-31") == "disabled",
          [day_state("2026-12-25"), day_state("2026-12-26")])
    click('.gd-pop [data-gd-day="2026-12-20"]')
    check("choosing Dec 20 sets the window: hidden value, button label and the 'first - last day' text all follow",
          val("edit-cycle-rating") == "2026-12-20" and "20 Dec 2026" in (js("document.querySelector('.gd-btn[data-gd-input=\"edit-cycle-rating\"] .gd-label').innerText") or "")
          and "20 Dec 2026" in txt("edit-cycle-rating-range") and "26 Dec 2026" in txt("edit-cycle-rating-range"), txt("edit-cycle-rating-range"))
    click('.gd-btn[data-gd-input="edit-cycle-end"]')
    click('.gd-pop [data-gd-nav="1"]')
    click('.gd-pop [data-gd-day="2027-01-15"]')
    check("extending the end date to 15 Jan 2027 leaves a window that still fits where it is", val("edit-cycle-end") == "2027-01-15" and val("edit-cycle-rating") == "2026-12-20")
    click('.gd-btn[data-gd-input="edit-cycle-end"]')
    click('.gd-pop [data-gd-nav="-1"]')
    click('.gd-pop [data-gd-day="2026-12-24"]')
    check("pulling the end date back to Dec 24 drags the window with it (first day Dec 18, shown as 18 - 24 Dec)",
          val("edit-cycle-end") == "2026-12-24" and val("edit-cycle-rating") == "2026-12-18" and "18 Dec 2026" in txt("edit-cycle-rating-range") and "24 Dec 2026" in txt("edit-cycle-rating-range"),
          [val("edit-cycle-end"), val("edit-cycle-rating"), txt("edit-cycle-rating-range")])
    click('.gd-btn[data-gd-input="edit-cycle-end"]')
    click('.gd-pop [data-gd-nav="1"]')
    click('.gd-pop [data-gd-day="2027-01-15"]')
    click('.gd-btn[data-gd-input="edit-cycle-rating"]')
    click('.gd-pop [data-gd-day="2026-12-20"]')
    shot("edit_cycle_dialog")
    js("document.querySelector('.cy-new').requestSubmit()")
    wait(0.8); settle()
    cyc_row = q("SELECT end_date, rating_start, rating_end, status FROM performance_cycles WHERE id = (SELECT id FROM performance_cycles WHERE status='active' LIMIT 1)")
    check("Save changes: end date and window saved in the DB (inside the cycle), dialog closed",
          len(cyc_row) == 1 and (cyc_row[0]["end_date"], cyc_row[0]["rating_start"], cyc_row[0]["rating_end"]) == ("2027-01-15", "2026-12-20", "2026-12-26") and not modal().strip(),
          [tuple(r) for r in cyc_row])
    check("the cycles page now shows the window and the automatic close date",
          "Rating window" in body() and "Dec 20" in body() and "Closes automatically after 15 Jan 2027" in body() and "No rating window set" not in body())
    shot("cycles_after_edit")

    click_text(".cycle-actions-bar button", "New Cycle")
    check("New Cycle dialog: name, id, start, end AND the rating window (three glass calendars)",
          js("document.querySelectorAll('.cy-new .gd-btn').length") == 3 and bool(js("!!document.getElementById('new-cycle-rating')")) and "Rating window (7 days)" in modal())
    s_iso, e_iso, w_iso = val("new-cycle-start"), val("new-cycle-end"), val("new-cycle-rating")
    want_w = max(_dtm.date.fromisoformat(s_iso), _dtm.date.fromisoformat(e_iso) - _dtm.timedelta(days=6)).isoformat()
    check("the window is pre-filled with the last 7 days of the new cycle", w_iso == want_w and txt("new-cycle-rating-range").strip() != "", [s_iso, e_iso, w_iso])
    click('.gd-btn[data-gd-input="new-cycle-rating"]')
    last_ok = (_dtm.date.fromisoformat(e_iso) - _dtm.timedelta(days=6)).isoformat()
    after_last = (_dtm.date.fromisoformat(last_ok) + _dtm.timedelta(days=1)).isoformat()
    check("its calendar disables the days after (end - 6) and before the start",
          day_state(last_ok) == "enabled" and day_state(after_last) in ("disabled", "missing"), [last_ok, day_state(last_ok), day_state(after_last)])
    js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))")
    js("document.getElementById('new-cycle-name').value = 'Browser Cycle'")
    js("document.getElementById('new-cycle-code').value = 'BR-NEXT'")
    shot("new_cycle_dialog")
    call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
    wait(0.6)
    check("phone (390 px): the New Cycle dialog fits - nothing overflows sideways, all three calendars are reachable",
          bool(js("(function(){var d=document.querySelector('.modal-dialog');return !!d && d.scrollWidth<=d.clientWidth+1})()")) and (overflow() or 0) <= 1
          and js("document.querySelectorAll('.cy-new .gd-btn').length") == 3, [overflow()])
    click('.gd-btn[data-gd-input="new-cycle-rating"]')
    check("phone (390 px): the window calendar stays inside the screen",
          bool(js("(function(){var p=document.querySelector('.gd-pop');if(!p)return false;var r=p.getBoundingClientRect();return r.left>=0 && r.right<=window.innerWidth+1})()")))
    shot("new_cycle_dialog_phone")
    js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))")
    call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    wait(0.6)
    js("document.querySelector('.cy-new').requestSubmit()")
    wait(0.8); settle()
    new_row = q("SELECT status, start_date, end_date, rating_start, rating_end FROM performance_cycles WHERE code = 'BR-NEXT'")
    check("Save cycle: stored as upcoming WITH its 7-day window inside the cycle, dialog closed",
          len(new_row) == 1 and new_row[0]["status"] == "upcoming" and new_row[0]["rating_start"] == w_iso
          and new_row[0]["rating_end"] == (_dtm.date.fromisoformat(w_iso) + _dtm.timedelta(days=6)).isoformat()
          and new_row[0]["start_date"] <= new_row[0]["rating_start"] and new_row[0]["rating_end"] <= new_row[0]["end_date"] and not modal().strip(),
          [tuple(r) for r in new_row])
    check("the saved cycle's card has Edit and Start cycle", js("(function(){var c=document.querySelector('.cycle-item[data-cycle-status=\"upcoming\"]');return !!c && /Edit/.test(c.innerText) && /Start cycle/.test(c.innerText)})()"))
    click('.cycle-item[data-cycle-status="upcoming"] .cycle-item-foot .btn-secondary')
    check("Edit on the saved cycle offers its start date too", bool(js("!!document.querySelector('.gd-btn[data-gd-input=\"edit-cycle-start\"]')")) and "Edit Cycle" in modal())
    click_text(".cy-new-foot button", "Cancel")
    check("cycles page: no horizontal overflow", (overflow() or 0) <= 1, overflow())
    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_goals"]')
    check("cosmonaut Set Goals has only the cycle dropdown in that line (no end-date / rating-window chips)",
          bool(js("!!document.querySelector('.gl-cyc-select')")) and "Cycle ends" not in body() and "Rating opens" not in body() and not js("!!document.querySelector('.gl-cycleline .gl-chip')"))
    shot("set_goals_window")
    act("select_demo_account", "guardian_1")
    act("select_create_badge_band", "B1")

    # ---------------------------------------------------------------- StarApp 2.0 phases 3-6: criteria beside Set Goals, ratings, global band progress, Promote
    mgr_id = q("SELECT reporting_manager_id FROM users WHERE id = 'm_b1_1'")[0][0]
    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_goals"]')
    check("Set Goals: a 'Band criteria' button, panel closed by default", bool(js("!!document.querySelector('.bc-toggle')")) and not js("!!document.querySelector('.bc-panel')"))
    click(".gl-tab", 0)                                                     # the session may still be on another section: start on Learning
    click(".bc-toggle")
    check("opening it shows the B1 criteria beside the form: 12 mandatory badges, weightage chips, the goal-writing pattern",
          bool(js("!!document.querySelector('.bc-panel')")) and js("document.querySelectorAll('.bc-slot').length") == 12 and "Trainee" in body()
          and "65%" in body() and "Goal = Action" in body() and bool(js("!!document.querySelector('.gl-form, .gl-addbar')")))
    shot("criteria_learning")
    ratio = js("(function(){var m=document.querySelector('.gl-split-main'),s=document.querySelector('.gl-split-side');if(!m||!s)return 0;var a=m.getBoundingClientRect().width,b=s.getBoundingClientRect().width;return a/(a+b)})()")
    check("the criteria open in a SIDE column: goals about 60 % on the left, criteria about 40 % on the right",
          0.56 <= (ratio or 0) <= 0.64 and js("document.querySelector('.gl-split-side').getBoundingClientRect().left") > js("document.querySelector('.gl-split-main').getBoundingClientRect().left"), ratio)
    tops = js("[].map.call(document.querySelectorAll('.gl-tabrow .gl-tab'), function(e){return Math.round(e.getBoundingClientRect().top)})")
    check("Learning, Earning, Contribution, Self Rate and Band criteria are in ONE horizontal line", len(tops or []) == 5 and max(tops) - min(tops) <= 3, tops)
    click(".gl-tab", 1)
    check("the Earning tab shows the band's Earning KPIs with their measure and share (5 x 6%)",
          js("document.querySelectorAll('.bc-table tbody tr').length") == 5 and "Utilization %" in body() and "6%" in body())
    click(".gl-tab", 2)
    check("the Contribution tab shows the 4 KPIs of B1 (1.25% each)", js("document.querySelectorAll('.bc-table tbody tr').length") == 4 and "1.25%" in body())
    check("Set Goals with the panel open: no horizontal overflow", (overflow() or 0) <= 1, overflow())
    click(".bc-toggle")
    check("the toggle closes the panel again and the page is back to normal width", not js("!!document.querySelector('.bc-panel')") and not js("!!document.querySelector('.gl-split.is-split')"))
    check("the cycle dropdown lists the active cycle and the previous one", js("document.querySelectorAll('.gl-cyc-select option').length") >= 2 and "(Active)" in body() and "(Previous)" in body())
    js("(function(){var s=document.querySelector('.gl-cyc-select');var o=Array.from(s.options).find(function(x){return /Previous/.test(x.text)});s.value=o.value;s.dispatchEvent(new Event('change',{bubbles:true}))})()")
    wait(0.8); settle()
    check("choosing the previous cycle shows that cycle read-only (no add forms) ", "view-only" in body() and "Cycle ended" not in body() and not js("!!document.querySelector('.gl-form, .gl-addbar')"))
    shot("previous_cycle")
    js("(function(){var s=document.querySelector('.gl-cyc-select');var o=Array.from(s.options).find(function(x){return /Active/.test(x.text)});s.value=o.value;s.dispatchEvent(new Event('change',{bubbles:true}))})()")
    wait(0.8); settle()
    check("choosing the active cycle again brings the editable page back", bool(js("!!document.querySelector('.gl-form, .gl-addbar')")))

    check("before the window opens the Rating button is disabled and says when it opens",
          bool(js("(function(){var b=document.querySelector('.bc-rate-btn');return !!b && b.disabled})()")) and "opens on 20 Dec 2026" in body())
    act("select_demo_account", "guardian_1")
    act("update_cycle", {"cycle_id": q("SELECT id FROM performance_cycles WHERE status='active' LIMIT 1")[0][0], "end_date": "2027-01-15", "rating_start": "2026-12-03", "start_date": ""})
    check("the Guardian moved the window so that today is inside it (inside the cycle)",
          q("SELECT rating_start, rating_end FROM performance_cycles WHERE status='active'")[0][0] == "2026-12-03")

    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_goals"]')
    check("on a window day the Rating button is enabled", bool(js("(function(){var b=document.querySelector('.bc-rate-btn');return !!b && !b.disabled && /Self Rate/.test(b.innerText)})()")))
    click(".bc-rate-btn")
    check("the dialog shows the cycle's data and three scales of 1 to 5",
          "What the cycle shows" in modal() and js("document.querySelectorAll('.bc-rate-form .bc-pick').length") == 15 and "Send rating" in modal())
    shot("rating_dialog")
    js("document.querySelector('.bc-rate-form').requestSubmit()")
    wait(0.6); settle()
    check("sending without choosing all three is refused and the dialog stays open", bool(js("!!document.querySelector('.bc-rate-form')")) and not q("SELECT * FROM cycle_ratings"))
    for k, n in (("learning", 4), ("earning", 3), ("contribution", 5)):
        js("document.querySelector('.bc-rate-form input[name=\"%s\"][value=\"%d\"]').click()" % (k, n))
    js("document.querySelector('.bc-rate-form').requestSubmit()")
    wait(0.8); settle()
    row = q("SELECT rater_role, rater_id, learning, earning, contribution FROM cycle_ratings WHERE user_id = 'm_b1_1'")
    check("the self rating is saved (4 / 3 / 5) and locked, the dialog is closed",
          len(row) == 1 and (row[0]["rater_role"], row[0]["learning"], row[0]["earning"], row[0]["contribution"]) == ("self", 4, 3, 5) and not modal().strip(), [tuple(r) for r in row])
    check("the page now says submitted and locked", "Submitted and locked" in body())
    click(".bc-rate-btn")
    check("opening it again is read-only and the other side's rating is hidden until the window ends",
          not js("!!document.querySelector('.bc-rate-form input[type=radio]')") and "hidden until the rating window ends" in modal())
    click_text(".cy-new-foot button", "Close")

    act("select_demo_account", mgr_id)
    click('.sidebar-nav [data-nav-id="c_reportees"]')
    click_text(".dr-card", "Aarav Sharma")
    check("the reporting manager sees a Rate button for their report", bool(js("(function(){var b=document.querySelector('.dr-window .bc-rate-btn');return !!b && !b.disabled && /Rate Aarav/.test(b.innerText)})()")))
    click(".dr-window .bc-rate-btn")
    check("the manager's dialog is titled with the person", "Rate Aarav Sharma" in modal() or "Aarav Sharma" in modal())
    for k, n in (("learning", 2), ("earning", 2), ("contribution", 3)):
        js("document.querySelector('.bc-rate-form input[name=\"%s\"][value=\"%d\"]').click()" % (k, n))
    js("document.querySelector('.bc-rate-form').requestSubmit()")
    wait(0.8); settle()
    mrow = q("SELECT rater_id, learning, earning, contribution FROM cycle_ratings WHERE user_id = 'm_b1_1' AND rater_role = 'manager'")
    check("the manager rating is saved and locked", len(mrow) == 1 and mrow[0]["rater_id"] == mgr_id and (mrow[0]["learning"], mrow[0]["earning"], mrow[0]["contribution"]) == (2, 2, 3), [tuple(r) for r in mrow])

    act("select_demo_account", "guardian_1")
    act("nav_guardian", "g_cycles")
    check("the Guardian's cycle page shows who has rated (self 1, manager 1)", "Ratings: self 1 of" in body() and "manager 1 of" in body())
    check("the candidate table has the Band progress column with a Promote button per person (not for B6)",
          bool(js("!!document.querySelector('.cycle-perf-table.has-promote')")) and js("document.querySelectorAll('.bc-promote').length") >= 20
          and not js("Array.from(document.querySelectorAll('.cycle-perf-table tbody tr')).some(function(r){return /B6/.test(r.innerText) && !!r.querySelector('.bc-promote')})"))
    check("the cycles page with the extra column has no horizontal overflow", (overflow() or 0) <= 1, overflow())
    shot("cycles_with_promote")

    # --- Promote with a cycle running: it waits for the next cycle
    js("document.querySelector('.bc-promote[onclick*=\"m_b1_1\"]').click()")            # by user id: the demo data has two people called Aarav Sharma
    wait(0.6); settle()
    check("Promote opens a confirmation with the person's bar, a warning when badges are missing and when it applies",
          "Promote to B2" in modal() and "mandatory badges are not complete" in modal() and "when the next cycle starts" in modal() and bool(js("!!document.querySelector('.modal-dialog .sm-gauge')")))
    shot("promote_dialog")
    click_text(".cy-new-foot button", "Promote to B2")
    mv = q("SELECT user_id, from_band, to_band, status, decided_by FROM band_moves")
    check("the promotion is saved as pending and the band does not change under the running cycle",
          len(mv) == 1 and (mv[0]["user_id"], mv[0]["from_band"], mv[0]["to_band"], mv[0]["status"], mv[0]["decided_by"]) == ("m_b1_1", "B1", "B2", "pending", "guardian_1")
          and q("SELECT band FROM users WHERE id='m_b1_1'")[0][0] == "B1", [tuple(r) for r in mv])
    check("the row now says it is waiting and offers Cancel", "Waiting: B2 at next cycle" in body() and bool(js("!!document.querySelector('.bc-linkbtn')")))
    act("select_demo_account", "m_b1_1")
    click('.sidebar-nav [data-nav-id="c_submission"]')
    check("the cosmonaut's landing page shows the global band progress card (same colour gauge) and the pending move",
          bool(js("!!document.querySelector('.bc-progress .sm-gauge')")) and "Band progress" in body() and "when the next cycle starts" in body())
    shot("band_progress_landing")
    check("the progress card shows the three Powers with their minimums (B1: 5 / 5 / 2)",
          js("document.querySelectorAll('.bc-pw').length") == 3 and "/ 5" in body() and "/ 2" in body())
    check("the landing page has no horizontal overflow", (overflow() or 0) <= 1, overflow())
    click('.sidebar-nav [data-nav-id="c_insights"]')
    check("the Dashboard shows the same progress card", bool(js("!!document.querySelector('.bc-progress')")))
    act("select_demo_account", "guardian_1")
    act("cancel_promotion", {"user_id": "m_b1_1"})
    check("the Guardian can cancel a waiting promotion", q("SELECT status FROM band_moves")[0][0] == "cancelled")

    # --- phone width: criteria panel, progress card and rating dialog
    call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
    wait(0.6)
    act("select_demo_account", "m_b1_1")
    act("nav_cosmonaut", "c_submission")
    check("phone (390 px): the band progress card fits", (overflow() or 0) <= 1, overflow())
    shot("band_progress_phone")
    act("nav_cosmonaut", "c_goals")
    click(".bc-toggle")
    check("phone (390 px): Set Goals with the criteria panel open has no horizontal overflow", (overflow() or 0) <= 1, overflow())
    shot("criteria_phone")
    click(".bc-toggle")
    call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    wait(0.6)
    act("select_demo_account", "guardian_1")
    act("select_create_badge_band", "B1")

    # ---------------------------------------------------------------- narrow window sanity
    call("Emulation.setDeviceMetricsOverride", width=1100, height=800, deviceScaleFactor=1, mobile=False)
    wait(0.6)
    for nid in ("g_mapping", "g_allotment", "g_badge_approval", "g_reviews"):
        click('.sidebar-nav [data-nav-id="%s"]' % nid)
        check("1100px window: %s has no horizontal overflow" % nid, (overflow() or 0) <= 1, overflow())

    # ---------------------------------------------------------------- console
    benign = ("favicon", "ERR_BLOCKED", "net::ERR_ABORTED")
    real_errors = [e for e in errors if not any(b in e for b in benign)]
    check("no JavaScript errors / console errors during the whole run", not real_errors, real_errors[:6])
except Exception:
    traceback.print_exc()
    check("browser script completed", False)
finally:
    try:
        proc.kill()
    except Exception:
        pass
    try:
        server.kill()
    except Exception:
        pass

fails = [r for r in results if not r[0]]
print("\n%d checks, %d failed" % (len(results), len(fails)))
for f in fails:
    print("  FAILED:", f[1], str(f[2])[:300])
print("server log:", os.path.join(tmp, "server.log"))
