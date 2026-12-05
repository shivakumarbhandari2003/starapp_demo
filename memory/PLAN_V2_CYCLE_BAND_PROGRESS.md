# MAIN PLAN (StarApp 2.0): rating window inside the cycle, band criteria while setting goals, global band progress, admin Promote

> **STATUS: ALL PHASES 1-7 ARE BUILT (2026-12-05) AND VERIFIED; THE OWNER IS NOW TESTING THEM.** First recorded 2026-12-05; the owner's second and third messages (all open questions) are recorded the same day (sections 1b, 1c, 2). **The owner said "go" and then "do all, we will test at once": phases 3-7 were built in one pass. Anything the owner finds while testing goes into section 11 and is fixed.**
> The owner first said *store it as the main plan, do not implement it yet*, then said **"go"** (2026-12-05). Build phase by phase (section 7) and ask for the owner's OK after each phase.
> Companion data file: [BAND_CRITERIA_REFERENCE.md](BAND_CRITERIA_REFERENCE.md) (every number of the owner's PDF). The PDF is `StarApp_2.0_Cosmonaut_Goal_Criteria_Band_Role_Guide.docx.pdf` in the repo root.
> When something is decided, write it in section 11 and fix the sections above it. Keep this file true: a wrong plan is worse than none.

## 1. The owner's words (verbatim)

### 1a. First message (the requirements)

```text
* Guardian creates a cycle of 6 month -> in that a review window should be there of 7 days for "SELF RATING and REPORTING MANAGER RATING."
* With Cycle start  date and end date same for guardian and cosmonauts. When it ends in everywhere it should end.
* In the initial COSMONAUT window it should show their BAND PROGRESS globally, which should be carry forward across the band till they meet the criteria to move to NEXT BAND.
* If its new CYCLE for any band person, they SET their KPIs by seeing the CRITERIA of both CYCLES and BAND LEVEL.
* They set their LEARNING, EARNING and CONTRIBUTION goals seeing the both CRITERIAS.  and they set them according to the weightages.
* And all the KPIs are approved by their manager.
* Then at the end of the cycle, their reporting manager will verify, evaluate and says completes the GOALS. They receive the points.
* And at the end of the CYCLE a 7 Days window will be open for everyone to give SELF RATING and REPORTING MANAGER RATING for each cycle. and all the data will be showed in there and it should be saved per cycle to match the weightages according to the Band level per cycle.
* But the global progress should be saved, because a person will complete the cycle criteria for that cycle but all those goals will be similar and relevant and set by the people by seeing the criteria for Moving from one BAND to another BAND.
* So per cycle it should be saved all the data for monitoring all the people, and it should be updated in the GLOBAL PROGRESS BAR, so that to know how much progress is left to meet the CRITERIA for moving to next BAND until they MOVE.
* Once they Moved and the entire cycle will repeat.
```

### 1b. Second message (the owner's answers and decisions)

```text
when the guardian creates the cycle at the time only it should ask for self rating time window, and where the guardian will select the 7 days window, and on that day the RATEINg button should be enables in the Set goals sections, till then it should not be enables, and thesee changes edit and all can be done by admin only.

yes, from now on, the 7 window cycle should always come inside the cycle 6 months itself.

see criteria means, according to the band level, we will showing the the pdf content to the band level data, so they will see the proper criteria, based on that they will set their goals, so there should be an option so that they can see and set thier goals while setting the goals, to match to the criterias.

in the pdf for each band it shows this section, "Learning criteria (40%)
Minimum badges: Tech 4, Domain 4, Leadership 2 (10 total). Each badge must score 75% or more within the agreed timeline.
Period achievement = badges earned with 75%+ within time ÷ badges allocated"

means to move from band X to Band Y, they need to complete 10 badges , but according to the weightage of cycle which is 40% or 45%  where per cycle they will only complete 4 badges means 40 stars, but to move they should complete 10 stars, 
Like this the progress should move ok?

and the promoting, only admin will do it. at the end of the cycle. there should be a promote button, in the admin where they will decide.

yes 75% is same,

about the BU head we will discuss in future,

right now the 32 checkboxes should be there, they will select from the checkboxes itself.

and all the other things should be remain same, because even with the new things, and rules, we will be measuring all the cosmonauts in that same way only, like with the color progress bar,

now all the cycles should be closed as from now on we will implement a new one,

and remember the oldsaved data should be shown for all the cosmonauts as global progress bar to know hw mch they have reached.
```

### 1c. Third message (answers to the remaining questions, same day)

```text
1. We will decide the  window, and if we want as guardian we can move or update the date also, but should be withi the cycle itself.

rating should be in 1-5 for all 3 criterias which are Learning earning and contributon, in numbers only 1-5. and this rate is for cycle wise,

right now just over the learning badges,

yes the cycle should close by itself after the date,, and date can be extended by guardian also, like chnaging or edit option,

No not like that, button is in guardian hands, should show but only guardian can promote

we will pick,

yes, show as recommended, yes rename them, and remaining do the recommended
```

(How I mapped them to my questions is in section 9.)

### 1d. Already built before this plan (do not redo)

* **End Cycle** button + confirmation popup on the Guardian cycles page; *Save cycle* runs `finalize_and_close_cycle` (appraisals saved as `finalized`, cycle `closed`).
* **A closed cycle can never be started again** (`cycles.activate_cycle` refuses it; no Set Active button); it stays fully viewable.
* **State of the working DB on 2026-12-05:** `cycle_0` and `cycle_1` are both **`closed`** (so "all cycles closed" is already true; there is no active cycle until the Guardian creates a new one). Old history that exists: 29 earned badges by 18 cosmonauts (Tech 24, Domain 3, Business 2; every earned badge is of the person's own band), 36 completed timelines, 26 goals in `cycle_1`.

## 2. Decisions in plain words (the source of truth; D = decided by the owner)

| # | Decision |
|:-:|:---|
| D1 | **The 7-day rating window is chosen by the Guardian when the cycle is created** (the create-cycle dialog asks for it; it is part of saving a cycle). The Guardian picks the 7 days on the calendar. |
| D2 | **The window ALWAYS lies inside the 6-month cycle itself** (not after it). The date picker only offers windows that fit between the cycle's start and end dates. |
| D3 | **On the window's days the Rating button is enabled in the cosmonaut's *Set Goals* section; before (and after) it is disabled.** The same window covers the **reporting manager's rating** of their reports. |
| D4 | **Creating and editing the cycle and its window is admin (Guardian) only**, enforced on the server (`_GUARDIAN_ONLY_ACTIONS`). |
| D5 | **Band criteria are shown to the cosmonaut from the PDF, for their own band**, and **while setting goals there is an option to open the criteria next to the form** so the goals match them (weightages, learning minimums, Earning / Contribution KPIs, role priority). |
| D6 | **Global band-progress model:** 1 badge = **10 stars** (as today). To **move** from band X to the next the person must earn the band's mandatory badges (B1 12, B2 10, B3 8, B4 6, B5 5) = that many x 10 stars in total; a **cycle** only asks for the weightage share (B2: 40 % = 40 stars = 4 badges). The global bar fills with the badges earned across cycles until the minimum is met. (Details and numbers: section 4.) |
| D7 | **Promotion is done by the admin only, at the end of the cycle, with a Promote button** (the admin decides). |
| D8 | **Pass mark 75 % everywhere** (replaces the 70 % default). |
| D9 | **BU head / Revenue Index / Earning scoring: later.** Earning stays as it is today (a bar that shows 0 against the band target). |
| D10 | **Contribution stays the 32-task checkbox list** (the existing `contribution_catalog`); cosmonauts pick from the checkboxes. |
| D11 | **Everything else stays the same:** all cosmonauts keep being measured as today (red -> green star bars per cycle, KRA weightages, reviewer extra stars, appraisal, manager approval, Direct Reports, Dashboard). |
| D12 | **All cycles are closed; the new rules start with a new cycle.** |
| D13 | **Old saved data feeds the global progress bar** for every cosmonaut from the start, so they see how much they have already reached. |
| D14 | **The Guardian decides the rating window's dates and may move / update them at any time, but the window must always stay inside the cycle.** (Window = 7 days.) |
| D15 | **Rating = three whole numbers 1-5: Learning, Earning, Contribution. Numbers only (no comment field). One rating per person per cycle** from the person (self) and one from the reporting manager. |
| D16 | **The global progress bar covers the Learning badges only for now** (Earning and Contribution keep their per-cycle bars). |
| D17 | **A cycle closes by itself after its end date.** The Guardian can **change / extend the end date** (an edit option), but only while the cycle is not closed (closed is final). |
| D18 | **Promote: the button is always shown to the Guardian, there is no 100 % gate; only the Guardian can use it** (decides, with the person's global bar visible). |
| D19 | **The Guardian picks the cycle's start and end dates** (no fixed length: the dialog pre-fills +6 months, the Guardian may change it). |
| D20 | **Learning goals stay free text; the criteria viewer shows the cycle's badge share (e.g. B2: 4 badges = 40 stars).** |
| D21 | **Rename the bands to the PDF titles** (B1 Foundational / Trainee, B2 Applied / Associate, B3 Independent / Expert, B4 Advanced / Lead, B5 Expert / Architect, B6 Enterprise / Principal); codes B1-B6 stay. |
| D22 | **"Remaining: do the recommended"** = Business power counts as Domain; the Guardian authors the Leadership badges; "admin" = the Guardian role (`guardian_1` and `admin`); the contribution picker stays as it is (32 checkboxes + the 1-10 stepper); Promote takes effect as in section 5 / Phase 6 (immediately when no cycle is running, otherwise at the next cycle start) and restarts the bar at 0; B6 (top band) and the Guardian have no next band; ratings are locked after submit and the other side's rating stays hidden until the window ends; "not rated" never blocks closing.

## 3. What is in scope, what stays, what is deferred

* **IN:** window picked at cycle creation (inside the cycle) + Guardian-only edit of the window and of the end date; automatic close after the end date; Rating button in Set Goals (self rating, three numbers 1-5) and the manager's rating (same three numbers), enabled only in the window; the band criteria viewer inside Set Goals; the global band-progress bar (landing window + Dashboard + Guardian view) built from the old and the new data; the Guardian's Promote button; 75 % pass mark; band titles renamed; per-cycle frozen result.
* **STAYS (do not touch):** star bars and colours, `kra_weightages`, the 32-task contribution catalog, Earning at 0, appraisal (cosmo / reviewer score, tiers, hike), reviewer extra stars, manager approval flow, Direct Reports, Dashboard, closed-cycle read-only rule, closed cycles can never restart.
* **DEFERRED (owner: "future"):** BU head, Revenue Index, Earning scoring, client-outcome KRAs (OTD, CSAT, Value Realization), month-on-month RI entry, Green / Yellow / Red zones for Earning. The PDF text for them is already kept in BAND_CRITERIA_REFERENCE.md.

## 4. The global progress model (D6) with the real numbers

Unit: **1 earned badge = 10 stars** (`cycles.STARS_PER_BADGE = 10`, already used by the per-cycle Learning bar).

| Band | Mandatory badges to MOVE (Tech / Domain / Leadership) | Stars to move | Cycle Learning target (weightage) | Stars per cycle | Cycles at that pace |
|:-:|:-:|:-:|:-:|:-:|:-:|
| B1 | 12 (5 / 5 / 2) | 120 | 65 % | 65 (6.5 badges) | 2 |
| B2 | 10 (4 / 4 / 2) | 100 | 40 % | 40 (4 badges) | 3 |
| B3 | 8 (3 / 3 / 2) | 80 | 40 % | 40 (4 badges) | 2 |
| B4 | 6 (2 / 2 / 2) | 60 | 10 % | 10 (1 badge) | 6 |
| B5 | 5 (2 / 2 / 1) | 50 | 10 % | 10 (1 badge) | 5 |
| B6 | none (top band, Learning 0 %) | - | 0 % | 0 | - |

How the bar moves (D6 + D16, confirmed by the owner):
* **Global bar = earned badges of the person's CURRENT band, from ANY cycle, counted per Power (Tech / Domain / Leadership) up to that Power's minimum, divided by the band's total minimum.** B2 example: 4 Tech + 4 Domain + 2 Leadership = 10; an 11th Tech badge adds nothing. 6 of 10 earned = 60 % = 60 of 100 stars.
* The **per-cycle bar is unchanged** (earned badges x 10 against the band's weightage stars, red -> green, extra stars shown above target). A cycle can deliver more badges than its target; they all count towards the global bar.
* A badge earned at a lower band never counts for a higher band (the PDF rule); the person is mapped only to badges of their own band, so history already satisfies this (checked: every earned badge in the DB is of the owner's band).
* **After a promotion the bar restarts at 0 for the new band**; the old band's progress stays as history. Promotion is by the Guardian (D7, D18); the bar shows how far the person is, it never promotes by itself, and the Guardian may promote whoever they decide to (no gate).
* **Backfill (D13):** the bar is *derived* from the earned-badge history (Guardian-approved marksheets / completed timelines, any closed or open cycle) + the date of the last band move, so every cosmonaut's old data counts from day one; each closed cycle also stores a frozen snapshot (section 8). Today that is 29 earned badges for 18 people (Tech 24, Domain 3, **Business 2** - counted as Domain, D22; **no Leadership badge exists yet**, so every Leadership counter starts at 0 / minimum).
* **Heads-up on pace:** at the weightage pace B4 needs 6 cycles and B5 5 cycles (their Learning share is 1 badge a cycle). A person can go faster by earning more badges in a cycle because the global bar counts them all.

## 5. Target flow (proposed, with the decisions applied)

```text
GUARDIAN (admin) creates a cycle: name, id, start, end (6 months) + RATING WINDOW (7 days, picked on the calendar, inside the cycle)   [D1 D2 D4]
   |  edit of the cycle / window: Guardian only, on the server
   v
cycle ACTIVE (a new cycle; the old ones are closed)
   COSMONAUT opens the app: landing window shows the GLOBAL BAND PROGRESS bar (carried across cycles)             [D6 D13]
   SET GOALS: Learning (free text) / Earning / Contribution by the band's weightages, with the band CRITERIA open beside the form [D5 D20]
              Contribution = tick from the 32 checkboxes [D10]; manager approves every goal (as today)
   work: badges, projects, contribution tasks; the manager accepts the work (as today) and the points are paid
   |
   v  the 7 window days (inside the cycle)
   Set Goals -> RATING button ENABLED (disabled before and after) -> SELF RATING (Learning, Earning, Contribution: 1-5 each); the reporting manager gives the MANAGER RATING (same three) [D3 D15]
   |
   v  cycle end date passes (same for everybody): the cycle CLOSES BY ITSELF [D17]; before that the Guardian may extend / change the end date
   cycle CLOSED -> frozen per-cycle result (that band's weightages, achievements, ratings) saved; global progress updated
   |
   v  at the end of the cycle
   GUARDIAN: PROMOTE button always shown per person (with the global bar beside it); only the Guardian can use it -> band changes, bar restarts, next cycle repeats   [D7 D18]
```

## 6. Today vs the plan (verified in the code / DB, 2026-12-05)

Legend: **OK** exists and fits · **CHANGE** exists, must change · **NEW** does not exist.

| Item | Today | Verdict | Where |
|:---|:---|:-:|:---|
| Rating window asked at cycle creation | `render_create_cycle_modal` asks only name, id, two dates; `schedule_cycle` stores no window. | NEW | `views_guardian.render_create_cycle_modal`, `cycles.schedule_cycle`, `app.py` `save_cycle`, `performance_cycles` (+2 columns) |
| Window must lie inside the cycle; Guardian can move it (D14) | No window; there is **no edit-cycle action at all** (a cycle can only be created, started, ended). | NEW | new Guardian-only action (e.g. `edit_cycle_window`) in `app.py` + `_GUARDIAN_ONLY_ACTIONS`; validation in `cycles.py` |
| Rating button in Set Goals, enabled only in the window (three numbers 1-5, D15) | No ratings of any kind. Set Goals = `c_goals` (`views_cosmonaut.render_cosmonaut_goals`). | NEW | `render_cosmonaut_goals` (+ button state from IST date), new rating dialog + actions, `cycle_ratings` table, `bridge.js` if needed |
| Manager rating (same three numbers) | No. Managers act in `c_reportees` (`render_direct_reports`). | NEW | `render_direct_reports` (button in the same window), same table |
| Criteria shown while setting goals | Set Goals shows no band criteria. | NEW | band criteria as data (from BAND_CRITERIA_REFERENCE) + a viewer panel / modal in `render_cosmonaut_goals`; `css .gl-*` |
| 32 contribution checkboxes | Picker modal: tick = select, stepper 1-10 (`contribution_picker`). Owner: the 32 checkboxes stay. | **OK** (unchanged, D22) | `views_cosmonaut` picker, `contribution_catalog` |
| Global band progress | **Nothing.** Dashboard and stars are per cycle. | NEW | new `starapp/band_progress.py` (pure + one bulk query), `views_band_progress.py`, hook on the landing page (`views_capabilities.render_badges_page`) and `views_dashboard`; Guardian view |
| Backfill of old data | Earned-badge history is complete in the DB (see 1c). | NEW (derived, no migration of rows) | `band_progress.py` reads `assessment_marksheets` / `badge_timelines` |
| Band minimums (Tech / Domain / Leadership per band) | Only in the PDF. | NEW data | new table / constants seeded from BAND_CRITERIA_REFERENCE (min badges per power per band) |
| Promote button (Guardian) | Promotion is only a *recommendation* (`composite >= 85` and 1 badge -> `recommended_promotion_band`), applied silently when the next cycle enrols people (`cycles._enroll_members`). | CHANGE | new Guardian-only `promote_cosmonaut` (+ confirm modal showing the global bar) on the cycles page candidate table, **button always shown, no 100 % gate (D18)**; `band_moves` history; `_enroll_members` must use the real band; the old composite-based recommendation is hidden (it must not move anybody) |
| 75 % pass mark | Default 70 % (`badges.passing_percentage`, reviewer Give Badge, Guardian Earn Badge). | CHANGE | `models.Badge`, DB default + backfill, `execute_submit_evaluation`, RULES 3 / 4, tests, seed |
| Automatic close after the end date + Guardian can change the end date | None: an active cycle stays active past its end date until End Cycle; no edit-cycle action exists. App already has the sweep pattern (`_expire_overdue_mapping_requests`, `_expire_overdue_badge_reviews`). | NEW (D17) | sweep in `app.py` + `cycles.py` (same finalisation as *Save cycle*), IST; new Guardian-only edit action for the end date (not for a closed cycle) |
| Per-cycle frozen result | Appraisals + `star_events` exist; no frozen band result / ratings. | NEW | `cycle_results`, written in `cycles.finalize_and_close_cycle` |
| Star bars / weightages / catalog / Earning 0 / appraisal / reviewer stars / manager approval | Built. | **OK, unchanged (D11)** | - |
| Closed cycles immutable, never restart; End Cycle popup | Built 2026-12-05. | **OK** | `cycles.activate_cycle`, `render_cycle_end_confirm_modal` |

## 7. Work breakdown (phases; every phase ends with tests + docs + bundle, per CLAUDE.md; none started)

**Phase 1 - Rules and data (small, foundation). [BUILT 2026-12-05]** 75 % pass mark everywhere (default + backfill + rules + tests). Band criteria as data: per band the mandatory badges per Power (and the PDF criteria text for the viewer). `performance_cycles` gets the rating-window start / end columns. **Band titles renamed (D21): `mapping_data.BANDS` (`title` / `level`), the `bands` table rows of the live DB (seeded by `database.py` with `INSERT OR REPLACE INTO bands`, so a data fix is needed for the existing file), every place a title is shown, tests that assert the old names.** `memory/DATABASE.md` + ER diagram.

**Phase 2 - Cycle creation, window, end-date edit, automatic close (D1 D2 D4 D14 D17 D19). [BUILT 2026-12-05]** Create-cycle dialog: start / end date (pre-filled +6 months, the Guardian may change them) and the 7-day window picked on the glass calendar, limited to inside the cycle; the cycle cannot be saved without a valid window; server validates. New Guardian-only edit action: move the window (always inside the cycle) and change / extend the end date (never for a closed cycle; the end date cannot go before today or before the window's last day). Window + end date shown on the Guardian cycles page and read-only to cosmonauts. Automatic close: a sweep at the top of `handle_event` closes a cycle the day after its end date (IST), running the same finalisation as *Save cycle* (appraisals, notifications, frozen result).

**Phase 3 - Criteria beside the goals (D5). [BUILT 2026-12-05]** In Set Goals a *View criteria* option opens the person's band criteria (weightages, learning minimums, Earning / Contribution KPIs, role priority from their track SD / SE / AIE) next to the form so the goals can be matched; no schema change.

**Phase 4 - Ratings (D3 D15). [BUILT 2026-12-05]** `cycle_ratings`: per cycle, per person and rater (self / manager) three whole numbers 1-5 (Learning, Earning, Contribution), no comment; self rating from Set Goals and manager rating from Direct Reports, both enabled only on the window days (IST, enforced on the server, not only by the button state); locked after submit; the other side's rating hidden until the window ends; Guardian sees who has rated; not rated never blocks anything.

**Phase 5 - Global band progress (D6 D13 D16). [BUILT 2026-12-05]** `band_progress.py` derives the Learning-badge bar from the earned-badge history per Power (Business counts as Domain); landing-window card, Dashboard section, Guardian per-person view; per-cycle snapshot written at close (`cycle_results`).

**Phase 6 - Promote (D7 D18). [BUILT 2026-12-05]** Guardian-only Promote on the cycle's candidate table: the button is always shown (no 100 % gate) with the person's global bar next to it; a confirmation dialog repeats the bar and warns when the band minimum is not met but still lets the Guardian continue; writes `band_moves`, restarts the bar at 0, notifies the person. **Timing:** immediate when no cycle is running; if a cycle is running the move is saved as pending and applied when the next cycle starts (enrolment uses the new band). B6 and the Guardian have no Promote.

**Phase 7 - Hardening. [DONE 2026-12-05]** Tests (fake clock for the window, no sleeping tests), `scripts/e2e_full_lifecycle.py` + `e2e_data_integrity.py` extended, mobile sweep, performance (bulk queries, paginate), `?v=` + SW cache + the two asserts, `pack_py.py`, all `memory/` files, `scripts/gen_er_diagram.py`.

Order: 1 -> 2 -> (3 and 4 can overlap) -> 5 -> 6 -> 7. Phase 5 needs the 75 % rule (Phase 1) and the band minimums; Phase 6 needs Phase 5.

## 8. Draft data model (proposal, not final)

| Table | Purpose | Key columns |
|:---|:---|:---|
| `performance_cycles` (+ columns) | the window | `rating_start`, `rating_end` (dates, always inside start..end; the Guardian can edit both and `end_date`) |
| `band_criteria` (new, seeded) | per-band constants | band, mandatory Tech / Domain / Leadership badges, total, criteria text key (the weightages stay in `kra_weightages`) |
| `cycle_ratings` (new) | self + manager rating, per cycle | cycle, user, rater role (self / manager), rater id, `learning` / `earning` / `contribution` (integers 1-5), submitted_at; UNIQUE(cycle, user, rater role); locked after submit |
| `cycle_results` (new) | frozen per-cycle result | cycle, user, band, weights used, per-metric achievement, badges earned per Power in the cycle, ratings, locked_at |
| `band_moves` (new) | promotion history | user, from band, to band, decided by (Guardian), decided at, status (`applied` / `pending` until the next cycle starts), cycle |
| (derived, no table) global progress | live bar | earned badges of the current band per Power (from `assessment_marksheets` + `badge_timelines`) since the last `band_moves` row |

Rules to keep while building (RULES / PLAYBOOK): server enforces every rule; `INSERT ... ON CONFLICT DO UPDATE`, never `INSERT OR REPLACE` on cascade parents; ratings / results / moves append-only or locked; closed cycles immutable; times IST in the UI, UTC in storage; new org-wide actions in `_GUARDIAN_ONLY_ACTIONS`; flat glass UI; paginate; thousands of users (no N+1); `pack_py.py` after `starapp/*.py`; `?v=` bump after `css/` or `js/`.

## 9. Questions: ALL ANSWERED (2026-12-05) - nothing is open

| Q (asked) | Question | Answer | Recorded as |
|:-:|:---|:---|:-:|
| Q1 | Window details | The Guardian decides the window and may move / update it, always inside the cycle | D14 |
| Q2 | What is a rating | Three numbers 1-5 (Learning, Earning, Contribution), numbers only, per cycle; locked after submit, other side hidden until the window ends (recommended default) | D15, D22 |
| Q3 | Contribution picker | Unchanged: 32 checkboxes (recommended default) | D22 |
| Q4 | Global bar scope | Learning badges only for now | D16 |
| Q5 | "Business" power / Leadership badges | Business counts as Domain; the Guardian creates Leadership badges (recommended default) | D22 |
| Q6 | Automatic close at the end date | Yes, and the Guardian can change / extend the end date | D17 |
| Q7 | Promote rules | Button always shown, only the Guardian can promote, no 100 % gate; timing and restart per the recommended default | D18, D22 |
| Q8 | "Admin only" | The Guardian role (recommended default) | D22 |
| Q9 | Exactly 6 months | "We will pick": the Guardian picks the dates | D19 |
| Q10 | Learning goal text | Stays free text; the criteria viewer shows the badge share | D20 |
| Q11 | Band titles | Rename to the PDF titles | D21 |
| Q12 | Go | **Given 2026-12-05** ("go"): phases 1-2 built, then stop for the owner's OK before phase 3 | - |

Small details left to the implementer (follow the stated defaults, tell the owner afterwards if one matters): rating window = 7 days inclusive of the first day; the end date cannot be moved before today or before the window's last day; auto close happens the day after the end date at 00:00 IST (the end date itself is a working day); a closed cycle can no longer be edited (closed is final).

## 10. Risks and things that will bite

* **Content gates Learning:** there is no Leadership badge; B1-B5 need 41 mandatory badges in total (12+10+8+6+5), the DB has 22 badges (18 approved). The bar can only fill as the Guardian creates / retags badges (D22).
* **75 % changes stored outcomes:** `passing_percentage` of every badge, the Give Badge / Earn Badge rules, tests and seed - done in Phase 1, before the progress bar relies on it.
* **Promotion semantics change:** today `_enroll_members` quietly applies `recommended_promotion_band`; the Promote button must replace that (otherwise two mechanisms move bands).
* **Time-dependent code** (window days, auto close): all comparisons in IST, idempotent, tested with a fake clock.
* **Pace:** B4 / B5 take 6 / 5 cycles at the weightage pace (section 4) - make sure that is the intent.
* **Old data is mixed:** `Business` power, no Leadership, goals of `cycle_1` are free text; closed cycles are immutable, so nothing is rewritten, the bar is derived.
* **No active cycle now:** Set Goals and goal actions need an active cycle, so goal setting is paused until the Guardian creates the new cycle.

* **Auto close vs extension:** closing is final, so the Guardian must extend the end date *before* the day after the end date; the Guardian cycles page should warn a few days earlier (small banner, no new workflow).
* **Promote while a cycle is running:** the band must not change under a running cycle (targets and goals were set for the old band), hence the "pending until the next cycle starts" rule (D22, Phase 6).
* **Band rename touches seed + data:** `mapping_data.BANDS` seeds `bands` with `INSERT OR REPLACE`; the existing DB file needs the new titles written, and tests that assert the old names must change.

## 11. Decision log

| Date | Item | Decision | By |
|:---|:---|:---|:---|
| 2026-12-05 | End Cycle button + confirmation | Built: *Save cycle* finalises and closes | owner |
| 2026-12-05 | Closed cycle restart | Never; stays viewable | owner |
| 2026-12-05 | This plan | Main plan, not implemented | owner |
| 2026-12-05 | D1-D13 (section 2) | Window at cycle creation, inside the cycle, Rating button in Set Goals only in the window, admin-only edits, criteria viewer in Set Goals, global progress model (1 badge = 10 stars, band minimum to move), admin-only Promote, 75 % pass mark, BU head later, 32-checkbox catalog stays, everything else unchanged, all cycles closed, old data feeds the global bar | owner |
| 2026-12-05 | D14-D22 (section 2) | Window moved by the Guardian inside the cycle; ratings = three numbers 1-5 per cycle; global bar = Learning badges only; automatic close after the end date + Guardian can extend it; Promote button always shown, Guardian only, no gate; Guardian picks the dates; Learning goals free text; rename bands; remaining = recommended defaults | owner |
| 2026-12-05 | Go | Owner said "go": phases 1 and 2 built (75 % pass mark, renamed bands, band minimums, window at cycle creation, Edit Cycle, automatic close, window shown to cosmonauts) | owner |
| 2026-12-05 | Test | Owner said "do all, we will test at once": phases 3-7 built and verified (638 tests, e2e 112 / 208 / 57 / 122, phone sweep 0 problems) | owner |

## 12. Build log (what was actually built, and where it differs from the plan)

**Phase 1 (2026-12-05).** 75 % pass mark (`models.DEFAULT_PASS_MARK`; every hard-coded 70 / 35-of-50 in code, seed and `bridge.js` moved to 75 / 37.5; stored badges moved once by the schema-13 migration; marks already given untouched; all 29 earned badges were 86-95 %). Bands renamed (`mapping_data.BANDS` + the `bands` rows via a conditional UPDATE). `starapp/band_criteria.py` holds the mandatory badges per Power, `next_band`, `power_group` (Business counts as Domain), `stars_to_move`. `performance_cycles.rating_start / rating_end` added (schema version 13). **Deviation from section 8:** the band minimums are a **Python module, not a `band_criteria` table** - they are static reference data from the PDF, a table would only duplicate them and add a table to every doc / ER diagram / table-count test; the progress bar (phase 5) reads the module. Also: `starapp/clock.py` + `STARAPP_FAKE_TODAY` so no test or e2e script depends on the real date (a seeded cycle ends 2026-12-31).

**Phase 2 (2026-12-05).** Create-cycle dialog asks the 7-day window (glass calendar limited to inside the cycle, pre-filled with the cycle's last 7 days, follows the cycle dates); the window is required and validated by the server (`check_rating_window`). **Edit Cycle** (Guardian only, `open_edit_cycle_modal` / `update_cycle`): move the window, extend / change the end date, start date only while upcoming, never on a closed cycle. Automatic close: `close_overdue_cycles` at the top of every `handle_event` (the day after the end date, IST, same finalisation as *Save cycle*). A cycle without a window cannot be started. Guardian cycles page shows the window, "Closes automatically after ..." and a reminder in the last 7 days; cosmonaut Set Goals shows the end date and where the window stands (the Rating BUTTON itself is phase 4). **Not done on purpose:** automatic *start* of an upcoming cycle at its start date (the owner only asked for automatic close).

**Verification:** 600 unit tests; e2e lifecycle 57 / guardian logic 112 / data integrity 122 / real browser 178 (16 new checks for the dialogs, calendar limits, saving, phone width) / phone sweep 0 problems. Two e2e scripts were already failing at `HEAD` (they looked for the gold badge on the Badges tab, but the landing tab is Capabilities) and were fixed; the data-integrity script now passes the window.

**Phases 3-7 (2026-12-05).** *Phase 3:* a **Band criteria** button in Set Goals opens a panel BESIDE the form (not a popup, so goals can be set while reading it); it follows the open section (Learning: weightage, this cycle's share in stars / badges, badges to move, the mandatory badges per Power, the role order of the person's track; Earning / Contribution: the band's KPIs with measure and share); data in `starapp/band_criteria.py`, view in `starapp/views_band.py`. *Phase 4:* `cycle_ratings` (three integers 1-5, UNIQUE per cycle / person / role, locked by `DO NOTHING`), `starapp/ratings.py` (all rules incl. visibility), the **Rating button** in Set Goals (disabled with the reason before and after the window, "Rate this cycle" on the 7 days, "Submitted and locked" after) and in Direct Reports ("Rate <name>"); the dialog shows the cycle's data (the three star gauges + badges earned) next to the scales; the Guardian sees "Ratings: self x of N, manager y of M" on the cycles page and, per person, "submitted" during the window and the numbers after it. People with nobody above them but the Guardian have the self rating only. *Phase 5:* `starapp/band_progress.py` (derived, one grouped query), the progress card on the Badges landing page (above the tabs) and the Dashboard, drawn with the same red-to-green star gauge, three Power chips and a message (all mandatory badges earned / promotion waiting); a per-cycle frozen result in `cycle_results` written when a cycle closes. *Phase 6:* a **Band progress** column with the **Promote** button in the Guardian's table of the latest cycle, the confirmation dialog (warns when badges are missing, says when it applies), `band_moves`, pending-until-next-cycle when a cycle runs, cancel for a waiting one; the appraisal's old recommended band no longer moves anybody. *Phase 7:* 38 new unit tests (`tests/test_band_progress_ratings_promote.py`), 48 new browser checks, docs, ER diagram, bundle, `?v=222` / SW cache v177.

**Where the build differs from the plan / what to know while testing.** (1) The criteria panel is inline beside the form, not a modal. (2) The rating dialog's "cycle data" is the live star gauges of that cycle, not a new report. (3) During the window the person sees only their own rating; the manager's appears when the window ends (and the same for the manager). (4) The Promote column appears only on the table of the **latest started cycle**, so an old cycle's table never offers it. (5) A closed cycle's ratings are read-only. (6) The Earning rating exists (1-5) although Earning is not scored yet (owner D9). (7) Not built, by decision: BU head / Revenue Index / Earning scoring (D9), a global bar for Earning and Contribution (D16), automatic cycle *start*.
