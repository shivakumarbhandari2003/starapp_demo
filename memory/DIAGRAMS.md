# Diagrams: ER (data) and sequence (behaviour)

Everything here is drawn from the **live schema** (`PRAGMA table_info` / `foreign_key_list` on `data/starapp.db`, 43 tables + the `employees` view, checked 2026-11-30) and from the **implemented flows** in `starapp/app.py`, `storage.py`, `database.py`, `cycles.py`. Action names in `monospace` are controller actions you can grep. The text version of the same flows is [FLOWCHART.md](FLOWCHART.md); the table-by-table notes are in [DATABASE.md](DATABASE.md); the rules behind the arrows are in [RULES_AND_CRITERIA.md](RULES_AND_CRITERIA.md).

Mermaid renders on GitHub, in the VS Code Markdown preview (with a Mermaid extension) and in any AI tool. A pre-rendered, searchable copy of each diagram is not stored on purpose: edit the text below and the picture follows.

---

# Part 1. Entity-relationship diagrams

## The interactive ER diagram website (current: all 53 tables, 68 foreign keys, 52 verified logical links)

Open **`ER diagram/index.html`** in a browser (double-click, no server needed, works offline). It is the up-to-date ER diagram of `data/starapp.db`: seven colour-coded domains, a card per table with its key columns (switch to *All* for every column), orthogonal crow's-foot lines routed through the gaps between cards by `js/er-route.js` (solid = declared foreign key, dashed = logical link that has no constraint; coloured by the child's domain; links from another domain into the shared tables `users` / `badges` / `bands` / `performance_cycles` are a tag on the column and a line on hover, *Lines: Smart*), row counts, hover tooltips on tables / columns / lines, click a table for the details drawer (columns, relations, indexes, `CREATE TABLE`), search (`/`), legend toggles, ApexCharts-style toolbar (zoom, selection zoom, pan, reset, download SVG / PNG / schema JSON), draggable cards (positions are remembered). Deep link: `ER diagram/index.html#users`.

* **Generated from the live schema:** after any table or column change run `python scripts/gen_er_site.py` (reads a temporary copy of the database; writes `ER diagram/js/schema-data.js`). `python scripts/gen_er_site.py --check` exits 1 when the file is out of date, and `tests/test_er_site.py` fails the same way. Table descriptions and the domain layout live in `scripts/gen_er_site.py` (`TABLE_INFO`, `DOMAINS`); a new table that is not placed there still appears, under "Other".
* **Logical links** (an id column that points at a table without a FOREIGN KEY) come from `LOGICAL_LINKS` and the id-by-convention map `INFERRED_COLUMNS`, and **each is checked against the data**: a link with even one orphan value is not drawn (for example `users.track_code` = `BU` is a label, not a track; `contribution_catalog.created_by` = `system` and `cosmonaut_goal_events.actor_id` = `auto` are labels, not users).
* The old 29-table mind map (a PostgreSQL design, not this database) is kept in `ER diagram/archive_29_table_mindmap/`.

## The static HD picture (older: 46 tables, before the Earning indexes)

![StarApp ER diagram](diagrams/starapp_er_diagram.png)

* **[diagrams/starapp_er_diagram.png](diagrams/starapp_er_diagram.png)**: 6944 x 6496 px, for slides, print and zooming. **[diagrams/starapp_er_diagram.svg](diagrams/starapp_er_diagram.svg)**: the same picture as vector (sharp at any zoom, text is searchable; open it in a browser).
* Five domain panels, one card per table with ALL its columns and types, PK / FK / LK badges, the target of each key written under the column (`-> table.column`, `cascade` when it is ON DELETE CASCADE), row counts, and crow's-foot lines for the 57 declared foreign keys plus 16 logical links (dashed). The other 25 logical references are written on their column instead of drawn (e.g. `cycle_id` on 17 tables).
* **It is generated from the live schema**: after any table or column change run `python scripts/gen_er_diagram.py` and commit the two files (the script reads a temporary copy of `data/starapp.db`, never the live file). The Mermaid diagrams below are the editable, text-based version.

**How to read the lines**

| Line | Meaning |
|:---|:---|
| solid `──` | a real `FOREIGN KEY` declared in SQLite (`foreign_keys=ON`) |
| dashed `┄┄` | a **logical** link by an id column that has **no** FK constraint (the app keeps it consistent, the database does not) |
| `||--o{` | one parent, zero or many children · `||--o|` one parent, at most one child |

Two things hold for every diagram: (1) **almost every workflow table has a `cycle_id`** (which 6-month performance cycle the row belongs to) that is a logical link to `performance_cycles`, drawn only where it matters; (2) `ON DELETE CASCADE` exists only on the child tables listed in [DATABASE.md §2](DATABASE.md): never `INSERT OR REPLACE` into their parents.

## 1.0 Overview: the core tables and how they hang together

Only the tables that carry the workflow are shown (no attributes). **`users` is also linked to nearly every table below by `cosmonaut_id`, `reviewer_id`, `manager_id` or `actor_id`; those lines are left out here so the picture stays readable** and are drawn in 1.1 to 1.4, which show every table with its key columns.

```mermaid
erDiagram
    bands ||--o{ users : "band"
    users ||--o{ badges : "creator / reviewer"
    bands ||--o{ badges : "target_band"
    badges ||--o{ badge_reviewer_assignments : "badge review 48 h"
    badges ||--o{ badge_review_events : "audit trail"
    badges ||..o{ band_mappings : "badge_id"
    bands ||..o{ mapping_requests : "band, reviewer invite 24 h"
    badges ||--o{ badge_timelines : "one per cosmonaut"
    badges ||..o{ reviewer_project_prompts : "project sent by reviewer"
    badges ||--o{ project_submissions : "attempts"
    project_submissions ||--o{ assessment_marksheets : "reviewer then guardian marks"
    badges ||--o{ deadline_extensions : "extension requests"
    badges ||--o{ learning_materials : "materials"
    performance_cycles ||--o{ cycle_enrollments : "who is in the cycle"
    performance_cycles ||--o{ cycle_performance_appraisals : "appraisal per cosmonaut"
    performance_cycles ||..o{ cosmonaut_goals : "cycle_id"
    users ||--o{ cosmonaut_goals : "cosmonaut / manager"
    cosmonaut_goals ||--o{ cosmonaut_goal_events : "audit trail"
    contribution_catalog ||..o{ cosmonaut_goals : "catalog_id"
    badge_reviewer_assignments ||..o{ star_events : "source_id, reviewer stars"
    bands ||..o| kra_weightages : "star split per band"
    users ||--o{ notifications : "recipient"
    users ||--o{ activity_events : "actor"
    users ||--o{ announcements : "author"
```

## 1.1 Identity, roles and taxonomy

```mermaid
erDiagram
    users ||--o{ user_role_assignments : "has roles"
    system_roles ||--o{ user_role_assignments : "role_id"
    system_roles ||--o{ role_permissions : "grants"
    permissions ||--o{ role_permissions : "permission_id"
    users ||--o| user_band_memberships : "one band + track"
    bands ||--o{ user_band_memberships : "band_code"
    learning_tracks ||--o{ user_band_memberships : "track_code"
    users ||--o| cosmonaut_profiles : "profile"
    users ||--o{ cosmonaut_profiles : "assigned_guardian_id"
    users ||--o{ employee_reporting : "manager_id"
    users ||--o{ employee_reporting : "employee_id"
    users ||..o{ users : "reporting_manager_id (self, no FK)"
    users ||--o| badge_reviewer_qualifications : "reviewer eligibility"
    bands ||--o{ badge_reviewer_qualifications : "min_band / max_band"
    users ||--o{ user_sessions : "REST login (cookie)"

    users {
        string id PK "m_b1_1, guardian_1, admin"
        string username
        string email
        string name
        string role
        string band "B1..B6, CEO"
        string track_code
        string reporting_manager_id "logical self link"
        string primary_role
        string status
        int is_demo
    }
    bands {
        string code PK "B1..B6, CEO"
        string name
        string level
        int order_idx
    }
    learning_tracks {
        string code PK "SD, AIE, SE, EXEC"
        string name
    }
    system_roles {
        string id PK "guardian, badge_reviewer, project_reviewer, cosmonaut"
        string name
    }
    permissions {
        string id PK
        string description
    }
    role_permissions {
        string role_id PK, FK
        string permission_id PK, FK
    }
    user_role_assignments {
        string user_id PK, FK
        string role_id PK, FK
        string assigned_at
    }
    user_band_memberships {
        string user_id PK, FK
        string band_code FK
        string track_code FK
    }
    cosmonaut_profiles {
        string user_id PK, FK
        string batch_name
        string assigned_guardian_id FK
    }
    employee_reporting {
        string manager_id PK, FK
        string employee_id PK, FK
        string manager_band
        string employee_band
    }
    badge_reviewer_qualifications {
        string user_id PK, FK
        string min_band FK
        string max_band FK
        int is_active
    }
    user_sessions {
        string id PK
        string user_id FK
        string expires_at
        string last_active_at
    }
```

## 1.2 Curriculum: badges, taxonomy and badge approval

```mermaid
erDiagram
    users ||--o{ badges : "creator_id"
    users ||--o{ badges : "assigned_reviewer_id"
    bands ||--o{ badges : "target_band"
    badges ||--o| badge_powers : "power"
    badges ||--o| badge_capabilities : "capability"
    badges ||--o| badge_skills : "skill"
    badges ||--o{ badge_prerequisites : "badge_id"
    badges ||--o{ badge_prerequisites : "prerequisite_badge_id"
    badges ||--o{ learning_materials : "materials"
    badges ||--o{ badge_reviewer_assignments : "badge review"
    users ||--o{ badge_reviewer_assignments : "reviewer_id"
    badges ||--o{ badge_review_events : "audit"
    users ||--o{ badge_review_events : "actor_id"
    users ||--o{ custom_capabilities : "created_by"
    users ||--o{ custom_skills : "created_by"
    badge_capabilities ||..o| custom_capabilities : "capability_name (by name)"
    badge_skills ||..o| custom_skills : "skill_name (by name)"

    badges {
        string id PK
        string code "B1-ARC-01"
        string title
        string target_band FK
        string workflow_status "pending_review / approved / returned"
        int is_published
        int is_allocated
        real passing_percentage "default 70"
        string creator_id FK
        string assigned_reviewer_id FK
        string assigned_cosmonaut_ids_json
        string learning_outcomes_json
        string learning_topics_json
        string prompt_json "structured project prompt"
        string published_at "starts the 72 h project window"
        string cycle_id "logical"
    }
    badge_powers {
        string badge_id PK, FK
        string power_name
    }
    badge_capabilities {
        string badge_id PK, FK
        string capability_name
        int is_custom
    }
    badge_skills {
        string badge_id PK, FK
        string skill_name
        int is_custom
    }
    badge_prerequisites {
        string badge_id PK, FK
        string prerequisite_badge_id PK, FK
    }
    learning_materials {
        string id PK
        string badge_id FK
        string topic
        string material_type "pdf / youtube"
        string url_or_data
    }
    badge_reviewer_assignments {
        string id PK
        string badge_id FK
        string reviewer_id FK
        string status "pending / approved / returned / cancelled / expired"
        string review_due_at "assigned + 48 h"
        string decided_at
    }
    badge_review_events {
        string id PK
        string badge_id FK
        string actor_id FK
        string event_type "created_for_review / edited / approved / returned / review_expired"
        string previous_status
        string new_status
    }
    custom_capabilities {
        string id PK
        string name
        string created_by FK
    }
    custom_skills {
        string id PK
        string name
        string capability_name
        string created_by FK
    }
```

## 1.3 Mapping, allotment and delivery (the badge-earning flow)

```mermaid
erDiagram
    bands ||--o{ band_mappings : "band"
    badges ||..o{ band_mappings : "badge_id (no FK)"
    bands ||..o{ mapping_requests : "band (no FK)"
    users ||--o{ mapping_requests : "reviewer_id"
    badges ||--o{ badge_timelines : "badge_id"
    users ||--o{ badge_timelines : "cosmonaut_id"
    users ||..o{ badge_timelines : "reviewer_id (no FK)"
    badges ||..o{ reviewer_project_prompts : "badge_id (no FK)"
    users ||--o{ reviewer_project_prompts : "reviewer_id"
    users ||..o{ reviewer_project_prompts : "cosmonaut_ids_json (list)"
    badges ||--o{ project_submissions : "badge_id"
    users ||--o{ project_submissions : "cosmonaut_id"
    project_submissions ||--o{ assessment_marksheets : "submission_id"
    badges ||--o{ assessment_marksheets : "badge_id"
    users ||--o{ assessment_marksheets : "cosmonaut_id"
    users ||--o{ assessment_marksheets : "reviewer_id"
    badges ||--o{ deadline_extensions : "badge_id"
    users ||--o{ deadline_extensions : "cosmonaut_id"
    announcements ||--o{ announcement_recipients : "recipients"
    announcements ||--o{ announcement_read_receipts : "read state"
    users ||--o{ announcement_recipients : "cosmonaut_id"
    users ||--o{ announcement_read_receipts : "cosmonaut_id"
    users ||--o{ announcements : "author_id"

    band_mappings {
        string id PK
        string band FK
        string badge_id "logical"
        string data_json "cosmonauts[], reviewers[], review_dates, completed_cosmonauts[], status"
        string cycle_id "logical"
    }
    mapping_requests {
        string id PK "req_band_badge_reviewer"
        string band
        string reviewer_id FK
        string status "pending / accepted / rejected"
        string data_json "expires_at (+24 h), expired, responded_at, cosmonaut_ids"
    }
    badge_timelines {
        string badge_id PK, FK
        string cosmonaut_id PK, FK
        string reviewer_id "logical"
        string status "active / reviewer_assessed / completed / retake_required"
        string learning_start_date
        string project_start_date
        string submission_deadline
        string review_date
        string expected_award_date
        string actual_award_date
        string review_window_json
    }
    reviewer_project_prompts {
        string id PK "proj_badge_reviewer_ms_uid or projreq_badge_cosmo"
        string badge_id "logical"
        string reviewer_id FK
        string cosmonaut_ids_json
        string title "the Heading"
        string description "the Content"
        string status "released / sent / draft / requested / fulfilled"
        string sent_at
    }
    project_submissions {
        string id PK
        string badge_id FK
        string cosmonaut_id FK
        int attempt_number "append-only"
        string status "pending / reviewer_assessed / approved / retake_required"
        string pdf_payload "base64, lazy loaded"
        string code_payload "base64, lazy loaded"
        string github_url
        string submitted_at
    }
    assessment_marksheets {
        string id PK "asm_rev_sub_n or asm_g_sub_n"
        string submission_id FK
        int attempt_number
        string badge_id FK
        string cosmonaut_id FK
        string reviewer_id FK
        string assessor_role "reviewer / guardian"
        string decision "recommend_approve / recommend_resubmit / recommend_reject / approve / resubmission_requested / rejected"
        real business_understanding "5 criteria x 10"
        real architecture_report
        real technical_knowledge
        real presentation
        real qa
        real total_marks "out of 50"
        real percentage
    }
    deadline_extensions {
        string id PK
        string badge_id FK
        string cosmonaut_id FK
        string current_deadline
        string proposed_deadline
        string status "pending / approved / rejected"
    }
    announcements {
        string id PK
        string title
        string author_id FK
        string target_type
        string expiry_date
    }
    announcement_recipients {
        string announcement_id PK, FK
        string cosmonaut_id PK, FK
    }
    announcement_read_receipts {
        string announcement_id PK, FK
        string cosmonaut_id PK, FK
        string read_at
    }
```

## 1.4 Cycles, appraisal, goals, stars and feeds

```mermaid
erDiagram
    performance_cycles ||--o{ cycle_enrollments : "enrols everyone active"
    users ||--o{ cycle_enrollments : "user_id"
    performance_cycles ||--o{ cycle_performance_appraisals : "per cycle"
    users ||--o{ cycle_performance_appraisals : "cosmonaut_id"
    performance_cycles ||..o| performance_cycles : "cloned_from_cycle_id"
    bands ||..o| kra_weightages : "band (no FK)"
    users ||--o{ cosmonaut_goals : "cosmonaut_id"
    users ||..o{ cosmonaut_goals : "manager_id (no FK)"
    performance_cycles ||..o{ cosmonaut_goals : "cycle_id (no FK)"
    users ||--o{ cycle_ratings : "person rated (self / manager)"
    performance_cycles ||..o{ cycle_ratings : "cycle_id (no FK)"
    users ||--o{ cycle_results : "frozen result per cycle"
    performance_cycles ||..o{ cycle_results : "cycle_id (no FK)"
    users ||--o{ band_moves : "promotion history"
    contribution_catalog ||..o{ cosmonaut_goals : "catalog_id (no FK)"
    cosmonaut_goals ||--o{ cosmonaut_goal_events : "goal_id"
    users ||--o{ star_events : "user_id = reviewer"
    badge_reviewer_assignments ||..o{ star_events : "source_id (badge review)"
    users ||--o{ notifications : "recipient_id"
    users ||--o{ activity_events : "actor_id"
    performance_cycles ||..o{ notifications : "cycle_id (no FK)"

    performance_cycles {
        string id PK
        string code
        string name
        string start_date
        string end_date
        string status "upcoming / active / evaluating / closed"
        string hike_policy_json "weights + slabs per cycle"
        string rating_start "first day of the 7-day rating window (inside the cycle)"
        string rating_end "last day of the window"
        string cloned_from_cycle_id "logical"
        string closed_at
    }
    cycle_enrollments {
        string id PK
        string cycle_id FK
        string user_id FK
        string cycle_role
        string band_code
        real base_salary
        string reporting_manager_id
    }
    cycle_performance_appraisals {
        string id PK
        string cycle_id FK
        string cosmonaut_id FK
        int badges_earned
        real cosmo_score
        real reviewer_score
        real composite_score
        string performance_tier
        real recommended_hike_pct
        real approved_hike_pct
        real bonus_amount
        string recommended_promotion_band
        string status "calculated / finalized"
    }
    kra_weightages {
        string band PK "logical to bands.code"
        int learning_pct
        int earning_pct
        int contribution_pct "the three sum to 100"
    }
    cosmonaut_goals {
        string id PK
        string cosmonaut_id FK
        string category "learning / earning / contribution"
        string title
        string target_date "= the active cycle end date"
        string status "pending / approved / rejected / in_review / accepted / returned"
        string manager_id "logical, = reporting manager"
        string catalog_id "logical"
        int point_value "10, or the catalog points snapshot"
        int points "paid when accepted"
        string proof_payload "data URL up to 5 MB, never in lists"
        string cycle_id "logical"
    }
    cosmonaut_goal_events {
        string id PK
        string goal_id FK
        string event "created / approved / rejected / resubmitted / completed / accepted / returned"
        string actor_id
        string note
        string at
    }
    contribution_catalog {
        string id PK "cc_001..cc_032"
        string criteria
        string name
        int points "1 to 50"
        int active
    }
    star_events {
        string id PK
        string user_id FK
        string kind "badge_review (5) / project_review (3)"
        string badge_id "logical"
        string cosmonaut_id "logical"
        string source_id "logical"
        int stars
        string cycle_id
    }
    cycle_ratings {
        string id PK
        string cycle_id "logical"
        string user_id FK "the person rated"
        string rater_role "self / manager"
        string rater_id
        int learning "1 to 5"
        int earning "1 to 5"
        int contribution "1 to 5"
    }
    cycle_results {
        string id PK
        string cycle_id "logical"
        string user_id FK
        string band
        int learning_pct "weights of the band"
        int learning_stars
        int badges_earned
        int progress_earned "global bar at close"
        string details_json "ratings, extra stars"
    }
    band_moves {
        string id PK
        string user_id FK
        string from_band
        string to_band
        string status "applied / pending / cancelled"
        string decided_by "Guardian"
    }
    notifications {
        string id PK
        string recipient_id FK
        string title
        string link_section
        int is_read
        string related_badge_id "logical"
    }
    activity_events {
        string id PK
        string actor_id FK
        string event_type "badge_awarded / guardian_decision_revoked / ..."
        string cosmonaut_id "logical"
        string badge_id "logical"
        string cycle_id
    }
```

### Not drawn (no relationships)
`schema_version` (migration stamp, 1 row). The `employees` view is a read model over `users` for the legacy REST API.

---

# Part 2. Sequence diagrams

Cast used in every diagram: **Guardian** (org-wide admin), **Badge Reviewer** (a person of a band above the badge's band, approves the badge itself), **Project Reviewer** (the reviewer *mapped* to a cosmonaut for a badge, band at least B2, sends the project and recommends marks), **Cosmonaut** (B1 to B6 learner), **Manager** (the cosmonaut's reporting manager, for goals). **App** = `StarAppController`, **Store** = the in-memory `DataStore` over SQLite. Every user click is one `POST /api/v1/dispatch` (see 2.9), so each arrow below is one action.

## 2.1 Badge creation and approval (48-hour review window)

```mermaid
sequenceDiagram
    autonumber
    actor G as Guardian
    participant App as StarAppController
    participant Store as Store / SQLite
    actor BR as Badge Reviewer

    G->>App: create_badge / save_generated_badge (the Guardian pastes / uploads the badge JSON, previews it with preview_badge_json, then saves)
    App->>Store: badges (workflow_status = pending_review, published 0, allocated 0)
    G->>App: send_badge_review_request
    App->>Store: badge_reviewer_assignments (pending, review_due_at = now + 48 h) + badge_review_events
    App-->>BR: notification "badge to review" (live countdown on the card)

    BR->>App: open_reviewer_badge_review
    opt reviewer edits the badge (only while pending_review, allowed reviewer, band above, not the author)
        BR->>App: toggle_reviewer_badge_edit, then save_reviewer_badge_edits
        App->>Store: update_badge_by_reviewer (needs title + at least 1 outcome) + event "edited"
        App-->>G: notification (status stays pending_review)
    end

    alt approve before the deadline
        BR->>App: approve_submitted_badge
        App->>App: authorize_badge_decision (assigned reviewer or guardian, Reviewer_Band > Badge_Band, never the author)
        App->>Store: badges.workflow_status = approved, assignment approved, event "approved"
        App->>Store: sync_star_events (+5 stars for the reviewer)
        App-->>G: notification "badge approved" (can now be mapped)
    else return with feedback
        BR->>App: return_submitted_badge
        App->>Store: workflow_status = returned, assignment returned, event "returned"
        App->>Store: sync_star_events (+5 stars, a decided review)
        App-->>G: notification, author edits and resubmits (back to pending_review)
    else no decision within 48 h
        Note over App,Store: _expire_overdue_badge_reviews runs at the top of EVERY handle_event
        App->>Store: assignment = expired, badge kept as is (edits stay), status ready_for_review, event "review_expired"
        App-->>G: notification to both sides - nothing is auto-approved
        G->>App: send_badge_review_request again (fresh 48 h)
    end
```

## 2.2 Mapping, reviewer invitation, allotment and publish

```mermaid
sequenceDiagram
    autonumber
    actor G as Guardian
    participant App as StarAppController
    participant Store as Store / SQLite
    actor PR as Project Reviewer
    actor C as Cosmonaut

    Note over G,App: only an approved badge can be mapped
    G->>App: save_band_mapping (band, badge, cosmonauts of that band, reviewers of higher bands, review window)
    App->>Store: band_mappings (data_json: cosmonauts[], reviewers[], review_dates)
    G->>App: send_mapping_requests
    App->>Store: mapping_requests (pending, expires_at = sent_at + 24 h)
    App-->>PR: notification + live 24 h countdown (no cosmonaut names shown yet)

    alt reviewer answers in time (only the addressed reviewer or a guardian)
        PR->>App: accept_mapping_request
        App->>Store: status = accepted, responded_at
        App-->>G: notification "accepted"
    else reviewer declines
        PR->>App: reject_mapping_request
        App->>Store: status = rejected
    else silence for 24 h
        Note over App,Store: _expire_overdue_mapping_requests sweep on every handle_event
        App->>Store: status = rejected + expired = true - a late accept is refused (even by a Guardian)
        G->>App: resend_mapping_request (fresh 24 h)
    end

    G->>App: save_allotment_timeline / execute_cosmonaut_mapping (g_allotment)
    App->>Store: badge_timelines per cosmonaut (status active, learning / project windows, submission_deadline, review_date)
    App->>Store: badges.is_allocated = 1, assigned_reviewer_id, assigned_cosmonaut_ids
    opt Edit Badge (only cosmonauts + the six timeline dates can change)
        G->>App: save_badge_form
        App->>Store: rewrite mapping / timelines, delete the timeline of a removed cosmonaut
    end
    G->>App: publish_badge (approved badge only)
    App->>Store: is_published = 1, published_at = now (starts the 72 h project window)
    App-->>PR: notification "publish: you have 72 h to send the project"
    App-->>C: the badge appears in Badges (Project Allocated, disabled until a project is sent)
```

## 2.3 Project creation and submission

```mermaid
sequenceDiagram
    autonumber
    actor PR as Project Reviewer
    participant App as StarAppController
    participant Store as Store / SQLite
    actor C as Cosmonaut
    actor G as Guardian

    PR->>App: open_create_reviewer_project_modal (pre-filled sample: Heading + Content)
    PR->>App: send_reviewer_project (title, content, cosmonaut_ids)
    App->>App: rules: heading required (max 200), content required (max 20,000), only the mapped reviewer or a guardian, only to cosmonauts mapped to this reviewer
    App->>Store: reviewer_project_prompts NEW row proj_badge_reviewer_ms_id (status released - one row per send)
    App-->>C: notification "Project received"

    loop every 6 s while a live page is open (sync_badge_reviews, answers "unchanged" when nothing moved)
        C->>App: sync_badge_reviews
        App-->>C: Project Allocated unlocks
    end

    opt needs more time
        C->>App: submit_extension_request (one pending at a time)
        App->>Store: deadline_extensions (pending)
        G->>App: approve / reject (guardian only)
        App->>Store: status + new submission_deadline on the timeline
    end

    C->>App: open_allocated_project_page (guard _allocated_project_denied)
    C->>App: submit_project_deliverable (PDF + code + https GitHub link)
    App->>App: checks: a project was SENT to me, prerequisites approved, badge allotted to me, not already earned, not awaiting the Guardian, size at most about 9 MB
    App->>Store: project_submissions NEW row (attempt_number = previous + 1 - edited in place only while the latest is pending)
    App-->>PR: notification - the Assessment button on the Badge Review schedule unlocks
```

## 2.4 Assessment, Guardian decision, retake loop and revoke

```mermaid
sequenceDiagram
    autonumber
    actor PR as Project Reviewer
    participant App as StarAppController
    participant Store as Store / SQLite
    actor G as Guardian
    actor C as Cosmonaut

    PR->>App: open_reviewer_assessment_page (c_assessment_detail)
    PR->>App: submit_reviewer_assessment (5 criteria x 10 = 50 marks + recommendation)
    App->>App: Give Badge is refused below the badge pass mark (default 70 %)
    App->>Store: assessment_marksheets asm_rev_sub_n (decision recommend_approve / recommend_resubmit / recommend_reject)
    App->>Store: submission.status = timeline.status = reviewer_assessed (marks LOCKED for this attempt)
    App-->>C: notification, marks visible on the Marksheet page at once
    App-->>G: notification "Reviewer Assessed" (Ready for Sign-off, marks pre-fill the Guardian rubric)

    G->>App: submit_guardian_final_assessment (pre-selected from the recommendation)
    alt Earn Badge (score at or above passing_percentage, else refused)
        App->>Store: marksheet asm_g_sub_n decision approve, submission approved, timeline completed + actual_award_date
        App->>Store: uncouple_cadet_badge_mapping (band_mappings.status = completed only when EVERY cosmonaut earned)
        App->>Store: activity "badge_awarded", sync_star_events (+3 stars for the reviewer)
        App-->>C: notification "Badge Earned", gold badge, counts toward the cycle appraisal
    else Re-attempt or Reject
        App->>Store: marksheet decision resubmission_requested / rejected
        App->>Store: submission + timeline = retake_required
        App-->>C: notification
        C->>App: submit_project_deliverable (attempt N + 1 = a NEW row - attempt N stays on record)
        Note over PR,C: back to 2.3 and 2.4 for the new attempt - the Assessment button was locked until it arrived
    end

    opt Guardian changes their mind (latest attempt only)
        G->>App: open_revoke_decision_confirm, then revoke_guardian_decision
        App->>Store: delete_assessment (the Guardian marksheet), submission back to reviewer_assessed, award date cleared
        App->>Store: recouple_cadet_badge_mapping (mapping completed becomes active), sync_star_events (the 3 stars disappear)
        App-->>C: notification (also the mapped reviewer) - activity "guardian_decision_revoked"
        Note over G,App: the Guardian can decide again - a second decision without revoking is refused
    end
```

## 2.5 Set Goals: cosmonaut, reporting manager and points

```mermaid
sequenceDiagram
    autonumber
    actor C as Cosmonaut
    participant App as StarAppController
    participant Store as Store / SQLite
    actor M as Reporting Manager

    C->>App: add_cosmonaut_goal (Learning / Earning, or Contribution picked from the active catalog entries, 1 to 10 times)
    App->>Store: resolve_goal_manager (users.reporting_manager_id read live from SQL)
    App->>Store: cosmonaut_goals (pending, cycle_id = ACTIVE cycle, target_date = cycle end, point_value 10 or the catalog points) + goal event "created"
    opt nobody above (Guardian, admin) or a Guardian-managed owner
        Note over App,Store: auto-approved (decided_by = auto)
    end

    alt manager approves
        M->>App: approve_cosmonaut_goal
        App->>Store: status = approved + event
    else manager rejects (reason required)
        M->>App: reject_cosmonaut_goal
        App->>Store: status = rejected, decision_note
        C->>App: resubmit_cosmonaut_goal (edit the SAME goal)
        App->>Store: status = pending
    end

    C->>App: goal_complete (completion note + proof file, up to about 5 MB data URL)
    App->>Store: status = in_review (accepted at once when there is no manager above)
    M->>App: open_goal_verify_modal (file viewed inline)
    alt manager accepts
        M->>App: accept_cosmonaut_goal
        App->>Store: status = accepted, points paid (10, or the catalog snapshot), evaluated_by / at
        App->>Store: goal event "accepted" (the goal is now immutable)
    else manager returns
        M->>App: return the goal with a note
        App->>Store: status = returned (evaluation_note), event "returned"
        C->>App: goal_complete again (redo, back to in_review)
    end
    Note over App,Store: every step appends a row to cosmonaut_goal_events (append-only audit)
```

## 2.6 Cycle, appraisal, star metrics and finalise

```mermaid
sequenceDiagram
    autonumber
    actor G as Guardian
    participant App as StarAppController
    participant Store as Store / SQLite
    actor P as Every person (cosmonaut / reviewer)

    G->>App: save_cycle (name, id, start date, end date - end after start - and the first day of the 7-day rating window, inside the cycle)
    App->>Store: performance_cycles (status upcoming - no enrolments, hidden from cosmonauts)
    G->>App: activate_cycle
    alt an open cycle has not reached its end date (IST)
        App-->>G: warning dialog - the Guardian presses Start anyway (confirmed = true)
    end
    App->>Store: previous open cycle finalised and closed (closed_at), exactly ONE active cycle
    App->>Store: cycle_enrollments for every active user (role, band, salary, manager)

    Note over App,Store: during the cycle every badge, review, goal and notification carries cycle_id - star_events are kept in step by sync_star_events

    Note over G,P: inside the cycle, on the 7 window days: self rating + manager rating (three numbers 1-5, locked)
    G->>App: calculate_cycle_appraisals
    App->>Store: read badges earned, marks, review tasks (cosmo_score x 0.70 + completion x 0.30 - reviewer_score - composite)
    App->>Store: cycle_performance_appraisals (tier, recommended hike %, promotion when composite is 85 or more and a badge is earned)
    opt star metrics (read-only dialog)
        G->>App: open_cycle_metrics_modal
        App->>Store: kra_weightages + accepted goal points + badges + star_events (two bulk queries, 25 rows a page)
    end
    G->>App: update_cycle_appraisal (approved hike %, bonus, remarks)
    G->>App: finalize_and_close_cycle (or automatically the day after the end date)
    App->>Store: appraisals finalized, cycle closed (read-only from now on), cycle_results frozen
    G->>App: promote_cosmonaut (Guardian only; now if no cycle runs, else pending until the next cycle starts)
    App->>Store: band_moves + users.band, the person's band progress restarts
    App-->>P: notification with the result
```

## 2.7 One badge, end to end (all actors on a single page)

```mermaid
sequenceDiagram
    autonumber
    actor G as Guardian
    actor BR as Badge Reviewer
    actor PR as Project Reviewer
    actor C as Cosmonaut

    G->>BR: create badge, send review request (48 h)
    BR->>G: approve (badge becomes mappable)
    G->>PR: map cosmonauts + reviewer, send invitation (24 h)
    PR->>G: accept
    G->>G: allot timelines (badge_timelines active), publish (72 h project window starts)
    PR->>C: create + send project (Heading + Content)
    C->>PR: submit PDF + code + GitHub link (attempt N)
    PR->>G: assess 50 marks + recommend Give Badge / Re-attempt / Reject
    alt Guardian: Earn Badge (score at or above pass mark)
        G->>C: badge earned (gold), reviewer +3 stars
    else Re-attempt / Reject
        G->>C: retake_required
        C->>PR: submit attempt N + 1
    end
    Note over G,C: Revoke is possible on the latest attempt only. Earned badges feed Learning stars, the appraisal and the Dashboard.
```

## 2.8 Browser to database: one dispatch (technical)

```mermaid
sequenceDiagram
    autonumber
    participant U as Browser (js/bridge.js)
    participant F as FastAPI /api/v1/dispatch
    participant C as StarAppController (one per session)
    participant S as DataStore (in memory)
    participant D as SQLite (WAL)

    U->>F: action + payload + X-Session-Id (+ signed session_state)
    F->>F: validate session id, take _dispatch_lock (thread pool)
    F->>C: get or restore the controller (LRU, HMAC-verified snapshot)
    C->>C: sweeps: 24 h mapping requests, 48 h badge reviews
    C->>C: guardian-only gate (_GUARDIAN_ONLY_ACTIONS), then the rule checks (ActionDenied becomes a flash message)
    C->>S: store.save_* (INSERT ... ON CONFLICT DO UPDATE)
    S->>D: write, refresh the data_version fingerprint, update indexes
    C->>C: _STAR_SYNC_ACTIONS: sync_star_events after a decision, award or revoke
    C->>C: ONE render, regions (sidebar / topbar / main / modal), iconize_html, cosmonaut_terms
    F-->>U: regions + signed session_state
    U->>U: updateRegions repaints only what changed (stable HTML signature, sidebar kept)
    loop live pages only, every 6 s, paused in a hidden tab
        U->>F: sync_badge_reviews / sync_mapping_requests
        F-->>U: {"unchanged": true} when only a countdown moved (about 2 KB)
    end
```

## 2.9 Who may do what (the arrows above are enforced on the server)

| Step | Allowed actor | Enforced by |
|:---|:---|:---|
| create / publish / map / allot / decide / revoke / cycles / contribution catalog | **Guardian only** | `StarAppController._GUARDIAN_ONLY_ACTIONS` |
| approve or return a badge | the assigned badge reviewer or a Guardian, band above the badge, never the author, before the 48 h deadline | `authorize_badge_decision` |
| accept / decline a mapping request | the addressed reviewer or a Guardian, within 24 h | `accept_mapping_request` / sweep |
| send a project | the mapped reviewer or a Guardian, only to their own cosmonauts | `send_reviewer_project` |
| submit deliverables | the cosmonaut the badge is allotted to, after a project was sent | `execute_submit_project`, `_allocated_project_denied` |
| assess (recommend) | the mapped reviewer, once per attempt | `execute_submit_evaluation` |
| approve / reject / accept / return a goal | only that cosmonaut's current reporting manager | goal handlers + `resolve_goal_manager` |
