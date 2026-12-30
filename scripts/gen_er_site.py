"""Generate the data of the interactive StarApp ER diagram website straight from the LIVE SQLite schema.

    python scripts/gen_er_site.py             # writes "ER diagram/js/schema-data.js"
    python scripts/gen_er_site.py --check     # exit 1 if the file on disk no longer matches the database (tables, columns, relations)
    python scripts/gen_er_site.py --db other.db

What is read (never written - the database is copied to a temp folder first):
  * every table with its columns (type, NOT NULL, default, primary key), unique constraints, indexes, row count and CREATE statement;
  * every declared FOREIGN KEY (with ON DELETE / ON UPDATE);
  * "logical" links: an id column that points at another table but has NO FOREIGN KEY constraint. They come from LOGICAL_LINKS (curated)
    and from the id-by-convention map INFERRED_COLUMNS, and each one is CHECKED AGAINST THE DATA: a link with an orphan value is dropped.
The website (``ER diagram/index.html``) needs no server: open it from disk. After any schema change run this script again.
"""
import argparse
import datetime
import json
import os
import shutil
import sqlite3
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DB_PATH = os.path.join(ROOT, "data", "starapp.db")
OUT_FILE = os.path.join(ROOT, "ER diagram", "js", "schema-data.js")

# ------------------------------------------------------------------------------------------------ domains (colour + layout)
# grid = (row, column) of the panel on the canvas; columns = the card columns inside the panel, left to right, top to bottom.
DOMAINS = [
    dict(key="cycles", name="Cycles & Appraisal", color="#775DD0", grid=(0, 0),
         desc="6-month performance cycles, who is enrolled, ratings, results, appraisals and band moves.",
         columns=[["performance_cycles", "kra_weightages", "cycle_weightages", "extra_points", "band_moves"],
                  ["cycle_enrollments", "cycle_ratings"],
                  ["cycle_results", "cycle_performance_appraisals"]]),
    dict(key="goals", name="Goals & Stars", color="#00B374", grid=(0, 1),
         desc="Learning / Earning / Contribution goals of a cosmonaut, their audit trail, the contribution catalog and the stars ledger.",
         columns=[["cosmonaut_goals", "cosmonaut_goal_events"], ["contribution_catalog", "star_events"]]),
    dict(key="earning", name="Earning Indexes", color="#FEB019", grid=(0, 2),
         desc="Revenue Index (RI), Quality Index (QI) and Time Utilization Index (PI): targets, values, submissions, timesheets and ratings.",
         columns=[["bu_head_map", "ri_targets", "ri_values"], ["qi_months", "qi_tasks", "qi_task_files", "qi_submissions", "timesheet_entries"], ["pi_month_ratings", "pi_ratings"]]),
    dict(key="curriculum", name="Curriculum & Badge Review", color="#FF4560", grid=(1, 0),
         desc="Badges, their taxonomy (power / capability / skill), prerequisites, learning material and the badge approval workflow.",
         columns=[["custom_capabilities", "custom_skills"],
                  ["badge_powers", "badge_capabilities", "badge_skills"],
                  ["badges", "badge_prerequisites", "learning_materials"],
                  ["badge_reviewer_assignments", "badge_review_events"]]),
    dict(key="identity", name="Identity & Access", color="#008FFB", grid=(1, 1),
         desc="People, roles and permissions, bands and tracks, reporting lines, sessions and reviewer qualifications.",
         columns=[["permissions", "role_permissions", "system_roles"],
                  ["user_role_assignments", "user_sessions", "cosmonaut_profiles"],
                  ["users", "employee_reporting", "user_band_memberships"],
                  ["bands", "learning_tracks", "badge_reviewer_qualifications"]]),
    dict(key="comms", name="Notifications & Audit", color="#546E7A", grid=(1, 2),
         desc="Announcements and read receipts, per-user notifications, the activity feed and the schema version log.",
         columns=[["notifications", "activity_events", "schema_version"],
                  ["announcements", "announcement_recipients", "announcement_read_receipts"]]),
    dict(key="delivery", name="Mapping & Delivery", color="#F86624", grid=(2, 0),
         desc="Pairing cosmonauts and reviewers with a badge, the schedule, project briefs, submissions, marksheets and deadline extensions.",
         columns=[["band_mappings", "mapping_requests"],
                  ["reviewer_project_prompts", "badge_timelines"],
                  ["project_submissions", "assessment_marksheets"],
                  ["deadline_extensions"]]),
]

# One line per table: what it stores.
TABLE_INFO = {
    "users": "Every person: cosmonauts, reviewers, guardians, BU heads. Band, track, primary role and reporting manager.",
    "bands": "Band taxonomy (B1-B6 and CEO) with its title.",
    "learning_tracks": "Learning tracks (for example SD, AIE, SE, EXEC).",
    "user_band_memberships": "Which band and track a user belongs to.",
    "employee_reporting": "Manager to employee reporting lines.",
    "cosmonaut_profiles": "Extra cosmonaut details: batch, assigned guardian, skills and certifications.",
    "badge_reviewer_qualifications": "The band range a user may review badges for.",
    "user_sessions": "REST login sessions (cookie, expiry, last activity).",
    "user_role_assignments": "Which system roles a user holds.",
    "system_roles": "Roles: guardian, badge reviewer, project reviewer, cosmonaut, BU head.",
    "role_permissions": "Which permissions each role gets (RBAC matrix).",
    "permissions": "Coarse permissions used by the REST API.",
    "performance_cycles": "6-month performance cycles with status, rating window, hike policy and the cycle they were cloned from.",
    "cycle_enrollments": "Who is in which cycle, with which role, band, salary and reporting manager.",
    "cycle_performance_appraisals": "The persisted appraisal of a cosmonaut for a cycle: scores, tier, hike, promotion.",
    "kra_weightages": "Learning / Earning / Contribution weightage per band (in force).",
    "cycle_weightages": "The weightages an ended cycle keeps.",
    "extra_points": "Points for a badge review / project review: in force (cycle_id empty) or kept by an ended cycle.",
    "cycle_ratings": "Self and manager ratings of a user in a cycle.",
    "cycle_results": "The result of a user in a cycle (scores and outcome).",
    "band_moves": "Promotions and band moves of a user, with the cycle they happened in.",
    "cosmonaut_goals": "Goals set on the Set Goals page: category, status, points, manager, cycle and catalog entry.",
    "cosmonaut_goal_events": "Append-only audit trail of every goal step (created, approved, completed, returned...).",
    "contribution_catalog": "The predefined contribution goals a cosmonaut can pick from (managed by the Guardian).",
    "star_events": "Stars ledger: each star earned, with its source (badge review, goal) and cycle.",
    "bu_head_map": "Which cosmonaut is mapped to which BU head (owner of the Revenue Index).",
    "ri_targets": "Revenue Index target of a cosmonaut in a cycle.",
    "ri_values": "Revenue Index value per month (Earning / Salary) of a cosmonaut.",
    "qi_months": "The reporting manager's monthly Quality Index rating (1-10).",
    "qi_tasks": "Quality Index tasks of a month: category, description, status and the manager's note.",
    "qi_task_files": "Documents sent as proof of a Quality Index task.",
    "qi_submissions": "Old Quality Index entries: two per month with note, document, send time and the manager's rating.",
    "timesheet_entries": "Time Utilization Index timesheet rows: date, work type, minutes and note.",
    "pi_ratings": "Legacy single Time Utilization Index rating per cycle (replaced by monthly ratings).",
    "pi_month_ratings": "Time Utilization Index monthly rating (1-10) given by the reporting manager.",
    "badges": "The milestone badge: band, power / capability / skill, outcomes, topics, prompt JSON, workflow status.",
    "badge_powers": "Power tag of a badge.",
    "badge_capabilities": "Capability tag of a badge.",
    "badge_skills": "Skill tag of a badge.",
    "custom_capabilities": "Capabilities added by the Guardian on top of the built-in list.",
    "custom_skills": "Skills added by the Guardian under a capability.",
    "badge_prerequisites": "Badges that must be earned before another badge (roadmap locking).",
    "learning_materials": "PDFs and links attached to a badge.",
    "badge_reviewer_assignments": "A badge sent to a reviewer for approval, with status and due time.",
    "badge_review_events": "Audit trail of badge approvals and returns.",
    "band_mappings": "The Guardian's pairing of cosmonauts and reviewers with a badge, per band.",
    "mapping_requests": "Invitations to reviewers to take a mapping (pending / accepted / rejected).",
    "badge_timelines": "Per cosmonaut and badge schedule: dates, status and attempts.",
    "reviewer_project_prompts": "The project brief a reviewer sends for a badge.",
    "project_submissions": "A cosmonaut's attempt on a badge project: files, links, status and attempt number.",
    "assessment_marksheets": "Graded attempts: 5 criteria, total, percentage, assessor role and decision.",
    "deadline_extensions": "Requests to extend a badge deadline and the decision.",
    "notifications": "Per-user notifications with read state and link.",
    "activity_events": "Audit and activity feed: event type, actor, cosmonaut, badge, summary, cycle.",
    "announcements": "Broadcast announcements written by a Guardian.",
    "announcement_recipients": "Who an announcement was sent to.",
    "announcement_read_receipts": "Who has read an announcement.",
    "schema_version": "Applied database schema versions.",
}

# ------------------------------------------------------------------------------------------------ logical links (no FOREIGN KEY constraint)
# (child_table, child_col, parent_table, parent_col). Curated, then verified against the data (an orphan value drops the link).
LOGICAL_LINKS = [
    ("users", "reporting_manager_id", "users", "id"),
    ("users", "band", "bands", "code"),
    ("users", "track_code", "learning_tracks", "code"),
    ("badges", "published_by", "users", "id"),
    ("badges", "cycle_id", "performance_cycles", "id"),
    ("band_mappings", "badge_id", "badges", "id"),
    ("mapping_requests", "band", "bands", "code"),
    ("badge_timelines", "reviewer_id", "users", "id"),
    ("reviewer_project_prompts", "badge_id", "badges", "id"),
    ("cosmonaut_goals", "manager_id", "users", "id"),
    ("cosmonaut_goals", "catalog_id", "contribution_catalog", "id"),
    ("cosmonaut_goals", "cycle_id", "performance_cycles", "id"),
    ("cosmonaut_goal_events", "cosmonaut_id", "users", "id"),
    ("star_events", "source_id", "badge_reviewer_assignments", "id"),
    ("star_events", "badge_id", "badges", "id"),
    ("star_events", "cosmonaut_id", "users", "id"),
    ("kra_weightages", "band", "bands", "code"), ("cycle_weightages", "cycle_id", "performance_cycles", "id"),
    ("cycle_ratings", "cycle_id", "performance_cycles", "id"),
    ("cycle_results", "cycle_id", "performance_cycles", "id"),
    ("band_moves", "cycle_id", "performance_cycles", "id"),
    ("cycle_enrollments", "reporting_manager_id", "users", "id"),
    ("cycle_enrollments", "band_code", "bands", "code"),
    ("cycle_performance_appraisals", "band_code", "bands", "code"),
    ("cycle_performance_appraisals", "finalized_by", "users", "id"),
    ("performance_cycles", "cloned_from_cycle_id", "performance_cycles", "id"),
    ("notifications", "related_badge_id", "badges", "id"),
    ("activity_events", "badge_id", "badges", "id"),
    ("activity_events", "cosmonaut_id", "users", "id"),
    ("announcements", "badge_id", "badges", "id"),
    ("ri_targets", "cycle_id", "performance_cycles", "id"),
    ("ri_values", "cycle_id", "performance_cycles", "id"),
    ("qi_submissions", "cycle_id", "performance_cycles", "id"),
    ("qi_submissions", "rated_by", "users", "id"),
    ("qi_months", "cycle_id", "performance_cycles", "id"),
    ("qi_months", "rated_by", "users", "id"),
    ("qi_tasks", "cycle_id", "performance_cycles", "id"),
    ("pi_month_ratings", "cycle_id", "performance_cycles", "id"),
    ("pi_month_ratings", "rated_by", "users", "id"),
    ("pi_ratings", "cycle_id", "performance_cycles", "id"),
    ("timesheet_entries", "cycle_id", "performance_cycles", "id"),
]

# id-by-convention: a column with one of these names and NO foreign key is a candidate link, kept only when the data proves it.
INFERRED_COLUMNS = {
    **{c: ("users", "id") for c in (
        "cosmonaut_id", "reviewer_id", "manager_id", "reporting_manager_id", "actor_id", "author_id", "created_by", "published_by",
        "finalized_by", "user_id", "employee_id", "assigned_reviewer_id", "creator_id", "bu_head_id", "recipient_id", "assigned_guardian_id", "rated_by")},
    **{c: ("performance_cycles", "id") for c in ("cycle_id", "cloned_from_cycle_id")},
    **{c: ("badges", "id") for c in ("badge_id", "related_badge_id", "prerequisite_badge_id")},
    **{c: ("bands", "code") for c in ("band", "band_code", "target_band", "min_band", "max_band", "from_band", "to_band")},
    "track_code": ("learning_tracks", "code"),
    "goal_id": ("cosmonaut_goals", "id"),
    "catalog_id": ("contribution_catalog", "id"),
    "submission_id": ("project_submissions", "id"),
    "announcement_id": ("announcements", "id"),
    "role_id": ("system_roles", "id"),
    "permission_id": ("permissions", "id"),
}


def q(name):
    return '"' + str(name).replace('"', '""') + '"'


def _orphans(con, child, ccol, parent, pcol):
    """(rows with a value in child.ccol, how many of them have no parent row). Empty strings count as 'no value'."""
    non_null = con.execute(f"SELECT COUNT(*) FROM {q(child)} WHERE {q(ccol)} IS NOT NULL AND {q(ccol)} <> ''").fetchone()[0]
    orphans = con.execute(
        f"SELECT COUNT(*) FROM {q(child)} c WHERE c.{q(ccol)} IS NOT NULL AND c.{q(ccol)} <> '' "
        f"AND NOT EXISTS (SELECT 1 FROM {q(parent)} p WHERE p.{q(pcol)} = c.{q(ccol)})").fetchone()[0]
    return non_null, orphans


def build_schema(db_path=DB_PATH):
    """The whole diagram description as a plain dict (also what the website embeds)."""
    tmp_dir = tempfile.mkdtemp(prefix="er_site_")
    tmp = os.path.join(tmp_dir, "schema.db")
    shutil.copyfile(db_path, tmp)
    con = sqlite3.connect(tmp)
    try:
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        views = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='view' ORDER BY name")]
        domain_of = {}
        for d in DOMAINS:
            for col in d["columns"]:
                for t in col:
                    domain_of[t] = d["key"]
        tables, warnings = {}, []
        for name in names:
            sql = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name = ?", (name,)).fetchone()[0] or ""
            cols = [dict(name=r[1], type=((r[2] or "").split("(")[0].upper() or "ANY"), notnull=bool(r[3]), default=r[4], pk=r[5])
                    for r in con.execute(f"PRAGMA table_info({q(name)})")]
            uniques, indexes = [], []
            for idx in con.execute(f"PRAGMA index_list({q(name)})"):
                icols = [r[2] for r in con.execute(f"PRAGMA index_info({q(idx[1])})")]
                entry = dict(name=idx[1], unique=bool(idx[2]), origin=idx[3], columns=icols)
                if idx[3] in ("u", "pk"):
                    uniques.append(icols)
                if idx[3] == "c":
                    indexes.append(entry)
            tables[name] = dict(
                name=name, domain=domain_of.get(name, "other"), desc=TABLE_INFO.get(name, ""),
                rows=con.execute(f"SELECT COUNT(*) FROM {q(name)}").fetchone()[0],
                columns=cols, uniques=uniques, indexes=indexes, sql=sql)
            if name not in domain_of:
                warnings.append(f"table '{name}' is not placed in a domain (it is shown in 'Other')")
            if name not in TABLE_INFO:
                warnings.append(f"table '{name}' has no description in TABLE_INFO")

        relations, declared = [], set()
        for name, t in tables.items():
            fks = {}
            for r in con.execute(f"PRAGMA foreign_key_list({q(name)})"):
                fks.setdefault(r[0], []).append(r)
            for fk_rows in fks.values():
                parent = fk_rows[0][2]
                pairs = []
                for r in sorted(fk_rows, key=lambda x: x[1]):
                    pcol = r[4]
                    if pcol is None:       # references the parent's primary key implicitly
                        pcol = next((c["name"] for c in tables[parent]["columns"] if c["pk"]), "id")
                    pairs.append((r[3], pcol))
                ccol, pcol = pairs[0]
                non_null, orphans = _orphans(con, name, ccol, parent, pcol)
                relations.append(dict(kind="fk", child=name, childCol=ccol, parent=parent, parentCol=pcol,
                                      cols=[dict(child=a, parent=b) for a, b in pairs],
                                      onDelete=(fk_rows[0][6] or "NO ACTION").upper(), onUpdate=(fk_rows[0][5] or "NO ACTION").upper(),
                                      nonNull=non_null, orphans=orphans))
                for a, _b in pairs:
                    declared.add((name, a))

        seen_logical = set()
        candidates = [(c, True) for c in LOGICAL_LINKS]
        for name, t in tables.items():
            for c in t["columns"]:
                tgt = INFERRED_COLUMNS.get(c["name"])
                if tgt and (name, c["name"], tgt[0], tgt[1]) not in LOGICAL_LINKS:
                    if not (name == tgt[0] and c["name"] == tgt[1]):
                        candidates.append(((name, c["name"], tgt[0], tgt[1]), False))
        dropped = []
        for (child, ccol, parent, pcol), curated in candidates:
            key = (child, ccol)
            if key in declared or key in seen_logical or child not in tables or parent not in tables:
                continue
            if ccol not in [c["name"] for c in tables[child]["columns"]] or pcol not in [c["name"] for c in tables[parent]["columns"]]:
                continue
            non_null, orphans = _orphans(con, child, ccol, parent, pcol)
            if orphans or (not curated and non_null == 0):
                if orphans:
                    dropped.append(f"{child}.{ccol} -> {parent}.{pcol} ({orphans} orphan value(s) of {non_null}) - not drawn")
                continue
            seen_logical.add(key)
            relations.append(dict(kind="logical", child=child, childCol=ccol, parent=parent, parentCol=pcol,
                                  cols=[dict(child=ccol, parent=pcol)], onDelete="", onUpdate="", nonNull=non_null, orphans=0))

        # cardinality of every relation: 1:1 when the child column is unique on its own, else many-to-one; optional when NULL is allowed
        for i, r in enumerate(relations):
            child = tables[r["child"]]
            ccols = [c["child"] for c in r["cols"]]
            col_meta = {c["name"]: c for c in child["columns"]}
            only_pk = [c["name"] for c in child["columns"] if c["pk"]] == ccols
            r["oneToOne"] = bool(only_pk or any(u == ccols for u in child["uniques"]))
            r["optional"] = not all(col_meta[c]["notnull"] or col_meta[c]["pk"] for c in ccols)
            r["id"] = f"r{i}"

        # per-table marks used by the website (primary key / foreign key / logical link columns)
        for t in tables.values():
            t["junction"] = len([c for c in t["columns"] if c["pk"]]) >= 2 and all(
                any(r["child"] == t["name"] and any(x["child"] == c["name"] for x in r["cols"]) for r in relations) for c in t["columns"] if c["pk"])

        domains = [dict(key=d["key"], name=d["name"], color=d["color"], desc=d["desc"], grid=list(d["grid"]), columns=[[t for t in col if t in tables] for col in d["columns"]])
                   for d in DOMAINS]
        if any(t["domain"] == "other" for t in tables.values()):
            domains.append(dict(key="other", name="Other", color="#8D5B4C", desc="Tables not placed in a domain yet.", grid=[3, 0],
                                columns=[[t["name"] for t in tables.values() if t["domain"] == "other"]]))
        return dict(
            database="data/starapp.db",
            generatedAt=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            counts=dict(tables=len(tables), views=len(views), columns=sum(len(t["columns"]) for t in tables.values()),
                        foreignKeys=len([r for r in relations if r["kind"] == "fk"]), logical=len([r for r in relations if r["kind"] == "logical"]),
                        rows=sum(t["rows"] for t in tables.values()), domains=len(domains)),
            views=views, domains=domains, tables=[tables[n] for n in names], relations=relations,
            notes=dict(warnings=warnings, dropped=dropped),
        )
    finally:
        con.close()
        shutil.rmtree(tmp_dir, ignore_errors=True)


def signature(schema):
    """What 'the diagram matches the database' means: table names, column names + types, and the relations. Row counts and dates do not count."""
    return dict(
        tables={t["name"]: [(c["name"], c["type"], c["pk"]) for c in t["columns"]] for t in schema["tables"]},
        relations=sorted((r["kind"], r["child"], r["childCol"], r["parent"], r["parentCol"]) for r in schema["relations"]))


def render_js(schema):
    return ("/* GENERATED by scripts/gen_er_site.py from the live SQLite schema - do not edit by hand; run the script again after a schema change. */\n"
            "window.ER_SCHEMA = " + json.dumps(schema, ensure_ascii=False, indent=1) + ";\n")


def read_existing(path=OUT_FILE):
    if not os.path.exists(path):
        return None
    text = open(path, encoding="utf-8").read()
    start = text.index("window.ER_SCHEMA = ") + len("window.ER_SCHEMA = ")
    return json.loads(text[start:text.rindex(";")])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=DB_PATH)
    ap.add_argument("--out", default=OUT_FILE)
    ap.add_argument("--check", action="store_true", help="do not write; exit 1 if the file on disk is out of date")
    args = ap.parse_args(argv)
    schema = build_schema(args.db)
    if args.check:
        old = read_existing(args.out)
        if old is None or signature(old) != signature(schema):
            print("ER diagram data is OUT OF DATE: run  python scripts/gen_er_site.py")
            return 1
        print("ER diagram data matches the database.")
        return 0
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_js(schema))
    c = schema["counts"]
    print(f"{c['tables']} tables, {c['columns']} columns, {c['foreignKeys']} foreign keys, {c['logical']} logical links, {c['rows']:,} rows -> {args.out}")
    for w in schema["notes"]["warnings"]:
        print("  warning:", w)
    for d in schema["notes"]["dropped"]:
        print("  dropped:", d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
