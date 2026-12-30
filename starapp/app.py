"""
STARAPP CORE APPLICATION CONTROLLER & ROUTER
Orchestrates role-based navigation, state mutation, event dispatch, and UI rendering.
Works seamlessly in browser Pyodide runtime and in local Python test suites.
"""

import datetime
import json
import time
import uuid
from typing import Optional, Dict, Any, Tuple, List
from starapp import weightages
from starapp.read_batch import batched_reads
from starapp.models import (
    DEFAULT_CYCLE_ID, DEFAULT_PASS_MARK, User, Badge, BadgeTimeline, ProjectSubmission, AssessmentMarksheet,
    LearningMaterial, DeadlineExtension, Announcement, ReviewerProjectPrompt,
    CycleEnrollment, CyclePerformanceAppraisal, current_iso_timestamp
)
from starapp.storage import store, StorageWriteError
from starapp.pagination import bind_page_state, reset_page_state
from starapp.star_ui import describe_star_events
from starapp.breadcrumbs import apply_crumb, build_crumbs
from starapp.cycles import (
    compute_cycle_candidate_performance, calculate_and_save_cycle_appraisals,
    finalize_and_close_cycle, create_new_six_month_cycle, activate_cycle, schedule_cycle, schedule_cycle_year, cycles_still_running, compute_star_metrics,
    close_overdue_cycles, update_cycle_dates
)
from starapp.clock import IST, today_ist_iso
from starapp import earning_actions, earning_index
from starapp.views_qi import render_qi_form
from starapp.views_earning import render_bu_ri_page, render_bu_calc_modal, render_earning_panel, render_pi_chart_modal, render_pi_ratings_modal, uses_indexes, index_points
from starapp.cycle_progress import learning_plan
from starapp.band_criteria import cycle_place, power_group
from starapp.band_progress import (band_progress_for, compute_band_progress, promote_cosmonaut, cancel_pending_promotion, pending_moves_by_user,
                                   can_be_promoted)
from starapp.ratings import rating_context, submit_rating, manager_of, KEYS as RATING_KEYS, LABELS as RATING_LABELS
from starapp.views_band import (render_criteria_toggle, render_band_criteria_panel, render_rating_controls, render_rating_modal,
                                render_self_rate_button, render_goal_actions, render_goal_add_button, render_year_cycle_picker,
                                render_rating_summary, render_promote_confirm_modal, render_candidate_ratings, _scores_line)
from starapp.assessment import (
    validate_rubric_scores, calculate_assessment_totals,
    calculate_batch_aggregate_analytics, calculate_batch_leaderboard,
    calculate_cosmonaut_score_summary
)
from starapp.roadmap import generate_roadmap_graph
from starapp.validation import (
    validate_badge_input, validate_submission_input,
    validate_extension_request, validate_announcement_input
)
from starapp.analytics import (
    get_guardian_cohort_profiles
)
from starapp.views_common import (result_popup, empty_state, 
    ist_plain,
    normalize_decision, REVIEWER_RECOMMENDATIONS,
    get_icon, render_global_back_bar, hoist_page_title, TITLE_HOIST_VIEWS,
    render_cycle_context_bar, render_topbar, render_liquid_card, render_metal_button, escape,
    render_status_pill, render_standard_marksheet, render_9point_timeline, iconize_html, cosmonaut_terms,
    is_reviewer_band, COSMONAUT_REVIEWER_VIEWS
)
from starapp.views_dashboard import DASHBOARD_OPTIONS, DASHBOARD_VIEW_DEFAULT, build_dashboard_data, render_cosmonaut_insights
from starapp.employee_actions import EmployeeActions, EMPLOYEE_ACTIONS, EMPLOYEE_MODALS
from starapp import employees as company
from starapp import members
from starapp.views_members import render_members_modal
from starapp.accounts import is_active as account_is_active
from starapp.views_guardian import (
    render_decision_revoke_confirm_modal,
    _bi_render_raw_prompt, _fmt_nice_date, render_badge_edit_assignees, _extract_badge_mapping_details,
    render_guardian_sidebar,
    render_guardian_badge_allotment, render_guardian_mapping, render_guardian_mapping_badge_detail,
    render_mapping_calendar_modal,
    render_guardian_review_queue, render_guardian_review_detail,
    render_assessment_modal_content, render_guardian_materials,
    render_guardian_activity_feed, render_guardian_extensions,
    render_guardian_announcements, render_guardian_profile,
    render_guardian_create_badge, render_guardian_badge_approval_queue,
    render_badge_creation_preview_modal, render_badge_review_inspect_modal,
    render_badge_reviewer_edit_modal, render_badge_approval_confirm_modal, render_badge_activity_log_modal, render_badge_reviewer_manage_modal,
    render_badge_return_confirm_modal, render_badge_publish_confirm_modal, render_badge_revoke_confirm_modal,
    render_guardian_cycles_view, render_create_cycle_modal, render_cycle_start_confirm_modal, render_cycle_end_confirm_modal, render_edit_cycle_modal, render_cycle_metrics_modal, render_cycle_candidate_detail_modal,
    render_badge_timeline_mapping_modal,
    render_guardian_earning_page, render_guardian_contribution_page, render_contribution_tools, render_guardian_saved_contributions, render_contribution_option_modal
)
from starapp.mapping_data import (
    get_higher_bands, filter_members_by_band_and_roles, filter_reviewers_by_band_and_roles,
    get_consecutive_review_days, get_working_days_between, parse_iso_date
)
from starapp.capabilities import build_capability_map
from starapp.views_capabilities import render_badges_page, render_badges_tabs
from starapp.views_capability_tree import render_capability_tree
from starapp.views_cosmonaut import (
    render_cosmonaut_sidebar, render_cosmonaut_dashboard,
    render_cosmonaut_profile, render_gamified_roadmap,
    render_badge_detail_modal_content, render_cosmonaut_submission_workspace,
    render_cosmonaut_badge_detail_page, render_cosmonaut_project_page,
    render_cosmonaut_reviewer_modal, render_cosmonaut_timeline_modal, render_cosmonaut_marksheet_modal, render_cosmonaut_extension_modal,
    render_cosmonaut_submission_modal,
    render_cosmonaut_badge_preview_modal,
    render_cosmonaut_results, render_cosmonaut_materials,
    render_cosmonaut_extensions, render_cosmonaut_goals, render_cosmonaut_goal_complete_modal, render_goal_resubmit_modal,
    render_goal_review_modal, render_goal_proof_modal, render_goal_add_modal, render_direct_reports, render_contribution_picker_modal, render_cosmonaut_announcements,
    render_cosmonaut_activity_stream, render_cosmonaut_review_requests,
    render_reviewer_assessment_detail,
    render_reviewer_badge_schedule, render_reviewer_badge_review,
    render_reviewer_badge_timeline_modal,
    render_reviewer_project_creator_modal,
)

# Pyodide browser bridge detection
try:
    import js
    IS_BROWSER = hasattr(js, "document")
except ImportError:
    js = None
    IS_BROWSER = False

class ActionDenied(Exception):
    """Raised by an action handler when the signed-in user may not perform it (message is shown to them)."""


# Per-file upload ceiling (characters of the base64 data URL / source text). Keeps one submission from
# exhausting server memory or the database; roughly 9 MB of binary data.
MAX_UPLOAD_CHARS = 12_000_000


def _demo_mode_enabled() -> bool:
    """
    Passwordless demo conveniences (quick-login pills, username-only login) are allowed only while
    STARAPP_DEMO_MODE is on (default). In the browser/Pyodide runtime there is no environment, so the
    offline demo keeps working. Set STARAPP_DEMO_MODE=false for any deployment with real accounts.
    """
    try:
        import os as _os
        return _os.environ.get("STARAPP_DEMO_MODE", "true").strip().lower() in ("true", "1", "yes", "on")
    except Exception:
        return True


def _login_greeting(name: str) -> str:
    """The warm welcome every user gets on signing in, by the time of day in IST."""
    hour = datetime.datetime.now(IST).hour
    part = "morning" if hour < 12 else ("afternoon" if hour < 17 else "evening")
    return f"Good {part}! Welcome back, {name}. Wishing you a wonderful day."


class StarAppController(EmployeeActions):
    def __init__(self):
        self.current_user: Optional[User] = None
        self.current_view: str = "login"
        self.selected_guardian_cosmo_id: str = "all"
        self.guardian_review_filter: str = "all"
        self.assessment_power_filter: str = "all"
        self.assessment_capability_filter: str = "all"
        self.assessment_selected_badge_id: Optional[str] = None
        self.assessment_selected_cosmonaut_id: Optional[str] = None
        self.guardian_allotment_filter: str = "all"
        self.selected_review_sub_id: Optional[str] = None
        self.selected_viewer_tab: str = "pdf"
        self.cosmonaut_submission_badge_id: str = "badge_cur_102"
        self.cosmonaut_expanded_badge_id: Optional[str] = None
        self.cosmonaut_results_badge_id: str = "badge_gov_101"
        self.reportee_id: str = ""                          # Direct Reports: the reportee whose goals are open ("" = the first one)
        self.reportee_tab: str = "learning"                 # ... and the open section of that window
        self.contrib_band: str = "all"                      # Guardian > Contribution: band filter, search and page size of the people table
        self.contrib_q: str = ""
        self.contrib_limit: int = 25
        self.earn_band: str = "all"                         # Guardian > Earning: the same three for its table
        self.earn_q: str = ""
        self.earn_limit: int = 25
        self.reportee_q: str = ""                           # Direct Reports list: search text
        self.reportee_filter: str = "all"                   # ... "all" | "attention" (goals waiting for me)
        self.reportee_limit: int = 15                       # ... how many cards are shown ("Show more" adds 15)
        self.earning_index_tab: str = ""                    # Set Goals > Earning: which index window is open (RI | QI | PI; "" = the band's first one)
        self.reportee_index_tab: str = ""                   # Direct Reports > Earning: the same for the reportee on screen
        self.qi_period: int = 0                             # the Quality Index month (1-6) on show (0 = the current month)
        self.qi_seen: dict = {}                             # task id -> New / Edited mark the manager is being shown on this visit
        self.pi_date: str = ""                              # the day on the timesheet form ("" = today)
        self.pi_month: str = ""                             # the month on the timesheet calendar ("YYYY-MM", "" = the month of the day)
        self.bu_selected_id: str = ""                       # BU Head page: reserved, the person in focus
        self.reportee_menu: bool = False                    # ... the person-switcher menu (list + search + filter) is open
        self.dashboard_view: Dict[str, str] = dict(DASHBOARD_VIEW_DEFAULT)      # Dashboard scope (All / Learning / Earning / Contribution) and the badge-score filter
        self.cosmonaut_badges_tab: str = "badges"    # the open tab of the Badges page (badges | capabilities); the Badges tab (with the previous cycle badges inside it) is where every sign-in lands
        self.goals_criteria_open: bool = False              # Set Goals: the band-criteria panel beside the form (toggle_goals_criteria)
        self._criteria_loc = None                            # (view, opened index) the criteria panel was opened on: any other place closes it
        self.cosmonaut_goals_tab: str = "learning"          # the open section of the Set Goals page (learning | earning | contribution)
        self.cosmonaut_results_picked: bool = False        # True once the cosmonaut chose a badge on the marksheet page (else: the newest evaluated badge)
        self.cosmonaut_results_asm_id: str = ""            # the evaluation tab shown on the marksheet page ("" = the newest)
        self.materials_badge_filter: str = "all"
        self.materials_type_filter: str = "all"
        self.active_modal: Optional[str] = None
        self.modal_payload: Dict[str, Any] = {}
        self.flash_message: Optional[str] = None
        self.last_flash_message: Optional[str] = None
        self.flash_type: str = "info"
        self._popup_action: str = ""
        self.login_error: Optional[str] = None
        self.login_email_draft: str = ""
        self.render_generation: int = 0
        self._last_render_source: str = "init"
        self.view_history: list = []
        self.forward_history: list = []      # pages the Back arrow left; the Forward arrow returns to them, any new navigation empties it
        # Current page of every paginated list/table (key -> 1-based page). See starapp/pagination.py
        self.list_pages: Dict[str, int] = {}

        # Mapping workspace state
        self.mapping_selected_band: str = "B1"
        self.mapping_selected_roles: list = ["Solutions Designer", "AI Engineer", "Systems Engineer"]
        self.mapping_selected_badge: str = ""
        self.mapping_selected_badge_id: str = ""
        self.mapping_selected_cosmonauts: list = []
        self.mapping_selected_reviewer_bands: list = ["B2"]
        self.mapping_selected_reviewer_band: str = "B2"
        self.mapping_selected_reviewers: list = []
        self.mapping_cosmo_search: str = ""
        self.mapping_reviewer_search: str = ""
        self.mapping_badge_search: str = ""
        self.mapping_calendar_year: int = datetime.date.today().year
        self.mapping_calendar_month: int = datetime.date.today().month
        self.mapping_review_anchor: str = "2026-11-18"
        self.mapping_review_direction: str = "after"
        self.mapping_review_days_count: int = 3
        self.mapping_review_mode: str = "gap"
        self.mapping_range_start: str = ""
        self.mapping_review_dates: list = ["2026-11-18", "2026-11-19", "2026-11-20"]
        self.mapping_staged_previews: Dict[str, Any] = {}
        self.mapping_expanded_badge_key: str = ""
        self.mapping_detail_badge_key: str = ""
        self.mapping_last_sent_badge_by_band: Dict[str, Tuple[str, str, str]] = {}
        self.editing_mapping_id: Optional[str] = None
        self.mapping_show_final_stage: bool = False

        # Create Badge Workspace state
        self.create_badge_band: Optional[str] = None
        self.create_badge_power: str = "Tech"
        self.create_badge_capability: str = "Data & Machine"
        self.create_badge_skill: str = "Hardware"
        self.create_badge_outcome_sentence: str = "Identify CPU, memory, storage, and GPU components in a given system spec and describe their basic roles"
        self.created_badge_data: Optional[Dict[str, Any]] = None
        self.is_editing_badge: bool = False
        self.saved_badges: List[Dict[str, Any]] = []
        self.create_badge_reviewer_id: Optional[str] = None
        self.create_badge_prompt_json: str = json.dumps({
            "prompt": "Identify CPU, memory, storage, and GPU components in a given system specification and describe their basic roles.",
            "learning_objectives": [
                "Identify hardware components",
                "Understand their primary functions",
                "Explain how the components work together"
            ],
            "expected_outcomes": [
                "Component identification table",
                "Functional architecture diagram",
                "Tradeoff analysis summary"
            ],
            "evaluation_focus": [
                "Technical accuracy",
                "System integration reasoning",
                "Clarity and completeness"
            ]
        }, indent=2)
        self.create_badge_metadata: Dict[str, Any] = {
            "code": "B1-HDW-01",
            "title": "Foundational Hardware Architecture",
            "category": "Systems Engineering",
            "description": "Architectural overview of system hardware, processor components, bus architectures, memory hierarchy, and storage subsystems.",
            "learning_outcomes": "Component identification table, Functional architecture diagram, Tradeoff analysis summary",
            "learning_topics": "CPU Architecture, Memory Subsystems, Storage Systems, Accelerator Hardware",
            "project_requirements": "Design a complete specification document analyzing hardware bottlenecks in a high-throughput processing pipeline."
        }
        self.create_badge_json_error: Optional[str] = None
        self.create_badge_json_text: str = ""                                    # what the Guardian pasted / uploaded in the Badge JSON box
        self.create_badge_json_warnings: List[str] = []                          # non-blocking notes about the last previewed JSON
        self.create_badge_json_mismatch: Optional[Dict[str, str]] = None         # the JSON's power / capability / skill when they differ from the dropdowns
        self.create_badge_skill_search: str = ""

        # Badge Approval Queue state
        self.badge_approval_filter: str = "all"
        self.badge_approval_search: str = ""

        # Cosmonaut Review Requests Queue state
        self.cosmo_requests_tab: str = "all"
        self.cosmo_requests_search: str = ""
        # Reviewer badge-review page (Review Requests -> one badge): which real badge, and whether it is being edited
        self.reviewer_review_badge_id: str = ""
        self.reviewer_review_editing: bool = False

        # 6-Month Cycle & Performance Management state
        self.selected_cycle_id: Optional[str] = None
        self._manual_cycle_pick_for: str = ""               # the active cycle that was running when this person deliberately opened an OLDER cycle
        self.cycle_band_filter: str = "all"
        self.cycle_q: str = ""
        self._init_employee_state()

    # Landing page of the Cosmonaut portal (first sidebar item).
    COSMONAUT_HOME_VIEW = "c_insights"

    # Valid view ids per role to prevent arbitrary injection
    _GUARDIAN_VIEWS = {
        "g_learning", "g_earning", "g_contribution",
        "g_create_badge", "g_badge_approval",
        "g_roadmap", "g_cosmonauts", "g_allotment", "g_badge_allotment", "g_mapping", "g_mapping_badge_detail", "g_reviews", "g_review_detail",
        "g_materials", "g_extensions", "g_announcements", "g_activity", "g_cycles", "g_profile", "g_contribution_saved", "g_employees"
    }
    _BU_VIEWS = {"b_ri", "g_cycles", "g_profile"}          # what a BU Head can open (the Guardian pages are read-only for them: the server refuses every Guardian action)
    _COSMONAUT_VIEWS = {
        "c_dashboard", "c_roadmap", "c_submission", "c_badge_detail", "c_project", "c_results",
        "c_materials", "c_profile", "c_announcements", "c_extensions", "c_activity",
        "c_requests", "c_badge_review_history", "c_project_requests", "c_badge_review", "c_badge_reviews", "c_assessment_detail", "c_cycles", "c_goals", "c_reportees", "c_insights"
    }

    def _allocated_project_denied(self, badge_id: str) -> str:
        """Why this user may not open this badge's project page ('' when they may): it must be a badge allotted to them whose project has been sent."""
        user = self.current_user
        badge = store.get_badge(badge_id) if badge_id else None
        if not (user and badge):
            return "Badge not found."
        if not (store.get_timeline(badge_id, user.id) or badge_id in {b.id for b in store.get_badges_for_cosmonaut(user.id)}):
            return "This badge is not allotted to you."
        if not store.get_project_prompt_for_cadet(badge_id, user.id):
            return "Your project has not been sent yet. It appears under \"Project Allocated\" as soon as your mapped reviewer sends it."
        return ""

    @staticmethod
    def _today_ist_iso() -> str:
        return today_ist_iso()

    @staticmethod
    def _track_code(user: Any) -> str:
        """SD / SE / AIE of a person (the role-based badge order in the band criteria)."""
        code = str(getattr(user, "track_code", "") or "").upper()
        if code in ("SD", "SE", "AIE"):
            return code
        return {"solutions designer": "SD", "systems engineer": "SE", "ai engineer": "AIE"}.get(str(getattr(user, "learning_track", "") or "").strip().lower(), "")

    @staticmethod
    def _latest_cycle_id() -> str:
        """The most recent cycle that has started (running, or the last one closed): the one whose table offers Promote."""
        started = [c for c in store.get_all_cycles() if getattr(c, "status", "") != "upcoming"]
        return max(started, key=lambda c: (str(c.start_date), str(c.created_at))).id if started else ""

    def _rating_cycle(self) -> Any:
        """The cycle whose ratings are on screen: the one the page shows (the running cycle for everybody, unless an old one was picked)."""
        return store.get_cycle(store.get_effective_read_cycle_id())

    def _cycle_start_warning(self, payload: Any) -> bool:
        """Starting a cycle while another one is still running (its end date has not passed) needs the Guardian's confirmation: opens the warning dialog."""
        c_id = payload if isinstance(payload, str) else (payload.get("cycle_id", "") if isinstance(payload, dict) else "")
        c_id = str(c_id).strip().replace('"', '')
        target = store.get_cycle(c_id)
        if not target or getattr(target, "status", "") in ("active", "closed"):   # a closed cycle is refused by activate_cycle itself
            return False
        if not cycles_still_running(store, c_id, self._today_ist_iso()):
            return False
        self.active_modal = "cycle_start_confirm"
        self.modal_payload = {"cycle_id": c_id}
        return True

    def _get_effective_cycle_id(self) -> str:
        """Resolves the controller's active or viewed cycle_id, falling back cleanly if absent."""
        cycles = store.get_all_cycles()
        cycle_ids = {c.id for c in cycles if getattr(c, "status", "") != "upcoming"}
        if self.selected_cycle_id and self.selected_cycle_id in cycle_ids:
            return self.selected_cycle_id
        active_cid = store.get_active_cycle_id()
        self.selected_cycle_id = active_cid
        return active_cid

    def initialize(self, stored_json: Optional[str] = None, session_json: Optional[str] = None, sqlite_b64: Optional[str] = None):
        """Loads data from storage and restores previous user session including the exact page."""
        store.load_from_json(stored_json, sqlite_b64)

        # Restore session — including the exact page the user was on
        if session_json and session_json.strip():
            try:
                session_data = json.loads(session_json)
                user_id = session_data.get("user_id")
                saved_view = session_data.get("current_view", "")
                saved_cycle_id = session_data.get("selected_cycle_id")
                if saved_cycle_id and store.get_cycle(saved_cycle_id):
                    self.selected_cycle_id = saved_cycle_id
                if user_id:
                    user = store.get_user_by_id(user_id)
                    if user:
                        self.current_user = user
                        is_guardian_user = (user.role in ("guardian", "badge_reviewer") or user.has_role("guardian") or user.has_role("badge_reviewer"))
                        # A Guardian gets the exact page back; a cosmonaut always lands on Badges (the website's landing page), whatever page was open
                        if user.role == "bu_head" or user.has_role("bu_head"):
                            self.current_view = saved_view if saved_view in self._BU_VIEWS else "b_ri"
                        elif is_guardian_user and saved_view in self._GUARDIAN_VIEWS:
                            self.current_view = saved_view
                        else:
                            self.current_view = "g_cycles" if is_guardian_user else self.COSMONAUT_HOME_VIEW
            except Exception as e:
                print(f"[Controller] Session restore error: {e}")

        self._get_effective_cycle_id()
        self.sync_storage(force_data=True)
        self._last_render_source = "initialize"
        self.render()

    def sync_storage(self, force_data: bool = False):
        """
        Persists current session state to sessionStorage.
        Only serializes and writes domain data to IndexedDB / localStorage when
        store.dirty is True or force_data is requested, avoiding expensive redundant writes.
        """
        session_data = json.dumps({
            "user_id": self.current_user.id if self.current_user else None,
            "current_view": self.current_view,
            "selected_cycle_id": self._get_effective_cycle_id()
        })
        if IS_BROWSER and hasattr(js, "window") and hasattr(js.window, "StarAppBridge"):
            js.window.StarAppBridge.setStore("session", session_data)
            if store.dirty or force_data:
                json_data = store.to_json()
                js.window.StarAppBridge.setStore("data", json_data)
                try:
                    sqlite_b64 = store.export_sqlite_base64()
                    js.window.StarAppBridge.setStore("sqlite_db", sqlite_b64)
                except Exception as e:
                    print(f"[Controller] SQLite export error: {e}")
                store.dirty = False

    def reload_data(self, stored_json: Optional[str] = None, expected_generation: Optional[int] = None, sqlite_b64: Optional[str] = None):
        """
        Real-time multi-window synchronization callback.
        Called when another browser window updates the shared data store.
        Reloads domain data from JSON while maintaining this window's user session.
        Aborts cleanly if a newer local navigation/render generation has occurred.
        """
        if expected_generation is not None and int(expected_generation) < self.render_generation:
            return
        if (stored_json and stored_json.strip()) or (sqlite_b64 and sqlite_b64.strip()):
            prev_active_cid = store.get_active_cycle_id()
            store.load_from_json(stored_json, sqlite_b64)
            new_active_cid = store.get_active_cycle_id()
            if self.current_user:
                updated_user = store.get_user_by_id(self.current_user.id)
                if updated_user:
                    self.current_user = updated_user
                u_roles = getattr(self.current_user, "roles", [self.current_user.role])
                is_guard = (self.current_user.id in ("guardian_1", "admin") or self.current_user.role in ("guardian", "admin") or "guardian" in u_roles)
                if not is_guard and new_active_cid and new_active_cid != prev_active_cid and self.current_view != "c_cycles":
                    self.selected_cycle_id = new_active_cid
            self._last_render_source = "cross_tab_reload"
            self.render()

    def _badge_master_lists(self):
        """(every capability incl. custom ones, a function giving a capability's skills incl. custom ones): the master lists a badge JSON is checked against."""
        from starapp.badge_generator import CAPABILITIES_LIST, CAPABILITY_SKILLS_MAP
        caps = list(CAPABILITIES_LIST) + [c for c in store.get_custom_capabilities() if c and c not in CAPABILITIES_LIST]

        def skills_for(cap: str):
            base = list(CAPABILITY_SKILLS_MAP.get(cap, []))
            skills = base + [x for x in store.get_custom_skills(cap) if x and x not in base]
            return skills or [f"{cap} Core"]
        return caps, skills_for

    def _drop_preview_if_selection_changed(self):
        """A previewed badge belongs to one Power / Capability / Skill: changing a dropdown discards it (the JSON text stays in the box)."""
        d = self.created_badge_data
        if isinstance(d, dict) and (d.get("power"), d.get("capability"), d.get("skill")) != (self.create_badge_power, self.create_badge_capability, self.create_badge_skill):
            self.created_badge_data = None
            self.is_editing_badge = False
            self.create_badge_json_mismatch = None
            self.create_badge_json_error = None
            self.create_badge_json_warnings = []
            self.set_flash("Your selection changed. Please preview the JSON again.", "info")

    def _cycle_member_for(self, action: str, payload_json: str) -> bool:
        subject = self.current_user.id
        if action in self._ABOUT_MEMBER_ACTIONS:
            try:
                data = json.loads(payload_json or "{}")
            except ValueError:
                data = {}
            data = data if isinstance(data, dict) else {}
            subject = str(data.get("user_id") or data.get("cosmonaut_id") or subject)
        cycle = self._rating_cycle() if action == "submit_cycle_rating" else store.get_cycle(store.get_active_cycle_id())
        return cycle is None or members.is_member(store, cycle.id, subject)

    def _take_toast(self, is_guardian_view: bool) -> Optional[Dict[str, str]]:
        """The pending message, handed to the browser once."""
        if not self.flash_message:
            return None
        message = self.flash_message if is_guardian_view else cosmonaut_terms(self.flash_message)
        self.flash_message = None
        return result_popup(self._popup_action, message, self.flash_type)

    def set_flash(self, message: str, ftype: str = "info"):
        self.flash_message = message
        self.last_flash_message = message
        self.flash_type = ftype

    def _location_entry(self) -> dict:
        return {
            "view": self.current_view,
            "band": self.create_badge_band,
            "sub_id": self.selected_review_sub_id,
            "submission_badge_id": self.cosmonaut_submission_badge_id,
            "assessment_badge_id": getattr(self, "assessment_selected_badge_id", None),
            "assessment_cosmo_id": getattr(self, "assessment_selected_cosmonaut_id", None),
        }

    def _reset_history(self):
        self.view_history = []
        self.forward_history = []

    def _push_history(self):
        if not hasattr(self, "view_history"):
            self._reset_history()
        self.forward_history = []                      # a fresh navigation ends the "forward" trail
        entry = self._location_entry()
        if (
            not self.view_history
            or self.view_history[-1]["view"] != self.current_view
            or self.view_history[-1].get("band") != self.create_badge_band
            or self.view_history[-1].get("assessment_badge_id") != entry["assessment_badge_id"]
            or self.view_history[-1].get("assessment_cosmo_id") != entry["assessment_cosmo_id"]
        ):
            self.view_history.append(entry)
        if len(self.view_history) > 30:
            self.view_history.pop(0)

    def _get_filtered_mapping_member_ids(self, store, mode: str) -> List[str]:
        """Return currently visible active member IDs in Card 3 (cosmonauts) or Card 4 (reviewers)."""
        effective_band = self.create_badge_band if getattr(self, "create_badge_band", None) else self.mapping_selected_band
        active_roles = list(getattr(self, "mapping_selected_roles", []) or [])
        target_cid = store.get_effective_read_cycle_id()
        cycle_enr_band: Dict[str, str] = {}
        if store and store.db and store.db.conn:
            try:
                enr_rows = store.db.conn.execute(
                    "SELECT user_id, band_code FROM cycle_enrollments WHERE cycle_id = ?",
                    (target_cid,)
                ).fetchall()
                cycle_enr_band = {r["user_id"]: r["band_code"] for r in enr_rows if r["band_code"]}
            except Exception:
                cycle_enr_band = {}

        if mode == "cosmonauts":
            search = (getattr(self, "mapping_cosmo_search", "") or "").strip().lower()
            target_bands = {effective_band}
        else:
            search = (getattr(self, "mapping_reviewer_search", "") or "").strip().lower()
            hb = get_higher_bands(effective_band)
            r_bands = getattr(self, "mapping_selected_reviewer_bands", [self.mapping_selected_reviewer_band])
            target_bands = set([b for b in r_bands if b in hb] or ([hb[0]] if hb else []))

        ids: List[str] = []
        if target_bands and store and store.db and store.db.conn:
            try:
                rows = store.db.conn.execute(
                    "SELECT id, name, role, band FROM users WHERE status = 'active' ORDER BY band, name"
                ).fetchall()
                for r in rows:
                    eff_band = cycle_enr_band.get(r["id"]) or r["band"]
                    if eff_band not in target_bands:
                        continue
                    r_role = r["role"] or ""
                    if active_roles and r_role not in active_roles:
                        continue
                    if search and search not in (r["name"] or "").lower() and search not in r_role.lower():
                        continue
                    ids.append(r["id"])
            except Exception:
                ids = []
        if not ids:
            if mode == "cosmonauts":
                ids = [m["id"] for m in filter_members_by_band_and_roles(effective_band, active_roles, search)]
            else:
                ids = [m["id"] for m in filter_reviewers_by_band_and_roles(list(target_bands), active_roles, search)]
        return ids

    def _collect_badge_mapping_inputs(
        self,
        store,
        effective_band: str,
        b_id: str,
        b_title: str,
        b_code: str,
        prefer_selected_cosmonauts: bool = False
    ) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
        """Collect accepted requests, cosmonaut IDs, and review dates independently for a badge."""
        requests = store.get_mapping_requests()

        def _is_badge_req(r: Dict[str, Any]) -> bool:
            if r.get("band") != effective_band:
                return False
            r_bid = r.get("badge_id", "")
            r_b = r.get("badge", "")
            if b_id and r_bid and r_bid == b_id:
                return True
            if r_b and (r_b in (b_title, b_code, b_id) or (b_title and b_title in r_b)):
                return True
            return False

        badge_reqs = [r for r in requests if _is_badge_req(r)]
        if not badge_reqs:
            badge_reqs = [r for r in requests if r.get("band") == effective_band and not r.get("badge_id")]

        accepted_reqs = [r for r in badge_reqs if r.get("status") == "accepted"]

        req_cosmo_ids: List[str] = []
        seen_c = set()
        for r in badge_reqs:
            if r.get("status") == "rejected":
                continue
            for cid in r.get("cosmonaut_ids") or []:
                if cid and cid not in seen_c:
                    seen_c.add(cid)
                    req_cosmo_ids.append(cid)

        sel_cosmo = list(getattr(self, "mapping_selected_cosmonauts", []) or [])
        if prefer_selected_cosmonauts and sel_cosmo:
            cosmo_ids = sel_cosmo
        else:
            cosmo_ids = req_cosmo_ids if req_cosmo_ids else sel_cosmo

        r_dates: List[str] = []
        for r in accepted_reqs + badge_reqs:
            if r.get("review_dates"):
                r_dates = list(r.get("review_dates"))
                break
        if not r_dates:
            r_dates = list(getattr(self, "mapping_review_dates", []) or [])

        return accepted_reqs, cosmo_ids, r_dates

    def _commit_badge_mapping(
        self,
        store,
        effective_band: str,
        b_id: str,
        b_title: str,
        b_code: str,
        accepted_reqs: List[Dict[str, Any]],
        cosmo_ids: List[str],
        review_dates: List[str],
        roles: Optional[List[str]] = None
    ) -> int:
        """Persist balanced reviewer-to-cosmonaut mappings across band_mappings, badge_timelines, and Badge."""
        import time
        curr_cid = store.get_effective_read_cycle_id()
        store.band_mappings = [
            m for m in store.band_mappings
            if not (
                (m.get("cycle_id") or DEFAULT_CYCLE_ID) == curr_cid
                and m.get("band") == effective_band
                and (
                    (b_id and m.get("badge_id") == b_id)
                    or m.get("badge") in (b_title, b_code, b_id)
                )
            )
        ]
        if store.db and store.db.conn:
            try:
                store.db.conn.execute(
                    "DELETE FROM band_mappings WHERE cycle_id = ? AND band = ? AND (badge_id = ? OR json_extract(data_json, '$.badge_id') = ? OR json_extract(data_json, '$.badge') = ?)",
                    (curr_cid, effective_band, b_id or "", b_id or "", b_title)
                )
            except Exception:
                pass

        num_guardians = len(accepted_reqs)
        guardian_buckets = {r["reviewer_id"]: [] for r in accepted_reqs}
        for idx, c_id in enumerate(cosmo_ids):
            target_g = accepted_reqs[idx % num_guardians]
            guardian_buckets[target_g["reviewer_id"]].append(c_id)

        r_dates = list(review_dates or [])
        roles_list = list(roles if roles is not None else getattr(self, "mapping_selected_roles", []))
        created_mappings = 0
        for req in accepted_reqs:
            g_id = req["reviewer_id"]
            assigned = guardian_buckets.get(g_id, [])
            if not assigned:
                continue
            mapping_record = {
                "id": f"map_{effective_band}_{b_id}_{g_id}_{int(time.time() * 1000)}_{created_mappings}",
                "band": effective_band,
                "badge": b_title,
                "badge_id": b_id or "",
                "badge_code": b_code or "",
                "roles": roles_list,
                "cosmonauts": assigned,
                "reviewer_band": req.get("reviewer_band", self.mapping_selected_reviewer_band),
                "reviewers": [g_id],
                "review_dates": r_dates,
                "review_duration_days": len(r_dates),
                "created_at": current_iso_timestamp(),
                "status": "active"
            }
            store.save_band_mapping(mapping_record)
            created_mappings += 1

        if b_id:
            start_d = r_dates[0] if r_dates else current_iso_timestamp()[:10]
            end_d = r_dates[-1] if r_dates else current_iso_timestamp()[:10]
            for idx, c_id in enumerate(cosmo_ids):
                target_g = accepted_reqs[idx % num_guardians]
                assigned_rev = target_g["reviewer_id"]
                tl_obj = BadgeTimeline(
                    badge_id=b_id,
                    cosmonaut_id=c_id,
                    assignment_date=current_iso_timestamp()[:10],
                    publication_date=current_iso_timestamp()[:10],
                    learning_start_date=start_d,
                    learning_end_date=end_d,
                    project_start_date=start_d,
                    project_end_date=end_d,
                    submission_deadline=end_d,
                    review_date=end_d,
                    expected_award_date=end_d,
                    status="active",
                    reviewer_id=assigned_rev,
                    review_window_json=json.dumps(r_dates)
                )
                store.save_timeline(tl_obj)
                store.add_activity(
                    event_type="cadet_mapped_to_badge",
                    actor_id=self.current_user.id if self.current_user else "guardian_1",
                    actor_name=self.current_user.name if self.current_user else "Guardian",
                    cosmonaut_id=c_id,
                    badge_id=b_id,
                    summary=f"Mapped {c_id} to '{b_title}' (Band {effective_band})",
                    details=f"Assigned Reviewer: {assigned_rev} &bull; Window: {', '.join(r_dates)}"
                )

            b_obj = store.get_badge(b_id)
            if b_obj:
                b_obj.is_allocated = True
                if not hasattr(b_obj, "is_published") or b_obj.is_published is None:
                    b_obj.is_published = False
                for c_id in cosmo_ids:
                    if c_id not in b_obj.assigned_cosmonaut_ids:
                        b_obj.assigned_cosmonaut_ids.append(c_id)
                if accepted_reqs:
                    b_obj.assigned_reviewer_id = accepted_reqs[0]["reviewer_id"]
                if not b_obj.default_timeline:
                    b_obj.default_timeline = {}
                b_obj.default_timeline.update({
                    "assignment_date": current_iso_timestamp()[:10],
                    "publication_date": current_iso_timestamp()[:10],
                    "learning_start_date": start_d,
                    "learning_end_date": end_d,
                    "project_start_date": start_d,
                    "project_end_date": end_d,
                    "submission_deadline": end_d,
                    "review_date": end_d,
                    "expected_award_date": end_d,
                    "review_dates": r_dates,
                    "review_duration_days": len(r_dates)
                })
                store.save_badge(b_obj)

                if store.db and store.db.conn:
                    try:
                        store.db.conn.execute("""
                            UPDATE badges SET
                                is_allocated = 1,
                                assigned_reviewer_id = ?,
                                assigned_cosmonaut_ids_json = ?,
                                default_timeline_json = ?,
                                updated_at = ?
                            WHERE id = ?
                        """, (
                            b_obj.assigned_reviewer_id,
                            json.dumps(b_obj.assigned_cosmonaut_ids),
                            json.dumps(b_obj.default_timeline),
                            current_iso_timestamp(),
                            b_obj.id
                        ))
                        store.db.conn.commit()
                    except Exception as e:
                        print(f"Error updating badge in SQLite: {e}")

            store.mark_dirty()

        preview_key = f"{effective_band}::{b_id or b_title}"
        if hasattr(self, "mapping_staged_previews") and preview_key in self.mapping_staged_previews:
            self.mapping_staged_previews.pop(preview_key, None)

        store.add_activity(
            event_type="badge_mapped",
            actor_id=self.current_user.id if self.current_user else "guardian_1",
            actor_name=self.current_user.name if self.current_user else "Guardian",
            cosmonaut_id="",
            badge_id=b_id or "",
            summary=f"Equally Mapped {len(cosmo_ids)} Cosmonauts across {len(accepted_reqs)} Accepted Reviewers for '{b_title}' ({effective_band})",
            details=f"Badge: {b_title} &bull; Review Dates: {', '.join(r_dates)} &bull; Saved to Badge & SQLite"
        )
        return created_mappings

    def resolve_mapping_badge(self, store, band: str = None, badge_ref_override: str = "", badge_id_override: str = "") -> Tuple[str, str, str]:
        """
        Returns (badge_id, badge_title, badge_code) for the currently selected or specified mapping badge
        scoped strictly to the given or active band.
        """
        target_band = band or (self.create_badge_band if getattr(self, "create_badge_band", None) else self.mapping_selected_band)
        target_cid = store.get_effective_read_cycle_id()
        b_id = badge_id_override or ("" if badge_ref_override else getattr(self, "mapping_selected_badge_id", ""))
        b_ref = badge_ref_override or ("" if badge_id_override else getattr(self, "mapping_selected_badge", ""))

        # 1. If b_ref is specified, prioritize matching b_ref
        if b_ref:
            if store.db and store.db.conn:
                try:
                    row = store.db.conn.execute(
                        "SELECT id, title, code, target_band FROM badges WHERE cycle_id = ? AND (title = ? OR code = ? OR id = ?) AND (target_band = ? OR ? = '')",
                        (target_cid, b_ref, b_ref, b_ref, target_band, target_band)
                    ).fetchone()
                    if row:
                        return row["id"], row["title"], row["code"]
                except Exception:
                    pass

            for b in store.get_all_badges(cycle_id=target_cid):
                if not target_band or getattr(b, "target_band", "") == target_band:
                    if b.title == b_ref or b.code == b_ref or b.id == b_ref:
                        return b.id, b.title, b.code

            return b_id or "", b_ref, b_ref

        # 2. If b_id is specified
        if b_id:
            if store.db and store.db.conn:
                try:
                    row = store.db.conn.execute(
                        "SELECT id, title, code, target_band FROM badges WHERE id = ? AND cycle_id = ? AND (target_band = ? OR ? = '')",
                        (b_id, target_cid, target_band, target_band)
                    ).fetchone()
                    if row:
                        return row["id"], row["title"], row["code"]
                except Exception:
                    pass

            for b in store.get_all_badges(cycle_id=target_cid):
                if not target_band or getattr(b, "target_band", "") == target_band:
                    if b.id == b_id:
                        return b.id, b.title, b.code

            return b_id, b_ref or "Badge", b_ref or "BDG"

        # 3. Fallback to first available approved badge in this band ONLY if neither b_ref nor b_id is provided
        if store.db and store.db.conn:
            try:
                row = store.db.conn.execute(
                    "SELECT id, title, code FROM badges WHERE target_band = ? AND cycle_id = ? AND workflow_status IN ('approved', 'ready_for_review') LIMIT 1",
                    (target_band, target_cid)
                ).fetchone()
                if row:
                    return row["id"], row["title"], row["code"]
            except Exception:
                pass

        return "", "Badge", "BDG"

    # ------------------------------------------------------------------------------------------
    # CENTRAL ACTION AUTHORISATION. The browser chooses the action name, so the server must decide whether
    # the signed-in user may run it. These actions change organisation-wide state (badges, mappings,
    # allotments, cycles, salaries, announcements, final marks) and are Guardian-only.
    # ------------------------------------------------------------------------------------------
    # actions after which the extra-stars ledger is re-derived (a project decision can earn the badge, or revoke it)
    _STAR_SYNC_ACTIONS = frozenset({"submit_guardian_final_assessment", "earn_badge", "award_badge", "submit_evaluation_marksheet", "submit_evaluation_rubric",
                                    "revoke_guardian_decision"})

    # what a person does for themselves in a cycle: refused when they are not one of its members
    _OWN_CYCLE_ACTIONS = frozenset({
        "add_cosmonaut_goal", "open_goal_add_modal", "open_goal_complete_modal", "complete_cosmonaut_goal", "open_goal_resubmit_modal", "resubmit_cosmonaut_goal",
        "open_contribution_picker", "add_contribution_goals", "qi_task_save", "qi_task_delete", "qi_task_send", "qi_task_submit", "pi_save_day",
        "submit_project_deliverables", "submit_project_deliverable", "submit_deadline_extension_request", "request_project",
    })
    # actions about somebody else (the id is in the payload) that only make sense for a member
    _ABOUT_MEMBER_ACTIONS = frozenset({"submit_cycle_rating", "qi_month_rate", "pi_rate_month", "pi_rate_months"})

    _GUARDIAN_ONLY_ACTIONS = frozenset({
        "open_cycle_members", "save_cycle_members",
        *EMPLOYEE_ACTIONS,
        # the list of contribution goals cosmonauts can pick from is the Guardian's alone
        "save_contribution_option", "toggle_contribution_option", "open_contribution_option_modal", "set_contribution_filter", "show_more_contributors", "set_earning_filter", "show_more_earners",
        # the Guardian's final decision on a submission can be undone only by the Guardian
        "open_revoke_decision_confirm", "revoke_guardian_decision",
        # cycles & appraisals (salary / hike / promotion)
        "activate_cycle", "create_six_month_cycle", "save_cycle", "save_cycle_year", "pick_cycle_year", "open_cycle_metrics_modal", "edit_weightages", "save_weightages", "calculate_cycle_appraisals",
        "update_cycle_appraisal", "finalize_and_close_cycle", "open_cycle_end_confirm", "open_edit_cycle_modal", "update_cycle", "open_promote_confirm", "promote_cosmonaut", "cancel_promotion", "reset_demo_data",
        # badge authoring & publication
        "save_generated_badge", "preview_badge_json", "load_badge_json_sample", "clear_badge_json", "create_badge", "save_badge_edits", "send_badge_review_request", "cancel_badge_reviewer", "manage_badge_reviewer",
        "add_custom_capability", "add_custom_skill", "save_badge_form",
        "publish_and_unlock_badge", "publish_badge", "unpublish_badge", "revoke_badge",
        # mapping & allotment
        "save_band_mapping", "delete_band_mapping", "edit_band_mapping", "send_mapping_requests",
        "save_allotment_timeline", "delete_mapping_request", "resend_mapping_request", "save_staged_mapping",
        "execute_cosmonaut_mapping", "clear_band_mappings", "reset_all_mapping_state", "reset_mapping_demo",
        # who is mapped to whom / the schedule: Guardian-only views
        "open_badge_mapping_modal", "open_badge_timeline_modal", "open_badge_timeline_mapping_modal",
        "confirm_publish_badge", "confirm_revoke_badge",
        # learning materials, extensions, announcements
        "save_bulk_materials", "save_material_form", "update_material", "delete_material",
        "submit_extension_decision", "broadcast_announcement",
        # final assessment / badge award
        "submit_guardian_final_assessment", "earn_badge", "award_badge",
    })

    def _reviewer_cadets_for_badge(self, reviewer_id: str, badge_id: str) -> set:
        """Cadets a reviewer is mapped to for one badge (timelines, band mappings, badge assignment)."""
        return store.get_reviewer_mapped_cosmonaut_ids(reviewer_id, badge_id)

    def _earning_panel_html(self, uid: str, name: str, band: str, cid: str, cyc: Any, viewer: str) -> str:
        """The Earning tab (Set Goals for the cosmonaut, Direct Reports for the manager): the band's fixed RI / QI / PI KPIs. '' = show the old goal list."""
        conn = store.db.conn
        tab = self.earning_index_tab if viewer == "self" else self.reportee_index_tab
        if not uses_indexes(conn, cyc) and not tab:              # an index that is open stays open when another cycle is picked (an old cycle with no data shows it empty)
            return ""
        from types import SimpleNamespace
        bu = store.get_user_by_id(earning_index.bu_head_of(conn, uid))
        editable = cid == store.get_active_cycle_id() and getattr(cyc, "status", "") in ("active", "evaluating")
        if tab == "QI":
            items = earning_index.earning_breakdown(conn, band, cyc.id, uid, cyc.start_date, cyc.end_date, self._today_ist_iso())["items"]
            self._strip_points = next((index_points(i) for i in items if i["key"] == "QI"), "")
        return render_earning_panel(conn, SimpleNamespace(id=uid, name=name, band=band), cyc, self._today_ist_iso(), viewer,
                                    tab, editable, qi_period=self.qi_period, pi_date=self.pi_date, pi_month=self.pi_month, names={"bu": bu.name if bu else ""},
                                    qi_seen=self.qi_seen)

    @staticmethod
    def _cycle_label(cyc: Any) -> str:
        """'2027 - 2028 · H1 · Apr–Sep': the year and cycle as plain text (Direct Reports shows only the current cycle, no dropdown)."""
        from starapp.band_criteria import cycle_slot_label
        year, slot = cycle_place(cyc)
        return f"{year} \u00b7 {cycle_slot_label(slot)}" if year else ""

    def _is_bu_head_user(self) -> bool:
        u = self.current_user
        return bool(u) and (getattr(u, "role", "") == "bu_head" or "bu_head" in (getattr(u, "roles", None) or []))

    def _is_guardian_user(self) -> bool:
        u = self.current_user
        if not u:
            return False
        roles = set(getattr(u, "roles", None) or []) | {getattr(u, "role", "")}
        return bool(roles & {"guardian", "admin"}) or u.id in ("guardian_1", "admin")

    def _can_open_badge_review(self, badge) -> bool:
        """The reviewer a badge was sent to (it is in their Review Requests queue) - or a Guardian - may open its review page."""
        if not (self.current_user and badge):
            return False
        if self._is_guardian_user():
            return True
        if not is_reviewer_band(getattr(self.current_user, "band", "")):
            return False
        uid = self.current_user.id
        if getattr(badge, "assigned_reviewer_id", "") == uid:
            return True
        return any(r.get("id") == badge.id for r in store.get_badge_review_requests_for_user(uid))

    def _badge_review_edit_denied(self, badge) -> Optional[str]:
        """Why the signed-in user may not edit / decide this badge now (None = allowed): it must be awaiting review and
        the user must be its assigned reviewer (Reviewer_Band > Badge_Band, not the author) or a Guardian."""
        if not (self.current_user and badge):
            return "Badge not found."
        status = getattr(badge, "workflow_status", "")
        if status != "pending_review":
            return f"This badge is '{status or 'not submitted'}' and is no longer awaiting review, so it can't be edited."
        return store.badge_review_denied_reason(badge.id, self.current_user.id)

    _CYCLE_READONLY_SAFE_ACTIONS = {
        "login", "select_demo_account", "logout", "reset_demo_data", "go_back", "go_forward", "crumb_to",
        "nav_guardian", "select_earning_index", "select_reportee_earning_index", "qi_select_period", "pi_select_date", "pi_select_month", "open_pi_chart", "open_pi_ratings", "bu_select_person", "open_qi_file", "nav_cosmonaut", "nav_to_submit_badge", "select_goals_tab", "select_badges_tab", "set_dashboard_view", "select_reportee", "select_reportee_tab", "open_goal_proof_modal", "set_reportee_filter", "show_more_reportees", "toggle_reportee_menu",
        "save_contribution_option", "toggle_contribution_option", "open_contribution_option_modal", "set_contribution_filter", "show_more_contributors", "set_earning_filter", "show_more_earners",
        *EMPLOYEE_ACTIONS,
        "select_cycle", "select_cycle_year", "activate_cycle", "open_create_cycle_modal", "create_six_month_cycle", "save_cycle", "save_cycle_year", "pick_cycle_year", "open_cycle_metrics_modal", "edit_weightages", "save_weightages",
        "calculate_cycle_appraisals", "update_cycle_appraisal", "finalize_and_close_cycle", "open_cycle_end_confirm", "open_edit_cycle_modal", "update_cycle", "open_promote_confirm", "promote_cosmonaut", "cancel_promotion",
        "toggle_goals_criteria", "open_rating_modal",
        "view_cycle_candidate_detail", "filter_cycle_performance",
        "select_create_badge_band", "close_modal", "toggle_notifications_modal",
        "open_badge_detail_modal", "view_marksheet", "view_material_preview",
        "filter_materials_badge", "filter_materials_type", "view_submission_artifact",
        "filter_guardian_reviews",
        "filter_assessment_power", "filter_assessment_capability",
        "open_assessment_badge", "close_assessment_badge",
        "open_assessment_cosmonaut", "close_assessment_cosmonaut",
        "filter_guardian_allotment", "filter_badge_approval",
        "search_badge_approval", "open_badge_for_review", "open_badge_activity_log", "open_cosmonaut_badge_page", "open_reviewer_badge_review",
        "toggle_cosmonaut_badge_card", "open_cosmonaut_badge_preview",
        "filter_cosmo_requests", "search_cosmo_requests", "change_submission_target_badge",
        "change_results_badge", "select_results_marksheet", "open_badge_marksheet", "open_submission_review_page", "change_viewer_tab",
        "open_reviewer_assessment_page",
        "open_reviewer_badge_timeline_modal", "open_badge_timeline_mapping_modal", "open_badge_mapping_modal", "open_badge_timeline_modal", "open_allocated_project_modal", "open_allocated_project_page",
        "open_cosmonaut_reviewer_modal", "open_cosmonaut_timeline_modal", "open_cosmonaut_marksheet_modal", "select_marksheet_modal_tab", "open_cosmonaut_extension_modal",
        "view_allocated_project", "recalc_rubric_total", "select_mapping_band",
        "select_mapping_badge", "select_mapping_review_anchor", "set_mapping_review_direction",
        "set_mapping_review_duration", "set_mapping_review_mode", "set_mapping_date_range",
        "jump_mapping_calendar_today", "open_mapping_calendar_modal",
        "toggle_mapping_badge_card", "open_mapping_badge_detail", "sync_mapping_requests", "sync_badge_reviews",
        "change_mapping_calendar_month", "cancel_edit_band_mapping", "reset_mapping_selection",
        "view_saved_badge", "search_skills", "preview_new_badge", "open_locked_milestone_notice",
        "mark_announcement_as_read", "set_list_page"
    }

    # ==========================================================================
    # ACTION & EVENT HANDLER
    # ==========================================================================

    def _expire_overdue_mapping_requests(self):
        """24-hour rule: a pending mapping request nobody answered in time is auto-declined (and both sides are told)."""
        try:
            expired = store.expire_overdue_mapping_requests()
        except Exception as exc:  # the sweep must never block the action the user actually asked for
            print(f"[Controller] mapping-request expiry sweep failed: {exc!r}")
            return
        for req in expired:
            try:
                self._notify_mapping_request_expired(req)
            except Exception as exc:  # a failed notice must never undo the expiry or block the user's action
                print(f"[Controller] could not notify about expired request {req.get('id')}: {exc!r}")

    def _notify_mapping_request_expired(self, req: Dict[str, Any]):
        title = req.get("badge", "Badge")
        band = req.get("band", "")
        rev_name = req.get("reviewer_name", "The reviewer")
        store.add_activity(
            event_type="mapping_request_expired",
            actor_id="guardian_1",          # activity_events.actor_id must reference a real user
            actor_name="System (auto-expiry)",
            cosmonaut_id="",
            badge_id=req.get("badge_id", ""),
            summary=f"Mapping Request Expired for '{title}' (Band {band})",
            details=f"{rev_name} did not respond within 24 hours, so the request was treated as declined ({req.get('id', '')}).",
        )
        store.add_notification(
            recipient_id=req.get("reviewer_id", ""),
            title=f"Review Request Expired: {title}",
            message=f"You did not respond to the '{title}' (Band {band}) review request within 24 hours, so it was closed. Ask the Guardian to resend it.",
            link_section="c_project_requests",
            event_type="mapping_request_expired",
            related_badge_id=req.get("badge_id", ""),
        )
        store.add_notification(
            recipient_id="guardian_1",
            title=f"Mapping Request Expired: {title}",
            message=f"{rev_name} did not respond to the '{title}' (Band {band}) request within 24 hours. It is now counted as not accepted - resend it from the badge's request history.",
            link_section="g_mapping",
            event_type="mapping_request_expired",
            related_badge_id=req.get("badge_id", ""),
        )

    def _expire_overdue_badge_reviews(self):
        """48-hour rule: a badge review nobody decided in time is closed (badge kept as it is, reviewer keeps a read-only view)."""
        try:
            store.expire_overdue_badge_reviews()
        except Exception as exc:  # the sweep must never block the action the user actually asked for
            print(f"[Controller] badge-review expiry sweep failed: {exc!r}")

    def _follow_active_cycle(self):
        """A cosmonaut / reviewer who is already signed in moves to a NEW cycle the moment the Guardian starts it (their next click), instead of staying on the
        previous, now closed, one. Opening an older cycle on purpose (Choose Cycle) is respected until the next cycle starts. The Guardian is never moved."""
        user = self.current_user
        if user is None or self._is_guardian_user():
            return
        active_id = store.get_active_cycle_id()
        active = store.get_cycle(active_id)
        if not active or getattr(active, "status", "") not in ("active", "evaluating"):
            return
        if self.selected_cycle_id in (None, active_id) or self._manual_cycle_pick_for == active_id:
            return
        self.selected_cycle_id = active_id
        self.cosmonaut_expanded_badge_id = None
        self.cosmonaut_submission_badge_id = None
        self.cosmonaut_results_badge_id = None
        self.active_modal = None
        self.set_flash(f"'{active.name}' has started. It ends on {active.end_date}.", "info")

    def _close_overdue_cycles(self):
        """A cycle closes by itself the day after its end date (IST), for everybody at once; the Guardian can extend the end date before that."""
        try:
            closed = close_overdue_cycles(store, self._today_ist_iso())
            if closed:
                self.sync_storage(force_data=True)
        except Exception as exc:  # the sweep must never block the action the user actually asked for
            print(f"[Controller] cycle auto-close sweep failed: {exc!r}")

    def handle_event(self, action: str, payload_json: str = "{}"):
        self._popup_action = action
        self._expire_overdue_mapping_requests()
        self._expire_overdue_badge_reviews()
        self._close_overdue_cycles()
        self._follow_active_cycle()
        if action != "login" and self.current_user and not account_is_active(store, self.current_user.id):
            self.current_user, self.current_view, self.active_modal = None, "login", None
            action = "get_ui"
        if self.current_user and (action in self._OWN_CYCLE_ACTIONS or action in self._ABOUT_MEMBER_ACTIONS) and not self._cycle_member_for(action, payload_json):
            self.set_flash("You are not part of this cycle.", "error")
            self._last_render_source = f"action:{action}"
            self.render()
            return
        if action in self._GUARDIAN_ONLY_ACTIONS and not self._is_guardian_user():
            self.set_flash("You don't have permission for this action.", "error")
            print(f"[Controller] DENIED guardian-only action '{action}' for user "
                  f"{getattr(self.current_user, 'id', None)!r}")
            self._last_render_source = f"action:{action}"
            self.render()
            return
        eff_cid = self._get_effective_cycle_id()
        curr_cyc = store.get_cycle(eff_cid)
        if curr_cyc and getattr(curr_cyc, "status", "active") == "closed" and action not in self._CYCLE_READONLY_SAFE_ACTIONS:
            self.set_flash(
                f"'{curr_cyc.name}' is closed and view-only. Switch to the active cycle to make changes.",
                "error"
            )
            with store.cycle_scope(eff_cid):
                self.sync_storage()
                self.render()
            return
        with store.cycle_scope(eff_cid):
            try:
                result = self._handle_event_impl(action, payload_json)
                if action in self._STAR_SYNC_ACTIONS:
                    store.sync_star_events()                       # a decision that can earn or take back review points
                return result
            except ActionDenied as exc:
                self.set_flash(str(exc), "error")
            except StorageWriteError as exc:
                # The write was rolled back; discard any half-applied in-memory change and tell the user.
                try:
                    store.resync_from_database()
                except Exception:
                    pass
                self.set_flash("Your change wasn't saved because the system was busy. Please try again.", "error")
                print(f"[Controller] write failure during '{action}': {exc}")
            except Exception as exc:  # never leave the UI frozen on an unexpected handler error
                import traceback
                traceback.print_exc()
                self.set_flash("Something went wrong. Please try again.", "error")
                print(f"[Controller] unexpected error during '{action}': {exc!r}")
            self._last_render_source = f"action:{action}"
            self.render()

    def _handle_event_impl(self, action: str, payload_json: str = "{}"):
        import time
        if isinstance(payload_json, str) and payload_json.startswith("{") and action != "update_badge_prompt":
            try:
                payload = json.loads(payload_json)
            except Exception:
                payload = payload_json
        else:
            payload = payload_json

        # --- Pagination (pure UI state, safe in every cycle) ---
        if action == "set_list_page":
            if isinstance(payload, dict):
                key = str(payload.get("key", ""))[:160]
                try:
                    page = max(1, int(payload.get("page", 1)))
                except (TypeError, ValueError):
                    page = 1
                if key:
                    self.list_pages[key] = page
                    if len(self.list_pages) > 200:  # bound the per-session state
                        self.list_pages.pop(next(iter(self.list_pages)))
            self._last_render_source = "action:set_list_page"
            self.render()
            return

        # --- Authentication Actions ---
        if action == "login":
            self._reset_history()
            has_email_or_pwd = isinstance(payload, dict) and (
                "email" in payload or "password" in payload or bool(payload.get("require_password"))
            )
            if has_email_or_pwd:
                email_input = str(payload.get("email", "") or payload.get("username", "")).strip()
                pwd_input = payload.get("password", "")
                self.login_email_draft = email_input
                user, err_msg = store.authenticate_user(email_input, pwd_input, require_password=True)
            elif not _demo_mode_enabled():
                user, err_msg = None, "Password is required to sign in."
            else:
                ident = str(payload.get("username", "") if isinstance(payload, dict) else payload).strip().lower()
                user, err_msg = store.authenticate_user(ident, None, require_password=False)

            if user:
                self.login_error = None
                self.login_email_draft = ""
                self.current_user = user
                self.selected_cycle_id = store.get_active_cycle_id()
                user_roles = getattr(user, "roles", [user.role])
                is_guardian_user = (
                    user.id in ("guardian_1", "admin")
                    or user.role in ("guardian", "admin")
                    or "guardian" in user_roles
                    or "admin" in user_roles
                )
                if self._is_bu_head_user():
                    self.current_view = "b_ri"
                elif is_guardian_user:
                    self.current_view = "g_cycles"
                    self.create_badge_band = None
                else:
                    self.current_view = self.COSMONAUT_HOME_VIEW
                    self.cosmonaut_badges_tab = "badges"
                self.set_flash(_login_greeting(user.name), "success")
            else:
                self.current_user = None
                self.current_view = "login"
                self.login_error = err_msg or "Invalid email or password."
                self.set_flash(self.login_error, "error")

        elif action == "select_demo_account":
            self._reset_history()
            user_id = payload.get("user_id") if isinstance(payload, dict) else payload
            user = store.get_user_by_id(user_id) if _demo_mode_enabled() else None
            if not user and not _demo_mode_enabled():
                self.login_error = "Quick login is disabled. Please sign in with your email and password."
                self.set_flash(self.login_error, "error")
            if user:
                self.login_error = None
                self.login_email_draft = ""
                self.current_user = user
                self.selected_cycle_id = store.get_active_cycle_id()
                user_roles = getattr(user, "roles", [user.role])
                is_guardian_user = (user.id in ("guardian_1", "admin") or user.role in ("guardian", "admin") or "guardian" in user_roles or "admin" in user_roles)
                if self._is_bu_head_user():
                    self.current_view = "b_ri"
                elif is_guardian_user:
                    self.current_view = "g_cycles"
                    self.create_badge_band = None
                else:
                    self.current_view = self.COSMONAUT_HOME_VIEW
                    self.cosmonaut_badges_tab = "badges"
                self.set_flash(_login_greeting(user.name), "success")

        # --- Create Badge & Reviewer Approval Workflow ---
        elif action == "select_create_badge_band":
            from starapp.badge_generator import BAND_DEFAULT_OUTCOME_SENTENCES
            self._push_history()
            band = payload if isinstance(payload, str) else (payload.get("band", "") if isinstance(payload, dict) else "")
            band = band.strip() if band else None
            self.create_badge_band = band
            self.current_view = "g_create_badge"
            if band:
                self.create_badge_metadata["code"] = f"{band}-HDW-01"
                self.create_badge_metadata["title"] = f"Band {band} Systems & Hardware Architecture"
                self.create_badge_outcome_sentence = BAND_DEFAULT_OUTCOME_SENTENCES.get(band, "Identify CPU, memory, storage, and GPU components in a given system spec and describe their basic roles")
                # Do NOT pre-fill badge data: the Guardian pastes the badge JSON and previews it
                self.created_badge_data = None
                self.create_badge_json_text = ""
                self.create_badge_json_warnings = []
                self.create_badge_json_mismatch = None
                self.is_editing_badge = False
                revs = store.get_eligible_badge_reviewers(band)
                if revs:
                    self.create_badge_reviewer_id = revs[0]["id"]
                else:
                    self.create_badge_reviewer_id = None
            else:
                self.created_badge_data = None
            self.create_badge_json_error = None

        elif action in ["update_badge_power", "change_badge_power"]:
            power = payload if isinstance(payload, str) else payload.get("power", "Tech")
            self.create_badge_power = power
            self._drop_preview_if_selection_changed()

        elif action in ["update_badge_capability", "change_badge_capability"]:
            from starapp.badge_generator import CAPABILITY_SKILLS_MAP
            cap = payload if isinstance(payload, str) else payload.get("capability", "Data & Machine")
            self.create_badge_capability = cap
            valid_skills = CAPABILITY_SKILLS_MAP.get(cap, ["Hardware"])
            if self.create_badge_skill not in valid_skills:
                self.create_badge_skill = valid_skills[0]
            self._drop_preview_if_selection_changed()

        elif action in ["update_badge_skill", "change_badge_skill"]:
            skill = payload if isinstance(payload, str) else payload.get("skill", "Hardware")
            self.create_badge_skill = skill
            self._drop_preview_if_selection_changed()

        elif action == "change_badge_outcome_sentence":
            sent = payload if isinstance(payload, str) else payload.get("outcome_sentence", "")
            self.create_badge_outcome_sentence = sent

        elif action == "preview_badge_json":
            # The Guardian pasted / uploaded the badge JSON: check it, map it to its categories and show the preview. Nothing is saved yet.
            from starapp.badge_json import parse_badge_json, build_badge_data, MAX_JSON_CHARS
            from starapp.badge_generator import POWERS_LIST
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except Exception:
                    payload = {"text": payload}
            if not isinstance(payload, dict):
                payload = {}
            adopt = bool(payload.get("adopt"))
            text = payload.get("text") if isinstance(payload.get("text"), str) else ""
            if not text and adopt:
                text = self.create_badge_json_text
            self.create_badge_json_text = text[:MAX_JSON_CHARS + 1]           # one character over the limit is kept so the size check still fails
            self.create_badge_json_mismatch = None
            self.create_badge_json_warnings = []
            self.create_badge_json_error = None
            self.created_badge_data = None
            self.is_editing_badge = False
            all_caps, skills_for = self._badge_master_lists()
            if not self.create_badge_band:
                self.set_flash("Please select a band first.", "error")
            elif payload.get("file_error"):
                self.create_badge_json_error = str(payload.get("file_error"))[:200]
                self.set_flash(self.create_badge_json_error, "error")
            else:
                result = parse_badge_json(text, powers=POWERS_LIST, capabilities=all_caps, skills_for=skills_for)
                if not result["ok"]:
                    self.create_badge_json_error = "\n".join(result["errors"])
                    self.set_flash("The JSON has an error. Fix it and preview again.", "error")
                else:
                    sel = result["selection"]
                    current = {"power": self.create_badge_power, "capability": self.create_badge_capability, "skill": self.create_badge_skill}
                    if sel != current and not adopt:
                        self.create_badge_json_error = (
                            f"The JSON is for {sel['power']} > {sel['capability']} > {sel['skill']}, but "
                            f"{current['power']} > {current['capability']} > {current['skill']} is selected above. "
                            "Change the selection, or use the JSON's own selection."
                        )
                        self.create_badge_json_mismatch = sel
                        self.set_flash("The JSON doesn't match the selected Power, Capability and Skill.", "error")
                    else:
                        if sel != current:
                            self.create_badge_power, self.create_badge_capability, self.create_badge_skill = sel["power"], sel["capability"], sel["skill"]
                        self.created_badge_data = build_badge_data(result, self.create_badge_band)
                        self.create_badge_json_warnings = list(result["warnings"])
                        # saving a badge for a Band + Skill that already has one updates that badge: say so before the Guardian presses Save
                        try:
                            same = next((b for b in store.get_all_badges(cycle_id=store.get_active_cycle_id())
                                         if getattr(b, "target_band", "") == self.create_badge_band and str(getattr(b, "skill", "")).strip().lower() == sel["skill"].lower()), None)
                        except Exception:
                            same = None
                        if same is not None:
                            self.create_badge_json_warnings.append(
                                f'A badge for the skill "{sel["skill"]}" already exists in Band {self.create_badge_band} ("{same.title}"). Saving will update it.')
                        self.set_flash("Preview ready. Review it, then select Save Badge.", "success")

        elif action == "load_badge_json_sample":
            from starapp.badge_json import build_badge_json
            all_caps, _skills_for = self._badge_master_lists()
            self.create_badge_json_text = build_badge_json(self.create_badge_power, self.create_badge_capability, self.create_badge_skill, all_caps)
            self.create_badge_json_error = None
            self.create_badge_json_warnings = []
            self.create_badge_json_mismatch = None
            self.created_badge_data = None
            self.is_editing_badge = False

        elif action == "clear_badge_json":
            self.create_badge_json_text = ""
            self.create_badge_json_error = None
            self.create_badge_json_warnings = []
            self.create_badge_json_mismatch = None
            self.created_badge_data = None
            self.is_editing_badge = False

        elif action == "toggle_edit_badge":
            self.is_editing_badge = not self.is_editing_badge

        elif action == "toggle_topic_completion":
            topic_idx = None
            if isinstance(payload, int):
                topic_idx = payload
            elif isinstance(payload, str):
                try:
                    p_obj = json.loads(payload)
                    if isinstance(p_obj, dict):
                        topic_idx = p_obj.get("index")
                    elif isinstance(p_obj, int):
                        topic_idx = p_obj
                except Exception:
                    if payload.isdigit():
                        topic_idx = int(payload)
            elif isinstance(payload, dict):
                topic_idx = payload.get("index")

            if topic_idx is not None and self.created_badge_data and "learning_topics" in self.created_badge_data:
                topics = self.created_badge_data["learning_topics"]
                if 0 <= topic_idx < len(topics):
                    curr = topics[topic_idx]
                    curr_completed = curr.get("completed", False) or curr.get("status", "").lower() == "completed"
                    curr["completed"] = not curr_completed
                    curr["status"] = "Completed" if not curr_completed else "In Progress"

        elif action == "save_badge_edits":
            if isinstance(payload, str):
                try: payload = json.loads(payload)
                except Exception: payload = {}
            if isinstance(payload, dict) and self.created_badge_data:
                from starapp.badge_generator import apply_badge_edits
                apply_badge_edits(self.created_badge_data, payload)
                t = self.created_badge_data.get("title", "")
                self.created_badge_data["location"] = f"{t} -> {self.create_badge_skill} -> {self.create_badge_capability} -> {self.create_badge_power} -> Band {self.create_badge_band}"
                self.is_editing_badge = False
                self.set_flash("Your badge edits are saved.", "info")

        elif action == "save_generated_badge":
            payload_data = None
            if isinstance(payload, str) and payload.strip():
                try:
                    payload_data = json.loads(payload)
                except Exception:
                    payload_data = None
            elif isinstance(payload, dict):
                payload_data = payload

            if isinstance(payload_data, dict):
                if payload_data.get("band"):
                    self.create_badge_band = payload_data["band"]
                if payload_data.get("power"):
                    self.create_badge_power = payload_data["power"]
                if payload_data.get("capability"):
                    self.create_badge_capability = payload_data["capability"]
                if payload_data.get("skill"):
                    self.create_badge_skill = payload_data["skill"]
                if payload_data.get("badge_data") and isinstance(payload_data["badge_data"], dict):
                    self.created_badge_data = payload_data["badge_data"]
                    if "power" in self.created_badge_data:
                        self.create_badge_power = self.created_badge_data["power"]
                    if "capability" in self.created_badge_data:
                        self.create_badge_capability = self.created_badge_data["capability"]
                    if "skill" in self.created_badge_data:
                        self.create_badge_skill = self.created_badge_data["skill"]

            active_band = self.create_badge_band or "B1"
            if not self.created_badge_data:
                # A direct save (tests, scripts) with no previewed JSON builds the badge from the posted fields with the deterministic template.
                # The Create Badge page itself only shows Save Badge on a previewed badge.
                from starapp.badge_generator import generate_badge_data
                self.created_badge_data = generate_badge_data(
                    band=active_band,
                    power=self.create_badge_power,
                    capability=self.create_badge_capability,
                    skill=self.create_badge_skill,
                    outcome_sentence=self.create_badge_outcome_sentence
                )

            # Apply any direct DOM edit fields passed in payload
            if isinstance(payload_data, dict) and self.created_badge_data and isinstance(self.created_badge_data, dict):
                if payload_data.get("title"):
                    self.created_badge_data["title"] = str(payload_data["title"]).strip()
                if "description" in payload_data:
                    self.created_badge_data["description"] = str(payload_data["description"]).strip()
                if "outcomes" in payload_data:
                    if isinstance(payload_data["outcomes"], list):
                        self.created_badge_data["outcomes"] = payload_data["outcomes"]
                    elif isinstance(payload_data["outcomes"], str):
                        self.created_badge_data["outcomes"] = [o.strip() for o in payload_data["outcomes"].split("\n") if o.strip()]
                if "practice_prompt" in payload_data:
                    p_val = payload_data["practice_prompt"]
                    self.created_badge_data["practice_prompt"] = p_val
                    if "practice_project" not in self.created_badge_data or not isinstance(self.created_badge_data["practice_project"], dict):
                        self.created_badge_data["practice_project"] = {
                            "intro": "Want some hands-on practice? Use this prompt to generate a practice project.",
                            "prompt": p_val,
                            "footnote": "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to generate a practice project for this badge."
                        }
                    else:
                        self.created_badge_data["practice_project"]["prompt"] = p_val
                if "resources_prompt" in payload_data:
                    r_val = payload_data["resources_prompt"]
                    self.created_badge_data["resources_prompt"] = r_val
                    if "learning_resources" not in self.created_badge_data or not isinstance(self.created_badge_data["learning_resources"], dict):
                        self.created_badge_data["learning_resources"] = {
                            "intro": "Not sure where to start learning? Use this prompt to find free resources tailored to this badge.",
                            "prompt": r_val,
                            "footnote": "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to get relevant learning resources."
                        }
                    else:
                        self.created_badge_data["learning_resources"]["prompt"] = r_val
                if "topics" in payload_data and isinstance(payload_data["topics"], list):
                    from starapp.badge_json import keep_master_fields
                    self.created_badge_data["learning_topics"] = keep_master_fields(self.created_badge_data.get("learning_topics"), payload_data["topics"])

            if self.created_badge_data:
                self.created_badge_data["target_band"] = active_band
                if self.create_badge_power:
                    self.created_badge_data["power"] = self.created_badge_data.get("power") or self.create_badge_power
                if self.create_badge_capability:
                    self.created_badge_data["capability"] = self.created_badge_data.get("capability") or self.create_badge_capability
                if self.create_badge_skill:
                    self.created_badge_data["skill"] = self.created_badge_data.get("skill") or self.create_badge_skill

            saved_title = self.created_badge_data.get('title') if self.created_badge_data else "Badge"
            success, msg, b_obj = store.save_generated_badge(
                self.created_badge_data,
                creator_id=self.current_user.id if self.current_user else "guardian_1"
            )
            if success:
                saved_title = b_obj.title if b_obj else saved_title
                self.created_badge_data = None  # Hide badge preview, stays on band workspace!
                self.create_badge_json_text = ""
                self.create_badge_json_warnings = []
                self.create_badge_band = active_band  # Strictly preserve active band workspace!
                self.is_editing_badge = False
                self.set_flash(f"Badge '{saved_title}' saved successfully. Find it under Saved Badges.", "success")
            else:
                self.set_flash(msg, "error")

        elif action == "view_saved_badge":
            badge_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            b = store.get_badge(badge_id)
            if b:
                if b.prompt_json:
                    try:
                        self.created_badge_data = json.loads(b.prompt_json)
                    except Exception:
                        self.created_badge_data = None
                if not self.created_badge_data:
                    from starapp.badge_generator import generate_badge_data
                    self.created_badge_data = generate_badge_data(
                        band=getattr(b, "target_band", "B1"),
                        power=getattr(b, "power", "Tech"),
                        capability=getattr(b, "capability", "Data & Machine"),
                        skill=getattr(b, "skill", "Hardware"),
                        outcome_sentence=self.create_badge_outcome_sentence
                    )
                if self.created_badge_data and isinstance(self.created_badge_data, dict):
                    if not self.created_badge_data.get("practice_project"):
                        p_prompt = self.created_badge_data.get("practice_prompt") or getattr(b, "project_requirements", "")
                        if p_prompt:
                            self.created_badge_data["practice_project"] = {
                                "intro": "Want some hands-on practice? Use this prompt to generate a practice project.",
                                "prompt": p_prompt,
                                "footnote": "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to generate a practice project for this badge."
                            }
                    if not self.created_badge_data.get("learning_resources") and self.created_badge_data.get("resources_prompt"):
                        self.created_badge_data["learning_resources"] = {
                            "intro": "Not sure where to start learning? Use this prompt to find free resources tailored to this badge.",
                            "prompt": self.created_badge_data.get("resources_prompt"),
                            "footnote": "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to get relevant learning resources."
                        }
                self.create_badge_band = getattr(b, "target_band", "B1")
                self.create_badge_power = getattr(b, "power", "Tech")
                self.create_badge_capability = getattr(b, "capability", "Data & Machine")
                self.create_badge_skill = getattr(b, "skill", "Hardware")
                self.is_editing_badge = False
                self.set_flash(f"'{b.title}' is loaded and ready to edit.", "info")

        elif action == "add_custom_capability":
            if isinstance(payload, str):
                try:
                    p_obj = json.loads(payload)
                    cap_name = p_obj.get("name", payload) if isinstance(p_obj, dict) else payload
                except Exception:
                    cap_name = payload
            elif isinstance(payload, dict):
                cap_name = payload.get("name", "")
            else:
                cap_name = ""
            cap_name = cap_name.strip()
            if not cap_name:
                self.set_flash("Please enter a capability name.", "warning")
            else:
                success, msg = store.add_custom_capability(cap_name, created_by=self.current_user.id if self.current_user else "guardian_1")
                if success:
                    self.create_badge_capability = cap_name
                    skills = store.get_custom_skills(cap_name)
                    self.create_badge_skill = skills[0] if skills else f"{cap_name} Core"
                    self.set_flash(f"Capability '{cap_name}' added.", "success")
                else:
                    self.set_flash(msg, "warning")

        elif action == "update_badge_skill":
            skill = payload if isinstance(payload, str) else payload.get("skill", "Hardware")
            self.create_badge_skill = skill

        elif action == "add_custom_skill":
            target_cap = self.create_badge_capability or "Data & Machine"
            if isinstance(payload, str):
                try:
                    p_obj = json.loads(payload)
                    if isinstance(p_obj, dict):
                        skill_name = p_obj.get("name", payload)
                        target_cap = p_obj.get("capability") or target_cap
                    else:
                        skill_name = payload
                except Exception:
                    skill_name = payload
            elif isinstance(payload, dict):
                skill_name = payload.get("name", "")
                target_cap = payload.get("capability") or target_cap
            else:
                skill_name = ""

            skill_name = skill_name.strip()
            if not skill_name:
                self.set_flash("Please enter a skill name.", "warning")
            else:
                success, msg = store.add_custom_skill(skill_name, capability_name=target_cap, created_by=self.current_user.id if self.current_user else "guardian_1")
                if success:
                    self.create_badge_capability = target_cap
                    self.create_badge_skill = skill_name
                    self.set_flash(f"Skill '{skill_name}' added under '{target_cap}'.", "success")
                else:
                    self.set_flash(msg, "warning")

        elif action == "search_skills":
            self.create_badge_skill_search = payload if isinstance(payload, str) else payload.get("query", "")

        elif action == "select_badge_reviewer":
            rev_id = payload if isinstance(payload, str) else payload.get("reviewer_id", "")
            if self.create_badge_band:
                eligible, err_msg = store.verify_reviewer_eligibility(rev_id, self.create_badge_band)
                if not eligible:
                    self.set_flash(err_msg, "error")
                else:
                    self.create_badge_reviewer_id = rev_id
            else:
                self.create_badge_reviewer_id = rev_id

        elif action == "update_badge_prompt":
            if isinstance(payload, dict):
                if "prompt_json" in payload:
                    p_text = payload["prompt_json"]
                else:
                    p_text = json.dumps(payload, indent=2)
            else:
                p_text = str(payload)
            self.create_badge_prompt_json = p_text
            try:
                json.loads(p_text)
                self.create_badge_json_error = None
            except Exception as e:
                self.create_badge_json_error = str(e)

        elif action == "format_badge_prompt":
            try:
                p_obj = json.loads(self.create_badge_prompt_json)
                self.create_badge_prompt_json = json.dumps(p_obj, indent=2)
                self.create_badge_json_error = None
                self.set_flash("The JSON is formatted.", "info")
            except Exception as e:
                self.create_badge_json_error = f"Cannot format invalid JSON: {e}"
                self.set_flash(f"Invalid JSON: {e}", "error")

        elif action == "preview_new_badge":
            if isinstance(payload, dict):
                for k in ["code", "title", "category", "description", "learning_outcomes", "learning_topics", "project_requirements"]:
                    if k in payload and payload[k] is not None:
                        self.create_badge_metadata[k] = str(payload[k]).strip()
                if "prompt_json" in payload and payload["prompt_json"]:
                    self.create_badge_prompt_json = payload["prompt_json"]

            if not self.create_badge_band:
                self.set_flash("Please select a target band.", "error")
            elif self.create_badge_band == "B6":
                self.set_flash("B6 badges need an executive council review.", "error")
            elif not self.create_badge_reviewer_id:
                self.set_flash("Please select an eligible reviewer from a higher band.", "error")
            else:
                is_elig, elig_err = store.verify_reviewer_eligibility(self.create_badge_reviewer_id, self.create_badge_band)
                if not is_elig:
                    self.set_flash(f"That reviewer isn't eligible: {elig_err}", "error")
                else:
                    try:
                        parsed_prompt = json.loads(self.create_badge_prompt_json)
                        if not isinstance(parsed_prompt, dict) or "prompt" not in parsed_prompt:
                            self.set_flash("The JSON prompt must include a 'prompt' field.", "error")
                        else:
                            code = self.create_badge_metadata.get("code", "").strip()
                            title = self.create_badge_metadata.get("title", "").strip()
                            if not code or not title:
                                self.set_flash("Please enter a badge code and title.", "error")
                            else:
                                self.active_modal = "badge_creation_preview"
                                self.modal_payload = {
                                    "target_band": self.create_badge_band,
                                    "power": self.create_badge_power,
                                    "capability": self.create_badge_capability,
                                    "skill": self.create_badge_skill,
                                    "reviewer_id": self.create_badge_reviewer_id,
                                    "code": code,
                                    "title": title,
                                    "category": self.create_badge_metadata.get("category", "Systems Engineering"),
                                    "description": self.create_badge_metadata.get("description", ""),
                                    "learning_outcomes": self.create_badge_metadata.get("learning_outcomes", ""),
                                    "learning_topics": self.create_badge_metadata.get("learning_topics", ""),
                                    "project_requirements": self.create_badge_metadata.get("project_requirements", ""),
                                    "prompt_json": self.create_badge_prompt_json
                                }
                    except Exception as e:
                        self.create_badge_json_error = str(e)
                        self.set_flash(f"Invalid JSON prompt: {e}", "error")

        elif action == "create_badge":
            user_roles = getattr(self.current_user, "roles", [self.current_user.role]) if self.current_user else []
            if not self.current_user or ("guardian" not in user_roles and self.current_user.role != "guardian"):
                self.set_flash("Only Guardians and Training Mentors can create badges.", "error")
            else:
                draft = (
                    payload
                    if (isinstance(payload, dict) and (payload.get("code") or payload.get("title")))
                    else (self.modal_payload if self.modal_payload else self.create_badge_metadata)
                )
                code = draft.get("code", "").strip()
                title = draft.get("title", "").strip()
                band = draft.get("target_band", self.create_badge_band)
                power = draft.get("power", self.create_badge_power)
                cap = draft.get("capability", self.create_badge_capability)
                skill = draft.get("skill", self.create_badge_skill)
                reviewer_id = draft.get("reviewer_id", self.create_badge_reviewer_id)
                prompt_json = draft.get("prompt_json", self.create_badge_prompt_json)

                all_b = store.get_all_badges()
                existing_badge_id = draft.get("badge_id") or draft.get("id")
                if not existing_badge_id:
                    # Check if there is an existing pending_review badge with this code
                    matching_pending = [b for b in all_b if b.code.lower() == code.lower() and getattr(b, "workflow_status", "") == "pending_review"]
                    if matching_pending:
                        existing_badge_id = matching_pending[0].id
                    else:
                        # If a published badge already uses this code, add a clean numeric increment
                        published_matching = [b for b in all_b if b.code.lower() == code.lower() and getattr(b, "workflow_status", "") != "pending_review"]
                        if published_matching:
                            code = f"{code}-{len(published_matching) + 1}"
                        existing_badge_id = f"badge_{code.lower().replace('-', '_')}"

                badge_id = existing_badge_id
                raw_outcomes = draft.get("learning_outcomes", "")
                if isinstance(raw_outcomes, list):
                    outcomes = [str(o).strip() for o in raw_outcomes if str(o).strip()]
                else:
                    outcomes = [o.strip() for o in str(raw_outcomes).replace("\n", ",").split(",") if o.strip()]
                raw_topics = draft.get("learning_topics", "")
                if isinstance(raw_topics, list):
                    topics = [str(t).strip() for t in raw_topics if str(t).strip()]
                else:
                    topics = [t.strip() for t in str(raw_topics).replace("\n", ",").split(",") if t.strip()]

                success, msg, *_ = store.create_badge_for_review(
                    badge_id=badge_id,
                    code=code,
                    title=title,
                    category=draft.get("category", "Systems Engineering"),
                    description=draft.get("description", ""),
                    target_band=band,
                    power=power,
                    capability=cap,
                    skill=skill,
                    prompt_json=prompt_json,
                    creator_id=self.current_user.id,
                    reviewer_id=reviewer_id,
                    learning_outcomes=outcomes,
                    learning_topics=topics,
                    project_requirements=draft.get("project_requirements", "")
                )

                if success:
                    rev_user = store.get_user_by_id(reviewer_id)
                    rev_name = rev_user.name if rev_user else reviewer_id
                    self.set_flash(f"Badge '{code}: {title}' sent to {rev_name} for approval.", "success")
                    self.active_modal = None
                    self.modal_payload = {}
                    self.current_view = "g_badge_approval"
                else:
                    self.set_flash(f"The badge wasn't created: {msg}", "error")

        elif action == "filter_badge_approval":
            self.badge_approval_filter = payload if isinstance(payload, str) else payload.get("filter", "all")

        elif action == "search_badge_approval":
            self.badge_approval_search = payload if isinstance(payload, str) else payload.get("query", "")

        elif action == "open_badge_for_review":
            b_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            if badge:
                self.active_modal = "badge_inspect"
                self.modal_payload = {"badge_id": b_id}
            else:
                self.set_flash("We couldn't find that badge.", "warning")

        elif action == "open_badge_activity_log":
            b_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            b_id = str(b_id).strip().replace('"', '')
            if store.get_badge(b_id):
                self.active_modal = "badge_activity_log"
                self.modal_payload = {"badge_id": b_id}
            else:
                self.set_flash("We couldn't find that badge.", "warning")

        elif action in ("open_cosmonaut_badge_page", "toggle_cosmonaut_badge_card", "open_cosmonaut_badge_preview"):
            b_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            b_id = str(b_id).strip().replace('"', '')
            if action == "toggle_cosmonaut_badge_card" and self.current_view == "c_badge_detail" and self.cosmonaut_submission_badge_id == b_id:
                self._push_history()
                self.cosmonaut_expanded_badge_id = None
                self.current_view = "c_submission"
            else:
                self._push_history()
                self.cosmonaut_expanded_badge_id = b_id
                self.cosmonaut_submission_badge_id = b_id
                self.current_view = "c_badge_detail"
            self.active_modal = None

        elif action == "edit_submitted_badge":
            b_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            if not badge:
                self.set_flash("We couldn't find that badge.", "warning")
            else:
                user_roles = getattr(self.current_user, "roles", [self.current_user.role]) if self.current_user else []
                is_assigned = (getattr(badge, "assigned_reviewer_id", "") == (self.current_user.id if self.current_user else ""))
                is_guardian = "guardian" in user_roles
                if not (is_assigned or is_guardian):
                    self.set_flash("Only the assigned reviewer or Guardian can edit this submission.", "error")
                else:
                    self.active_modal = "badge_reviewer_edit"
                    self.modal_payload = {"badge_id": b_id}

        elif action == "open_reviewer_badge_review":
            b_id = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            b_id = str(b_id).strip().replace('"', '')
            badge = store.get_badge(b_id)
            if not badge:
                self.set_flash("We couldn't find that badge.", "warning")
            elif not self._can_open_badge_review(badge):
                raise ActionDenied("This badge was not sent to you for review.")
            else:
                self._push_history()
                self.reviewer_review_badge_id = b_id
                self.reviewer_review_editing = False
                self.current_view = "c_badge_review"
                self.active_modal = None

        elif action == "toggle_reviewer_badge_edit":
            badge = store.get_badge(self.reviewer_review_badge_id) if self.reviewer_review_badge_id else None
            denied = self._badge_review_edit_denied(badge) if badge else "Badge not found."
            if self.reviewer_review_editing:
                self.reviewer_review_editing = False        # cancelling an edit is always allowed
            elif denied:
                self.set_flash(denied, "error")
            else:
                self.reviewer_review_editing = True

        elif action == "save_reviewer_badge_edits":
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except Exception:
                    payload = {}
            badge = store.get_badge(self.reviewer_review_badge_id) if self.reviewer_review_badge_id else None
            denied = self._badge_review_edit_denied(badge) if badge else "Badge not found."
            if denied:
                self.set_flash(denied, "error")
            elif not isinstance(payload, dict):
                self.set_flash("There are no changes to save.", "warning")
            else:
                from starapp.badge_generator import structured_badge_from_row, apply_badge_edits
                data = structured_badge_from_row(badge)
                apply_badge_edits(data, payload)
                new_title = str(data.get("title", "")).strip()
                band = getattr(badge, "target_band", "") or "B1"
                clash = next((o for o in store.get_all_badges(cycle_id=getattr(badge, "cycle_id", None))
                              if o.id != badge.id and getattr(o, "target_band", "") == band and o.title.strip().lower() == new_title.lower()), None)
                if not new_title or not data.get("outcomes"):
                    self.set_flash("Add a badge title and at least one outcome.", "warning")
                elif clash:
                    self.set_flash(f"Band {band} already has a badge titled '{clash.title}'. Choose another title.", "warning")
                else:
                    skill, cap, power = getattr(badge, "skill", ""), getattr(badge, "capability", ""), getattr(badge, "power", "")
                    data["location"] = f"{new_title} -> {skill} -> {cap} -> {power} -> Band {band}"
                    data["reviewed_by"] = self.current_user.name
                    data["reviewed_at"] = current_iso_timestamp()
                    updates = {
                        "title": new_title,
                        "description": data.get("description", ""),
                        "learning_outcomes": data["outcomes"],
                        "learning_topics": [t.get("title", "") for t in data.get("learning_topics", []) if isinstance(t, dict)],
                        "project_requirements": data.get("practice_prompt", ""),
                        "prompt_json": json.dumps(data, indent=2),
                    }
                    ok, msg = store.update_badge_by_reviewer(badge.id, self.current_user.id, updates)
                    if ok:
                        self.reviewer_review_editing = False
                        if badge.creator_id and badge.creator_id != self.current_user.id:
                            store.add_notification(
                                recipient_id=badge.creator_id,
                                title=f"Badge edited by reviewer: {new_title}",
                                message=f"{self.current_user.name} corrected '{new_title}' (Band {band}) during review. The saved badge now shows the reviewer's changes.",
                                link_section="g_create_badge", event_type="badge_edited", related_badge_id=badge.id,
                            )
                        self.set_flash(f"Changes to '{new_title}' saved. It still awaits your decision.", "success")
                    else:
                        self.set_flash(f"Your changes weren't saved: {msg}", "error")

        elif action == "save_reviewed_badge":
            b_id = payload.get("badge_id") if isinstance(payload, dict) else ""
            badge = store.get_badge(b_id)
            if not badge:
                self.set_flash("We couldn't find that badge.", "warning")
            else:
                user_roles = getattr(self.current_user, "roles", [self.current_user.role]) if self.current_user else []
                is_assigned = (getattr(badge, "assigned_reviewer_id", "") == (self.current_user.id if self.current_user else ""))
                is_guardian = "guardian" in user_roles
                if not (is_assigned or is_guardian):
                    self.set_flash("Only the assigned reviewer or Guardian can save edits.", "error")
                else:
                    updates = {
                        "title": payload.get("title", badge.title),
                        "power": payload.get("power", getattr(badge, "power", "Tech")),
                        "capability": payload.get("capability", getattr(badge, "capability", "Data & Machine")),
                        "skill": payload.get("skill", getattr(badge, "skill", "Hardware")),
                        "description": payload.get("description", badge.description),
                        "learning_outcomes": payload.get("learning_outcomes", badge.learning_outcomes),
                        "learning_topics": payload.get("learning_topics", badge.learning_topics),
                        "project_requirements": payload.get("project_requirements", badge.project_requirements),
                        "prompt_json": payload.get("prompt_json", getattr(badge, "prompt_json", "{}"))
                    }
                    reviewer_id = self.current_user.id if self.current_user else "reviewer_1"
                    reviewer_name = self.current_user.name if self.current_user else "Reviewer"
                    success, msg = store.update_badge_by_reviewer(b_id, reviewer_id, updates)
                    if success:
                        notes_val = payload.get("notes", "")
                        if notes_val and store.db and store.db.conn:
                            try:
                                store.db.conn.execute("UPDATE badge_review_events SET notes = ? WHERE badge_id = ? AND actor_id = ? ORDER BY timestamp DESC LIMIT 1", (notes_val, b_id, reviewer_id))
                            except Exception:
                                pass
                        if payload.get("and_approve", False):
                            ok, app_msg = store.approve_badge(b_id, reviewer_id, reviewer_name, notes=notes_val)
                            if ok:
                                self.set_flash(f"Badge '{badge.code}: {updates['title']}' updated and approved.", "success")
                            else:
                                self.set_flash(f"Edits saved, but approval failed: {app_msg}", "warning")
                        else:
                            self.set_flash(f"Changes to '{badge.code}' saved successfully. It still awaits approval.", "success")
                        self.active_modal = None
                        self.modal_payload = {}
                    else:
                        self.set_flash(f"The badge wasn't updated: {msg}", "error")

        elif action == "confirm_approve_badge":
            b_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            if not badge:
                self.set_flash("We couldn't find that badge.", "warning")
            else:
                user_roles = getattr(self.current_user, "roles", [self.current_user.role]) if self.current_user else []
                if "badge_reviewer" not in user_roles:
                    self.set_flash("Only badge reviewers can approve badges.", "error")
                else:
                    self.active_modal = "badge_approval_confirm"
                    self.modal_payload = {"badge_id": b_id}

        elif action == "approve_submitted_badge":
            b_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            if not badge:
                self.set_flash("We couldn't find that badge.", "warning")
            else:
                user_roles = getattr(self.current_user, "roles", [self.current_user.role]) if self.current_user else []
                if "badge_reviewer" not in user_roles:
                    self.set_flash("Only badge reviewers can approve badges.", "error")
                else:
                    success, msg = store.approve_badge(b_id, self.current_user.id)
                    if success:
                        self.set_flash(f"Badge '{badge.code}: {badge.title}' is approved.", "success")
                        self.active_modal = None
                        self.modal_payload = {}
                    else:
                        self.set_flash(f"The badge wasn't approved: {msg}", "error")

        elif action == "send_badge_review_request":
            if isinstance(payload, str) and payload.strip():
                try:
                    payload = json.loads(payload)
                except Exception:
                    payload = {}
            b_id = payload.get("badge_id", "")
            r_id = payload.get("reviewer_id", "")
            if not b_id or not r_id:
                self.set_flash("Please select an eligible reviewer from a higher band.", "warning")
            else:
                creator_id = self.current_user.id if self.current_user else "guardian_1"
                success, msg = store.assign_and_request_badge_review(b_id, r_id, creator_id)
                if success:
                    self.set_flash(msg, "success")
                    if self.active_modal in ("badge_reviewer_edit", "badge_reviewer_manage"):
                        self.active_modal = None
                        self.modal_payload = {}
                else:
                    self.set_flash(msg, "error")

        elif action == "manage_badge_reviewer":
            b_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            b_id = str(b_id).strip().replace('"', '')
            if store.get_badge(b_id):
                self.active_modal = "badge_reviewer_manage"
                self.modal_payload = {"badge_id": b_id}
            else:
                self.set_flash("We couldn't find that badge.", "warning")

        elif action == "cancel_badge_reviewer":
            b_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            b_id = str(b_id).strip().replace('"', '')
            if not store.get_badge(b_id):
                self.set_flash("We couldn't find that badge.", "warning")
            else:
                actor_id = self.current_user.id if self.current_user else "guardian_1"
                success, msg = store.cancel_badge_review_request(b_id, actor_id)
                self.set_flash(msg, "success" if success else "error")
                if success and self.active_modal in ("badge_reviewer_edit", "badge_reviewer_manage"):
                    self.active_modal = None
                    self.modal_payload = {}

        elif action == "confirm_return_badge":
            b_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            if not badge:
                self.set_flash("We couldn't find that badge.", "warning")
            else:
                self.active_modal = "badge_reviewer_return"
                self.modal_payload = {"badge_id": b_id}

        elif action == "return_submitted_badge":
            if isinstance(payload, str) and payload.strip():
                try:
                    payload = json.loads(payload)
                except Exception:
                    payload = {"badge_id": payload}
            b_id = payload.get("badge_id", "")
            notes = payload.get("notes", "")
            badge = store.get_badge(b_id)
            if not badge:
                self.set_flash("We couldn't find that badge.", "warning")
            else:
                rev_id = self.current_user.id if self.current_user else "guardian_1"
                rev_name = self.current_user.name if self.current_user else "Reviewer"
                success, msg = store.return_badge(b_id, rev_id, rev_name, notes)
                if success:
                    self.set_flash(f"Badge '{badge.code}' returned with your feedback.", "info")
                    self.active_modal = None
                    self.modal_payload = {}
                else:
                    self.set_flash(msg, "error")

        elif action == "filter_cosmo_requests":
            self.cosmo_requests_tab = payload if isinstance(payload, str) else payload.get("tab", "all")

        elif action == "search_cosmo_requests":
            self.cosmo_requests_search = payload if isinstance(payload, str) else payload.get("query", "")

        elif action == "logout":
            leaving = self.current_user.name if self.current_user else ""
            self.current_user = None
            self.current_view = "login"
            self.active_modal = None
            self.login_error = None
            self.login_email_draft = ""
            self._reset_history()
            self.set_flash(f"Goodbye, {leaving}. You have been signed out." if leaving else "You have been signed out.", "info")

        elif action == "reset_demo_data":
            store.reset_to_seed()
            self.selected_cycle_id = store.get_active_cycle_id()
            self.active_modal = None
            self._reset_history()
            self.set_flash("Demo data has been restored.", "success")

        # --- 6-Month Cycle & Performance Management Actions ---
        elif action == "select_cycle_year":                                  # the cycles page shows one performance year (its H1 and H2) at a time
            self.cycles_year = str(payload.get("year", "") if isinstance(payload, dict) else payload or "").strip().strip('"')[:11]

        elif action == "select_cycle":
            self.cycles_year = ""                                            # opening a cycle makes the page follow that cycle's year
            c_id = payload if isinstance(payload, str) else payload.get("cycle_id", "")
            c_id = str(c_id).strip().replace('"', '')
            cyc = store.get_cycle(c_id)
            if cyc and getattr(cyc, "status", "") == "upcoming":
                self.set_flash(f"'{cyc.name}' hasn't started. Start it to open it.", "info")
            elif cyc:
                self.selected_cycle_id = cyc.id
                self._manual_cycle_pick_for = store.get_active_cycle_id() if cyc.id != store.get_active_cycle_id() else ""
                self.cosmonaut_expanded_badge_id = None
                self.cosmonaut_submission_badge_id = None
                self.cosmonaut_results_badge_id = None
                self.selected_review_sub_id = None
                self.assessment_selected_badge_id = None
                self.assessment_selected_cosmonaut_id = None
                self.selected_guardian_cosmo_id = "all"
                self.created_badge_data = None
                self.mapping_selected_badge = ""
                self.mapping_selected_badge_id = ""
                self.editing_mapping_id = None
                self.active_modal = None
                st_note = "Previous Cycle Archive (Filtered View)" if cyc.status == "closed" else "Active Cycle"
                if self._is_guardian_user():
                    self.set_flash(f"Now viewing {cyc.name} ({cyc.start_date} → {cyc.end_date}), {st_note}.", "info")
                else:                                                      # cosmonauts / reviewers: plain words
                    self.set_flash(f"Now viewing {cyc.name}" + (", which has ended and is view-only." if cyc.status == "closed" else ", the active cycle."), "info")
                self.sync_storage()
                self._last_render_source = f"action:{action}"
                with store.cycle_scope(cyc.id):
                    self.render()
                return
            else:
                self.set_flash("We couldn't find that cycle.", "error")

        elif action == "open_cycle_members":
            data = payload if isinstance(payload, dict) else {}
            target = store.get_cycle(str(data.get("cycle_id", "")))
            if target and target.status != "closed":
                self.active_modal, self.modal_payload = "cycle_members", {"cycle_id": target.id}
            else:
                self.set_flash("An ended cycle can't be changed.", "error")

        elif action == "save_cycle_members":
            data = payload if isinstance(payload, dict) else {}
            cid, chosen = str(data.get("cycle_id", "")), data.get("members")
            staff = [p["id"] for p in company.employees(store) if p["active"]]
            ok, msg = members.save(store, self.current_user, cid, chosen if isinstance(chosen, list) else [], staff)
            if not ok:
                self.set_flash(msg, "error")                                   # the dialog stays open
            else:
                self.active_modal, self.modal_payload = None, {}
                if data.get("start"):
                    self.handle_event("activate_cycle", json.dumps({"cycle_id": cid}))
                    return
                self.set_flash(msg, "success")
                self.sync_storage(force_data=True)

        elif action == "activate_cycle" and not (isinstance(payload, dict) and payload.get("confirmed")) and self._cycle_start_warning(payload):
            pass                                                           # the warning dialog is open: nothing starts until the Guardian confirms

        elif action == "activate_cycle":
            c_id = payload if isinstance(payload, str) else payload.get("cycle_id", "")
            c_id = str(c_id).strip().replace('"', '')
            creator_id = self.current_user.id if self.current_user else "guardian_1"
            ok, msg, act_cyc = activate_cycle(c_id, store, actor_id=creator_id)
            if ok and act_cyc:
                self.selected_cycle_id = act_cyc.id
                self.created_badge_data = None
                self.mapping_selected_badge = ""
                self.mapping_selected_badge_id = ""
                self.editing_mapping_id = None
                self.active_modal = None
                self.set_flash(msg, "success")
                self.sync_storage(force_data=True)
                self._last_render_source = f"action:{action}"
                with store.cycle_scope(act_cyc.id):
                    self.render()
                return
            else:
                self.set_flash(msg, "error")

        elif action == "open_create_cycle_modal":
            self.active_modal = "create_cycle_modal"
            self.modal_payload = {}

        elif action == "open_cycle_metrics_modal":
            self.active_modal = "cycle_metrics_modal"
            self.modal_payload = {}

        elif action == "edit_weightages":
            self.active_modal = "cycle_metrics_modal"
            self.modal_payload = {"editing": True}

        elif action == "save_weightages":
            ok, msg = weightages.save(store.db.conn, payload)
            if ok:
                self.modal_payload = {}                             # back to the table, now showing what was saved
                self.set_flash(msg, "success")
                self.sync_storage(force_data=True)
            else:
                self.set_flash(msg, "error")                        # the editor stays open so nothing typed is lost

        elif action == "open_edit_cycle_modal":
            p_dict = payload if isinstance(payload, dict) else {}
            c_id = str(p_dict.get("cycle_id") or "") if isinstance(payload, dict) else str(payload or "").strip().replace('"', '')
            cyc = store.get_cycle(c_id or self._get_effective_cycle_id())
            if not cyc:
                self.set_flash("We couldn't find that cycle.", "error")
            elif getattr(cyc, "status", "") == "closed":
                self.set_flash(f"'{cyc.name}' has ended and can't be edited.", "error")
            else:
                self.active_modal = "edit_cycle_modal"
                self.modal_payload = {"cycle_id": cyc.id}

        elif action == "update_cycle":
            p_dict = payload if isinstance(payload, dict) else {}
            ok, msg, upd = update_cycle_dates(
                store, str(p_dict.get("cycle_id", "") or ""), str(p_dict.get("end_date", "") or ""), str(p_dict.get("rating_start", "") or ""),
                start_date=str(p_dict.get("start_date", "") or ""), actor_id=self.current_user.id if self.current_user else "guardian_1",
                today_iso=self._today_ist_iso())
            if ok:
                self.active_modal = None
                self.modal_payload = {}
                self.set_flash(msg, "success")
                self.sync_storage(force_data=True)
            else:
                self.set_flash(msg, "error")                                # the dialog stays open so nothing typed is lost

        elif action == "save_cycle":
            p_dict = payload if isinstance(payload, dict) else {}
            ok, msg, new_cyc = schedule_cycle(store, p_dict.get("name", ""), p_dict.get("code", ""), p_dict.get("start_date", ""), p_dict.get("end_date", ""),
                                              created_by=self.current_user.id if self.current_user else "guardian_1",
                                              rating_start=str(p_dict.get("rating_start", "") or ""))
            if ok:
                self.active_modal = None
                self.modal_payload = {}
                self.current_view = "g_cycles"
                self.set_flash(msg, "success")
                self.sync_storage(force_data=True)
            else:
                self.set_flash(msg, "error")                                # the dialog stays open so nothing typed is lost

        elif action == "pick_cycle_year":                                    # the New cycle dialog: another performance year -> its dates are filled in again
            self.modal_payload = {"year": str(payload.get("year", "") if isinstance(payload, dict) else payload or "").strip().strip('"')[:11]}

        elif action == "save_cycle_year":
            p_dict = payload if isinstance(payload, dict) else {}
            halves = [{"start_date": p_dict.get(f"h{n}_start", ""), "end_date": p_dict.get(f"h{n}_end", ""), "rating_start": p_dict.get(f"h{n}_rating", "")} for n in (1, 2)]
            ok, msg, _saved = schedule_cycle_year(store, str(p_dict.get("year", "")), halves, created_by=self.current_user.id if self.current_user else "guardian_1")
            if ok:
                self.active_modal = None
                self.modal_payload = {}
                self.current_view = "g_cycles"
                self.set_flash(msg, "success")
                self.sync_storage(force_data=True)
            else:
                self.set_flash(msg, "error")                                # the dialog stays open so nothing typed is lost

        elif action == "create_six_month_cycle":
            p_dict = payload if isinstance(payload, dict) else {}
            creator_id = self.current_user.id if self.current_user else "guardian_1"
            ok, msg, new_cyc = create_new_six_month_cycle(
                store=store,
                name=p_dict.get("name", ""),
                start_date=p_dict.get("start_date", ""),
                end_date=p_dict.get("end_date", ""),
                code=p_dict.get("code", ""),
                created_by=creator_id,
                clone_badges_from_cycle_id=p_dict.get("clone_badges_from_cycle_id", ""),
                auto_close_previous=bool(p_dict.get("auto_close_previous", False)),
                notes=p_dict.get("notes", ""),
                set_as_active=bool(p_dict.get("set_as_active", True))
            )
            if ok and new_cyc:
                self.selected_cycle_id = new_cyc.id
                self.created_badge_data = None
                self.create_badge_band = None
                self.mapping_selected_badge = ""
                self.mapping_selected_badge_id = ""
                self.editing_mapping_id = None
                self.active_modal = None
                self.current_view = "g_cycles"
                self.set_flash(msg, "success")
                self.sync_storage(force_data=True)
                self._last_render_source = f"action:{action}"
                with store.cycle_scope(new_cyc.id):
                    self.render()
                return
            else:
                self.set_flash(msg, "error")

        elif action == "calculate_cycle_appraisals":
            p_dict = payload if isinstance(payload, dict) else {}
            c_id = p_dict.get("cycle_id") or self._get_effective_cycle_id()
            actor_id = self.current_user.id if self.current_user else "guardian_1"
            saved = calculate_and_save_cycle_appraisals(c_id, store, actor_id=actor_id)
            self.set_flash(f"Performance calculated for {len(saved)} members.", "success")

        elif action == "update_cycle_appraisal":
            p_dict = payload if isinstance(payload, dict) else {}
            c_id = p_dict.get("cycle_id") or self._get_effective_cycle_id()
            u_id = p_dict.get("user_id", "")
            cyc = store.get_cycle(c_id)
            if cyc and cyc.status == "closed":
                self.set_flash("Appraisals in a closed cycle can't be edited.", "error")
            elif u_id:
                calculate_and_save_cycle_appraisals(c_id, store, actor_id=self.current_user.id if self.current_user else "guardian_1", preserve_manual_overrides=True)
                app_obj = store.get_cycle_appraisal(c_id, u_id)
                if app_obj:
                    base_sal = float(p_dict.get("base_salary", app_obj.base_salary) or 0.0)
                    hike_pct = float(p_dict.get("approved_hike_pct", app_obj.approved_hike_pct) or 0.0)
                    bonus_amt = float(p_dict.get("bonus_amount", app_obj.bonus_amount) or 0.0)
                    promo_band = str(p_dict.get("recommended_promotion_band", "") or "")
                    remarks = str(p_dict.get("guardian_remarks", "") or "")
                    hike_amt = round(base_sal * (hike_pct / 100.0), 2) if base_sal > 0 else 0.0
                    new_sal = round(base_sal + hike_amt, 2) if base_sal > 0 else 0.0

                    app_obj.base_salary = base_sal
                    app_obj.approved_hike_pct = hike_pct
                    app_obj.hike_amount = hike_amt
                    app_obj.new_salary = new_sal
                    app_obj.bonus_amount = bonus_amt
                    app_obj.recommended_promotion_band = promo_band
                    app_obj.guardian_remarks = remarks
                    app_obj.status = "adjusted"
                    store.save_cycle_appraisal(app_obj)

                    # Also update base salary inside cycle_enrollments
                    enr = next((e for e in store.get_cycle_enrollments(c_id) if e.user_id == u_id), None)
                    if enr:
                        enr.base_salary = base_sal
                        store.save_cycle_enrollment(enr)

                    self.active_modal = None
                    self.set_flash(f"Appraisal saved with a {hike_pct:.1f}% hike.", "success")

        elif action == "finalize_and_close_cycle":
            p_dict = payload if isinstance(payload, dict) else {}
            c_id = p_dict.get("cycle_id") or self._get_effective_cycle_id()
            actor_id = self.current_user.id if self.current_user else "guardian_1"
            ok, msg = finalize_and_close_cycle(c_id, store, actor_id=actor_id)
            self.active_modal = None                                       # the End Cycle dialog (if it was open) is done either way
            self.modal_payload = {}
            self.set_flash(msg, "success" if ok else "error")
            if ok:
                self.sync_storage(force_data=True)

        elif action == "open_cycle_end_confirm":
            p_dict = payload if isinstance(payload, dict) else {}
            c_id = str(p_dict.get("cycle_id") or self._get_effective_cycle_id())
            cyc = store.get_cycle(c_id)
            if not cyc:
                self.set_flash("We couldn't find that cycle.", "error")
            elif getattr(cyc, "status", "") not in ("active", "evaluating"):
                self.set_flash(f"'{cyc.name}' isn't running, so there's nothing to end.", "error")
            else:
                self.active_modal = "cycle_end_confirm"
                self.modal_payload = {"cycle_id": c_id}

        elif action == "filter_cycle_performance":
            p_dict = payload if isinstance(payload, dict) else {}
            if "band_filter" in p_dict:
                self.cycle_band_filter = p_dict["band_filter"] or "all"
            if "q" in p_dict:
                self.cycle_q = " ".join(str(p_dict["q"] or "").split())[:60]

        elif action == "view_cycle_candidate_detail":
            p_dict = payload if isinstance(payload, dict) else {}
            self.active_modal = "cycle_candidate_detail_modal"
            self.modal_payload = {
                "cycle_id": p_dict.get("cycle_id") or self._get_effective_cycle_id(),
                "user_id": p_dict.get("user_id", "")
            }

        # --- Navigation Actions ---
        elif action == "crumb_to":
            apply_crumb(self, str(payload if isinstance(payload, str) else (payload or {}).get("key", "")).strip().strip('"'))
        elif action == "go_back":
            if self.active_modal:
                self.active_modal = None
                self.modal_payload = {}
            elif self.current_view == "c_goals" and self.cosmonaut_goals_tab == "earning" and self.earning_index_tab:
                self.earning_index_tab = ""                       # an opened Earning index closes to the list of the three indexes
            elif self.current_view == "c_reportees" and self.reportee_tab == "earning" and self.reportee_index_tab:
                self.reportee_index_tab = ""
            elif self.current_view == "g_create_badge" and self.create_badge_band:
                self.create_badge_band = None
            elif self.current_view == "g_reviews" and getattr(self, "assessment_selected_cosmonaut_id", None):
                self.assessment_selected_cosmonaut_id = None
            elif self.current_view == "g_reviews" and getattr(self, "assessment_selected_badge_id", None):
                self.assessment_selected_badge_id = None
            elif hasattr(self, "view_history") and self.view_history:
                self.forward_history = (self.forward_history + [self._location_entry()])[-30:]      # so the Forward arrow can come back here
                prev_entry = self.view_history.pop()
                while (
                    self.view_history
                    and prev_entry.get("view") == self.current_view
                    and prev_entry.get("band") == self.create_badge_band
                    and prev_entry.get("assessment_badge_id") == getattr(self, "assessment_selected_badge_id", None)
                    and prev_entry.get("assessment_cosmo_id") == getattr(self, "assessment_selected_cosmonaut_id", None)
                ):
                    prev_entry = self.view_history.pop()

                prev_view = prev_entry.get("view", "")
                if prev_view:
                    self.current_view = prev_view
                    self.create_badge_band = prev_entry.get("band")
                    if "assessment_badge_id" in prev_entry:
                        self.assessment_selected_badge_id = prev_entry.get("assessment_badge_id")
                    if "assessment_cosmo_id" in prev_entry:
                        self.assessment_selected_cosmonaut_id = prev_entry.get("assessment_cosmo_id")
                elif self.current_view == "g_create_badge":
                    self.create_badge_band = None
                else:
                    is_guard = (self.current_user and (self.current_user.id == "guardian_1" or self.current_user.role == "guardian" or self.current_user.has_role("guardian")))
                    self.current_view = "g_cycles" if is_guard else self.COSMONAUT_HOME_VIEW
            else:
                if self.current_view == "g_create_badge" and self.create_badge_band:
                    self.create_badge_band = None
                else:
                    is_guard = (self.current_user and (self.current_user.id == "guardian_1" or self.current_user.role == "guardian" or self.current_user.has_role("guardian")))
                    if is_guard and self.current_view != "g_cycles":
                        self.current_view = "g_cycles"
                        self.create_badge_band = None
                    elif not is_guard and self.current_view != self.COSMONAUT_HOME_VIEW:
                        self.current_view = self.COSMONAUT_HOME_VIEW
                    self.cosmonaut_badges_tab = "badges"

        elif action == "go_forward":
            if self.forward_history and not self.active_modal:           # an open dialog is closed with Back first
                nxt = self.forward_history.pop()
                self.view_history = (self.view_history + [self._location_entry()])[-30:]
                self.current_view = nxt["view"]
                self.create_badge_band = nxt.get("band")
                self.assessment_selected_badge_id = nxt.get("assessment_badge_id")
                self.assessment_selected_cosmonaut_id = nxt.get("assessment_cosmo_id")

        elif action == "nav_guardian":
            view_id = payload if isinstance(payload, str) else payload.get("view_id")
            view_id = str(view_id or "").strip().strip('"')
            if self._is_bu_head_user():
                if view_id not in self._BU_VIEWS:
                    raise ActionDenied("That page is not available for your account.")
            elif not self._is_guardian_user() or view_id not in self._GUARDIAN_VIEWS:
                raise ActionDenied("That page is not available for your account.")
            self._push_history()
            self.current_view = view_id
            self.active_modal = None
            if view_id == "g_learning":
                self.create_badge_band = None
            elif view_id == "g_reviews":
                self.assessment_selected_badge_id = None
                self.assessment_selected_cosmonaut_id = None
            elif view_id == "g_mapping" and getattr(self, "create_badge_band", None):
                self.mapping_selected_band = self.create_badge_band

        elif action == "nav_cosmonaut":
            view_id = payload if isinstance(payload, str) else payload.get("view_id")
            view_id = str(view_id or "").strip().strip('"')
            if view_id == "c_assessments":
                view_id = "c_badge_reviews"  # the Cosmonaut Assessments queue is gone: assessing happens from the Badge Review schedule
            if view_id not in self._COSMONAUT_VIEWS:
                raise ActionDenied("That page does not exist.")
            if view_id in ("c_cycles", "c_choose_cycle"):
                view_id = "c_insights"  # the cycle is chosen on the Dashboard; old links resolve there
            if view_id == "c_insights" and self._is_guardian_user():
                raise ActionDenied("The Guardian has no Cosmonaut dashboard.")
            if view_id in COSMONAUT_REVIEWER_VIEWS and not is_reviewer_band(getattr(self.current_user, "band", "")):
                raise ActionDenied("Reviewer tools are available from Band 2 upwards.")
            self._push_history()
            self.current_view = view_id
            if view_id == "c_submission":
                self.cosmonaut_expanded_badge_id = None
            if view_id == "c_requests":
                self.cosmo_requests_tab, self.cosmo_requests_search = "all", ""
            if view_id == "c_badge_review_history":
                self.cosmo_requests_tab, self.cosmo_requests_search = "all", ""
            if view_id == "c_results":
                self.cosmonaut_results_picked = False
                self.cosmonaut_results_asm_id = ""
            self.active_modal = None

        elif action == "select_badges_tab":
            tab = str(payload if isinstance(payload, str) else (payload.get("tab", "") if isinstance(payload, dict) else "")).strip().strip('"')
            if tab in ("capabilities", "badges", "tree"):
                self.cosmonaut_badges_tab = tab

        elif action == "set_dashboard_view":
            key, _, value = str(payload if isinstance(payload, str) else "").strip().strip('"').partition("=")
            if value in DASHBOARD_OPTIONS.get(key, ()):                                   # allow-list: anything else is ignored
                self.dashboard_view[key] = value

        elif action == "toggle_goals_criteria":
            self.goals_criteria_open = not self.goals_criteria_open
            self._criteria_loc = (self.current_view, self.earning_index_tab, self.reportee_index_tab)      # opened HERE: only leaving this place closes it

        elif action == "open_rating_modal":
            me = self.current_user
            sid = str((payload.get("user_id") if isinstance(payload, dict) else payload) or (me.id if me else "")).strip().strip('"')
            ctx = rating_context(store, self._rating_cycle(), me.id if me else "", sid, self._today_ist_iso())
            if not me or sid not in {u.id for u in store.get_all_cosmonauts()} or not ctx["role"]:
                self.set_flash(ctx["why"] or "You don't have access to this rating.", "error")
            else:
                self.active_modal = "cycle_rating"
                self.modal_payload = {"user_id": sid}

        elif action == "submit_cycle_rating":
            me = self.current_user
            p_dict = payload if isinstance(payload, dict) else {}
            sid = str(p_dict.get("user_id") or (me.id if me else ""))
            if not me or sid not in {u.id for u in store.get_all_cosmonauts()}:
                self.set_flash("You can't rate this person.", "error")
            else:
                ok, msg = submit_rating(store, self._rating_cycle(), me.id, sid, p_dict, self._today_ist_iso())
                if ok:
                    self.active_modal = None
                    self.modal_payload = {}
                    self.set_flash(msg, "success")
                    self.sync_storage(force_data=True)
                else:
                    self.set_flash(msg, "error")                          # the dialog stays open

        elif action == "open_promote_confirm":
            sid = str((payload.get("user_id") if isinstance(payload, dict) else payload) or "").strip().strip('"')
            ok, why = can_be_promoted(store, store.get_user_by_id(sid))
            if ok:
                self.active_modal = "promote_confirm"
                self.modal_payload = {"user_id": sid}
            else:
                self.set_flash(why, "error")

        elif action == "promote_cosmonaut":
            sid = str((payload.get("user_id") if isinstance(payload, dict) else payload) or "").strip().strip('"')
            ok, msg, _status = promote_cosmonaut(store, sid, actor_id=self.current_user.id if self.current_user else "guardian_1")
            self.active_modal = None
            self.modal_payload = {}
            self.set_flash(msg, "success" if ok else "error")
            if ok:
                self.sync_storage(force_data=True)

        elif action == "cancel_promotion":
            sid = str((payload.get("user_id") if isinstance(payload, dict) else payload) or "").strip().strip('"')
            ok, msg = cancel_pending_promotion(store, sid, actor_id=self.current_user.id if self.current_user else "guardian_1")
            self.set_flash(msg, "success" if ok else "error")

        elif action == "select_goals_tab":
            tab = str(payload if isinstance(payload, str) else (payload.get("tab", "") if isinstance(payload, dict) else "")).strip().strip('"')
            if tab in store.GOAL_CATEGORIES:
                self.cosmonaut_goals_tab = tab
                self.earning_index_tab = ""                                           # Earning always opens on its list of indexes

        elif action in earning_actions.EARNING_ACTIONS:
            earning_actions.handle(self, action, payload)

        elif action in self._GOAL_ACTIONS:
            self.execute_goal_action(action, payload)

        elif action in EMPLOYEE_ACTIONS:
            self.execute_employee_action(action, payload)

        elif action in ("save_contribution_option", "toggle_contribution_option", "open_contribution_option_modal", "set_contribution_filter", "show_more_contributors", "set_earning_filter", "show_more_earners"):
            self.execute_contribution_catalog_action(action, payload)

        elif action == "nav_to_submit_badge":
            self._push_history()
            badge_id = payload if isinstance(payload, str) else payload.get("badge_id")
            badge_id = str(badge_id).strip().replace('"', '') if badge_id else self.cosmonaut_submission_badge_id
            self.cosmonaut_submission_badge_id = badge_id
            self.cosmonaut_expanded_badge_id = badge_id
            self.current_view = "c_badge_detail"
            self.active_modal = None

        # --- Modal Controls ---
        elif action == "close_modal":
            self.active_modal = None
            self.modal_payload = {}

        elif action == "toggle_notifications_modal":
            if self.active_modal == "notifications":
                self.active_modal = None
            else:
                self.active_modal = "notifications"

        elif action == "open_badge_detail_modal":
            badge_id = payload.get("badge_id") if isinstance(payload, dict) else payload
            self.active_modal = "badge_detail"
            self.modal_payload = {"badge_id": badge_id}

        elif action == "view_marksheet":
            marksheet_id = payload.get("marksheet_id") if isinstance(payload, dict) else payload
            self.active_modal = "marksheet_modal"
            self.modal_payload = {"marksheet_id": marksheet_id}

        elif action == "view_material_preview":
            material_id = payload.get("material_id") if isinstance(payload, dict) else payload
            self.active_modal = "material_preview"
            self.modal_payload = {"material_id": material_id}

        elif action == "filter_materials_badge":
            badge_id = payload if isinstance(payload, str) else (payload.get("badge_id") if isinstance(payload, dict) else "all")
            self.materials_badge_filter = badge_id or "all"

        elif action == "filter_materials_type":
            type_val = payload if isinstance(payload, str) else (payload.get("type") if isinstance(payload, dict) else "all")
            self.materials_type_filter = type_val or "all"

        elif action == "view_submission_artifact":
            submission_id = payload.get("submission_id") if isinstance(payload, dict) else payload
            self.active_modal = "submission_artifact"
            self.modal_payload = {"submission_id": submission_id}

        # --- Guardian Specific Actions ---
        elif action == "filter_guardian_reviews":
            status = payload if isinstance(payload, str) else payload.get("status")
            self.guardian_review_filter = status

        elif action == "filter_assessment_power":
            p_val = payload if isinstance(payload, str) else (payload.get("power", "all") if isinstance(payload, dict) else "all")
            self.assessment_power_filter = p_val or "all"
            self.assessment_selected_badge_id = None
            self.assessment_selected_cosmonaut_id = None

        elif action == "filter_assessment_capability":
            c_val = payload if isinstance(payload, str) else (payload.get("capability", "all") if isinstance(payload, dict) else "all")
            self.assessment_capability_filter = c_val or "all"
            self.assessment_selected_badge_id = None
            self.assessment_selected_cosmonaut_id = None

        elif action == "open_assessment_badge":
            bid = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            if bid:
                self._push_history()
                self.assessment_selected_badge_id = bid
                self.assessment_selected_cosmonaut_id = None

        elif action == "close_assessment_badge":
            self.assessment_selected_badge_id = None
            self.assessment_selected_cosmonaut_id = None

        elif action == "open_assessment_cosmonaut":
            if isinstance(payload, dict):
                bid = payload.get("badge_id") or getattr(self, "assessment_selected_badge_id", None)
                cid = payload.get("cosmonaut_id", "")
            else:
                bid = getattr(self, "assessment_selected_badge_id", None)
                cid = str(payload or "")
            if bid and cid:
                self._push_history()
                self.assessment_selected_badge_id = bid
                self.assessment_selected_cosmonaut_id = cid

        elif action == "close_assessment_cosmonaut":
            self.assessment_selected_cosmonaut_id = None

        elif action == "open_review_modal":
            submission_id = payload.get("submission_id") if isinstance(payload, dict) else payload
            self.active_modal = "review_submission"
            self.modal_payload = {"submission_id": submission_id}

        elif action == "submit_evaluation_rubric":
            self.execute_submit_evaluation(payload)

        elif action == "filter_guardian_allotment":
            self.guardian_allotment_filter = payload if isinstance(payload, str) else payload.get("filter", "all")

        # --- Guardian Mapping Actions ---
        elif action == "select_mapping_band":
            band = payload if isinstance(payload, str) else (payload.get("band", "B1") if isinstance(payload, dict) else "B1")
            self.mapping_selected_band = band
            self.create_badge_band = band  # Synchronize workspace band
            hb = get_higher_bands(band)
            self.mapping_selected_reviewer_bands = [b for b in getattr(self, "mapping_selected_reviewer_bands", []) if b in hb]
            if not self.mapping_selected_reviewer_bands and hb:
                self.mapping_selected_reviewer_bands = [hb[0]]
            self.mapping_selected_reviewer_band = self.mapping_selected_reviewer_bands[0] if self.mapping_selected_reviewer_bands else (hb[0] if hb else "")
            self.mapping_selected_cosmonauts = []
            self.mapping_selected_reviewers = []
            self.mapping_show_final_stage = False
            self.mapping_expanded_badge_key = ""
            self.mapping_selected_badge_id = ""
            b_id, b_title, b_code = self.resolve_mapping_badge(store, band)
            self.mapping_selected_badge = b_title if b_id else ""
            self.mapping_selected_badge_id = b_id

        elif action == "toggle_mapping_role":
            role = payload if isinstance(payload, str) else (payload.get("role") if isinstance(payload, dict) else "")
            if role:
                if role in self.mapping_selected_roles:
                    self.mapping_selected_roles.remove(role)
                else:
                    self.mapping_selected_roles.append(role)

        elif action == "select_all_mapping_roles":
            from starapp.mapping_data import ROLES
            self.mapping_selected_roles = list(ROLES)

        elif action == "clear_mapping_roles":
            self.mapping_selected_roles = []

        elif action == "select_mapping_badge":
            badge_name = payload if isinstance(payload, str) else (payload.get("badge", "") if isinstance(payload, dict) else "")
            badge_id_param = payload.get("badge_id", "") if isinstance(payload, dict) else ""
            if badge_name or badge_id_param:
                self.mapping_selected_badge_id = badge_id_param
                self.mapping_selected_badge = badge_name
                b_id, b_title, b_code = self.resolve_mapping_badge(store)
                if b_id:
                    self.mapping_selected_badge_id = b_id
                    self.mapping_selected_badge = b_title

        elif action == "toggle_mapping_cosmonaut":
            cid = payload if isinstance(payload, str) else (payload.get("member_id") if isinstance(payload, dict) else "")
            if cid:
                if cid in self.mapping_selected_cosmonauts:
                    self.mapping_selected_cosmonauts.remove(cid)
                else:
                    self.mapping_selected_cosmonauts.append(cid)

        elif action == "select_all_mapping_cosmonauts":
            self.mapping_selected_cosmonauts = self._get_filtered_mapping_member_ids(store, "cosmonauts")

        elif action == "clear_mapping_cosmonauts":
            self.mapping_selected_cosmonauts = []

        elif action in ("select_mapping_reviewer_band", "toggle_mapping_reviewer_band"):
            r_band = payload.strip().replace('"', '') if isinstance(payload, str) else (payload.get("band", "") if isinstance(payload, dict) else "")
            if r_band:
                hb = get_higher_bands(self.mapping_selected_band)
                if not hasattr(self, "mapping_selected_reviewer_bands") or not self.mapping_selected_reviewer_bands:
                    self.mapping_selected_reviewer_bands = [hb[0]] if hb else []

                if r_band == "ALL":
                    if len(self.mapping_selected_reviewer_bands) == len(hb):
                        self.mapping_selected_reviewer_bands = [hb[0]] if hb else []
                    else:
                        self.mapping_selected_reviewer_bands = list(hb)
                elif action == "toggle_mapping_reviewer_band":
                    if r_band in self.mapping_selected_reviewer_bands:
                        if len(self.mapping_selected_reviewer_bands) > 1:
                            self.mapping_selected_reviewer_bands.remove(r_band)
                    else:
                        self.mapping_selected_reviewer_bands.append(r_band)
                    self.mapping_selected_reviewer_band = r_band if r_band in hb else self.mapping_selected_reviewer_bands[0]
                else: # select_mapping_reviewer_band
                    self.mapping_selected_reviewer_band = r_band
                    if r_band not in self.mapping_selected_reviewer_bands:
                        self.mapping_selected_reviewer_bands.append(r_band)

        elif action == "toggle_mapping_reviewer":
            rid = payload if isinstance(payload, str) else (payload.get("member_id") if isinstance(payload, dict) else "")
            if rid:
                if rid in self.mapping_selected_reviewers:
                    self.mapping_selected_reviewers.remove(rid)
                else:
                    self.mapping_selected_reviewers.append(rid)

        elif action == "select_all_mapping_reviewers":
            self.mapping_selected_reviewers = self._get_filtered_mapping_member_ids(store, "reviewers")

        elif action == "clear_mapping_reviewers":
            self.mapping_selected_reviewers = []

        elif action in ("toggle_mapping_final_stage", "show_mapping_final_stage"):
            self.mapping_show_final_stage = not getattr(self, "mapping_show_final_stage", False)

        elif action in ("open_mapping_badge_detail", "toggle_mapping_badge_card"):
            p_dict = payload if isinstance(payload, dict) else {}
            if isinstance(payload, str) and payload.strip().startswith("{"):
                try:
                    p_dict = json.loads(payload)
                except Exception:
                    p_dict = {}
            key = p_dict.get("badge_key") or p_dict.get("badge_id") or p_dict.get("badge") or (payload if isinstance(payload, str) and not p_dict else "")
            if key:
                if p_dict.get("band"):
                    self.mapping_selected_band = p_dict["band"]
                    self.create_badge_band = p_dict["band"]
                self._push_history()
                self.mapping_detail_badge_key = key
                self.mapping_expanded_badge_key = key
                self.current_view = "g_mapping_badge_detail"

        elif action == "reset_mapping_selection":
            self.editing_mapping_id = None
            self.mapping_selected_band = "B1"
            from starapp.mapping_data import ROLES
            self.mapping_selected_roles = list(ROLES)
            self.mapping_selected_badge = ""
            self.mapping_selected_badge_id = ""
            self.mapping_selected_cosmonauts = []
            self.mapping_selected_reviewer_bands = ["B2"]
            self.mapping_selected_reviewer_band = "B2"
            self.mapping_selected_reviewers = []
            self.mapping_cosmo_search = ""
            self.mapping_reviewer_search = ""
            self.mapping_badge_search = ""
            self.mapping_calendar_year = datetime.date.today().year
            self.mapping_calendar_month = datetime.date.today().month
            self.mapping_review_anchor = "2026-11-18"
            self.mapping_review_direction = "after"
            self.mapping_review_days_count = 3
            self.mapping_review_mode = "gap"
            self.mapping_range_start = ""
            self.mapping_expanded_badge_key = ""
            self.mapping_review_dates = ["2026-11-18", "2026-11-19", "2026-11-20"]
            self.set_flash("Mapping settings reset.", "info")

        elif action == "select_mapping_review_anchor":
            date_iso = payload if isinstance(payload, str) else (payload.get("date") if isinstance(payload, dict) else "")
            if date_iso:
                p_clicked = parse_iso_date(date_iso)
                self.mapping_calendar_year = p_clicked.year
                self.mapping_calendar_month = p_clicked.month
                if getattr(self, "mapping_review_mode", "gap") == "manual":
                    # Manual: each click switches that working day on or off (weekends can't be picked; at least one day stays)
                    cur = list(getattr(self, "mapping_review_dates", []) or [])
                    if p_clicked.weekday() < 5:
                        if date_iso in cur:
                            if len(cur) > 1:
                                cur.remove(date_iso)
                        elif len(cur) < 45:
                            cur.append(date_iso)
                        cur = sorted(set(cur))
                        self.mapping_review_dates = cur
                        self.mapping_review_anchor = cur[0]
                        self.mapping_review_days_count = len(cur)
                elif getattr(self, "mapping_review_mode", "gap") == "range":
                    if not getattr(self, "mapping_range_start", ""):
                        self.mapping_range_start = date_iso
                        self.mapping_review_anchor = date_iso
                        self.mapping_review_dates = [date_iso]
                    else:
                        dates = get_working_days_between(self.mapping_range_start, date_iso, max_days=45)
                        self.mapping_review_dates = dates
                        self.mapping_review_days_count = len(dates)
                        self.mapping_review_anchor = dates[0] if dates else date_iso
                        self.mapping_range_start = ""
                else:
                    days_n = max(1, min(30, int(getattr(self, "mapping_review_days_count", 3) or 3)))
                    self.mapping_review_anchor = date_iso
                    self.mapping_review_dates = get_consecutive_review_days(date_iso, self.mapping_review_direction, days_n)

        elif action == "set_mapping_date_range":
            data = payload if isinstance(payload, dict) else {}
            start_iso = str(data.get("start") or "").strip()[:10]
            end_iso = str(data.get("end") or "").strip()[:10]
            if start_iso and end_iso:
                dates = get_working_days_between(start_iso, end_iso, max_days=45)
                if dates:
                    self.mapping_review_mode = "range"
                    self.mapping_range_start = ""
                    self.mapping_review_dates = dates
                    self.mapping_review_days_count = len(dates)
                    self.mapping_review_anchor = dates[0]
                    p_start = parse_iso_date(dates[0])
                    self.mapping_calendar_year = p_start.year
                    self.mapping_calendar_month = p_start.month
            elif start_iso:
                days_n = max(1, min(30, int(getattr(self, "mapping_review_days_count", 3) or 3)))
                self.mapping_review_anchor = start_iso
                self.mapping_review_dates = get_consecutive_review_days(start_iso, "after", days_n)
                p_start = parse_iso_date(start_iso)
                self.mapping_calendar_year = p_start.year
                self.mapping_calendar_month = p_start.month

        elif action == "open_mapping_calendar_modal":
            self.active_modal = "mapping_calendar_modal"
            self.modal_payload = {}

        elif action == "jump_mapping_calendar_today":
            today_dt = datetime.date.today()
            self.mapping_calendar_year = today_dt.year
            self.mapping_calendar_month = today_dt.month
            days_n = max(1, min(30, int(getattr(self, "mapping_review_days_count", 3) or 3)))
            dates = get_consecutive_review_days(today_dt.isoformat(), "after", days_n)
            self.mapping_review_mode = "gap"
            self.mapping_review_direction = "after"
            self.mapping_range_start = ""
            self.mapping_review_anchor = dates[0] if dates else today_dt.isoformat()
            self.mapping_review_dates = dates

        elif action == "set_mapping_review_direction":
            direction = payload if isinstance(payload, str) else (payload.get("direction", "after") if isinstance(payload, dict) else "after")
            self.mapping_review_direction = direction if direction in ("before", "after") else "after"
            self.mapping_review_mode = "gap"
            self.mapping_range_start = ""
            days_n = max(1, min(30, int(getattr(self, "mapping_review_days_count", 3) or 3)))
            self.mapping_review_dates = get_consecutive_review_days(self.mapping_review_anchor, self.mapping_review_direction, days_n)

        elif action == "set_mapping_review_duration":
            raw_days = payload.get("days", 3) if isinstance(payload, dict) else payload
            try:
                days_n = max(1, min(30, int(str(raw_days).strip())))
            except Exception:
                days_n = 3
            self.mapping_review_days_count = days_n
            self.mapping_review_mode = "gap"
            self.mapping_range_start = ""
            self.mapping_review_dates = get_consecutive_review_days(self.mapping_review_anchor, self.mapping_review_direction, days_n)

        elif action == "set_mapping_review_mode":
            mode = payload if isinstance(payload, str) else (payload.get("mode", "gap") if isinstance(payload, dict) else "gap")
            self.mapping_review_mode = mode if mode in ("range", "manual") else "gap"
            self.mapping_range_start = ""
            if self.mapping_review_mode == "gap":
                days_n = max(1, min(30, int(getattr(self, "mapping_review_days_count", 3) or 3)))
                self.mapping_review_dates = get_consecutive_review_days(self.mapping_review_anchor, self.mapping_review_direction, days_n)

        elif action == "change_mapping_calendar_month":
            if isinstance(payload, dict):
                self.mapping_calendar_year = max(2020, min(2040, int(payload.get("year", self.mapping_calendar_year))))
                self.mapping_calendar_month = max(1, min(12, int(payload.get("month", self.mapping_calendar_month))))
            elif isinstance(payload, str) and payload.strip():
                try:
                    p = json.loads(payload)
                    self.mapping_calendar_year = max(2020, min(2040, int(p.get("year", self.mapping_calendar_year))))
                    self.mapping_calendar_month = max(1, min(12, int(p.get("month", self.mapping_calendar_month))))
                except Exception:
                    pass

        elif action == "edit_band_mapping":
            m_id = payload if isinstance(payload, str) else (payload.get("mapping_id") if isinstance(payload, dict) else "")
            target_map = None
            for m in store.get_band_mappings():
                if m.get("id") == m_id:
                    target_map = m
                    break
            if target_map:
                self.editing_mapping_id = target_map["id"]
                self.mapping_selected_band = target_map.get("band", "B1")
                self.mapping_selected_roles = list(target_map.get("roles", []))
                self.mapping_selected_badge = target_map.get("badge", "")
                self.mapping_selected_cosmonauts = list(target_map.get("cosmonauts", []))
                self.mapping_selected_reviewer_band = target_map.get("reviewer_band", "B2")
                self.mapping_selected_reviewers = list(target_map.get("reviewers", []))
                dates = target_map.get("review_dates", [])
                if dates:
                    self.mapping_review_dates = list(dates)
                    self.mapping_review_anchor = dates[0]
                    p = parse_iso_date(dates[0])
                    self.mapping_calendar_year = p.year
                    self.mapping_calendar_month = p.month
                if self.current_view == "g_mapping_badge_detail":
                    self._push_history()
                    self.current_view = "g_mapping"
                self.set_flash(f"Editing '{self.mapping_selected_badge}' (Band {self.mapping_selected_band}). Select Update Badge Mapping when done.", "info")

        elif action == "cancel_edit_band_mapping":
            self.editing_mapping_id = None
            self.set_flash("Editing closed.", "info")

        elif action == "save_band_mapping":
            import time
            if getattr(self, "editing_mapping_id", None):
                map_id = self.editing_mapping_id
                action_word = "Updated"
            else:
                map_id = f"map_{int(time.time() * 1000)}"
                action_word = "Created"

            # Locate badge in SQLite within active cycle and update badge_timelines & publishing status
            curr_cid = store.get_effective_read_cycle_id()
            matched_badge_id = None
            matched_badge_title = self.mapping_selected_badge
            if store.db and store.db.conn:
                try:
                    b_row = store.db.conn.execute(
                        "SELECT id, title FROM badges WHERE cycle_id = ? AND (title = ? OR code = ? OR id = ?) AND target_band = ?",
                        (curr_cid, self.mapping_selected_badge, self.mapping_selected_badge, self.mapping_selected_badge, self.mapping_selected_band)
                    ).fetchone()
                    if b_row:
                        matched_badge_id = b_row["id"]
                        matched_badge_title = b_row["title"]
                    elif not self.mapping_selected_badge:
                        fallback_row = store.db.conn.execute(
                            "SELECT id, title FROM badges WHERE cycle_id = ? AND target_band = ? AND workflow_status IN ('approved', 'ready_for_review') LIMIT 1",
                            (curr_cid, self.mapping_selected_band)
                        ).fetchone()
                        if fallback_row:
                            matched_badge_id = fallback_row["id"]
                            matched_badge_title = fallback_row["title"]
                            self.mapping_selected_badge = matched_badge_title
                except Exception:
                    pass
            if not matched_badge_id:
                for b in store.get_all_badges(cycle_id=curr_cid):
                    if getattr(b, "target_band", "") == self.mapping_selected_band:
                        if (b.title == self.mapping_selected_badge or b.code == self.mapping_selected_badge or b.id == self.mapping_selected_badge):
                            matched_badge_id = b.id
                            matched_badge_title = b.title
                            break
                        elif not self.mapping_selected_badge and getattr(b, "workflow_status", "") in ("approved", "ready_for_review"):
                            matched_badge_id = b.id
                            matched_badge_title = b.title
                            self.mapping_selected_badge = matched_badge_title

            mapping_record = {
                "id": map_id,
                "band": self.mapping_selected_band,
                "badge": matched_badge_title,
                "badge_id": matched_badge_id or "",
                "roles": list(self.mapping_selected_roles),
                "cosmonauts": list(self.mapping_selected_cosmonauts),
                "reviewer_band": self.mapping_selected_reviewer_band,
                "reviewers": list(self.mapping_selected_reviewers),
                "review_dates": list(self.mapping_review_dates),
                "created_at": current_iso_timestamp(),
                "status": "active"
            }
            store.save_band_mapping(mapping_record)
            self.editing_mapping_id = None

            if matched_badge_id:
                r_dates = list(self.mapping_review_dates)
                start_d = r_dates[0] if r_dates else current_iso_timestamp()[:10]
                end_d = r_dates[-1] if r_dates else current_iso_timestamp()[:10]
                sel_revs = list(self.mapping_selected_reviewers)
                for idx, c_id in enumerate(self.mapping_selected_cosmonauts):
                    assigned_rev = sel_revs[idx % len(sel_revs)] if sel_revs else ""
                    tl_obj = BadgeTimeline(
                        badge_id=matched_badge_id,
                        cosmonaut_id=c_id,
                        assignment_date=current_iso_timestamp()[:10],
                        publication_date=current_iso_timestamp()[:10],
                        learning_start_date=start_d,
                        learning_end_date=end_d,
                        project_start_date=start_d,
                        project_end_date=end_d,
                        submission_deadline=end_d,
                        review_date=end_d,
                        expected_award_date=end_d,
                        status="active",
                        reviewer_id=assigned_rev,
                        review_window_json=json.dumps(r_dates)
                    )
                    store.save_timeline(tl_obj)
                    store.add_activity(
                        event_type="cadet_mapped_to_badge",
                        actor_id=self.current_user.id if self.current_user else "guardian_1",
                        actor_name=self.current_user.name if self.current_user else "Guardian",
                        cosmonaut_id=c_id,
                        badge_id=matched_badge_id,
                        summary=f"Mapped {c_id} to '{matched_badge_title}' (Band {self.mapping_selected_band})",
                        details=f"Assigned Reviewer: {assigned_rev or 'Executive Council'} &bull; Window: {', '.join(r_dates)}"
                    )

                b_obj = store.get_badge(matched_badge_id)
                if b_obj:
                    b_obj.is_allocated = True
                    # Keep unpublished until Guardian explicitly publishes in Badge Allotment
                    if not hasattr(b_obj, "is_published") or b_obj.is_published is None:
                        b_obj.is_published = False
                    for c_id in self.mapping_selected_cosmonauts:
                        if c_id not in b_obj.assigned_cosmonaut_ids:
                            b_obj.assigned_cosmonaut_ids.append(c_id)
                    if self.mapping_selected_reviewers:
                        b_obj.assigned_reviewer_id = self.mapping_selected_reviewers[0]
                    if not b_obj.default_timeline:
                        b_obj.default_timeline = {}
                    b_obj.default_timeline.update({
                        "assignment_date": current_iso_timestamp()[:10],
                        "publication_date": current_iso_timestamp()[:10],
                        "learning_start_date": start_d,
                        "learning_end_date": end_d,
                        "project_start_date": start_d,
                        "project_end_date": end_d,
                        "submission_deadline": end_d,
                        "review_date": end_d,
                        "expected_award_date": end_d,
                        "review_dates": list(self.mapping_review_dates)
                    })
                    store.save_badge(b_obj)

                    if store.db and store.db.conn:
                        try:
                            store.db.conn.execute("""
                                UPDATE badges SET
                                    is_allocated = 1,
                                    is_published = ?,
                                    assigned_reviewer_id = ?,
                                    assigned_cosmonaut_ids_json = ?,
                                    default_timeline_json = ?,
                                    updated_at = ?
                                WHERE id = ?
                            """, (
                                1 if b_obj.is_published else 0,
                                b_obj.assigned_reviewer_id,
                                json.dumps(b_obj.assigned_cosmonaut_ids),
                                json.dumps(b_obj.default_timeline),
                                current_iso_timestamp(),
                                b_obj.id
                            ))
                            store.db.conn.commit()
                        except Exception:
                            pass

                store.mark_dirty()

            saved_badge_title = matched_badge_title
            saved_cosmo_count = len(self.mapping_selected_cosmonauts)
            saved_rev_count = len(self.mapping_selected_reviewers)
            saved_rev_dates = list(self.mapping_review_dates)

            # Reset mapping page selections after saving
            self.mapping_selected_cosmonauts = []
            self.mapping_selected_reviewers = []
            self.mapping_show_final_stage = False
            self.editing_mapping_id = None

            store.add_activity(
                event_type="badge_mapped",
                actor_id=self.current_user.id if self.current_user else "guardian_1",
                actor_name=self.current_user.name if self.current_user else "Guardian",
                cosmonaut_id="",
                badge_id=matched_badge_id or "",
                summary=f"{action_word} Badge '{saved_badge_title}' for Band {self.mapping_selected_band}",
                details=f"Roles: {', '.join(self.mapping_selected_roles)} &bull; {saved_cosmo_count} Cosmonaut(s) &bull; Reviewers: {saved_rev_count} ({self.mapping_selected_reviewer_band}) &bull; Review Dates: {', '.join(saved_rev_dates)} &bull; Ready for publishing"
            )
            self.set_flash(f"Mapping for '{saved_badge_title}' {action_word.lower()} with {saved_cosmo_count} cosmonaut(s), ready for timeline publishing.", "success")

        elif action == "delete_band_mapping":
            m_id = payload if isinstance(payload, str) else (payload.get("mapping_id") if isinstance(payload, dict) else "")
            if m_id:
                store.delete_band_mapping(m_id)
                self.set_flash("Badge mapping removed.", "info")

        elif action == "send_mapping_requests":
            effective_band = self.create_badge_band if getattr(self, "create_badge_band", None) else self.mapping_selected_band
            if not getattr(self, "mapping_selected_badge", "") and not getattr(self, "mapping_selected_badge_id", ""):
                self.set_flash("Please select a badge first.", "warning")
            else:
                b_id, b_title, b_code = self.resolve_mapping_badge(store, effective_band)
                if not b_id and not b_title:
                    self.set_flash("Please select a valid badge first.", "warning")
                elif not self.mapping_selected_cosmonauts:
                    self.set_flash("Select at least one cosmonaut.", "warning")
                elif not self.mapping_selected_reviewers:
                    self.set_flash("Select at least one reviewer.", "warning")
                else:
                    # SERVER-SIDE RULE ENFORCEMENT (the UI only offers valid choices, the server must not trust it):
                    #   * the badge must be approved,
                    #   * every reviewer must be an active badge reviewer whose band is HIGHER than the badge band,
                    #   * every cosmonaut must be an active user of the badge band.
                    badge_obj = store.get_badge(b_id) if b_id else None
                    if badge_obj and getattr(badge_obj, "workflow_status", "approved") != "approved":
                        raise ActionDenied(f"'{badge_obj.title}' is not approved yet, so it cannot be mapped.")
                    bad_reviewers = []
                    valid_reviewer_ids = []
                    for r_id in self.mapping_selected_reviewers:
                        ok_rev, why_rev = store.verify_reviewer_eligibility(r_id, effective_band)
                        if ok_rev:
                            valid_reviewer_ids.append(r_id)
                        else:
                            bad_reviewers.append(r_id)
                    if not valid_reviewer_ids:
                        raise ActionDenied("None of the selected reviewers is eligible: a reviewer must hold a higher band than Band "
                                           f"{effective_band}.")
                    valid_cosmo_ids = [
                        cid for cid in self.mapping_selected_cosmonauts
                        if (lambda u: bool(u) and (getattr(u, "band", "") or effective_band) == effective_band)(store.get_user_by_id(cid))
                    ]
                    if not valid_cosmo_ids:
                        raise ActionDenied(f"None of the selected cosmonauts belongs to Band {effective_band}.")
                    created_count = 0
                    sent_dates = list(getattr(self, "mapping_review_dates", []) or [])
                    sent_cosmo_ids = valid_cosmo_ids
                    for r_id in valid_reviewer_ids:
                        u = store.get_user_by_id(r_id)
                        req_id = f"req_{effective_band}_{b_id or b_code}_{r_id}"
                        new_req = {
                            "id": req_id,
                            "band": effective_band,
                            "badge_id": b_id or "",
                            "badge_code": b_code or "",
                            "badge": b_title,
                            "reviewer_id": r_id,
                            "reviewer_name": u.name if u else r_id,
                            "reviewer_role": u.role if u else "Reviewer",
                            "reviewer_band": getattr(u, "band", self.mapping_selected_reviewer_band),
                            "reviewer_avatar": getattr(u, "avatar", (u.name[:2].upper() if u else "REV")),
                            "cosmonaut_ids": list(sent_cosmo_ids),
                            "review_dates": list(sent_dates),
                            "review_duration_days": len(sent_dates),
                            "status": "pending",
                            "sent_at": current_iso_timestamp()
                        }
                        store.add_mapping_request(new_req)
                        store.add_notification(
                            r_id,
                            f"Review Request: {b_title} (Band {effective_band})",
                            f"The Guardian has asked you to mentor and evaluate {len(sent_cosmo_ids)} cosmonaut(s) for "
                            f"'{b_title}' (Band {effective_band}). Open Project Review Requests to accept or decline.",
                            link_section="c_project_requests",
                            event_type="mapping_request",
                            related_badge_id=b_id or ""
                        )
                        created_count += 1
                    preview_key = f"{effective_band}::{b_id or b_title}"
                    if hasattr(self, "mapping_staged_previews") and preview_key in self.mapping_staged_previews:
                        self.mapping_staged_previews.pop(preview_key, None)
                    # Refresh all upper selections so Guardian can configure other badges/bands cleanly
                    from starapp.mapping_data import ROLES
                    if not hasattr(self, "mapping_last_sent_badge_by_band"):
                        self.mapping_last_sent_badge_by_band = {}
                    self.mapping_last_sent_badge_by_band[effective_band] = (b_id or "", b_title or "", b_code or "")
                    self.mapping_selected_roles = list(ROLES)
                    self.mapping_selected_badge = ""
                    self.mapping_selected_badge_id = ""
                    self.mapping_selected_cosmonauts = []
                    self.mapping_selected_reviewers = []
                    self.mapping_badge_search = ""
                    self.mapping_cosmo_search = ""
                    self.mapping_reviewer_search = ""
                    self.mapping_expanded_badge_key = ""
                    self.mapping_show_final_stage = True
                    self.set_flash(f"Review request for '{b_title}' ({effective_band}) sent to {created_count} reviewer(s).", "success")

        elif action == "save_allotment_timeline":
            data = payload if isinstance(payload, dict) else {}
            if isinstance(payload, str):
                try:
                    data = json.loads(payload)
                except Exception:
                    data = {}
            badge_id = data.get("badge_id", "")
            # Normalize legacy short field names & canonical field names uniformly
            normalized = {
                "learning_start_date": data.get("learning_start_date") or data.get("learning_start") or None,
                "learning_end_date": data.get("learning_end_date") or data.get("learning_end") or None,
                "project_start_date": data.get("project_start_date") or data.get("project_start") or None,
                "project_end_date": data.get("project_end_date") or data.get("project_end") or None,
                "submission_deadline": data.get("submission_deadline") or data.get("deadline") or None,
                "review_date": data.get("review_date") or None,
                "expected_award_date": data.get("expected_award_date") or data.get("award_date") or None,
            }
            if badge_id:
                curr_cid = store.get_effective_read_cycle_id()
                b_obj = store.get_badge(badge_id)
                if b_obj:
                    if not b_obj.default_timeline:
                        b_obj.default_timeline = {}
                    for k, val in normalized.items():
                        if val:
                            b_obj.default_timeline[k] = val
                    store.save_badge(b_obj)

                if store.db and store.db.conn:
                    try:
                        store.db.conn.execute("""
                            UPDATE badge_timelines SET
                                learning_start_date = COALESCE(?, learning_start_date),
                                learning_end_date = COALESCE(?, learning_end_date),
                                project_start_date = COALESCE(?, project_start_date),
                                project_end_date = COALESCE(?, project_end_date),
                                submission_deadline = COALESCE(?, submission_deadline),
                                review_date = COALESCE(?, review_date),
                                expected_award_date = COALESCE(?, expected_award_date)
                            WHERE badge_id = ? AND cycle_id = ?
                        """, (
                            normalized["learning_start_date"],
                            normalized["learning_end_date"],
                            normalized["project_start_date"],
                            normalized["project_end_date"],
                            normalized["submission_deadline"],
                            normalized["review_date"],
                            normalized["expected_award_date"],
                            badge_id,
                            curr_cid
                        ))
                        store.db.conn.commit()
                    except Exception:
                        pass
                for tl in store.get_timelines_dict().values():
                    if tl.badge_id == badge_id:
                        for k, val in normalized.items():
                            if val:
                                setattr(tl, k, val)
                        store.save_timeline(tl)
                store.add_activity(
                    event_type="timeline_configured",
                    actor_id=self.current_user.id if self.current_user else "guardian_1",
                    actor_name=self.current_user.name if self.current_user else "Guardian",
                    cosmonaut_id="",
                    badge_id=badge_id,
                    summary=f"Configured Milestone Timeline Schedule for {b_obj.code if b_obj else badge_id}",
                    details=f"Deadline: {normalized['submission_deadline'] or 'unchanged'} | Review: {normalized['review_date'] or 'unchanged'}"
                )
                store.mark_dirty()
                self.set_flash("The timeline is saved.", "success")
            else:
                self.set_flash("No badge was selected for this timeline.", "warning")

        elif action in ("accept_mapping_request", "reject_mapping_request", "delete_mapping_request"):
            req_id = payload.strip().replace('"', '') if isinstance(payload, str) else (payload.get("request_id") if isinstance(payload, dict) else "")
            if req_id:
                curr_cid = store.get_effective_read_cycle_id()
                reqs = store.get_mapping_requests(cycle_id=curr_cid)
                matched_req = next(
                    (
                        r for r in reqs
                        if r.get("id") == req_id
                        or f"req_{r.get('band')}_{r.get('reviewer_id')}" == req_id
                        or r.get("id", "").startswith(req_id)
                    ),
                    None
                )
                # AUTHORISATION: only the invited reviewer may accept / decline an invitation and only a
                # Guardian may withdraw one. Any signed-in user could previously act on any request id.
                if not self.current_user:
                    raise ActionDenied("Please sign in to respond to a mapping request.")
                _roles = set(getattr(self.current_user, "roles", None) or [self.current_user.role])
                _is_guardian_actor = bool(_roles & {"guardian", "admin"}) or self.current_user.id in ("guardian_1", "admin")
                if not matched_req:
                    raise ActionDenied("That mapping request no longer exists.")
                if action == "delete_mapping_request" and not _is_guardian_actor:
                    raise ActionDenied("Only a Guardian can withdraw a mapping request.")
                if action in ("accept_mapping_request", "reject_mapping_request") and not (
                    _is_guardian_actor or matched_req.get("reviewer_id") == self.current_user.id
                ):
                    raise ActionDenied("This mapping request was addressed to a different reviewer.")
                req_id = matched_req.get("id", req_id)  # resolve to the exact id (no ambiguous prefix updates)
                actor_id = self.current_user.id
                actor_name = self.current_user.name
                b_ref = matched_req.get("badge_id", "") if matched_req else ""
                b_label = matched_req.get("badge", req_id) if matched_req else req_id
                band_lbl = matched_req.get("band", "") if matched_req else ""

                if action == "accept_mapping_request" and matched_req.get("expired"):
                    raise ActionDenied("This review request expired after 24 hours without a response. Ask the Guardian to resend it.")
                if action == "accept_mapping_request":
                    store.update_mapping_request_status(req_id, "accepted")
                    store.add_activity(
                        event_type="mapping_request_accepted",
                        actor_id=actor_id,
                        actor_name=actor_name,
                        cosmonaut_id="",
                        badge_id=b_ref,
                        summary=f"Accepted Mapping Request for '{b_label}' (Band {band_lbl})",
                        details=f"{actor_name} accepted reviewer allocation invitation ({req_id})."
                    )
                    store.add_notification(
                        recipient_id="guardian_1",
                        title=f"Mapping Accepted: {b_label}",
                        message=f"{actor_name} accepted reviewer mapping request for '{b_label}' (Band {band_lbl}).",
                        link_section="g_mapping",
                        event_type="mapping_accepted",
                        related_badge_id=b_ref
                    )
                    self.set_flash("Review request accepted.", "success")
                elif action == "reject_mapping_request":
                    store.update_mapping_request_status(req_id, "rejected")
                    store.add_activity(
                        event_type="mapping_request_rejected",
                        actor_id=actor_id,
                        actor_name=actor_name,
                        cosmonaut_id="",
                        badge_id=b_ref,
                        summary=f"Rejected Mapping Request for '{b_label}' (Band {band_lbl})",
                        details=f"{actor_name} declined reviewer allocation invitation ({req_id})."
                    )
                    store.add_notification(
                        recipient_id="guardian_1",
                        title=f"Mapping Declined: {b_label}",
                        message=f"{actor_name} declined reviewer mapping request for '{b_label}' (Band {band_lbl}).",
                        link_section="g_mapping",
                        event_type="mapping_rejected",
                        related_badge_id=b_ref
                    )
                    self.set_flash("Review request declined.", "info")
                else:
                    store.delete_mapping_request(req_id)
                    store.add_activity(
                        event_type="mapping_request_deleted",
                        actor_id=actor_id,
                        actor_name=actor_name,
                        cosmonaut_id="",
                        badge_id=b_ref,
                        summary=f"Deleted Mapping Request ({req_id})",
                        details=f"Removed mapping invitation for '{b_label}'."
                    )
                    self.set_flash("Review request removed.", "info")

        elif action == "resend_mapping_request":
            req_id = payload.strip().replace('"', '') if isinstance(payload, str) else (payload.get("request_id") if isinstance(payload, dict) else "")
            fresh = store.resend_mapping_request(req_id) if req_id else None
            if not fresh:
                raise ActionDenied("That mapping request no longer exists.")
            store.add_activity(
                event_type="mapping_request_resent",
                actor_id=self.current_user.id,
                actor_name=self.current_user.name,
                cosmonaut_id="",
                badge_id=fresh.get("badge_id", ""),
                summary=f"Re-sent Mapping Request for '{fresh.get('badge', '')}' (Band {fresh.get('band', '')})",
                details=f"New 24-hour window opened for {fresh.get('reviewer_name', '')} ({req_id}).",
            )
            store.add_notification(
                fresh.get("reviewer_id", ""),
                f"Review Request: {fresh.get('badge', '')} (Band {fresh.get('band', '')})",
                "The Guardian re-sent this review request. Open Project Review Requests and respond within 24 hours.",
                link_section="c_project_requests",
                event_type="mapping_request",
                related_badge_id=fresh.get("badge_id", ""),
            )
            self.set_flash(f"Request sent again to {fresh.get('reviewer_name', 'the reviewer')}. They have 24 hours to respond.", "success")

        elif action == "sync_badge_reviews":
            pass  # a review countdown reached zero in the browser: the sweep at the top of handle_event already closed it

        elif action == "sync_mapping_requests":
            pass  # a countdown reached zero in the browser: the sweep at the top of handle_event already applied it

        elif action == "preview_cosmonaut_mapping":
            p_dict = payload if isinstance(payload, dict) else {}
            if isinstance(payload, str) and payload.strip():
                try:
                    p_dict = json.loads(payload)
                except Exception:
                    p_dict = {}
            effective_band = p_dict.get("band") or (self.create_badge_band if getattr(self, "create_badge_band", None) else self.mapping_selected_band)
            b_id, b_title, b_code = self.resolve_mapping_badge(
                store,
                effective_band,
                badge_ref_override=p_dict.get("badge", ""),
                badge_id_override=p_dict.get("badge_id", "")
            )
            accepted_reqs, cosmo_ids, r_dates = self._collect_badge_mapping_inputs(
                store, effective_band, b_id, b_title, b_code, prefer_selected_cosmonauts=False
            )
            if not accepted_reqs:
                self.set_flash(f"No reviewer has accepted '{b_title}' yet.", "warning")
            elif not cosmo_ids:
                self.set_flash(f"Select cosmonauts for '{b_title}' and send requests first.", "warning")
            else:
                num_guardians = len(accepted_reqs)
                guardian_buckets = {r["reviewer_id"]: [] for r in accepted_reqs}
                for idx, c_id in enumerate(cosmo_ids):
                    guardian_buckets[accepted_reqs[idx % num_guardians]["reviewer_id"]].append(c_id)
                preview_key = f"{effective_band}::{b_id or b_title}"
                if not hasattr(self, "mapping_staged_previews"):
                    self.mapping_staged_previews = {}
                self.mapping_staged_previews[preview_key] = {
                    "band": effective_band,
                    "badge_id": b_id or "",
                    "badge": b_title,
                    "badge_code": b_code or "",
                    "review_dates": r_dates,
                    "roles": list(self.mapping_selected_roles),
                    "cosmonauts": cosmo_ids,
                    "assignments": [
                        {
                            "reviewer_id": req["reviewer_id"],
                            "reviewer_name": req.get("reviewer_name", req["reviewer_id"]),
                            "reviewer_band": req.get("reviewer_band", self.mapping_selected_reviewer_band),
                            "cosmonauts": guardian_buckets.get(req["reviewer_id"], [])
                        }
                        for req in accepted_reqs
                        if guardian_buckets.get(req["reviewer_id"], [])
                    ]
                }
                self.mapping_expanded_badge_key = b_id or b_title
                self.mapping_detail_badge_key = b_id or b_title
                self.set_flash(f"{len(cosmo_ids)} cosmonaut(s) paired with {num_guardians} reviewer(s) for '{b_title}'. Review, then select Save Mapping.", "info")

        elif action == "save_staged_mapping":
            p_dict = payload if isinstance(payload, dict) else {}
            if isinstance(payload, str) and payload.strip():
                try:
                    p_dict = json.loads(payload)
                except Exception:
                    p_dict = {}
            effective_band = p_dict.get("band") or (self.create_badge_band if getattr(self, "create_badge_band", None) else self.mapping_selected_band)
            b_id, b_title, b_code = self.resolve_mapping_badge(
                store,
                effective_band,
                badge_ref_override=p_dict.get("badge", ""),
                badge_id_override=p_dict.get("badge_id", "")
            )
            accepted_reqs, cosmo_ids, r_dates = self._collect_badge_mapping_inputs(
                store, effective_band, b_id, b_title, b_code, prefer_selected_cosmonauts=False
            )
            if not accepted_reqs:
                self.set_flash(f"No reviewer has accepted '{b_title}' yet.", "warning")
            elif not cosmo_ids:
                self.set_flash(f"No cosmonauts are available for '{b_title}'.", "warning")
            else:
                self._commit_badge_mapping(store, effective_band, b_id, b_title, b_code, accepted_reqs, cosmo_ids, r_dates)
                self.mapping_selected_badge = ""
                self.mapping_selected_badge_id = ""
                self.mapping_selected_cosmonauts = []
                self.mapping_selected_reviewers = []
                self.mapping_expanded_badge_key = b_id or b_title
                self.editing_mapping_id = None
                self.set_flash(f"Mapping for '{b_title}' (Band {effective_band}) saved with {len(accepted_reqs)} reviewer(s).", "success")

        elif action == "execute_cosmonaut_mapping":
            p_dict = payload if isinstance(payload, dict) else {}
            if isinstance(payload, str) and payload.strip():
                try:
                    p_dict = json.loads(payload)
                except Exception:
                    p_dict = {}
            effective_band = p_dict.get("band") or (self.create_badge_band if getattr(self, "create_badge_band", None) else self.mapping_selected_band)
            ref_ov = p_dict.get("badge", "")
            id_ov = p_dict.get("badge_id", "")
            if not ref_ov and not id_ov and not getattr(self, "mapping_selected_badge", "") and not getattr(self, "mapping_selected_badge_id", ""):
                last_info = getattr(self, "mapping_last_sent_badge_by_band", {}).get(effective_band)
                if last_info:
                    id_ov, ref_ov = last_info[0], last_info[1]
            b_id, b_title, b_code = self.resolve_mapping_badge(
                store,
                effective_band,
                badge_ref_override=ref_ov,
                badge_id_override=id_ov
            )
            prefer_sel = not p_dict.get("badge_id") and not p_dict.get("badge")
            accepted_reqs, cosmo_ids, r_dates = self._collect_badge_mapping_inputs(
                store, effective_band, b_id, b_title, b_code, prefer_selected_cosmonauts=prefer_sel
            )
            if not accepted_reqs:
                self.set_flash(f"No reviewer has accepted '{b_title}' yet.", "warning")
            elif not cosmo_ids:
                self.set_flash("Please select cosmonauts to map.", "warning")
            else:
                self._commit_badge_mapping(store, effective_band, b_id, b_title, b_code, accepted_reqs, cosmo_ids, r_dates)
                self.mapping_selected_badge = ""
                self.mapping_selected_badge_id = ""
                self.mapping_selected_cosmonauts = []
                self.mapping_selected_reviewers = []
                self.mapping_expanded_badge_key = b_id or b_title
                self.mapping_show_final_stage = False
                self.editing_mapping_id = None
                self.set_flash(f"Mapping for '{b_title}' saved with reviewers, cosmonauts and review dates.", "success")

        elif action == "clear_band_mappings":
            p_dict = payload if isinstance(payload, dict) else {}
            if isinstance(payload, str) and payload.strip().startswith("{"):
                try:
                    p_dict = json.loads(payload)
                except Exception:
                    p_dict = {}
            band = p_dict.get("band") or (payload.strip().replace('"', '') if isinstance(payload, str) and not p_dict else self.mapping_selected_band)
            badge_id_ref = p_dict.get("badge_id") if p_dict else None
            badge_ref = p_dict.get("badge") if p_dict else None
            curr_cid = store.get_effective_read_cycle_id()
            if badge_ref or badge_id_ref:
                store.band_mappings = [
                    m for m in store.band_mappings
                    if not (
                        (m.get("cycle_id") or DEFAULT_CYCLE_ID) == curr_cid
                        and m.get("band") == band
                        and ((badge_id_ref and m.get("badge_id") == badge_id_ref) or (badge_ref and m.get("badge") == badge_ref))
                    )
                ]
                if store.db and store.db.conn:
                    try:
                        store.db.conn.execute(
                            "DELETE FROM band_mappings WHERE cycle_id = ? AND band = ? AND (badge_id = ? OR json_extract(data_json, '$.badge_id') = ? OR json_extract(data_json, '$.badge') = ?)",
                            (curr_cid, band, badge_id_ref or "", badge_id_ref or "", badge_ref or "")
                        )
                        store.db.conn.commit()
                    except Exception:
                        pass
                self.set_flash(f"Mappings for '{badge_ref or badge_id_ref}' (Band {band}) cleared.", "info")
            else:
                store.band_mappings = [
                    m for m in store.band_mappings
                    if not ((m.get("cycle_id") or DEFAULT_CYCLE_ID) == curr_cid and m.get("band") == band)
                ]
                if store.db and store.db.conn:
                    try:
                        store.db.conn.execute("DELETE FROM band_mappings WHERE cycle_id = ? AND band = ?", (curr_cid, band))
                        store.db.conn.commit()
                    except Exception:
                        pass
                self.set_flash(f"Band {band} mappings cleared.", "info")
            store.mark_dirty()

        elif action in ("reset_all_mapping_state", "reset_mapping_demo"):
            curr_cid = store.get_effective_read_cycle_id()
            store.band_mappings = [m for m in store.band_mappings if (m.get("cycle_id") or DEFAULT_CYCLE_ID) != curr_cid]
            store.mapping_requests = [r for r in store.mapping_requests if (r.get("cycle_id") or DEFAULT_CYCLE_ID) != curr_cid]
            if store.db and store.db.conn:
                try:
                    store.db.conn.execute("DELETE FROM band_mappings WHERE cycle_id = ?", (curr_cid,))
                    store.db.conn.execute("DELETE FROM mapping_requests WHERE cycle_id = ?", (curr_cid,))
                    store.db.conn.commit()
                except Exception:
                    pass
            store.mark_dirty()
            self.mapping_selected_band = "B1"
            from starapp.mapping_data import ROLES
            self.mapping_selected_roles = list(ROLES)
            self.mapping_selected_badge = ""
            self.mapping_selected_badge_id = ""
            self.mapping_selected_cosmonauts = []
            hb = get_higher_bands("B1")
            self.mapping_selected_reviewer_bands = ["B2"]
            self.mapping_selected_reviewer_band = "B2"
            self.mapping_selected_reviewers = []
            self.mapping_cosmo_search = ""
            self.mapping_reviewer_search = ""
            self.mapping_badge_search = ""
            self.mapping_calendar_year = datetime.date.today().year
            self.mapping_calendar_month = datetime.date.today().month
            self.mapping_review_anchor = "2026-11-18"
            self.mapping_review_direction = "after"
            self.mapping_review_days_count = 3
            self.mapping_review_mode = "gap"
            self.mapping_range_start = ""
            self.mapping_review_dates = ["2026-11-18", "2026-11-19", "2026-11-20"]
            self.mapping_staged_previews = {}
            self.mapping_expanded_badge_key = ""
            self.mapping_detail_badge_key = ""
            self.mapping_last_sent_badge_by_band = {}
            self.editing_mapping_id = None
            self.mapping_show_final_stage = False
            self.set_flash("The mapping workspace has been reset.", "info")

        elif action == "open_locked_milestone_notice":
            idx = payload if isinstance(payload, (str, int)) else payload.get("index", "5")
            self.active_modal = "locked_milestone_notice"
            self.modal_payload = {"index": idx}

        elif action == "publish_and_unlock_badge":
            badge_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            badge = store.get_badge(badge_id)
            if badge:
                badge.is_allocated = True
                badge.is_published = True
                all_cosmo_ids = [c.id for c in store.get_all_cosmonauts()]
                badge.assigned_cosmonaut_ids = all_cosmo_ids
                store.save_badge(badge)

                dt = badge.default_timeline or {}
                for cid in all_cosmo_ids:
                    tl = store.get_timeline(badge.id, cid)
                    if not tl:
                        new_tl = BadgeTimeline(
                            badge_id=badge.id,
                            cosmonaut_id=cid,
                            assignment_date=dt.get("assignment_date", "2026-11-10"),
                            publication_date=dt.get("publication_date", "2026-11-10"),
                            learning_start_date=dt.get("learning_start_date", "2026-11-11"),
                            learning_end_date=dt.get("learning_end_date", "2026-11-20"),
                            project_start_date=dt.get("project_start_date", "2026-11-21"),
                            project_end_date=dt.get("project_end_date", "2026-12-01"),
                            submission_deadline=dt.get("submission_deadline", "2026-12-03"),
                            review_date=dt.get("review_date", "2026-12-06"),
                            expected_award_date=dt.get("expected_award_date", "2026-12-08"),
                            status="active"
                        )
                        store.save_timeline(new_tl)
                    else:
                        tl.status = "active"
                        store.save_timeline(tl)

                    store.add_notification(
                        recipient_id=cid,
                        title=f"Milestone Unlocked: {badge.code}",
                        message=f"{self.current_user.name if self.current_user else 'Arjun Mehta'} published and unlocked {badge.code}: {badge.title}! Curriculum and project requirements are now live.",
                        link_section="c_roadmap"
                    )

                if self.active_modal == "badge_detail":
                    self.active_modal = None
                    self.modal_payload = {}

                store.add_activity(
                    event_type="badge_published",
                    actor_id=self.current_user.id,
                    actor_name=self.current_user.name,
                    cosmonaut_id="",
                    badge_id=badge.id,
                    summary=f"Published & Unlocked Milestone {badge.code}: {badge.title}",
                    details="Milestone unlocked on both Guardian and Cosmonaut 25-level roadmaps."
                )
                self.set_flash(f"{badge.code}: {badge.title} is now published on the roadmaps.", "success")

        elif action == "open_revoke_decision_confirm":
            sub_id = payload if isinstance(payload, str) else (payload.get("submission_id", "") if isinstance(payload, dict) else "")
            sub_id = str(sub_id).strip().replace('"', '')
            if store.get_submission(sub_id) and store.get_guardian_assessment_for_submission(sub_id):
                self.active_modal = "decision_revoke_confirm"
                self.modal_payload = {"submission_id": sub_id}
            else:
                self.set_flash("There is no final decision to revoke yet.", "warning")

        elif action == "revoke_guardian_decision":
            sub_id = payload if isinstance(payload, str) else (payload.get("submission_id", "") if isinstance(payload, dict) else "")
            self.execute_revoke_guardian_decision(str(sub_id).strip().replace('"', ''))

        elif action in ("confirm_publish_badge", "confirm_revoke_badge"):
            b_id = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            b_id = str(b_id).strip().replace('"', '')
            if store.get_badge(b_id):
                self.active_modal = "badge_publish_confirm" if action == "confirm_publish_badge" else "badge_revoke_confirm"
                self.modal_payload = {"badge_id": b_id}
            else:
                self.set_flash("We couldn't find that badge.", "warning")

        elif action == "revoke_badge":
            self.active_modal = None            # the confirmation dialog closes whatever the outcome
            self.modal_payload = {}
            badge_id = payload if isinstance(payload, str) else payload.get("badge_id", "")
            badge = store.get_badge(badge_id)
            if badge:
                badge.is_allocated = False
                badge.is_published = False
                all_cosmo_ids = [c.id for c in store.get_all_cosmonauts()]
                for cid in all_cosmo_ids:
                    tl = store.get_timeline(badge.id, cid)
                    if tl:
                        tl.status = "locked"
                        store.save_timeline(tl)
                store.save_badge(badge)

                store.add_activity(
                    event_type="badge_revoked",
                    actor_id=self.current_user.id,
                    actor_name=self.current_user.name,
                    cosmonaut_id="",
                    badge_id=badge.id,
                    summary=f"Revoked Badge {badge.code}: {badge.title}",
                    details="Milestone revoked by Guardian; removed from active Cosmonaut roadmap and returned to catalog."
                )
                self.set_flash(f"{badge.code}: {badge.title} is removed from roadmaps and back in the catalog.", "info")

        elif action == "publish_badge":
            self.active_modal = None            # the confirmation dialog closes whatever the outcome
            self.modal_payload = {}
            badge_id = payload.get("badge_id") if isinstance(payload, dict) else payload
            if isinstance(badge_id, str):
                badge_id = badge_id.strip().replace('"', '')
            badge = store.get_badge(badge_id)
            if not badge and store.db and store.db.conn:
                try:
                    curr_cid = store.get_effective_read_cycle_id()
                    row = store.db.conn.execute("SELECT * FROM badges WHERE (id = ? OR code = ?) AND cycle_id = ?", (badge_id, badge_id, curr_cid)).fetchone()
                    if row:
                        badge = store.get_badge(row["id"])
                except Exception:
                    pass
            if badge:
                badge.is_published = True
                badge.is_allocated = True
                badge.published_at = current_iso_timestamp()
                badge.published_by = self.current_user.id if self.current_user else "guardian_1"
                store.save_badge(badge)

                # Look up authoritative mappings for reviewers and mapped cadets
                b_band = getattr(badge, "target_band", "B1") or "B1"
                matched_mappings = [
                    m for m in store.get_band_mappings()
                    if (m.get("badge_id") == badge.id or m.get("badge") in (badge.title, badge.code, badge.id) or badge.title in m.get("badge", ""))
                    and m.get("band") == b_band
                ]

                all_mapped_cids = set(getattr(badge, "assigned_cosmonaut_ids", []) or [])
                notified_reviewers = set()
                dt = badge.default_timeline or {}

                # If badge has assigned_reviewer_id directly
                if getattr(badge, "assigned_reviewer_id", "") and not matched_mappings:
                    direct_rev_id = badge.assigned_reviewer_id
                    if direct_rev_id not in notified_reviewers:
                        notified_reviewers.add(direct_rev_id)
                        store.add_notification(
                            recipient_id=direct_rev_id,
                            title=f"📋 Milestone Allotted: {badge.code}",
                            message=f"Milestone '{badge.title}' has been published and assigned to your review queue ({len(all_mapped_cids)} cadet(s)). You have 72 hours to create the project and send it to all your mapped cosmonauts.",
                            event_type="milestone",
                            link_section="c_badge_reviews"
                        )
                    for cid in all_mapped_cids:
                        start_d = dt.get("learning_start_date", "2026-11-21")
                        end_d = dt.get("review_date", "2026-12-15")
                        tl = store.get_timeline(badge.id, cid)
                        if not tl:
                            new_tl = BadgeTimeline(
                                badge_id=badge.id,
                                cosmonaut_id=cid,
                                reviewer_id=direct_rev_id,
                                assignment_date=dt.get("assignment_date", current_iso_timestamp()[:10]),
                                publication_date=current_iso_timestamp()[:10],
                                learning_start_date=start_d,
                                learning_end_date=end_d,
                                project_start_date=start_d,
                                project_end_date=end_d,
                                submission_deadline=end_d,
                                review_date=end_d,
                                expected_award_date=end_d,
                                status="active"
                            )
                            store.save_timeline(new_tl)
                        else:
                            tl.status = "active"
                            tl.reviewer_id = direct_rev_id
                            store.save_timeline(tl)

                for mp in matched_mappings:
                    rev_list = mp.get("reviewers", [])
                    rev_id = rev_list[0] if rev_list else ""
                    r_dates = mp.get("review_dates", [])
                    c_ids = mp.get("cosmonauts", [])
                    start_d = r_dates[0] if r_dates else dt.get("learning_start_date", "2026-11-10")
                    end_d = r_dates[-1] if r_dates else dt.get("review_date", "2026-11-20")

                    if rev_id and rev_id not in notified_reviewers:
                        notified_reviewers.add(rev_id)
                        store.add_notification(
                            recipient_id=rev_id,
                            title=f"📋 Milestone Allotted: {badge.code}",
                            message=f"Milestone '{badge.title}' has been published and assigned to your review queue ({len(c_ids)} cadet(s)). You have 72 hours to create the project and send it to all your mapped cosmonauts.",
                            event_type="milestone",
                            link_section="c_badge_reviews"
                        )

                    for cid in c_ids:
                        all_mapped_cids.add(cid)
                        tl = store.get_timeline(badge.id, cid)
                        if not tl:
                            new_tl = BadgeTimeline(
                                badge_id=badge.id,
                                cosmonaut_id=cid,
                                reviewer_id=rev_id,
                                assignment_date=dt.get("assignment_date", current_iso_timestamp()[:10]),
                                publication_date=current_iso_timestamp()[:10],
                                learning_start_date=start_d,
                                learning_end_date=end_d,
                                project_start_date=start_d,
                                project_end_date=end_d,
                                submission_deadline=end_d,
                                review_date=end_d,
                                expected_award_date=end_d,
                                status="active",
                                review_window_json=json.dumps(r_dates) if r_dates else "[]"
                            )
                            store.save_timeline(new_tl)
                        else:
                            tl.status = "active"
                            if rev_id:
                                tl.reviewer_id = rev_id
                            if r_dates:
                                tl.review_date = end_d
                                tl.submission_deadline = end_d
                                tl.review_window_json = json.dumps(r_dates)
                            store.save_timeline(tl)

                # Ensure assigned_cosmonaut_ids includes all mapped cids
                for cid in all_mapped_cids:
                    if cid not in badge.assigned_cosmonaut_ids:
                        badge.assigned_cosmonaut_ids.append(cid)
                    store.add_notification(
                        recipient_id=cid,
                        title=f"🚀 Milestone Unlocked: {badge.code}",
                        message=f"Milestone '{badge.title}' has been published to your active roadmap. Explore the curriculum & prepare for your sprint.",
                        event_type="milestone",
                        link_section="c_submission"
                    )

                # If no mapped cadets exist yet, fallback to cohort
                if not all_mapped_cids:
                    for c in store.get_all_cosmonauts():
                        if getattr(c, "band", "") == b_band:
                            tl = store.get_timeline(badge.id, c.id)
                            if not tl:
                                new_tl = BadgeTimeline(
                                    badge_id=badge.id,
                                    cosmonaut_id=c.id,
                                    assignment_date=dt.get("assignment_date", "2026-11-10"),
                                    publication_date=dt.get("publication_date", "2026-11-10"),
                                    learning_start_date=dt.get("learning_start_date", "2026-11-11"),
                                    learning_end_date=dt.get("learning_end_date", "2026-11-20"),
                                    project_start_date=dt.get("project_start_date", "2026-11-21"),
                                    project_end_date=dt.get("project_end_date", "2026-12-01"),
                                    submission_deadline=dt.get("submission_deadline", "2026-12-03"),
                                    review_date=dt.get("review_date", "2026-12-06"),
                                    expected_award_date=dt.get("expected_award_date", "2026-12-08"),
                                    status="active"
                                )
                                store.save_timeline(new_tl)
                            if c.id not in badge.assigned_cosmonaut_ids:
                                badge.assigned_cosmonaut_ids.append(c.id)
                            store.add_notification(
                                recipient_id=c.id,
                                title=f"🚀 Milestone Unlocked: {badge.code}",
                                message=f"Milestone '{badge.title}' has been published to your active roadmap. Explore the curriculum & prepare for your sprint.",
                                event_type="milestone",
                                link_section="c_submission"
                            )

                store.save_badge(badge)
                for cid in all_mapped_cids:
                    store.add_activity(
                        event_type="milestone_published_for_cadet",
                        actor_id=self.current_user.id if self.current_user else "guardian_1",
                        actor_name=self.current_user.name if self.current_user else "Guardian",
                        cosmonaut_id=cid,
                        badge_id=badge.id,
                        summary=f"Published Milestone {badge.code} ({badge.title}) to {cid}",
                        details=f"Band {b_band} milestone unlocked for mapped cadet."
                    )
                store.add_activity("badge_published", self.current_user.id if self.current_user else "guardian_1", self.current_user.name if self.current_user else "Guardian", "", badge.id, f"Published {badge.code}: {badge.title} — ready for mapping & curriculum")
                self.set_flash(f"{badge.code}: {badge.title} is now live for reviewers and cosmonauts.", "success")

        elif action == "unpublish_badge":
            badge_id = payload.get("badge_id") if isinstance(payload, dict) else payload
            badge = store.get_badge(badge_id)
            if badge:
                badge.is_published = False
                store.save_badge(badge)
                store.add_activity("badge_unpublished", self.current_user.id, self.current_user.name, "", badge.id, f"Unpublished {badge.code}: {badge.title}")
                self.set_flash(f"{badge.code} is removed from active roadmaps.", "info")

        elif action == "open_create_badge_modal":
            self.active_modal = "create_badge"

        elif action == "open_edit_badge_modal":
            badge_id = payload.get("badge_id") if isinstance(payload, dict) else payload
            self.active_modal = "edit_badge"
            self.modal_payload = {"badge_id": badge_id}

        elif action == "save_badge_form":
            self.execute_save_badge(payload)

        elif action == "open_add_material_modal":
            self.active_modal = "add_material"

        elif action in ("save_bulk_materials", "save_material_form"):
            self.execute_save_bulk_materials(payload)

        elif action == "open_edit_material_modal":
            mat_id = payload.get("material_id") if isinstance(payload, dict) else payload
            self.active_modal = "edit_material"
            self.modal_payload = {"material_id": mat_id}

        elif action == "update_material":
            self.execute_update_material(payload)

        elif action == "delete_material":
            mat_id = payload.get("material_id") if isinstance(payload, dict) else payload
            store.delete_material(mat_id)
            self.set_flash("The learning material is deleted.", "info")

        elif action == "open_extension_decision_modal":
            self.active_modal = "decide_extension"
            if isinstance(payload, str) and payload.strip():
                try:
                    payload = json.loads(payload)
                except Exception:
                    pass
            self.modal_payload = payload

        elif action == "submit_extension_decision":
            self.execute_extension_decision(payload)

        elif action == "open_create_announcement_modal":
            self.active_modal = "create_announcement"

        elif action == "broadcast_announcement":
            self.execute_broadcast_announcement(payload)

        # --- Cosmonaut Specific Actions ---
        elif action == "add_skill":
            skill = payload if isinstance(payload, str) else payload.get("skill")
            if skill and self.current_user:
                profile = store.get_cosmonaut_profile(self.current_user.id)
                if skill not in profile.skills:
                    profile.skills.append(skill)
                    store.save_profile(profile)
                    self.set_flash(f"'{skill}' added to your profile.", "success")

        elif action == "remove_skill":
            skill = payload if isinstance(payload, str) else payload.get("skill")
            if skill and self.current_user:
                profile = store.get_cosmonaut_profile(self.current_user.id)
                if skill in profile.skills:
                    profile.skills.remove(skill)
                    store.save_profile(profile)
                    self.set_flash(f"'{skill}' removed from your profile.", "info")

        elif action == "add_certification":
            if isinstance(payload, dict) and self.current_user:
                profile = store.get_cosmonaut_profile(self.current_user.id)
                profile.certifications.append(payload)
                store.save_profile(profile)
                self.set_flash(f"'{payload.get('name')}' added to your certifications.", "success")

        elif action == "remove_certification":
            idx = int(payload if isinstance(payload, (int, str)) else payload.get("index", 0))
            if self.current_user:
                profile = store.get_cosmonaut_profile(self.current_user.id)
                if 0 <= idx < len(profile.certifications):
                    del profile.certifications[idx]
                    store.save_profile(profile)
                    self.set_flash("Certification removed.", "info")

        elif action == "change_submission_target_badge":
            badge_id = payload if isinstance(payload, str) else payload.get("badge_id")
            self.cosmonaut_submission_badge_id = badge_id

        elif action == "change_results_badge":
            badge_id = payload if isinstance(payload, str) else payload.get("badge_id")
            self.cosmonaut_results_badge_id = badge_id
            self.cosmonaut_results_picked = True
            self.cosmonaut_results_asm_id = ""

        elif action == "select_results_marksheet":
            # an evaluation tab on the marksheet page (attempt / reviewer / Guardian); only the cosmonaut's own marksheets can be shown
            asm_id = payload if isinstance(payload, str) else (payload.get("marksheet_id", "") if isinstance(payload, dict) else "")
            asm = store.get_assessment(str(asm_id).strip().replace('"', ''))
            if asm and self.current_user and asm.cosmonaut_id == self.current_user.id:
                self.cosmonaut_results_badge_id = asm.badge_id
                self.cosmonaut_results_picked = True
                self.cosmonaut_results_asm_id = asm.id

        elif action == "open_badge_marksheet":
            # "Official marksheet" / "View marks" from a badge or project page: the marksheet page on THAT badge
            b_id = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            b_id = str(b_id).strip().replace('"', '')
            if b_id and store.get_badge(b_id):
                self._push_history()
                self.cosmonaut_results_badge_id = b_id
                self.cosmonaut_results_picked = True
                self.cosmonaut_results_asm_id = ""
                self.current_view = "c_results"
                self.active_modal = None

        elif action == "toggle_submission_method_fields":
            method = payload if isinstance(payload, str) else payload.get("method")
            if IS_BROWSER:
                gh_field = js.document.getElementById("field-github-container")
                file_field = js.document.getElementById("field-file-container")
                label = js.document.getElementById("file-input-label")
                file_inp = js.document.getElementById("submission-file-input")
                if gh_field and file_field and label and file_inp:
                    if method == "github":
                        gh_field.style.display = "block"
                        file_field.style.display = "none"
                    elif method == "code":
                        gh_field.style.display = "none"
                        file_field.style.display = "block"
                        label.innerText = "Select Code / Script File (.py, .sql, .js, .json)"
                        file_inp.accept = ".py,.sql,.js,.json,.txt"
                    else:  # pdf
                        gh_field.style.display = "none"
                        file_field.style.display = "block"
                        label.innerText = "Select PDF Document (.pdf)"
                        file_inp.accept = ".pdf"
            return  # Do not re-render full DOM on simple DOM field toggle

        elif action == "open_submission_review_page":
            is_guardian = (getattr(self.current_user, "role", "") == "guardian" or "guardian" in getattr(self.current_user, "roles", []))
            if not is_guardian:
                self.set_flash("Only Guardians can open this review.", "error")
                return
            self._push_history()
            sub_id = payload if isinstance(payload, str) else payload.get("submission_id", "")
            self.selected_review_sub_id = sub_id
            self.selected_viewer_tab = "pdf"
            self.current_view = "g_review_detail"

        elif action == "change_viewer_tab":
            tab = payload if isinstance(payload, str) else payload.get("tab", "pdf")
            if tab == "odf":
                tab = "pdf"
            self.selected_viewer_tab = tab

        elif action in ("submit_evaluation_marksheet", "submit_evaluation_rubric", "submit_guardian_final_assessment", "earn_badge", "award_badge"):
            self.execute_submit_evaluation(payload, default_role="guardian")
            self.current_view = "g_reviews"

        elif action == "submit_reviewer_assessment":
            self.execute_submit_evaluation(payload, default_role="reviewer")
            self.current_view = "c_badge_reviews"

        elif action == "open_reviewer_assessment_page":
            self._push_history()
            if not self.current_user:
                self.set_flash("Please sign in to continue.", "error")
                return
            sub_id = payload if isinstance(payload, str) else (payload.get("submission_id", "") if isinstance(payload, dict) else "")
            sub = store.get_submission(sub_id) if sub_id else None
            if sub:
                is_guardian = (getattr(self.current_user, "role", "") == "guardian" or "guardian" in getattr(self.current_user, "roles", []))
                tl = store.get_timeline(sub.badge_id, sub.cosmonaut_id)
                is_assigned = (tl and getattr(tl, "reviewer_id", "") == self.current_user.id)
                if not is_assigned:
                    badge = store.get_badge(sub.badge_id)
                    if badge and getattr(badge, "assigned_reviewer_id", "") == self.current_user.id and sub.cosmonaut_id in getattr(badge, "assigned_cosmonaut_ids", []):
                        is_assigned = True
                if not is_assigned:
                    for m in store.get_band_mappings():
                        if self.current_user.id in m.get("reviewers", []) and sub.cosmonaut_id in m.get("cosmonauts", []):
                            m_b = m.get("badge_id") or m.get("badge")
                            badge = store.get_badge(sub.badge_id)
                            if (m_b == sub.badge_id) or (badge and m_b in (badge.title, badge.code, badge.id)):
                                is_assigned = True
                                break
                if not (is_assigned or is_guardian):
                    self.set_flash("You aren't assigned to this submission.", "error")
                    self.current_view = "c_badge_reviews"
                    return
            self.selected_reviewer_sub_id = sub_id
            self.reviewer_selected_submission_id = sub_id
            self.selected_viewer_tab = "pdf"
            self.current_view = "c_assessment_detail"

        elif action == "open_submission_modal":
            b_id = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            b_id = str(b_id).strip().replace('"', '') or getattr(self, "cosmonaut_submission_badge_id", "")
            self.cosmonaut_submission_badge_id = b_id
            if (self.current_user and b_id and not self._is_guardian_user()
                    and not store.get_project_prompt_for_cadet(b_id, self.current_user.id)):
                # Deliverables are only collected for a project the mapped reviewer has sent.
                self.set_flash("Your project has not been sent yet. It will appear under \"Project Allocated\" once your reviewer sends it.", "info")
            else:
                self.active_modal = "submission_portal_modal"
                self.modal_payload = {"badge_id": b_id}

        elif action in ("open_allocated_project_page", "open_allocated_project_modal", "view_allocated_project"):
            # "Project Allocated" opens the whole project as its own page (open_allocated_project_modal / view_allocated_project are
            # the old popup's names, kept so saved sessions and old buttons still land on the page).
            b_id = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            b_id = str(b_id).strip().replace('"', '') or getattr(self, "cosmonaut_submission_badge_id", "")
            denied = self._allocated_project_denied(b_id)
            if denied:
                self.set_flash(denied, "info")
            else:
                self._push_history()
                self.cosmonaut_submission_badge_id = b_id
                self.current_view = "c_project"
                self.active_modal = None

        elif action == "open_reviewer_badge_timeline_modal":
            b_id = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            self.active_modal = "reviewer_timeline_modal"
            self.modal_payload = {"badge_id": b_id}

        elif action in ("open_badge_timeline_mapping_modal", "open_badge_mapping_modal", "open_badge_timeline_modal"):
            b_id = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            self.active_modal = {
                "open_badge_mapping_modal": "badge_mapping_view",
                "open_badge_timeline_modal": "badge_timeline_view",
            }.get(action, "badge_timeline_mapping")
            self.modal_payload = {"badge_id": b_id}

        elif action in ("open_cosmonaut_reviewer_modal", "open_cosmonaut_timeline_modal", "open_cosmonaut_extension_modal"):
            b_id = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            b_id = str(b_id).strip().replace('"', '')
            uid = self.current_user.id if self.current_user else ""
            if not (store.get_badge(b_id) and uid and (store.get_timeline(b_id, uid) or b_id in {b.id for b in store.get_badges_for_cosmonaut(uid)})):
                raise ActionDenied("This badge is not allotted to you.")
            self.active_modal = {"open_cosmonaut_reviewer_modal": "cosmonaut_reviewer_view", "open_cosmonaut_timeline_modal": "cosmonaut_timeline_view",
                                 "open_cosmonaut_extension_modal": "cosmonaut_extension_view"}[action]
            self.modal_payload = {"badge_id": b_id}

        elif action == "open_cosmonaut_marksheet_modal":
            # the pop-up marksheet of one badge; a cosmonaut can only ever open THEIR OWN marksheets (the lookup is by the signed-in user)
            b_id = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            b_id = str(b_id).strip().replace('"', '')
            uid = self.current_user.id if self.current_user else ""
            if not (uid and store.get_badge(b_id) and store.get_assessments_for_cosmonaut(uid, b_id)):
                raise ActionDenied("You have no marksheet for this badge yet.")
            self.active_modal = "cosmonaut_marksheet_view"
            self.modal_payload = {"badge_id": b_id, "asm_id": ""}

        elif action == "select_marksheet_modal_tab":
            asm_id = str(payload if isinstance(payload, str) else (payload.get("marksheet_id", "") if isinstance(payload, dict) else "")).strip().replace('"', '')
            asm = store.get_assessment(asm_id)
            if self.active_modal == "cosmonaut_marksheet_view" and asm and self.current_user and asm.cosmonaut_id == self.current_user.id \
                    and asm.badge_id == self.modal_payload.get("badge_id"):
                self.modal_payload["asm_id"] = asm.id

        elif action == "open_create_reviewer_project_modal":
            b_id = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            self.active_modal = "reviewer_project_creator"
            self.modal_payload = {"badge_id": b_id}

        elif action == "request_project":
            b_id = payload if isinstance(payload, str) else (payload.get("badge_id", "") if isinstance(payload, dict) else "")
            self.execute_request_project(str(b_id).strip().replace('"', ''))

        elif action in ("send_reviewer_project", "save_reviewer_project_prompt"):
            if isinstance(payload, str) and payload.strip():
                try:
                    payload = json.loads(payload)
                except Exception:
                    payload = {}
            if not isinstance(payload, dict):
                payload = {}
            badge_id = payload.get("badge_id", "")
            title = payload.get("title", "")
            objective = payload.get("content") or payload.get("objective") or payload.get("scenario") or payload.get("description") or ""
            tech_reqs = payload.get("technical_requirements") or payload.get("requirements") or []
            eval_crit = payload.get("evaluation_criteria") or payload.get("rubric_guidelines") or []
            sub_deadline = payload.get("submission_deadline", "")
            deliverables = payload.get("deliverables", {})
            cosmonaut_ids = payload.get("cosmonaut_ids", [])
            status = payload.get("status") or "released"

            raw_outcomes = payload.get("outcomes") or []
            if isinstance(raw_outcomes, str):
                outcomes = [x.strip() for x in raw_outcomes.split("\n") if x.strip()]
            elif isinstance(raw_outcomes, list):
                outcomes = [str(x).strip() for x in raw_outcomes if str(x).strip()]
            else:
                outcomes = []

            if not self.current_user:
                raise ActionDenied("Please sign in to create a project brief.")
            # AUTHORISATION: only a reviewer mapped to this badge (or a Guardian) may author / release its project
            # brief, and only to cadets they are responsible for. Previously any user could release a brief for
            # any badge to any cadets.
            if badge_id and not self._is_guardian_user():
                mapped_cadets = self._reviewer_cadets_for_badge(self.current_user.id, badge_id)
                if not mapped_cadets:
                    raise ActionDenied("You are not the mapped reviewer for this badge, so you cannot release its project.")
                if cosmonaut_ids:
                    cosmonaut_ids = [c for c in cosmonaut_ids if c in mapped_cadets]
                    if not cosmonaut_ids:
                        raise ActionDenied("None of the selected cadets is mapped to you for this badge.")
            rev_id = self.current_user.id
            rev_user = store.get_user_by_id(rev_id) if store else None
            rev_name = (self.current_user.name if self.current_user else None) or (rev_user.name if rev_user else None) or "Authorized Reviewer"

            # Auto-resolve mapped cadets if not explicitly passed
            if not cosmonaut_ids and badge_id:
                b_obj = store.get_badge(badge_id)
                for m in store.get_band_mappings():
                    rev_list = m.get("reviewers", [])
                    if rev_id in rev_list:
                        m_b = m.get("badge_id") or m.get("badge")
                        if m_b == badge_id or (b_obj and m_b in (b_obj.title, b_obj.code, b_obj.id)):
                            cosmo_list = m.get("cosmonauts", [])
                            for idx, cid in enumerate(cosmo_list):
                                if len(rev_list) > 1:
                                    if rev_list[idx % len(rev_list)] != rev_id:
                                        continue
                                if cid not in cosmonaut_ids:
                                    cosmonaut_ids.append(cid)
                for tl in store.get_timelines_dict().values():
                    if getattr(tl, "reviewer_id", "") == rev_id and getattr(tl, "badge_id", "") == badge_id:
                        cid = getattr(tl, "cosmonaut_id", "")
                        if cid and cid not in cosmonaut_ids:
                            cosmonaut_ids.append(cid)
                if b_obj and getattr(b_obj, "assigned_reviewer_id", "") == rev_id:
                    for cid in getattr(b_obj, "assigned_cosmonaut_ids", []):
                        if cid not in cosmonaut_ids:
                            cosmonaut_ids.append(cid)
                if not cosmonaut_ids:
                    for m in store.get_band_mappings():
                        m_b = m.get("badge_id") or m.get("badge")
                        if m_b == badge_id or (b_obj and m_b in (b_obj.title, b_obj.code, b_obj.id)):
                            for cid in m.get("cosmonauts", []):
                                if cid not in cosmonaut_ids:
                                    cosmonaut_ids.append(cid)

            title = str(title or "").strip()
            objective = str(objective or "").strip()
            if status != "draft":
                if not title:
                    raise ActionDenied("Give the project a heading before sending it.")
                if not objective:
                    raise ActionDenied("Write the project content before sending it.")
            if len(title) > 200 or len(objective) > 20000:
                raise ActionDenied("The project heading (200 characters) or content (20,000 characters) is too long.")
            if status != "draft" and not cosmonaut_ids:
                raise ActionDenied("Select at least one mapped cosmonaut to send the project to.")
            # Every send is its own record (history is kept; a later project never silently rewrites an earlier one).
            prompt_id = f"proj_{badge_id}_{rev_id}" if status == "draft" else f"proj_{badge_id}_{rev_id}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
            prompt = ReviewerProjectPrompt(
                id=prompt_id,
                badge_id=badge_id,
                reviewer_id=rev_id,
                reviewer_name=rev_name,
                title=title,
                objective=objective,
                description=objective,
                technical_requirements=tech_reqs,
                evaluation_criteria=eval_crit,
                submission_deadline=sub_deadline,
                deliverables=deliverables,
                cosmonaut_ids=cosmonaut_ids,
                outcomes=outcomes,
                status=status,
                created_at=current_iso_timestamp(),
                sent_at=current_iso_timestamp() if status != "draft" else None
            )
            store.save_reviewer_project_prompt(prompt)

            badge = store.get_badge(badge_id)
            b_title = badge.title if badge else "Assigned Milestone"
            if status != "draft":
                for cid in cosmonaut_ids:   # their open requests are answered by this project
                    req = store.get_project_request(badge_id, cid)
                    if req:
                        req.status = "fulfilled"
                        store.save_reviewer_project_prompt(req)

            if status == "draft":
                store.add_activity(
                    event_type="reviewer_project_draft_saved",
                    actor_id=rev_id,
                    actor_name=rev_name,
                    cosmonaut_id=cosmonaut_ids[0] if cosmonaut_ids else "",
                    badge_id=badge_id,
                    summary=f"Saved Project Draft: '{title}' by {rev_name}",
                    details=f"Draft saved for {b_title} ({len(cosmonaut_ids)} mapped cadets)."
                )
                self.set_flash(f"Draft of '{title}' saved.", "success")
            else:
                for cid in cosmonaut_ids:
                    store.add_notification(
                        recipient_id=cid,
                        title=f"Project received: {title}",
                        message=f"{rev_name} sent you the project '{title}' for '{b_title}'. Open the badge and choose Submit Project Deliverables.",
                        event_type="milestone",
                        link_section="c_submission"
                    )
                    store.add_activity(
                        event_type="reviewer_project_assigned",
                        actor_id=rev_id,
                        actor_name=rev_name,
                        cosmonaut_id=cid,
                        badge_id=badge_id,
                        summary=f"Project Assigned: '{title}' by {rev_name}",
                        details=f"{rev_name} released project '{title}' to mapped cadet {cid} for {b_title}."
                    )
                if not cosmonaut_ids:
                    store.add_activity(
                        event_type="reviewer_project_assigned",
                        actor_id=rev_id,
                        actor_name=rev_name,
                        cosmonaut_id="",
                        badge_id=badge_id,
                        summary=f"Project Released: '{title}' by {rev_name}",
                        details=f"{rev_name} released project '{title}' for {b_title}."
                    )
                self.set_flash(f"'{title}' sent to {len(cosmonaut_ids)} cosmonaut{'s' if len(cosmonaut_ids) != 1 else ''}.", "success")

            self.active_modal = None
            self.modal_payload = {}

        elif action in ("submit_project_deliverable", "submit_project_deliverables"):
            self.execute_submit_project(payload)

        elif action == "submit_deadline_extension_request":
            self.execute_submit_extension_request(payload)

        elif action == "mark_announcement_as_read":
            ann_id = payload.get("announcement_id") if isinstance(payload, dict) else payload
            if self.current_user:
                store.mark_announcement_read(ann_id, self.current_user.id)
                self.set_flash("Marked as read.", "info")

        elif action == "recalc_rubric_total":
            if IS_BROWSER:
                try:
                    bu = float(js.document.getElementById("rubric-bu").value or 0)
                    ar = float(js.document.getElementById("rubric-ar").value or 0)
                    tk = float(js.document.getElementById("rubric-tk").value or 0)
                    pr = float(js.document.getElementById("rubric-pr").value or 0)
                    qa = float(js.document.getElementById("rubric-qa").value or 0)
                    tot, pct = calculate_assessment_totals(bu, ar, tk, pr, qa)
                    disp = js.document.getElementById("rubric-total-display")
                    if disp:
                        disp.innerText = f"{tot:.1f} / 50.0 ({pct:.1f}%)"
                except Exception:
                    pass
            return

        self.sync_storage()
        self._last_render_source = f"action:{action}"
        self.render()

    # ==========================================================================
    # WORKFLOW EXECUTION HELPERS
    # ==========================================================================

    def execute_submit_evaluation(self, payload: Any = None, default_role: str = "guardian"):
        if not self.current_user:
            return

        payload_dict = {}
        sub_id = ""

        if isinstance(payload, dict):
            payload_dict = payload
            sub_id = payload.get("submission_id") or payload.get("sub_id") or ""
        elif isinstance(payload, str) and payload.strip():
            if payload.strip().startswith("{"):
                try:
                    payload_dict = json.loads(payload)
                    if isinstance(payload_dict, dict):
                        sub_id = payload_dict.get("submission_id") or payload_dict.get("sub_id") or ""
                except Exception:
                    payload_dict = {}
            else:
                sub_id = payload.strip()

        sub_id = sub_id or getattr(self, "selected_review_sub_id", "") or getattr(self, "selected_reviewer_sub_id", "")
        sub = store.get_submission(sub_id)
        if not sub and hasattr(self, "selected_review_sub_id") and self.selected_review_sub_id:
            sub = store.get_submission(self.selected_review_sub_id)
        if not sub and hasattr(self, "selected_reviewer_sub_id") and self.selected_reviewer_sub_id:
            sub = store.get_submission(self.selected_reviewer_sub_id)

        if not sub:
            self.set_flash("We couldn't find that submission.", "error")
            return

        assessor_role = payload_dict.get("assessor_role") or default_role
        user_roles = getattr(self.current_user, "roles", [self.current_user.role])
        if "guardian" not in user_roles and assessor_role == "guardian":
            assessor_role = "reviewer"

        # A finalised attempt is immutable. Marksheet ids are deterministic (asm_<role>_<submission>_<attempt>)
        # and saved with INSERT OR REPLACE, so a second grading used to silently overwrite the final result
        # (for example turning an earned badge back into a retake).
        if sub.status in ("approved", "retake_required", "resubmission_requested"):
            self.set_flash("This attempt already has a final decision and can't be re-graded.", "info")
            return

        try:
            bu = float(payload_dict.get("bu", 0)) if "bu" in payload_dict else None
            ar = float(payload_dict.get("ar", 0)) if "ar" in payload_dict else None
            tk = float(payload_dict.get("tk", 0)) if "tk" in payload_dict else None
            pr = float(payload_dict.get("pr", 0)) if "pr" in payload_dict else None
            qa = float(payload_dict.get("qa", 0)) if "qa" in payload_dict else None
            strengths = payload_dict.get("strengths", "")
            improvements = payload_dict.get("improvements", "")
            feedback = payload_dict.get("feedback", "")
            decision = payload_dict.get("decision", "")

            if IS_BROWSER and hasattr(js, "document"):
                if bu is None:
                    bu_el = js.document.getElementById("rubric-bu")
                    bu = float(bu_el.value) if bu_el and bu_el.value else None
                if ar is None:
                    ar_el = js.document.getElementById("rubric-ar")
                    ar = float(ar_el.value) if ar_el and ar_el.value else None
                if tk is None:
                    tk_el = js.document.getElementById("rubric-tk")
                    tk = float(tk_el.value) if tk_el and tk_el.value else None
                if pr is None:
                    pr_el = js.document.getElementById("rubric-pr")
                    pr = float(pr_el.value) if pr_el and pr_el.value else None
                if qa is None:
                    qa_el = js.document.getElementById("rubric-qa")
                    qa = float(qa_el.value) if qa_el and qa_el.value else None
                if not strengths:
                    str_el = js.document.getElementById("rubric-strengths")
                    strengths = str(str_el.value).strip() if str_el and str_el.value else ""
                if not improvements:
                    imp_el = js.document.getElementById("rubric-improvements")
                    improvements = str(imp_el.value).strip() if imp_el and imp_el.value else ""
                if not feedback:
                    fb_el = js.document.getElementById("rubric-feedback")
                    feedback = str(fb_el.value).strip() if fb_el and fb_el.value else ""
                if not decision:
                    dec_el = js.document.getElementById("rubric-decision")
                    decision = str(dec_el.value).strip() if dec_el and dec_el.value else ""

            rev_asm = store.get_reviewer_assessment_for_submission(sub.id)
            if assessor_role == "guardian" and rev_asm:
                default_bu = rev_asm.business_understanding
                default_ar = rev_asm.architecture_report
                default_tk = rev_asm.technical_knowledge
                default_pr = rev_asm.presentation
                default_qa = rev_asm.qa
                default_strengths = rev_asm.strength_areas or "Robust architecture patterns and clean code implementation."
                default_improvements = rev_asm.improvement_areas or "Maintain consistent logging and extend test coverage."
                default_feedback = rev_asm.overall_feedback or "Approved milestone deliverables."
            else:
                default_bu = 9.0
                default_ar = 9.0
                default_tk = 9.0
                default_pr = 9.0
                default_qa = 9.0
                default_strengths = "Robust architecture patterns and clean code implementation."
                default_improvements = "Maintain consistent logging and extend test coverage."
                default_feedback = "Approved milestone deliverables."

            if assessor_role == "reviewer" and not feedback:
                feedback = " ".join(t for t in (strengths, improvements) if t).strip()      # the reviewer panel has no separate remarks box
            bu = default_bu if bu is None else bu
            ar = default_ar if ar is None else ar
            tk = default_tk if tk is None else tk
            pr = default_pr if pr is None else pr
            qa = default_qa if qa is None else qa
            strengths = strengths or default_strengths
            improvements = improvements or default_improvements
            feedback = feedback or default_feedback

            valid, err = validate_rubric_scores(bu, ar, tk, pr, qa)
            if not valid:
                self.set_flash(f"Scoring error: {err}", "error")
                return

            badge = store.get_badge(sub.badge_id)
            b_name = badge.code if badge else sub.badge_id
            cosmo = store.get_user_by_id(sub.cosmonaut_id)
            cosmo_name = cosmo.name if cosmo else sub.cosmonaut_id
            badge_thresh = getattr(badge, "passing_percentage", DEFAULT_PASS_MARK) if badge else DEFAULT_PASS_MARK

            total_m = bu + ar + tk + pr + qa
            pct = (total_m / 50.0) * 100.0

            if assessor_role == "reviewer":
                # Strict authorization: Verify this reviewer is assigned to this submission
                tl = store.get_timeline(sub.badge_id, sub.cosmonaut_id)
                is_authorized_reviewer = (tl and getattr(tl, "reviewer_id", "") == self.current_user.id)
                if not is_authorized_reviewer:
                    for m in store.get_band_mappings():
                        if self.current_user.id in m.get("reviewers", []) and sub.cosmonaut_id in m.get("cosmonauts", []):
                            m_badge = m.get("badge_id") or m.get("badge")
                            if (m_badge == sub.badge_id) or (badge and m_badge in (badge.title, badge.code, badge.id)):
                                is_authorized_reviewer = True
                                break
                if not is_authorized_reviewer:
                    # same rule as the project / submission routing: the reviewer mapped to this cosmonaut for this badge (incl. the badge's own reviewer)
                    is_authorized_reviewer = store.get_mapped_reviewer_id(sub.badge_id, sub.cosmonaut_id) == self.current_user.id
                is_guardian = "guardian" in user_roles
                if not (is_authorized_reviewer or is_guardian):
                    self.set_flash("You aren't assigned to evaluate this project.", "error")
                    return

                # Marks are final per attempt: once submitted they cannot be redone - a new assessment opens only for a new attempt
                if store.get_reviewer_assessment_for_submission(sub.id) or sub.status in ("reviewer_assessed", "approved", "retake_required", "resubmission_requested"):
                    self.set_flash("These marks are submitted and locked. A new attempt opens a new assessment.", "info")
                    return

                # The reviewer RECOMMENDS (Give Badge / Re-attempt / Reject); the Guardian checks it and gives the final decision.
                rec = normalize_decision(decision)
                if rec == "approve" and pct < badge_thresh:
                    self.set_flash(f"{pct:.1f}% is below the {badge_thresh:.0f}% pass mark. Choose Re-attempt or Reject.", "error")
                    return
                rec_label = REVIEWER_RECOMMENDATIONS[rec]["label"] if rec else ""

                asm_id = f"asm_rev_{sub.id}_{sub.attempt_number}"
                decision = {"approve": "recommend_approve", "resubmission_requested": "recommend_resubmit", "reject": "recommend_reject"}.get(rec, "reviewer_assessed")
                marksheet = AssessmentMarksheet(
                    id=asm_id,
                    submission_id=sub.id,
                    attempt_number=sub.attempt_number,
                    badge_id=sub.badge_id,
                    cosmonaut_id=sub.cosmonaut_id,
                    reviewer_id=self.current_user.id,
                    reviewer_name=self.current_user.name,
                    reviewed_at=current_iso_timestamp(),
                    decision=decision,
                    business_understanding=bu,
                    architecture_report=ar,
                    technical_knowledge=tk,
                    presentation=pr,
                    qa=qa,
                    strength_areas=strengths,
                    improvement_areas=improvements,
                    overall_feedback=feedback,
                    assessor_role="reviewer",
                    remarks=feedback
                )
                store.save_assessment(marksheet)

                sub.status = "reviewer_assessed"
                store.save_submission(sub)

                tl = store.get_timeline(sub.badge_id, sub.cosmonaut_id)
                if tl:
                    tl.status = "reviewer_assessed"
                    store.save_timeline(tl)

                store.add_activity(
                    event_type="reviewer_assessment_completed",
                    actor_id=self.current_user.id,
                    actor_name=self.current_user.name,
                    cosmonaut_id=sub.cosmonaut_id,
                    badge_id=sub.badge_id,
                    summary=f"Reviewer Assessment: {marksheet.total_marks:.1f}/50 ({marksheet.percentage:.1f}%) for {cosmo_name}",
                    details=f"{self.current_user.name} graded Attempt #{sub.attempt_number}" + (f" and recommends: {rec_label}" if rec_label else "") + ". Awaiting Guardian final decision."
                )

                self.cosmonaut_results_badge_id = sub.badge_id

                store.add_notification(
                    recipient_id=sub.cosmonaut_id,
                    title=f"Assessment Graded: {b_name}",
                    message=f"{self.current_user.name} has evaluated your deliverables for {b_name} with score {marksheet.total_marks:.1f}/50 ({marksheet.percentage:.1f}%). Check your Assessment Marksheet for details.",
                    link_section="c_results"
                )

                store.add_notification(
                    recipient_id="guardian_1",
                    title=f"Reviewer Assessed: {cosmo_name}",
                    message=f"{self.current_user.name} completed reviewer evaluation for {cosmo_name} on {b_name} ({marksheet.total_marks:.1f}/50)" + (f" and recommends: {rec_label}" if rec_label else "") + ". Awaiting your final decision.",
                    link_section="g_reviews"
                )

                self.set_flash(f"Assessment for {cosmo_name} submitted: {marksheet.total_marks:.1f}/50" + (f", recommended {rec_label}" if rec_label else "") + ". It now awaits the Guardian's decision.", "success")

            else:  # guardian
                asm_id = f"asm_g_{sub.id}_{sub.attempt_number}"
                # The Guardian's choice (Earn Badge / Resubmit / Reject) decides; with no choice the pass mark decides, as before.
                g_choice = normalize_decision(decision) or ("approve" if pct >= badge_thresh else "resubmission_requested")
                if g_choice == "approve" and pct < badge_thresh:
                    self.set_flash(f"{pct:.1f}% is below the {badge_thresh:.0f}% pass mark. Choose Resubmit or Reject.", "error")
                    return
                is_pass = g_choice == "approve"
                if is_pass:
                    decision = "approve"
                    sub.status = "approved"
                else:
                    decision = "rejected" if g_choice == "reject" else "resubmission_requested"
                    sub.status = "retake_required"          # a rejected attempt is closed too: the cosmonaut can start a new attempt

                marksheet = AssessmentMarksheet(
                    id=asm_id,
                    submission_id=sub.id,
                    attempt_number=sub.attempt_number,
                    badge_id=sub.badge_id,
                    cosmonaut_id=sub.cosmonaut_id,
                    reviewer_id=self.current_user.id,
                    reviewer_name=self.current_user.name,
                    reviewed_at=current_iso_timestamp(),
                    decision=decision,
                    business_understanding=bu,
                    architecture_report=ar,
                    technical_knowledge=tk,
                    presentation=pr,
                    qa=qa,
                    strength_areas=strengths,
                    improvement_areas=improvements,
                    overall_feedback=feedback,
                    assessor_role="guardian",
                    remarks=feedback
                )
                store.save_assessment(marksheet)
                store.save_submission(sub)

                tl = store.get_timeline(sub.badge_id, sub.cosmonaut_id)
                if tl:
                    if is_pass:
                        tl.status = "completed"
                        tl.actual_award_date = current_iso_timestamp()[:10]
                    else:
                        tl.status = "retake_required"
                    store.save_timeline(tl)

                # Pre-select this badge in Cosmonaut results view
                self.cosmonaut_results_badge_id = sub.badge_id

                if is_pass:
                    # Uncouple mapping: move cadet to completed/certified list
                    store.uncouple_cadet_badge_mapping(sub.badge_id, sub.cosmonaut_id)

                    store.add_activity(
                        event_type="badge_awarded",
                        actor_id=self.current_user.id,
                        actor_name=self.current_user.name,
                        cosmonaut_id=sub.cosmonaut_id,
                        badge_id=sub.badge_id,
                        summary=f"Milestone Badge Awarded: {marksheet.total_marks:.1f}/50 ({marksheet.percentage:.1f}%) to {cosmo_name}",
                        details=f"Evaluated Attempt #{sub.attempt_number}. Score meets passing threshold of {badge_thresh:.1f}%."
                    )
                    store.add_notification(
                        recipient_id=sub.cosmonaut_id,
                        title=f"🏆 Badge Earned: {b_name}",
                        message=f"Congratulations! You were awarded {b_name} with a final score of {marksheet.total_marks:.1f}/50 ({marksheet.percentage:.1f}%).",
                        link_section="c_submission"
                    )
                    self.set_flash(f"Badge Earned! Badge awarded! {cosmo_name} scored {marksheet.total_marks:.1f}/50 ({marksheet.percentage:.1f}%).", "success")
                else:
                    store.add_activity(
                        event_type="retake_required",
                        actor_id=self.current_user.id,
                        actor_name=self.current_user.name,
                        cosmonaut_id=sub.cosmonaut_id,
                        badge_id=sub.badge_id,
                        summary=(f"Attempt Rejected: {marksheet.total_marks:.1f}/50 ({marksheet.percentage:.1f}%) for {cosmo_name}" if g_choice == "reject"
                                 else f"Retake Required: {marksheet.total_marks:.1f}/50 ({marksheet.percentage:.1f}%) for {cosmo_name}"),
                        details=(f"Evaluated Attempt #{sub.attempt_number}. The Guardian rejected this attempt; the cosmonaut can start a new one." if g_choice == "reject"
                                 else f"Evaluated Attempt #{sub.attempt_number}. A new attempt was requested (score {marksheet.percentage:.1f}% vs {badge_thresh:.1f}% pass mark).")
                    )
                    store.add_notification(
                        recipient_id=sub.cosmonaut_id,
                        title=(f"Attempt Rejected: {b_name}" if g_choice == "reject" else f"Retake Required: {b_name}"),
                        message=f"Score for Attempt #{sub.attempt_number} was {marksheet.total_marks:.1f}/50 ({marksheet.percentage:.1f}% vs {badge_thresh}% passing threshold). Please review feedback and resubmit Attempt #{sub.attempt_number + 1}.",
                        link_section="c_submission"
                    )
                    self.set_flash(f"Retake required for {cosmo_name}: {marksheet.percentage:.1f}% is below the {badge_thresh}% pass mark.", "warning")

            self.active_modal = None
        except Exception as e:
            self.set_flash(f"Assessment error: {e}", "error")

    def execute_revoke_guardian_decision(self, sub_id: str):
        """
        The Guardian undoes their final decision (badge earned / re-attempt / rejected) on a submission. The submission goes back to
        "ready for sign-off" with the reviewer's marks and recommendation untouched, and the Guardian can decide again. Only the
        CURRENT attempt can be revoked (once the cosmonaut has started a newer attempt the old decision is history).
        """
        self.active_modal = None
        self.modal_payload = {}
        sub = store.get_submission(sub_id) if sub_id else None
        g_asm = store.get_guardian_assessment_for_submission(sub_id) if sub else None
        if not (sub and g_asm and sub.status in ("approved", "retake_required", "resubmission_requested")):
            self.set_flash("There is no final decision to revoke yet.", "warning")
            return
        newest = (store.get_submissions_for_cosmonaut(sub.cosmonaut_id, sub.badge_id) or [sub])[-1]
        if newest.id != sub.id:
            self.set_flash("A newer attempt has started, so this decision can't be revoked.", "warning")
            return
        badge = store.get_badge(sub.badge_id)
        b_name = badge.code if badge else sub.badge_id
        cosmo = store.get_user_by_id(sub.cosmonaut_id)
        cosmo_name = cosmo.name if cosmo else sub.cosmonaut_id
        was = {"approve": "badge earned", "approved": "badge earned", "rejected": "rejected"}.get((g_asm.decision or "").lower(), "re-attempt requested")
        had_badge = sub.status == "approved"
        store.delete_assessment(g_asm.id)
        rev_asm = store.get_reviewer_assessment_for_submission(sub.id)
        sub.status = "reviewer_assessed" if rev_asm else "pending"
        store.save_submission(sub)
        tl = store.get_timeline(sub.badge_id, sub.cosmonaut_id)
        if tl:
            tl.status = "reviewer_assessed" if rev_asm else "awaiting_review"
            if had_badge:
                tl.actual_award_date = ""
            store.save_timeline(tl)
        if had_badge:
            store.recouple_cadet_badge_mapping(sub.badge_id, sub.cosmonaut_id)
        store.add_activity(
            event_type="guardian_decision_revoked", actor_id=self.current_user.id, actor_name=self.current_user.name,
            cosmonaut_id=sub.cosmonaut_id, badge_id=sub.badge_id,
            summary=f"Guardian decision revoked ({was}) for {cosmo_name}",
            details=f"{self.current_user.name} revoked the final decision on Attempt #{sub.attempt_number} (was: {was}, {g_asm.total_marks:.1f}/50). It is back with the Guardian for a new decision.")
        store.add_notification(
            recipient_id=sub.cosmonaut_id, title=f"Decision under review: {b_name}",
            message=f"The Guardian revoked the earlier decision on your Attempt #{sub.attempt_number} ({was}). It is being reconsidered; you will be notified of the new decision.",
            link_section="c_results")
        rev_id = store.get_mapped_reviewer_id(sub.badge_id, sub.cosmonaut_id)
        if rev_id:
            store.add_notification(
                recipient_id=rev_id, title=f"Guardian revoked a decision: {cosmo_name}",
                message=f"The Guardian revoked the final decision on {cosmo_name}'s Attempt #{sub.attempt_number} for {b_name}. Your marks and recommendation are unchanged.",
                link_section="c_badge_reviews")
        self.set_flash(f"Decision for {cosmo_name} on {b_name} (attempt {sub.attempt_number}) revoked. You can decide again.", "success")

    def execute_request_project(self, badge_id: str):
        """A cosmonaut asks the reviewer they are mapped to for the project of an allotted badge."""
        user = self.current_user
        if not user:
            return
        badge = store.get_badge(badge_id) if badge_id else None
        if not badge:
            raise ActionDenied("Badge not found.")
        my_tl = store.get_timeline(badge_id, user.id)
        if not my_tl and badge_id not in {b.id for b in store.get_badges_for_cosmonaut(user.id)}:
            raise ActionDenied("This badge is not allotted to you, so you cannot request its project.")
        if (my_tl and getattr(my_tl, "status", "") == "completed") or any(
                s.status == "approved" for s in store.get_submissions_for_cosmonaut(user.id, badge_id)):
            self.set_flash(f"You've already earned {badge.code}.", "info")
            return
        if store.get_project_prompt_for_cadet(badge_id, user.id):
            self.set_flash("Your project is already here. Use Submit Project Deliverables.", "info")
            return
        if store.get_project_request(badge_id, user.id):
            self.set_flash("You've already requested this project. Your reviewer has been notified.", "info")
            return
        reviewer_id = store.get_mapped_reviewer_id(badge_id, user.id)
        reviewer = store.get_user_by_id(reviewer_id) if reviewer_id else None
        if not reviewer:
            self.set_flash("No reviewer is assigned to you for this badge. Please contact your Guardian.", "error")
            return
        now = current_iso_timestamp()
        store.save_reviewer_project_prompt(ReviewerProjectPrompt(
            id=f"projreq_{badge_id}_{user.id}",
            badge_id=badge_id,
            reviewer_id=reviewer_id,
            reviewer_name=reviewer.name,
            cosmonaut_ids=[user.id],
            title="",
            description="",
            status="requested",
            created_at=now,
            sent_at=None,
        ))
        store.add_notification(
            recipient_id=reviewer_id,
            title=f"Project requested: {badge.code}",
            message=f"{user.name} asked you for the project of '{badge.title}'. Open Badge Reviews to create and send it.",
            event_type="project_request",
            related_badge_id=badge_id,
            link_section="c_badge_reviews",
        )
        store.add_activity(
            event_type="project_requested",
            actor_id=user.id,
            actor_name=user.name,
            cosmonaut_id=user.id,
            badge_id=badge_id,
            summary=f"Project requested for {badge.code} from {reviewer.name}",
            details=f"{user.name} requested the project for {badge.title} from mapped reviewer {reviewer.name}.",
        )
        self.set_flash(f"Project requested from {reviewer.name}. We'll notify you when it arrives.", "success")

    def _submission_modal_error(self, message: str):
        """The Submit Deliverables dialog covers the page, so a refusal (missing file, wrong type, too large, already graded...) is shown INSIDE the dialog,
        which stays open; a page flash would sit invisibly behind the backdrop."""
        self.modal_payload = {**(self.modal_payload or {}), "error": message}
        self.set_flash(message, "error")                              # and the page keeps the record of it (shown once the dialog is closed)

    def execute_submit_project(self, payload_dict: Any = None):
        if not self.current_user:
            return
        try:
            # Parse payload_dict if passed as JSON string
            if isinstance(payload_dict, str) and payload_dict.strip():
                try:
                    payload_dict = json.loads(payload_dict)
                except Exception:
                    payload_dict = {}
            if not isinstance(payload_dict, dict):
                payload_dict = {}

            # Read badge_id
            badge_id = payload_dict.get("badge_id")
            if not badge_id and IS_BROWSER:
                badge_el = js.document.getElementById("submission-badge-id")
                badge_id = str(badge_el.value) if badge_el else None
            badge_id = badge_id or self.cosmonaut_submission_badge_id

            badge = store.get_badge(badge_id)
            if not badge:
                self._submission_modal_error("Invalid badge selection.")
                return

            # Check prerequisites
            approved_asms = store.get_assessments_for_cosmonaut(self.current_user.id)
            approved_ids = {a.badge_id for a in approved_asms if a.decision == "approve"}
            for p in badge.prerequisites:
                if p not in approved_ids:
                    self._submission_modal_error(f"Cannot submit: Prerequisite milestone '{p}' is not yet completed and approved.")
                    return

            # ELIGIBILITY: a cadet may only submit against a badge that is mapped/assigned to them and
            # published (or one they already hold a timeline for). Previously ANY badge id was accepted.
            my_tl = store.get_timeline(badge_id, self.current_user.id)
            my_badge_ids = {b.id for b in store.get_badges_for_cosmonaut(self.current_user.id)}
            if not my_tl and badge_id not in my_badge_ids:
                self._submission_modal_error("This milestone is not allotted to you, so deliverables cannot be submitted for it.")
                return

            # The deliverables answer the project the mapped reviewer sent; without it there is nothing to submit.
            if not store.get_project_prompt_for_cadet(badge_id, self.current_user.id):
                self._submission_modal_error("Your project has not been sent yet. Your mapped reviewer will send it; it then appears under \"Project Allocated\".")
                return

            # Determine single submission / edit vs new submission
            existing_subs = store.get_submissions_for_cosmonaut(self.current_user.id, badge_id)
            latest_sub = existing_subs[-1] if existing_subs else None
            if latest_sub and latest_sub.status == "approved":
                self._submission_modal_error(f"{badge.code} has already been earned. No further attempts are needed.")
                return
            if latest_sub and latest_sub.status == "reviewer_assessed":
                self._submission_modal_error("Your latest attempt has been graded by the reviewer and is awaiting the Guardian's final decision. "
                               "You can submit a new attempt only if a retake is requested.")
                return
            # Only treat as edit if latest attempt is still pending or draft
            is_edit = bool(latest_sub and latest_sub.status in ("pending", "draft"))
            if is_edit and latest_sub:
                attempt_num = latest_sub.attempt_number
            elif latest_sub:
                attempt_num = latest_sub.attempt_number + 1
            else:
                attempt_num = 1

            # Extract fields from payload_dict or browser DOM
            pdf_name = payload_dict.get("pdf_name", "")
            pdf_payload = payload_dict.get("pdf_payload", "")
            code_name = payload_dict.get("code_name", "")
            code_payload = payload_dict.get("code_payload", "")
            gh_url = str(payload_dict.get("github_url", "")).strip()

            if IS_BROWSER:
                pdf_inp = js.document.getElementById("submission-pdf-file")
                code_inp = js.document.getElementById("submission-code-file")
                gh_inp = js.document.getElementById("submission-github-url")
                if not pdf_name and pdf_inp and hasattr(pdf_inp, "files") and pdf_inp.files and pdf_inp.files.length > 0:
                    pdf_name = pdf_inp.files[0].name
                if not code_name and code_inp and hasattr(code_inp, "files") and code_inp.files and code_inp.files.length > 0:
                    code_name = code_inp.files[0].name
                if not gh_url and gh_inp and gh_inp.value:
                    gh_url = str(gh_inp.value).strip()

            # DELIVERABLES: anything the cadet did not provide is inherited from their previous attempt.
            # Placeholder files / a fake GitHub URL are generated ONLY in demo mode -- in a real deployment
            # an empty submission used to be silently padded with dummy content that reviewers then graded.
            ref_sub = latest_sub
            if ref_sub:
                pdf_name = pdf_name or getattr(ref_sub, "pdf_name", "")
                pdf_payload = pdf_payload or getattr(ref_sub, "pdf_payload", "")
                code_name = code_name or getattr(ref_sub, "code_name", "")
                code_payload = code_payload or getattr(ref_sub, "code_payload", "")
                gh_url = gh_url or getattr(ref_sub, "github_url", "")

            demo_fill = _demo_mode_enabled()
            if not demo_fill:
                missing = [label for label, val in (
                    ("PDF architecture report", pdf_payload and pdf_name),
                    ("source-code file", code_payload and code_name),
                    ("GitHub repository URL", gh_url),
                ) if not val]
                if missing:
                    self._submission_modal_error("Please provide all deliverables before submitting. Missing: " + ", ".join(missing) + ".")
                    return

            if gh_url and not (gh_url.lower().startswith("https://") or gh_url.lower().startswith("http://")):
                self._submission_modal_error("The GitHub repository must be a valid http(s) URL (for example https://github.com/org/repo).")
                return
            if pdf_name and not pdf_name.lower().endswith(".pdf"):
                self._submission_modal_error("The architecture report must be a PDF file.")
                return
            if len(pdf_payload) > MAX_UPLOAD_CHARS or len(code_payload) > MAX_UPLOAD_CHARS:
                self._submission_modal_error("A deliverable is too large (limit about 9 MB per file). Please upload a smaller file.")
                return

            if not pdf_name:
                pdf_name = f"{self.current_user.name.split()[0]}_{badge.code}_Architecture_Report.pdf"
            if not pdf_payload:
                pdf_payload = "data/Chemistry%20Syllabus.pdf"

            if not code_name:
                code_name = f"{badge.code.lower().replace('-', '_')}_implementation.py"
            if not code_payload:
                code_payload = f'''"""
StarApp Academy: {badge.code} {badge.title} Implementation
Cosmonaut: {self.current_user.name} ({self.current_user.id})
Milestone Deliverable - Attempt #{attempt_num}
"""
import sys
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("{badge.code}")

def execute_pipeline():
    logger.info("Initializing enterprise pipeline for {badge.title}...")
    status = "SUCCESS"
    logger.info("Pipeline executed with status: %s", status)
    return status

if __name__ == "__main__":
    execute_pipeline()
'''

            if not gh_url:
                gh_url = f"https://github.com/starapp-cosmonauts/{badge.code.lower().replace('-', '_')}-deliverable"

            if is_edit and latest_sub:
                sub = latest_sub
                sub.file_name = pdf_name
                sub.payload = pdf_payload
                sub.pdf_name = pdf_name
                sub.pdf_payload = pdf_payload
                sub.code_name = code_name
                sub.code_payload = code_payload
                sub.github_url = gh_url
                sub.submitted_at = current_iso_timestamp()
                sub.status = "pending"
                store.save_submission(sub)
                action_word = "Updated"
            else:
                sub_id = f"sub_{self.current_user.id}_{badge_id}_{attempt_num}"
                sub = ProjectSubmission(
                    id=sub_id,
                    badge_id=badge_id,
                    cosmonaut_id=self.current_user.id,
                    attempt_number=attempt_num,
                    submission_type="multi",
                    payload=pdf_payload,
                    file_name=pdf_name,
                    submitted_at=current_iso_timestamp(),
                    status="pending",
                    pdf_name=pdf_name,
                    pdf_payload=pdf_payload,
                    code_name=code_name,
                    code_payload=code_payload,
                    github_url=gh_url
                )
                store.save_submission(sub)
                action_word = "Submitted"

            # Update timeline status
            tl = store.get_timeline(badge_id, self.current_user.id)
            if tl:
                tl.status = "awaiting_review"
                store.save_timeline(tl)

            # Late-submission awareness (the deadline is recorded, never silently ignored)
            late_note = ""
            try:
                dl = datetime.date.fromisoformat(str(getattr(tl, "submission_deadline", "") or "")[:10]) if tl else None
                if dl and datetime.date.today() > dl:
                    late_note = f" Submitted {(datetime.date.today() - dl).days} day(s) after the {dl.isoformat()} deadline."
            except ValueError:
                late_note = ""

            # Log activity
            store.add_activity(
                event_type="project_submitted",
                actor_id=self.current_user.id,
                actor_name=self.current_user.name,
                cosmonaut_id=self.current_user.id,
                badge_id=badge_id,
                summary=f"Project Deliverable Submitted (Attempt #{attempt_num})",
                details=f"{self.current_user.name} submitted {badge.code}: {badge.title} with PDF, Code, and GitHub repository.{late_note}"
            )

            # Route deliverable strictly to assigned reviewer (not guardian)
            assigned_rev_id = store.get_mapped_reviewer_id(badge_id, self.current_user.id)

            if assigned_rev_id:
                store.add_notification(
                    recipient_id=assigned_rev_id,
                    title=f"Project submitted: {self.current_user.name}",
                    message=f"{self.current_user.name} submitted Attempt #{attempt_num} for {badge.code}: {badge.title}. Open Badge Reviews and use Assessment to see the deliverables and allocate marks.{late_note}",
                    link_section="c_badge_reviews"
                )

            self.active_modal = None
            self.modal_payload = {}
            self.set_flash(f"Your {badge.code} deliverables are {action_word.lower()} and ready for assessment.", "success")
        except Exception as e:
            print("EXCEPTION in execute_submit_project:", e)
            self._submission_modal_error(f"Submission failed: {e}")

    _GOAL_ACTIONS = frozenset({
        # the cosmonaut's side
        "add_cosmonaut_goal", "open_goal_add_modal", "open_goal_complete_modal", "complete_cosmonaut_goal", "open_goal_resubmit_modal", "resubmit_cosmonaut_goal",
        # the reporting manager's side (checked against the goal's manager, not against a role)
        "approve_cosmonaut_goal", "open_goal_review_modal", "open_goal_verify_modal", "reject_cosmonaut_goal", "accept_cosmonaut_goal", "return_cosmonaut_goal",
        "select_reportee", "select_reportee_tab", "open_goal_proof_modal", "set_reportee_filter", "show_more_reportees", "toggle_reportee_menu",
        # contribution goals are picked from the Guardian's list
        "open_contribution_picker", "add_contribution_goals",
    })
    GOAL_PROOF_MAX_CHARS = 7_000_000          # about 5 MB of file once base64-encoded
    GOAL_PROOF_TYPES = ("image/", "application/pdf", "text/", "application/zip", "application/msword",
                        "application/vnd.openxmlformats-officedocument", "application/vnd.ms-")

    def _goal_totals(self, user_id: str, person: Any, cycle_id: str) -> Dict[str, Any]:
        """The goal summary as a page heads it: Learning and Contribution are out of the band's points for that cycle (Metrics), not out of the goals picked."""
        summary = store.goal_summary(user_id, cycle_id)
        enrolled = next((e for e in store.get_cycle_enrollments(cycle_id) if e.user_id == user_id), None)
        band = str(getattr(enrolled, "band_code", "") or getattr(person, "band", "")).upper()
        weights = store.get_kra_weightages(cycle_id).get(band)
        if weights:
            for key in ("learning", "contribution"):
                summary["categories"][key]["possible"] = weights[key]
        return summary

    def _render_direct_reports(self) -> str:
        """The manager's Direct Reports page (B2-B6 in the Cosmonaut portal, and the Guardian for B6 / unmapped people). It always shows the CURRENT cycle:
        the year / cycle choice of the Set Goals page does not reach it (a manager works on today's goals, so there is no dropdown here)."""
        with store.cycle_scope(store.get_active_cycle_id() or None):
            return self._render_direct_reports_in_cycle()

    def _render_direct_reports_in_cycle(self) -> str:
        me = self.current_user
        reports = store.get_direct_reports(me.id)
        ids = [u.id for u in reports]
        store.rehome_goals(ids)                                                 # goals written under an earlier manager follow the current one
        if self.reportee_id not in ids:
            self.reportee_id = ids[0] if ids else ""
        cid = store.get_effective_read_cycle_id()
        cyc = store.get_cycle(cid)
        sel = store.get_user_by_id(self.reportee_id) if self.reportee_id else None
        panel = ""
        if sel and self.goals_criteria_open and not (self.reportee_tab == "earning" and self.reportee_index_tab):
            enr = next((e for e in store.get_cycle_enrollments(cid) if e.user_id == sel.id), None)          # the band the person had IN the cycle on screen
            band = str(getattr(enr, "band_code", "") or getattr(sel, "band", "")).upper()
            wts = store.get_kra_weightages(cid).get(band, {"learning": 0, "earning": 0, "contribution": 0})
            panel = render_band_criteria_panel(band, self._track_code(sel), self.reportee_tab, wts, cycle_place(cyc)[1])
        return render_direct_reports(
            reports, store.manager_goal_counts(me.id), sel, store.get_goals(sel.id, cid) if sel else [], self._goal_totals(sel.id, sel, cid) if sel else {},
            self.reportee_tab, cycle_name=getattr(cyc, "name", "") or "", cycle_end=getattr(cyc, "end_date", "") or "",
            editable=(cid == store.get_active_cycle_id() and getattr(cyc, "status", "") in ("active", "evaluating")), manager_id=me.id,
            query=self.reportee_q, mode=self.reportee_filter, limit=self.reportee_limit, menu_open=self.reportee_menu,
            earning_html=(self._earning_panel_html(sel.id, sel.name, getattr(sel, "band", ""), cid, cyc, "manager") if (sel and self.reportee_tab == "earning") else ""),
            rating_html=(render_rating_controls(rating_context(store, cyc, me.id, sel.id, self._today_ist_iso()), sel.id, sel.name, own=False) if sel else ""),
            cycle_label=self._cycle_label(cyc), criteria_panel_html=panel)

    def _goal_notify(self, recipient_id: str, title: str, message: str):
        if recipient_id == "guardian_1":                                   # the Guardian has no approvals to do
            return
        store.add_notification(recipient_id, title, message, link_section="c_reportees")

    def _goal_proof_error(self, file_name: str, file_payload: str) -> str:
        if len(file_payload) > self.GOAL_PROOF_MAX_CHARS:
            return "That file is too large (5 MB maximum)."
        mime = file_payload[5:file_payload.find(";")] if file_payload.startswith("data:") and ";" in file_payload else ""
        if not (file_name and mime.startswith(self.GOAL_PROOF_TYPES)):
            return "Upload an image, PDF, document, text or zip file."
        return ""

    def execute_goal_action(self, action: str, payload: Any):
        """
        Set Goals + Direct Reports. A cosmonaut ADDS a goal (active cycle, deadline = the cycle's end); it goes to the reporting manager (`pending`).
        The manager APPROVES it (or REJECTS with a reason: the cosmonaut edits and resubmits). The cosmonaut COMPLETES approved goals (note and/or file or
        image), then SUBMITS the whole set to the manager, who ACCEPTS each goal (10 points) or RETURNS it with a reason. All of it is checked here: the
        cosmonaut side against the goal's owner, the manager side against the goal's manager - never just by hiding a button.
        """
        user = self.current_user
        if user is None:
            raise ActionDenied("Sign in to use goals.")
        if isinstance(payload, str) and payload.strip().startswith("{"):
            try:
                payload = json.loads(payload)
            except Exception:
                payload = {}
        p = payload if isinstance(payload, dict) else {}
        raw_id = str(p.get("goal_id", "") if isinstance(payload, dict) else (payload or "")).strip().strip('"')
        active_cid = store.get_active_cycle_id()
        now_label = lambda: current_iso_timestamp()                                    # noqa: E731

        # ---- the manager's window (read-only navigation) ----
        if action == "select_reportee":
            if raw_id in {u.id for u in store.get_direct_reports(user.id)}:
                self.reportee_id = raw_id
                self.reportee_index_tab = ""
            self.reportee_menu = False                                                 # picking a person closes the switcher menu
            return
        if action == "toggle_reportee_menu":
            self.reportee_menu = raw_id == "open"
            return
        if action == "set_reportee_filter":
            self.reportee_q = " ".join(str(p.get("q", "")).split())[:60]
            self.reportee_filter = "attention" if str(p.get("mode", "")) == "attention" else "all"
            self.reportee_limit = 15
            return
        if action == "show_more_reportees":
            self.reportee_limit = min(self.reportee_limit + 15, 500)
            return
        if action == "select_reportee_tab":
            tab = str(p.get("tab", "") if isinstance(payload, dict) else (payload or "")).strip().strip('"')
            if tab in store.GOAL_CATEGORIES:
                self.reportee_tab = tab
                self.reportee_index_tab = ""
            return

        # ---- cosmonaut: add a goal / submit the set (not tied to one goal) ----
        if action == "open_goal_add_modal":
            if getattr(user, "role", "") != "cosmonaut":
                raise ActionDenied("Goals can only be set from a Cosmonaut account.")
            self.cosmonaut_goals_tab = "learning"
            self.active_modal = "goal_add"
            self.modal_payload = {}
            return
        if action == "add_cosmonaut_goal":
            if getattr(user, "role", "") != "cosmonaut":
                raise ActionDenied("Goals can only be set from a Cosmonaut account.")
            self.active_modal = None                                        # the Add popup closes whatever the outcome (a message follows)
            category = str(p.get("category", "")).strip()
            title = " ".join(str(p.get("title", "")).split())
            detail = " ".join(str(p.get("detail", "")).split())[:500]
            if category not in store.GOAL_CATEGORIES:
                self.set_flash("Choose Learning, Earning or Contribution.", "error")
                return
            if category == "contribution":
                self.set_flash("Pick contribution goals from the list using Add contribution.", "info")
                return
            if len(title) < 3 or len(title) > 120:
                self.set_flash("Please enter a goal title of 3 to 120 characters.", "error")
                return
            power = ""
            if category == "learning" and str(p.get("power", "")).strip():
                power = power_group(p.get("power", ""))                  # a Learning goal names the Power of its badge; only Tech / Domain / Leadership are accepted
                if not power:
                    self.set_flash("Choose a Power: Tech, Domain or Leadership.", "error")
                    return
            if store.count_goals(user.id, category, active_cid) >= 30:
                self.set_flash("You've reached 30 goals in this section. Complete some first.", "warning")
                return
            cyc = store.get_cycle(active_cid)
            goal = store.add_goal(f"goal_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}", user.id, category, title, getattr(cyc, "end_date", "") or "", detail=detail, criteria=power)
            mgr = store.get_user_by_id(goal.get("manager_id", ""))
            self._goal_notify(goal.get("manager_id", ""), f"Goal awaiting approval: {user.name}", f"{user.name} added a {category} goal: \"{title}\".")
            self.cosmonaut_goals_tab = category
            if goal.get("manager_id") == "guardian_1":                      # nobody above this person: the goal approves itself
                store.goal_update(goal["id"], ("pending",), {"status": "approved", "decided_by": "auto", "decided_at": current_iso_timestamp(), "decision_note": ""}, "auto_approved", "auto")
                self.set_flash("Your goal is added and approved automatically.", "success")
                return
            self.set_flash(f"Your goal is with {mgr.name if mgr else 'your reporting manager'} for approval.", "success")
            return
        if action in ("open_contribution_picker", "add_contribution_goals"):
            if getattr(user, "role", "") != "cosmonaut":
                raise ActionDenied("Goals can only be set from a Cosmonaut account.")
            if action == "open_contribution_picker":
                self.cosmonaut_goals_tab = "contribution"
                self.active_modal = "contribution_picker"
                self.modal_payload = {}
                return
            # each picked contribution can be done several times (a quantity per item); `ids` (one each) is still accepted
            wanted: Dict[str, int] = {}
            raw_items = p.get("items") if isinstance(p.get("items"), list) else [{"id": i, "qty": 1} for i in (p.get("ids") or [])]
            bad_qty = False
            for it in raw_items[:60]:
                it = it if isinstance(it, dict) else {"id": it, "qty": 1}
                oid = str(it.get("id", "")).strip()
                try:
                    qty = int(str(it.get("qty", 1)).strip())
                except Exception:
                    qty = 0
                if not oid:
                    continue
                if not (1 <= qty <= 10):
                    bad_qty = True
                    continue
                wanted[oid] = wanted.get(oid, 0) + qty
            options = [(store.get_contribution_option(i), q) for i, q in wanted.items()]
            if bad_qty or not wanted or any((o is None or not o["active"]) for o, _q in options):
                self.set_flash("Select at least one contribution, 1 to 10 times each." if (bad_qty or not wanted) else "One of those contributions is no longer available.", "error")
                self.active_modal = "contribution_picker"
                return
            total = sum(q for _o, q in options)
            if store.count_goals(user.id, "contribution", active_cid) + total > 30:
                self.set_flash("A cycle can hold up to 30 contribution goals.", "warning")
                self.active_modal = "contribution_picker"
                return
            cyc = store.get_cycle(active_cid)
            mgr_id = store.resolve_goal_manager(user.id)
            for o, qty in options:
                for _n in range(qty):
                    store.add_goal(f"goal_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}", user.id, "contribution", o["name"], getattr(cyc, "end_date", "") or "",
                                   point_value=o["points"], catalog_id=o["id"], criteria=o["criteria"])
            mgr = store.get_user_by_id(mgr_id)
            if mgr_id == "guardian_1":                                       # nobody above this person: the picks approve themselves
                for g_ in store.get_goals(user.id, active_cid):
                    if g_["status"] == "pending" and g_["catalog_id"]:
                        store.goal_update(g_["id"], ("pending",), {"status": "approved", "decided_by": "auto", "decided_at": current_iso_timestamp(), "decision_note": ""}, "auto_approved", "auto")
            self._goal_notify(mgr_id, f"Contribution goals awaiting approval: {user.name}",
                              f"{user.name} picked {total} contribution goal{'s' if total != 1 else ''}: " + ", ".join((f"{o['name']} x{q}" if q > 1 else o["name"]) for o, q in options[:4]) + ("..." if len(options) > 4 else "") + ".")
            self.cosmonaut_goals_tab = "contribution"
            self.active_modal = None
            self.modal_payload = {}
            self.set_flash((f"{total} contribution goal{'s' if total != 1 else ''} added and approved automatically." if mgr_id == "guardian_1" else f"{total} contribution goal{'s' if total != 1 else ''} sent to {mgr.name if mgr else 'your reporting manager'} for approval."), "success")
            return

        # ---- everything below works on ONE goal ----
        goal = store.get_goal(raw_id) if raw_id else None
        if not goal:
            self.set_flash("We couldn't find that goal.", "error")
            return
        if store.rehome_goals([goal["cosmonaut_id"]]):                          # the owner's reporting manager changed since the goal was written
            goal = store.get_goal(raw_id) or goal
        is_owner = goal["cosmonaut_id"] == user.id
        is_manager = goal["manager_id"] == user.id
        if action == "open_goal_proof_modal":
            name, data = store.get_goal_proof(raw_id)
            if not (is_owner or is_manager) or not data:
                self.set_flash("No file is attached to this goal.", "info")
                return
            self.active_modal = "goal_proof"
            self.modal_payload = {"goal_id": raw_id}
            return
        if goal["cycle_id"] != active_cid:
            self.set_flash("Goals can be changed only in the active cycle.", "warning")
            return

        # ---- cosmonaut side ----
        if action in ("open_goal_complete_modal", "complete_cosmonaut_goal", "open_goal_resubmit_modal", "resubmit_cosmonaut_goal"):
            if not is_owner or getattr(user, "role", "") != "cosmonaut":
                self.set_flash("We couldn't find that goal.", "error")
                return
            self.cosmonaut_goals_tab = goal["category"]
            if action == "open_goal_complete_modal":
                if goal["status"] not in ("approved", "returned"):
                    self.set_flash("You can complete this goal once your manager approves it.", "info")
                    return
                self.active_modal = "goal_complete"
                self.modal_payload = {"goal_id": raw_id}
                return
            if action == "open_goal_resubmit_modal":
                if goal["status"] != "rejected":
                    return
                self.active_modal = "goal_resubmit"
                self.modal_payload = {"goal_id": raw_id}
                return
            if action == "resubmit_cosmonaut_goal":
                title = goal["title"] if goal.get("catalog_id") else " ".join(str(p.get("title", "")).split())
                if len(title) < 3 or len(title) > 120:
                    self.set_flash("Please enter a goal title of 3 to 120 characters.", "error")
                    self.active_modal = "goal_resubmit"
                    self.modal_payload = {"goal_id": raw_id}
                    return
                mid = store.resolve_goal_manager(user.id)
                if store.goal_update(raw_id, ("rejected",), {"title": title, "status": "pending", "manager_id": mid, "decided_by": "", "decided_at": "", "decision_note": ""},
                                     "resubmitted", user.id, title):
                    self._goal_notify(mid, f"Goal resubmitted for approval: {user.name}", f"{user.name} updated a goal and sent it again: \"{title}\".")
                    self.set_flash("Your updated goal is back with your reporting manager.", "success")
                self.active_modal = None
                self.modal_payload = {}
                return
            # complete_cosmonaut_goal
            note = str(p.get("note", "")).strip()
            file_name = str(p.get("file_name", "")).strip()[:200]
            file_payload = str(p.get("file_payload", ""))
            problem = ""
            if goal["status"] not in ("approved", "returned"):
                problem = "A goal can be completed once your manager has approved it."
            elif len(note) > 1000:
                problem = "Keep the note under 1000 characters."
            elif not note and not file_payload:
                problem = "Add a note or upload a file or image to complete this goal."
            elif file_payload:
                problem = self._goal_proof_error(file_name, file_payload)
            if problem:
                self.set_flash(problem, "error")
                self.active_modal = "goal_complete"
                self.modal_payload = {"goal_id": raw_id}
                return
            stamp = now_label()
            top = goal["manager_id"] == "guardian_1"
            fields = {"status": "accepted" if top else "in_review", "completed_at": stamp, "submitted_at": stamp, "completion_note": note,
                      "proof_name": file_name if file_payload else "", "proof_payload": file_payload}
            if top:                                                           # nobody above this person: completing pays the points at once
                fields.update({"evaluated_by": "auto", "evaluated_at": stamp, "points": goal["point_value"]})
            if store.goal_update(raw_id, ("approved", "returned"), fields, "completed_auto" if top else "submitted", user.id, note):
                if top:
                    self.set_flash(f"Goal completed. You earned {goal['point_value']} points.", "success")
                    self.active_modal = None
                    self.modal_payload = {}
                    return
                self._goal_notify(goal["manager_id"], f"Goal completed - awaiting your approval: {user.name}", f"{user.name} completed \"{goal['title']}\". Review what was submitted and approve it.")
                self.set_flash("Your goal is with your reporting manager for approval.", "success")
            self.active_modal = None
            self.modal_payload = {}
            return

        # ---- reporting manager side ----
        if not is_manager:
            self.set_flash("This person doesn't report to you.", "error")
            return
        owner = store.get_user_by_id(goal["cosmonaut_id"])
        owner_name = owner.name if owner else goal["cosmonaut_id"]
        if action == "approve_cosmonaut_goal":
            if store.goal_update(raw_id, ("pending",), {"status": "approved", "decided_by": user.id, "decided_at": now_label(), "decision_note": ""}, "approved", user.id):
                store.add_notification(goal["cosmonaut_id"], f"Goal approved by {user.name}", f"\"{goal['title']}\" is approved. You can start working on it.", link_section="c_goals")
                self.set_flash(f"{owner_name}'s goal is approved.", "success")
            return
        if action == "open_goal_verify_modal":
            if goal["status"] != "in_review":
                return
            self.active_modal = "goal_verify"
            self.modal_payload = {"goal_id": raw_id}
            return
        if action == "open_goal_review_modal":
            mode = str(p.get("mode", "")).strip()
            if (mode, goal["status"]) not in (("reject", "pending"), ("return", "in_review")):
                return
            self.active_modal = "goal_review"
            self.modal_payload = {"goal_id": raw_id, "mode": mode}
            return
        if action == "accept_cosmonaut_goal":
            if store.goal_update(raw_id, ("in_review",), {"status": "accepted", "evaluated_by": user.id, "evaluated_at": now_label(), "evaluation_note": "",
                                                          "points": goal["point_value"]}, "accepted", user.id):
                summary = store.goal_summary(goal["cosmonaut_id"], active_cid)
                done = summary["set_status"] == "completed"
                store.add_notification(goal["cosmonaut_id"], f"Goal completed: +{goal['point_value']} points",
                                       (f"All your goals this cycle are completed - {summary['points']} points." if done else f"\"{goal['title']}\" was approved by {user.name}."),
                                       link_section="c_goals")
                self.set_flash(f"{goal['point_value']} points awarded to {owner_name}." + (" All goals for this cycle are complete." if done else ""), "success")
            self.active_modal = None
            self.modal_payload = {}
            return
        if action in ("reject_cosmonaut_goal", "return_cosmonaut_goal"):
            note = " ".join(str(p.get("note", "")).split())
            reject = action == "reject_cosmonaut_goal"
            self.modal_payload = {"goal_id": raw_id, "mode": "reject" if reject else "return"}
            if len(note) < 3 or len(note) > 500:
                self.set_flash("Please add a short reason (3 to 500 characters) so they know what to change.", "error")
                self.active_modal = "goal_review"
                return
            if reject:
                ok = store.goal_update(raw_id, ("pending",), {"status": "rejected", "decided_by": user.id, "decided_at": now_label(), "decision_note": note}, "rejected", user.id, note)
            else:
                ok = store.goal_update(raw_id, ("in_review",), {"status": "returned", "evaluated_by": user.id, "evaluated_at": now_label(), "evaluation_note": note}, "returned", user.id, note)
            if ok:
                store.add_notification(goal["cosmonaut_id"], f"Goal {'rejected' if reject else 'returned'} by {user.name}", f"\"{goal['title']}\": {note}", link_section="c_goals")
                self.set_flash(f"Goal {'rejected' if reject else 'returned'}, and {owner_name} has your reason.", "success")
            self.active_modal = None
            self.modal_payload = {}
            return

    def execute_contribution_catalog_action(self, action: str, payload: Any):
        """
        Guardian only. The Contribution page (people table: band, name, taken, completed) and its Saved Contributions page: add a contribution goal, edit
        one, or switch one on / off. Goals cosmonauts already picked keep their points. Everything here is refused for anybody else.
        """
        if not self._is_guardian_user():
            raise ActionDenied("Only the Guardian manages the contribution goals.")
        if isinstance(payload, str) and payload.strip().startswith("{"):
            try:
                payload = json.loads(payload)
            except Exception:
                payload = {}
        p = payload if isinstance(payload, dict) else {}
        raw_id = str(p.get("id", "") if isinstance(payload, dict) else (payload or "")).strip().strip('"')
        if action == "set_earning_filter":
            p = payload if isinstance(payload, dict) else {}
            band = str(p.get("band", "all"))
            self.earn_band = band if band in ("B1", "B2", "B3", "B4", "B5", "B6") else "all"
            self.earn_q = " ".join(str(p.get("q", "")).split())[:60]
            self.earn_limit = 25
            return
        if action == "show_more_earners":
            self.earn_limit = min(self.earn_limit + 25, 1000)
            return
        if action == "set_contribution_filter":
            band = str(p.get("band", "all")).strip().upper()
            self.contrib_band = band if band in ("B1", "B2", "B3", "B4", "B5", "B6") else "all"
            self.contrib_q = " ".join(str(p.get("q", "")).split())[:60]
            self.contrib_limit = 25
            return
        if action == "show_more_contributors":
            self.contrib_limit = min(self.contrib_limit + 25, 1000)
            return
        if action == "open_contribution_option_modal":
            if raw_id and not store.get_contribution_option(raw_id):
                self.set_flash("We couldn't find that contribution goal.", "error")
                return
            self.active_modal = "contribution_option_modal"
            self.modal_payload = {"id": raw_id}
            return
        if action == "toggle_contribution_option":
            opt = store.get_contribution_option(raw_id)
            if not opt:
                self.set_flash("We couldn't find that contribution goal.", "error")
                return
            store.set_contribution_active(raw_id, not opt["active"])
            self.set_flash(f"\"{opt['name']}\" is now {'hidden from' if opt['active'] else 'available to'} cosmonauts.", "success")
            return
        # save_contribution_option: add (no id) or edit (id)
        criteria = " ".join(str(p.get("criteria", "")).split())
        name = " ".join(str(p.get("name", "")).split())
        try:
            points = int(str(p.get("points", "")).strip())
        except Exception:
            points = 0
        active = bool(p.get("active", True))
        self.active_modal = "contribution_option_modal"
        self.modal_payload = {"id": raw_id}
        if not (3 <= len(criteria) <= 80) or not (3 <= len(name) <= 80):
            self.set_flash("Please enter a criteria and goal name of 3 to 80 characters.", "error")
            return
        if not (1 <= points <= 50):
            self.set_flash("Points must be a whole number from 1 to 50.", "error")
            return
        if raw_id:
            result = store.update_contribution_option(raw_id, criteria, name, points, active)
            if result == "duplicate":
                self.set_flash("This goal already exists under that criteria.", "warning")
                return
            if result == "missing":
                self.set_flash("We couldn't find that contribution goal.", "error")
                return
            self.set_flash(f"\"{name}\" saved. Goals already chosen keep their points.", "success")
        else:
            opt = store.add_contribution_option(criteria, name, points, self.current_user.id)
            if not opt:
                self.set_flash("This goal already exists under that criteria.", "warning")
                return
            if not active:
                store.set_contribution_active(opt["id"], False)
            self.set_flash(f"\"{name}\" ({points} points) is now available to cosmonauts." if active else f"\"{name}\" added and hidden from cosmonauts.", "success")
        self.active_modal = None
        self.modal_payload = {}

    def execute_submit_extension_request(self, payload: Dict[str, Any]):
        try:
            if isinstance(payload, str) and payload.strip():
                try:
                    payload = json.loads(payload)
                except Exception:
                    pass
            if not isinstance(payload, dict):
                payload = {}

            badge_id = payload.get("badge_id")
            prop_date = payload.get("proposed_deadline")
            reason = payload.get("reason")

            tl = store.get_timeline(badge_id, self.current_user.id)
            if not tl:
                # Previously a made-up default deadline was used, so extensions could be requested for ANY badge.
                self.set_flash("You can request extensions only for your own milestones.", "error")
                return
            if getattr(tl, "status", "") == "completed":
                self.set_flash("This milestone is complete, so no extension is needed.", "info")
                return
            if any(e.badge_id == badge_id and e.status == "pending" for e in store.get_extensions_for_cosmonaut(self.current_user.id)):
                self.set_flash("An extension request for this milestone is already pending.", "info")
                return
            curr_date = tl.submission_deadline

            valid, err = validate_extension_request(curr_date, prop_date, reason)
            if not valid:
                self.set_flash(f"Request error: {err}", "error")
                return

            ext_id = f"ext_{self.current_user.id}_{badge_id}_{int(time.time() * 1000)}"
            ext = DeadlineExtension(
                id=ext_id,
                badge_id=badge_id,
                cosmonaut_id=self.current_user.id,
                current_deadline=curr_date,
                proposed_deadline=prop_date,
                reason=reason,
                status="pending"
            )
            store.save_extension(ext)

            badge = store.get_badge(badge_id)
            b_name = badge.code if badge else badge_id

            store.add_activity(
                event_type="extension_requested",
                actor_id=self.current_user.id,
                actor_name=self.current_user.name,
                cosmonaut_id=self.current_user.id,
                badge_id=badge_id,
                summary=f"Deadline Extension Requested for {b_name}",
                details=f"Proposed deadline: {prop_date}. Reason: {reason}"
            )

            store.add_notification(
                recipient_id="guardian_1",
                title="Deadline Extension Request",
                message=f"{self.current_user.name} requested an extension for {b_name} to {prop_date}.",
                link_section="g_extensions"
            )

            self.set_flash("Your extension request is with the Guardian.", "success")
        except Exception as e:
            self.set_flash(f"Failed to submit extension request: {e}", "error")

    def execute_extension_decision(self, payload: Dict[str, Any]):
        if isinstance(payload, str) and payload.strip():
            try:
                payload = json.loads(payload)
            except Exception:
                pass
        if not isinstance(payload, dict):
            payload = {}

        ext_id = payload.get("extension_id")
        decision = payload.get("decision")  # "approved" or "rejected"
        response_note = payload.get("response_note", "")

        ext = store.get_extension(ext_id)
        if ext:
            ext.status = decision
            ext.guardian_response = response_note
            ext.decided_at = current_iso_timestamp()
            store.save_extension(ext)

            # If approved, update badge timeline application-wide
            if decision == "approved":
                tl = store.get_timeline(ext.badge_id, ext.cosmonaut_id)
                if tl:
                    tl.submission_deadline = ext.proposed_deadline
                    store.save_timeline(tl)

            badge = store.get_badge(ext.badge_id)
            b_name = badge.code if badge else ext.badge_id

            store.add_activity(
                event_type=f"extension_{decision}",
                actor_id=self.current_user.id,
                actor_name=self.current_user.name,
                cosmonaut_id=ext.cosmonaut_id,
                badge_id=ext.badge_id,
                summary=f"Deadline Extension {decision.title()} for {b_name}",
                details=f"New deadline: {ext.proposed_deadline if decision == 'approved' else ext.current_deadline}. Note: {response_note}"
            )

            guardian_name = self.current_user.name if self.current_user else "Arjun Mehta"
            store.add_notification(
                recipient_id=ext.cosmonaut_id,
                title=f"Extension Request {decision.title()}",
                message=f"{guardian_name} {decision} your deadline extension request for {b_name}. Note: {response_note}",
                link_section="c_extensions"
            )

            self.active_modal = None
            self.set_flash(f"Extension request {decision}.", "success")

    def execute_broadcast_announcement(self, payload: Dict[str, Any]):
        title = payload.get("title", "").strip()
        message = payload.get("message", "").strip()
        target_type = payload.get("target_type", "all")
        target_ids = payload.get("target_ids", [])
        badge_id = payload.get("badge_id", "")

        valid, err = validate_announcement_input(title, message, target_type, target_ids)
        if not valid:
            self.set_flash(f"Announcement error: {err}", "error")
            return

        ann_id = f"ann_{len(store.get_all_announcements()) + 1}"
        ann = Announcement(
            id=ann_id,
            title=title,
            message=message,
            author_id=self.current_user.id,
            author_name=self.current_user.name,
            target_type=target_type,
            target_cosmonaut_ids=target_ids if target_type == "selected" else [c.id for c in store.get_all_cosmonauts()],
            badge_id=badge_id
        )
        store.save_announcement(ann)

        # Notify recipients
        recipients = target_ids if target_type == "selected" else [c.id for c in store.get_all_cosmonauts()]
        for cid in recipients:
            store.add_notification(
                recipient_id=cid,
                title="New Academy Announcement",
                message=f"{title}: {message[:60]}...",
                link_section="c_announcements"
            )

        store.add_activity(
            event_type="announcement_published",
            actor_id=self.current_user.id,
            actor_name=self.current_user.name,
            cosmonaut_id="",
            badge_id=badge_id,
            summary=f"Announcement Broadcasted: '{title}'",
            details=f"Target: {'All 6 Cosmonauts' if target_type == 'all' else len(target_ids)}"
        )

        self.active_modal = None
        self.set_flash("Your announcement has been sent.", "success")

    def _save_badge_allotment_edit(self, badge: Badge, payload: Dict[str, Any]):
        """
        The Edit option of an EXISTING badge: only (a) which cosmonauts are on the badge and WHICH REVIEWER each one is
        mapped to, and (b) the milestone timeline can change. Everything else on the badge (code, title, description,
        project brief, band, taxonomy, workflow state, publication, reviewer, pass mark) is preserved - values for those in
        the payload are ignored, so the read-only UI is not the only thing protecting them.

        Reviewer rules (server-enforced): a reviewer can only be one who is ALREADY mapped to this badge; a cosmonaut being
        newly added must match the badge's band; each cosmonaut has at most one reviewer. Reassignments are written to the
        band mappings, each cosmonaut's timeline (reviewer + review window), and the reviewer's accepted request, so the
        reviewer's own portal, the Mapping page and the Timeline view all agree.
        """
        import datetime as _dt

        all_users = {c.id: c for c in store.get_all_cosmonauts()}
        wanted: List[str] = []
        for cid in payload.get("assigned_cosmonaut_ids") or []:
            if cid in all_users and cid not in wanted:
                wanted.append(cid)
        if not wanted:
            self.set_flash("Assign at least one cosmonaut to this badge.", "warning")
            return

        old_ids = list(getattr(badge, "assigned_cosmonaut_ids", []) or [])
        removed = [cid for cid in old_ids if cid not in wanted]
        added = [cid for cid in wanted if cid not in old_ids]

        # new people must match the badge's criteria (its band)
        b_band = getattr(badge, "target_band", "") or ""
        mismatch = [cid for cid in added if b_band and getattr(all_users[cid], "band", "") != b_band]
        if mismatch:
            names = ", ".join(all_users[cid].name for cid in mismatch)
            self.set_flash(f"{names} {'is' if len(mismatch) == 1 else 'are'} not in Band {b_band}, so can't be added to {badge.code}.", "error")
            return

        # a cosmonaut who already started this badge cannot be taken off it
        blocked = [cid for cid in removed if store.get_submissions_for_cosmonaut(cid, badge_id=badge.id)]
        if blocked:
            names = ", ".join((store.get_user_by_id(cid).name if store.get_user_by_id(cid) else cid) for cid in blocked)
            self.set_flash(f"{names} already submitted work for {badge.code}, so can't be removed.", "error")
            return

        # ---- reviewers: who is mapped to this badge now, and who should each cosmonaut belong to
        cosmo_lookup = dict(getattr(store, "users", None) or {})
        cosmo_lookup.update(all_users)
        matched = _extract_badge_mapping_details(badge, cosmo_lookup, store.get_band_mappings())[4]
        mapping_owner: Dict[int, str] = {}
        current_owner: Dict[str, str] = {}
        for idx, m in enumerate(matched):
            revs = m.get("reviewers") or []
            if not revs:
                continue
            mapping_owner[idx] = revs[0]
            for cid in m.get("cosmonauts") or []:
                current_owner.setdefault(cid, revs[0])
        present_reviewers = set(mapping_owner.values())

        requested = payload.get("reviewer_assignments")
        assign: Dict[str, str] = {}
        for cid in wanted:
            rid = (requested.get(cid) if isinstance(requested, dict) and cid in requested else current_owner.get(cid, "")) or ""
            if rid and rid not in present_reviewers:
                self.set_flash("Assign cosmonauts only to reviewers already mapped to this badge.", "error")
                return
            assign[cid] = rid

        # ---- timeline dates
        old_tl = dict(badge.default_timeline or {})
        fields = ("assignment_date", "learning_start_date", "learning_end_date", "project_start_date",
                  "project_end_date", "submission_deadline", "review_date", "expected_award_date")
        new_vals = {k: (payload.get(k) or old_tl.get(k) or "") for k in fields}
        for k, v in new_vals.items():
            if not v:
                continue
            try:
                _dt.date.fromisoformat(str(v)[:10])
            except ValueError:
                self.set_flash(f"'{v}' isn't a valid date.", "error")
                return
        for a_key, b_key, label in (("learning_start_date", "learning_end_date", "Learning"),
                                    ("project_start_date", "project_end_date", "Project")):
            if new_vals[a_key] and new_vals[b_key] and str(new_vals[b_key])[:10] < str(new_vals[a_key])[:10]:
                self.set_flash(f"The {label} end time must be after its start.", "error")
                return

        # ---- everything validated: write
        merged_tl = {**old_tl, **{k: v for k, v in new_vals.items() if v}}
        merged_tl["publication_date"] = merged_tl.get("publication_date") or merged_tl.get("assignment_date", "")
        badge.default_timeline = merged_tl
        badge.assigned_cosmonaut_ids = wanted
        store.save_badge(badge)

        # band mappings: each mapping keeps exactly the cosmonauts now assigned to its reviewer (existing order first)
        placed: set = set()
        window_of: Dict[str, List[str]] = {}
        for idx, m in enumerate(matched):
            owner = mapping_owner.get(idx)
            if not owner:
                continue
            existing = [c for c in (m.get("cosmonauts") or []) if c in wanted]
            candidates = existing + [c for c in wanted if c not in existing]
            new_list = [c for c in candidates if assign.get(c) == owner and c not in placed]
            placed.update(new_list)
            window_of.setdefault(owner, list(m.get("review_dates") or []))
            if new_list != (m.get("cosmonauts") or []):
                m["cosmonauts"] = new_list
                store.save_band_mapping(m)

        live = bool(getattr(badge, "is_published", False))
        for cid in wanted:
            rid = assign[cid]
            window_json = json.dumps(window_of.get(rid, [])) if rid else "[]"
            tl = store.get_timeline(badge.id, cid)
            if not tl:
                tl = BadgeTimeline(
                    badge_id=badge.id, cosmonaut_id=cid, reviewer_id=rid,
                    assignment_date=merged_tl.get("assignment_date", ""), publication_date=merged_tl.get("publication_date", ""),
                    learning_start_date=merged_tl.get("learning_start_date", ""), learning_end_date=merged_tl.get("learning_end_date", ""),
                    project_start_date=merged_tl.get("project_start_date", ""), project_end_date=merged_tl.get("project_end_date", ""),
                    submission_deadline=merged_tl.get("submission_deadline", ""), review_date=merged_tl.get("review_date", ""),
                    expected_award_date=merged_tl.get("expected_award_date", ""),
                    status="active" if live else "locked", review_window_json=window_json,
                )
            else:
                tl.assignment_date = merged_tl.get("assignment_date", tl.assignment_date)
                tl.learning_start_date = merged_tl.get("learning_start_date", tl.learning_start_date)
                tl.learning_end_date = merged_tl.get("learning_end_date", tl.learning_end_date)
                tl.project_start_date = merged_tl.get("project_start_date", tl.project_start_date)
                tl.project_end_date = merged_tl.get("project_end_date", tl.project_end_date)
                tl.submission_deadline = merged_tl.get("submission_deadline", tl.submission_deadline)
                tl.review_date = merged_tl.get("review_date", tl.review_date)
                tl.expected_award_date = merged_tl.get("expected_award_date", tl.expected_award_date)
                tl.reviewer_id = rid
                tl.review_window_json = window_json
            store.save_timeline(tl)

        for cid in removed:      # (the band mappings above already dropped them - only wanted cosmonauts are kept)
            store.delete_timeline(badge.id, cid)

        # the reviewer's accepted / pending request lists the cadets they will review
        for req in store.get_mapping_requests():
            ref_match = req.get("badge_id") == badge.id or req.get("badge") in (badge.title, badge.code)
            if ref_match and req.get("status") in ("accepted", "pending") and req.get("reviewer_id") in present_reviewers:
                mine = [c for c in wanted if assign.get(c) == req["reviewer_id"]]
                if mine != (req.get("cosmonaut_ids") or []):
                    req["cosmonaut_ids"] = mine
                    store.add_mapping_request(req)

        # tell a reviewer when somebody is newly handed to them
        moved_in = [(cid, rid) for cid, rid in assign.items() if rid and rid != current_owner.get(cid, "")]
        for cid, rid in moved_in:
            store.add_notification(
                recipient_id=rid,
                title=f"Cadet added to your review group: {badge.code}",
                message=f"{all_users[cid].name} was assigned to you for '{badge.title}' (Band {b_band}).",
                link_section="c_project_requests", event_type="mapping_request", related_badge_id=badge.id,
            )

        store.add_activity(
            event_type="badge_updated",
            actor_id=self.current_user.id,
            actor_name=self.current_user.name,
            cosmonaut_id="",
            badge_id=badge.id,
            summary=f"Allotment & timeline updated for {badge.code}: {badge.title}",
            details=f"{len(wanted)} cosmonauts (+{len(added)} added, -{len(removed)} removed, {len(moved_in)} assigned to a reviewer).",
        )
        self.active_modal = None
        self.set_flash(
            f"{badge.code} updated: {len(wanted)} cosmonauts (+{len(added)}, -{len(removed)}), {len(moved_in)} assigned to a reviewer, timeline saved.", "success")

    def execute_save_badge(self, payload: Dict[str, Any]):
        badge_id = payload.get("badge_id", "")
        existing_for_edit = store.get_badge(badge_id) if badge_id else None
        if existing_for_edit:
            self._save_badge_allotment_edit(existing_for_edit, payload)
            return
        code = payload.get("code", "").strip()
        title = payload.get("title", "").strip()
        desc = payload.get("description", "").strip()
        reqs = payload.get("project_requirements", "").strip()
        prereqs = payload.get("prerequisites", [])
        assigned_ids = payload.get("assigned_cosmonaut_ids", [])

        # Timeline milestones decided by Guardian
        alloc_date = payload.get("assignment_date") or current_iso_timestamp()[:10]
        learn_start = payload.get("learning_start_date") or alloc_date
        learn_end = payload.get("learning_end_date") or "2026-12-01"
        proj_start = payload.get("project_start_date") or "2026-12-02"
        proj_end = payload.get("project_end_date") or "2026-12-14"
        sub_deadline = payload.get("submission_deadline") or "2026-12-15"
        review_date = payload.get("review_date") or "2026-12-18"
        award_date = payload.get("expected_award_date") or "2026-12-20"

        valid, err = validate_badge_input({"title": title, "code": code})
        if not valid:
            self.set_flash(f"Badge validation error: {err}", "error")
            return

        write_cid = store.get_active_cycle_id()
        is_new = not badge_id
        if is_new:
            badge_id = f"badge_{code.lower().replace('-', '_')}"
            existing_other = store.get_badge(badge_id)
            if existing_other and (getattr(existing_other, "cycle_id", DEFAULT_CYCLE_ID) or DEFAULT_CYCLE_ID) != write_cid:
                badge_id = f"{write_cid}__{badge_id}"

        existing_badge = None if is_new else store.get_badge(badge_id)
        badge_cycle_id = getattr(existing_badge, "cycle_id", "") if existing_badge else write_cid
        default_alloc = False if is_new else getattr(existing_badge, "is_allocated", True)

        all_cosmo_ids = [c.id for c in store.get_all_cosmonauts()]
        # Cohort requirement: When Guardian creates/updates a milestone, update for ALL Cosmonauts unless specific assignees provided
        if not assigned_ids:
            assigned_ids = all_cosmo_ids

        default_tl = {
            "assignment_date": alloc_date,
            "publication_date": alloc_date,
            "learning_start_date": learn_start,
            "learning_end_date": learn_end,
            "project_start_date": proj_start,
            "project_end_date": proj_end,
            "submission_deadline": sub_deadline,
            "review_date": review_date,
            "expected_award_date": award_date
        }

        badge = Badge(
            id=badge_id,
            code=code,
            title=title,
            category=payload.get("category", "Foundations"),
            description=desc,
            learning_outcomes=payload.get("learning_outcomes", ["Master core milestone concepts"]),
            learning_topics=payload.get("learning_topics", ["Foundations", "Architecture"]),
            prerequisites=prereqs,
            project_requirements=reqs,
            is_published=True,
            assigned_cosmonaut_ids=assigned_ids,
            default_timeline=default_tl,
            is_allocated=payload.get("is_allocated", default_alloc),
            cycle_id=badge_cycle_id
        )
        store.save_badge(badge)

        # Ensure timelines exist and reflect Guardian's decisions for all assigned Cosmonauts
        for cid in assigned_ids:
            tl = store.get_timeline(badge.id, cid)
            if not tl:
                new_tl = BadgeTimeline(
                    badge_id=badge.id,
                    cosmonaut_id=cid,
                    assignment_date=alloc_date,
                    publication_date=alloc_date,
                    learning_start_date=learn_start,
                    learning_end_date=learn_end,
                    project_start_date=proj_start,
                    project_end_date=proj_end,
                    submission_deadline=sub_deadline,
                    review_date=review_date,
                    expected_award_date=award_date,
                    status="locked" if is_new else "active"
                )
                store.save_timeline(new_tl)
            else:
                tl.assignment_date = alloc_date
                tl.learning_start_date = learn_start
                tl.learning_end_date = learn_end
                tl.project_start_date = proj_start
                tl.project_end_date = proj_end
                tl.submission_deadline = sub_deadline
                tl.review_date = review_date
                tl.expected_award_date = award_date
                store.save_timeline(tl)

            if is_new:
                creator_name = self.current_user.name if self.current_user else "Arjun Mehta"
                store.add_notification(
                    recipient_id=cid,
                    title=f"New Milestone Available: {code}",
                    message=f"{creator_name} created new milestone {code}: {title}. The previous locked milestone is now unlocked!",
                    link_section="c_roadmap"
                )

        store.add_activity(
            event_type="badge_created" if is_new else "badge_updated",
            actor_id=self.current_user.id,
            actor_name=self.current_user.name,
            cosmonaut_id="",
            badge_id=badge.id,
            summary=f"Badge {badge.code}: {badge.title} {'Created' if is_new else 'Updated'}",
            details=f"Assigned to {len(assigned_ids)} Cosmonauts."
        )

        self.active_modal = None
        self.set_flash(f"Badge {badge.code} saved successfully.", "success")

    def execute_save_material(self, payload: Dict[str, Any]):
        badge_id = payload.get("badge_id", "")
        title = payload.get("title", "").strip()
        desc = payload.get("description", "").strip()
        mat_type = payload.get("material_type", "doc")
        url_or_data = payload.get("url_or_data", "").strip()
        topic = payload.get("topic", "General")

        if not title or not url_or_data:
            self.set_flash("Please add a title and a resource link or file.", "error")
            return

        mat_id = f"mat_{len(store.get_materials()) + 1}"
        mat = LearningMaterial(
            id=mat_id,
            badge_id=badge_id,
            topic=topic,
            title=title,
            description=desc,
            material_type=mat_type,
            url_or_data=url_or_data,
            upload_date=current_iso_timestamp()
        )
        store.save_material(mat)

        badge = store.get_badge(badge_id)
        b_name = badge.code if badge else badge_id

        store.add_activity(
            event_type="material_published",
            actor_id=self.current_user.id if self.current_user else "guardian_1",
            actor_name=self.current_user.name if self.current_user else "Guardian",
            cosmonaut_id="",
            badge_id=badge_id,
            summary=f"Learning Material Published for {b_name}",
            details=f"Title: {title} ({mat_type.upper()})"
        )

        self.active_modal = None
        self.set_flash(f"'{title}' is now available for {b_name}.", "success")

    def execute_save_bulk_materials(self, payload: Any):
        if isinstance(payload, str) and payload.strip():
            try:
                payload = json.loads(payload)
            except Exception:
                payload = {}
        if not isinstance(payload, dict):
            payload = {}

        # Fallback to single save if legacy fields are passed
        if ("url_or_data" in payload or "title" in payload) and "pdfs" not in payload and "youtube_links" not in payload:
            return self.execute_save_material(payload)

        badge_id = payload.get("badge_id", "")
        topic = payload.get("topic", "General Module").strip() or "General Module"
        desc = payload.get("description", "").strip() or "Milestone learning resource"
        pdfs = payload.get("pdfs", [])
        youtube_links = payload.get("youtube_links", [])

        if not badge_id:
            all_b = store.get_all_badges()
            if all_b:
                badge_id = all_b[0].id

        badge = store.get_badge(badge_id)
        b_name = badge.code if badge else badge_id
        saved_count = 0
        import time

        # Process uploaded PDFs
        for idx, pdf in enumerate(pdfs):
            name = pdf.get("name", f"Document_{idx+1}")
            data_url = pdf.get("dataUrl", "")
            if not data_url:
                continue
            mat_id = f"mat_pdf_{int(time.time()*1000)}_{idx+1}"
            title = name.replace(".pdf", "").replace("_", " ").title()
            mat = LearningMaterial(
                id=mat_id,
                badge_id=badge_id,
                topic=topic,
                title=title,
                description=desc,
                material_type="pdf",
                url_or_data=data_url,
                upload_date=current_iso_timestamp()
            )
            store.save_material(mat)
            saved_count += 1

        # Process YouTube links
        for idx, yt in enumerate(youtube_links):
            url = yt.get("url", "").strip()
            title = yt.get("title", "").strip()
            if not url:
                continue
            if not title:
                title = f"{b_name}: Video Lecture {idx+1}"
            mat_id = f"mat_yt_{int(time.time()*1000)}_{idx+1}"
            mat = LearningMaterial(
                id=mat_id,
                badge_id=badge_id,
                topic=topic,
                title=title,
                description=desc,
                material_type="youtube",
                url_or_data=url,
                upload_date=current_iso_timestamp()
            )
            store.save_material(mat)
            saved_count += 1

        if saved_count > 0:
            store.add_activity(
                event_type="material_published",
                actor_id=self.current_user.id if self.current_user else "guardian_1",
                actor_name=self.current_user.name if self.current_user else "Guardian",
                cosmonaut_id="",
                badge_id=badge_id,
                summary=f"Published {saved_count} Learning Materials for {b_name}",
                details=f"Topic: {topic} &bull; {len(pdfs)} PDF(s), {len(youtube_links)} Video(s)"
            )
            self.set_flash(f"{saved_count} learning resource{'s' if saved_count != 1 else ''} published for {b_name}.", "success")
        else:
            self.set_flash("Add at least one PDF or YouTube link.", "error")

        self.active_modal = None

    def execute_update_material(self, payload: Any):
        if isinstance(payload, str) and payload.strip():
            try:
                payload = json.loads(payload)
            except Exception:
                payload = {}
        if not isinstance(payload, dict):
            payload = {}

        mat_id = payload.get("material_id", "")
        mat = store.get_material(mat_id)
        if not mat:
            self.set_flash("We couldn't find that material.", "error")
            return

        mat.badge_id = payload.get("badge_id", mat.badge_id)
        mat.title = payload.get("title", mat.title).strip() or mat.title
        mat.topic = payload.get("topic", mat.topic).strip() or mat.topic
        mat.description = payload.get("description", mat.description).strip()
        mat.material_type = payload.get("material_type", mat.material_type)
        new_url = payload.get("url_or_data", "").strip()
        if new_url:
            mat.url_or_data = new_url

        store.save_material(mat)
        self.active_modal = None
        self.set_flash(f"'{mat.title}' has been updated.", "success")

    # ==========================================================================
    # MODAL DIALOG RENDERER
    # ==========================================================================

    def render_active_modal(self) -> str:
        if not self.active_modal:
            return ""

        title = "StarApp Dialog"
        body = ""

        if self.active_modal == "notifications":
            title = "Notifications & Alerts"
            notifs = store.get_notifications(self.current_user.id) if self.current_user else []
            items = []
            for n in notifs:
                items.append(f"""
                <div style="padding:12px; border-radius:var(--radius-sm); background:rgba(234,244,255,0.7); margin-bottom:8px; border-left:4px solid var(--deep-frozen-midnight);">
                    <div style="font-weight:700; color:var(--frost-navy); font-size:0.8125rem;">{escape(n.title)}</div>
                    <div style="font-size:0.78125rem; color:var(--frost-navy); margin-top:2px;">{escape(n.message)}</div>
                    <div style="font-size:0.6875rem; color:var(--frost-navy-50); margin-top:4px;">{escape(ist_plain(n.created_at))}</div>
                </div>
                """)
            body = "".join(items) if items else empty_state('bell', "No notifications")

        elif self.active_modal == "badge_detail":
            badge_id = self.modal_payload.get("badge_id")
            badge = store.get_badge(badge_id)
            if badge and self.current_user:
                title = f"{badge.code}: {badge.title} — Lifecycle Timeline"
                is_guardian = (self.current_user.role == "guardian")
                cosmo_id = (self.selected_guardian_cosmo_id if self.selected_guardian_cosmo_id != "all" else "cosmo_1") if is_guardian else self.current_user.id
                tl = store.get_timeline(badge.id, cosmo_id)
                mats = store.get_materials(badge.id)
                approved_ids = {a.badge_id for a in store.get_assessments_for_cosmonaut(cosmo_id) if a.decision == "approve"}
                is_unlocked_for_cosmo = getattr(badge, "is_allocated", False) and badge.is_published and cosmo_id in badge.assigned_cosmonaut_ids
                state = "completed" if badge.id in approved_ids else ("active" if is_unlocked_for_cosmo else "locked")
                if not is_guardian and state == "locked":
                    title = "Milestone locked"
                body = render_badge_detail_modal_content(badge, cosmo_id, tl, mats, state, is_guardian=is_guardian)

        elif self.active_modal == "marksheet_modal":
            asm_id = self.modal_payload.get("marksheet_id")
            marksheet = store.get_assessment(asm_id)
            if not marksheet and asm_id:
                # 1. Check actual cosmonaut benchmark assessments (Aarav Sharma)
                if asm_id in ("asm_c1_ing_2", "asm_c1_sql_201") or "cosmo_1" in asm_id:
                    is_sql = "sql" in asm_id.lower()
                    b_id = "badge_sql_201" if is_sql else "badge_ing_104"
                    marksheet = AssessmentMarksheet(
                        id=asm_id,
                        submission_id=f"sub_cosmo_1_{b_id}",
                        attempt_number=1 if is_sql else 2,
                        badge_id=b_id,
                        cosmonaut_id="cosmo_1",
                        reviewer_id="guardian_1",
                        reviewer_name="Arjun Mehta",
                        reviewed_at="2026-11-08",
                        decision="approve",
                        business_understanding=9.5,
                        architecture_report=9.5 if is_sql else 9.0,
                        technical_knowledge=9.5,
                        presentation=9.5,
                        qa=9.0,
                        strength_areas="High rubric excellence, distributed system architecture diagrams, and comprehensive automated test fixtures.",
                        improvement_areas="Explore partition rebalance cost modeling under unexpected consumer group crash scenarios.",
                        overall_feedback="Audited milestone evaluation passed with Honors Distinction."
                    )
                else:
                    # 2. Check demo cosmonauts for benchmark assessment marksheet preview
                    from starapp.dashboard_demo import get_dashboard_demo_cosmonauts
                    for demo in get_dashboard_demo_cosmonauts():
                        for a in demo.get("assessments", []):
                            candidate_id = a.get("id") or f"asm_{demo['id']}_{a.get('badge_code','').lower()}"
                            if candidate_id == asm_id:
                                b_id = a.get("badge_id", "")
                                marksheet = AssessmentMarksheet(
                                    id=asm_id,
                                    submission_id=f"sub_{demo['id']}_{a.get('badge_code','').lower()}",
                                    attempt_number=a.get("attempt_number", 1),
                                    badge_id=b_id,
                                    cosmonaut_id=demo["id"],
                                    reviewer_id="guardian_1",
                                    reviewer_name="Arjun Mehta",
                                    reviewed_at=a.get("reviewed_at", "2026-11-01"),
                                    decision=a.get("decision", "approve"),
                                    business_understanding=float(a.get("business_understanding", 9.0)),
                                    architecture_report=float(a.get("architecture_report", 9.0)),
                                    technical_knowledge=float(a.get("technical_knowledge", 9.0)),
                                    presentation=float(a.get("presentation", 9.0)),
                                    qa=float(a.get("qa", 9.0)),
                                    strength_areas="Strong technical implementation, reliable architectural diagrams and clean code modularity.",
                                    improvement_areas="Continue refining automated test edge-cases and distributed failure handling.",
                                    overall_feedback=f"Audited benchmark assessment for {demo['name']}."
                                )
                                break
                        if marksheet:
                            break

            if marksheet:
                b_code = marksheet.badge_id.replace("badge_", "").upper()
                title = f"Evaluated Marksheet — {b_code}"
                badge = store.get_badge(marksheet.badge_id)
                all_atts = [a for a in store.get_all_assessments() if a.badge_id == marksheet.badge_id and a.cosmonaut_id == marksheet.cosmonaut_id]
                if not all_atts:
                    all_atts = [marksheet]
                body = render_standard_marksheet(marksheet, badge, all_atts)

        elif self.active_modal == "material_preview":
            mat_id = self.modal_payload.get("material_id")
            mat = store.get_material(mat_id)
            if mat:
                badge = store.get_badge(mat.badge_id)
                badge_label = f"{badge.code}: {badge.title}" if badge else mat.badge_id
                title = f"{mat.title} ({badge_label})"
                if mat.material_type == "youtube":
                    # Convert watch/share URL to clean embed URL
                    embed_url = mat.url_or_data
                    if "watch?v=" in embed_url:
                        vid = embed_url.split("watch?v=")[1].split("&")[0]
                        embed_url = f"https://www.youtube.com/embed/{vid}?autoplay=1&rel=0"
                    elif "youtu.be/" in embed_url:
                        vid = embed_url.split("youtu.be/")[1].split("?")[0]
                        embed_url = f"https://www.youtube.com/embed/{vid}?autoplay=1&rel=0"
                    elif "/embed/" in embed_url:
                        if "?" not in embed_url:
                            embed_url = f"{embed_url}?autoplay=1&rel=0"

                    body = f"""
                    <div style="margin-bottom:12px; display:flex; justify-content:space-between; align-items:center; background:rgba(23,52,92,0.06); padding:8px 14px; border-radius:var(--radius-xs); border:1px solid var(--icy-steel-50);">
                        <span style="font-size:0.75rem; font-weight:800; color:var(--deep-frozen-midnight);">{escape(badge_label)}</span>
                        <span style="font-size:0.71875rem; font-weight:700; color:var(--frost-navy-50);">Topic: {escape(mat.topic)}</span>
                    </div>
                    <div class="media-embed-container" style="box-shadow:var(--shd, 0 8px 30px rgba(7,22,41,0.25)); border-radius:var(--radius-md); overflow:hidden;">
                        <iframe src="{escape(embed_url)}" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowfullscreen style="border:0;"></iframe>
                    </div>
                    <div style="margin-top:14px; padding:12px 16px; background:#FFFFFF; border-radius:var(--radius-sm); border:1px solid var(--icy-steel-30);">
                        <div style="font-size:0.6875rem; font-weight:800; text-transform:uppercase; color:var(--deep-frozen-midnight); margin-bottom:4px;">Lecture Overview & Study Objectives:</div>
                        <p style="font-size:0.84375rem; line-height:1.55; color:var(--frost-navy); margin:0;">{escape(mat.description)}</p>
                    </div>
                    <div style="display:flex; justify-content:flex-end; margin-top:16px;">
                        <button type="button" class="btn-metal" onclick="window.StarAppBridge.dispatchAction('close_modal', '{{}}')">Close Video Player</button>
                    </div>
                    """
                elif mat.material_type == "pdf":
                    raw_pdf_url = mat.url_or_data.replace(' ', '%20') if (mat.url_or_data and not mat.url_or_data.startswith('http') and not mat.url_or_data.startswith('data:')) else (mat.url_or_data or 'data/Chemistry%20Syllabus.pdf')
                    clean_pdf_url = f"{raw_pdf_url}#toolbar=1&navpanes=0&pagemode=none&view=FitH"
                    download_url = raw_pdf_url
                    body = f"""
                    <div style="margin-bottom:12px; display:flex; justify-content:space-between; align-items:center; background:rgba(23,52,92,0.06); padding:10px 16px; border-radius:var(--radius-xs); border:1px solid var(--icy-steel-50); flex-wrap:wrap; gap:8px;">
                        <div>
                            <span style="font-size:0.78125rem; font-weight:800; color:var(--deep-frozen-midnight);">{escape(badge_label)}</span>
                            <span style="font-size:0.71875rem; font-weight:700; color:var(--frost-navy-50); margin-left:8px;">Topic: {escape(mat.topic)}</span>
                        </div>
                        <div style="display:flex; align-items:center; gap:8px;">
                            <a href="{escape(raw_pdf_url)}" target="_blank" class="btn-secondary btn-sm" style="font-size:0.71875rem; font-weight:700; text-decoration:none; display:inline-flex; align-items:center; gap:5px; padding:4px 12px;">
                                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
                                Open in Full Tab
                            </a>
                            <a href="{escape(download_url)}" download="{escape(mat.title)}.pdf" class="btn-secondary btn-sm" style="font-size:0.71875rem; font-weight:700; text-decoration:none; display:inline-flex; align-items:center; gap:5px; padding:4px 12px;">
                                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
                                Download PDF
                            </a>
                        </div>
                    </div>
                    <div style="background:#FFFFFF; border-radius:var(--radius-md); overflow:hidden; border:1.5px solid var(--icy-steel-50); box-shadow:var(--shd, 0 8px 32px rgba(7,22,41,0.12)); margin-bottom:12px;">
                        <object data="{escape(clean_pdf_url)}" type="application/pdf" style="width:100%; height:72vh; min-height:600px; border:none; display:block;">
                            <iframe class="pdf-preview-box" src="{escape(clean_pdf_url)}" style="width:100%; height:72vh; min-height:600px; border:none; display:block;" title="{escape(mat.title)}"></iframe>
                        </object>
                    </div>
                    <div style="padding:12px 16px; background:#FFFFFF; border-radius:var(--radius-sm); border:1px solid var(--icy-steel-30); display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                        <div style="flex:1; min-width:240px;">
                            <div style="font-size:0.6875rem; font-weight:800; text-transform:uppercase; color:var(--deep-frozen-midnight); margin-bottom:2px;">Document Syllabus & Engineering Context:</div>
                            <p style="font-size:0.8125rem; line-height:1.5; color:var(--frost-navy); margin:0;">{escape(mat.description)}</p>
                        </div>
                        <button type="button" class="btn-metal" onclick="window.StarAppBridge.dispatchAction('close_modal', '{{}}')">Close Document Reader</button>
                    </div>
                    """
                else:
                    body = f"""
                    <pre style="background:var(--frost-navy); color:var(--snow-white); padding:16px; border-radius:var(--radius-md); max-height:400px; overflow:auto;"><code>{escape(mat.url_or_data)}</code></pre>
                    <p style="font-size:0.84375rem; margin-top:10px; color:var(--frost-navy);">{escape(mat.description)}</p>
                    <div style="display:flex; justify-content:flex-end; margin-top:16px;">
                        <button type="button" class="btn-metal" onclick="window.StarAppBridge.dispatchAction('close_modal', '{{}}')">Close Viewer</button>
                    </div>
                    """

        elif self.active_modal == "review_submission":
            sub_id = self.modal_payload.get("submission_id")
            sub = store.get_submission(sub_id)
            if sub:
                badge = store.get_badge(sub.badge_id)
                cosmo = store.get_user_by_id(sub.cosmonaut_id)
                title = f"Project Assessment: {badge.code}"
                existing_asm = store.get_assessment_for_submission(sub.id)
                prev_asms = [a for a in store.get_assessments_for_cosmonaut(sub.cosmonaut_id, sub.badge_id) if a.attempt_number < sub.attempt_number]
                body = render_assessment_modal_content(sub, badge, cosmo, existing_asm, prev_asms)

        elif self.active_modal == "decide_extension":
            if isinstance(self.modal_payload, str) and self.modal_payload.strip():
                try:
                    self.modal_payload = json.loads(self.modal_payload)
                except Exception:
                    pass
            ext_id = self.modal_payload.get("extension_id") if isinstance(self.modal_payload, dict) else ""
            decision = self.modal_payload.get("decision", "approved") if isinstance(self.modal_payload, dict) else "approved"
            ext = store.get_extension(ext_id)
            badge = store.get_badge(ext.badge_id) if ext else None
            badge_label = f"{badge.code}: {badge.title}" if badge else (ext.badge_id if ext else "Milestone")
            cosmo = store.get_user_by_id(ext.cosmonaut_id) if ext else None
            cosmo_name = cosmo.name if cosmo else (ext.cosmonaut_id if ext else "Cosmonaut")
            title = f"{decision.title()} Extension: {badge.code if badge else 'Request'}"
            body = f"""
            <form onsubmit="event.preventDefault(); const n=document.getElementById('ext-decision-note').value; window.StarAppBridge.dispatchAction('submit_extension_decision', JSON.stringify({{extension_id:'{ext_id}', decision:'{decision}', response_note:n}}));">
                <div style="font-size:0.875rem; margin-bottom:14px; color:var(--frost-navy);">
                    Are you sure you want to <strong style="color:var(--deep-frozen-midnight);">{decision.upper()}</strong> the extension request from <strong>{escape(cosmo_name)}</strong> for <strong>{escape(badge_label)}</strong>?
                </div>
                <div style="background:rgba(234,244,255,0.7); padding:12px 16px; border:1px solid var(--icy-steel-30); border-radius:var(--radius-sm); margin-bottom:16px; font-size:0.8125rem; line-height:1.5;">
                    <div style="display:flex; justify-content:space-between; margin-bottom:6px;">
                        <span><strong>Original Cutoff:</strong> <span style="font-family:var(--font-family-mono);">{escape(ext.current_deadline if ext else 'N/A')}</span></span>
                        <span><strong>Proposed Cutoff:</strong> <span style="font-family:var(--font-family-mono); font-weight:800; color:var(--deep-frozen-midnight);">{escape(ext.proposed_deadline if ext else 'N/A')}</span></span>
                    </div>
                    <div><strong>Cosmonaut Rationale:</strong> {escape(ext.reason if ext else 'N/A')}</div>
                </div>
                <div class="form-group">
                    <label class="form-label" style="font-weight:700;">Mentor Feedback / Decision Note (Optional)</label>
                    <textarea id="ext-decision-note" class="form-textarea" style="min-height:85px; font-size:0.8125rem;" placeholder="Add guidance, expectations, or schedule details for the cosmonaut..."></textarea>
                </div>
                <div style="display:flex; justify-content:flex-end; gap:10px; margin-top:18px;">
                    <button type="button" class="btn-secondary" onclick="window.StarAppBridge.dispatchAction('close_modal', '{{}}')">Cancel</button>
                    <button type="submit" class="btn-metal" style="font-weight:700;">Confirm {decision.title()} &rarr;</button>
                </div>
            </form>
            """

        elif self.active_modal == "create_announcement":
            title = "Broadcast Academy Announcement"
            cosmo_checks = []
            for c in store.get_all_cosmonauts():
                cosmo_checks.append(f"""
                <label style="display:flex; align-items:center; gap:6px; font-size:0.78125rem; margin-right:12px;">
                    <input type="checkbox" name="ann-target-cosmo" value="{c.id}">
                    <span>{escape(c.name)}</span>
                </label>
                """)

            badge_opts = ['<option value="">None (Academy-Wide)</option>']
            for b in store.get_all_badges():
                badge_opts.append(f'<option value="{b.id}">{escape(b.code)}: {escape(b.title)}</option>')

            body = f"""
            <form onsubmit="event.preventDefault(); const t=document.getElementById('ann-title').value; const m=document.getElementById('ann-msg').value; const tt=document.getElementById('ann-target-type').value; const b=document.getElementById('ann-badge').value; const boxes=document.querySelectorAll('input[name=ann-target-cosmo]:checked'); const sel=[]; boxes.forEach(x=>sel.push(x.value)); window.StarAppBridge.dispatchAction('broadcast_announcement', JSON.stringify({{title:t, message:m, target_type:tt, target_ids:sel, badge_id:b}}));">
                <div class="form-group">
                    <label class="form-label">Announcement Title</label>
                    <input type="text" id="ann-title" class="form-control" placeholder="e.g. Workshop Reschedule" required>
                </div>
                <div class="form-group">
                    <label class="form-label">Message Body</label>
                    <textarea id="ann-msg" class="form-textarea" placeholder="Enter broadcast details..." required></textarea>
                </div>
                <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
                    <div class="form-group">
                        <label class="form-label">Target Audience</label>
                        <select id="ann-target-type" class="form-select" onchange="const c=document.getElementById('ann-cosmo-select-box'); if(this.value=='selected'){{c.style.display='block';}}else{{c.style.display='none';}}">
                            <option value="all">All 6 Cosmonauts</option>
                            <option value="selected">Selected Cosmonauts Only</option>
                        </select>
                    </div>
                    <div class="form-group">
                        <label class="form-label">Associated Milestone (Optional)</label>
                        <select id="ann-badge" class="form-select">
                            {"".join(badge_opts)}
                        </select>
                    </div>
                </div>

                <div id="ann-cosmo-select-box" style="display:none; margin-bottom:16px; background:rgba(234,244,255,0.4); padding:10px 14px; border-radius:var(--radius-sm); border:1px solid var(--icy-steel-30);">
                    <div style="font-size:0.75rem; font-weight:700; color:var(--deep-frozen-midnight); margin-bottom:6px;">Select Individual Recipients:</div>
                    <div style="display:flex; flex-wrap:wrap; gap:8px;">
                        {"".join(cosmo_checks)}
                    </div>
                </div>

                <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:16px;">
                    <button type="button" class="btn-secondary" onclick="window.StarAppBridge.dispatchAction('close_modal', '{{}}')">Cancel</button>
                    <button type="submit" class="btn-metal">Broadcast Announcement</button>
                </div>
            </form>
            """

        elif self.active_modal == "locked_milestone_notice":
            idx = self.modal_payload.get("index", "5")
            lock_ic_16 = get_icon("lock", 16, "margin-right:6px;")
            lock_ic_32 = get_icon("lock", 32)
            title = f"{lock_ic_16} Milestone {idx} is Locked & Classified"
            body = f"""
            <div style="text-align:center; padding:10px 0;">
                <div style="display:inline-flex; align-items:center; justify-content:center; width:64px; height:64px; border-radius:50%; background:rgba(23,52,92,0.08); margin:0 auto 14px; color:var(--deep-frozen-midnight);">{lock_ic_32}</div>
                <h3 style="color:var(--frost-navy); font-weight:800; font-size:1.25rem; margin-bottom:8px;">Milestone {escape(str(idx))} Sealed</h3>
                <p style="font-size:0.84375rem; color:var(--frost-navy-75); line-height:1.6; max-width:440px; margin:0 auto 16px;">
                    This milestone curriculum and project parameters are managed by your Guardian, <strong>Arjun Mehta</strong>. Once your current sprint deliverables are reviewed and certified, Arjun Mehta will publish the timeline and unlock this milestone for your cohort.
                </p>
                <div style="background:rgba(234,244,255,0.6); padding:12px; border-radius:var(--radius-sm); border:1px solid var(--icy-steel-30); font-size:0.75rem; color:var(--frost-navy); margin-bottom:20px;">
                    <strong>Next Action:</strong> Complete and submit your active milestone (<strong>ING-104 Ingestion Foundations</strong>) to qualify for advancement.
                </div>
                <button type="button" class="btn-metal" onclick="window.StarAppBridge.dispatchAction('close_modal', '{{}}')">Acknowledged</button>
            </div>
            """

        elif self.active_modal in ["create_badge", "edit_badge"]:
            is_edit = self.active_modal == "edit_badge"
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id) if is_edit else None

            title = "Allot & Set Milestone Timeline" if is_edit else "Create & Allot New Badge Milestone"
            code = badge.code if badge else ""
            b_title = badge.title if badge else ""
            desc = badge.description if badge else ""
            reqs = badge.project_requirements if badge else ""
            assigned = badge.assigned_cosmonaut_ids if badge else [c.id for c in store.get_all_cosmonauts()]

            dt = badge.default_timeline if badge else {}
            alloc_val = dt.get("assignment_date") or current_iso_timestamp()[:10]
            learn_start_val = dt.get("learning_start_date") or alloc_val
            learn_end_val = dt.get("learning_end_date") or "2026-12-01"
            proj_start_val = dt.get("project_start_date") or "2026-12-02"
            proj_end_val = dt.get("project_end_date") or "2026-12-14"
            sub_deadline_val = dt.get("submission_deadline") or "2026-12-15"
            review_date_val = dt.get("review_date") or "2026-12-18"
            award_date_val = dt.get("expected_award_date") or "2026-12-20"

            all_cosmonauts = store.get_all_cosmonauts()
            assign_html = render_badge_edit_assignees(badge, store, assigned)

            cal_ico = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>'

            def _d(field_id: str, value: str, min_id: str = "", pair_id: str = "") -> str:
                # the real value lives in a hidden input (same id the submit handler reads, ISO format);
                # the visible control opens the glass calendar instead of the browser's native one
                extra = (f' data-gd-min="{min_id}"' if min_id else "") + (f' data-gd-pair="{pair_id}"' if pair_id else "")
                return (
                    f'<span class="gd-field"><input type="hidden" id="{field_id}" value="{escape(value)}">'
                    f'<button type="button" class="gd-btn" data-gd-input="{field_id}"{extra} onclick="window.StarAppBridge.openDatePicker(this)">'
                    f'<span class="gd-label">{escape(_fmt_nice_date(value))}</span>{cal_ico}</button></span>'
                )

            def _date_card(num: int, title_txt: str, inputs: str) -> str:
                return (
                    f'<div class="eb-date">'
                    f'<span class="eb-date-title"><b>{num}</b>{title_txt}</span>'
                    f'<span class="eb-date-inputs">{inputs}</span></div>'
                )

            dates_html = "".join([
                _date_card(1, "Allocated Date", _d("tl-alloc-date", alloc_val)),
                _date_card(2, "Learning Time", _d("tl-learn-start", learn_start_val, pair_id="tl-learn-end") + "<span>&rarr;</span>" + _d("tl-learn-end", learn_end_val, min_id="tl-learn-start")),
                _date_card(3, "Project Time", _d("tl-proj-start", proj_start_val, pair_id="tl-proj-end") + "<span>&rarr;</span>" + _d("tl-proj-end", proj_end_val, min_id="tl-proj-start")),
                _date_card(4, "Official Submission", _d("tl-sub-deadline", sub_deadline_val)),
                _date_card(5, "Review &amp; Defense", _d("tl-review-date", review_date_val)),
                _date_card(6, "Badge Earned (Target)", _d("tl-award-date", award_date_val)),
            ])

            if is_edit and badge:
                # Existing badge: no details card at all - only the cosmonauts and the timeline are edited here. The badge's own
                # content travels as hidden inputs (the server ignores it for an existing badge anyway).
                details_html = f"""
                    <div hidden>
                        <input type="hidden" id="badge-code" value="{escape(code)}">
                        <input type="hidden" id="badge-title" value="{escape(b_title)}">
                        <input type="hidden" id="badge-desc" value="{escape(desc)}">
                        <input type="hidden" id="badge-reqs" value="{escape(reqs)}">
                    </div>
                """
            else:
                details_html = f"""
                    <section class="eb-card eb-details">
                        <div class="eb-card-head"><h4 class="eb-card-title"><span class="eb-ico">{get_icon("award", 17)}</span>Badge Details</h4></div>
                        <div class="eb-row">
                            <div class="eb-field">
                                <label class="eb-label" for="badge-code">Badge Code</label>
                                <input type="text" id="badge-code" class="eb-input is-mono" value="{escape(code)}" placeholder="e.g. SQL-201" required>
                            </div>
                            <div class="eb-field">
                                <label class="eb-label" for="badge-title">Badge Title</label>
                                <input type="text" id="badge-title" class="eb-input is-strong" value="{escape(b_title)}" placeholder="e.g. Distributed Ingestion" required>
                            </div>
                        </div>
                        <div class="eb-field">
                            <label class="eb-label" for="badge-desc">Milestone Description</label>
                            <textarea id="badge-desc" class="eb-text" rows="3" required>{escape(desc)}</textarea>
                        </div>
                        <div class="eb-field eb-grow">
                            <label class="eb-label" for="badge-reqs">Project Deliverable Requirements</label>
                            <textarea id="badge-reqs" class="eb-text is-prompt" rows="9" required>{escape(reqs)}</textarea>
                        </div>
                    </section>
                """

            body = f"""
            <form class="eb-form" onsubmit="event.preventDefault(); const c=document.getElementById('badge-code').value; const t=document.getElementById('badge-title').value; const d=document.getElementById('badge-desc').value; const r=document.getElementById('badge-reqs').value; const al=document.getElementById('tl-alloc-date').value; const ls=document.getElementById('tl-learn-start').value; const le=document.getElementById('tl-learn-end').value; const ps=document.getElementById('tl-proj-start').value; const pe=document.getElementById('tl-proj-end').value; const sd=document.getElementById('tl-sub-deadline').value; const rd=document.getElementById('tl-review-date').value; const aw=document.getElementById('tl-award-date').value; const boxes=document.querySelectorAll('input[name=badge-assignee]:checked'); const sel=[]; boxes.forEach(x=>sel.push(x.value)); window.StarAppBridge.dispatchAction('save_badge_form', JSON.stringify({{badge_id:'{b_id}', code:c, title:t, description:d, project_requirements:r, assigned_cosmonaut_ids:sel, reviewer_assignments:window.StarAppBridge.collectReviewerAssignments(), assignment_date:al, learning_start_date:ls, learning_end_date:le, project_start_date:ps, project_end_date:pe, submission_deadline:sd, review_date:rd, expected_award_date:aw}}));">
                <div class="eb-grid{' is-edit' if (is_edit and badge) else ''}">
                    {details_html}

                    <section class="eb-card eb-assign">
                        <div class="eb-card-head">
                            <h4 class="eb-card-title"><span class="eb-ico">{get_icon("users", 17)}</span>Assigned Cosmonauts <span class="md-count"><span id="eb-count">{len(assigned)}</span>&nbsp;/&nbsp;{len(all_cosmonauts)}</span></h4>
                            <button type="button" class="eb-mini-btn is-danger" onclick="window.StarAppBridge.clearAssignees()">Remove all</button>
                        </div>
                        {assign_html}
                    </section>

                    <section class="eb-card eb-timeline">
                        <div class="eb-card-head">
                            <h4 class="eb-card-title"><span class="eb-ico">{get_icon("calendar", 17)}</span>Milestone Timeline</h4>
                            <span class="eb-sub">6 sequential gates</span>
                        </div>
                        <div class="eb-dates{' is-rows' if (is_edit and badge) else ''}">{dates_html}</div>
                    </section>
                </div>

                <div class="eb-footer">
                    <button type="button" class="btn-secondary" onclick="window.StarAppBridge.dispatchAction('close_modal', '{{}}')">Cancel</button>
                    <button type="submit" class="btn-metal">Save Allotment &amp; Timeline &rarr;</button>
                </div>
            </form>
            """

        elif self.active_modal == "add_material":
            title = "Upload Learning Materials (Multi-File & Video Links)"
            badge_opts = []
            for b in store.get_all_badges():
                badge_opts.append(f'<option value="{b.id}">{escape(b.code)}: {escape(b.title)}</option>')

            body = f"""
            <form onsubmit="event.preventDefault(); window.StarAppBridge.submitBulkMaterials();">
                <div class="form-group" style="margin-bottom:12px;">
                    <label class="form-label" style="font-size:0.75rem; font-weight:800; color:var(--frost-navy); margin-bottom:4px; display:block;">Target Milestone Badge *</label>
                    <select id="bulk-mat-badge" class="form-select" style="font-size:0.78125rem; font-weight:700;">
                        {"".join(badge_opts)}
                    </select>
                </div>

                <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-bottom:14px;">
                    <div class="form-group" style="margin:0;">
                        <label class="form-label" style="font-size:0.75rem; font-weight:800; color:var(--frost-navy); margin-bottom:4px; display:block;">Topic / Module Category *</label>
                        <input type="text" id="bulk-mat-topic" class="form-control" placeholder="e.g. Ingestion Foundations, Module 1" value="Module Specification" required>
                    </div>
                    <div class="form-group" style="margin:0;">
                        <label class="form-label" style="font-size:0.75rem; font-weight:800; color:var(--frost-navy); margin-bottom:4px; display:block;">Batch Description / Notes</label>
                        <input type="text" id="bulk-mat-desc" class="form-control" placeholder="e.g. Masterclass lectures and technical documentation.">
                    </div>
                </div>

                <!-- 1. PDF Uploads (Multiples Supported) -->
                <div style="margin-bottom:16px; padding:14px; background:rgba(234,244,255,0.6); border-radius:var(--radius-sm); border:1.5px solid var(--icy-steel-50);">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
                        <div style="font-size:0.78125rem; font-weight:800; color:var(--deep-frozen-midnight); text-transform:uppercase; letter-spacing:0.5px; display:flex; align-items:center; gap:6px;">
                            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
                            Upload PDF Documents (Multiple Files Supported)
                        </div>
                        <span style="font-size:0.6875rem; font-weight:700; color:var(--frost-navy-50);">Supports .pdf</span>
                    </div>

                    <div style="background:#FFFFFF; border:2px dashed var(--icy-steel); border-radius:var(--radius-xs); padding:16px; text-align:center; cursor:pointer;" onclick="document.getElementById('bulk-pdf-input').click()">
                        <input type="file" id="bulk-pdf-input" accept=".pdf,application/pdf" multiple style="display:none;" onchange="window.StarAppBridge.handleBulkPdfSelect(event)">
                        <div style="color:var(--deep-frozen-midnight); font-weight:800; font-size:0.8125rem; display:flex; align-items:center; justify-content:center; gap:8px;">
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
                            Click to Select PDF Files (Multiple Files Supported)
                        </div>
                        <div style="font-size:0.71875rem; color:var(--frost-navy-50); margin-top:4px;">Upload course manuals, technical whitepapers, or syllabus handbooks</div>
                    </div>

                    <div id="bulk-pdf-list" style="margin-top:10px; display:flex; flex-direction:column; gap:6px;"></div>
                </div>

                <!-- 2. YouTube Video Links (Multiples Supported) -->
                <div style="margin-bottom:16px; padding:14px; background:rgba(234,244,255,0.6); border-radius:var(--radius-sm); border:1.5px solid var(--icy-steel-50);">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
                        <div style="font-size:0.78125rem; font-weight:800; color:var(--deep-frozen-midnight); text-transform:uppercase; letter-spacing:0.5px; display:flex; align-items:center; gap:6px;">
                            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polygon points="23 7 16 12 23 17 23 7"/><rect x="1" y="5" width="15" height="14" rx="2" ry="2"/></svg>
                            YouTube Video Lectures (Multiple Links Supported)
                        </div>
                        <button type="button" class="btn-secondary btn-sm" style="font-weight:700; font-size:0.71875rem; padding:4px 10px; display:inline-flex; align-items:center; gap:4px;" onclick="window.StarAppBridge.addYouTubeRow()">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>
                            + Add Another YouTube Link
                        </button>
                    </div>

                    <div id="youtube-rows-container">
                        <div class="youtube-input-row" style="display:grid; grid-template-columns:1fr 1.5fr auto; gap:8px; align-items:center; margin-bottom:8px;">
                            <input type="text" class="yt-title-input form-control" placeholder="Video Title (e.g. Masterclass Lecture 1)">
                            <input type="url" class="yt-url-input form-control" placeholder="https://www.youtube.com/watch?v=... or https://youtu.be/...">
                            <button type="button" class="btn-secondary btn-sm" onclick="window.StarAppBridge.clearOrRemoveYouTubeRow(this)" style="color:#d9534f; padding:4px 8px; font-weight:800;" title="Clear row">&times;</button>
                        </div>
                    </div>
                </div>

                <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:18px; padding-top:12px; border-top:1px solid var(--icy-steel-30);">
                    <button type="button" class="btn-secondary" onclick="window.StarAppBridge.dispatchAction('close_modal', '{{}}')">Cancel</button>
                    <button type="submit" class="btn-metal" style="font-weight:800;">Upload &amp; Publish All Materials &rarr;</button>
                </div>
            </form>
            """

        elif self.active_modal == "edit_material":
            mat_id = self.modal_payload.get("material_id") if self.modal_payload else ""
            mat = store.get_material(mat_id)
            if not mat:
                title = "Material Not Found"
                body = "<p style='padding:20px; text-align:center;'>Material not found.</p>"
            else:
                title = f"Edit Learning Material &mdash; {escape(mat.title)}"
                badge_opts = []
                for b in store.get_all_badges():
                    sel = " selected" if b.id == mat.badge_id else ""
                    badge_opts.append(f'<option value="{b.id}"{sel}>{escape(b.code)}: {escape(b.title)}</option>')

                body = f"""
                <form onsubmit="event.preventDefault(); window.StarAppBridge.submitEditMaterial('{escape(mat.id)}');">
                    <div class="form-group" style="margin-bottom:12px;">
                        <label class="form-label" style="font-size:0.75rem; font-weight:800; color:var(--frost-navy); margin-bottom:4px; display:block;">Target Milestone Badge *</label>
                        <select id="edit-mat-badge" class="form-select" style="font-size:0.78125rem; font-weight:700;">
                            {"".join(badge_opts)}
                        </select>
                    </div>

                    <div style="display:grid; grid-template-columns:2fr 1fr; gap:12px; margin-bottom:12px;">
                        <div class="form-group" style="margin:0;">
                            <label class="form-label" style="font-size:0.75rem; font-weight:800; color:var(--frost-navy); margin-bottom:4px; display:block;">Resource Title *</label>
                            <input type="text" id="edit-mat-title" class="form-control" value="{escape(mat.title)}" required>
                        </div>
                        <div class="form-group" style="margin:0;">
                            <label class="form-label" style="font-size:0.75rem; font-weight:800; color:var(--frost-navy); margin-bottom:4px; display:block;">Topic Category *</label>
                            <input type="text" id="edit-mat-topic" class="form-control" value="{escape(mat.topic)}" required>
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns:1fr 2fr; gap:12px; margin-bottom:12px;">
                        <div class="form-group" style="margin:0;">
                            <label class="form-label" style="font-size:0.75rem; font-weight:800; color:var(--frost-navy); margin-bottom:4px; display:block;">Format / Type</label>
                            <select id="edit-mat-type" class="form-select">
                                <option value="youtube"{" selected" if mat.material_type == "youtube" else ""}>Embedded YouTube Video</option>
                                <option value="pdf"{" selected" if mat.material_type == "pdf" else ""}>PDF Handbook Document</option>
                            </select>
                        </div>
                        <div class="form-group" style="margin:0;">
                            <label class="form-label" style="font-size:0.75rem; font-weight:800; color:var(--frost-navy); margin-bottom:4px; display:block;">Resource URL or Embed Link</label>
                            <input type="text" id="edit-mat-url" class="form-control" value="{escape(mat.url_or_data)}" required>
                        </div>
                    </div>

                    <div class="form-group" style="margin-bottom:14px;">
                        <label class="form-label" style="font-size:0.75rem; font-weight:800; color:var(--frost-navy); margin-bottom:4px; display:block;">Description & Overview</label>
                        <textarea id="edit-mat-desc" class="form-textarea" rows="3">{escape(mat.description)}</textarea>
                    </div>

                    <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:16px; padding-top:12px; border-top:1px solid var(--icy-steel-30);">
                        <button type="button" class="btn-secondary" onclick="window.StarAppBridge.dispatchAction('close_modal', '{{}}')">Cancel</button>
                        <button type="submit" class="btn-metal" style="font-weight:800;">Save Changes &rarr;</button>
                    </div>
                </form>
                """

        elif self.active_modal == "badge_creation_preview":
            title = "Badge Creation Preview & Verification"
            rev = store.get_user_by_id(self.modal_payload.get("reviewer_id", ""))
            body = render_badge_creation_preview_modal(self.modal_payload, rev)

        elif self.active_modal == "badge_inspect":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = f"Badge Inspection — {badge.code if badge else ''}"
            rev = store.get_user_by_id(getattr(badge, "assigned_reviewer_id", "")) if badge else None
            creator = store.get_user_by_id(getattr(badge, "creator_id", "")) if badge else None
            body = render_badge_review_inspect_modal(badge, rev, creator) if badge else "<p style='padding:20px; text-align:center;'>Badge not found.</p>"

        elif self.active_modal == "badge_reviewer_edit":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = f"Edit Badge Proposal — {badge.code if badge else ''}"
            custom_caps = store.get_custom_capabilities()
            custom_skills = store.get_custom_skills()
            elig_revs = store.get_eligible_badge_reviewers(getattr(badge, "target_band", "B1")) if badge else []
            body = render_badge_reviewer_edit_modal(badge, custom_caps, custom_skills, elig_revs) if badge else "<p style='padding:20px; text-align:center;'>Badge not found.</p>"

        elif self.active_modal == "badge_reviewer_manage":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = f"Manage Reviewer — {badge.code if badge else ''}"
            elig_revs = store.get_eligible_badge_reviewers(getattr(badge, "target_band", "B1")) if badge else []
            cur_rev = store.get_user_by_id(getattr(badge, "assigned_reviewer_id", "") or "") if badge else None
            body = render_badge_reviewer_manage_modal(badge, elig_revs, cur_rev) if badge else "<p style='padding:20px; text-align:center;'>Badge not found.</p>"

        elif self.active_modal == "badge_activity_log":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = f"Badge Activity Log — {badge.code if badge else ''}"
            events = store.get_badge_review_history(badge_id=b_id) if badge else []
            cur_rev = store.get_user_by_id(getattr(badge, "assigned_reviewer_id", "") or "") if badge else None
            body = render_badge_activity_log_modal(badge, events, cur_rev) if badge else "<p style='padding:20px; text-align:center;'>Badge not found.</p>"

        elif self.active_modal == "badge_approval_confirm":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = "Confirm Institutional Authorization"
            body = render_badge_approval_confirm_modal(badge, self.current_user) if badge else "<p style='padding:20px; text-align:center;'>Badge not found.</p>"

        elif self.active_modal in ("cosmonaut_reviewer_view", "cosmonaut_timeline_view"):
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            is_rev = self.active_modal == "cosmonaut_reviewer_view"
            title = "Your Reviewer" if is_rev else "Your Timeline"
            if not badge:
                body = "<p style='padding:20px; text-align:center;'>Badge not found.</p>"
            elif is_rev:
                body = render_cosmonaut_reviewer_modal(badge, self.current_user, store)
            else:
                body = render_cosmonaut_timeline_modal(badge, self.current_user, store)

        elif self.active_modal == "cosmonaut_extension_view":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = "Deadline Extension"
            body = render_cosmonaut_extension_modal(badge, self.current_user, store)

        elif self.active_modal == "cosmonaut_marksheet_view":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = f"Marksheet - {badge.title}" if badge else "Marksheet"
            body = render_cosmonaut_marksheet_modal(badge, store.get_assessments_for_cosmonaut(self.current_user.id, b_id), self.modal_payload.get("asm_id", ""))

        elif self.active_modal == "decision_revoke_confirm":
            sid = self.modal_payload.get("submission_id", "")
            sub_o = store.get_submission(sid)
            g_o = store.get_guardian_assessment_for_submission(sid) if sub_o else None
            title = "Revoke Decision"
            body = (render_decision_revoke_confirm_modal(sub_o, store.get_badge(sub_o.badge_id), store.get_user_by_id(sub_o.cosmonaut_id), g_o)
                    if (sub_o and g_o) else "<p style='padding:20px; text-align:center;'>There is no final decision to revoke.</p>")

        elif self.active_modal in ("badge_publish_confirm", "badge_revoke_confirm"):
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            is_pub = self.active_modal == "badge_publish_confirm"
            title = "Confirm Publication" if is_pub else "Confirm Revocation"
            if not badge:
                body = "<p style='padding:20px; text-align:center;'>Badge not found.</p>"
            elif is_pub:
                body = render_badge_publish_confirm_modal(badge, self.current_user, store)
            else:
                body = render_badge_revoke_confirm_modal(badge, self.current_user)

        elif self.active_modal == "badge_reviewer_return":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = "Return Badge Proposal for Revisions"
            body = render_badge_return_confirm_modal(badge, self.current_user) if badge else "<p style='padding:20px; text-align:center;'>Badge not found.</p>"

        elif self.active_modal == "cosmonaut_badge_preview":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = f"Badge Curriculum & Practice — {badge.code if badge else ''}"
            body = render_cosmonaut_badge_preview_modal(badge, self.current_user) if badge else "<p style='padding:20px; text-align:center;'>Badge not found.</p>"

        elif self.active_modal == "reviewer_timeline_modal":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = f"Milestone Timeline Schedule — {badge.code if badge else ''}"
            body = render_reviewer_badge_timeline_modal(badge, self.current_user, store) if badge else "<p style='padding:20px; text-align:center;'>Badge not found.</p>"

        elif self.active_modal in ("badge_timeline_mapping", "badge_mapping_view", "badge_timeline_view"):
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            section, label = {
                "badge_mapping_view": ("mapping", "Mapping"),
                "badge_timeline_view": ("timeline", "Timeline"),
            }.get(self.active_modal, ("both", "Timeline & Mapping"))
            title = f"{label} — {badge.code if badge else ''}"
            body = render_badge_timeline_mapping_modal(badge, store, section) if badge else "<p style='padding:20px; text-align:center;'>Badge not found.</p>"

        elif self.active_modal == "reviewer_project_creator":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = f"Create Project — {badge.code if badge else ''}"
            body = render_reviewer_project_creator_modal(badge, self.current_user, store) if badge else "<p style='padding:20px; text-align:center;'>Badge not found.</p>"

        elif self.active_modal == "submission_portal_modal":
            b_id = self.modal_payload.get("badge_id", "")
            badge = store.get_badge(b_id)
            title = f"Submit Project Deliverables — {badge.code if badge else ''}"
            if badge and self.current_user:
                existing_subs = store.get_submissions_for_cosmonaut(self.current_user.id, b_id)
                latest_sub = existing_subs[-1] if existing_subs else None
                body = render_cosmonaut_submission_modal(badge, self.current_user, store, existing_sub=latest_sub, error=self.modal_payload.get("error", ""))
            else:
                body = "<div style='padding:24px; text-align:center; color:var(--frost-navy-50);'>Milestone badge not found.</div>"

        elif self.active_modal == "contribution_option_modal":
            _opt = store.get_contribution_option(self.modal_payload.get("id", "")) if self.modal_payload.get("id") else None
            title = "Edit Contribution" if _opt else "Add Contribution"
            body = render_contribution_option_modal(_opt, sorted({o["criteria"] for o in store.get_contribution_catalog(include_inactive=True)}))

        elif self.active_modal == "goal_add":
            title = "Add Learning Goal"
            _gm = store.get_user_by_id(store.resolve_goal_manager(self.current_user.id)) if self.current_user else None
            body = render_goal_add_modal(_gm.name if _gm else "your reporting manager")

        elif self.active_modal == "contribution_picker":
            title = "Add Contribution Goals"
            _mine = {}
            for _g in store.get_goals(self.current_user.id):
                if _g.get("catalog_id"):
                    _mine[_g["catalog_id"]] = _mine.get(_g["catalog_id"], 0) + 1
            _mgr = store.get_user_by_id(store.resolve_goal_manager(self.current_user.id))
            body = render_contribution_picker_modal(store.get_contribution_catalog(), _mine, _mgr.name if _mgr else "your reporting manager")

        elif self.active_modal == "bu_calc":
            title = "Calculate Revenue Index"
            _bcyc = store.get_cycle(store.get_active_cycle_id())
            if self._is_bu_head_user() and _bcyc is not None:
                body = render_bu_calc_modal(earning_index.bu_people(store.db.conn, self.current_user.id), (self.modal_payload or {}).get("cosmonaut_id", ""), _bcyc,
                                            store.db.conn, self._today_ist_iso(), int((self.modal_payload or {}).get("month", 0) or 0))
            else:
                body = "<p style='padding:20px; text-align:center;'>Not available.</p>"

        elif self.active_modal == "pi_chart":
            _owner = (self.modal_payload or {}).get("cosmonaut_id", "")
            _me = self.current_user
            _pu = store.get_user_by_id(_owner) if _owner else None
            _pc = store.get_cycle((self.modal_payload or {}).get("cycle_id", "")) or store.get_cycle(store.get_active_cycle_id())
            if _me and _pu and _pc and (_owner == _me.id or earning_actions.manages(_me, _owner)):
                title = "Time Utilization Index: time by work type" + ("" if _owner == _me.id else f" · {_pu.name}")
                body = render_pi_chart_modal(store.db.conn, _pu, _pc, self._today_ist_iso())
            else:
                title = "Pie chart"
                body = "<p style='padding:20px; text-align:center;'>Not available.</p>"

        elif self.active_modal == "pi_ratings":
            _owner = (self.modal_payload or {}).get("cosmonaut_id", "")
            _me = self.current_user
            _pu = store.get_user_by_id(_owner) if _owner else None
            _pc = store.get_cycle((self.modal_payload or {}).get("cycle_id", "")) or store.get_cycle(store.get_active_cycle_id())
            if _me and _pu and _pc and (_owner == _me.id or earning_actions.manages(_me, _owner)):
                title = "Time Utilization Index: monthly ratings" + ("" if _owner == _me.id else f" · {_pu.name}")
                body = render_pi_ratings_modal(store.db.conn, _pu, _pc, "self" if _owner == _me.id else "manager",
                                               _pc.id == store.get_active_cycle_id() and getattr(_pc, "status", "") in ("active", "evaluating"))
            else:
                title = "Ratings"
                body = "<p style='padding:20px; text-align:center;'>Not available.</p>"

        elif self.active_modal == "qi_form":
            _fp = self.modal_payload or {}
            _fc = store.get_cycle(_fp.get("cycle_id") or store.get_active_cycle_id())
            _owner = store.get_user_by_id(_fp.get("cosmonaut_id", ""))
            title, body = "Quality Index", "<p style='padding:20px; text-align:center;'>Not available.</p>"
            if _fc and _owner and self.current_user and (_owner.id == self.current_user.id or earning_actions.manages(self.current_user, _owner.id)):
                try:
                    title, body = render_qi_form(store.db.conn, _fc, _fp, {_owner.id: _owner.name})
                except ValueError:
                    pass                                              # the task was deleted while the popup was open

        elif self.active_modal == "qi_proof":
            title = "Submitted File"
            _q = earning_index.qi_file(store.db.conn, (self.modal_payload or {}).get("sid", ""))
            _me_id = self.current_user.id if self.current_user else ""
            if not _q or not (_q["owner"] == _me_id or earning_actions.manages(self.current_user, _q["owner"]) or self._is_guardian_user()):
                body = "<p style='padding:20px; text-align:center;'>File not found.</p>"
            else:
                body = render_goal_proof_modal({"id": _q["id"], "title": "Quality Index submission", "cosmonaut_id": _q["owner"], "completion_note": _q["note"]}, _q["name"], _q["payload"])

        elif self.active_modal in ("goal_complete", "goal_resubmit", "goal_review", "goal_proof", "goal_verify"):
            goal = store.get_goal(self.modal_payload.get("goal_id", ""))
            me_id = self.current_user.id if self.current_user else ""
            allowed = bool(goal) and (goal["cosmonaut_id"] == me_id or goal["manager_id"] == me_id)
            title = {"goal_complete": "Complete Goal", "goal_resubmit": "Edit Goal", "goal_review": "Reject Goal" if self.modal_payload.get("mode") == "reject" else "Return Goal",
                     "goal_proof": "Submitted File", "goal_verify": "Verify Submission"}[self.active_modal]
            if not allowed:
                body = "<p style='padding:20px; text-align:center;'>Goal not found.</p>"
            elif self.active_modal == "goal_complete":
                body = render_cosmonaut_goal_complete_modal(goal)
            elif self.active_modal == "goal_resubmit":
                body = render_goal_resubmit_modal(goal)
            elif self.active_modal == "goal_review":
                body = render_goal_review_modal(goal, self.modal_payload.get("mode", "reject"))
            else:
                _pn, _pd = store.get_goal_proof(goal["id"])
                body = render_goal_proof_modal(goal, _pn, _pd, verify=(self.active_modal == "goal_verify" and goal["manager_id"] == me_id and goal["status"] == "in_review"))

        elif self.active_modal == "create_cycle_modal":
            title = "New performance cycle"
            body = render_create_cycle_modal(store.get_all_cycles(), year=(self.modal_payload or {}).get("year", "") if isinstance(self.modal_payload, dict) else "")

        elif self.active_modal == "cycle_members" and self._is_guardian_user():
            _mc = store.get_cycle(str(self.modal_payload.get("cycle_id", "")))
            if _mc and _mc.status != "closed":
                title = f"Cycle members \u00b7 {_mc.name}"
                body = render_members_modal(_mc, [p for p in company.employees(store) if p["active"]], members.default_excluded(store, _mc), company.BANDS)
        elif self.active_modal in EMPLOYEE_MODALS and self._is_guardian_user():
            title, body = self.render_employee_modal(self._get_effective_cycle_id())

        elif self.active_modal == "cycle_metrics_modal":
            title = "Metrics"
            _editing = bool((self.modal_payload or {}).get("editing"))
            _cid = self._get_effective_cycle_id()
            _cyc = store.get_cycle(_cid)
            _ended = getattr(_cyc, "status", "") == "closed"
            _read = "" if _editing else _cid                  # the editor shows the values in force, the table the cycle's own
            body = render_cycle_metrics_modal(store.get_kra_weightages(_read), store.get_extra_points(_read), ended=_ended, editing=_editing)

        elif self.active_modal == "cycle_start_confirm":
            title = "Start Cycle"
            _tgt = store.get_cycle(self.modal_payload.get("cycle_id", ""))
            _today = self._today_ist_iso()
            _run = cycles_still_running(store, _tgt.id, _today) if _tgt else []
            body = render_cycle_start_confirm_modal(_tgt, _run, _today) if _tgt and _run else empty_state('rocket', "Nothing to confirm")

        elif self.active_modal == "cycle_rating":
            _rcyc = self._rating_cycle()
            _rsub = store.get_user_by_id(self.modal_payload.get("user_id", ""))
            _rctx = rating_context(store, _rcyc, self.current_user.id if self.current_user else "", _rsub.id if _rsub else "", self._today_ist_iso())
            if _rcyc and _rsub and _rctx["role"]:
                title = "Rate this cycle" if _rctx["role"] == "self" else f"Rate {_rsub.name}"
                _sum = ""
                try:
                    _rows = compute_cycle_candidate_performance(_rcyc.id, store, users_override=[_rsub])
                    if _rows:
                        _sum = render_rating_summary(compute_star_metrics(_rcyc.id, _rows, store).get(_rsub.id) or {}, int(_rows[0].get("badges_earned", 0) or 0))
                except Exception as exc:
                    print(f"[Controller] rating summary failed: {exc!r}")
                body = render_rating_modal(_rctx, _rsub, _rcyc, _sum)
            else:
                body = empty_state('star', "Nothing to rate")

        elif self.active_modal == "promote_confirm":
            title = "Promote"
            _pu = store.get_user_by_id(self.modal_payload.get("user_id", ""))
            if _pu and can_be_promoted(store, _pu)[0]:
                _run = [c for c in store.get_all_cycles() if getattr(c, "status", "") in ("active", "evaluating")]
                body = render_promote_confirm_modal(_pu, band_progress_for(store, _pu), _run[0].name if _run else "")
            else:
                body = "<p style='padding:20px;'>This person cannot be promoted now.</p>"

        elif self.active_modal == "edit_cycle_modal":
            title = "Edit Cycle"
            _ucyc = store.get_cycle(self.modal_payload.get("cycle_id", ""))
            body = render_edit_cycle_modal(_ucyc) if _ucyc and getattr(_ucyc, "status", "") != "closed" else "<p style='padding:20px;'>This cycle cannot be edited.</p>"

        elif self.active_modal == "cycle_end_confirm":
            title = "End Cycle"
            _ecyc = store.get_cycle(self.modal_payload.get("cycle_id", ""))
            if _ecyc and getattr(_ecyc, "status", "") in ("active", "evaluating"):
                _erows = compute_cycle_candidate_performance(_ecyc.id, store)
                body = render_cycle_end_confirm_modal(_ecyc, len(_erows), sum(int(r.get("badges_earned", 0) or 0) for r in _erows), self._today_ist_iso())
            else:
                body = empty_state('calendar', "Nothing to end")

        elif self.active_modal == "cycle_candidate_detail_modal":
            c_id = self.modal_payload.get("cycle_id") or self._get_effective_cycle_id()
            u_id = self.modal_payload.get("user_id", "")
            cyc = store.get_cycle(c_id)
            u_obj = store.get_user_by_id(u_id)
            if cyc and u_obj:
                rows = compute_cycle_candidate_performance(c_id, store, users_override=[u_obj])
                title = ""
                if rows:
                    _st = compute_star_metrics(c_id, rows, store).get(u_id)
                    _ev = describe_star_events(store, store.get_star_events(u_id, c_id, 60))
                    _rt = {r["rater_role"]: r for r in store.get_cycle_ratings(cyc.id, u_id)}
                    # the Guardian sees every rating the moment it is given; anyone else only once the window has ended / the cycle is closed
                    _seen = self._is_guardian_user() or cyc.status == "closed" or (getattr(cyc, "rating_end", "") and self._today_ist_iso() > cyc.rating_end)
                    if getattr(cyc, "rating_start", ""):
                        _mgr_user = store.get_user_by_id(manager_of(store, u_id))
                        _extra = render_candidate_ratings(_rt, u_obj.name, getattr(_mgr_user, "name", ""), seen=bool(_seen))
                    else:
                        _extra = ""
                    body = render_cycle_candidate_detail_modal(rows[0], cyc, is_closed=(cyc.status == "closed"), stars=_st, events=_ev, extra_html=_extra)
                else:
                    body = empty_state('folder', "No data")
            else:
                title = "Cycle Candidate Details"
                body = "<p style='padding:20px; text-align:center;'>Candidate or cycle not found.</p>"

        elif self.active_modal == "mapping_calendar_modal":
            title = "Review Schedule Calendar"
            body = render_mapping_calendar_modal(
                review_dates=getattr(self, "mapping_review_dates", None),
                review_anchor=getattr(self, "mapping_review_anchor", "2026-11-18"),
                review_direction=getattr(self, "mapping_review_direction", "after"),
                review_days_count=getattr(self, "mapping_review_days_count", 3),
                review_mode=getattr(self, "mapping_review_mode", "gap"),
                range_start=getattr(self, "mapping_range_start", ""),
                calendar_year=getattr(self, "mapping_calendar_year", 2026),
                calendar_month=getattr(self, "mapping_calendar_month", 11),
            )

        modal_dialog_class = "liquid-glass-modal modal-dialog"
        if self.active_modal in ["material_preview", "badge_creation_preview", "badge_reviewer_edit", "badge_inspect", "cosmonaut_badge_preview", "reviewer_timeline_modal", "badge_timeline_mapping", "badge_mapping_view", "badge_timeline_view", "cosmonaut_reviewer_view", "cosmonaut_timeline_view", "cosmonaut_marksheet_view", "reviewer_project_creator", "cycle_candidate_detail_modal", "create_badge", "edit_badge"]:
            modal_dialog_class += " modal-xl modal-lg"
        elif self.active_modal in ["marksheet_modal", "decision_revoke_confirm", "add_material", "edit_material", "badge_approval_confirm", "badge_publish_confirm", "badge_revoke_confirm", "badge_activity_log", "badge_reviewer_manage", "badge_reviewer_return"]:
            modal_dialog_class += " modal-lg"
        elif self.active_modal in ("submission_portal_modal", "cosmonaut_extension_view", "goal_add", "goal_complete", "goal_resubmit", "goal_review", "contribution_option_modal", "create_cycle_modal", "edit_cycle_modal", "cycle_start_confirm", "cycle_end_confirm", "cycle_rating", "promote_confirm"):
            modal_dialog_class += " modal-form"
        elif self.active_modal in ("goal_proof", "goal_verify", "contribution_picker", "cycle_metrics_modal", "employee_password", "employee_add", "employee_edit", "pi_chart", "pi_ratings"):
            modal_dialog_class += " modal-lg"
        elif self.active_modal == "cycle_members":
            modal_dialog_class += " modal-members"
        elif self.active_modal == "mapping_calendar_modal":
            modal_dialog_class += " modal-cal"

        return f"""
        <div class="modal-backdrop" onclick="if(event.target===this) window.StarAppBridge.dispatchAction('close_modal', '{{}}')">
            <div class="{modal_dialog_class}">
                <div class="modal-header">
                    <h3 class="modal-title">{escape(title)}</h3>
                    <button type="button" class="modal-close-btn" onclick="window.StarAppBridge.dispatchAction('close_modal', '{{}}')">&times;</button>
                </div>
                <div class="modal-body">
                    {body}
                </div>
            </div>
        </div>
        """

    # ==========================================================================
    # LOGIN VIEW
    # ==========================================================================

    def render_login_view(self) -> str:
        quick_accounts = store.get_quick_login_accounts() if _demo_mode_enabled() else []
        quick_pills = []
        for acc in quick_accounts:
            acc_id = escape(acc["id"])
            acc_name = escape(acc["name"])
            role_tag = escape(acc["role_tag"])
            ceo_cls = " is-ceo" if acc.get("is_guardian") else ""
            quick_pills.append(
                f'<button type="button" class="lg-quick-pill{ceo_cls}" onclick="window.StarAppBridge.dispatchAction(\'select_demo_account\', \'{acc_id}\')">'
                f'<span>{acc_name}</span>'
                f'<span class="lg-quick-pill-band">{role_tag}</span>'
                f'</button>'
            )

        quick_pills_html = "".join(quick_pills)
        mail_icon = get_icon("mail", 16)
        lock_icon = get_icon("lock", 16)
        eye_icon = get_icon("eye", 16)
        arrow_icon = get_icon("arrow_right", 16)
        alert_icon = get_icon("alert_triangle", 16)
        flash_icon = get_icon("flash", 15, "margin-right:6px;")

        error_banner = ""
        if self.login_error:
            error_banner = f"""
            <div class="lg-login-error" id="login-error-banner" role="alert">
                {alert_icon}
                <span>{escape(self.login_error)}</span>
            </div>
            """

        email_val = escape(self.login_email_draft or "")

        return f"""
        <div class="lg-login-shell">
            <div class="lg-login-wrap">
                <div class="lg-login-brand">
                    <div class="brand-badge" style="width:52px; height:52px; margin:0 auto 12px;">
                        <svg viewBox="0 0 24 24" style="width:28px; height:28px; fill:var(--snow-white);"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>
                    </div>
                    <h1 style="font-size:2.9rem; font-weight:900; color:var(--frost-navy); letter-spacing:0.2px; margin:0; line-height:1.1;">StarApp 2.0</h1>
                </div>

                <div class="lg-login-card">
                    <div style="margin-bottom:20px;">
                        <h2 style="font-size:1.35rem; font-weight:800; color:var(--frost-navy); margin:0;">Sign In</h2>
                        <p style="font-size:0.84375rem; font-weight:600; color:var(--frost-navy); opacity:0.78; margin:4px 0 0 0;">Enter your StarApp email and password.</p>
                    </div>

                    {error_banner}

                    <form id="starapp-login-form" novalidate onsubmit="(function(e){{if(e)e.preventDefault();var em=document.getElementById('login-email');var pw=document.getElementById('login-password');window.StarAppBridge.dispatchAction('login',JSON.stringify({{email:em?em.value:'',password:pw?pw.value:'',require_password:true}}));return false;}})(event)">
                        <div class="lg-login-field">
                            <label class="lg-login-label" for="login-email">Email Address</label>
                            <div class="lg-login-input-wrap">
                                <span class="lg-login-input-icon">{mail_icon}</span>
                                <input id="login-email" name="email" type="email" autocomplete="email" class="lg-login-input" placeholder="name@starapp.io" value="{email_val}" required />
                            </div>
                        </div>

                        <div class="lg-login-field">
                            <label class="lg-login-label" for="login-password">Password</label>
                            <div class="lg-login-input-wrap">
                                <span class="lg-login-input-icon">{lock_icon}</span>
                                <input id="login-password" name="password" type="password" autocomplete="current-password" class="lg-login-input" placeholder="Enter your password" minlength="6" required />
                                <button type="button" class="lg-login-pwd-toggle" aria-label="Toggle password visibility" onclick="(function(){{var i=document.getElementById('login-password');if(i){{i.type=i.type==='password'?'text':'password';}}}})()">
                                    {eye_icon}
                                </button>
                            </div>
                        </div>

                        <button type="submit" id="login-submit-btn" class="btn-metal lg-login-submit">
                            <span>Sign In</span>
                            {arrow_icon}
                        </button>
                    </form>
                </div>

                <div class="lg-quick-login-box">
                    <div class="lg-quick-login-header">
                        <span style="display:inline-flex; align-items:center; font-size:0.84375rem; font-weight:800; color:var(--frost-navy);">
                            {flash_icon} Quick Login
                        </span>
                        <span style="font-size:0.75rem; font-weight:700; color:var(--frost-navy); opacity:0.75;">
                            6 Bands + CEO Guardian
                        </span>
                    </div>
                    <div class="lg-quick-pills-grid">
                        {quick_pills_html}
                    </div>
                </div>
            </div>
        </div>
        """

    # ==========================================================================
    # MAIN APPLICATION RENDERER
    # ==========================================================================

    def _dispatch_browser_render(self, regions_payload: Dict[str, Any], full_html: str):
        """Dispatches 3-region incremental update to JS bridge when running in Pyodide browser or backend API."""
        self.last_rendered_regions = regions_payload
        self.last_rendered_html = full_html
        if not (IS_BROWSER and hasattr(js, "document")):
            return
        if hasattr(js, "window") and hasattr(js.window, "StarAppBridge"):
            bridge = js.window.StarAppBridge
            if hasattr(bridge, "updateRegions"):
                try:
                    bridge.updateRegions(json.dumps(regions_payload))
                    return
                except Exception as exc:
                    print(f"[Controller] updateRegions fallback due to error: {exc}")
            if hasattr(bridge, "updateAppRoot"):
                try:
                    bridge.updateAppRoot(full_html)
                    return
                except Exception:
                    pass
        root = js.document.getElementById("app-root")
        if root:
            root.innerHTML = full_html

    @batched_reads()
    def render(self) -> str:
        """Constructs the complete application view HTML and dispatches incremental region updates."""
        self.render_generation += 1
        render_source = getattr(self, "_last_render_source", "direct")
        self._last_render_source = "direct"

        if not self.current_user or self.current_view == "login":
            html_output = self.render_login_view()
            self._dispatch_browser_render(
                {
                    "mode": "login",
                    "generation": self.render_generation,
                    "isCrossTabReload": render_source == "cross_tab_reload",
                    "portalKey": "login",
                    "routeKey": "login",
                    "activeNavId": "",
                    "pageTitle": "StarApp — Sign In",
                    "sidebarBadges": {},
                    "sidebarHtml": "",
                    "pageContainerClass": "",
                    "toast": self._take_toast(False),
                    "mainContentHtml": html_output,
                    "activeModal": "",
                    "modalKey": "",
                    "modalTitle": "",
                    "modalHtml": "",
                },
                html_output,
            )
            return html_output

        # Defence in depth: whatever put the controller on a Guardian page (a stale session snapshot, a
        # crafted action, a role change), a non-guardian can never be RENDERED a g_* page.
        if self._is_bu_head_user():              # a BU Head lives in b_ri + the read-only Guardian pages g_cycles / g_earning / g_profile
            if self.current_view not in self._BU_VIEWS:
                self.current_view = "b_ri"
                self.active_modal = None
        elif (self.current_view.startswith("g_") or self.current_view == "b_ri") and not self._is_guardian_user():
            self.current_view = self.COSMONAUT_HOME_VIEW
            self.active_modal = None
        effective_cid = self._get_effective_cycle_id()
        page_token = bind_page_state(self.list_pages)
        try:
            with store.cycle_scope(effective_cid):
                return self._render_workspace_scoped(render_source, effective_cid)
        finally:
            reset_page_state(page_token)

    def _render_workspace_scoped(self, render_source: str, effective_cid: str) -> str:
        # old links / saved sessions still resolve: the cycle pages are gone (the Dashboard picks the cycle).
        if self.current_view == "c_assessments":
            self.current_view = "c_badge_reviews"
        if self.current_view in ("c_cycles", "c_choose_cycle"):
            self.current_view = "c_insights"
        # Defence in depth: reviewer pages exist only from Band 2 up (a stale session / crafted view id gets Badges).
        if (self.current_view in COSMONAUT_REVIEWER_VIEWS and not self._is_guardian_user()
                and not is_reviewer_band(getattr(self.current_user, "band", ""))):
            self.current_view = self.COSMONAUT_HOME_VIEW
            self.active_modal = None
        # The reviewer's badge-review page needs a real badge that was sent to this user (stale session / crafted id -> the queue).
        if self.current_view == "c_badge_review":
            _rb = store.get_badge(self.reviewer_review_badge_id) if self.reviewer_review_badge_id else None
            if not (_rb and self._can_open_badge_review(_rb)):
                self.current_view = "c_requests"
        if self.current_view != "c_badge_review":
            self.reviewer_review_editing = False
        # The project page needs a badge allotted to this cosmonaut whose project has been sent (else back to the badge / the badge list).
        if self.current_view == "c_project" and self._allocated_project_denied(self.cosmonaut_submission_badge_id):
            self.current_view = "c_badge_detail" if store.get_badge(self.cosmonaut_submission_badge_id) else self.COSMONAUT_HOME_VIEW
            self.active_modal = None
        # Common data calculations (scoped to effective_cid)
        badges = store.get_all_badges()
        cosmonauts = store.get_all_cosmonauts()
        all_subs = store.get_all_submissions()
        all_asms = store.get_all_assessments()
        badges_map = {b.id: b for b in badges}
        cosmo_map = {c.id: c for c in cosmonauts}

        # Unread notifications
        user_notifs = store.get_notifications(self.current_user.id)
        unread_notifs = len([n for n in user_notifs if not n.is_read])

        loc = (self.current_view, self.earning_index_tab, self.reportee_index_tab)
        if loc != self._criteria_loc:                      # the band-criteria panel closes whenever the page changes or an index is opened / closed
            self._criteria_loc = loc
            self.goals_criteria_open = False
            self.reportee_menu = False                     # so does the Direct Reports person menu: a page always opens with it shut
        sidebar_html = ""
        self._strip_points = ""       # set while the page renders an open Quality Index
        strip_mid_html = ""            # what a page shows at the right of its title line (dropdowns, cycle bar, Set Goals actions)
        main_content_html = ""
        page_title = "StarApp Workspace"
        sidebar_badges: Dict[str, int] = {}
        active_nav_id = self.current_view
        route_key = self.current_view

        user_roles = getattr(self.current_user, "roles", [self.current_user.role])
        is_guardian_view = self.current_view.startswith(("g_", "b_"))        # b_ = the BU Head pages, drawn in the Guardian shell
        selected_cycle_obj = store.get_cycle(effective_cid)

        if is_guardian_view:
            pending_reviews = len([s for s in all_subs if s.status == "pending"])
            pending_exts = len([e for e in store.get_all_extensions() if e.status == "pending"])
            pending_badge_approvals = len(store.get_pending_badge_approvals(
                reviewer_id=self.current_user.id if "badge_reviewer" in user_roles and "guardian" not in user_roles else None,
                target_band=self.create_badge_band
            ))
            sidebar_badges = {"g_reviews": pending_reviews, "g_extensions": pending_exts, "g_badge_approval": pending_badge_approvals}
            if self.current_view == "g_review_detail":
                active_nav_id = "g_reviews"
            elif self.current_view == "g_mapping_badge_detail":
                active_nav_id = "g_mapping"
            elif self.current_view == "g_learning":
                active_nav_id = "g_create_badge"
            else:
                active_nav_id = self.current_view
            sidebar_html = render_guardian_sidebar(
                self.current_view,
                self.current_user,
                pending_reviews,
                pending_exts,
                pending_badge_approvals,
                active_band=self.create_badge_band,
                selected_cycle=selected_cycle_obj,
                bu_mode=self._is_bu_head_user()
            )

            if self.current_view == "b_ri":
                page_title = "Revenue Index — StarApp"
                cyc_ = store.get_cycle(store.get_active_cycle_id())
                main_content_html = render_bu_ri_page(
                    self.current_user, earning_index.bu_people(store.db.conn, self.current_user.id), store.db.conn, cyc_, self._today_ist_iso(),
                    editable=bool(cyc_) and getattr(cyc_, "status", "") in ("active", "evaluating"))
            elif self.current_view in ("g_create_badge", "g_learning"):
                page_title = "Learning Bands & Badge Studio — StarApp" if self.current_view == "g_learning" else "Create Badge — StarApp"
                band_for_view = None if self.current_view == "g_learning" else self.create_badge_band
                custom_caps = store.get_custom_capabilities()
                custom_skills = store.get_custom_skills()
                elig_revs = store.get_eligible_badge_reviewers(band_for_view) if band_for_view else []
                saved_b = store.get_saved_badges(band_for_view)
                main_content_html = render_guardian_create_badge(
                    selected_band=band_for_view,
                    power=self.create_badge_power,
                    capability=self.create_badge_capability,
                    skill=self.create_badge_skill,
                    reviewer_id=self.create_badge_reviewer_id,
                    prompt_json=self.create_badge_prompt_json,
                    metadata=self.create_badge_metadata,
                    custom_capabilities=custom_caps,
                    custom_skills=custom_skills,
                    eligible_reviewers=elig_revs,
                    json_error=self.create_badge_json_error,
                    skill_search=self.create_badge_skill_search,
                    json_text=self.create_badge_json_text,
                    json_warnings=self.create_badge_json_warnings,
                    json_mismatch=self.create_badge_json_mismatch,
                    created_badge_data=self.created_badge_data,
                    is_editing_badge=self.is_editing_badge,
                    saved_badges=saved_b,
                    selected_cycle=selected_cycle_obj
                )

            elif self.current_view == "g_earning":
                page_title = "Earning — StarApp"
                _out = members.excluded_ids(store, getattr(selected_cycle_obj, "id", ""))
                main_content_html = render_guardian_earning_page([u for u in store.get_all_cosmonauts() if u.id not in _out], selected_cycle_obj, store.db.conn, self._today_ist_iso(),
                                                                  self.earn_band, self.earn_q, self.earn_limit)

            elif self.current_view == "g_contribution":
                page_title = "Contribution — StarApp"
                _out = members.excluded_ids(store, store.get_effective_read_cycle_id())
                _people = [r for r in store.get_contribution_overview() if r["id"] not in _out]
                strip_mid_html = render_contribution_tools(_people, self.contrib_band, self.contrib_q)
                main_content_html = render_guardian_contribution_page(
                    _people, self.contrib_band, self.contrib_q, self.contrib_limit,
                    targets={b: w["contribution"] for b, w in store.get_kra_weightages().items()})

            elif self.current_view == "g_employees":
                page_title = "Employees — StarApp"
                main_content_html, strip_mid_html = self.render_employees(effective_cid)

            elif self.current_view == "g_contribution_saved":
                page_title = "Saved Contributions — StarApp"
                main_content_html = render_guardian_saved_contributions(store.get_contribution_catalog(include_inactive=True))

            elif self.current_view == "g_badge_approval":
                page_title = "Reviewer Badge Approval — StarApp"
                all_badges = store.get_all_badges()
                # The queue is scoped to the band workspace the Guardian is in (sidebar band switcher); with no active
                # band it shows every band. There is deliberately no band dropdown on this page.
                band_filter = self.create_badge_band or "all"
                if band_filter and band_filter != "all":
                    all_badges = [b for b in all_badges if getattr(b, "target_band", "") == band_filter]
                main_content_html = render_guardian_badge_approval_queue(
                    badges=all_badges,
                    current_user=self.current_user,
                    status_filter=self.badge_approval_filter,
                    search_query=self.badge_approval_search,
                    selected_band=band_filter
                )

            elif self.current_view == "g_roadmap":
                page_title = "Curriculum Milestone Roadmap"
                actual_cosmo = store.get_user_by_id("cosmo_1")
                cosmo_asms = store.get_assessments_for_cosmonaut("cosmo_1")
                cosmo_subs = store.get_submissions_for_cosmonaut("cosmo_1")
                nodes = generate_roadmap_graph(badges, "cosmo_1", cosmo_asms, cosmo_subs)
                main_content_html = render_gamified_roadmap(actual_cosmo, nodes, is_guardian=True)

            elif self.current_view == "g_allotment":
                page_title = "Badge Allotment & Timeline Management"
                scoped_badges = badges
                scoped_cosmonauts = cosmonauts
                if self.create_badge_band:
                    b_filtered = [b for b in badges if getattr(b, "target_band", "") == self.create_badge_band]
                    if b_filtered:
                        scoped_badges = b_filtered
                    c_filtered = [c for c in cosmonauts if getattr(c, "band", "") == self.create_badge_band]
                    if c_filtered:
                        scoped_cosmonauts = c_filtered
                main_content_html = render_guardian_badge_allotment(scoped_badges, scoped_cosmonauts, getattr(self, 'guardian_allotment_filter', 'all'),
                    all_band_mappings=store.get_band_mappings(),
                    all_timelines=store.get_timelines_dict()
                )

            elif self.current_view == "g_mapping":
                page_title = "Cosmonaut & Reviewer Competency Mapping"
                active_mapping_band = self.create_badge_band if self.create_badge_band else self.mapping_selected_band
                # Synchronize mapping_selected_badge with active band within current cycle
                app_badges = [b for b in store.get_saved_badges(active_mapping_band) if b.get("workflow_status") in ("approved", "ready_for_review")]
                if not app_badges and store.db and store.db.conn:
                    try:
                        curr_cid = store.get_effective_read_cycle_id()
                        rows = store.db.conn.execute("SELECT * FROM badges WHERE target_band = ? AND cycle_id = ? AND workflow_status IN ('approved', 'ready_for_review')", (active_mapping_band, curr_cid)).fetchall()
                        app_badges = [dict(r) for r in rows]
                    except Exception:
                        pass
                badge_titles = [b.get("title") for b in app_badges] + [b.get("code") for b in app_badges] + [b.get("id") for b in app_badges]
                if app_badges and self.mapping_selected_badge and not getattr(self, "mapping_selected_badge_id", ""):
                    for ab in app_badges:
                        if self.mapping_selected_badge in (ab.get("title"), ab.get("name"), ab.get("code"), ab.get("id")):
                            self.mapping_selected_badge_id = ab.get("id", "")
                            break

                main_content_html = render_guardian_mapping(
                    selected_band=active_mapping_band,
                    selected_roles=self.mapping_selected_roles,
                    selected_badge=self.mapping_selected_badge,
                    selected_cosmonauts=self.mapping_selected_cosmonauts,
                    selected_reviewer_band=self.mapping_selected_reviewer_band,
                    selected_reviewer_bands=getattr(self, "mapping_selected_reviewer_bands", [self.mapping_selected_reviewer_band]),
                    selected_reviewers=self.mapping_selected_reviewers,
                    review_dates=getattr(self, "mapping_review_dates", ["2026-11-18", "2026-11-19", "2026-11-20"]),
                    review_anchor=getattr(self, "mapping_review_anchor", "2026-11-18"),
                    review_direction=getattr(self, "mapping_review_direction", "after"),
                    review_days_count=getattr(self, "mapping_review_days_count", 3),
                    review_mode=getattr(self, "mapping_review_mode", "gap"),
                    range_start=getattr(self, "mapping_range_start", ""),
                    calendar_year=getattr(self, "mapping_calendar_year", 2026),
                    calendar_month=getattr(self, "mapping_calendar_month", 11),
                    editing_mapping_id=getattr(self, "editing_mapping_id", None),
                    cosmo_search=getattr(self, "mapping_cosmo_search", ""),
                    reviewer_search=getattr(self, "mapping_reviewer_search", ""),
                    badge_search=getattr(self, "mapping_badge_search", ""),
                    all_mappings=store.get_band_mappings(),
                    all_requests=store.get_mapping_requests(),
                    staged_previews=getattr(self, "mapping_staged_previews", {}),
                    expanded_badge_key=getattr(self, "mapping_expanded_badge_key", ""),
                    show_final_stage=getattr(self, "mapping_show_final_stage", False),
                    store=store
                )

            elif self.current_view == "g_mapping_badge_detail":
                active_mapping_band = self.create_badge_band if self.create_badge_band else self.mapping_selected_band
                detail_key = getattr(self, "mapping_detail_badge_key", "") or getattr(self, "mapping_expanded_badge_key", "")
                route_key = f"g_mapping_badge_detail:{active_mapping_band}:{detail_key}"
                page_title = "Badge Mapping & Requests Detail — StarApp"
                main_content_html = render_guardian_mapping_badge_detail(
                    selected_band=active_mapping_band,
                    badge_key=detail_key,
                    review_dates=getattr(self, "mapping_review_dates", ["2026-11-18", "2026-11-19", "2026-11-20"]),
                    all_mappings=store.get_band_mappings(),
                    all_requests=store.get_mapping_requests(),
                    staged_previews=getattr(self, "mapping_staged_previews", {}),
                    store=store
                )

            elif self.current_view == "g_reviews":
                page_title = "Assessment Dashboard"
                asms_by_sub = {a.submission_id: a for a in all_asms}
                scoped_subs = all_subs
                scoped_badges = list(badges)
                if self.create_badge_band:
                    b_subs = [s for s in all_subs if (cosmo_map.get(s.cosmonaut_id) and cosmo_map[s.cosmonaut_id].band == self.create_badge_band) or (badges_map.get(s.badge_id) and getattr(badges_map[s.badge_id], "target_band", "") == self.create_badge_band)]
                    if b_subs:
                        scoped_subs = b_subs
                    sub_badge_ids = {s.badge_id for s in scoped_subs}
                    scoped_badges = [b for b in badges if getattr(b, "target_band", "") == self.create_badge_band or b.id in sub_badge_ids]
                main_content_html = render_guardian_review_queue(
                    scoped_subs,
                    asms_by_sub,
                    badges_map,
                    cosmo_map,
                    self.guardian_review_filter,
                    badges_list=scoped_badges,
                    power_filter=getattr(self, "assessment_power_filter", "all"),
                    capability_filter=getattr(self, "assessment_capability_filter", "all"),
                    selected_badge_id=getattr(self, "assessment_selected_badge_id", None),
                    selected_cosmonaut_id=getattr(self, "assessment_selected_cosmonaut_id", None),
                    all_band_mappings=store.get_band_mappings(),
                )

            elif self.current_view == "g_review_detail":
                page_title = "Project Deliverable Technical Inspection & Assessment"
                is_guardian = (getattr(self.current_user, "role", "") == "guardian" or "guardian" in getattr(self.current_user, "roles", []))
                if not is_guardian:
                    main_content_html = "<div class='liquid-glass-card' style='padding:40px; text-align:center;'><h3 style='color:#DC2626;'>Unauthorized Access</h3><p style='color:var(--frost-navy-50); margin-top:8px;'>Only Guardians can access the Guardian review detail portal.</p></div>"
                else:
                    sub = store.get_submission(self.selected_review_sub_id) if getattr(self, "selected_review_sub_id", None) else None
                    if sub:
                        route_key = f"g_review_detail:{sub.id}"
                        badge = badges_map.get(sub.badge_id)
                        cosmo = cosmo_map.get(sub.cosmonaut_id)
                        existing_asm = store.get_assessment_for_submission(sub.id)
                        prev_asms = store.get_assessments_for_cosmonaut(sub.cosmonaut_id, sub.badge_id)
                        main_content_html = render_guardian_review_detail(
                            sub, badge, cosmo, existing_asm, prev_asms, getattr(self, "selected_viewer_tab", "pdf")
                        )
                    else:
                        main_content_html = "<div class='liquid-glass-card' style='padding:40px; text-align:center;'>Submission not found. <button onclick=\"window.StarAppBridge.dispatchAction('nav_guardian', 'g_reviews')\" class='btn-secondary'>Back to Reviews</button></div>"

            elif self.current_view == "g_materials":
                page_title = "Learning Resources & Materials Manager"
                scoped_materials = store.get_materials()
                scoped_badges = badges
                if self.create_badge_band:
                    band_b_ids = {b.id for b in badges if getattr(b, "target_band", "") == self.create_badge_band}
                    if band_b_ids:
                        scoped_badges = [b for b in badges if b.id in band_b_ids]
                        m_filtered = [m for m in scoped_materials if getattr(m, "badge_id", "") in band_b_ids]
                        if m_filtered:
                            scoped_materials = m_filtered
                main_content_html = render_guardian_materials(
                    materials=scoped_materials,
                    badges=scoped_badges,
                    badges_map=badges_map,
                    selected_badge_filter=self.materials_badge_filter,
                    selected_type_filter=self.materials_type_filter
                )

            elif self.current_view == "g_extensions":
                page_title = "Milestone Deadline Extensions"
                scoped_exts = store.get_all_extensions()
                if self.create_badge_band:
                    ext_filtered = [e for e in scoped_exts if (cosmo_map.get(e.cosmonaut_id) and cosmo_map[e.cosmonaut_id].band == self.create_badge_band) or (badges_map.get(e.badge_id) and getattr(badges_map[e.badge_id], "target_band", "") == self.create_badge_band)]
                    if ext_filtered:
                        scoped_exts = ext_filtered
                main_content_html = render_guardian_extensions(scoped_exts, cosmo_map, badges_map)

            elif self.current_view == "g_announcements":
                page_title = "Academy Announcement Broadcaster"
                main_content_html = render_guardian_announcements(store.get_all_announcements(), cosmonauts)

            elif self.current_view == "g_activity":
                page_title = "Academy Activity & Audit Stream"
                main_content_html = render_guardian_activity_feed(store.get_activities(), cosmonauts)

            elif self.current_view == "g_profile":
                page_title = "My Profile — StarApp"
                _uid = self.current_user.id
                main_content_html = render_guardian_profile(self.current_user, {
                    "cohort_size": len(cosmonauts),
                    "badges_authored": len([b for b in badges if getattr(b, "creator_id", "") == _uid]),
                    "badges_total": len(badges),
                    "badges_published": len([b for b in badges if getattr(b, "is_published", False)]),
                    "pending_approvals": pending_badge_approvals,
                    "pending_reviews": pending_reviews,
                    "pending_extensions": pending_exts,
                    "cycle_name": getattr(selected_cycle_obj, "name", "") or "",
                    "cycle_status": (getattr(selected_cycle_obj, "status", "") or "").title(),
                })

            elif self.current_view == "g_cycles":
                page_title = "6-Month Performance Cycles & Appraisals"
                all_cycles = store.get_all_cycles()
                sel_cyc = store.get_cycle(effective_cid)
                cand_rows = compute_cycle_candidate_performance(effective_cid, store)
                main_content_html = render_guardian_cycles_view(
                    cycles=all_cycles,
                    selected_cycle=sel_cyc,
                    candidate_rows=cand_rows,
                    band_filter=getattr(self, "cycle_band_filter", "all"),
                    query=getattr(self, "cycle_q", ""),
                    star_metrics=compute_star_metrics(effective_cid, cand_rows, store),
                    progress=compute_band_progress(store, [u for u in (store.get_user_by_id(r["user_id"]) for r in cand_rows) if u]),
                    pending_moves=pending_moves_by_user(store),
                    show_promote=(effective_cid == self._latest_cycle_id()),
                    rating_info=({"self": store.rating_counts(effective_cid)["self"], "manager": store.rating_counts(effective_cid)["manager"], "people": len(cand_rows),
                                  "rateable": store.count_rateable_by_manager(effective_cid)} if getattr(sel_cyc, "rating_start", "") else None),
                    year_filter=getattr(self, "cycles_year", "")
                )

        else:  # Cosmonaut Portal
            unread_anns = len([a for a in store.get_announcements_for_cosmonaut(self.current_user.id) if self.current_user.id not in a.read_by_cosmonaut_ids])
            cosmo_reqs = store.get_badge_review_requests_for_user(self.current_user.id)
            pending_cosmo_reqs_cnt = len([r for r in cosmo_reqs if r.get("workflow_status") == "pending_review" or r.get("assignment_status") == "pending"])
            if self.current_view in ("c_badge_detail", "c_project"):
                active_nav_id = "c_submission"
            elif self.current_view == "c_assessment_detail":
                active_nav_id = "c_badge_reviews"
            elif self.current_view == "c_badge_review":
                _open_row = next((r for r in cosmo_reqs if r.get("id") == self.reviewer_review_badge_id), {})
                _still_open = _open_row.get("workflow_status") == "pending_review" or _open_row.get("assignment_status") == "pending"
                active_nav_id = "c_requests" if (_still_open or not _open_row) else "c_badge_review_history"
            else:
                active_nav_id = self.current_view
            sidebar_html = render_cosmonaut_sidebar(
                self.current_view,
                self.current_user,
                unread_anns,
                pending_cosmo_reqs_cnt,
                selected_cycle=selected_cycle_obj,
                active_nav=active_nav_id
            )

            assigned_badges = store.get_badges_for_cosmonaut(self.current_user.id)
            user_asms = store.get_assessments_for_cosmonaut(self.current_user.id)
            user_subs = store.get_submissions_for_cosmonaut(self.current_user.id)
            profile = store.get_cosmonaut_profile(self.current_user.id)
            summary = calculate_cosmonaut_score_summary(user_asms)
            leaderboard = calculate_batch_leaderboard(cosmonauts, all_asms)

            if self.current_view == "c_dashboard":
                page_title = f"Cosmonaut Dossier — {self.current_user.name}"
                recent_anns = store.get_announcements_for_cosmonaut(self.current_user.id)[:3]
                u_exts = store.get_extensions_for_cosmonaut(self.current_user.id)
                cohort_profiles = get_guardian_cohort_profiles(self.current_user, assigned_badges, user_asms, user_subs, u_exts)
                main_content_html = render_cosmonaut_dashboard(
                    current_user=self.current_user,
                    profile=profile,
                    assigned_badges=assigned_badges,
                    assessments=user_asms,
                    submissions=user_subs,
                    extensions=u_exts,
                    recent_announcements=recent_anns,
                    cohort_profiles=cohort_profiles
                )

            elif self.current_view == "c_roadmap":
                page_title = "Interactive Gamified Learning Pathway"
                nodes = generate_roadmap_graph(badges, self.current_user.id, user_asms, user_subs)
                main_content_html = render_gamified_roadmap(self.current_user, nodes)

            elif self.current_view == "c_submission":
                page_title = "Badges & Technical Milestones"
                cap_map = build_capability_map(store, self.current_user.id)
                _grid_of = lambda badges: render_cosmonaut_submission_workspace(badges, self.cosmonaut_submission_badge_id, user_subs, current_user=self.current_user, store=store, expanded_badge_id=None, grid_only=True)
                strip_mid_html = render_badges_tabs(self.cosmonaut_badges_tab, len(assigned_badges), cap_map["summary"]["skills"], cap_map["summary"]["capabilities"])      # the tabs share the title's line
                main_content_html = render_badges_page(self.cosmonaut_badges_tab, cap_map, _grid_of(assigned_badges) if self.cosmonaut_badges_tab == "badges" else "",
                                                       name=getattr(self.current_user, "name", ""), user_id=self.current_user.id,
                                                       tree_html=render_capability_tree(self.current_user, cap_map) if self.cosmonaut_badges_tab == "tree" else "")

            elif self.current_view == "c_badge_detail":
                target_badge = (
                    badges_map.get(self.cosmonaut_submission_badge_id)
                    or store.get_badge(self.cosmonaut_submission_badge_id)
                    or (assigned_badges[0] if assigned_badges else None)
                )
                if target_badge:
                    page_title = f"{target_badge.code}: {target_badge.title} — Milestone Details"
                    route_key = f"c_badge_detail:{target_badge.id}"
                else:
                    page_title = "Badge Details"
                main_content_html = render_cosmonaut_badge_detail_page(
                    badge=target_badge,
                    current_user=self.current_user,
                    store=store,
                    submissions=user_subs
                )

            elif self.current_view == "c_project":
                _pb = store.get_badge(self.cosmonaut_submission_badge_id)
                page_title = f"Project — {_pb.title}"
                route_key = f"c_project:{_pb.id}"
                main_content_html = render_cosmonaut_project_page(_pb, self.current_user, store)

            elif self.current_view == "c_results":
                page_title = "Official Evaluation Marksheets (50-Mark Rubric)"
                res_badge_id = self.cosmonaut_results_badge_id
                if user_asms and (not res_badge_id or not self.cosmonaut_results_picked):
                    # Unless a badge was chosen on this page, open on the badge with the most recent evaluation (so new marks are seen first)
                    latest_asm = sorted(user_asms, key=lambda a: a.reviewed_at)[-1]
                    res_badge_id = latest_asm.badge_id
                main_content_html = render_cosmonaut_results(
                    assessments=user_asms,
                    badges_map=badges_map,
                    selected_badge_id=res_badge_id,
                    available_badges=assigned_badges,
                    extensions=store.get_extensions_for_cosmonaut(self.current_user.id),
                    selected_asm_id=self.cosmonaut_results_asm_id,
                    submissions=user_subs,
                    project_ready_ids={b.id for b in assigned_badges if store.get_project_prompt_for_cadet(b.id, self.current_user.id)}
                )

            elif self.current_view == "c_materials":
                page_title = "Course Documents & Video Lectures"
                main_content_html = render_cosmonaut_materials(
                    materials=store.get_materials(),
                    badges=assigned_badges,
                    badges_map=badges_map,
                    selected_badge_filter=self.materials_badge_filter,
                    selected_type_filter=self.materials_type_filter
                )

            elif self.current_view == "c_profile":
                page_title = "Cosmonaut Profile & Competency Matrix"
                main_content_html = render_cosmonaut_profile(self.current_user, profile)

            elif self.current_view == "c_announcements":
                page_title = "Academy Announcement Center"
                main_content_html = render_cosmonaut_announcements(store.get_announcements_for_cosmonaut(self.current_user.id), self.current_user.id)

            elif self.current_view == "c_goals" and not members.is_member(store, store.get_effective_read_cycle_id(), self.current_user.id):
                page_title = "Set Goals"
                main_content_html = '<h2 class="gl-page-title">Set Goals</h2>' + empty_state("calendar", "You're not in this cycle")

            elif self.current_view == "c_goals":
                page_title = "Set Goals"
                _gcid = store.get_effective_read_cycle_id()
                _gcyc = store.get_cycle(_gcid)
                _gmgr = store.get_user_by_id(store.resolve_goal_manager(self.current_user.id))
                _me = self.current_user
                # the band the person had IN the cycle on screen (a promotion later does not change an old cycle's criteria)
                _enr = next((e for e in store.get_cycle_enrollments(_gcid) if e.user_id == _me.id), None)
                _band = str(getattr(_enr, "band_code", "") or getattr(_me, "band", "")).upper()
                _wts = store.get_kra_weightages(_gcid).get(_band, {"learning": 0, "earning": 0, "contribution": 0})
                _editable = _gcid == store.get_active_cycle_id() and getattr(_gcyc, "status", "") in ("active", "evaluating")
                _extras = render_goal_actions(render_self_rate_button(rating_context(store, _gcyc, _me.id, _me.id, self._today_ist_iso()), _me.id),
                                              render_criteria_toggle(self.goals_criteria_open), render_goal_add_button(self.cosmonaut_goals_tab, _editable))
                _panel = render_band_criteria_panel(_band, self._track_code(_me), self.cosmonaut_goals_tab, _wts, cycle_place(_gcyc)[1]) if self.goals_criteria_open else ""
                if not (self.cosmonaut_goals_tab == "earning" and self.earning_index_tab):      # an opened Earning index is a page of its own: no actions
                    strip_mid_html = f'<div class="gl-head">{_extras}</div>'                    # Self Rate + Band criteria share the title's line
                main_content_html = render_cosmonaut_goals(
                    store.get_goals(self.current_user.id, _gcid), self.cosmonaut_goals_tab,
                    cycle_name=getattr(_gcyc, "name", "") or "", cycle_end=getattr(_gcyc, "end_date", "") or "",
                    editable=_editable,
                    manager_name=_gmgr.name if _gmgr else "your reporting manager", summary=self._goal_totals(self.current_user.id, self.current_user, _gcid),
                    rating_start=getattr(_gcyc, "rating_start", "") or "", rating_end=getattr(_gcyc, "rating_end", "") or "", today_iso=self._today_ist_iso(),
                    criteria_panel_html=_panel, cycle_status=getattr(_gcyc, "status", ""),
                    learning_plan=learning_plan(store, _me, _gcid),
                    earning_html=self._earning_panel_html(_me.id, _me.name, _band, _gcid, _gcyc, "self") if self.cosmonaut_goals_tab == "earning" else "")

            elif self.current_view == "c_insights":
                page_title = "Dashboard"
                main_content_html = render_cosmonaut_insights(build_dashboard_data(self.current_user, self.dashboard_view["scope"]), self.dashboard_view,
                                                              render_year_cycle_picker(store.get_all_cycles(), store.get_effective_read_cycle_id(), with_chip=False, compact=True, year_caption="Year", icons=False))      # the ONLY place with the year / cycle dropdowns, on the scope switch's line; every cosmonaut page reads the cycle chosen here

            elif self.current_view == "c_reportees":
                page_title = "Direct Reports"
                main_content_html = self._render_direct_reports()
                if not (self.reportee_tab == "earning" and self.reportee_index_tab) and self.reportee_id:      # an opened index is a page of its own: no actions
                    strip_mid_html = f'<div class="gl-head">{render_goal_actions(render_criteria_toggle(self.goals_criteria_open))}</div>'

            elif self.current_view == "c_extensions":
                page_title = "Deadline Extension Requests"
                user_exts = store.get_extensions_for_cosmonaut(self.current_user.id)
                approved_asms = store.get_assessments_for_cosmonaut(self.current_user.id)
                completed_ids = {a.badge_id for a in approved_asms if a.decision == "approve"}
                main_content_html = render_cosmonaut_extensions(
                    assigned_badges=assigned_badges,
                    extensions=user_exts,
                    badges_map=badges_map,
                    completed_badge_ids=completed_ids
                )

            elif self.current_view == "c_activity":
                page_title = "Personal Training Activity Stream"
                user_acts = store.get_activities(self.current_user.id)
                main_content_html = render_cosmonaut_activity_stream(user_acts)

            elif self.current_view in ("c_requests", "c_badge_review_history", "c_project_requests"):
                page_title = {"c_requests": "Badge Review Requests", "c_badge_review_history": "Completed Badge Reviews", "c_project_requests": "Project Review Requests"}[self.current_view]
                main_content_html = render_cosmonaut_review_requests(
                    requests=cosmo_reqs,
                    current_user=self.current_user,
                    active_tab=getattr(self, "cosmo_requests_tab", "all"),
                    search_query=getattr(self, "cosmo_requests_search", ""),
                    mode={"c_requests": "requests", "c_badge_review_history": "completed", "c_project_requests": "invitations"}[self.current_view]
                )

            elif self.current_view == "c_badge_review":
                page_title = "Badge Review"
                _rb = store.get_badge(self.reviewer_review_badge_id)
                main_content_html = render_reviewer_badge_review(
                    badge=_rb,
                    current_user=self.current_user,
                    request_row=next((r for r in cosmo_reqs if r.get("id") == _rb.id), {}),
                    can_edit=self._badge_review_edit_denied(_rb) is None,
                    is_editing=self.reviewer_review_editing and self._badge_review_edit_denied(_rb) is None,
                )

            elif self.current_view == "c_badge_reviews":
                page_title = "My Badge Review Schedule"
                main_content_html = render_reviewer_badge_schedule(
                    current_user=self.current_user,
                    store=store,
                    badges_map=badges_map,
                    cosmo_map=cosmo_map
                )

            elif self.current_view == "c_assessment_detail":
                page_title = "Cadet Deliverable Evaluation & Rubric Scoring"
                sub_id = getattr(self, "selected_reviewer_sub_id", "") or getattr(self, "reviewer_selected_submission_id", "")
                sub = store.get_submission(sub_id) if sub_id else None
                if sub:
                    is_guardian = (getattr(self.current_user, "role", "") == "guardian" or "guardian" in getattr(self.current_user, "roles", []))
                    tl = store.get_timeline(sub.badge_id, sub.cosmonaut_id)
                    is_assigned = (tl and getattr(tl, "reviewer_id", "") == self.current_user.id)
                    if not is_assigned:
                        badge = store.get_badge(sub.badge_id)
                        if badge and getattr(badge, "assigned_reviewer_id", "") == self.current_user.id and sub.cosmonaut_id in getattr(badge, "assigned_cosmonaut_ids", []):
                            is_assigned = True
                    if not is_assigned:
                        for m in store.get_band_mappings():
                            if self.current_user.id in m.get("reviewers", []) and sub.cosmonaut_id in m.get("cosmonauts", []):
                                m_b = m.get("badge_id") or m.get("badge")
                                badge = store.get_badge(sub.badge_id)
                                if (m_b == sub.badge_id) or (badge and m_b in (badge.title, badge.code, badge.id)):
                                    is_assigned = True
                                    break
                    if not (is_assigned or is_guardian):
                        main_content_html = "<div class='liquid-glass-card' style='padding:40px; text-align:center;'><h3 style='color:#DC2626;'>Unauthorized Access</h3><p style='color:var(--frost-navy-50); margin-top:8px;'>You are not authorized or assigned to evaluate this cadet deliverable.</p><button onclick=\"window.StarAppBridge.dispatchAction('nav_cosmonaut', 'c_badge_reviews')\" class='btn-secondary' style='margin-top:14px;'>Back to Badge Reviews</button></div>"
                    else:
                        cadet = cosmo_map.get(sub.cosmonaut_id) or store.get_user_by_id(sub.cosmonaut_id) or store.get_cosmonaut(sub.cosmonaut_id)
                        badge = badges_map.get(sub.badge_id) or store.get_badge(sub.badge_id)
                        existing_asms = store.get_assessments_for_cosmonaut(sub.cosmonaut_id)
                        sub_asms = [a for a in existing_asms if getattr(a, "submission_id", "") == sub.id and getattr(a, "assessor_role", "") == "reviewer"]
                        existing_asm = sub_asms[0] if sub_asms else None
                        main_content_html = render_reviewer_assessment_detail(
                            submission=sub,
                            badge=badge,
                            cosmonaut=cadet,
                            existing_reviewer_asm=existing_asm,
                            previous_assessments=[a for a in existing_asms if getattr(a, "submission_id", "") == sub.id and getattr(a, "assessor_role", "") != "reviewer"],
                            selected_tab=getattr(self, "selected_viewer_tab", "pdf")
                        )
                else:
                    main_content_html = "<div class='liquid-glass-card' style='padding:40px; text-align:center;'>Deliverable not found. <button onclick=\"window.StarAppBridge.dispatchAction('nav_cosmonaut', 'c_badge_reviews')\" class='btn-secondary'>Back to Badge Reviews</button></div>"

        modal_html = iconize_html(self.render_active_modal())
        main_content_html = iconize_html(main_content_html)
        if not is_guardian_view:
            # Cosmonaut portal terminology: the people we call "cadets" elsewhere are "Cosmonauts" here.
            sidebar_html = cosmonaut_terms(sidebar_html)
            main_content_html = cosmonaut_terms(main_content_html)
            modal_html = cosmonaut_terms(modal_html)
            page_title = cosmonaut_terms(page_title)

        toast = self._take_toast(is_guardian_view)

        page_container_cls = "page-container page-review-detail" if self.current_view in ("g_review_detail", "c_assessment_detail") else "page-container"
        strip_title = ""
        if self.current_view in TITLE_HOIST_VIEWS:
            main_content_html, strip_title = hoist_page_title(main_content_html)
        crumbs = build_crumbs(self, strip_title)
        if not is_guardian_view:
            crumbs = [(cosmonaut_terms(label), act) for label, act in crumbs]
        strip_mid_html = self._strip_points or strip_mid_html
        topbar_html = render_global_back_bar(strip_title, crumbs, strip_mid_html, show_back=self.current_view not in (self.COSMONAUT_HOME_VIEW, "g_cycles", "b_ri"))   # no Back on a home page

        full_html = f"""
        {sidebar_html}
        <div id="starapp-main-viewport" class="app-main">
            <div id="starapp-topbar-slot">{topbar_html}</div>
            <main id="starapp-page-slot" class="{page_container_cls}">
                <div id="starapp-page-body">{main_content_html}</div>
            </main>
        </div>
        <div id="starapp-modal-root">{modal_html}</div>
        """

        modal_key = ""
        if self.active_modal == "cycle_metrics_modal":
            modal_key = self.active_modal          # its table and editor are one window: swap the content in place, no second open animation
        elif self.active_modal:
            try:
                modal_key = f"{self.active_modal}:{json.dumps(self.modal_payload, sort_keys=True)}"
            except Exception:
                modal_key = str(self.active_modal)

        portal_key = f"{self.current_user.role}:{self.current_user.id}:{self.current_user.name}:{getattr(self.current_user, 'avatar', '')}"
        self._dispatch_browser_render(
            {
                "mode": "workspace",
                "generation": self.render_generation,
                "isCrossTabReload": render_source == "cross_tab_reload",
                "portalKey": portal_key,
                "routeKey": route_key,
                "activeNavId": active_nav_id,
                "pageTitle": page_title,
                "sidebarBadges": sidebar_badges,
                "sidebarHtml": sidebar_html,
                "topbarHtml": topbar_html,
                "pageContainerClass": page_container_cls,
                "toast": toast,
                "mainContentHtml": main_content_html,
                "activeModal": self.active_modal or "",
                "modalKey": modal_key,
                "modalHtml": modal_html,
            },
            full_html,
        )

        return full_html

# Global controller instance
controller = StarAppController()

