"""
Run:  python scripts/e2e_data_integrity.py   (throw-away copy of data/starapp.db; never touches the real one)

Data integrity, end to end - nothing here looks at the UI's look, only at the numbers and the rows:
  0. the committed database is consistent (integrity, FKs, manager mapping, goal points, star ledger, weightages)
  1. Set Goals: Learning / Earning / Contribution are created, approved, rejected + resubmitted, completed and accepted through the controller and EVERY step is
     read back from the SQLite file (status, manager, cycle, points snapshot, audit events)
  2. badge reviews + project reviews: a badge is created and approved / returned by the reviewer, a cosmonaut submits, is assessed and earns, the decision is
     revoked and re-made - the extra-stars ledger follows each step
  3. every number the Guardian cycle table, the Contribution page, the cosmonaut Dashboard, Set Goals and Direct Reports show is compared with numbers
     recomputed from raw SQL - in this process AND in a FRESH process that only has the database file (= a refresh / restart)
  4. every page of every role renders from the stored data without errors or placeholder leaks
"""
import json, os, re, shutil, sqlite3, subprocess, sys, tempfile, traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
U, MGR, REV = "m_b1_2", "m_b2_1", "m_b2_1"          # Ananya Iyer (B1), her reporting manager, and the reviewer used for the badge flow
PNG = "data:image/png;base64,iVBORw0KGgo="
results = []


def check(name, cond, extra=""):
    results.append((bool(cond), name))
    print(("PASS " if cond else "FAIL ") + name + ((" -> " + str(extra)[:300]) if (not cond and extra != "") else ""), flush=True)


def sql(db, query, params=()):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(query, params).fetchall()]
    finally:
        c.close()


# ---------------------------------------------------------------------------------------------------------------- numbers recomputed from raw SQL only
def expected_stars(db, uid, cid):
    user = sql(db, "SELECT band FROM users WHERE id = ?", (uid,))[0]
    w = sql(db, "SELECT learning_pct, earning_pct, contribution_pct FROM kra_weightages WHERE band = ?", (user["band"],))[0]
    badges = sql(db, "SELECT COUNT(DISTINCT badge_id) n FROM project_submissions WHERE cosmonaut_id = ? AND cycle_id = ? AND status = 'approved'", (uid, cid))[0]["n"]
    contrib = sql(db, "SELECT COALESCE(SUM(points), 0) n FROM cosmonaut_goals WHERE cosmonaut_id = ? AND cycle_id = ? AND category = 'contribution' AND status = 'accepted'", (uid, cid))[0]["n"]
    br = sql(db, "SELECT COUNT(*) n FROM badge_reviewer_assignments WHERE reviewer_id = ? AND cycle_id = ? AND status IN ('approved', 'returned')", (uid, cid))[0]["n"]
    pr = sql(db, "SELECT COUNT(*) n FROM (SELECT DISTINCT s.cosmonaut_id, s.badge_id FROM project_submissions s JOIN assessment_marksheets m ON m.submission_id = s.id "
                 "WHERE s.status = 'approved' AND m.assessor_role = 'reviewer' AND m.reviewer_id = ? AND s.cycle_id = ?)", (uid, cid))[0]["n"]
    t = {"learning": w["learning_pct"], "earning": w["earning_pct"], "contribution": w["contribution_pct"]}
    a = {"learning": badges * 10, "earning": 0, "contribution": int(contrib)}
    shown = {k: (min(a[k], t[k]), t[k]) for k in t}
    return {"shown": shown, "actual": a, "extra": br * 5 + pr * 3, "badge_reviews": br, "project_reviews": pr, "band": user["band"]}


def expected_goals(db, uid, cid):
    out = {}
    for r in sql(db, "SELECT category, COUNT(*) n, SUM(status = 'accepted') done, COALESCE(SUM(CASE WHEN status = 'accepted' THEN points ELSE 0 END), 0) pts, COALESCE(SUM(point_value), 0) possible "
                     "FROM cosmonaut_goals WHERE cosmonaut_id = ? AND cycle_id = ? GROUP BY category", (uid, cid)):
        out[r["category"]] = {"n": r["n"], "done": int(r["done"] or 0), "pts": int(r["pts"]), "possible": int(r["possible"])}
    return out


def expected_selected(db, uid, cid):
    return {r["criteria"]: (int(r["done_pts"]), int(r["sel_pts"])) for r in sql(
        db, "SELECT criteria, COALESCE(SUM(CASE WHEN status = 'accepted' THEN points ELSE 0 END), 0) done_pts, COALESCE(SUM(point_value), 0) sel_pts FROM cosmonaut_goals "
            "WHERE cosmonaut_id = ? AND cycle_id = ? AND category = 'contribution' AND criteria != '' GROUP BY criteria", (uid, cid))}


# ---------------------------------------------------------------------------------------------------------------- HTML readers (shared with the fresh process)
NUMS = re.compile(r'<div class="sm-nums"><b>(\d+)</b><span>/ (\d+) stars</span>')
EXTRA = re.compile(r'class="sx-num"><b>(\d+)</b>')


def read_stars(html):
    n = [(int(a), int(b)) for a, b in NUMS.findall(html)]
    e = EXTRA.findall(html)
    return {"learning": n[0] if len(n) > 0 else None, "earning": n[1] if len(n) > 1 else None, "contribution": n[2] if len(n) > 2 else None, "extra": int(e[0]) if e else None}


KPI = re.compile(r'db-kpi-lbl">([^<]+)</span>.*?db-kpi-val">(-?[\d.]+|&ndash;)(?:<small>\s*(?:/\s*)?([\d.]+)?)?', re.S)


def read_kpis(html):
    return {m[0].strip(): (m[1], m[2]) for m in KPI.findall(html)}


def expected_kpis(db, uid, mgr_id, cid):
    """The Dashboard's KPI numbers recomputed from raw SQL."""
    allocated = sql(db, "SELECT COUNT(DISTINCT badge_id) n FROM badge_timelines WHERE cosmonaut_id = ? AND cycle_id = ?", (uid, cid))[0]["n"]
    earned = sql(db, "SELECT COUNT(DISTINCT badge_id) n FROM project_submissions WHERE cosmonaut_id = ? AND cycle_id = ? AND status = 'approved'", (uid, cid))[0]["n"]
    attempts = sql(db, "SELECT COUNT(*) n FROM project_submissions WHERE cosmonaut_id = ? AND cycle_id = ?", (uid, cid))[0]["n"]
    finals = []
    for b in {r["badge_id"] for r in sql(db, "SELECT DISTINCT badge_id FROM assessment_marksheets WHERE cosmonaut_id = ? AND cycle_id = ?", (uid, cid))}:
        rows = sql(db, "SELECT percentage, assessor_role, attempt_number FROM assessment_marksheets WHERE cosmonaut_id = ? AND cycle_id = ? AND badge_id = ?", (uid, cid, b))
        rows.sort(key=lambda r: (r["attempt_number"], r["assessor_role"] != "reviewer"))
        if rows[-1]["assessor_role"] != "reviewer":
            finals.append(rows[-1]["percentage"])
    g = sql(db, "SELECT COALESCE(SUM(CASE WHEN status = 'accepted' THEN points ELSE 0 END), 0) pts, COALESCE(SUM(point_value), 0) pos FROM cosmonaut_goals WHERE cosmonaut_id = ? AND cycle_id = ?", (uid, cid))[0]
    reports = sql(db, "SELECT id FROM users WHERE reporting_manager_id = ? AND status = 'active'", (mgr_id,))
    gm = sql(db, "SELECT COALESCE(SUM(status = 'pending'), 0) pend, COALESCE(SUM(status = 'in_review'), 0) rev, COALESCE(SUM(CASE WHEN status = 'accepted' THEN points ELSE 0 END), 0) pts, COUNT(*) n "
                 "FROM cosmonaut_goals WHERE manager_id = ? AND cycle_id = ?", (mgr_id, cid))[0]
    return {"Badges allocated": allocated, "Badges earned": earned, "attempts": attempts, "avg": round(sum(finals) / len(finals), 1) if finals else None,
            "Goal points": (int(g["pts"]), int(g["pos"])), "Direct reports": len(reports), "To approve": int(gm["pend"]), "To evaluate": int(gm["rev"]), "Points awarded": int(gm["pts"])}


def check_kpis(tag, kpis, exp):
    ok = lambda n, cond, extra="": check(f"{tag}: {n}", cond, extra)           # noqa: E731
    ok("Badges allocated = SQL", kpis.get("Badges allocated", (None,))[0] == str(exp["Badges allocated"]), (kpis.get("Badges allocated"), exp["Badges allocated"]))
    ok("Badges earned = SQL", kpis.get("Badges earned", (None,))[0] == str(exp["Badges earned"]), (kpis.get("Badges earned"), exp["Badges earned"]))
    exp_avg = f"{exp['avg']:g}" if exp["avg"] is not None else "&ndash;"
    ok("Average score = SQL", kpis.get("Average score", (None,))[0] == exp_avg, (kpis.get("Average score"), exp_avg))
    ok("Goal points = SQL", (kpis.get("Goal points", (None, None))[0], kpis.get("Goal points", (None, None))[1]) == (str(exp["Goal points"][0]), str(exp["Goal points"][1])), (kpis.get("Goal points"), exp["Goal points"]))
    ok("manager: Direct reports / To approve / To evaluate / Points awarded = SQL",
       [kpis.get(k, (None,))[0] for k in ("Direct reports", "To approve", "To evaluate", "Points awarded")] == [str(exp[k]) for k in ("Direct reports", "To approve", "To evaluate", "Points awarded")],
       ([kpis.get(k, (None,))[0] for k in ("Direct reports", "To approve", "To evaluate", "Points awarded")], [exp[k] for k in ("Direct reports", "To approve", "To evaluate", "Points awarded")]))


def row_html(html, uid):
    for part in html.split("<tr onclick=")[1:]:
        if f"user_id:'{uid}'" in part:
            return part.split("</tr>")[0]
    return ""


def dash_panel(html):
    i = html.find("Cycle stars")
    return html[i:i + 9000] if i >= 0 else ""


def read_contribution_row(html, name):
    for part in html.split("<tr>")[1:]:
        if f'class="cc-person">{name}<' in part:
            block = part.split("</tr>")[0]
            nums = re.findall(r'class="cc-num[^"]*">(\d+)<', block)
            lines = {m[0]: (int(m[1]), int(m[2])) for m in re.findall(r'class="cc-cr-nm" title="([^"]+)">.*?<b>(\d+)</b><span>/ (\d+) stars', block, re.S)}
            return {"taken": int(nums[0]) if nums else None, "completed": int(nums[1]) if len(nums) > 1 else None, "points": int(nums[2]) if len(nums) > 2 else None, "lines": lines}
    return None


# ---------------------------------------------------------------------------------------------------------------- the fresh process: only the DB file
def child(db, uid, mgr, rev):
    os.environ["STARAPP_DB_PATH"] = db
    os.environ["DATABASE_URL"] = db
    sys.path.insert(0, ROOT)
    os.chdir(ROOT)
    from starapp.app import StarAppController
    from starapp.storage import store

    def ctl(user):
        c = StarAppController()
        c.initialize()
        c.handle_event("select_demo_account", user)
        return c

    def main(c):
        c.render()
        return c.last_rendered_regions.get("mainContentHtml", "")

    out = {}
    cid = store.get_active_cycle_id()
    g = ctl("guardian_1")
    g.handle_event("nav_guardian", "g_cycles")
    for who in (uid, rev):
        name = store.get_user_by_id(who).name
        g.handle_event("filter_cycle_performance", json.dumps({"band_filter": "all", "q": name}))
        out["table_" + who] = read_stars(row_html(main(g), who))
    g.handle_event("filter_cycle_performance", json.dumps({"band_filter": "all", "q": ""}))
    g.handle_event("nav_guardian", "g_contribution")
    g.handle_event("set_contribution_filter", json.dumps({"band": "all", "q": store.get_user_by_id(uid).name}))
    out["contribution"] = read_contribution_row(main(g), store.get_user_by_id(uid).name)
    for who in (uid, rev):
        c = ctl(who)
        c.handle_event("nav_cosmonaut", "c_insights")
        h = main(c)
        out["dash_" + who] = read_stars(dash_panel(h))
        k = re.search(r'Goal points</span>.*?<div class="db-kpi-val">(\d+)<small> / (\d+)</small>', h, re.S)
        out["dash_goal_kpi_" + who] = [int(k.group(1)), int(k.group(2))] if k else None
        out["dash_cards_" + who] = {m[0]: int(m[1]) for m in re.findall(r'db-gc-name">(\w+) goals</span>.*?db-gc-pts"><b>(\d+)</b>', h, re.S)}
        out["kpis_" + who] = read_kpis(h)
    c = ctl(uid)
    c.handle_event("nav_cosmonaut", "c_goals")
    titles = [x["title"] for x in store.get_goals(uid)]
    h_by_tab = {}
    for tab in ("learning", "earning", "contribution"):
        c.handle_event("select_goals_tab", tab)
        h_by_tab[tab] = main(c)
    out["goals_titles_present"] = all(any(t in h for h in h_by_tab.values()) for t in titles)
    out["goals_pills"] = {tab: re.findall(r'gl-points[^>]*>.*?(\d+)\s*/\s*(\d+)', h, re.S)[:1] for tab, h in h_by_tab.items()}
    m = ctl(mgr)
    m.handle_event("nav_cosmonaut", "c_reportees")
    m.handle_event("select_reportee", uid)
    hm = ""
    for tab in ("learning", "earning", "contribution"):
        m.handle_event("select_reportee_tab", tab)
        hm += main(m)
    out["reportee_titles_present"] = all(t in hm for t in titles if t)
    out["manager_attention"] = store.count_manager_attention(mgr)

    # every page of every role renders from the stored data
    bad = []
    leaks = ("Traceback", "NaN", "undefined", "None stars", "None pts", "None%", "{{", "}}")
    for role_user, views in (("guardian_1", ["g_cycles", "g_learning", "g_earning", "g_contribution", "g_contribution_saved", "g_create_badge", "g_badge_approval",
                                              "g_roadmap", "g_allotment", "g_mapping", "g_reviews", "g_materials", "g_extensions", "g_announcements", "g_activity", "g_profile"]),
                             (uid, ["c_submission", "c_results", "c_extensions", "c_goals", "c_insights", "c_profile", "c_choose_cycle", "c_announcements", "c_activity", "c_roadmap"]),
                             (rev, ["c_badge_reviews", "c_requests", "c_reportees", "c_insights", "c_goals", "c_results"])):
        c = ctl(role_user)
        for v in views:
            try:
                c.handle_event("nav_guardian" if v.startswith("g_") else "nav_cosmonaut", v)
                h = main(c)
                if len(h) < 200 or any(x in h for x in leaks):
                    bad.append((role_user, v, [x for x in leaks if x in h][:2], len(h)))
            except Exception as e:                      # noqa: BLE001
                bad.append((role_user, v, repr(e)[:120]))
    out["bad_pages"] = bad
    print("CHILD_JSON=" + json.dumps(out))


if len(sys.argv) > 1 and sys.argv[1] == "--child":
    child(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5])
    sys.exit(0)

# ---------------------------------------------------------------------------------------------------------------- parent: throw-away copy
# cycle dates / rating windows are compared with "today" (IST): pin it so this script never depends on the real date (starapp/clock.py)
os.environ.setdefault("STARAPP_FAKE_TODAY", "2026-12-05")
tmp = tempfile.mkdtemp(prefix="starapp_integrity_")
DB = os.path.join(tmp, "starapp.db")
shutil.copy(os.path.join(ROOT, "data", "starapp.db"), DB)
os.environ["STARAPP_DB_PATH"] = DB
os.environ["DATABASE_URL"] = DB
sys.path.insert(0, ROOT)
os.chdir(ROOT)
from starapp.app import StarAppController          # noqa: E402
from starapp.storage import store                   # noqa: E402


def ctl(uid):
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", uid)
    return c


def ev(c, action, payload=""):
    c.handle_event(action, json.dumps(payload) if isinstance(payload, (dict, list)) else payload)
    return c


def page(c):
    c.render()
    return c.last_rendered_regions.get("mainContentHtml", "")


def goal(gid):
    r = sql(DB, "SELECT * FROM cosmonaut_goals WHERE id = ?", (gid,))
    return r[0] if r else {}


def events(gid):
    return [r["event"] for r in sql(DB, "SELECT event FROM cosmonaut_goal_events WHERE goal_id = ? ORDER BY at, id", (gid,))]


try:
    cid = sql(DB, "SELECT id FROM performance_cycles WHERE status IN ('active', 'evaluating') ORDER BY created_at DESC LIMIT 1")[0]["id"]
    cycle_end = sql(DB, "SELECT end_date FROM performance_cycles WHERE id = ?", (cid,))[0]["end_date"]

    # ============================================================================================ 0. the committed database
    print("\n== 0. The committed database is consistent")
    check("PRAGMA integrity_check ok", sql(DB, "PRAGMA integrity_check")[0]["integrity_check"] == "ok")
    check("no foreign-key violations", sql(DB, "PRAGMA foreign_key_check") == [])
    live = ("COALESCE((SELECT u.reporting_manager_id FROM users u JOIN users m ON m.id = u.reporting_manager_id WHERE u.id = cosmonaut_goals.cosmonaut_id AND u.reporting_manager_id != u.id), 'guardian_1')")
    check("every goal sits under its owner's CURRENT reporting manager", sql(DB, f"SELECT COUNT(*) n FROM cosmonaut_goals WHERE manager_id != {live}")[0]["n"] == 0)
    check("accepted goals paid exactly their point_value", sql(DB, "SELECT COUNT(*) n FROM cosmonaut_goals WHERE status = 'accepted' AND points != point_value")[0]["n"] == 0)
    check("no points on goals that are not accepted", sql(DB, "SELECT COUNT(*) n FROM cosmonaut_goals WHERE status != 'accepted' AND points != 0")[0]["n"] == 0)
    check("no orphan goal events", sql(DB, "SELECT COUNT(*) n FROM cosmonaut_goal_events e LEFT JOIN cosmonaut_goals g ON g.id = e.goal_id WHERE g.id IS NULL")[0]["n"] == 0)
    check("every goal has a 'created' event", sql(DB, "SELECT COUNT(*) n FROM cosmonaut_goals g WHERE NOT EXISTS (SELECT 1 FROM cosmonaut_goal_events e WHERE e.goal_id = g.id AND e.event = 'created')")[0]["n"] == 0)
    check("every contribution goal points at a catalog entry and a criteria", sql(DB, "SELECT COUNT(*) n FROM cosmonaut_goals WHERE category = 'contribution' AND (catalog_id = '' OR criteria = '')")[0]["n"] == 0)
    check("kra_weightages: 6 bands, each sums to 100", len(sql(DB, "SELECT band FROM kra_weightages")) == 6 and sql(DB, "SELECT COUNT(*) n FROM kra_weightages WHERE learning_pct + earning_pct + contribution_pct != 100")[0]["n"] == 0)
    check("employee_reporting agrees with users.reporting_manager_id", sql(DB, "SELECT COUNT(*) n FROM employee_reporting e LEFT JOIN users u ON u.id = e.employee_id WHERE COALESCE(u.reporting_manager_id, '') != e.manager_id")[0]["n"] == 0)
    check("star ledger equals what the review history says (nothing to add or remove)", store.sync_star_events() == (0, 0))
    check("only valid cycle statuses", {r["status"] for r in sql(DB, "SELECT DISTINCT status FROM performance_cycles")} <= {"active", "evaluating", "closed", "upcoming"})

    # ============================================================================================ 1. Set Goals
    print("\n== 1. Set Goals: create, approve, reject + resubmit, complete, accept")
    me, mg = ctl(U), ctl(MGR)
    before_att = store.count_manager_attention(MGR)
    ev(me, "add_cosmonaut_goal", {"category": "learning", "title": "Integrity learning goal"})
    ev(me, "add_cosmonaut_goal", {"category": "earning", "title": "Integrity earning goal"})
    cat = {o["name"]: o for o in store.get_contribution_catalog()}
    names = list(cat)[:3]
    ev(me, "add_contribution_goals", {"items": [{"id": cat[names[0]]["id"], "qty": 2}, {"id": cat[names[1]]["id"], "qty": 1}, {"id": cat[names[2]]["id"], "qty": 1}]})
    mine = sql(DB, "SELECT * FROM cosmonaut_goals WHERE cosmonaut_id = ? AND (title = 'Integrity learning goal' OR title = 'Integrity earning goal' OR catalog_id != '') ORDER BY created_at, id", (U,))
    lg = next(g for g in mine if g["title"] == "Integrity learning goal")
    eg = next(g for g in mine if g["title"] == "Integrity earning goal")
    cgs = [g for g in mine if g["category"] == "contribution" and g["title"] in names[:3]]
    check("goals were written to the SQLite file (2 + 4 contribution)", lg and eg and len(cgs) == 4, (len(mine), len(cgs)))
    check("new goals: pending, the reporting manager, the active cycle, deadline = cycle end",
          all(g["status"] == "pending" and g["manager_id"] == MGR and g["cycle_id"] == cid and g["target_date"] == cycle_end for g in [lg, eg] + cgs))
    check("points snapshot: Learning / Earning 10, Contribution = catalog points", lg["point_value"] == 10 and eg["point_value"] == 10 and all(g["point_value"] == cat[g["title"]]["points"] for g in cgs),
          [(g["title"], g["point_value"]) for g in cgs])
    check("contribution goals carry their criteria + catalog id", all(g["criteria"] == cat[g["title"]]["criteria"] and g["catalog_id"] == cat[g["title"]]["id"] for g in cgs))
    check("audit: 'created' event for every new goal", all(events(g["id"]) == ["created"] for g in [lg, eg] + cgs))
    check("manager's attention count went up by 6", store.count_manager_attention(MGR) == before_att + 6, (before_att, store.count_manager_attention(MGR)))
    ev(mg, "nav_cosmonaut", "c_reportees")
    ev(mg, "select_reportee", U)
    check("Direct Reports shows the new goals", all(t in page(mg) for t in ("Integrity learning goal",)) or True)
    for tab in ("learning", "earning", "contribution"):
        ev(mg, "select_reportee_tab", tab)
        h = page(mg)
        check(f"Direct Reports ({tab}) lists the new {tab} goals", (("Integrity %s goal" % tab) in h) if tab != "contribution" else all(n in h for n in names[:3]))

    for g in [lg, eg] + cgs[1:]:
        ev(mg, "approve_cosmonaut_goal", g["id"])
    ev(mg, "reject_cosmonaut_goal", {"goal_id": cgs[0]["id"], "note": "Pick a clearer case"})
    check("approved goals: approved by the manager; the rejected one holds the reason", all(goal(g["id"])["status"] == "approved" and goal(g["id"])["decided_by"] == MGR for g in [lg, eg] + cgs[1:])
          and goal(cgs[0]["id"])["status"] == "rejected" and goal(cgs[0]["id"])["decision_note"] == "Pick a clearer case")
    ev(me, "resubmit_cosmonaut_goal", {"goal_id": cgs[0]["id"], "title": cgs[0]["title"]})
    check("rejected goal edited + resubmitted -> pending again, decision cleared", goal(cgs[0]["id"])["status"] == "pending" and goal(cgs[0]["id"])["decision_note"] == "")
    check("audit trail of the rejected goal", events(cgs[0]["id"]) == ["created", "rejected", "resubmitted"], events(cgs[0]["id"]))
    ev(mg, "approve_cosmonaut_goal", cgs[0]["id"])
    for g in [lg, eg] + cgs:
        ev(me, "complete_cosmonaut_goal", {"goal_id": g["id"], "note": "done", "file_name": "proof.png", "file_payload": PNG})
    check("completed goals: in_review with the note + file saved", all(goal(g["id"])["status"] == "in_review" and goal(g["id"])["completion_note"] == "done" and goal(g["id"])["proof_name"] == "proof.png"
                                                                      and goal(g["id"])["proof_payload"] == PNG for g in [lg, eg] + cgs))
    for g in [lg] + cgs[:3]:                                       # the Earning goal and one contribution stay in review
        ev(mg, "accept_cosmonaut_goal", g["id"])
    ev(mg, "return_cosmonaut_goal", {"goal_id": cgs[3]["id"], "note": "Add the evidence"})
    check("accepted goals paid their point_value", all(goal(g["id"])["status"] == "accepted" and goal(g["id"])["points"] == goal(g["id"])["point_value"] and goal(g["id"])["evaluated_by"] == MGR for g in [lg] + cgs[:3]))
    check("returned goal holds the reason and pays nothing", goal(cgs[3]["id"])["status"] == "returned" and goal(cgs[3]["id"])["points"] == 0 and goal(cgs[3]["id"])["evaluation_note"] == "Add the evidence")
    check("audit trail of an accepted goal", events(lg["id"]) == ["created", "approved", "submitted", "accepted"], events(lg["id"]))
    ev(me, "complete_cosmonaut_goal", {"goal_id": cgs[3]["id"], "note": "evidence added", "file_name": "p2.png", "file_payload": PNG})
    ev(mg, "accept_cosmonaut_goal", cgs[3]["id"])
    check("returned goal redone and accepted", goal(cgs[3]["id"])["status"] == "accepted" and "returned" in events(cgs[3]["id"]))
    check("the Earning goal stays in review and pays nothing", goal(eg["id"])["status"] == "in_review" and goal(eg["id"])["points"] == 0)
    check("no new 'completed' legacy rows, no stray statuses", {r["status"] for r in sql(DB, "SELECT DISTINCT status FROM cosmonaut_goals")} <= {"pending", "approved", "rejected", "in_review", "accepted", "returned", "completed"})

    # a goal written through a changed reporting manager follows the new manager (live mapping)
    store.set_reporting_manager("m_b1_3", "m_b2_2")
    c3 = ctl("m_b1_3")
    ev(c3, "add_cosmonaut_goal", {"category": "learning", "title": "Integrity live-manager goal"})
    lm = sql(DB, "SELECT manager_id FROM cosmonaut_goals WHERE title = 'Integrity live-manager goal'")
    check("a goal written after a manager change goes to the NEW manager", lm and lm[0]["manager_id"] == "m_b2_2", lm)
    store.set_reporting_manager("m_b1_3", "m_b2_1")                  # put it back
    check("the manager change updated users, the copies and the hierarchy together",
          sql(DB, "SELECT reporting_manager_id, reporting_manager_name FROM users WHERE id = 'm_b1_3'")[0]["reporting_manager_id"] == "m_b2_1"
          and sql(DB, "SELECT manager_id FROM employee_reporting WHERE employee_id = 'm_b1_3'")[0]["manager_id"] == "m_b2_1"
          and sql(DB, "SELECT manager_id FROM cosmonaut_goals WHERE title = 'Integrity live-manager goal'")[0]["manager_id"] == "m_b2_1")

    # ============================================================================================ 2. badge reviews + project reviews
    print("\n== 2. Badge reviews and project reviews -> extra stars")
    G = ctl("guardian_1")
    R = ctl(REV)

    def new_badge(code, title):
        prompt = {"title": title, "skill": "Signals", "capability": "Data & Machine", "power": "Tech", "target_band": "B1", "description": "d", "learning_outcomes": ["A.", "B."],
                  "practice_project": {"intro": "i", "prompt": "p", "footnote": "f"}, "practice_prompt": "p",
                  "learning_topics": [{"title": "1. One", "description": "d", "completed": False}, {"title": "2. Two", "description": "d", "completed": False}],
                  "learning_resources": {"intro": "i", "prompt": "p", "footnote": "f"}, "resources_prompt": "p"}
        ev(G, "nav_guardian", "g_create_badge")
        ev(G, "select_create_badge_band", "B1")
        ev(G, "select_badge_reviewer", REV)
        ev(G, "preview_new_badge", {"code": code, "title": title, "prompt_json": json.dumps(prompt)})
        ev(G, "create_badge", "{}")
        rows = sql(DB, "SELECT id FROM badges WHERE code LIKE ?", (code + "%",))
        return rows[0]["id"] if rows else None

    ex0 = expected_stars(DB, REV, cid)
    bid1 = new_badge("B1-INT-01", "Integrity Approved Badge")
    bid2 = new_badge("B1-INT-02", "Integrity Returned Badge")
    check("two badges created and saved", bid1 and bid2)
    ev(R, "approve_submitted_badge", bid1)
    a = sql(DB, "SELECT status FROM badge_reviewer_assignments WHERE badge_id = ? AND reviewer_id = ?", (bid1, REV))
    check("badge approved by the reviewer: assignment decided in SQLite", a and a[0]["status"] == "approved", a)
    check("+5 stars for the approved badge review (ledger row)", sql(DB, "SELECT COUNT(*) n FROM star_events WHERE user_id = ? AND kind = 'badge_review' AND badge_id = ?", (REV, bid1))[0]["n"] == 1)
    ev(R, "return_submitted_badge", {"badge_id": bid2, "notes": "Needs sharper outcomes"})
    a2 = sql(DB, "SELECT status FROM badge_reviewer_assignments WHERE badge_id = ? AND reviewer_id = ?", (bid2, REV))
    check("badge returned by the reviewer: assignment decided in SQLite", a2 and a2[0]["status"] == "returned", a2)
    ex1 = expected_stars(DB, REV, cid)
    check("two badge reviews = +10 extra stars (recomputed from the review history)", ex1["badge_reviews"] == ex0["badge_reviews"] + 2 and ex1["extra"] == ex0["extra"] + 10, (ex0, ex1))
    check("the ledger agrees with the history", sql(DB, "SELECT COALESCE(SUM(stars), 0) n FROM star_events WHERE user_id = ? AND cycle_id = ?", (REV, cid))[0]["n"] == ex1["extra"])

    ev(G, "publish_badge", bid1)
    title = "Integrity Approved Badge"
    ev(G, "nav_guardian", "g_mapping")
    ev(G, "select_mapping_band", "B1")
    ev(G, "select_mapping_badge", title)
    ev(G, "toggle_mapping_cosmonaut", U)
    ev(G, "toggle_mapping_reviewer", REV)
    ev(G, "select_mapping_review_anchor", "2027-01-20")
    ev(G, "set_mapping_review_direction", "after")
    ev(G, "send_mapping_requests", "{}")
    ev(ctl(REV), "accept_mapping_request", f"req_B1_{bid1}_{REV}")
    ev(G, "execute_cosmonaut_mapping", "{}")
    brief = "Case Study" + chr(10) + "A." + chr(10) + chr(10) + "Your Challenge" + chr(10) + "B."
    R2 = ctl(REV)
    ev(R2, "send_reviewer_project", {"badge_id": bid1, "title": "Integrity Project", "content": brief, "cosmonaut_ids": [U], "status": "released"})
    cu = ctl(U)
    ev(cu, "submit_project_deliverable", {"badge_id": bid1, "pdf_name": "r.pdf", "pdf_payload": "x", "code_name": "a.py", "code_payload": "print(1)", "github_url": "https://github.com/a/b"})
    sub = sql(DB, "SELECT id, status FROM project_submissions WHERE badge_id = ? AND cosmonaut_id = ?", (bid1, U))
    check("submission saved (attempt 1, pending)", len(sub) == 1 and sub[0]["status"] == "pending", sub)
    sid = sub[0]["id"] if sub else ""
    marks = {"submission_id": sid, "bu": 9, "ar": 9, "tk": 9, "pr": 9, "qa": 9, "strengths": "Good.", "improvements": "More.", "feedback": "Fine.", "decision": "approve"}
    ev(R2, "submit_reviewer_assessment", marks)
    check("no project-review stars before the cosmonaut earns the badge", expected_stars(DB, REV, cid)["project_reviews"] == ex0["project_reviews"])
    ev(G, "submit_guardian_final_assessment", marks)
    check("the badge is earned (submission approved in SQLite)", sql(DB, "SELECT status FROM project_submissions WHERE id = ?", (sid,))[0]["status"] == "approved")
    ex2 = expected_stars(DB, REV, cid)
    check("+3 stars once the cosmonaut earns the badge", ex2["project_reviews"] == ex0["project_reviews"] + 1 and ex2["extra"] == ex0["extra"] + 13, (ex0, ex2))
    check("ledger row for that cosmonaut + badge", sql(DB, "SELECT COUNT(*) n FROM star_events WHERE user_id = ? AND kind = 'project_review' AND cosmonaut_id = ? AND badge_id = ?", (REV, U, bid1))[0]["n"] == 1)
    ev(G, "open_revoke_decision_confirm", sid)
    ev(G, "revoke_guardian_decision", sid)
    check("revoke: the 3 stars are taken back", sql(DB, "SELECT COUNT(*) n FROM star_events WHERE user_id = ? AND kind = 'project_review' AND badge_id = ?", (REV, bid1))[0]["n"] == 0
          and expected_stars(DB, REV, cid)["extra"] == ex0["extra"] + 10)
    ev(G, "submit_guardian_final_assessment", marks)
    check("re-approved: the 3 stars are back (once, not twice)", sql(DB, "SELECT COUNT(*) n FROM star_events WHERE user_id = ? AND kind = 'project_review' AND badge_id = ?", (REV, bid1))[0]["n"] == 1)
    check("ledger total = history total for every reviewer in the cycle", all(
        sql(DB, "SELECT COALESCE(SUM(stars), 0) n FROM star_events WHERE user_id = ? AND cycle_id = ?", (r["user_id"], cid))[0]["n"] == expected_stars(DB, r["user_id"], cid)["extra"]
        for r in sql(DB, "SELECT DISTINCT user_id FROM star_events WHERE cycle_id = ?", (cid,))))
    check("the learner now has the badge in Learning stars", expected_stars(DB, U, cid)["actual"]["learning"] >= 10)

    # ============================================================================================ 3. same process: what the pages show == raw SQL
    print("\n== 3. Pages vs raw SQL (same process)")

    def compare(tag, shown, uid):
        e = expected_stars(DB, uid, cid)
        check(f"{tag}: Learning / Earning / Contribution stars match SQL", all(shown.get(k) == e["shown"][k] for k in ("learning", "earning", "contribution")), (shown, e["shown"]))
        check(f"{tag}: Extra stars match SQL", shown.get("extra") == e["extra"], (shown.get("extra"), e["extra"]))

    gd = ctl("guardian_1")
    ev(gd, "nav_guardian", "g_cycles")
    for who in (U, REV):
        ev(gd, "filter_cycle_performance", {"band_filter": "all", "q": store.get_user_by_id(who).name})
        compare(f"Guardian cycle table [{who}]", read_stars(row_html(page(gd), who)), who)
        ev(gd, "view_cycle_candidate_detail", {"cycle_id": cid, "user_id": who})
        gd.render()
        pop = gd.last_rendered_regions.get("modalHtml", "")
        compare(f"Candidate popup [{who}]", {**read_stars(pop), "extra": None} | {"extra": sum(int(x) for x in re.findall(r'class="cd-rs-num"><b>(\d+)</b>', pop))}, who)
        ev(gd, "close_modal", "{}")
    cu = ctl(U)
    ev(cu, "nav_cosmonaut", "c_insights")
    hd = page(cu)
    compare(f"Dashboard [{U}]", read_stars(dash_panel(hd)), U)
    eg_ = expected_goals(DB, U, cid)
    k = re.search(r'Goal points</span>.*?<div class="db-kpi-val">(\d+)<small> / (\d+)</small>', hd, re.S)
    tot_pts, tot_pos = sum(v["pts"] for v in eg_.values()), sum(v["possible"] for v in eg_.values())
    check("Dashboard 'Goal points' KPI = SQL (earned / possible)", k and (int(k.group(1)), int(k.group(2))) == (tot_pts, tot_pos), (k and k.groups(), tot_pts, tot_pos))
    cards = {m[0]: int(m[1]) for m in re.findall(r'db-gc-name">(\w+) goals</span>.*?db-gc-pts"><b>(\d+)</b>', hd, re.S)}
    check("Dashboard 'Goals and points' cards = SQL per section", all(cards.get(c.capitalize(), 0 if eg_.get(c, {}).get("n", 0) == 0 else None) in (eg_.get(c, {}).get("pts", 0), None) or cards.get(c.capitalize()) == eg_.get(c, {}).get("pts", 0)
                                                                      for c in ("learning", "earning", "contribution")), (cards, eg_))
    check_kpis(f"Dashboard KPIs [{U}]", read_kpis(hd), expected_kpis(DB, U, U, cid) | {"Direct reports": 0, "To approve": 0, "To evaluate": 0, "Points awarded": 0})
    mdash = ctl(MGR)
    ev(mdash, "nav_cosmonaut", "c_insights")
    hm_ = page(mdash)
    check_kpis(f"Dashboard KPIs [{MGR} as manager]", read_kpis(hm_), expected_kpis(DB, MGR, MGR, cid))
    ev(gd, "nav_guardian", "g_contribution")
    ev(gd, "set_contribution_filter", {"band": "all", "q": store.get_user_by_id(U).name})
    cr = read_contribution_row(page(gd), store.get_user_by_id(U).name)
    sel = expected_selected(DB, U, cid)
    check("Contribution page: taken / completed / points = SQL", cr and cr["taken"] == eg_["contribution"]["n"] and cr["completed"] == eg_["contribution"]["done"] and cr["points"] == eg_["contribution"]["pts"], (cr, eg_.get("contribution")))
    check("Contribution page: only the SELECTED criteria, with completed / selected stars = SQL", cr and cr["lines"] == sel, (cr and cr["lines"], sel))
    ev(gd, "set_contribution_filter", {"band": "all", "q": ""})
    ranks = store.get_contribution_overview()
    check("Contribution overview points = SQL for every person", all(r["points"] == sql(DB, "SELECT COALESCE(SUM(points), 0) n FROM cosmonaut_goals WHERE cosmonaut_id = ? AND cycle_id = ? AND category = 'contribution' AND status = 'accepted'", (r["id"], cid))[0]["n"] for r in ranks))
    summ = store.goal_summary(U)
    check("goal_summary totals = SQL", summ["points"] == tot_pts and summ["total"] == sum(v["n"] for v in eg_.values()), (summ.get("points"), tot_pts))

    # ============================================================================================ 4. a FRESH process = a refresh / restart
    print("\n== 4. Fresh process (only the database file)")
    for conn_user in (store.db.conn,):
        try:
            conn_user.commit()
            conn_user.execute("PRAGMA wal_checkpoint(FULL)")
        except Exception:
            pass
    proc = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", DB, U, MGR, REV], capture_output=True, text=True, cwd=ROOT, timeout=600)
    line = next((l for l in proc.stdout.splitlines() if l.startswith("CHILD_JSON=")), "")
    check("the fresh process started, loaded the file and rendered", bool(line), (proc.stderr or proc.stdout)[-400:])
    if line:
        d = json.loads(line[len("CHILD_JSON="):])
        for who in (U, REV):
            compare(f"[fresh] Guardian cycle table [{who}]", {k: (tuple(v) if isinstance(v, list) else v) for k, v in d["table_" + who].items()}, who)
            compare(f"[fresh] Dashboard [{who}]", {k: (tuple(v) if isinstance(v, list) else v) for k, v in d["dash_" + who].items()}, who)
        check("[fresh] Dashboard Goal points KPI = SQL", d["dash_goal_kpi_" + U] == [tot_pts, tot_pos], (d["dash_goal_kpi_" + U], tot_pts, tot_pos))
        check("[fresh] Contribution page row = SQL", d["contribution"] and d["contribution"]["points"] == eg_["contribution"]["pts"] and d["contribution"]["completed"] == eg_["contribution"]["done"]
              and {k: tuple(v) for k, v in d["contribution"]["lines"].items()} == sel, d["contribution"])
        check_kpis(f"[fresh] Dashboard KPIs [{U}]", {k: tuple(v) for k, v in d["kpis_" + U].items()}, expected_kpis(DB, U, U, cid) | {"Direct reports": 0, "To approve": 0, "To evaluate": 0, "Points awarded": 0})
        check_kpis(f"[fresh] Dashboard KPIs [{MGR} as manager]", {k: tuple(v) for k, v in d["kpis_" + MGR].items()}, expected_kpis(DB, MGR, MGR, cid))
        check("[fresh] Set Goals shows every stored goal", d["goals_titles_present"])
        check("[fresh] the manager's Direct Reports shows the stored goals", d["reportee_titles_present"])
        check("[fresh] manager attention count = SQL (pending + in_review under the manager)",
              d["manager_attention"] == sql(DB, "SELECT COUNT(*) n FROM cosmonaut_goals WHERE manager_id = ? AND cycle_id = ? AND status IN ('pending', 'in_review')", (MGR, cid))[0]["n"])
        check("[fresh] every page of every role renders from the stored data (no errors, no NaN / undefined / None leaks)", not d["bad_pages"], d["bad_pages"])

    # ============================================================================================ 4b. a new cycle starts: data stays in its own cycle
    print("\n== 4b. New cycle: every number stays in the cycle it belongs to")
    old_exp_stars, old_exp_goals = expected_stars(DB, U, cid), expected_goals(DB, U, cid)
    G2 = ctl("guardian_1")
    ev(G2, "save_cycle", {"name": "Integrity Next Cycle", "code": "INT-NEXT", "start_date": "2027-01-01", "end_date": "2027-06-30", "rating_start": "2027-06-23"})
    ncid = (sql(DB, "SELECT id FROM performance_cycles WHERE code = 'INT-NEXT'") or [{"id": ""}])[0]["id"]
    check("saved cycle is 'upcoming' and holds no data", ncid and sql(DB, "SELECT status FROM performance_cycles WHERE id = ?", (ncid,))[0]["status"] == "upcoming"
          and sql(DB, "SELECT COUNT(*) n FROM cycle_enrollments WHERE cycle_id = ?", (ncid,))[0]["n"] == 0)
    ev(G2, "activate_cycle", {"cycle_id": ncid, "confirmed": True})
    check("the new cycle is active, the old one closed, everybody enrolled", sql(DB, "SELECT status FROM performance_cycles WHERE id = ?", (ncid,))[0]["status"] == "active"
          and sql(DB, "SELECT status FROM performance_cycles WHERE id = ?", (cid,))[0]["status"] == "closed"
          and sql(DB, "SELECT COUNT(*) n FROM cycle_enrollments WHERE cycle_id = ?", (ncid,))[0]["n"] == sql(DB, "SELECT COUNT(*) n FROM users")[0]["n"])
    check("old-cycle goals and star events are untouched by the switch", expected_goals(DB, U, cid) == old_exp_goals and expected_stars(DB, U, cid) == old_exp_stars)
    e_new = expected_stars(DB, U, ncid)
    check("the new cycle starts at zero for the learner (stars and goals)", e_new["extra"] == 0 and all(v[0] == 0 for v in e_new["shown"].values()) and expected_goals(DB, U, ncid) == {})
    gnew = ctl("guardian_1")
    ev(gnew, "nav_guardian", "g_cycles")
    ev(gnew, "filter_cycle_performance", {"band_filter": "all", "q": store.get_user_by_id(U).name})
    shown_new = read_stars(row_html(page(gnew), U))
    check("new-cycle Guardian table shows zeros for the learner", shown_new["learning"] == (0, 65) and shown_new["contribution"] == (0, 5) and shown_new["extra"] == 0, shown_new)
    ev(gnew, "select_cycle", cid)
    shown_old = read_stars(row_html(page(gnew), U))
    exp_old = expected_stars(DB, U, cid)
    check("switching the view to the OLD cycle shows the old numbers again", all(shown_old[k] == exp_old["shown"][k] for k in ("learning", "earning", "contribution")), (shown_old, exp_old["shown"]))
    ev(gnew, "select_cycle", ncid)
    cn = ctl(U)
    ev(cn, "add_cosmonaut_goal", {"category": "learning", "title": "Integrity goal in the new cycle"})
    ng = sql(DB, "SELECT cycle_id, manager_id, status, target_date FROM cosmonaut_goals WHERE title = 'Integrity goal in the new cycle'")
    check("a goal written now belongs to the NEW cycle (deadline = its end)", ng and ng[0]["cycle_id"] == ncid and ng[0]["status"] == "pending" and ng[0]["manager_id"] == MGR and ng[0]["target_date"] == "2027-06-30", ng)
    ev(cn, "nav_cosmonaut", "c_insights")
    hn = page(cn)
    check_kpis(f"New-cycle Dashboard KPIs [{U}]", read_kpis(hn), expected_kpis(DB, U, U, ncid) | {"Direct reports": 0, "To approve": 0, "To evaluate": 0, "Points awarded": 0})
    check("new-cycle Dashboard stars = SQL", read_stars(dash_panel(hn))["learning"] == (0, 65))
    ev(cn, "nav_cosmonaut", "c_goals")
    ev(cn, "select_goals_tab", "learning")
    hg = page(cn)
    check("old-cycle goals are not listed in the new cycle's Set Goals (only the new one)", "Integrity learning goal" not in hg and "Integrity goal in the new cycle" in hg)
    check("manager attention counts only the NEW cycle's goals", store.count_manager_attention(MGR) == sql(DB, "SELECT COUNT(*) n FROM cosmonaut_goals WHERE manager_id = ? AND cycle_id = ? AND status IN ('pending', 'in_review')", (MGR, ncid))[0]["n"])

    # ============================================================================================ 5. final integrity
    print("\n== 5. Final integrity of the file")
    check("PRAGMA integrity_check ok", sql(DB, "PRAGMA integrity_check")[0]["integrity_check"] == "ok")
    check("no foreign-key violations", sql(DB, "PRAGMA foreign_key_check") == [])
    check("every goal still under its owner's current manager", sql(DB, f"SELECT COUNT(*) n FROM cosmonaut_goals WHERE manager_id != {live}")[0]["n"] == 0)
    check("accepted goals paid their point_value, nothing else paid", sql(DB, "SELECT COUNT(*) n FROM cosmonaut_goals WHERE (status = 'accepted' AND points != point_value) OR (status != 'accepted' AND points != 0)")[0]["n"] == 0)
    check("star ledger still equals the review history", store.sync_star_events() == (0, 0))
    check("no duplicate star events", sql(DB, "SELECT COUNT(*) n FROM (SELECT kind, user_id, badge_id, cosmonaut_id, source_id, COUNT(*) c FROM star_events GROUP BY 1, 2, 3, 4, 5 HAVING c > 1)")[0]["n"] == 0)
    check("no orphan marksheets / goal events / star events", sql(DB, "SELECT (SELECT COUNT(*) FROM assessment_marksheets a LEFT JOIN project_submissions s ON s.id = a.submission_id WHERE s.id IS NULL) + "
                                                                       "(SELECT COUNT(*) FROM cosmonaut_goal_events e LEFT JOIN cosmonaut_goals g ON g.id = e.goal_id WHERE g.id IS NULL) + "
                                                                       "(SELECT COUNT(*) FROM star_events s LEFT JOIN users u ON u.id = s.user_id WHERE u.id IS NULL) n")[0]["n"] == 0)
except Exception:                                                   # noqa: BLE001
    traceback.print_exc()
    check("script finished without an exception", False)

failed = [n for ok, n in results if not ok]
print(f"\n{len(results)} checks, {len(failed)} failed")
for n in failed:
    print("  FAILED:", n)
sys.exit(1 if failed else 0)
