# StarApp — Project Memory (START HERE)

> **Audience:** any developer or AI assistant (Claude Code, Cursor, Copilot, ChatGPT, Gemini …) opening this repository on a new machine.
> **Purpose:** give you the *entire* project context — what it is, how it is built, the business rules, the logic, what was already done,
> what is left — without having to re-read 35,000 lines of code.
> **Last verified:** 2026-12-05 · branch `main` · **638 automated tests passing** + **499 end-to-end checks** (112 logic/DB + 208 real-browser + 57 full-lifecycle + 122 data-integrity, `scripts/e2e_*.py`) + the phone sweep (0 problems) · DB integrity `ok`, 46 tables + 1 view · asset `?v=222`, service-worker cache `starapp-runtime-cache-v177`.

> **MAIN PLAN (recorded 2026-12-05, NOT implemented):** [PLAN_V2_CYCLE_BAND_PROGRESS.md](PLAN_V2_CYCLE_BAND_PROGRESS.md) - 6-month cycles with a 7-day self / manager rating window, band-based KPIs, a global band-progress bar and band moves. Band data from the owner's PDF: [BAND_CRITERIA_REFERENCE.md](BAND_CRITERIA_REFERENCE.md). The owner has answered every open question (decisions D1-D22 in the plan's section 2); **do not implement any of it until the owner says "go"**, then build phase by phase with their OK after each.

## 0. 60-second summary

**StarApp** is an enterprise training & gamified badge-management platform.
A **Guardian** (admin / mentor) authors **badges** (curriculum milestones) per **band** (B1–B6), a higher-band **Reviewer** approves each badge,
the Guardian **maps** cadets + reviewers to the badge and **allots** a calendar timeline, the Reviewer writes a **project brief**, the
**Cosmonaut** (cadet) opens the project **page** and **submits** deliverables (PDF report + code + GitHub URL). The mapped Reviewer then
**assesses** them on a **50-mark rubric** from the *Assessment* button of the Badge Review schedule and only **recommends** (Give Badge / Re-attempt / Reject;
marks lock after one submission per attempt). The **Guardian decides**: Earn Badge (needs score ≥ the badge pass mark, default 75 % → **gold badge**),
Re-attempt or Reject (both let the cosmonaut start a new attempt = the loop restarts; attempts are append-only). The decision is saved, locked and
**revocable only by the Guardian** (back to "reviewer assessed"). A mapping is **completed only when every mapped cosmonaut has earned** the badge.
Alongside badges every cosmonaut sets **Learning, Earning and Contribution goals** (sidebar *Set Goals*): the **reporting manager** approves each goal, the cosmonaut completes it with a note + file, the manager accepts it and the goal pays **points** (10 for Learning / Earning, the Guardian's catalog points for a Contribution). Managers see their team under *Direct Reports* (B2-B6, connected-dot tree); the Guardian maintains the predefined contribution list and sees everybody's contribution ranking; the first sidebar item and landing page, *Dashboard*, shows every cosmonaut's KPIs, charts, goals / points and reviewer / manager sections (see LOGICS L). Every 6 months a **performance cycle** turns the results into an appraisal (score → tier → hike % / promotion). All times shown to users are **IST** (storage stays UTC).

**StarApp 2.0 (2026-12-05, plan `PLAN_V2_CYCLE_BAND_PROGRESS.md`, all phases built):** the Guardian creates a cycle WITH its 7-day **rating window** (inside the cycle) and can edit the window / extend the end date; a cycle **closes by itself** the day after its end date. In Set Goals a **Band criteria** panel (from the owner's PDF) sits beside the form and, on the window's days only, a **Rating** button lets the person (and their reporting manager) give three numbers 1-5 (Learning, Earning, Contribution), locked once sent, the other side hidden until the window ends. The first screen shows the **global band progress**: the band's mandatory badges (per Power, 75 %+), 1 badge = 10 stars, carried across cycles and built from the old data too. Only the Guardian **promotes** (button always shown; immediate when no cycle runs, otherwise at the next cycle start). Pass mark 75 %; bands renamed Trainee / Associate / Expert / Lead / Architect / Principal.

Stack: **Python 3.12/3.13 · FastAPI · SQLite (WAL) · vanilla JS** with a **server-rendered-HTML** UI engine (`starapp/`) and an optional
offline **Pyodide** bundle. One authoritative database: `data/starapp.db`.

## 1. Reading order (pick what you need)

| # | File | Read it when… |
|:-:|:---|:---|
| 1 | [AI_AGENT_PLAYBOOK.md](AI_AGENT_PLAYBOOK.md) | **Always first.** How to work here, hard rules, "never do X", checklists for common changes |
| 2 | [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) | You need the product, roles, users, seed data, glossary |
| 3 | [ARCHITECTURE.md](ARCHITECTURE.md) | You touch backend, controller, views, bridge.js, sessions or startup |
| 4 | [FLOWCHART.md](FLOWCHART.md) | You need the badge lifecycle, request/dispatch flow, cycle flow, state machines |
| 5 | [RULES_AND_CRITERIA.md](RULES_AND_CRITERIA.md) | You change anything business-related (bands, rubric, thresholds, authorisation, scoring) |
| 6 | [LOGICS.md](LOGICS.md) | You touch performance code: caching, indexes, lazy payloads, pagination, UI helpers, security internals |
| 7 | [DATABASE.md](DATABASE.md) | You touch SQL / tables / seed data |
| 8 | [WORK_DONE_AND_STATUS.md](WORK_DONE_AND_STATUS.md) | You want history, measured results, known limits and the backlog |
| 9 | [RUNBOOK.md](RUNBOOK.md) | Setting up a new machine, running, testing, env vars, troubleshooting |
| 10 | [DIAGRAMS.md](DIAGRAMS.md) | You want the **ER diagram** (interactive website `ER diagram/index.html`, all 53 tables, regenerate with `python scripts/gen_er_site.py`; the older static picture is `diagrams/starapp_er_diagram.png`) or the **sequence diagrams** (badge, mapping, project, assessment, goals, cycles, dispatch) |
| 11 | [PLAN_V2_CYCLE_BAND_PROGRESS.md](PLAN_V2_CYCLE_BAND_PROGRESS.md) | You are asked to work on cycles, ratings, KPIs / goals by band, band progress or band moves: the owner's **main plan** (requirements verbatim, today-vs-plan table, phases, data model, open questions). **Planned, not built** |
| 13 | [EARNING_INDEXES.md](EARNING_INDEXES.md) | You touch Earning (RI / QI / PI KPIs), the BU Heads, their Revenue Index page, timesheets or the Earning rollup |
| 12 | [BAND_CRITERIA_REFERENCE.md](BAND_CRITERIA_REFERENCE.md) | You need the band numbers of the owner's PDF: weightages, mandatory badge slots, Earning / Contribution KPIs with weights, success-measurement zones |

Change-by-change detail (previous logic → new logic → reason) lives in [WORK_DONE_AND_STATUS.md §6](WORK_DONE_AND_STATUS.md#6-change-log-append-here).
The old long-form Stage-1 log, `AGENTS.md` and `docs/` were deleted from the repo; [`../README.md`](../README.md) and `Report.md` are older overviews —
**this `memory/` folder wins on any conflict**.

## 2. The seven things that will bite you if you skip this file

1. **Run tests ONLY with `python tests/run_tests.py`.** Suites call `reset_to_seed()` which *wipes* the database they point at; the runner copies
   `data/starapp.db` to a temp dir first. Running `unittest`/`pytest` directly can destroy `data/starapp.db`.
2. **`data/starapp.db` is a tracked binary** and the single source of truth. Two people committing different versions = unresolvable conflict.
   Agree who owns DB changes; never commit it as a side effect of running the app/tests (check `git status data/` before every commit).
3. **Never `INSERT OR REPLACE`** into tables that have `ON DELETE CASCADE` children — it deletes the row first and cascades. Use
   `INSERT … ON CONFLICT(...) DO UPDATE`.
4. **The UI only hides things; the server must enforce.** Every org-wide action must be in `StarAppController._GUARDIAN_ONLY_ACTIONS`
   and every rule must be checked in Python, not just by omitting a button.
5. **After editing anything in `starapp/` run `python scripts/pack_py.py`** to rebuild `js/starapp_bundle.js` (offline/Pyodide copy; it also
   **embeds `data/starapp.db` as base64**), then run the tests. Running the app/e2e scripts modifies the tracked DB, so the commit-time order is:
   `git checkout data/starapp.db` **first**, then `python scripts/pack_py.py` (bundle built from the clean DB), then `git status data/` must be empty.
6. **After editing anything in `css/` or `js/` bump the `?v=N` query string** in `index.html` and `sw.js` (plus the asserts in
   `tests/test_backend_fullstack.py` and `tests/test_ui_remediation.py`; `Report.md` is not kept in sync any more). The server sends versioned assets with
   `Cache-Control: max-age=86400`, so without a bump browsers keep showing the old CSS/JS for up to a day (new markup then renders unstyled).
   Current value: **`v=222`**, service-worker cache `starapp-runtime-cache-v177`. Browsers also cache stylesheets: after a bump do a hard refresh (Ctrl+F5).
   `Report.md` and the root `README.md` still mention older versions / test counts: they are older overviews — **`memory/` wins**.
7. **Every time shown to a user is IST (UTC+5:30); storage stays UTC.** Format through `views_common.format_ist` / `ist_plain` / `to_ist` / `format_utc_stamp`
   (the last name is historical, it prints IST). Never print a raw UTC string or write "UTC" in the UI.

## 3. Maintaining this memory (everyone, human or AI)

* When you change behaviour, update the matching file here **in the same commit** and append an entry to
  [WORK_DONE_AND_STATUS.md §6 Change log](WORK_DONE_AND_STATUS.md#6-change-log-append-here) (date · area · previous logic · new logic · reason).
* Keep facts verifiable (file path, function, table). If you are unsure, say "unverified" — a wrong memory is worse than none.
* Do not store secrets, API keys or personal data in this folder.

## 4. Verification you can re-run (nothing here touches the real database)

| What | Command | Covers |
|:---|:---|:---|
| Unit / feature suite | `python tests/run_tests.py` | 638 tests on an isolated DB copy (2-5 min depending on disk load; `python tests/run_tests.py <file pattern>` runs only matching files, e.g. `test_band_progress*.py`); `tests/run_tests.py` pins "today" with `STARAPP_FAKE_TODAY=2026-12-05` (`starapp/clock.py`) |
| Guardian logic + DB end-to-end | `python scripts/e2e_guardian_logic.py` | 112 checks: every Guardian page renders; approval filters/search; mapping → 24 h requests → accept / expire / resend; calendar (3/5/7/Manual); detail page; Map + save; allotment cards; read-only Timeline; Edit Badge (cosmonauts, reviewer groups, dates, tamper-proof); publish; **reviewer badge review (card → structured page → edit → real badge → Guardian sees it → approve; 48-hour window ends -> badge kept as it is, read-only)**; submission → reviewer marks → Guardian final (retake + approve); Assessment Dashboard; every write re-read from the SQLite **file**; reload-from-DB; integrity + FK check |
| Full lifecycle end-to-end | `python scripts/e2e_full_lifecycle.py` | 57 checks on a throw-away DB copy (no server, no Chrome): cycle creation (`auto_close_previous=True`, because an active cycle must be closed first) → badge create → reviewer approve → publish → mapping (2 cosmonauts) → project sent → submissions → reviewer marks → Guardian decisions (one re-attempt loop, one **revoke**) → both earn → mapping `completed` → marksheet UI → persistence (separate sqlite connection + a fresh process) → integrity / FK / orphan checks → timing (every action < 400 ms, median render < 40 ms) and SQL-statement counts |
| Data integrity end-to-end | `python scripts/e2e_data_integrity.py` | 122 checks on a throw-away DB copy: the committed DB is consistent; Set Goals (create / approve / reject + resubmit / complete / accept / return), badge + project reviews and the star ledger (incl. revoke), a new cycle - each step read back from the SQLite file; the Guardian cycle table, popup, Contribution page, cosmonaut Dashboard (stars, KPIs, goal points), Set Goals and Direct Reports compared with numbers recomputed from raw SQL, in this process and in a fresh one; every page of every role renders without errors |
| Phone layout sweep | `python scripts/e2e_mobile_layout.py` | live server + headless Chrome in mobile emulation (390 x 844; env `SW`/`SH`): every Guardian / Cosmonaut / Reviewer page + project, assessment and review pages -> no horizontal overflow, hamburger drawer opens / closes (page tap, backdrop), 0 JS errors; screenshots go to a temp folder |
| Real-browser end-to-end | `python scripts/e2e_guardian_browser.py` | 208 checks: live FastAPI server on a temp DB + headless Chrome, **real clicks** through the sidebar, mapping lists, calendar, detail page, **Reviewer Review Requests card → full badge → edit → Apply (DB) → Guardian sees it**, allotment modals (glass date picker, add-cosmonaut dropdown, real form submit), assessment tree, marks sheet (decision buttons, no-scroll fit), Cosmonaut + Reviewer portal page sweep (sidebar brand, View Profile / Sign Out footer, no overflow), 1100 px overflow sweep, and zero JS/console errors |
