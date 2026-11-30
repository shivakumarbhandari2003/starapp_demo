"""
Run:  python scripts/gen_diagrams.py [--db data/starapp.db] [--mermaid path/to/mermaid.min.js]

Generates the project's ER and sequence diagrams into docs/diagrams/:
  ER_DIAGRAM.md          Mermaid ER diagrams (overview + one per domain) built from the LIVE database schema (PRAGMA table_info / foreign_key_list / index_list),
                         plus a data dictionary of every table. Declared foreign keys are solid lines; logical references (id columns without a FK) are dotted.
  SEQUENCE_DIAGRAMS.md   Mermaid sequence diagrams of the main flows (hand-written from the controller / storage code, write sets verified by tracing the SQL
                         of every action on a throw-away database copy).
  svg/*.svg              every diagram rendered to SVG (headless Chrome + mermaid; skipped with a warning when either is missing)
  starapp_diagrams.html  one offline page with all rendered diagrams (no CDN, no network)
The database is opened read-only; nothing in the application is touched.
"""
import argparse, html, json, os, re, sqlite3, subprocess, sys, tempfile, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "diagrams")

# --------------------------------------------------------------------------------------------------------------------------------------------------
# curated knowledge: what each table is for, the domains, and the references the database does not enforce (no FOREIGN KEY)
# --------------------------------------------------------------------------------------------------------------------------------------------------
PURPOSE = {
    "users": "Every person: cosmonauts, reviewers, the Guardian and the admin account. Holds band, track, reporting manager (copy of the hierarchy) and the login password.",
    "bands": "Band catalogue B1-B6 (+ CEO): level, display name and the reviewer rules that depend on the band.",
    "learning_tracks": "Learning tracks (SD, AIE, SE, EXEC) a person belongs to.",
    "user_band_memberships": "The band and track a user is a member of (one row per user).",
    "system_roles": "Role catalogue: guardian, badge_reviewer, project_reviewer, cosmonaut.",
    "permissions": "Coarse permission catalogue used by the REST RBAC.",
    "role_permissions": "Which permission each role holds (role x permission).",
    "user_role_assignments": "Which roles a user holds (user x role); one person can hold several.",
    "user_sessions": "REST login sessions (cookie starapp_session): expiry and last activity. Not used by the UI dispatch channel.",
    "cosmonaut_profiles": "Extra profile data of a cosmonaut: batch, assigned Guardian, skills and certifications.",
    "employee_reporting": "The reporting hierarchy as manager x employee pairs with both bands (kept in step with users.reporting_manager_id).",
    "badge_reviewer_qualifications": "The band range a user may review (min_band .. max_band).",
    "schema_version": "Schema version marker of the database.",
    "badges": "The milestone (curriculum) a cosmonaut earns: content, target band, pass percentage, workflow status, publication state, assigned reviewer and the cycle it belongs to.",
    "badge_powers": "Taxonomy: the power a badge belongs to (one per badge).",
    "badge_capabilities": "Taxonomy: the capability a badge belongs to (one per badge, may be custom).",
    "badge_skills": "Taxonomy: the skill a badge trains (one per badge, may be custom).",
    "badge_prerequisites": "Roadmap locking: a badge that must be earned before another (badge x prerequisite badge).",
    "custom_capabilities": "Capabilities added by the Guardian beyond the built-in taxonomy.",
    "custom_skills": "Skills added by the Guardian beyond the built-in taxonomy.",
    "learning_materials": "PDFs / links / videos attached to a badge (and its topics).",
    "badge_reviewer_assignments": "A badge sent to a higher-band reviewer for approval: status pending / approved / returned / cancelled / expired and the 48-hour due time.",
    "badge_review_events": "Audit trail of every step of a badge's approval (created, approved, returned, edited ...).",
    "band_mappings": "The Guardian's pairing of cosmonauts and reviewers to a badge (JSON payload with cosmonauts, reviewers, review dates and completed cosmonauts).",
    "mapping_requests": "Invitation to a reviewer to take a badge (24-hour window): pending / accepted / rejected, with expiry data.",
    "badge_timelines": "One calendar per cosmonaut and badge: milestone dates, actual dates, reviewer and status (active, reviewer_assessed, completed, retake_required).",
    "reviewer_project_prompts": "The project brief a reviewer sends (status released / draft) and the cosmonaut's project request (status requested / fulfilled).",
    "deadline_extensions": "A cosmonaut's request to move a deadline and the Guardian's decision.",
    "project_submissions": "A cosmonaut's attempt at a badge's project (append-only: attempt_number), with PDF, code and GitHub payloads and the attempt status.",
    "assessment_marksheets": "A graded attempt: the five rubric criteria, total, percentage and decision, written by the reviewer (recommendation) or the Guardian (final decision).",
    "performance_cycles": "A 6-month performance cycle: dates, status (upcoming, active, evaluating, closed), hike policy and where its badges were cloned from.",
    "cycle_enrollments": "Who is enrolled in which cycle, with the band, role, track, salary and reporting manager used in that cycle.",
    "cycle_performance_appraisals": "The persisted appraisal of a person for a cycle: scores, tier, hike, promotion band, remarks and status.",
    "kra_weightages": "How a cycle's 100 stars split between Learning, Earning and Contribution for each band (the three percentages sum to 100).",
    "cosmonaut_goals": "A goal on the Set Goals page (learning / earning / contribution): status machine, reporting manager, points snapshot, completion note and file.",
    "cosmonaut_goal_events": "Append-only audit trail of every goal step with the actor and note.",
    "contribution_catalog": "The Guardian's predefined contribution goals (criteria, name, points, availability) cosmonauts pick from.",
    "star_events": "Ledger of the extra stars earned by reviewing: 5 per badge review, 3 per cosmonaut whose project review ended with the badge earned (derived, rebuilt by sync_star_events).",
    "announcements": "A broadcast message from the Guardian (all / selected cosmonauts / a badge).",
    "announcement_recipients": "Who an announcement was sent to (announcement x cosmonaut).",
    "announcement_read_receipts": "Who has read an announcement and when.",
    "notifications": "Per-user notifications (title, message, link section, read flag).",
    "activity_events": "Audit and activity feed: event type, actor, cosmonaut, badge, summary and cycle.",
}

DOMAINS = [
    ("identity", "1. People, roles and access", ["users", "bands", "learning_tracks", "user_band_memberships", "system_roles", "permissions", "role_permissions",
                                                 "user_role_assignments", "user_sessions", "cosmonaut_profiles", "employee_reporting", "badge_reviewer_qualifications", "schema_version"]),
    ("catalog", "2. Badge catalogue, authoring and approval", ["badges", "badge_powers", "badge_capabilities", "badge_skills", "badge_prerequisites", "custom_capabilities", "custom_skills",
                                                                "learning_materials", "badge_reviewer_assignments", "badge_review_events"]),
    ("delivery", "3. Mapping and delivery", ["band_mappings", "mapping_requests", "badge_timelines", "reviewer_project_prompts", "deadline_extensions"]),
    ("assessment", "4. Submissions and assessment", ["project_submissions", "assessment_marksheets"]),
    ("cycles", "5. Performance cycles and appraisals", ["performance_cycles", "cycle_enrollments", "cycle_performance_appraisals", "kra_weightages"]),
    ("goals", "6. Goals, contribution and stars", ["cosmonaut_goals", "cosmonaut_goal_events", "contribution_catalog", "star_events", "kra_weightages"]),
    ("comms", "7. Communication and audit", ["announcements", "announcement_recipients", "announcement_read_receipts", "notifications", "activity_events"]),
]

# (child table, column, parent table, parent column, note) - ids the application treats as references but the database does not enforce
CYCLE_SCOPED = ["activity_events", "announcements", "assessment_marksheets", "badge_review_events", "badge_reviewer_assignments", "badge_timelines", "badges", "band_mappings",
                "cosmonaut_goal_events", "cosmonaut_goals", "deadline_extensions", "learning_materials", "mapping_requests", "notifications", "project_submissions",
                "reviewer_project_prompts", "star_events"]
LOGICAL = (
    [(t, "cycle_id", "performance_cycles", "id", "cycle scope") for t in CYCLE_SCOPED] +
    [("performance_cycles", "cloned_from_cycle_id", "performance_cycles", "id", "badges cloned from this cycle"),
     ("users", "reporting_manager_id", "users", "id", "reporting manager (self reference)"),
     ("cycle_enrollments", "reporting_manager_id", "users", "id", "manager in that cycle"),
     ("badge_timelines", "reviewer_id", "users", "id", "mapped reviewer"),
     ("cosmonaut_goals", "manager_id", "users", "id", "approving reporting manager"),
     ("cosmonaut_goals", "catalog_id", "contribution_catalog", "id", "catalog entry the goal was picked from"),
     ("cosmonaut_goal_events", "cosmonaut_id", "users", "id", "goal owner"),
     ("cosmonaut_goal_events", "actor_id", "users", "id", "who did the step"),
     ("star_events", "badge_id", "badges", "id", "badge reviewed / earned"),
     ("star_events", "cosmonaut_id", "users", "id", "cosmonaut of a project review"),
     ("star_events", "source_id", "badge_reviewer_assignments", "id", "assignment of a badge review"),
     ("band_mappings", "badge_id", "badges", "id", "mapped badge (also inside the JSON payload)"),
     ("announcements", "badge_id", "badges", "id", "badge an announcement is about"),
     ("notifications", "related_badge_id", "badges", "id", "badge a notification is about"),
     ("reviewer_project_prompts", "badge_id", "badges", "id", "badge the project belongs to"),
     ("activity_events", "cosmonaut_id", "users", "id", "cosmonaut concerned"),
     ("activity_events", "badge_id", "badges", "id", "badge concerned"),
     ("kra_weightages", "band", "bands", "code", "band the split applies to")]
)
SKIP_IN_DOMAIN_LOGICAL = {"cycle scope"}          # drawn only in the cycle-scope diagram so the other diagrams stay readable

# --------------------------------------------------------------------------------------------------------------------------------------------------
# schema
# --------------------------------------------------------------------------------------------------------------------------------------------------


def load_schema(db_path):
    c = sqlite3.connect("file:" + db_path.replace("\\", "/") + "?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    tabs = [r["name"] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    schema = {}
    for t in tabs:
        cols = [dict(r) for r in c.execute(f"PRAGMA table_info({t})")]
        fks = [dict(r) for r in c.execute(f"PRAGMA foreign_key_list({t})")]
        uniq = set()
        for r in c.execute(f"PRAGMA index_list({t})"):
            if r["unique"]:
                ic = [x["name"] for x in c.execute(f"PRAGMA index_info({r['name']})")]
                if len(ic) == 1:
                    uniq.add(ic[0])
        sql = c.execute("SELECT sql FROM sqlite_master WHERE name = ?", (t,)).fetchone()["sql"] or ""
        schema[t] = {"cols": cols, "fks": fks, "unique": uniq, "checks": checks_of(sql)}
    views = [dict(r) for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'view'")]
    c.close()
    return schema, [v["name"] for v in views]


def checks_of(sql):
    out, i = [], 0
    while True:
        m = re.search(r"CHECK\s*\(", sql[i:], re.I)
        if not m:
            return out
        start = i + m.end()
        depth, j = 1, start
        while j < len(sql) and depth:
            depth += {"(": 1, ")": -1}.get(sql[j], 0)
            j += 1
        out.append(" ".join(sql[start:j - 1].split()))
        i = j


def mtype(t):
    t = (t or "TEXT").upper().split("(")[0].strip()
    return re.sub(r"[^A-Z]", "", t) or "TEXT"


def pk_cols(s):
    return [c["name"] for c in s["cols"] if c["pk"]]


def col_line(table, schema, c, logical_cols):
    keys = []
    if c["pk"]:
        keys.append("PK")
    fk = next((f for f in schema[table]["fks"] if f["from"] == c["name"]), None)
    if fk:
        keys.append("FK")
    if c["name"] in schema[table]["unique"] and not c["pk"]:
        keys.append("UK")
    note = ""
    if fk:
        note = f'{fk["table"]}.{fk["to"]}'
    elif c["name"] in logical_cols:
        note = "logical ref: " + logical_cols[c["name"]]
    k = (" " + ", ".join(keys)) if keys else ""
    n = f' "{note}"' if note else ""
    return f"        {mtype(c['type'])} {c['name']}{k}{n}"


def relation(schema, child, fk):
    """Mermaid relationship line for a declared FK."""
    col = next(c for c in schema[child]["cols"] if c["name"] == fk["from"])
    child_pk = pk_cols(schema[child])
    parent_end = "|o" if (not col["notnull"] and not col["pk"]) else "||"
    if col["pk"] and len(child_pk) == 1:
        child_end = "o|"                      # the FK is the whole PK: at most one child row
    else:
        child_end = "o{"
    return f'    {fk["table"]} {parent_end}--{child_end} {child} : "{fk["from"]}"'


def logical_relation(child, col, parent):
    return f'    {parent} |o..o{{ {child} : "{col}"'


def entity_block(table, schema, logical_cols, stub=False):
    cols = schema[table]["cols"]
    if stub:
        cols = [c for c in cols if c["pk"]][:2] or cols[:1]
    lines = [f"    {table} {{"] + [col_line(table, schema, c, logical_cols) for c in cols] + ["    }"]
    return "\n".join(lines)


def domain_er(tables, schema, include_cycle_scope=False):
    tset = set(tables)
    logical_by_child = {}
    rels, used_logical, stubs = [], [], set()
    for t in tables:
        for fk in schema[t]["fks"]:
            rels.append(relation(schema, t, fk))
            if fk["table"] not in tset:
                stubs.add(fk["table"])
    for (child, col, parent, pcol, note) in LOGICAL:
        if child in tset and (parent in tset or parent in schema):
            if note in SKIP_IN_DOMAIN_LOGICAL and not include_cycle_scope:
                continue
            if parent not in tset:
                stubs.add(parent)
            logical_by_child.setdefault(child, {})[col] = f"{parent}.{pcol}"
            used_logical.append((child, col, parent))
    # inbound declared FKs from tables outside the domain are not drawn (they belong to that table's own domain)
    parts = ["erDiagram"]
    for t in tables:
        parts.append(entity_block(t, schema, logical_by_child.get(t, {})))
    for s in sorted(stubs - tset):
        parts.append(entity_block(s, schema, {}, stub=True))
    parts.extend(rels)
    for child, col, parent in used_logical:
        parts.append(logical_relation(child, col, parent))
    return "\n".join(parts)


def overview_er(schema):
    """Whole-schema map as a left-to-right flowchart grouped by domain (an ER diagram with 43 entities and one 25-child hub is unreadable);
    an arrow runs parent -> child for every declared FOREIGN KEY, the label is the FK column."""
    parts = ["flowchart LR"]
    seen = set()
    fills = ["#dbeafe", "#fde7c8", "#d9f2e3", "#efdcfa", "#fbd9dd", "#fff3b8", "#d6f1f4"]
    for i, (key, title, tables) in enumerate(DOMAINS):
        members = [t for t in tables if t not in seen]
        seen.update(members)
        parts += [f"    {t}[{t}]" for t in members]
        parts.append(f"    classDef d{i} fill:{fills[i % len(fills)]},stroke:#17345c,color:#071629")
        parts.append(f"    class {','.join(members)} d{i}")
    for t in sorted(schema):
        for fk in schema[t]["fks"]:
            parts.append(f"    {fk['table']} --> {t}")
    parts.append("    classDef hub stroke-width:4px,font-weight:bold")
    parts.append("    class users,badges,performance_cycles hub")
    return "\n".join(parts)


def cycle_scope_er(schema):
    parts = ["erDiagram"]
    for t in CYCLE_SCOPED:
        parts.append(f'    performance_cycles |o..o{{ {t} : "cycle_id"')
    parts.append('    performance_cycles |o..o{ performance_cycles : "cloned_from_cycle_id"')
    parts.append('    performance_cycles ||--o{ cycle_enrollments : "cycle_id"')
    parts.append('    performance_cycles ||--o{ cycle_performance_appraisals : "cycle_id"')
    return "\n".join(parts)


# --------------------------------------------------------------------------------------------------------------------------------------------------
# sequence diagrams (hand-written; the table sets were verified by tracing every action's SQL)
# --------------------------------------------------------------------------------------------------------------------------------------------------
SEQ = []


def seq(key, title, intro, body):
    SEQ.append({"key": "seq_" + key, "title": title, "intro": intro, "mermaid": body.strip("\n")})


seq("request", "S1. Every action: browser to database and back",
    "The path every click takes. One shared in-memory store is serialised by a dispatch lock; the controller enforces the rules, writes through the store to SQLite and returns only the HTML regions that changed.",
    """
sequenceDiagram
    autonumber
    participant B as Browser (js/bridge.js)
    participant A as FastAPI /api/v1/dispatch
    participant C as StarAppController (one per session)
    participant S as DataStore (storage.py)
    participant D as SQLite (data/starapp.db)
    B->>A: POST {action, payload, session_id} + X-Session-Id
    A->>A: validate session id, take _dispatch_lock (worker thread)
    A->>C: get_session_controller(session) (LRU) / restore signed state on boot
    A->>C: handle_event(action, payload)
    C->>S: _expire_overdue_mapping_requests + _expire_overdue_badge_reviews
    S->>D: UPDATE only requests / assignments that are past due
    alt Guardian-only action by a non-Guardian
        C-->>A: flash "no permission" and re-render (nothing written)
    else selected cycle is closed and the action writes
        C-->>A: flash "closed cycle (read-only)" and re-render
    else allowed
        C->>S: cycle_scope(effective cycle)
        C->>C: _handle_event_impl(action) - validate, authorise per row
        C->>S: storage method (add_goal, save_badge, goal_update ...)
        S->>D: INSERT / UPDATE inside one transaction (ON CONFLICT DO UPDATE, never INSERT OR REPLACE on parents)
        S-->>C: mark_dirty
        opt action can earn or take back review stars
            C->>S: sync_star_events()
            S->>D: diff the derived star ledger (INSERT missing / DELETE stale)
        end
    end
    C->>S: render() reads pages, sidebar, modal (indexed queries, memoised aggregates)
    S->>D: SELECT
    C-->>A: regions {mainContentHtml, sidebarHtml, modalHtml, ...} + signed session_state
    A->>A: signature of regions - live-sync polls get {unchanged} when only a countdown moved
    A-->>B: JSON {regions, session_state}
    B->>B: updateRegions patches only the changed DOM regions, stores the signed session
""")

seq("auth", "S2. Sign-in, quick login and REST sessions",
    "The UI signs in through the dispatch channel (no session table row). The REST API has its own cookie session stored in user_sessions.",
    """
sequenceDiagram
    autonumber
    actor P as Person
    participant B as Browser
    participant A as FastAPI
    participant C as StarAppController
    participant S as DataStore
    participant D as SQLite
    rect rgb(234, 242, 252)
    Note over P,D: UI sign-in (dispatch channel)
    P->>B: enter email and password
    B->>A: POST /api/v1/dispatch {action: login, email, password}
    A->>C: handle_event(login)
    C->>S: authenticate_user(email, password, require_password)
    S->>D: SELECT users (email or username, password check)
    alt valid
        C->>S: get_active_cycle_id()
        S->>D: SELECT performance_cycles WHERE status active / evaluating
        C->>C: current_user, selected_cycle_id, home view (Guardian: g_cycles, others: c_submission)
        C-->>B: regions + signed session_state (flash "Welcome back")
    else invalid
        C-->>B: login view with the error message
    end
    Note over P,D: Quick login (STARAPP_DEMO_MODE=true) skips the password: select_demo_account(user_id)
    end
    rect rgb(240, 253, 244)
    Note over P,D: REST sign-in (/api/v1/auth)
    B->>A: POST /api/v1/auth/login
    A->>D: SELECT users, verify, INSERT user_sessions (id, user_id, role, expires_at)
    A-->>B: Set-Cookie starapp_session
    B->>A: GET /api/v1/auth/me (cookie)
    A->>D: SELECT user_sessions JOIN users, UPDATE last_active_at (at most every 5 minutes)
    B->>A: POST /api/v1/auth/logout
    A->>D: DELETE user_sessions row
    end
""")

seq("badge", "S3. Badge authoring, reviewer approval and the first extra stars",
    "A Guardian authors a badge for a band; a strictly higher-band reviewer approves or returns it within 48 hours. Either decision completes a badge review and earns the reviewer 5 stars.",
    """
sequenceDiagram
    autonumber
    actor G as Guardian
    actor R as Reviewer (higher band)
    participant C as StarAppController
    participant S as DataStore
    participant D as SQLite
    G->>C: select_create_badge_band(B1) and select_badge_reviewer(R)
    C->>S: get_eligible_badge_reviewers(band) - strictly higher bands only
    S->>D: SELECT users, bands, badge_reviewer_qualifications
    G->>C: preview_new_badge(code, title, prompt_json) - structured JSON validated
    G->>C: create_badge
    C->>S: save_badge(pending_review, unpublished)
    S->>D: INSERT badges + badge_powers / badge_capabilities / badge_skills
    C->>S: assign reviewer (review_due_at = now + 48 h)
    S->>D: INSERT badge_reviewer_assignments (pending), badge_review_events (created_and_submitted)
    C->>S: add_notification(reviewer) + add_activity
    S->>D: INSERT notifications, activity_events
    alt reviewer approves
        R->>C: approve_submitted_badge(badge_id)
        C->>S: approve_badge - authorize_badge_decision (band rule)
        S->>D: UPDATE badges workflow_status = approved
        S->>D: UPDATE badge_reviewer_assignments status = approved, decided_at
        S->>D: INSERT badge_review_events (approved), notifications, activity_events
    else reviewer returns with feedback
        R->>C: return_submitted_badge(badge_id, notes)
        C->>S: return_badge
        S->>D: UPDATE badges workflow_status = returned, badge_reviewer_assignments status = returned
        S->>D: INSERT badge_review_events (returned), notifications, activity_events
    else 48 hours pass
        C->>S: _expire_overdue_badge_reviews (runs before every action)
        S->>D: UPDATE badge_reviewer_assignments status = expired
    end
    S->>S: sync_star_events() after approve / return
    S->>D: INSERT star_events (kind badge_review, 5 stars, once per assignment)
    G->>C: publish_badge(badge_id) once approved
    C->>S: save_badge(is_published, published_by, published_at)
    S->>D: UPSERT badges (+ taxonomy rows), INSERT notifications, activity_events
""")

seq("mapping", "S4. Mapping and allotment: who takes which badge",
    "The Guardian pairs cosmonauts and reviewers to a published badge. Reviewers have 24 hours to accept; the execute step builds the calendars.",
    """
sequenceDiagram
    autonumber
    actor G as Guardian
    actor R as Reviewer
    participant C as StarAppController
    participant S as DataStore
    participant D as SQLite
    G->>C: select_mapping_band / select_mapping_badge / toggle_mapping_cosmonaut / toggle_mapping_reviewer
    Note right of C: selections live in the session only (nothing is saved yet)
    G->>C: select_mapping_review_anchor + set_mapping_review_direction (review date rules)
    G->>C: send_mapping_requests
    C->>S: save_mapping_request per reviewer (expires_at = now + 24 h)
    S->>D: INSERT mapping_requests (pending, id req_band_badge_reviewer), notifications
    alt reviewer accepts
        R->>C: accept_mapping_request(req_id)
        C->>S: update request
        S->>D: UPDATE mapping_requests status = accepted, INSERT notifications, activity_events
    else reviewer rejects or 24 hours pass
        R->>C: reject_mapping_request(req_id)
        S->>D: UPDATE mapping_requests status = rejected / expired
        G->>C: resend_mapping_request(req_id) (new window)
    end
    G->>C: execute_cosmonaut_mapping
    C->>S: save_band_mapping(badge, cosmonauts, accepted reviewers, review dates)
    S->>D: DELETE + INSERT band_mappings (status active)
    C->>S: create a calendar for every mapped cosmonaut (reviewer = owner reviewer)
    S->>D: UPSERT badge_timelines (milestone dates, status active), UPSERT badges (assigned cosmonaut ids, is_allocated)
    S->>D: INSERT activity_events
    G->>C: save_allotment_timeline(...) edits dates later
    S->>D: UPSERT badge_timelines
""")

seq("project", "S5. Project, submission, assessment, Guardian decision and revoke",
    "Attempts are append-only. The reviewer only recommends (marks lock after one submission); the Guardian decides, and only the Guardian can revoke. Earning the badge pays the reviewer 3 stars, revoking takes them back.",
    """
sequenceDiagram
    autonumber
    actor X as Cosmonaut
    actor R as Reviewer
    actor G as Guardian
    participant C as StarAppController
    participant S as DataStore
    participant D as SQLite
    opt cosmonaut asks for the project
        X->>C: request_project(badge_id)
        S->>D: INSERT reviewer_project_prompts (status requested)
    end
    R->>C: send_reviewer_project(badge_id, title, content, cosmonaut_ids)
    C->>S: save_project_prompt (released, 72 h window rule)
    S->>D: INSERT reviewer_project_prompts (released), notifications, activity_events
    X->>C: submit_project_deliverable(pdf, code, github_url)
    C->>S: add_submission (attempt_number = previous + 1, never overwritten)
    S->>D: INSERT project_submissions (pending) and UPSERT badge_timelines
    S->>D: INSERT notifications (reviewer), activity_events
    R->>C: submit_reviewer_assessment(5 criteria, decision recommend_*)
    C->>S: save marksheet (assessor_role = reviewer, once per attempt)
    S->>D: INSERT assessment_marksheets, UPSERT project_submissions (reviewer_assessed), badge_timelines
    S->>D: INSERT notifications (Guardian), activity_events
    alt Guardian earns the badge (score >= badge passing_percentage)
        G->>C: submit_guardian_final_assessment(decision approve)
        S->>D: INSERT assessment_marksheets (assessor_role = guardian, locked)
        S->>D: UPSERT project_submissions (approved), badge_timelines (completed, actual_award_date)
        S->>D: UPSERT band_mappings (completed_cosmonauts, status completed when all earned)
        C->>S: sync_star_events()
        S->>D: INSERT star_events (kind project_review, 3 stars, once per reviewer + cosmonaut + badge)
    else Re-attempt or Reject
        G->>C: submit_guardian_final_assessment(resubmission_requested / rejected)
        S->>D: UPSERT project_submissions (retake_required) - the cosmonaut then submits attempt N+1 as a new row
    end
    opt Guardian revokes the decision
        G->>C: open_revoke_decision_confirm then revoke_guardian_decision
        S->>D: DELETE the Guardian marksheet, project_submissions back to reviewer_assessed, badge_timelines reset
        S->>D: UPSERT band_mappings (mapping active again)
        C->>S: sync_star_events()
        S->>D: DELETE star_events (the project_review stars)
    end
""")

seq("goals", "S6. Set Goals: create, approve, complete, accept",
    "Learning, Earning and Contribution goals all go through the person's CURRENT reporting manager (read live from users). People with nobody above them settle automatically.",
    """
sequenceDiagram
    autonumber
    actor X as Cosmonaut
    actor M as Reporting manager
    participant C as StarAppController
    participant S as DataStore
    participant D as SQLite
    X->>C: add_cosmonaut_goal(category, title)
    C->>S: resolve_goal_manager(user) - live from users.reporting_manager_id
    S->>D: SELECT users JOIN users (valid manager) else guardian_1
    C->>S: add_goal(active cycle, deadline = cycle end, point_value 10)
    S->>D: INSERT cosmonaut_goals (pending) + cosmonaut_goal_events (created)
    alt manager is above
        C->>S: add_notification(manager)
        S->>D: INSERT notifications
    else nobody above (Guardian / B6)
        C->>S: goal_update(pending to approved, decided_by auto)
        S->>D: UPDATE cosmonaut_goals + INSERT cosmonaut_goal_events (auto_approved)
    end
    M->>C: open Direct Reports (c_reportees)
    C->>S: get_direct_reports(manager) and rehome_goals(ids)
    S->>D: SELECT users, UPDATE cosmonaut_goals.manager_id to the CURRENT manager (heals stale copies)
    alt approve
        M->>C: approve_cosmonaut_goal(goal_id)
        S->>D: UPDATE cosmonaut_goals (approved) + event approved + INSERT notifications
    else reject with a reason
        M->>C: reject_cosmonaut_goal(goal_id, note)
        S->>D: UPDATE cosmonaut_goals (rejected, decision_note) + event rejected
        X->>C: resubmit_cosmonaut_goal(goal_id, title)
        S->>D: UPDATE cosmonaut_goals (pending, decision cleared) + event resubmitted
    end
    X->>C: complete_cosmonaut_goal(note, file data URL up to about 5 MB)
    S->>D: UPDATE cosmonaut_goals (in_review, completion_note, proof_name, proof_payload) + event submitted
    alt manager accepts
        M->>C: accept_cosmonaut_goal(goal_id)
        S->>D: UPDATE cosmonaut_goals (accepted, points = point_value, evaluated_by) + event accepted + INSERT notifications
    else manager returns it
        M->>C: return_cosmonaut_goal(goal_id, note)
        S->>D: UPDATE cosmonaut_goals (returned, evaluation_note) + event returned
        X->>C: complete_cosmonaut_goal again
    end
""")

seq("contribution", "S7. Contribution catalog and picking contribution goals",
    "Only the Guardian maintains the catalog. A cosmonaut picks entries (the same one up to 10 times); each pick snapshots the points so later catalog edits never change old goals.",
    """
sequenceDiagram
    autonumber
    actor G as Guardian
    actor X as Cosmonaut
    actor M as Reporting manager
    participant C as StarAppController
    participant S as DataStore
    participant D as SQLite
    G->>C: save_contribution_option(criteria, name, points 1-50)
    C->>C: Guardian-only action check (_GUARDIAN_ONLY_ACTIONS)
    C->>S: add / update_contribution_option (criteria + name unique)
    S->>D: INSERT or UPDATE contribution_catalog
    G->>C: toggle_contribution_option(id) (available on / off)
    S->>D: UPDATE contribution_catalog.active
    X->>C: open_contribution_picker
    C->>S: get_contribution_catalog() (active entries)
    S->>D: SELECT contribution_catalog ORDER BY sort_order
    X->>C: add_contribution_goals(items [{id, qty}]) (qty 1-10, at most 30 per cycle)
    loop every pick x qty
        C->>S: add_goal(catalog_id, criteria, point_value = catalog points)
        S->>D: INSERT cosmonaut_goals (pending) + cosmonaut_goal_events (created)
    end
    C->>S: add_notification(manager)
    S->>D: INSERT notifications
    Note over X,M: the approve / complete / accept steps are exactly S6
    G->>C: open Contribution page
    C->>S: get_contribution_overview() and get_kra_weightages()
    S->>D: grouped SELECT cosmonaut_goals (taken, completed, points, selected per criteria)
""")

seq("cycle", "S8. Performance cycles: save, start (with warning), finalize",
    "A new cycle is only saved (status upcoming). Starting it while the running cycle has not ended asks for confirmation; starting finalizes and closes the old cycle and enrols everybody.",
    """
sequenceDiagram
    autonumber
    actor G as Guardian
    participant C as StarAppController
    participant Y as cycles.py
    participant S as DataStore
    participant D as SQLite
    G->>C: save_cycle(name, id, start, end)
    C->>Y: schedule_cycle - unique name and id, end after start
    Y->>S: save_cycle(status upcoming)
    S->>D: INSERT performance_cycles + activity_events (cycle_scheduled)
    G->>C: activate_cycle(cycle_id)
    C->>Y: cycles_still_running(today IST)
    alt another open cycle ends today or later
        C-->>G: warning dialog (cycle_start_confirm) - nothing written
        G->>C: activate_cycle(cycle_id, confirmed)
    end
    C->>Y: activate_cycle
    loop every open cycle
        Y->>Y: finalize_and_close_cycle
        Y->>S: calculate_and_save_cycle_appraisals (composite score, tier, hike, promotion)
        S->>D: UPSERT cycle_performance_appraisals (finalized)
        S->>D: INSERT notifications (finalized appraisals), UPSERT performance_cycles (closed)
    end
    Y->>S: save_cycle(status active)
    Y->>S: _enroll_members (carry salary and promoted band from the closed cycle)
    S->>D: INSERT cycle_enrollments for every user, UPDATE users.band when promoted
    S->>D: INSERT activity_events (cycle_activated)
    C->>C: selected_cycle_id = the new cycle, re-render
""")

seq("stars", "S9. Stars: the ledger and the pages that show them",
    "Learning, Earning and Contribution come from badges and goals against the band's weightage; Extra stars come from the derived star ledger. The Guardian table, the candidate popup and the cosmonaut Dashboard share one computation.",
    """
sequenceDiagram
    autonumber
    participant V as Page (Guardian table / popup / Dashboard)
    participant C as StarAppController
    participant Y as cycles.compute_star_metrics
    participant S as DataStore
    participant D as SQLite
    Note over C,D: write side - after a badge review decision, a Guardian decision or a revoke
    C->>S: sync_star_events(cycle?)
    S->>D: SELECT badge_reviewer_assignments (approved / returned)
    S->>D: SELECT project_submissions (approved) JOIN assessment_marksheets (assessor_role reviewer)
    S->>S: desired set = 5 per badge review + 3 per reviewer-cosmonaut-badge
    S->>D: DELETE star_events not in the set, INSERT the missing rows (idempotent)
    Note over V,D: read side
    V->>C: render g_cycles / c_insights / candidate popup
    C->>Y: compute_star_metrics(cycle, candidate rows)
    Y->>S: get_kra_weightages()
    S->>D: SELECT kra_weightages (band split of the 100 stars)
    Y->>S: goal_points_by_user(cycle)
    S->>D: SELECT cosmonaut_goals grouped by person and category (accepted only)
    Y->>S: extra_stars_by_user(cycle)
    S->>D: SELECT star_events grouped by user
    Y->>Y: Learning = badges earned x 10, Earning = 0, Contribution = accepted contribution points, Extra = ledger
    Y-->>C: per person {learning, earning, contribution, extra} (target = the band percentage, bar capped at 100)
    C-->>V: gauges, percentage pills and the Extra stars card
""")

seq("comms", "S10. Extensions, announcements and notifications",
    "Supporting flows: deadline extensions, broadcast announcements with read receipts, and the notification / activity writes almost every action performs.",
    """
sequenceDiagram
    autonumber
    actor X as Cosmonaut
    actor G as Guardian
    participant C as StarAppController
    participant S as DataStore
    participant D as SQLite
    X->>C: submit_deadline_extension_request(badge_id, proposed_deadline, reason)
    S->>D: INSERT deadline_extensions (pending), notifications (Guardian), activity_events
    G->>C: submit_extension_decision(extension_id, approved / rejected, response_note)
    S->>D: UPSERT deadline_extensions (decision, response_note)
    opt approved
        S->>D: UPSERT badge_timelines (new deadline)
    end
    S->>D: INSERT notifications (cosmonaut), activity_events
    G->>C: broadcast_announcement(title, message, target_type, target_ids, badge_id)
    S->>D: INSERT announcements, announcement_recipients (one per target), notifications, activity_events
    X->>C: mark_announcement_as_read(announcement_id)
    S->>D: INSERT announcement_read_receipts (announcement, cosmonaut, read_at)
    X->>C: open the notification (link_section)
    S->>D: UPDATE notifications.is_read
""")

seq("offline", "S11. Offline (Pyodide) mode",
    "The same controller runs inside the browser against the SQLite database embedded in the offline bundle; state is kept in the browser instead of on a server.",
    """
sequenceDiagram
    autonumber
    participant B as Browser (bridge.js)
    participant W as Service worker (sw.js)
    participant P as Pyodide runtime
    participant C as StarAppController (in the browser)
    participant S as DataStore + SQLite (embedded)
    participant L as IndexedDB / localStorage
    B->>W: load index.html, css, js, starapp_bundle.js (cache-busted ?v=N)
    W-->>B: cached assets (works offline)
    B->>P: start Pyodide, unpack the 32 Python modules and the embedded database from starapp_bundle.js
    P->>C: initialize(stored_json, session_json, sqlite_b64)
    C->>S: open the embedded SQLite (or the copy restored from storage)
    B->>C: window.starAppController.handle_event(action, payload)
    C->>S: same handlers and SQL as the server
    C->>C: sync_storage()
    C->>L: setStore(session), and when the store is dirty setStore(data) and setStore(sqlite_db base64)
    C-->>B: regions are patched into the page
""")

# --------------------------------------------------------------------------------------------------------------------------------------------------
# markdown
# --------------------------------------------------------------------------------------------------------------------------------------------------


def dictionary(schema, tables):
    out = []
    logical = {}
    for (child, col, parent, pcol, note) in LOGICAL:
        logical.setdefault(child, {})[col] = f"{parent}.{pcol}"
    for t in tables:
        s = schema[t]
        out.append(f"#### `{t}`\n")
        out.append(PURPOSE.get(t, "") + "\n")
        out.append("| Column | Type | Key | Null | Default | Notes |")
        out.append("|:--|:--|:-:|:-:|:--|:--|")
        for c in s["cols"]:
            fk = next((f for f in s["fks"] if f["from"] == c["name"]), None)
            key = ", ".join(k for k in ("PK" if c["pk"] else "", "FK" if fk else "", "UK" if (c["name"] in s["unique"] and not c["pk"]) else "") if k) or ""
            note = (f"-> `{fk['table']}.{fk['to']}` ({(fk['on_delete'] or 'NO ACTION').lower()})" if fk
                    else (f"logical -> `{logical.get(t, {}).get(c['name'])}`" if c["name"] in logical.get(t, {}) else ""))
            dflt = c["dflt_value"] if c["dflt_value"] is not None else ""
            out.append(f"| `{c['name']}` | {c['type'] or 'TEXT'} | {key} | {'no' if c['notnull'] or c['pk'] else 'yes'} | {str(dflt).replace('|', '/')} | {note} |")
        if s["checks"]:
            out.append("")
            out.append("Constraints: " + "; ".join(f"`CHECK ({x})`" for x in s["checks"]))
        out.append("")
    return "\n".join(out)


def build_er_md(schema, views, diagrams):
    n_fk = sum(len(s["fks"]) for s in schema.values())
    lines = [
        "# StarApp - ER diagram",
        "",
        f"> Generated by `python scripts/gen_diagrams.py` from the live database schema (`PRAGMA table_info / foreign_key_list / index_list`): "
        f"**{len(schema)} tables + {len(views)} view ({', '.join(views)})**, **{n_fk} declared foreign keys**, {len(LOGICAL)} logical references. Do not edit by hand - regenerate.",
        "",
        "## How to read the diagrams",
        "",
        "| Notation | Meaning |",
        "|:--|:--|",
        "| solid line | a **declared FOREIGN KEY** (enforced with `PRAGMA foreign_keys = ON`); the label is the FK column |",
        "| dotted line | a **logical reference**: an id column the application treats as a reference but the database does not enforce (mainly `cycle_id`) |",
        "| `\\|\\|` / `\\|o` at the parent | exactly one / zero-or-one parent (an optional FK is `\\|o`) |",
        "| `o{` at the child | zero or many children; `o\\|` = at most one child (the FK is the whole primary key) |",
        "| `PK` / `FK` / `UK` | primary key / foreign key / unique column |",
        "| `\"table.column\"` after an attribute | the target of that FK, or `logical ref:` the target of an unenforced reference |",
        "",
        "Delete rules: `ON DELETE CASCADE` on the child tables of `users`, `badges`, `performance_cycles`, `cosmonaut_goals`, `announcements`, `permissions` and `system_roles`; every other FK is `NO ACTION` "
        "(history is never cascaded away - see the data dictionary). Cycle-scoped data is separated by `cycle_id`, shown in diagram 9.",
        "",
        "## 0. Whole schema (declared foreign keys only)",
        "",
        "```mermaid", diagrams["overview"], "```",
        "",
    ]
    for key, title, tables in DOMAINS:
        lines += [f"## {title}", "", "Tables: " + ", ".join(f"`{t}`" for t in tables), "", "```mermaid", diagrams[key], "```", ""]
    lines += ["## 8. Cycle scope: which data belongs to a performance cycle", "",
              "Every learning and goal record carries a `cycle_id` (logical reference, not a FOREIGN KEY) so each cycle's data stays isolated; "
              "`cycle_enrollments` and `cycle_performance_appraisals` are the two tables with a real FK to the cycle.", "", "```mermaid", diagrams["cyclescope"], "```", ""]
    lines += ["## Data dictionary", ""]
    for key, title, tables in DOMAINS:
        if key == "goals":
            tables = [t for t in tables if t != "kra_weightages"]
        lines += [f"### {title}", "", dictionary(schema, [t for t in tables if t in schema])]
    lines += ["## Logical references (not enforced by the database)", "", "| Child | Column | Parent | Meaning |", "|:--|:--|:--|:--|"]
    for child, col, parent, pcol, note in LOGICAL:
        lines.append(f"| `{child}` | `{col}` | `{parent}.{pcol}` | {note} |")
    lines += ["", "JSON-array references (not drawn): `badges.assigned_cosmonaut_ids_json` and `reviewer_project_prompts.cosmonaut_ids_json` hold lists of `users.id`; "
                  "`band_mappings.data_json` holds the badge, reviewers, cosmonauts and `completed_cosmonauts`.", ""]
    return "\n".join(lines)


def build_seq_md():
    lines = ["# StarApp - sequence diagrams", "",
             "> Generated by `python scripts/gen_diagrams.py`. The flows are written from the controller and storage code, and the SQL write set of each action was verified by tracing the "
             "statements it executes on a throw-away copy of the database (a table is listed only if the action really writes to it). "
             "Participants: **Browser** (`js/bridge.js`), **FastAPI** (`backend/app/main.py`), **StarAppController** (`starapp/app.py`), **DataStore** (`starapp/storage.py`), **SQLite** (`data/starapp.db`).",
             "",
             "Notes: `UPSERT` = `INSERT ... ON CONFLICT DO UPDATE` (never `INSERT OR REPLACE` on tables with cascade children). Render passes also run a harmless self-healing "
             "`UPDATE cosmonaut_goals SET manager_id = ...` that changes no row unless a reporting manager changed.", ""]
    lines += ["## Index", ""] + [f"{i + 1}. [{s['title']}](#{re.sub(r'[^a-z0-9 -]', '', s['title'].lower()).replace(' ', '-')})" for i, s in enumerate(SEQ)] + [""]
    for s in SEQ:
        lines += [f"## {s['title']}", "", s["intro"], "", "```mermaid", s["mermaid"], "```", ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------------------------------------------------------------
# rendering (headless Chrome + mermaid) and the offline page
# --------------------------------------------------------------------------------------------------------------------------------------------------
THEME = {"theme": "base", "themeVariables": {
    "fontFamily": "Segoe UI, Roboto, Arial, sans-serif", "fontSize": "15px", "primaryColor": "#eaf2fc", "primaryBorderColor": "#17345c", "primaryTextColor": "#071629",
    "lineColor": "#2a5ca8", "secondaryColor": "#f6faff", "tertiaryColor": "#ffffff", "noteBkgColor": "#fff7d6", "noteBorderColor": "#d9b300", "noteTextColor": "#071629",
    "actorBkg": "#dbeafe", "actorBorder": "#17345c", "actorTextColor": "#071629", "actorLineColor": "#9db7d5", "signalColor": "#17345c", "signalTextColor": "#071629",
    "labelBoxBkgColor": "#dbeafe", "labelBoxBorderColor": "#2a5ca8", "labelTextColor": "#071629", "loopTextColor": "#071629", "activationBkgColor": "#dbeafe",
    "sequenceNumberColor": "#ffffff", "attributeBackgroundColorOdd": "#ffffff", "attributeBackgroundColorEven": "#f1f7ff"}}


def find_chrome():
    for p in (os.environ.get("CHROME_PATH"), r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              "/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"):
        if p and os.path.exists(p):
            return p
    return None


def get_mermaid(path):
    if path and os.path.exists(path):
        return path
    dest = os.path.join(tempfile.gettempdir(), "mermaid-11.4.1.min.js")
    if not os.path.exists(dest):
        urllib.request.urlretrieve("https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.min.js", dest)
    return dest


def render_all(items, mermaid_js):
    """items: [(key, mermaid_text)] -> {key: svg}. Uses headless Chrome over the DevTools websocket (scripts/_miniws.py)."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    from _miniws import connect
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("Chrome not found (set CHROME_PATH)")
    tmp = tempfile.mkdtemp(prefix="starapp_diag_")
    page = os.path.join(tmp, "render.html")
    open(page, "w", encoding="utf-8").write("<!doctype html><html><body><div id='out'></div></body></html>")
    port = 9477
    proc = subprocess.Popen([chrome, "--headless=new", "--disable-gpu", "--allow-file-access-from-files", f"--remote-debugging-port={port}", "--user-data-dir=" + os.path.join(tmp, "p"),
                             "file:///" + page.replace("\\", "/")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ws_url = None
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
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
                if msg.get("id") == seq[0]:
                    return msg.get("result", {})

        call("Runtime.enable")
        src = open(mermaid_js, encoding="utf-8").read()
        call("Runtime.evaluate", expression=src)
        call("Runtime.evaluate", expression="mermaid.initialize(%s)" % json.dumps({"startOnLoad": False, "securityLevel": "loose", "maxTextSize": 900000, "maxEdges": 3000,
                                                                                 "er": {"useMaxWidth": False, "layoutDirection": "TB", "entityPadding": 14, "fontSize": 14},
                                                                                 "sequence": {"useMaxWidth": False, "mirrorActors": False, "actorMargin": 60, "messageMargin": 34, "wrap": False, "width": 190},
                                                                                 **THEME}))
        out = {}
        for key, text in items:
            expr = "(async()=>{try{const r=await mermaid.render('d_%s',%s);return JSON.stringify({ok:true,svg:r.svg})}catch(e){return JSON.stringify({ok:false,err:String(e&&e.message||e)})}})()" % (
                re.sub(r"\W", "_", key), json.dumps(text))
            r = call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
            val = json.loads(r.get("result", {}).get("value", "{}") or "{}")
            if not val.get("ok"):
                raise RuntimeError(f"mermaid failed for {key}: {val.get('err')}")
            out[key] = val["svg"]
        return out
    finally:
        proc.kill()


def build_html(er_items, seq_items, svgs):
    def card(key, title, intro, extra=""):
        svg = svgs.get(key, "")
        return (f'<section class="card" id="{key}"><div class="card-head"><h3>{html.escape(title)}</h3>'
                f'<div class="tools"><button onclick="zoom(\'{key}\',-0.15)">&minus;</button><button onclick="zoom(\'{key}\',0)">Fit</button><button onclick="zoom(\'{key}\',0.15)">+</button>'
                f'<a href="svg/{key}.svg" download>SVG</a></div></div>{f"<p>{html.escape(intro)}</p>" if intro else ""}{extra}'
                f'<div class="viewport" id="vp_{key}"><div class="canvas" id="cv_{key}">{svg}</div></div></section>')
    nav = ['<a href="#er">ER diagram</a>'] + [f'<a href="#{k}">{html.escape(t.split(". ", 1)[-1][:28])}</a>' for k, t, _ in er_items[:1]]
    er_cards = "".join(card(k, t, i) for k, t, i in er_items)
    seq_cards = "".join(card(k, t, i) for k, t, i in seq_items)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>StarApp 2.0 - ER and sequence diagrams</title>
<style>
:root {{ --navy:#17345c; --ink:#071629; --line:#9db7d5; --bg:#eaf3ff; }}
* {{ box-sizing:border-box }} body {{ margin:0; font-family:'Segoe UI',Roboto,Arial,sans-serif; color:var(--ink); background:linear-gradient(160deg,#dbeafe,#eef5ff 55%,#e0ecff); }}
header {{ padding:26px 32px 10px; }} h1 {{ margin:0; font-size:2rem; }} header p {{ margin:6px 0 0; max-width:980px; line-height:1.5; }}
nav {{ position:sticky; top:0; z-index:5; display:flex; gap:8px; flex-wrap:wrap; padding:10px 32px; background:rgba(246,250,255,.92); border-bottom:1px solid var(--line); backdrop-filter:blur(8px); }}
nav a {{ padding:5px 12px; border-radius:999px; background:#fff; border:1px solid var(--line); color:var(--navy); text-decoration:none; font-weight:700; font-size:.9rem; }}
nav a:hover {{ background:var(--navy); color:#fff; }}
main {{ padding:8px 32px 48px; }} h2 {{ margin:30px 0 4px; font-size:1.5rem; border-bottom:2px solid rgba(23,52,92,.25); padding-bottom:6px; }}
.legend {{ display:flex; gap:22px; flex-wrap:wrap; margin:10px 0 0; font-size:.95rem; }} .legend span {{ display:inline-flex; align-items:center; gap:8px; }}
.legend i {{ display:inline-block; width:38px; border-top:3px solid var(--navy); }} .legend i.dot {{ border-top-style:dotted; }}
.card {{ margin:18px 0; background:rgba(246,250,255,.94); border:1.5px solid rgba(157,183,213,.7); border-radius:18px; padding:16px 18px 18px; box-shadow:0 10px 26px -12px rgba(7,22,41,.22); }}
.card-head {{ display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; }} .card h3 {{ margin:0; font-size:1.2rem; }} .card p {{ margin:6px 0 10px; line-height:1.5; }}
.tools {{ display:flex; gap:6px; }} .tools button, .tools a {{ min-width:36px; height:32px; padding:0 12px; border-radius:10px; border:1.5px solid var(--line); background:#fff; color:var(--navy); font-weight:800; cursor:pointer; text-decoration:none; display:inline-flex; align-items:center; justify-content:center; }}
.tools button:hover, .tools a:hover {{ background:var(--navy); color:#fff; }}
.viewport {{ overflow:auto; max-height:80vh; border-radius:12px; background:#fff; border:1px solid rgba(157,183,213,.6); padding:10px; }}
.canvas {{ width:max-content; }} .canvas svg {{ max-width:none !important; height:auto; }}
</style></head><body>
<header><h1>StarApp 2.0 &mdash; ER and sequence diagrams</h1>
<p>Generated from the live database schema and the application code. Solid lines are declared foreign keys; dotted lines are logical references the application relies on (mainly <code>cycle_id</code>). Use the buttons on each diagram to zoom; every diagram can be downloaded as SVG.</p>
<div class="legend"><span><i></i> declared FOREIGN KEY</span><span><i class="dot"></i> logical reference (no FK)</span><span>PK / FK / UK on every attribute</span></div></header>
<nav><a href="#er">ER diagrams</a><a href="#seq">Sequence diagrams</a>{"".join(f'<a href="#{k}">{html.escape(t.split(". ", 1)[-1][:30])}</a>' for k, t, _ in er_items)}{"".join(f'<a href="#{k}">{html.escape(t.split(". ", 1)[0])}</a>' for k, t, _ in seq_items)}</nav>
<main><h2 id="er">ER diagrams</h2>{er_cards}<h2 id="seq">Sequence diagrams</h2>{seq_cards}</main>
<script>
const Z = {{}};
function fit(k) {{ const vp = document.getElementById('vp_' + k), cv = document.getElementById('cv_' + k), s = cv.querySelector('svg'); if (!s) return;
  cv.style.zoom = 1; const w = s.getBoundingClientRect().width; Z[k] = Math.min(1, Math.max(0.2, (vp.clientWidth - 24) / w)); cv.style.zoom = Z[k]; }}
function zoom(k, d) {{ if (d === 0) {{ Z[k] = 1; fit(k); return; }} Z[k] = Math.min(2.5, Math.max(0.15, (Z[k] || 1) + d)); document.getElementById('cv_' + k).style.zoom = Z[k]; }}
window.addEventListener('load', () => document.querySelectorAll('.canvas').forEach(c => fit(c.id.slice(3))));
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "starapp.db"))
    ap.add_argument("--mermaid", default=os.environ.get("MERMAID_JS", ""))
    args = ap.parse_args()
    os.makedirs(os.path.join(OUT, "svg"), exist_ok=True)
    schema, views = load_schema(args.db)
    missing = [t for _, _, ts in DOMAINS for t in ts if t not in schema]
    assert not missing, f"domain lists a table that does not exist: {missing}"
    uncovered = sorted(set(schema) - {t for _, _, ts in DOMAINS for t in ts})
    assert not uncovered, f"tables not in any domain: {uncovered}"
    for child, col, parent, pcol, _ in LOGICAL:                  # every curated logical reference must name real columns
        assert child in schema and parent in schema, (child, parent)
        assert any(c["name"] == col for c in schema[child]["cols"]), (child, col)
        assert any(c["name"] == pcol for c in schema[parent]["cols"]), (parent, pcol)
        assert not any(f["from"] == col for f in schema[child]["fks"]), f"{child}.{col} is a declared FK, not a logical reference"
    diagrams = {"overview": overview_er(schema), "cyclescope": cycle_scope_er(schema)}
    for key, _t, tables in DOMAINS:
        diagrams[key] = domain_er(tables, schema)
    open(os.path.join(OUT, "ER_DIAGRAM.md"), "w", encoding="utf-8", newline="\n").write(build_er_md(schema, views, diagrams))
    open(os.path.join(OUT, "SEQUENCE_DIAGRAMS.md"), "w", encoding="utf-8", newline="\n").write(build_seq_md())
    print(f"wrote ER_DIAGRAM.md ({len(schema)} tables) and SEQUENCE_DIAGRAMS.md ({len(SEQ)} diagrams)")
    er_items = [("overview", "0. Whole schema (declared foreign keys)", "All 43 tables, coloured by domain (1 people, 2 catalogue, 3 mapping, 4 assessment, 5 cycles, 6 goals, 7 communication); an arrow runs from the parent table to the child table for every declared foreign key. Bold borders: users, badges, performance_cycles.")]
    er_items += [(k, t, "Tables: " + ", ".join(ts)) for k, t, ts in DOMAINS]
    er_items += [("cyclescope", "8. Cycle scope", "Which tables carry a cycle_id (logical reference) and which have a real FK to performance_cycles.")]
    seq_items = [(s["key"], s["title"], s["intro"]) for s in SEQ]
    try:
        svgs = render_all([(k, diagrams[k]) for k, _, _ in er_items] + [(s["key"], s["mermaid"]) for s in SEQ], get_mermaid(args.mermaid))
    except Exception as e:                                       # noqa: BLE001
        print("WARNING: diagrams not rendered to SVG / HTML:", e)
        return 0
    for k, svg in svgs.items():
        open(os.path.join(OUT, "svg", f"{k}.svg"), "w", encoding="utf-8").write(svg)
    open(os.path.join(OUT, "starapp_diagrams.html"), "w", encoding="utf-8").write(build_html(er_items, seq_items, svgs))
    print(f"rendered {len(svgs)} diagrams -> docs/diagrams/svg and starapp_diagrams.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
