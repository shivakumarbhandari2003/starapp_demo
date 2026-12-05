"""Generate the StarApp ER diagram (SVG + HD PNG) straight from the live SQLite schema.

    python scripts/gen_er_diagram.py            # writes memory/diagrams/starapp_er_diagram.svg + .png
    python scripts/gen_er_diagram.py --no-png   # SVG only (no browser needed)

* Every table, every column (type, PK / FK / logical-link markers), every declared FOREIGN KEY and the logical
  (id-by-convention, no constraint) links listed in LOGICAL_DRAWN / LOGICAL_ANNOTATED below.
* Read-only: the database is copied to a temp folder first, the live file is never opened for writing.
* The PNG is rendered with headless Chrome through Playwright (device scale factor 2 = HD).
* When the schema changes, run it again and commit the two output files.
"""
import argparse
import datetime
import html
import os
import shutil
import sqlite3
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DB_PATH = os.path.join(ROOT, "data", "starapp.db")
OUT_DIR = os.path.join(ROOT, "memory", "diagrams")

# ----------------------------------------------------------------------------------------------- domains / layout
DOMAINS = {
    "cycles": ("CYCLES & APPRAISAL", "#C2410C"),
    "goals": ("GOALS, STARS & FEEDS", "#15803D"),
    "identity": ("IDENTITY & ACCESS", "#4338CA"),
    "delivery": ("MAPPING & DELIVERY", "#0369A1"),
    "curriculum": ("CURRICULUM & BADGE REVIEW", "#0F766E"),
}
COLUMNS = [  # left to right; top to bottom inside a column
    ("cycles", ["performance_cycles", "cycle_enrollments", "cycle_performance_appraisals", "kra_weightages", "cycle_ratings", "cycle_results", "band_moves"]),
    ("goals", ["cosmonaut_goals", "cosmonaut_goal_events", "contribution_catalog", "star_events", "notifications",
               "activity_events", "announcements", "announcement_recipients", "announcement_read_receipts",
               "schema_version"]),
    ("identity", ["users", "bands", "learning_tracks", "user_band_memberships", "employee_reporting",
                  "cosmonaut_profiles", "badge_reviewer_qualifications", "user_sessions", "user_role_assignments",
                  "system_roles", "role_permissions", "permissions"]),
    ("delivery", ["band_mappings", "mapping_requests", "badge_timelines", "reviewer_project_prompts",
                  "project_submissions", "assessment_marksheets", "deadline_extensions"]),
    ("curriculum", ["badges", "badge_reviewer_assignments", "badge_review_events", "badge_powers",
                    "badge_capabilities", "badge_skills", "badge_prerequisites", "learning_materials",
                    "custom_capabilities", "custom_skills"]),
]

# Logical links = an id column that points at another table but has NO FOREIGN KEY constraint.
# (child_table, child_col, parent_table, parent_col). Each one was checked against the data: zero orphans.
LOGICAL_DRAWN = [
    ("users", "reporting_manager_id", "users", "id"),
    ("band_mappings", "badge_id", "badges", "id"),
    ("mapping_requests", "band", "bands", "code"),
    ("badge_timelines", "reviewer_id", "users", "id"),
    ("reviewer_project_prompts", "badge_id", "badges", "id"),
    ("cosmonaut_goals", "manager_id", "users", "id"),
    ("cosmonaut_goals", "catalog_id", "contribution_catalog", "id"),
    ("cosmonaut_goals", "cycle_id", "performance_cycles", "id"),
    ("star_events", "source_id", "badge_reviewer_assignments", "id"),
    ("star_events", "badge_id", "badges", "id"),
    ("star_events", "cosmonaut_id", "users", "id"),
    ("kra_weightages", "band", "bands", "code"),
    ("cycle_ratings", "cycle_id", "performance_cycles", "id"),
    ("cycle_results", "cycle_id", "performance_cycles", "id"),
    ("band_moves", "cycle_id", "performance_cycles", "id"),
    ("notifications", "related_badge_id", "badges", "id"),
    ("activity_events", "badge_id", "badges", "id"),
    ("activity_events", "cosmonaut_id", "users", "id"),
    ("announcements", "badge_id", "badges", "id"),
]
# Shown under the column name as "-> table.col" but not drawn as a line (keeps the picture readable).
LOGICAL_ANNOTATED = [
    ("users", "band", "bands", "code"),
    ("users", "track_code", "learning_tracks", "code"),
    ("badges", "published_by", "users", "id"),
    ("cycle_enrollments", "reporting_manager_id", "users", "id"),
    ("cycle_enrollments", "band_code", "bands", "code"),
    ("cycle_performance_appraisals", "band_code", "bands", "code"),
    ("cycle_performance_appraisals", "finalized_by", "users", "id"),
    ("cosmonaut_goal_events", "cosmonaut_id", "users", "id"),
    ("performance_cycles", "cloned_from_cycle_id", "performance_cycles", "id"),
]
CYCLE_TARGET = ("performance_cycles", "id")   # every other non-FK `cycle_id` column is annotated with this

# ----------------------------------------------------------------------------------------------- metrics (px)
CARD_W = 440
HEAD_H = 38
ROW_H = 22
CARD_PAD_B = 8
CARD_GAP = 30
PANEL_PAD = 18
PANEL_HEAD = 46
MARGIN = 70
TITLE_H = 250
LANE = 10
MONO = "'Cascadia Mono','Consolas','DejaVu Sans Mono',monospace"
SANS = "'Segoe UI','Inter','Helvetica Neue',Arial,sans-serif"
C_PK, C_FK, C_LK = "#B45309", "#0369A1", "#7E22CE"
BIG = 10 ** 6


def load_schema(db_path):
    tmp = os.path.join(tempfile.mkdtemp(prefix="er_"), "schema.db")
    shutil.copyfile(db_path, tmp)
    con = sqlite3.connect(tmp)
    tables = {}
    for (name,) in con.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"):
        cols = [dict(name=r[1], type=(r[2] or "").split("(")[0].upper() or "ANY", notnull=bool(r[3]), pk=bool(r[5]))
                for r in con.execute(f'pragma table_info("{name}")')]
        fks = {}
        for r in con.execute(f'pragma foreign_key_list("{name}")'):
            fks[r[3]] = (r[2], r[4], (r[6] or "").upper())
        rows = con.execute(f'select count(*) from "{name}"').fetchone()[0]
        tables[name] = dict(name=name, cols=cols, fks=fks, rows=rows)
    con.close()
    shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
    return tables


def esc(s):
    return html.escape(str(s), quote=True)


def rounded_path(pts, r=8):
    """Polyline with rounded corners."""
    d = [f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(1, len(pts) - 1):
        (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[i + 1]
        l1 = abs(x1 - x0) + abs(y1 - y0)
        l2 = abs(x2 - x1) + abs(y2 - y1)
        rr = min(r, l1 / 2, l2 / 2)
        if rr < 1 or (x0 == x1 == x2) or (y0 == y1 == y2):
            d.append(f"L{x1:.1f} {y1:.1f}")
            continue
        ax = x1 - rr * (1 if x1 > x0 else -1 if x1 < x0 else 0)
        ay = y1 - rr * (1 if y1 > y0 else -1 if y1 < y0 else 0)
        bx = x1 + rr * (1 if x2 > x1 else -1 if x2 < x1 else 0)
        by = y1 + rr * (1 if y2 > y1 else -1 if y2 < y1 else 0)
        d.append(f"L{ax:.1f} {ay:.1f} Q{x1:.1f} {y1:.1f} {bx:.1f} {by:.1f}")
    d.append(f"L{pts[-1][0]:.1f} {pts[-1][1]:.1f}")
    return " ".join(d)


def color_intervals(segs):
    """segs: list of (lo, hi, key). Greedy interval colouring -> {key: lane}, lane_count."""
    lanes_end = []
    out = {}
    for lo, hi, key in sorted(segs, key=lambda s: (s[0], s[1])):
        for i, end in enumerate(lanes_end):
            if end < lo - 6:
                lanes_end[i] = hi
                out[key] = i
                break
        else:
            lanes_end.append(hi)
            out[key] = len(lanes_end) - 1
    return out, len(lanes_end)


def build(tables):
    dom_of = {}
    col_of = {}
    for ci, (dk, names) in enumerate(COLUMNS):
        for n in names:
            assert n in tables, f"table {n} listed in COLUMNS but not in the DB"
            dom_of[n] = dk
            col_of[n] = ci
    missing = set(tables) - set(dom_of)
    assert not missing, f"tables not placed in COLUMNS: {sorted(missing)}"

    # ---- relationships --------------------------------------------------------------------------------------
    rels = []  # dict(child, ccol, parent, pcol, kind, cascade, one_to_one)
    for t in tables.values():
        pk_cols = [c["name"] for c in t["cols"] if c["pk"]]
        for col, (pt, pc, od) in t["fks"].items():
            rels.append(dict(child=t["name"], ccol=col, parent=pt, pcol=pc, kind="fk", cascade=(od == "CASCADE"),
                             one=(pk_cols == [col])))
    for ct, cc, pt, pc in LOGICAL_DRAWN:
        assert ct in tables and pt in tables
        rels.append(dict(child=ct, ccol=cc, parent=pt, pcol=pc, kind="lk", cascade=False, one=False))
    ann = {}  # (table, col) -> (parent, pcol, kind)
    for t in tables.values():
        for col, (pt, pc, od) in t["fks"].items():
            ann[(t["name"], col)] = (pt, pc, "fk", od == "CASCADE")
    for r in rels:
        if r["kind"] == "lk":
            ann[(r["child"], r["ccol"])] = (r["parent"], r["pcol"], "lk", False)
    for ct, cc, pt, pc in LOGICAL_ANNOTATED:
        ann[(ct, cc)] = (pt, pc, "lk", False)
    n_cycle_ann = 0
    for t in tables.values():
        if any(c["name"] == "cycle_id" for c in t["cols"]) and (t["name"], "cycle_id") not in ann:
            ann[(t["name"], "cycle_id")] = (CYCLE_TARGET[0], CYCLE_TARGET[1], "lk", False)
            n_cycle_ann += 1

    # ---- card geometry --------------------------------------------------------------------------------------
    card = {}
    col_h = []
    for ci, (dk, names) in enumerate(COLUMNS):
        y = 0
        for n in names:
            h = HEAD_H + len(tables[n]["cols"]) * ROW_H + CARD_PAD_B
            card[n] = dict(ci=ci, y=y, h=h)
            y += h + CARD_GAP
        col_h.append(y - CARD_GAP)
    H = max(col_h)

    def row_y(tn, colname):
        idx = [c["name"] for c in tables[tn]["cols"]].index(colname)
        return card[tn]["y"] + HEAD_H + idx * ROW_H + ROW_H / 2

    ncols = len(COLUMNS)
    # ---- route planning: which gutter / side each edge uses ------------------------------------------------
    plans = []
    gut_segs = {g: [] for g in range(ncols)}  # gutter g = right of column g (g = ncols-1 is the right margin)
    for i, r in enumerate(rels):
        ci, pi = card[r["child"]]["ci"], card[r["parent"]]["ci"]
        yc, yp = row_y(r["child"], r["ccol"]), row_y(r["parent"], r["pcol"])
        p = dict(i=i, r=r, ci=ci, pi=pi, yc=yc, yp=yp)
        if ci == pi:
            p.update(kind="same", cside="R", pside="R", gc=ci, gp=ci)
            gut_segs[ci].append((min(yc, yp), max(yc, yp), (i, "m")))
        elif abs(ci - pi) == 1:
            right = pi > ci
            g = min(ci, pi)
            p.update(kind="adj", cside="R" if right else "L", pside="L" if right else "R", gc=g, gp=g)
            gut_segs[g].append((min(yc, yp), max(yc, yp), (i, "m")))
        else:
            right = pi > ci
            gc = ci if right else ci - 1
            gp = pi - 1 if right else pi
            top = (yc + yp) / 2 < H / 2
            p.update(kind="far", cside="R" if right else "L", pside="L" if right else "R", gc=gc, gp=gp, top=top)
            if top:
                gut_segs[gc].append((-BIG, yc, (i, "c")))
                gut_segs[gp].append((-BIG, yp, (i, "p")))
            else:
                gut_segs[gc].append((yc, BIG, (i, "c")))
                gut_segs[gp].append((yp, BIG, (i, "p")))
        plans.append(p)

    lane_of = {}
    gut_w = []
    for g in range(ncols):
        lanes, n = color_intervals(gut_segs[g])
        lane_of.update({(g,) + k: v for k, v in lanes.items()})
        gut_w.append(2 * PANEL_PAD + 26 + max(n, 1) * LANE)

    # ---- x positions ----------------------------------------------------------------------------------------
    col_x = []
    x = MARGIN + PANEL_PAD
    for ci in range(ncols):
        col_x.append(x)
        x += CARD_W + gut_w[ci]
    right_edge = col_x[-1] + CARD_W + gut_w[-1] - 2 * PANEL_PAD
    W = right_edge + PANEL_PAD + MARGIN - PANEL_PAD

    def lane_x(g, key):
        left = col_x[g] + CARD_W + PANEL_PAD + 14          # just right of column g's panel
        return left + lane_of[(g,) + key] * LANE

    # ---- highway lanes (above / below all panels) -----------------------------------------------------------
    hw = {True: [], False: []}
    for p in plans:
        if p["kind"] != "far":
            continue
        i = p["i"]
        xa, xb = lane_x(p["gc"], (i, "c")), lane_x(p["gp"], (i, "p"))
        hw[p["top"]].append((min(xa, xb), max(xa, xb), i))
    hw_lane = {}
    n_top = n_bot = 0
    for top in (True, False):
        lanes, n = color_intervals(hw[top])
        hw_lane.update(lanes)
        if top:
            n_top = n
        else:
            n_bot = n
    top_pad = PANEL_HEAD + 18 + n_top * LANE
    bot_pad = PANEL_PAD + 18 + n_bot * LANE
    ORIGIN_Y = TITLE_H + top_pad          # content y = 0 sits at page y = ORIGIN_Y
    PAGE_H = ORIGIN_Y + H + bot_pad + 90

    # ---- SVG ------------------------------------------------------------------------------------------------
    o = []
    o.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{PAGE_H:.0f}" viewBox="0 0 {W:.0f} {PAGE_H:.0f}" font-family="{SANS}">')
    o.append('<defs><filter id="sh" x="-5%" y="-5%" width="110%" height="112%"><feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#0f172a" flood-opacity="0.16"/></filter></defs>')
    o.append(f'<rect width="{W:.0f}" height="{PAGE_H:.0f}" fill="#F8FAFC"/>')

    n_cols = sum(len(t["cols"]) for t in tables.values())
    n_fk = sum(1 for r in rels if r["kind"] == "fk")
    n_lk_drawn = sum(1 for r in rels if r["kind"] == "lk")
    n_lk_ann = sum(1 for v in ann.values() if v[2] == "lk") - n_lk_drawn
    # title
    o.append(f'<text x="{MARGIN}" y="92" font-size="46" font-weight="800" fill="#0F172A">StarApp — Entity-Relationship Diagram</text>')
    o.append(f'<text x="{MARGIN}" y="130" font-size="19" fill="#475569">SQLite database <tspan font-family="{MONO}" fill="#0F172A">data/starapp.db</tspan> · '
             f'{len(tables)} tables · {n_cols} columns · {n_fk} declared foreign keys · {n_lk_drawn + n_lk_ann} logical references · '
             f'generated {datetime.date.today().isoformat()} from the live schema</text>')
    o.append(f'<text x="{MARGIN}" y="160" font-size="14.5" fill="#64748B">Each key column names its target under it (→ table.column). '
             f'<tspan font-weight="700">cycle_id</tspan> on {n_cycle_ann + 1} tables is a logical reference to performance_cycles.id; the lines are drawn only for the '
             f'link above and the rest are written on the column, to keep the picture readable. The read-model view <tspan font-family="{MONO}">employees</tspan> is not shown.</text>')

    # legend
    lx, ly = MARGIN, 190

    def pill(x, y, text, color):
        w = 8 + len(text) * 7.2
        return (f'<rect x="{x}" y="{y}" width="{w:.0f}" height="17" rx="4" fill="{color}"/>'
                f'<text x="{x + w / 2:.1f}" y="{y + 12.5}" font-size="10.5" font-weight="800" fill="#fff" text-anchor="middle">{text}</text>'), w

    cx = lx
    for text, color, label in (("PK", C_PK, "primary key"), ("FK", C_FK, "foreign key (declared, enforced)"),
                               ("LK", C_LK, "logical reference (by id, no constraint)")):
        s, w = pill(cx, ly, text, color)
        o.append(s)
        o.append(f'<text x="{cx + w + 8:.0f}" y="{ly + 13}" font-size="14" fill="#334155">{label}</text>')
        cx += w + 8 + len(label) * 7.1 + 34
    cx = lx
    ly2 = ly + 38
    o.append(f'<line x1="{cx}" y1="{ly2}" x2="{cx + 56}" y2="{ly2}" stroke="#334155" stroke-width="2.2"/>')
    o.append(f'<text x="{cx + 66}" y="{ly2 + 5}" font-size="14" fill="#334155">declared foreign key</text>')
    cx += 66 + 20 * 7.1 + 34
    o.append(f'<line x1="{cx}" y1="{ly2}" x2="{cx + 56}" y2="{ly2}" stroke="#334155" stroke-width="2.2" stroke-dasharray="7 5"/>')
    o.append(f'<text x="{cx + 66}" y="{ly2 + 5}" font-size="14" fill="#334155">logical reference</text>')
    cx += 66 + 17 * 7.1 + 34

    def stub(x, y):
        return f'<rect x="{x}" y="{y - 11}" width="10" height="22" rx="3" fill="#CBD5E1"/>'

    # many (child) -> one (parent)
    o.append(stub(cx, ly2))
    o.append(marker_many(cx + 10, ly2, 1, "#334155"))
    o.append(f'<line x1="{cx + 10}" y1="{ly2}" x2="{cx + 76}" y2="{ly2}" stroke="#334155" stroke-width="2.2"/>')
    o.append(marker_one(cx + 76, ly2, -1, "#334155"))
    o.append(stub(cx + 76, ly2))
    o.append(f'<text x="{cx + 98}" y="{ly2 + 5}" font-size="14" fill="#334155">many (child, FK side)  to  one (parent)</text>')
    cx += 98 + 38 * 7.1 + 34
    # one-to-one
    o.append(stub(cx, ly2))
    o.append(marker_one(cx + 10, ly2, 1, "#334155", one_to_one=True))
    o.append(f'<line x1="{cx + 10}" y1="{ly2}" x2="{cx + 76}" y2="{ly2}" stroke="#334155" stroke-width="2.2"/>')
    o.append(marker_one(cx + 76, ly2, -1, "#334155"))
    o.append(stub(cx + 76, ly2))
    o.append(f'<text x="{cx + 98}" y="{ly2 + 5}" font-size="14" fill="#334155">one-to-one (the FK is the whole primary key)</text>')

    # domain chips
    cx = lx
    ly3 = ly2 + 34
    for dk, names in COLUMNS:
        label, colr = DOMAINS[dk]
        o.append(f'<rect x="{cx}" y="{ly3 - 12}" width="20" height="20" rx="5" fill="{colr}"/>')
        txt = f"{label.title().replace(' & ', ' & ')}  ({len(names)})"
        o.append(f'<text x="{cx + 28}" y="{ly3 + 3}" font-size="14" font-weight="600" fill="#334155">{esc(txt)}</text>')
        cx += 28 + len(txt) * 7.6 + 36

    # panels
    for ci, (dk, names) in enumerate(COLUMNS):
        label, colr = DOMAINS[dk]
        px, py = col_x[ci] - PANEL_PAD, ORIGIN_Y - PANEL_HEAD
        ph = PANEL_HEAD + col_h[ci] + PANEL_PAD
        o.append(f'<rect x="{px}" y="{py}" width="{CARD_W + 2 * PANEL_PAD}" height="{ph}" rx="16" fill="{colr}" fill-opacity="0.07" stroke="{colr}" stroke-opacity="0.35" stroke-width="1.5"/>')
        o.append(f'<text x="{px + PANEL_PAD + 2}" y="{py + 30}" font-size="17" font-weight="800" letter-spacing="1.2" fill="{colr}">{esc(label)}</text>')

    # edges
    def pt(side, tn):
        c = card[tn]
        return col_x[c["ci"]] + (CARD_W if side == "R" else 0)

    edge_svg = []
    for p in plans:
        r, i = p["r"], p["i"]
        pcolor = DOMAINS[dom_of[r["parent"]]][1]
        xc, xp = pt(p["cside"], r["child"]), pt(p["pside"], r["parent"])
        yc, yp = ORIGIN_Y + p["yc"], ORIGIN_Y + p["yp"]
        if p["kind"] in ("same", "adj"):
            lx_ = lane_x(p["gc"], (i, "m"))
            pts = [(xc, yc), (lx_, yc), (lx_, yp), (xp, yp)]
        else:
            lxc, lxp = lane_x(p["gc"], (i, "c")), lane_x(p["gp"], (i, "p"))
            n_l = hw_lane[i]
            hy = (ORIGIN_Y - PANEL_HEAD - 18 - n_l * LANE) if p["top"] else (ORIGIN_Y + H + PANEL_PAD + 18 + n_l * LANE)
            pts = [(xc, yc), (lxc, yc), (lxc, hy), (lxp, hy), (lxp, yp), (xp, yp)]
        dash = ' stroke-dasharray="7 5"' if r["kind"] == "lk" else ""
        edge_svg.append(f'<path d="{rounded_path(pts)}" fill="none" stroke="{pcolor}" stroke-width="2" stroke-opacity="0.82"{dash}/>')
        cdir = 1 if p["cside"] == "R" else -1
        pdir = 1 if p["pside"] == "R" else -1
        if r["one"]:
            edge_svg.append(marker_one(xc, yc, cdir, pcolor, one_to_one=True))
        else:
            edge_svg.append(marker_many(xc, yc, cdir, pcolor))
        edge_svg.append(marker_one(xp, yp, pdir, pcolor))
    o.extend(edge_svg)

    # cards
    for tn, t in tables.items():
        c = card[tn]
        colr = DOMAINS[dom_of[tn]][1]
        x0, y0 = col_x[c["ci"]], ORIGIN_Y + c["y"]
        o.append(f'<g transform="translate({x0},{y0})">')
        o.append(f'<rect width="{CARD_W}" height="{c["h"]}" rx="10" fill="#fff" stroke="{colr}" stroke-opacity="0.55" stroke-width="1.4" filter="url(#sh)"/>')
        o.append(f'<path d="M0 {HEAD_H} V10 Q0 0 10 0 H{CARD_W - 10} Q{CARD_W} 0 {CARD_W} 10 V{HEAD_H} Z" fill="{colr}"/>')
        o.append(f'<text x="16" y="25.5" font-size="17" font-weight="700" fill="#fff" font-family="{MONO}">{esc(tn)}</text>')
        o.append(f'<text x="{CARD_W - 14}" y="25" font-size="11.5" fill="#fff" fill-opacity="0.85" text-anchor="end">{t["rows"]} row{"" if t["rows"] == 1 else "s"} · {len(t["cols"])} cols</text>')
        for k, col in enumerate(t["cols"]):
            ry = HEAD_H + k * ROW_H
            name = col["name"]
            a = ann.get((tn, name))
            is_pk = col["pk"]
            is_fk = name in t["fks"]
            is_lk = (a is not None and a[2] == "lk")
            bg = "#FEF3C7" if is_pk else ("#E0F2FE" if is_fk else ("#F3E8FF" if is_lk else ("#F8FAFC" if k % 2 else "#FFFFFF")))
            o.append(f'<rect x="1" y="{ry}" width="{CARD_W - 2}" height="{ROW_H}" fill="{bg}"/>')
            px_ = 10
            if is_pk:
                o.append(f'<rect x="{px_}" y="{ry + 3.5}" width="24" height="15" rx="3.5" fill="{C_PK}"/><text x="{px_ + 12}" y="{ry + 14.6}" font-size="9.5" font-weight="800" fill="#fff" text-anchor="middle">PK</text>')
                px_ += 27
            if is_fk:
                o.append(f'<rect x="{px_}" y="{ry + 3.5}" width="24" height="15" rx="3.5" fill="{C_FK}"/><text x="{px_ + 12}" y="{ry + 14.6}" font-size="9.5" font-weight="800" fill="#fff" text-anchor="middle">FK</text>')
            elif is_lk:
                o.append(f'<rect x="{px_}" y="{ry + 3.5}" width="24" height="15" rx="3.5" fill="{C_LK}"/><text x="{px_ + 12}" y="{ry + 14.6}" font-size="9.5" font-weight="800" fill="#fff" text-anchor="middle">LK</text>')
            weight = "800" if is_pk else "500"
            o.append(f'<text x="68" y="{ry + 15.2}" font-size="12.6" font-weight="{weight}" fill="#0F172A" font-family="{MONO}">{esc(name)}</text>')
            o.append(f'<text x="{CARD_W - 12}" y="{ry + 15}" font-size="10.5" fill="#64748B" text-anchor="end">{esc(col["type"])}</text>')
            if a:
                pt_, pc_, kind, casc = a
                label = f"→ {pt_}.{pc_}" + ("  ·  cascade" if casc else "")
                colr2 = C_FK if kind == "fk" else C_LK
                # keep clear of the column name and the type text
                name_end = 68 + len(name) * 7.7
                tag_w = len(label) * 5.9
                right = CARD_W - 62
                assert right - tag_w > name_end - 2, f"annotation overlaps name: {tn}.{name} ({label})"
                o.append(f'<text x="{right}" y="{ry + 14.8}" font-size="10.8" fill="{colr2}" text-anchor="end" font-style="italic">{esc(label)}</text>')
        o.append("</g>")

    # footer
    o.append(f'<text x="{MARGIN}" y="{PAGE_H - 36:.0f}" font-size="13.5" fill="#64748B">Regenerate with <tspan font-family="{MONO}">python scripts/gen_er_diagram.py</tspan> · '
             f'rows = row count in the committed database · "cascade" = ON DELETE CASCADE · all stored timestamps are UTC</text>')
    o.append("</svg>")
    stats = dict(tables=len(tables), columns=n_cols, fks=n_fk, lk_drawn=n_lk_drawn, lk_annotated=n_lk_ann,
                 width=W, height=PAGE_H, edges=len(rels), cycle_ann=n_cycle_ann)
    return "\n".join(o), stats


def marker_many(x, y, d, color):
    """Crow's foot at a card edge. d = +1 when the card is to the left of the line (right side of the card)."""
    return (f'<g stroke="{color}" stroke-width="2" stroke-linecap="round" fill="none">'
            f'<path d="M{x + d * 13} {y} L{x} {y - 7} M{x + d * 13} {y} L{x} {y} M{x + d * 13} {y} L{x} {y + 7}"/></g>')


def marker_one(x, y, d, color, one_to_one=False):
    bars = (f'<path d="M{x + d * 8} {y - 7} V{y + 7} M{x + d * 13} {y - 7} V{y + 7}"/>' if not one_to_one
            else f'<path d="M{x + d * 8} {y - 7} V{y + 7}"/>')
    return f'<g stroke="{color}" stroke-width="2" stroke-linecap="round" fill="none">{bars}</g>'


def render_png(svg_path, png_path, scale):
    from playwright.sync_api import sync_playwright
    svg = open(svg_path, encoding="utf-8").read()
    import re
    m = re.search(r'width="(\d+)" height="(\d+)"', svg)
    w, h = int(m.group(1)), int(m.group(2))
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=scale)
        page.set_content(f'<html><body style="margin:0;background:#F8FAFC">{svg}</body></html>')
        page.wait_for_timeout(400)
        page.screenshot(path=png_path, full_page=False, clip={"x": 0, "y": 0, "width": w, "height": h})
        browser.close()
    return w * scale, h * scale


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB_PATH)
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--no-png", action="store_true")
    ap.add_argument("--scale", type=float, default=2.0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    tables = load_schema(a.db)
    svg, st = build(tables)
    svg_path = os.path.join(a.out, "starapp_er_diagram.svg")
    open(svg_path, "w", encoding="utf-8").write(svg)
    print(f"SVG  {svg_path}  ({st['width']:.0f} x {st['height']:.0f} px, {st['tables']} tables, {st['columns']} columns, "
          f"{st['fks']} declared FKs, {st['lk_drawn']} logical lines drawn, {st['lk_annotated']} logical annotated)")
    if not a.no_png:
        png_path = os.path.join(a.out, "starapp_er_diagram.png")
        w, h = render_png(svg_path, png_path, a.scale)
        print(f"PNG  {png_path}  ({w:.0f} x {h:.0f} px, {os.path.getsize(png_path) / 1e6:.1f} MB)")


if __name__ == "__main__":
    sys.exit(main())
