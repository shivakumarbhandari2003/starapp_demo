"""Band criteria of StarApp 2.0 (from the owner's PDF "Cosmonaut Goal Criteria - Band & Role Guide", transcribed in memory/BAND_CRITERIA_REFERENCE.md).

Single source for what is fixed per band:
* the band's level / title (the owner renamed the bands to the PDF's, 2026-12-05) and its proficiency sentence;
* the mandatory badges per Power (Tech / Domain / Leadership) a cosmonaut must earn to move to the next band;
* helpers for the global band-progress bar (a later phase) and the "next band" ladder.

The weightages (Learning / Earning / Contribution) are NOT here: they live in the table `kra_weightages` (seeded from `database.KRA_SEED`).
Nothing in this module touches the database."""
import re
from typing import Any, Dict, List, Optional, Tuple

POWERS = ("Tech", "Domain", "Leadership")

# a badge's Power is stored as free text; "Business" (an old extra power in the data) counts as Domain (owner decision D22, 2026-12-05)
POWER_ALIASES: Dict[str, str] = {"business": "Domain", "domain": "Domain", "tech": "Tech", "leadership": "Leadership"}

# band -> (level, title, proficiency sentence). Codes B1..B6 never change; CEO is outside the ladder.
BAND_LABELS: Dict[str, Dict[str, str]] = {
    "B1": {"level": "Foundational", "title": "Trainee", "proficiency": "Understand and demonstrate core skills with guidance."},
    "B2": {"level": "Applied", "title": "Associate", "proficiency": "Apply skills to defined problems with routine guidance."},
    "B3": {"level": "Independent", "title": "Expert", "proficiency": "Own varied work and solve non-routine problems."},
    "B4": {"level": "Advanced", "title": "Lead", "proficiency": "Lead complex workstreams and guide others."},
    "B5": {"level": "Expert", "title": "Architect", "proficiency": "Set direction, establish standards and influence strategic outcomes."},
    "B6": {"level": "Enterprise", "title": "Principal", "proficiency": "Own P&L, executive relationships and industry thought leadership."},
}

# band -> mandatory badges to MOVE to the next band, per Power. Each badge must score 75 % or more (the badge pass mark).
# A badge earned at one band never counts for a higher band. B6 has no Learning weightage: badges are optional, nothing is mandatory.
MIN_BADGES: Dict[str, Dict[str, int]] = {
    "B1": {"Tech": 5, "Domain": 5, "Leadership": 2},
    "B2": {"Tech": 4, "Domain": 4, "Leadership": 2},
    "B3": {"Tech": 3, "Domain": 3, "Leadership": 2},
    "B4": {"Tech": 2, "Domain": 2, "Leadership": 2},
    "B5": {"Tech": 2, "Domain": 2, "Leadership": 1},
    "B6": {"Tech": 0, "Domain": 0, "Leadership": 0},
}

BAND_LADDER: List[str] = ["B1", "B2", "B3", "B4", "B5", "B6"]
STARS_PER_BADGE = 10      # the same value as cycles.STARS_PER_BADGE: 1 earned badge = 10 points


def min_badges(band: str) -> Dict[str, int]:
    """{'Tech': n, 'Domain': n, 'Leadership': n} the band's mandatory badges (zeros for an unknown band / B6)."""
    return dict(MIN_BADGES.get(str(band or "").upper(), {p: 0 for p in POWERS}))


def total_min_badges(band: str) -> int:
    return sum(min_badges(band).values())


def stars_to_move(band: str) -> int:
    """Total stars (badges x 10) needed to move up from `band`; 0 when the band has no next band or no mandatory badges."""
    return total_min_badges(band) * STARS_PER_BADGE


def power_group(power: Optional[str]) -> str:
    """Tech / Domain / Leadership for a badge's free-text power ('' when it is none of them)."""
    return POWER_ALIASES.get(str(power or "").strip().lower(), "")


def next_band(band: str) -> str:
    """The band above `band` ('' for B6, CEO or an unknown code)."""
    b = str(band or "").upper()
    if b in BAND_LADDER:
        i = BAND_LADDER.index(b)
        return BAND_LADDER[i + 1] if i + 1 < len(BAND_LADDER) else ""
    return ""


# ----------------------------------------------------------------------------------------------------------------------------------------------
# Criteria text shown to the cosmonaut while setting goals (phase 3). Transcribed from the owner's PDF (memory/BAND_CRITERIA_REFERENCE.md).
# ----------------------------------------------------------------------------------------------------------------------------------------------

# Mandatory badge slots per band: (capability codes, Power, badge name). One row = ONE mandatory badge.
BADGE_SLOTS: Dict[str, List[Tuple[str, str, str]]] = {
    "B1": [("T1", "Tech", "Data & Machine Foundations"), ("T2", "Tech", "Reasoning Foundations"), ("T3", "Tech", "Action Foundations"),
           ("T4", "Tech", "Outcome Foundations"), ("T5", "Tech", "Trust Foundations"),
           ("C1", "Domain", "Business Foundations"), ("C2", "Domain", "Process Foundations"), ("C3", "Domain", "Data Foundations"),
           ("C4", "Domain", "Delivery Foundations"), ("C5", "Domain", "Growth Foundations"),
           ("L1", "Leadership", "Critical Thinking Foundations"), ("L2", "Leadership", "Creativity Foundations")],
    "B2": [("T1+T5", "Tech", "Data & Machine Foundations + Trust"), ("T2", "Tech", "Reasoning in Practice"), ("T3", "Tech", "Agentic Action Design"),
           ("T4", "Tech", "Intelligent Outcomes"),
           ("C1+C5", "Domain", "Business & Growth Context"), ("C2", "Domain", "Process & Performance"), ("C3", "Domain", "Data-to-Value"),
           ("C4", "Domain", "Delivery & Change"),
           ("L1+L2", "Leadership", "Problem Solving & Innovation"), ("L3+L4+L5", "Leadership", "Collaborative Communication & Character")],
    "B3": [("T1+T5", "Tech", "Responsible Data & Technology"), ("T2", "Tech", "Analytical Reasoning"), ("T3+T4", "Tech", "Agentic Systems & Outcomes"),
           ("C1+C5", "Domain", "Business & Growth Strategy"), ("C2+C4", "Domain", "Process, Risk & Delivery"), ("C3", "Domain", "Data-to-Decision Design"),
           ("L1+L2", "Leadership", "Critical Thinking & Creative Problem Solving"), ("L3+L4+L5", "Leadership", "Collaboration, Communication & Character")],
    "B4": [("T1+T2+T5", "Tech", "Architecture, Data & Responsible AI"), ("T3+T4", "Tech", "Agentic Products & Intelligent Outcomes"),
           ("C1+C2+C3", "Domain", "Business, Process & Data Value"), ("C4+C5", "Domain", "Delivery, Growth & Client Outcomes"),
           ("L1+L2", "Leadership", "Strategic Problem Solving & Innovation"), ("L3+L4+L5", "Leadership", "Cross-functional Leadership & Influence")],
    "B5": [("T1+T2+T5", "Tech", "Technology Strategy & Responsible Intelligence"), ("T3+T4", "Tech", "Agentic Transformation & Intelligent Outcomes"),
           ("C1+C2+C3", "Domain", "Business & Data Value Strategy"), ("C4+C5", "Domain", "Client Delivery & Growth Leadership"),
           ("L1+L2+L3+L4+L5", "Leadership", "Enterprise Influence & Leadership")],
    "B6": [],
}

# Role-based badge order (an alignment aid; it never removes a mandatory badge). Track codes are the app's: SD Solutions Designer, SE Systems Engineer, AIE AI Engineer.
ROLE_PRIORITY: Dict[Tuple[str, str], List[str]] = {
    ("B2", "SD"): ["C1+C5", "C2", "C3", "C4", "L1+L2", "L3+L4+L5"], ("B2", "SE"): ["T1+T5", "T3", "T4", "T2", "L3+L4+L5", "L1+L2"],
    ("B2", "AIE"): ["T2", "T3", "T4", "T1+T5", "L1+L2", "L3+L4+L5"],
    ("B3", "SD"): ["C1+C5", "C2+C4", "C3", "L1+L2", "L3+L4+L5"], ("B3", "SE"): ["T1+T5", "T3+T4", "T2", "L3+L4+L5", "L1+L2"],
    ("B3", "AIE"): ["T2", "T3+T4", "T1+T5", "L1+L2", "L3+L4+L5"],
    ("B4", "SD"): ["C1+C2+C3", "C4+C5", "L1+L2", "L3+L4+L5"], ("B4", "SE"): ["T1+T2+T5", "T3+T4", "L3+L4+L5", "L1+L2"],
    ("B4", "AIE"): ["T3+T4", "T1+T2+T5", "L1+L2", "L3+L4+L5"],
    ("B5", "SD"): ["C1+C2+C3", "C4+C5", "L1+L2+L3+L4+L5"], ("B5", "SE"): ["T1+T2+T5", "T3+T4", "L1+L2+L3+L4+L5"],
    ("B5", "AIE"): ["T3+T4", "T1+T2+T5", "L1+L2+L3+L4+L5"],
}

ROLE_NAMES: Dict[str, str] = {"SD": "Solutions Designer", "SE": "Systems Engineer", "AIE": "AI Engineer"}
ROLE_FOCUS: Dict[str, str] = {
    "SD": "Domain, then Leadership, then Tech: business problems, process, data-to-value, delivery, growth and client outcomes; critical thinking, creativity and stakeholder alignment.",
    "SE": "Tech, then Leadership, then Domain: architecture, cloud and network, data foundations, integrations, agents and actions, controls, reliability and security.",
    "AIE": "Tech, then Leadership, then Domain: data and machine foundations, analytical reasoning, agents, intelligent apps, human oversight, trust, evaluation and governance.",
}

# Earning KPIs per band: (KPI, measured by). Every KPI of a band carries the same share of the band's Earning weightage.
EARNING_KPIS: Dict[str, List[Tuple[str, str]]] = {
    "B1": [("Project tasks within timelines", "Task completion %, assessment scores, trainer feedback"),
           ("Support project documentation, testing or data preparation", "Quality review score from the reporting manager"),
           ("Achieve minimum billable utilization", "Utilization %"),
           ("Demonstrate proficiency in assigned core tools", "Internal technical assessment score"),
           ("Deliver error-free outputs per process standards", "Defect / rework %")],
    "B2": [("Deliver assigned modules independently within timelines", "Sprint / task completion and delivery quality"),
           ("Maintain client satisfaction on deliverables", "Client feedback score"),
           ("Improve productivity via automation / templates", "Number of improvements implemented"),
           ("Achieve target billable utilization", "Utilization %"),
           ("Contribute to documentation and reporting", "Quality audits and manager feedback")],
    "B3": [("Complete deliverables with high quality and timelines", "Delivery scorecard and defect rate"),
           ("Mentor assigned mentees within the project", "Mentee feedback and progress"),
           ("Identify 1-2 opportunities to onboard more resources / services", "BU Head and client feedback"),
           ("Ensure high client satisfaction and communication", "Client feedback score"),
           ("Improve efficiency via process optimization or automation", "Productivity improvement metrics")],
    "B4": [("Complete deliverables with quality and timelines", "Delivery success metrics and SLA adherence"),
           ("Drive account growth and upselling", "Revenue expansion or resources onboarded"),
           ("Maintain client relationships and stakeholders", "CSAT / NPS scores"),
           ("Lead delivery governance, risk and escalations", "Governance review outcomes")],
    "B5": [("Design scalable data / AI / cloud solutions", "Architecture review outcomes and client feedback"),
           ("Drive strategic technical decisions across projects", "Delivery success and governance approvals"),
           ("Support pre-sales, solutioning, proposals", "Proposals supported and conversion rate"),
           ("Improve profitability via technical optimization", "Cost optimization metrics"),
           ("Enable innovation and emerging tech adoption", "POCs / accelerators delivered")],
    "B6": [("Drive strategic growth and enterprise delivery excellence", "Revenue growth and strategic account success"),
           ("Build executive-level client relationships", "Client retention and CSAT / NPS"),
           ("Lead large-scale transformation programs", "Program success metrics"),
           ("Define org-wide delivery strategy and governance", "Operational KPIs and leadership reviews"),
           ("Drive profitability and market positioning", "Business performance metrics")],
}

CONTRIBUTION_KPIS: Dict[str, List[Tuple[str, str]]] = {
    "B1": [("Participate in knowledge-sharing sessions", "Minimum 2-3 sessions attended quarterly"),
           ("Support team initiatives, events, documentation", "Manager feedback"),
           ("Contribute to knowledge repositories or SOPs", "Number of contributions"),
           ("Participate in mock interviews or peer learning", "Participation records")],
    "B2": [("Conduct knowledge-sharing sessions", "Learner feedback and session count"),
           ("Participate in fresher / intermediate hiring interviews", "3-5 interviews per year"),
           ("Mentor junior trainees or interns", "Mentee feedback and progress"),
           ("Complete advanced certification aligned to business", "Certification completion"),
           ("Contribute reusable assets / accelerators", "Number of reusable assets")],
    "B3": [("Take interviews for freshers and experienced (0-3 yrs)", "5-10 interviews per year"),
           ("Mentor employees to certification", "Minimum 2 successful certifications"),
           ("Conduct internal technical / business sessions", "Learner feedback and session count"),
           ("Create reusable learning / documentation assets", "Number of assets published"),
           ("Support BU competency-building initiatives", "BU Head feedback")],
    "B4": [("Conduct interviews for mid-level and senior roles", "10-15 interviews annually"),
           ("Mentor Band 1-3 for progression and certifications", "Employee growth and certifications"),
           ("Conduct organization-wide capability sessions", "Feedback ratings and participation"),
           ("Build reusable frameworks and best practices", "Adoption across projects"),
           ("Contribute to competency and workforce planning", "Leadership feedback")],
    "B5": [("Mentor Leads / Experts on architecture", "Leadership feedback and mentee growth"),
           ("Conduct advanced workshops and architecture reviews", "Session feedback and participation"),
           ("Contribute to standards, frameworks, governance", "Adoption across teams"),
           ("Participate in senior hiring and panels", "Interview count and hiring quality"),
           ("Publish whitepapers, case studies, technical assets", "Published contributions")],
    "B6": [("Develop future leaders and succession pipelines", "Leadership readiness metrics"),
           ("Represent organization in industry forums", "External speaking engagements and branding impact"),
           ("Sponsor enterprise capability-building", "Adoption and business impact"),
           ("Lead strategic hiring and talent transformation", "Hiring quality and workforce readiness"),
           ("Publish thought leadership and frameworks", "Adoption and recognition")],
}

# Client-outcome KRAs the PDF adds for B4-B6
CLIENT_OUTCOME_KRAS = "OTD rate; Client Satisfaction score (target 70 %, bi-annual); Value Realization score"
GOAL_PATTERN = "Goal = Action + Intended outcome + Measure + Timeline + Evidence"


def slot_name(band: str, codes: str) -> str:
    """The badge name of a slot ('T1+T5' in B2 -> 'Data & Machine Foundations + Trust'); the codes themselves when unknown."""
    for c, _p, name in BADGE_SLOTS.get(str(band or "").upper(), []):
        if c == codes:
            return name
    return codes


def role_order(band: str, track: str) -> List[Tuple[str, str]]:
    """[(codes, badge name)] in the recommended order for a band and a track code (SD / SE / AIE); [] when the PDF has none (B1, B6, other tracks)."""
    return [(c, slot_name(band, c)) for c in ROLE_PRIORITY.get((str(band or "").upper(), str(track or "").upper()), [])]


def kpi_share(weight_pct: float, n_kpis: int) -> float:
    """Each KPI of a band carries the same share of that band's weightage (B1 Earning 30 % / 5 KPIs = 6.00 %)."""
    return round(float(weight_pct) / n_kpis, 2) if n_kpis else 0.0


# ---------------------------------------------------------------------------------------------------------------------------- the two halves of a year
# A band's mandatory badges are earned over ONE PERFORMANCE YEAR = two six-month cycles, so a cosmonaut sets half of them in each (owner, 2026-12-07). The year runs
# April-March and is named like "2026 - 2027": H1 = Apr-Sep, H2 = Oct-Mar. A cycle's half is read from its start month, so any cycle the Guardian saves lands in one of the two.
CYCLE_SLOTS: Dict[int, Tuple[str, str]] = {1: ("Apr", "Sep"), 2: ("Oct", "Mar")}
_H1_START_MONTHS = (4, 5, 6, 7, 8, 9)


def cycle_slot(start_date: str) -> int:
    """1 (H1) for a cycle that starts in Apr-Sep, 2 (H2) for one that starts in Oct-Mar (a bad date counts as H1)."""
    try:
        month = int(str(start_date)[5:7])
    except (TypeError, ValueError):
        return 1
    return 1 if month in _H1_START_MONTHS else 2


def cycle_slot_label(slot: int) -> str:
    slot = slot if slot in CYCLE_SLOTS else 1
    first, last = CYCLE_SLOTS[slot]
    return f"H{slot} \u00b7 {first}\u2013{last}"


def cycle_year_label(start_date: str) -> str:
    """The performance year a cycle belongs to, e.g. '2026 - 2027' for a cycle starting in Apr 2026 - Mar 2027 ('' for a bad date)."""
    try:
        y, m = int(str(start_date)[:4]), int(str(start_date)[5:7])
    except (TypeError, ValueError):
        return ""
    y = y if m >= 4 else y - 1
    return f"{y} - {y + 1}"


def cycle_place(cycle: Any) -> Tuple[str, int]:
    """(performance year, 1 or 2) of a saved cycle. It was created as H1 or H2 of a year, and stays there when its dates are moved:
    read from its code or name, from the start date only for cycles named otherwise."""
    for text in (getattr(cycle, "code", ""), getattr(cycle, "name", "")):
        m = re.search(r"(\d{4})\s*-\s*(\d{4})\W+H([12])\b", str(text or ""))
        if m:
            return f"{m.group(1)} - {m.group(2)}", int(m.group(3))
    start = getattr(cycle, "start_date", "")
    return cycle_year_label(start), cycle_slot(start)


def year_cycle_dates(label: str) -> Optional[Tuple[Tuple[str, str], Tuple[str, str]]]:
    """((H1 start, H1 end), (H2 start, H2 end)) of a year label like '2026 - 2027': 1 Apr - 30 Sep 2026 and 1 Oct 2026 - 31 Mar 2027. None when the label is not 'YYYY - YYYY+1'."""
    m = re.fullmatch(r"(\d{4})\s*-\s*(\d{4})", str(label or "").strip())
    if not m or int(m.group(1)) + 1 != int(m.group(2)):
        return None
    y = int(m.group(1))
    return (f"{y}-04-01", f"{y}-09-30"), (f"{y}-10-01", f"{y + 1}-03-31")


def split_badges(band: str, slot: int) -> Dict[str, int]:
    """The badges to set in cycle `slot` (1 or 2): each Power's minimum split 50/50. A Power with an odd minimum gives its extra badge to H1 the first time,
    to H2 the next time, and so on in the order Tech, Domain, Leadership, so the two cycles stay as equal as possible
    (B1 12 = 6 + 6: Tech 3 + 2, Domain 2 + 3, Leadership 1 + 1; B5 5 = 3 + 2: the only odd Power, Leadership, gives its extra badge to H1)."""
    need = min_badges(band)
    out: Dict[str, int] = {}
    extra_to_cycle_1 = True
    for p in POWERS:
        half, odd = divmod(need[p], 2)
        out[p] = half + (1 if odd and (extra_to_cycle_1 == (slot == 1)) else 0)
        if odd:
            extra_to_cycle_1 = not extra_to_cycle_1
    return out


def minimum_badges_text(band: str) -> str:
    """The PDF's sentence for a band's Learning criteria, e.g. 'Minimum badges: Tech 5, Domain 5, Leadership 2 (12 total). Each badge must score 75% or more within the agreed timeline.'"""
    need = min_badges(band)
    if not sum(need.values()):
        return "No Learning weightage at this band. Badges are optional."
    return (f"Minimum badges: Tech {need['Tech']}, Domain {need['Domain']}, Leadership {need['Leadership']} ({sum(need.values())} total). "
            "Each badge must score 75% or more within the agreed timeline.")
