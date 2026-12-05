# Band Criteria Reference (StarApp 2.0 - source: the owner's PDF)

> **Source:** `StarApp_2.0_Cosmonaut_Goal_Criteria_Band_Role_Guide.docx.pdf` (repo root, 17 pages), transcribed 2026-12-05.
> **Status:** REFERENCE DATA for the plan in [PLAN_V2_CYCLE_BAND_PROGRESS.md](PLAN_V2_CYCLE_BAND_PROGRESS.md). **Nothing here is implemented yet.** **Now in code as `starapp/band_criteria.py`** (criteria panel in Set Goals, band minimums of the global progress bar, 75 % pass mark). Earning KPIs / Revenue Index (section 3 and 5B) are postponed (D9).
> If this file and the PDF disagree, the PDF wins (re-read it, fix this file). Items marked **(inferred)** are not literally in the PDF.

## 1. Goal weightages by band (total 100 %)

| Band | Level / title (PDF) | Proficiency sentence | Learning | Earning | Contribution |
|:-:|:---|:---|:-:|:-:|:-:|
| B1 | Foundational (Trainee) | Understand and demonstrate core skills with guidance. | 65 % | 30 % | 5 % |
| B2 | Applied (Associate) | Apply skills to defined problems with routine guidance. | 40 % | 50 % | 10 % |
| B3 | Independent (Expert) | Own varied work and solve non-routine problems. | 40 % | 50 % | 10 % |
| B4 | Advanced (Lead) | Lead complex workstreams and guide others. | 10 % | 70 % | 20 % |
| B5 | Expert (Architect) | Set direction, establish standards and influence strategic outcomes. | 10 % | 70 % | 20 % |
| B6 | Enterprise (Principal) | Own P&L, executive relationships and industry thought leadership. | 0 % | 70 % | 30 % |

The table `kra_weightages` already holds exactly these nine-by-three numbers (checked against `data/starapp.db` on 2026-12-05). The band **titles** differ from the ones in the app today (`bands` table: Foundation Associate, Specialist, Senior Specialist, Lead Engineer, Principal Architect, Chief / Distinguished Fellow) - the owner decided on 2026-12-05 to **rename the bands to the PDF titles** (plan D21).

## 2. Learning criteria (badges)

* Every badge must score **>= 75 %** within the agreed timeline. **Learning achievement (period) = badges earned with 75 %+ within time / badges allocated.**
* Minimums are validated **separately for Tech, Domain and Leadership** (B1-B5). **A badge earned at one band does not satisfy a higher-band requirement.** B6: no Learning weightage, badges optional.

| Band | Tech | Domain | Leadership | Total mandatory |
|:-:|:-:|:-:|:-:|:-:|
| B1 | 5 | 5 | 2 | 12 |
| B2 | 4 | 4 | 2 | 10 |
| B3 | 3 | 3 | 2 | 8 |
| B4 | 2 | 2 | 2 | 6 |
| B5 | 2 | 2 | 1 | 5 |
| B6 | optional | optional | optional | 0 |

### 2.1 Taxonomy codes used by the PDF

| Power | Capability codes (from the PDF's B1 table; L3-L5 names **inferred** from the B2/B3 badge names) |
|:---|:---|
| Tech | T1 Data & Machine, T2 Reasoning, T3 Action, T4 Outcome, T5 Trust |
| Domain | C1 Business, C2 Process, C3 Data, C4 Delivery, C5 Growth |
| Leadership | L1 Critical Thinking, L2 Creativity, L3 Collaboration (inferred), L4 Communication (inferred), L5 Character (inferred) |

### 2.2 The mandatory badge slots of each band ("Power / Badge / Capabilities" table)

Each row = ONE mandatory badge covering the listed capability code(s).

**B1 (12 badges)**: Tech T1 Data & Machine Foundations · T2 Reasoning Foundations · T3 Action Foundations · T4 Outcome Foundations · T5 Trust Foundations · Domain C1 Business Foundations · C2 Process Foundations · C3 Data Foundations · C4 Delivery Foundations · C5 Growth Foundations · Leadership L1 Critical Thinking Foundations · L2 Creativity Foundations.

**B2 (10 badges)**: Tech T1+T5 Data & Machine Foundations + Trust · T2 Reasoning in Practice · T3 Agentic Action Design · T4 Intelligent Outcomes · Domain C1+C5 Business & Growth Context · C2 Process & Performance · C3 Data-to-Value · C4 Delivery & Change · Leadership L1+L2 Problem Solving & Innovation · L3+L4+L5 Collaborative Communication & Character.

**B3 (8 badges)**: Tech T1+T5 Responsible Data & Technology · T2 Analytical Reasoning · T3+T4 Agentic Systems & Outcomes · Domain C1+C5 Business & Growth Strategy · C2+C4 Process, Risk & Delivery · C3 Data-to-Decision Design · Leadership L1+L2 Critical Thinking & Creative Problem Solving · L3+L4+L5 Collaboration, Communication & Character.

**B4 (6 badges)**: Tech T1+T2+T5 Architecture, Data & Responsible AI · T3+T4 Agentic Products & Intelligent Outcomes · Domain C1+C2+C3 Business, Process & Data Value · C4+C5 Delivery, Growth & Client Outcomes · Leadership L1+L2 Strategic Problem Solving & Innovation · L3+L4+L5 Cross-functional Leadership & Influence.

**B5 (5 badges)**: Tech T1+T2+T5 Technology Strategy & Responsible Intelligence · T3+T4 Agentic Transformation & Intelligent Outcomes · Domain C1+C2+C3 Business & Data Value Strategy · C4+C5 Client Delivery & Growth Leadership · Leadership L1+L2+L3+L4+L5 Enterprise Influence & Leadership.

### 2.3 Role-based badge priority (an ALIGNMENT AID: it never removes a mandatory badge or changes weightages)

Roles = the learning tracks already in the app: **SD** Solution Designer (priority Domain -> Leadership -> Tech), **SE** System Engineer and **AIE** AI Engineer (both Tech -> Leadership -> Domain). B1: no priority list (role only guides examples). B6: role emphasis only, no badge sequence.
StarApp rule (PDF): *validate the full mandatory minimum by Power area first, then highlight Priority 1, then Priority 2 and 3; additional badges are optional (project / client / BU priorities).* (The PDF's priority lists name only part of the slots - e.g. the Solution Designer lists carry no Tech badge - the minimums still apply to every slot.)

| Band | Role | Recommended sequence (slot codes) |
|:-:|:-:|:---|
| B2 | SD | C1+C5 -> C2 -> C3 -> C4 -> L1+L2 -> L3+L4+L5 |
| B2 | SE | T1+T5 -> T3 -> T4 -> T2 -> L3+L4+L5 -> L1+L2 |
| B2 | AIE | T2 -> T3 -> T4 -> T1+T5 -> L1+L2 -> L3+L4+L5 |
| B3 | SD | C1+C5 -> C2+C4 -> C3 -> L1+L2 -> L3+L4+L5 |
| B3 | SE | T1+T5 -> T3+T4 -> T2 -> L3+L4+L5 -> L1+L2 |
| B3 | AIE | T2 -> T3+T4 -> T1+T5 -> L1+L2 -> L3+L4+L5 |
| B4 | SD | C1+C2+C3 -> C4+C5 -> L1+L2 -> L3+L4+L5 |
| B4 | SE | T1+T2+T5 -> T3+T4 -> L3+L4+L5 -> L1+L2 |
| B4 | AIE | T3+T4 -> T1+T2+T5 -> L1+L2 -> L3+L4+L5 |
| B5 | SD | C1+C2+C3 -> C4+C5 -> L (all five) |
| B5 | SE | T1+T2+T5 -> T3+T4 -> L (all five) |
| B5 | AIE | T3+T4 -> T1+T2+T5 -> L (all five) |

Role text (same for every band): **SE** - architecture, hardware / software, cloud and network, data foundations, system integrations, agents / actions, controls, reliability, security; leadership = structured problem solving, collaboration, communication, ownership, escalation. **AIE** - data and machine foundations, analytical reasoning, agents and orchestration, intelligent apps, HITL / HOTL, trust, evaluation, governance; leadership = critical thinking, experimentation, hypothesis-driven problem solving, responsible ownership. **SD** - business fundamentals, industry and customer context, process, data-to-value, delivery, growth, client outcomes; leadership = critical thinking, creativity, stakeholder alignment, facilitation, executive storytelling.

## 3. Earning KPIs (weight = share of the whole 100 %; measure = Revenue Index, see section 5)

| Band | KPIs | Weight each | KPI -> measured by |
|:-:|:-:|:-:|:---|
| B1 | 5 | 6.00 % | Project tasks within timelines -> task completion %, assessment scores, trainer feedback · Support project documentation, testing or data preparation -> quality review score from the reporting manager · Achieve minimum billable utilization -> utilization % · Demonstrate proficiency in assigned core tools -> internal technical assessment score · Deliver error-free outputs per process standards -> defect / rework % |
| B2 | 5 | 10.00 % | Deliver assigned modules independently within timelines -> sprint / task completion and delivery quality · Maintain client satisfaction on deliverables -> client feedback score · Improve productivity via automation / templates -> number of improvements implemented · Achieve target billable utilization -> utilization % · Contribute to documentation and reporting -> quality audits and manager feedback |
| B3 | 5 | 10.00 % | Complete deliverables with high quality and timelines -> delivery scorecard and defect rate · Mentor assigned mentees within the project -> mentee feedback and progress · Identify 1-2 opportunities to onboard more resources / services -> BU Head and client feedback · Ensure high client satisfaction and communication -> client feedback score · Improve efficiency via process optimization or automation -> productivity improvement metrics |
| B4 | 4 | 17.50 % | Complete deliverables with quality and timelines -> delivery success metrics and SLA adherence · Drive account growth and upselling -> revenue expansion or resources onboarded · Maintain client relationships and stakeholders -> CSAT / NPS · Lead delivery governance, risk and escalations -> governance review outcomes |
| B5 | 5 | 14.00 % | Design scalable data / AI / cloud solutions -> architecture review outcomes and client feedback · Drive strategic technical decisions across projects -> delivery success and governance approvals · Support pre-sales, solutioning, proposals -> proposals supported and conversion rate · Improve profitability via technical optimization -> cost optimization metrics · Enable innovation and emerging tech adoption -> POCs / accelerators delivered |
| B6 | 5 | 14.00 % | Drive strategic growth and enterprise delivery excellence -> revenue growth and strategic account success · Build executive-level client relationships -> client retention and CSAT / NPS · Lead large-scale transformation programs -> program success metrics · Define org-wide delivery strategy and governance -> operational KPIs and leadership reviews · Drive profitability and market positioning -> business performance metrics |

Arithmetic check: B1 5x6 = 30, B2/B3 5x10 = 50, B4 4x17.5 = 70, B5/B6 5x14 = 70. **Client-outcome KRAs for B4-B6 (extra, in the PDF footer):** OTD Rate; Client Satisfaction Score (target 70 %, bi-annual); Value Realization Score.

## 4. Contribution KPIs

| Band | KPIs | Weight each | KPI -> measured by |
|:-:|:-:|:-:|:---|
| B1 | 4 | 1.25 % | Participate in knowledge-sharing sessions -> min. 2-3 sessions attended quarterly · Support team initiatives, events, documentation -> manager feedback · Contribute to knowledge repositories or SOPs -> number of contributions · Participate in mock interviews or peer learning -> participation records |
| B2 | 5 | 2.00 % | Conduct knowledge-sharing sessions -> learner feedback and session count · Participate in fresher / intermediate hiring interviews -> 3-5 interviews per year · Mentor junior trainees or interns -> mentee feedback and progress · Complete advanced certification aligned to business -> certification completion · Contribute reusable assets / accelerators -> number of reusable assets |
| B3 | 5 | 2.00 % | Take interviews for freshers and experienced (0-3 yrs) -> 5-10 interviews per year · Mentor employees to certification -> min. 2 successful certifications · Conduct internal technical / business sessions -> learner feedback and session count · Create reusable learning / documentation assets -> number of assets published · Support BU competency-building initiatives -> BU Head feedback |
| B4 | 5 | 4.00 % | Conduct interviews for mid-level and senior roles -> 10-15 interviews annually · Mentor Band 1-3 for progression and certifications -> employee growth and certifications · Conduct organization-wide capability sessions -> feedback ratings and participation · Build reusable frameworks and best practices -> adoption across projects · Contribute to competency and workforce planning -> leadership feedback |
| B5 | 5 | 4.00 % | Mentor Leads / Experts on architecture -> leadership feedback and mentee growth · Conduct advanced workshops and architecture reviews -> session feedback and participation · Contribute to standards, frameworks, governance -> adoption across teams · Participate in senior hiring and panels -> interview count and hiring quality · Publish whitepapers, case studies, technical assets -> published contributions |
| B6 | 5 | 6.00 % | Develop future leaders and succession pipelines -> leadership readiness metrics · Represent organization in industry forums -> external speaking engagements and branding impact · Sponsor enterprise capability-building -> adoption and business impact · Lead strategic hiring and talent transformation -> hiring quality and workforce readiness · Publish thought leadership and frameworks -> adoption and recognition |

Arithmetic check: B1 4x1.25 = 5, B2/B3 5x2 = 10, B4/B5 5x4 = 20, B6 5x6 = 30. Contribution includes capacity-enablement, sales-enablement or cost-reduction activities (the three criteria of today's `contribution_catalog`, which is a different, flat list of 32 tasks - see the plan).

## 5. How success is measured (Green / Yellow-Amber / Red)

**A. Learning - badge by badge**

| Parameter | Green | Yellow / Amber | Red |
|:---|:---|:---|:---|
| Score (assessment / project) | 75 % or more | 50 % to 74 % | below 50 % |
| Time | completed within the agreed timeline and band-specific criteria | completed within the cycle and matched criteria; number of attempts shown | not completed within the cycle (multiple attempts) |

Across the period: average badge performance across score and time, same zones. Learning achievement = badges earned with score >= 75 % within the time criteria / badges allocated.

**B. Earning - Revenue Index (RI)** - `RI = Revenue / Cost`. **Revenue and Cost are entered by the BU Leader**; the cosmonaut shares evidence for the goals. Targets (x = monthly target, Cycle Average RI) are **set by the BU Leader** and must be configured and communicated before the cosmonaut commits to the goal. Month-on-month: RI above x = green, equal to x = yellow, below x = red. Across the period: actual average RI above / equal to / below the Cycle Average RI = green / yellow / red.

**C. Contribution - approved points.** Points are earned only when the task is completed, the intended outcome is demonstrated and the **Manager approves** it. Task-wise / month-on-month: >= 65 % of allocated points = green, 30 % to < 65 % = yellow, < 30 % = red. Across the period: cumulative achievement, same thresholds. **Achievement % = total approved points / total allocated contribution points x 100.**

| Band | B1 | B2 | B3 | B4 | B5 | B6 |
|:--|:-:|:-:|:-:|:-:|:-:|:-:|
| Allocated contribution points | 50 | 100 | 100 | 200 | 200 | 300 |

The PDF itself labels this allocation a **prototype assumption** ("Contribution weightage x 10, split equally across tasks"): *confirm the final allocation before configuring it*. **Owner decision 2026-12-05: for now the existing 32-task checkbox catalog stays and the per-cycle star bars stay as they are; BU head / Revenue Index / Earning scoring are postponed (plan D9, D10).**

**D. Goal-setting checklist before submission (the PDF's own)** - Organization / BU, role and band are correct · weightages match the band and total 100 % · B1-B5 meet Tech, Domain and Leadership minimums separately · Learning badges match the band (additional badges optional) · Earning target and Cycle Average RI supplied by the BU Leader · Contribution tasks have clear outcomes, allocated points and a manager approval path · each goal has a measure, timeline and evidence source · B4-B6 considered the client-outcome KRAs.

**Goal-writing pattern:** Goal = Action + Intended outcome + Measure + Timeline + Evidence. **Rule:** "agree targets with your BU Leader / Manager: do not invent Revenue Index or contribution-point targets."
