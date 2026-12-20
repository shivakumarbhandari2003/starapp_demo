"""
BADGE JSON IMPORT
=================
The Guardian authors a badge by pasting (or uploading) a JSON document on the Create Badge page. This module is the only place that
reads that document: it checks it, maps every field to its category, and builds the structured badge the preview and the Save
button work with. Nothing here calls an outside service.

The JSON structure (the root may be `{"badge": {...}}` or the badge object itself)::

    {
      "badge": {
        "name": "Computing Foundations - Architecture",
        "masterData": {
          "power":      {"name": "Tech"},
          "capability": {"id": "T1", "name": "Data & Machine"},
          "skill":      {"name": "Architecture"}
        },
        "learningTopics": [
          {"name": "Computer Architecture", "masterTopic": "Computer Architecture", "masterSkill": "Architecture",
           "masterCapability": "Data & Machine", "masterPower": "Tech"}
        ],
        "outcome": "Describe the components and integration pattern of a given system diagram."
      }
    }

Rules (all enforced here, on the server):
  * name, masterData (power / capability / skill), learningTopics (at least one, each with a name) and outcome are required.
  * Power, capability and skill must exist in the master lists (custom capabilities / skills included) and the skill must belong to the
    capability. The master lists are never changed by a pasted document.
  * A topic's masterPower / masterCapability / masterSkill, when given, should match the badge: a difference is a warning, not an error.
  * Size limits keep a pasted document from being abusive (see the MAX_* constants).
"""

import json
import re
from typing import Any, Callable, Dict, List, Optional, Sequence

MAX_JSON_CHARS = 200_000
MAX_TOPICS = 30
MAX_NAME = 150
MAX_TOPIC_NAME = 200
MAX_OUTCOME = 1500
MAX_ERRORS = 8
MAX_WARNINGS = 8

MASTER_KEYS = ("master_topic", "master_skill", "master_capability", "master_power")


def _clean(value: Any) -> str:
    """A string with its whitespace collapsed; anything that is not a string -> ''."""
    return " ".join(value.split()) if isinstance(value, str) else ""


def _name_of(node: Any) -> str:
    """'Tech' or {'name': 'Tech'} -> 'Tech'."""
    if isinstance(node, dict):
        node = node.get("name")
    return _clean(node)


def _match(value: str, options: Sequence[str]) -> Optional[str]:
    """The option that equals `value` ignoring case (returned with its canonical spelling)."""
    low = value.casefold()
    for option in options:
        if str(option).casefold() == low:
            return str(option)
    return None


def _options_text(options: Sequence[str], limit: int = 12) -> str:
    shown = [str(o) for o in options][:limit]
    return ", ".join(shown) + (", ..." if len(options) > limit else "")


def capability_code(power: str, capability: str, capabilities: Sequence[str]) -> str:
    """The sample id of a capability: the Power's first letter + the capability's place in the list (Tech + Data & Machine -> T1)."""
    if not power or capability not in list(capabilities):
        return ""
    return f"{power[:1].upper()}{list(capabilities).index(capability) + 1}"


def build_badge_json(power: str, capability: str, skill: str, capabilities: Sequence[str], name: str = "", topics: Optional[List[Any]] = None,
                     outcome: str = "") -> str:
    """
    The JSON text for a badge, in the structure above, as the Sample button and the tests use it. Without `topics` three
    editable placeholder topics are written; a topic is a name or a dict with name / masterTopic.
    """
    badge_name = name or f"{skill} Foundations"
    items = topics if topics else [f"Replace with topic {i}" for i in (1, 2, 3)]
    learning_topics = []
    for t in items:
        t_name = _clean(t.get("name") if isinstance(t, dict) else t)
        t_master = _clean(t.get("masterTopic") if isinstance(t, dict) else "") or t_name
        learning_topics.append({"name": t_name, "masterTopic": t_master, "masterSkill": skill, "masterCapability": capability, "masterPower": power})
    cap_node: Dict[str, Any] = {"name": capability}
    code = capability_code(power, capability, capabilities)
    if code:
        cap_node = {"id": code, "name": capability}
    doc = {"badge": {
        "name": badge_name,
        "masterData": {"power": {"name": power}, "capability": cap_node, "skill": {"name": skill}},
        "learningTopics": learning_topics,
        "outcome": outcome or "Describe what a learner can do after earning this badge.",
    }}
    return json.dumps(doc, indent=2, ensure_ascii=False)


def _failed(errors: List[str], warnings: Optional[List[str]] = None) -> Dict[str, Any]:
    return {"ok": False, "errors": errors[:MAX_ERRORS] + ([f"... and {len(errors) - MAX_ERRORS} more problem(s)."] if len(errors) > MAX_ERRORS else []),
            "warnings": list(warnings or [])[:MAX_WARNINGS], "selection": None, "fields": None}


def parse_badge_json(text: Any, *, powers: Sequence[str], capabilities: Sequence[str], skills_for: Callable[[str], Sequence[str]]) -> Dict[str, Any]:
    """
    Reads and checks the JSON text. Returns {ok, errors[], warnings[], selection{power, capability, skill} (canonical master-list
    spellings, or None), fields{name, capability_id, topics[], outcomes[]}}. It never raises.
    """
    raw = text if isinstance(text, str) else ""
    if not raw.strip():
        return _failed(["Paste the badge JSON, or upload a .json file, first."])
    if len(raw) > MAX_JSON_CHARS:
        return _failed([f"The JSON is too large (the limit is {MAX_JSON_CHARS // 1000} KB)."])
    try:
        root = json.loads(raw)
    except json.JSONDecodeError as e:
        return _failed([f"This is not valid JSON: {e.msg} (line {e.lineno}, column {e.colno})."])
    except (RecursionError, ValueError):
        return _failed(["This is not valid JSON."])
    if not isinstance(root, dict):
        return _failed(['The JSON must be an object, like { "badge": { ... } }.'])
    badge = root.get("badge") if isinstance(root.get("badge"), dict) else (root if ("masterData" in root or "name" in root) else None)
    if badge is None:
        return _failed(['The JSON needs a "badge" object, like { "badge": { "name": "...", ... } }.'])

    errors: List[str] = []
    warnings: List[str] = []

    name = _clean(badge.get("name"))
    if not name:
        errors.append('"name" is missing: it is the badge title.')
    elif len(name) > MAX_NAME:
        errors.append(f'"name" is too long (the limit is {MAX_NAME} characters).')

    md = badge.get("masterData")
    power_in = cap_in = skill_in = cap_id = ""
    if not isinstance(md, dict):
        errors.append('"masterData" is missing: it needs the power, capability and skill.')
    else:
        power_in, cap_in, skill_in = _name_of(md.get("power")), _name_of(md.get("capability")), _name_of(md.get("skill"))
        cap_node = md.get("capability")
        cap_id = _clean(cap_node.get("id")) if isinstance(cap_node, dict) else ""
        for label, value in (("power", power_in), ("capability", cap_in), ("skill", skill_in)):
            if not value:
                errors.append(f'"masterData.{label}.name" is missing.')

    # --- map to the master lists (the lists are never extended by a pasted document)
    power = capability = skill = ""
    if power_in:
        power = _match(power_in, powers) or ""
        if not power:
            errors.append(f'Power "{power_in}" is not in the master list. Use one of: {_options_text(powers)}.')
    if cap_in:
        capability = _match(cap_in, capabilities) or ""
        if not capability:
            errors.append(f'Capability "{cap_in}" is not in the master list. Use one of: {_options_text(capabilities)}, or add it with "+ Add New Capability..." first.')
    if skill_in and capability:
        valid_skills = list(skills_for(capability))
        skill = _match(skill_in, valid_skills) or ""
        if not skill:
            errors.append(f'Skill "{skill_in}" is not under the capability "{capability}". Use one of: {_options_text(valid_skills)}, or add it with "+ Add New Skill..." first.')

    # --- learning topics
    topics: List[Dict[str, Any]] = []
    raw_topics = badge.get("learningTopics")
    if not isinstance(raw_topics, list) or not raw_topics:
        errors.append('"learningTopics" must be a list with at least one topic.')
    elif len(raw_topics) > MAX_TOPICS:
        errors.append(f'"learningTopics" has {len(raw_topics)} topics: the limit is {MAX_TOPICS}.')
    else:
        seen: Dict[str, int] = {}
        for i, node in enumerate(raw_topics, 1):
            if isinstance(node, str):
                node = {"name": node}
            if not isinstance(node, dict):
                errors.append(f"Topic {i} must be an object with a name.")
                continue
            t_name = _clean(node.get("name"))
            if not t_name:
                errors.append(f'Topic {i}: "name" is missing.')
                continue
            if len(t_name) > MAX_TOPIC_NAME:
                errors.append(f"Topic {i}: the name is too long (the limit is {MAX_TOPIC_NAME} characters).")
                continue
            if t_name.casefold() in seen:
                warnings.append(f'Topic {i} "{t_name}" repeats topic {seen[t_name.casefold()]}.')
            seen.setdefault(t_name.casefold(), i)
            m_power, m_cap, m_skill = _clean(node.get("masterPower")), _clean(node.get("masterCapability")), _clean(node.get("masterSkill"))
            for label, given, expected in (("masterPower", m_power, power), ("masterCapability", m_cap, capability), ("masterSkill", m_skill, skill)):
                if given and expected and given.casefold() != expected.casefold():
                    warnings.append(f'Topic {i} "{t_name}": {label} "{given}" differs from the badge ("{expected}").')
            topics.append({"title": t_name, "master_topic": _clean(node.get("masterTopic")) or t_name,
                           "master_skill": m_skill or skill, "master_capability": m_cap or capability, "master_power": m_power or power})

    # --- outcome (one sentence, or a list of them)
    raw_outcome = badge.get("outcome", badge.get("outcomes"))
    if isinstance(raw_outcome, str):
        outcomes = [raw_outcome.strip()] if raw_outcome.strip() else []
    elif isinstance(raw_outcome, list):
        outcomes = [o.strip() for o in raw_outcome if isinstance(o, str) and o.strip()]
    else:
        outcomes = []
    if not outcomes:
        errors.append('"outcome" is missing: it says what a learner can do after earning the badge.')
    elif any(len(o) > MAX_OUTCOME for o in outcomes):
        errors.append(f'"outcome" is too long (the limit is {MAX_OUTCOME} characters).')

    if errors:
        return _failed(errors, warnings)
    return {"ok": True, "errors": [], "warnings": warnings[:MAX_WARNINGS],
            "selection": {"power": power, "capability": capability, "skill": skill},
            "fields": {"name": name, "capability_id": cap_id, "topics": topics, "outcomes": outcomes}}


def build_badge_data(parsed: Dict[str, Any], band: str) -> Dict[str, Any]:
    """The structured badge (the shape the preview, the edit form, the Save button and the Reviewer page share) for a parsed document."""
    from starapp.badge_generator import complete_badge_prompts
    sel, f = parsed["selection"], parsed["fields"]
    band_clean = (band or "B1").upper().strip()
    title, power, cap, skill = f["name"], sel["power"], sel["capability"], sel["skill"]
    outcomes = list(f["outcomes"])
    slug = re.sub(r"[^a-z0-9]+", "_", skill.lower()).strip("_")
    data: Dict[str, Any] = {
        "id": f"badge_{band_clean.lower()}_{slug}",
        "code": f"{band_clean}-{skill[:3].upper()}-01",
        "title": title,
        "description": f"{band_clean} badge specializing in {skill} under the {cap} capability ({power} domain). {outcomes[0]}".strip(),
        "target_band": band_clean,
        "power": power,
        "capability": cap,
        "capability_id": f["capability_id"],
        "skill": skill,
        "location": f"{title} -> {skill} -> {cap} -> {power} -> Band {band_clean}",
        "outcomes": outcomes,
        "earn_badge_status": "Pending Review",
        "earn_badge_text": "Great job submitting your project — your guardian is reviewing it now.",
        "learning_topics": [dict(t, description="", status="In Progress", completed=False) for t in f["topics"]],
        "related": {"skill": skill, "capability": cap, "power": power},
        "source": "json",
    }
    # The practice-project and learning-resources prompts are composed from the topics and outcomes by the same text template every badge uses.
    complete_badge_prompts(data, title, skill, cap, power, band_clean)
    return data


def keep_master_fields(old_topics: Any, new_topics: Any) -> List[Dict[str, Any]]:
    """
    The edit form only knows a topic's title / description / status, so when it replaces the topics the master-data fields of the
    topic at the same place are carried over. Returns the merged list (non-dict items are dropped).
    """
    old = old_topics if isinstance(old_topics, list) else []
    merged: List[Dict[str, Any]] = []
    for i, topic in enumerate(new_topics if isinstance(new_topics, list) else []):
        if not isinstance(topic, dict):
            continue
        item = dict(topic)
        if i < len(old) and isinstance(old[i], dict):
            for key in MASTER_KEYS:
                if key in old[i] and key not in item:
                    item[key] = old[i][key]
        merged.append(item)
    return merged
