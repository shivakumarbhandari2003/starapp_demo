"""
Run:  python scripts/seed_dashboard_demo.py [--name "Nisha Menon"] [--db data/starapp.db] [--dry]

Fills the cosmonaut Dashboard of one person (default Nisha Menon, B2) for the ACTIVE cycle, driving the REAL workflow with the same actions the UI sends:

* her own goals   - Learning (with the Power), Earning and Contribution goals; her reporting manager approves them, she completes them with a note, the manager accepts
                    some (points paid), leaves one in review, one approved and one pending, so every status shows;
* reporting manager - three B1 cosmonauts are made to report to her (`store.set_reporting_manager`, the routine the app uses); each sets goals; she approves, evaluates, leaves some open;
* reviewer        - the Guardian creates two B1 badges with her as the reviewer: she approves the first, it is published, mapped to the three reports, she accepts the request, releases the
                    project, they submit; she marks two (recommend approve) and the Guardian approves them (badge earned); the third waits for her marks. The second badge waits for her approval.

Re-running changes nothing once she has goals in the active cycle. --dry works on a throw-away copy and leaves the real database untouched.
"""
import argparse
import json
import os
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument("--name", default="Nisha Menon")
ap.add_argument("--db", default=os.path.join(ROOT, "data", "starapp.db"))
ap.add_argument("--dry", action="store_true", help="work on a throw-away copy")
args = ap.parse_args()

DB = os.path.abspath(args.db)
if args.dry:
    DB = os.path.join(tempfile.mkdtemp(prefix="starapp_dash_"), "starapp.db")
    src = sqlite3.connect(os.path.abspath(args.db))
    dst = sqlite3.connect(DB)
    src.backup(dst)                                                     # a consistent copy even while the app is running (WAL)
    src.close()
    dst.close()
os.environ["STARAPP_DB_PATH"] = DB
os.environ["DATABASE_URL"] = DB
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from starapp.app import StarAppController                      # noqa: E402  (the database path must be set before the app is imported)
from starapp.badge_generator import CAPABILITY_SKILLS_MAP       # noqa: E402
from starapp.storage import store                              # noqa: E402

PDF = "data:application/pdf;base64,JVBERi0xLjQKJSVFT0YK"
REPORTS = ["m_b1_4", "m_b1_5", "m_b1_6"]                        # B1 cosmonauts who will report to the person
REVIEW_TAXONOMY = [("Tech", "Reasoning"), ("Domain", "Outcome")]  # (Power, capability) of the two B1 badges she reviews
CONTRIBUTIONS = ["cc_001", "cc_002", "cc_005", "cc_011", "cc_012", "cc_023", "cc_024"]      # catalog ids: Outcome Driven, Sales Enablement, Cost Deduction


def q(sql, params=()):
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(sql, params).fetchall()]
    finally:
        c.close()


class Session:
    def __init__(self, uid):
        self.c = StarAppController()
        self.c.initialize()
        self.c.handle_event("select_demo_account", uid)
        self.uid = uid

    def ev(self, action, payload=""):
        self.c.handle_event(action, json.dumps(payload) if isinstance(payload, (dict, list)) else payload)
        if getattr(self.c, "flash_type", "") == "error":
            raise SystemExit(f"{self.uid}: {action} refused: {self.c.last_flash_message}")


def goals_of(uid, cycle, category=None):
    return [g for g in store.get_goals(uid, cycle) if category in (None, g["category"])]


def add_goal(S, category, title, power=""):
    before = {g["id"] for g in goals_of(S.uid, CYCLE, category)}
    S.ev("add_cosmonaut_goal", {"category": category, "title": title, "power": power})
    return next(g["id"] for g in goals_of(S.uid, CYCLE, category) if g["id"] not in before)


def pick_contributions(S, items):
    before = {g["id"] for g in goals_of(S.uid, CYCLE, "contribution")}
    S.ev("add_contribution_goals", {"items": [{"id": i, "qty": n} for i, n in items]})
    return [g["id"] for g in goals_of(S.uid, CYCLE, "contribution") if g["id"] not in before]


def settle(owner, manager, goal_id, upto, note):
    """Walk one goal as far as `upto`: pending -> approved -> in_review (owner completes with a note) -> accepted (manager evaluates)."""
    order = ["pending", "approved", "in_review", "accepted"]
    steps = order.index(upto)
    if steps >= 1:
        manager.ev("approve_cosmonaut_goal", goal_id)
    if steps >= 2:
        owner.ev("complete_cosmonaut_goal", {"goal_id": goal_id, "note": note})
    if steps >= 3:
        manager.ev("accept_cosmonaut_goal", goal_id)


def pick_skill(power, capability):
    taken_titles = {r["title"].lower() for r in q("SELECT title FROM badges")}
    used = {r["skill_name"] for r in q("SELECT s.skill_name FROM badge_skills s JOIN badge_powers p ON p.badge_id = s.badge_id JOIN badge_capabilities c ON c.badge_id = s.badge_id "
                                      "WHERE p.power_name = ? AND c.capability_name = ?", (power, capability))}
    for sk in CAPABILITY_SKILLS_MAP[capability]:
        if sk in used:
            continue
        for suffix in ("Foundations", "Essentials", "Applied"):
            if f"{sk} {suffix}".lower() not in taken_titles:
                return sk, f"{sk} {suffix}"
    raise SystemExit(f"no free skill left for {power} / {capability}")


def make_code(skill, band):
    base = f"{band}-{''.join(ch for ch in skill.upper() if ch.isalnum())[:3] or 'GEN'}"
    taken = {r["code"] for r in q("SELECT code FROM badges")}
    n = 1
    while f"{base}-{n:02d}" in taken:
        n += 1
    return f"{base}-{n:02d}"


def prompt_json(power, capability, skill, band, title):
    return {
        "title": title, "skill": skill, "capability": capability, "power": power, "target_band": band,
        "prompt": f"Create the {title} badge for {band}: {capability} under {power}.",
        "description": f"{title}: the first badge of {skill} under {capability} ({power}).",
        "learning_outcomes": [f"Explain the core ideas of {skill} within {capability}.", f"Apply {skill} to a defined problem with routine guidance.",
                              "Document the approach and the result so a reviewer can follow it."],
        "practice_project": {"intro": f"A short {skill} exercise.", "prompt": f"Work through a defined {skill} problem and report your reasoning.", "footnote": "Keep it concise."},
        "practice_prompt": f"Work through a defined {skill} problem and report your reasoning.",
        "learning_topics": [{"title": f"1. {skill} fundamentals", "description": f"The vocabulary and building blocks of {skill}.", "completed": False},
                            {"title": f"2. {skill} in practice", "description": f"A worked example of {skill} in a {capability} setting.", "completed": False},
                            {"title": "3. Evidence and review", "description": "What a reviewer needs to see to sign the work off.", "completed": False}],
        "learning_resources": {"intro": f"Reading and references for {skill}.", "prompt": "Use the approved internal references.", "footnote": ""},
        "resources_prompt": "Use the approved internal references."}


def marks(sid, each, decision):
    return {"submission_id": sid, "bu": each, "ar": each, "tk": each, "pr": each, "qa": each, "strengths": "Clear structure and sound reasoning.",
            "improvements": "Add a short section on trade-offs.", "feedback": "Solid, well-documented work.", "decision": decision}


def create_badge(G, power, capability, band, reviewer):
    skill, title = pick_skill(power, capability)
    code = make_code(skill, band)
    G.ev("nav_guardian", "g_create_badge")
    G.ev("select_create_badge_band", band)
    G.ev("select_badge_reviewer", reviewer)
    G.ev("update_badge_power", power)
    G.ev("update_badge_capability", capability)
    G.ev("update_badge_skill", skill)
    G.ev("preview_new_badge", {"code": code, "title": title, "prompt_json": json.dumps(prompt_json(power, capability, skill, band, title))})
    G.ev("create_badge", {"band": band, "power": power, "capability": capability, "skill": skill})
    rows = q("SELECT * FROM badges WHERE code = ?", (code,))
    if len(rows) != 1:
        raise SystemExit(f"badge {code} was not saved")
    return rows[0]["id"], skill, title


def run():
    global CYCLE
    user = next((u for u in store.get_all_cosmonauts() if u.name == args.name), None)
    if user is None:
        raise SystemExit(f"cosmonaut '{args.name}' not found")
    CYCLE = store.get_active_cycle_id()
    if goals_of(user.id, CYCLE):
        print(f"{user.name} already has goals in the active cycle: nothing to do")
        return
    cyc = store.get_cycle(CYCLE)
    anchor = (cyc.start_date or "2027-01-01")[:10]
    print(f"{user.name} ({user.band}), cycle {cyc.name}", flush=True)

    # ---- 1. the people who report to her
    for uid in REPORTS:
        if not store.set_reporting_manager(uid, user.id):
            raise SystemExit(f"could not make {uid} report to {user.id}")
    N, M = Session(user.id), Session(user.reporting_manager_id)
    print(f"  {len(REPORTS)} cosmonauts now report to {user.name}; her own manager is {M.uid}", flush=True)

    # ---- 2. her own goals (her manager approves / evaluates)
    plan = [("learning", "Earn the Tech badge on applied data reasoning", "Tech", "accepted"), ("learning", "Earn the Domain badge on delivery outcomes", "Domain", "accepted"),
            ("learning", "Earn the Leadership badge on guiding a team", "Leadership", "accepted"), ("learning", "Earn a second Tech badge on platform basics", "Tech", "approved"),
            ("earning", "Close the quarterly delivery milestone on time", "", "accepted"), ("earning", "Reduce rework on the shared pipeline by 10%", "", "accepted"),
            ("earning", "Hand over the runbook for the new service", "", "in_review"), ("earning", "Improve the review turnaround of the squad", "", "approved")]
    for cat, title, power, upto in plan:
        settle(N, M, add_goal(N, cat, title, power), upto, f"Completed: {title.lower()}.")
    ids = pick_contributions(N, [(CONTRIBUTIONS[0], 2), (CONTRIBUTIONS[1], 1), (CONTRIBUTIONS[2], 1), (CONTRIBUTIONS[3], 2), (CONTRIBUTIONS[4], 1), (CONTRIBUTIONS[5], 1)])
    ladder = ["accepted"] * 5 + ["in_review", "approved", "approved"]
    for gid, upto in zip(ids, ladder):
        settle(N, M, gid, upto, "Delivered and shared the outcome with the team.")
    pick_contributions(N, [(CONTRIBUTIONS[6], 1)])                                   # left pending: waits for her manager
    print(f"  own goals: {len(goals_of(user.id, CYCLE))} set", flush=True)

    # ---- 3. her direct reports' goals (she approves / evaluates)
    Reports = [Session(uid) for uid in REPORTS]
    for n, R in enumerate(Reports):
        lg = add_goal(R, "learning", "Earn the first badge of my band", ("Tech", "Domain", "Leadership")[n])
        eg = add_goal(R, "earning", "Deliver the assigned task with review sign-off")
        cg = pick_contributions(R, [(CONTRIBUTIONS[n], 1)])[0]
        for gid, upto in ((lg, ("accepted", "in_review", "approved")[n]), (eg, ("accepted", "accepted", "in_review")[n]), (cg, ("accepted", "approved", "pending")[n])):
            settle(R, N, gid, upto, "Completed and documented for review.")
    print("  reports' goals set", flush=True)

    # ---- 4. her reviewer work on B1 badges
    G = Session("guardian_1")
    band = "B1"
    for k, (power, capability) in enumerate(REVIEW_TAXONOMY):
        bid, skill, title = create_badge(G, power, capability, band, user.id)
        print(f"  badge {k + 1}: {title} (reviewer {user.name})", flush=True)
        if k == 1:
            continue                                                                  # stays at "waiting for her approval"
        N.ev("approve_submitted_badge", bid)
        G.ev("publish_badge", bid)
        G.ev("nav_guardian", "g_mapping")
        G.ev("select_mapping_band", band)
        G.ev("select_mapping_badge", title)
        for uid in REPORTS:
            G.ev("toggle_mapping_cosmonaut", uid)
        G.ev("toggle_mapping_reviewer", user.id)
        G.ev("select_mapping_review_anchor", anchor)
        G.ev("set_mapping_review_direction", "after")
        G.ev("send_mapping_requests", "{}")
        N.ev("accept_mapping_request", f"req_{band}_{bid}_{user.id}")
        G.ev("execute_cosmonaut_mapping", "{}")
        brief = f"Case Study\nA team needs {skill} applied to a defined {capability} problem.\n\nYour Challenge\nSolve it, show your reasoning and document the result."
        N.ev("send_reviewer_project", {"badge_id": bid, "title": f"{skill} project", "content": brief, "cosmonaut_ids": REPORTS, "status": "released"})
        slug = "".join(ch if ch.isalnum() else "-" for ch in skill.lower())
        sub_ids = []
        for R in Reports:
            R.ev("open_allocated_project_page", bid)
            R.ev("submit_project_deliverable", {"badge_id": bid, "pdf_name": f"{slug}_report.pdf", "pdf_payload": PDF, "code_name": f"{slug}.py",
                                                "code_payload": f"print('{skill}')", "github_url": f"https://github.com/starapp-demo/{slug}"})
            sub_ids.append(store.get_submissions_for_cosmonaut(R.uid, bid)[0].id)
        for sid, each in list(zip(sub_ids, (9, 8, 0)))[:2]:                          # she marks two; the third waits for her marks
            N.ev("submit_reviewer_assessment", marks(sid, each, "approve"))
            G.ev("open_submission_review_page", sid)
            G.ev("submit_guardian_final_assessment", marks(sid, each, "approve"))
    print("done", flush=True)


CYCLE = ""
try:
    run()
finally:
    try:
        store.db.conn.commit()
        store.db.conn.execute("PRAGMA wal_checkpoint(FULL)")                # the changes are in the .db file itself, not only in the -wal file
    except Exception as exc:                                                 # noqa: BLE001
        print("checkpoint warning:", exc)
print("database:", DB, "(copy)" if args.dry else "")
