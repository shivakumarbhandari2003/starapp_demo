"""
Run:  python scripts/seed_cosmonaut_tree.py [--name "Nisha Menon"] [--db data/starapp.db] [--dry]

Fills a cosmonaut's capability tree: for every (Power, capability) of the app's taxonomy (badge_generator.POWERS_LIST x CAPABILITIES_LIST) the person does not have yet, it
walks ONE new badge through the REAL workflow, the same actions the UI sends, so every table is filled the normal way and nothing is written behind the app's back:

  Guardian creates the badge (+ power / capability / skill rows) -> mapped reviewer approves it -> Guardian publishes -> Guardian maps reviewer + cosmonaut ->
  reviewer accepts the request -> allotment (timeline) -> reviewer releases the project -> cosmonaut submits the deliverables -> reviewer marks (recommend approve)
  -> Guardian approves -> badge earned (timeline completed, stars synced, notifications and activity written).

Re-running changes nothing once the tree is complete (a capability the person already has, earned or allotted, is skipped, so no capability is ever repeated in a Power).
--dry works on a throw-away copy of the database and leaves the real file untouched.
"""
import argparse
import json
import os
import shutil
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
    DB = os.path.join(tempfile.mkdtemp(prefix="starapp_seed_"), "starapp.db")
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
from starapp.badge_generator import CAPABILITIES_LIST, CAPABILITY_SKILLS_MAP, POWERS_LIST   # noqa: E402
from starapp.capabilities import build_capability_map          # noqa: E402
from starapp.storage import store                              # noqa: E402

PDF = "data:application/pdf;base64,JVBERi0xLjQKJSVFT0YK"
REVIEWER_POOL = ["m_b3_6", "m_b3_5", "m_b3_1", "m_b3_2", "m_b3_3", "m_b3_4"]        # B3 reviewers (strictly above the cosmonaut's band B2)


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


def have(user_id):
    """{(power, capability)} the person already has, earned or allotted."""
    from starapp.band_criteria import power_group
    out = set()
    for pn in build_capability_map(store, user_id)["root"]["children"]:
        for cn in pn["children"]:
            out.add((power_group(pn["label"]) or pn["label"], cn["label"]))
    return out


def used_skills(power, capability):
    return {r["skill_name"] for r in q("SELECT s.skill_name FROM badge_skills s JOIN badge_powers p ON p.badge_id = s.badge_id JOIN badge_capabilities c ON c.badge_id = s.badge_id "
                                        "WHERE p.power_name = ? AND c.capability_name = ?", (power, capability))}


def pick_skill(power, capability):
    """The first skill of the capability that no badge of this Power + capability uses yet, and a free badge title for it ('<skill> Foundations', else Essentials / Applied)."""
    taken_titles = {r["title"].lower() for r in q("SELECT title FROM badges")}
    used = used_skills(power, capability)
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
                              f"Document the approach and the result so a reviewer can follow it."],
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


def run():
    user = next((u for u in store.get_all_cosmonauts() if u.name == args.name), None)
    if user is None:
        raise SystemExit(f"cosmonaut '{args.name}' not found")
    band = str(user.band).upper()
    eligible = {r["id"] for r in store.get_eligible_badge_reviewers(band)}
    pool = [r for r in REVIEWER_POOL if r in eligible]
    if not pool:
        raise SystemExit(f"no eligible reviewer above {band}")
    missing = [(p, c) for p in POWERS_LIST for c in CAPABILITIES_LIST if (p, c) not in have(user.id)]
    print(f"{user.name} ({band}) has {15 - len(missing)} of 15 capabilities; adding {len(missing)}", flush=True)
    if not missing:
        return
    cycle = store.get_cycle(store.get_active_cycle_id())
    anchor = (cycle.start_date or "2027-01-01")[:10]
    G = Session("guardian_1")
    N = Session(user.id)
    for n, (power, capability) in enumerate(missing):
        skill, title = pick_skill(power, capability)
        code = make_code(skill, band)
        rev = pool[n % len(pool)]
        R = Session(rev)
        print(f"  [{n + 1}/{len(missing)}] {power} / {capability} / {skill}: {code} {title} (reviewer {rev})", flush=True)
        # 1. creation + reviewer approval + publish
        G.ev("nav_guardian", "g_create_badge")
        G.ev("select_create_badge_band", band)
        G.ev("select_badge_reviewer", rev)
        G.ev("update_badge_power", power)                                  # the taxonomy the Create Badge page offers: Power -> capability -> skill
        G.ev("update_badge_capability", capability)
        G.ev("update_badge_skill", skill)
        G.ev("preview_new_badge", {"code": code, "title": title, "prompt_json": json.dumps(prompt_json(power, capability, skill, band, title))})
        G.ev("create_badge", {"band": band, "power": power, "capability": capability, "skill": skill})
        rows = q("SELECT * FROM badges WHERE code = ?", (code,))
        if len(rows) != 1:
            raise SystemExit(f"badge {code} was not saved")
        bid = rows[0]["id"]
        R.ev("approve_submitted_badge", bid)
        G.ev("publish_badge", bid)
        # 2. mapping: reviewer <-> cosmonaut, reviewer accepts, allotment
        G.ev("nav_guardian", "g_mapping")
        G.ev("select_mapping_band", band)
        G.ev("select_mapping_badge", title)
        G.ev("toggle_mapping_cosmonaut", user.id)
        G.ev("toggle_mapping_reviewer", rev)
        G.ev("select_mapping_review_anchor", anchor)
        G.ev("set_mapping_review_direction", "after")
        G.ev("send_mapping_requests", "{}")
        R.ev("accept_mapping_request", f"req_{band}_{bid}_{rev}")
        G.ev("execute_cosmonaut_mapping", "{}")
        if not store.get_timeline(bid, user.id):
            raise SystemExit(f"{code}: no timeline after mapping")
        # 3. project + submission
        brief = f"Case Study\nA team needs {skill} applied to a defined {capability} problem.\n\nYour Challenge\nSolve it, show your reasoning and document the result."
        R.ev("send_reviewer_project", {"badge_id": bid, "title": f"{skill} project", "content": brief, "cosmonaut_ids": [user.id], "status": "released"})
        N.ev("open_allocated_project_page", bid)
        slug = "".join(ch if ch.isalnum() else "-" for ch in skill.lower())
        N.ev("submit_project_deliverable", {"badge_id": bid, "pdf_name": f"{slug}_report.pdf", "pdf_payload": PDF, "code_name": f"{slug}.py",
                                            "code_payload": f"print('{skill}')", "github_url": f"https://github.com/starapp-demo/{slug}"})
        subs = store.get_submissions_for_cosmonaut(user.id, bid)
        if len(subs) != 1:
            raise SystemExit(f"{code}: submission missing")
        sid = subs[0].id
        # 4. reviewer marks (recommend approve) + Guardian decision
        each = 9 if n % 2 == 0 else 8
        R.ev("submit_reviewer_assessment", marks(sid, each, "approve"))
        G.ev("open_submission_review_page", sid)
        G.ev("submit_guardian_final_assessment", marks(sid, each, "approve"))
        tl = store.get_timeline(bid, user.id)
        if store.get_submission(sid).status != "approved" or tl.status != "completed":
            raise SystemExit(f"{code}: not earned (submission {store.get_submission(sid).status}, timeline {tl.status})")
    after = have(user.id)
    print(f"done: {user.name} now has {sum(1 for p in POWERS_LIST for c in CAPABILITIES_LIST if (p, c) in after)} of 15 capabilities", flush=True)


try:
    run()
finally:
    try:
        store.db.conn.commit()
        store.db.conn.execute("PRAGMA wal_checkpoint(FULL)")                # the changes are in the .db file itself, not only in the -wal file
    except Exception as exc:                                                 # noqa: BLE001
        print("checkpoint warning:", exc)
print("database:", DB, "(copy)" if args.dry else "")
