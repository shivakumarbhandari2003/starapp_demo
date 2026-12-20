# Project Context

## 1. What StarApp is

A training-and-recognition platform for an engineering organisation. People sit in **bands B1…B6** (plus an Executive/CEO band) and
in **learning tracks**. Growth is measured through **badges**: a badge is a curriculum milestone (learning outcomes, topics, a practice
project, a pass threshold). Cadets earn badges by submitting a real project that a *higher-band colleague* assesses on a fixed
50-mark rubric and **recommends** on; the **Guardian decides** (the decision is locked and only the Guardian can revoke it). Badge results feed a **6-month performance cycle** that produces appraisal scores, tiers, hike % and promotion
recommendations.

## 2. Roles (people can hold several)

| Role id (`system_roles`) | UI name | What they do |
|:---|:---|:---|
| `guardian` | Guardian (admin, mentor, curriculum owner) | Creates badges (AI-assisted), maps cadets+reviewers, allots calendars, publishes/unpublishes, uploads learning materials, decides extensions, gives the **final** assessment, runs cycles & appraisals, broadcasts announcements. Sees every badge. |
| `badge_reviewer` | Badge Reviewer | Approves / returns a *proposed badge* of a lower band (Reviewer_Band > Badge_Band). Cannot review a badge they authored. |
| `project_reviewer` | Project Reviewer (shown as "Reviewer") | Accepts mapping invitations, writes & releases the **project brief** to mapped cadets (72 h after publish), assesses submissions on the rubric from the **Assessment** button on the Badge Review schedule and **recommends** Give Badge / Re-attempt / Reject. Marks lock after one submission per attempt. Never awards a badge. |
| `cosmonaut` | Cosmonaut (cadet / learner) | Sees allotted badges & roadmap, studies materials, opens the project **page** and submits deliverables (multi-attempt), requests deadline extensions, sees the marksheet (marks only) / leaderboard / profile. An earned badge shows in gold. |

Real counts in the committed DB (38 users): 36 cosmonauts, 30 badge reviewers, 30 project reviewers, 2 guardians (`guardian_1` Arjun Mehta – band CEO,
`admin` "Guardian Admin" – B6). A reviewer is *also* a cadet (dual role): the app is built around that. The `admin` account is **not** a cadet
(excluded from cohort counts by `get_all_cosmonauts()`).

Two portals, one codebase:
* **Guardian portal** — views `g_*` (the UI quality bar: icon rail, clean cards, SVG icons).
* **Cosmonaut portal** — views `c_*`, used by cadets *and* reviewers (reviewer pages: `c_requests`, `c_badge_review`, `c_badge_reviews`, `c_assessment_detail`; the old `c_assessments` queue/sidebar item was removed - ids from old links resolve to `c_badge_reviews`; the cosmonaut's project is its own page `c_project`).
* All user-visible times are **IST** (UTC+5:30); the database stores UTC.

## 3. Bands, tracks, cycles (committed data)

| Band | Level · title (renamed to the owner's PDF on 2026-12-05) | Experience | | Track code | Name |
|:-:|:---|:---|-|:-:|:---|
| B1 | Foundational · Trainee | 0–2 y | | `SD` | Solutions Designer |
| B2 | Applied · Associate | 2–4 y | | `AIE` | AI Engineer |
| B3 | Independent · Expert | 4–7 y | | `SE` | Systems Engineer |
| B4 | Advanced · Lead | 7–10 y | | `EXEC` | Executive Leadership |
| B5 | Expert · Architect | 10–14 y | | | |
| B6 | Enterprise · Principal | 14+ y | | | |
| CEO | Executive Council | 20+ y | | | |

Users per band: B1 7, B2–B6 6 each, CEO 1 (38). Cycles: `cycle_0` "Previous Cycle (Jan–Jun 2026)" **closed**, `cycle_1` "Cycle 1 (Jul–Dec 2026)" **active**
(`DEFAULT_CYCLE_ID = "cycle_1"`). Both have 38 enrollments; 36 finalized appraisals exist.

Snapshot of the committed `data/starapp.db` (git `HEAD` = `ccc3156`; it drifts as the owner uses the app, tests use their own seed): 13 badges (10 approved, 2 pending_review, 1 returned),
40 badge timelines (11 active, 29 completed), 25 submissions, 45 marksheets, 14 mapping requests, 12 band mappings, 9 reviewer project prompts, 3 deadline extensions.

## 4. Demo accounts / sign-in

* Username = email (e.g. `aarav.sharma@starapp.io`, cadet B1 `m_b1_1`; `rohan.deshmukh@starapp.io`, B2 `m_b2_1`; `arjun.mehta@starapp.io` guardian; `admin@starapp.io`).
* Seed passwords are **plaintext `123456789`** (known weakness, see backlog). The `?role=` shortcut and passwordless "quick-login" pills exist **only when `STARAPP_DEMO_MODE=true`**.
* User ids: cadets `m_b{band}_{n}` (e.g. `m_b3_4`), guardians `guardian_1`, `admin`.
* At login a user may select only a role they actually hold (`user_role_assignments`); anything else is rejected.

## 5. Glossary

| Term | Meaning |
|:---|:---|
| Cosmonaut | cadet / learner |
| Guardian | admin + mentor + curriculum owner (also the "Executive Council") |
| Badge | a curriculum milestone with outcomes, topics, project requirements, pass %, target band |
| Band mapping | Guardian's pairing "cadets of band X + reviewers (higher band) ↔ badge" (`band_mappings`, `mapping_requests`) |
| Allotment / timeline | per-cadet-per-badge calendar (`badge_timelines`): learning window, project window, submission deadline, review date |
| Project request / project | the mapped Reviewer sends a project = **Heading + Content** to their mapped Cosmonauts (`reviewer_project_prompts`; 72 h window from publish); only then can the Cosmonaut open the project page (`c_project`) and submit deliverables. The server action `request_project` still exists (legacy/tests) but no screen offers it any more |
| Marksheet | one graded attempt (`assessment_marksheets`): the reviewer's assessment + recommendation, then the Guardian's final decision. The cosmonaut sees ONE sheet: the latest evaluation (Guardian's once decided, else the reviewer's) |
| Recommendation | the reviewer's advice on a marksheet: `recommend_approve` / `recommend_resubmit` / `recommend_reject`, shown as Give Badge / Re-attempt / Reject |
| Revoke | only the Guardian can undo their saved decision on the latest attempt; the submission returns to `reviewer_assessed` |
| Mapping completed | `band_mappings.status = completed` once ALL mapped cosmonauts have earned the badge (each earned cosmonaut is "uncoupled" earlier) |
| Attempt | one submission try; retakes create a new row with `attempt_number + 1` (history is never overwritten) |
| Cycle | 6-month performance period; appraisals are computed per cycle |
| Cosmo score / Reviewer score / Composite | the two halves of the dual-role appraisal and their blend (see RULES_AND_CRITERIA §6) |
| Region | a named chunk of server-rendered HTML (sidebar, topbar, main) that the browser patches in place |
| Dispatch | `POST /api/v1/dispatch` — the single endpoint through which the UI performs actions |
| Demo mode | `STARAPP_DEMO_MODE=true`: convenience shortcuts that must be OFF for real users |

## 6. Repository map (what lives where)

| Path | Responsibility |
|:---|:---|
| `serve.py` | local launcher (uvicorn on 127.0.0.1:8000) |
| `backend/app/main.py` | FastAPI app, dispatch endpoint, signed sessions, middleware, static mounts |
| `backend/app/core/` | `config.py` (env), `security.py`, `permissions.py` (band/rubric rules), `dependencies.py` (auth/RBAC), `exceptions.py` |
| `backend/app/database/` | `connection.py` (PRAGMAs, health), `migrations.py` |
| `backend/app/features/<name>/` | REST modules `router / service / repository / schemas`: auth, users, bands, badges, reviews, allotments, submissions, evaluations, audit, cycles |
| `starapp/badge_json.py` | **Create Badge from JSON**: validates the pasted / uploaded badge JSON, maps it to power / capability / skill / topics / outcome and builds the structured badge (no outside service) |
| `starapp/app.py` | **`StarAppController`** — all UI actions, state, rendering orchestration (~6,000 lines) |
| `starapp/storage.py` | **`DataStore`** — in-memory cache + indexes over SQLite, memoisation |
| `starapp/database.py` | SQLite layer: DDL, `export_to_dict`, performance indexes, badge approval authorisation |
| `starapp/models.py` | dataclass-like models (`Badge`, `User`, `ProjectSubmission` lazy payloads …), `DEFAULT_HIKE_POLICY` |
| `starapp/cycles.py` | cycle creation/activation/closure + dual-role appraisal maths |
| `starapp/analytics.py` | cohort profiles, leaderboards, dashboard numbers (all computed from real data) |
| `starapp/assessment.py`, `roadmap.py` | rubric helpers; roadmap/prerequisite state (`completed / active / locked`) |
| `starapp/views_common.py`, `views_guardian.py`, `views_cosmonaut.py`, `views_badge_document.py` | HTML renderers, icon system (`iconize_html`), id→name humaniser, IST helpers (`format_ist`…), the shared marksheet (`render_standard_marksheet`) and recommendation helpers |
| `starapp/views_dashboard.py` | the Cosmonaut **Dashboard** (`c_insights`): `build_dashboard_data` + `render_cosmonaut_insights` (KPI tiles, badge journey donut, score by badge, goals and points, contribution by category, reviewer and manager sections) |
| `starapp/star_ui.py` | the star-metric drawing shared by the Guardian cycle table and the cosmonaut Dashboard: gauge (`star_cell`), `extra_stars_cell`, `star_color` |
| `starapp/clock.py`, `band_criteria.py`, `band_progress.py`, `ratings.py`, `views_band.py` | **StarApp 2.0:** `clock` = "today" in IST (`STARAPP_FAKE_TODAY` pins it for tests); `band_criteria` = the owner's PDF as data (bands, mandatory badges per Power, badge slots, Earning / Contribution KPIs, role order); `band_progress` = global progress, Promote, frozen cycle results; `ratings` = the 1-5 rating rules; `views_band` = criteria panel, progress card, rating dialog, Promote dialog / table cell |
| `starapp/pagination.py` | server-side list pagination |
| `starapp/repositories/` | small per-aggregate repository helpers |
| `starapp/seed_data.py`, `mapping_data.py`, `previous_cycle_seed.py` | seed catalogues/users and the closed previous cycle |
| `js/bridge.js` | browser bridge: dispatch, region patching (`updateRegions`), sidebar signature, modals, 24 h countdown ticker, glass date picker, Edit-Badge assignee helpers, decision list |
| `js/api.js` | REST client `window.StarAppAPI` |
| `js/starapp_bundle.js` | **generated** offline Pyodide bundle (32 modules + the embedded DB as base64; `scripts/pack_py.py`) — don't hand-edit; rebuild from a clean `data/starapp.db` |
| `css/` | design tokens (incl. the `--type-*` rem scale) + liquid-glass styles; versioned `?v=N` in `index.html`/`sw.js` (now 222 / SW cache v177) |
| `tests/` | 638 tests; always via `tests/run_tests.py` (goals: `test_cosmonaut_set_goals.py`, catalog: `test_contribution_catalog.py`, dashboard / points / ranking: `test_dashboard_and_points.py`) |
| `scripts/` | `pack_py.py`, `seed_previous_cycle.py`, `clear_*.py`, `verify_e2e_workflow.py`, **`e2e_guardian_logic.py`**, **`e2e_guardian_browser.py`** (+ `_miniws.py`, a stdlib websocket client for Chrome DevTools), **`e2e_full_lifecycle.py`** (whole cycle→badge→earn→revoke flow on a temp DB copy) |
| `ER diagram/`, `Star Registry Schema.html` | standalone schema viewers |
| `data/starapp.db` | **the** database (tracked) |
