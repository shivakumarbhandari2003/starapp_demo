"""
Capability map of one cosmonaut: the hierarchy Powers -> Power -> Capability -> Skill -> Badge, built ONLY from the badges that are visible to that person:

* earned  : the Guardian certified the badge (a Guardian-approved marksheet or a completed timeline) - any cycle, they are never lost;
* pending : the badge is allotted to the person (published, has a timeline) and not earned yet, in a cycle that is not closed - shown dotted, "to be earned".

The result is a plain nested dict tree, so the renderer (views_capabilities.py) never needs to know how many levels there are: any node may later get
children of a new kind and it is drawn and expands the same way.
"""
from typing import Any, Dict, List, Tuple

POWER_ORDER = ["Domain", "Tech", "Leadership"]
EARNED_DECISIONS = ("approve", "approved")
PENDING_STATUS_LABEL = {
    "active": "In progress", "upcoming": "Upcoming", "overdue": "Overdue", "awaiting_review": "Awaiting review",
    "reviewer_assessed": "Awaiting Guardian", "retake_required": "Retake due",
}


def _node(node_id: str, kind: str, label: str) -> Dict[str, Any]:
    return {"id": node_id, "kind": kind, "label": label, "earned": 0, "pending": 0, "children": [], "badge": None}


def _rollup(node: Dict[str, Any]) -> Tuple[int, int]:
    """earned / pending BADGE counts of a node (a badge leaf counts itself)."""
    if node["kind"] == "badge":
        node["earned"] = 1 if node["badge"]["state"] == "earned" else 0
        node["pending"] = 1 - node["earned"]
        return node["earned"], node["pending"]
    e = p = 0
    for c in node["children"]:
        ce, cp = _rollup(c)
        e += ce
        p += cp
    node["earned"], node["pending"] = e, p
    return e, p


def _sort(node: Dict[str, Any]) -> None:
    kids = node["children"]
    if node["kind"] == "root":
        kids.sort(key=lambda n: (POWER_ORDER.index(n["label"]) if n["label"] in POWER_ORDER else len(POWER_ORDER), n["label"]))
    elif node["kind"] == "skill":
        kids.sort(key=lambda n: (0 if n["badge"]["state"] == "earned" else 1, n["badge"]["when"] or "9999", n["label"]))
    else:
        kids.sort(key=lambda n: (-n["earned"], -n["pending"], n["label"].lower()))
    for k in kids:
        _sort(k)


def build_capability_map(store: Any, user_id: str) -> Dict[str, Any]:
    conn = store.db.conn
    earned: Dict[str, str] = {}                      # badge_id -> date it was earned
    for r in conn.execute("SELECT badge_id, MAX(reviewed_at) AS d FROM assessment_marksheets WHERE cosmonaut_id = ? AND assessor_role = 'guardian' "
                          "AND LOWER(decision) IN ('approve', 'approved') GROUP BY badge_id", (user_id,)):
        earned[r["badge_id"]] = (r["d"] or "")[:10]
    timelines: Dict[str, Any] = {}
    for r in conn.execute("SELECT t.badge_id, t.status, t.actual_award_date, t.expected_award_date, t.cycle_id, c.status AS cycle_status "
                          "FROM badge_timelines t LEFT JOIN performance_cycles c ON c.id = t.cycle_id WHERE t.cosmonaut_id = ?", (user_id,)):
        timelines[r["badge_id"]] = r
        if (r["status"] or "") == "completed":
            earned[r["badge_id"]] = (r["actual_award_date"] or earned.get(r["badge_id"], "") or "")[:10]
    ids = sorted(set(timelines) | set(earned))
    root = _node("root", "root", "Powers")
    if not ids:
        return {"root": root, "summary": {"badges_earned": 0, "badges_pending": 0, "skills": 0, "capabilities": 0, "powers": 0}, "empty": True}
    marks = ",".join("?" for _ in ids)
    info = {r["id"]: r for r in conn.execute(
        f"SELECT b.id, b.code, b.title, b.target_band, b.is_published, p.power_name, cp.capability_name, sk.skill_name FROM badges b "
        f"LEFT JOIN badge_powers p ON p.badge_id = b.id LEFT JOIN badge_capabilities cp ON cp.badge_id = b.id LEFT JOIN badge_skills sk ON sk.badge_id = b.id "
        f"WHERE b.id IN ({marks})", ids)}
    by_id: Dict[str, Dict[str, Any]] = {}
    for bid in ids:
        b = info.get(bid)
        if not b:
            continue
        tl = timelines.get(bid)
        if bid in earned:
            state, label, when = "earned", "Earned", earned[bid]
        elif tl is not None and b["is_published"] and (tl["cycle_status"] or "") != "closed":
            state, label, when = "pending", PENDING_STATUS_LABEL.get(tl["status"] or "active", "In progress"), (tl["expected_award_date"] or "")[:10]
        else:
            continue                                  # not earned and not currently allotted: not part of this person's map
        power, cap, skill = (b["power_name"] or "Other"), (b["capability_name"] or "General"), (b["skill_name"] or "General")
        pn = by_id.setdefault(f"p:{power}", _node(f"p:{power}", "power", power))
        cn = by_id.setdefault(f"c:{power}|{cap}", _node(f"c:{power}|{cap}", "capability", cap))
        sn = by_id.setdefault(f"s:{power}|{cap}|{skill}", _node(f"s:{power}|{cap}|{skill}", "skill", skill))
        bn = _node(f"b:{bid}", "badge", b["title"])
        bn["badge"] = {"id": bid, "code": b["code"], "band": b["target_band"], "state": state, "label": label, "when": when}
        sn["children"].append(bn)
        for parent, child in ((pn, cn), (cn, sn)):
            if child not in parent["children"]:
                parent["children"].append(child)
        if pn not in root["children"]:
            root["children"].append(pn)
    _rollup(root)
    _sort(root)
    skills = {n["id"] for n in by_id.values() if n["kind"] == "skill" and n["earned"]}
    caps = {n["label"] for n in by_id.values() if n["kind"] == "capability" and n["earned"]}
    powers = {n["label"] for n in by_id.values() if n["kind"] == "power" and n["earned"]}
    return {"root": root, "empty": not root["children"],
            "summary": {"badges_earned": root["earned"], "badges_pending": root["pending"], "skills": len(skills), "capabilities": len(caps), "powers": len(powers)}}
