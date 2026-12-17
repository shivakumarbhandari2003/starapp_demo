"""Breadcrumbs of the top strip: where the person is inside a page that has levels, e.g. "Set Goals > Earning Goals > Quality Index" or
"Direct Reports > Nisha Menon > Earning Goals > Quality Index". Replaces the plain page title in the strip (and the headings that repeated it inside the page).

`build_crumbs(ctrl, title)` -> [(label, action)] ; `action` is (name, payload) for a crumb that can be clicked (a level above the current one), None for the
current level. `apply_crumb(ctrl, key)` is the controller side of the `crumb_to` action: it only resets view state (nothing is written to the database).
Every level above the current one is a link. A page without levels returns one crumb (its title), which the strip draws as the plain title as before."""
from __future__ import annotations

from typing import Any, List, Optional, Tuple

from starapp import earning_index as ei

Crumb = Tuple[str, Optional[Tuple[str, str]]]
_GOAL_TABS = {"learning": "Learning Goals", "earning": "Earning Goals", "contribution": "Contribution Goals"}


def _name(store: Any, uid: str) -> str:
    user = store.get_user_by_id(uid) if uid else None
    return getattr(user, "name", "") or ""


def build_crumbs(ctrl: Any, title: str) -> List[Crumb]:
    from starapp.storage import store
    view = ctrl.current_view
    if view == "c_goals":
        tab = ctrl.cosmonaut_goals_tab if ctrl.cosmonaut_goals_tab in _GOAL_TABS else "learning"
        out: List[Crumb] = [(title or "Set Goals", ("crumb_to", "goals_root")), (_GOAL_TABS[tab], None)]
        if tab == "earning" and ctrl.earning_index_tab in ei.INDEX_LABELS:
            out[1] = (_GOAL_TABS[tab], ("crumb_to", "goals_tab"))
            out.append((ei.INDEX_LABELS[ctrl.earning_index_tab], None))
        return out
    if view == "c_reportees":
        person = _name(store, ctrl.reportee_id)
        if not person:
            return [(title, None)] if title else []
        tab = ctrl.reportee_tab if ctrl.reportee_tab in _GOAL_TABS else "learning"
        out = [(title or "Direct Reports", ("crumb_to", "rep_root")), (person, ("crumb_to", "rep_person")), (_GOAL_TABS[tab], None)]
        if tab == "earning" and ctrl.reportee_index_tab in ei.INDEX_LABELS:
            out[2] = (_GOAL_TABS[tab], ("crumb_to", "rep_tab"))
            out.append((ei.INDEX_LABELS[ctrl.reportee_index_tab], None))
        return out
    if view == "g_reviews":
        badge = store.get_badge(ctrl.assessment_selected_badge_id) if ctrl.assessment_selected_badge_id else None
        if not badge:
            return [(title, None)] if title else []
        out = [(title or "Badge Reviews", ("crumb_to", "rev_root")), (getattr(badge, "title", "") or "Badge", None)]
        cosmo = _name(store, ctrl.assessment_selected_cosmonaut_id or "")
        if cosmo:
            out[1] = (out[1][0], ("crumb_to", "rev_badge"))
            out.append((cosmo, None))
        return out
    if view == "c_assessment_detail":
        return [("Badge Reviews", ("nav_cosmonaut", "c_badge_reviews")), ("Assessment", None)]
    if view == "g_review_detail":
        return [("Badge Reviews", ("nav_guardian", "g_reviews")), ("Final Assessment", None)]
    if view == "g_create_badge":
        if ctrl.create_badge_band:
            return [("Create Badge", ("crumb_to", "cb_root")), (f"Band {ctrl.create_badge_band}", None)]
        return [("Create Badge", None)]
    return [(title, None)] if title else []


def apply_crumb(ctrl: Any, key: str) -> None:
    """Moves up to the level a crumb names (state only)."""
    if key == "goals_root":
        ctrl.cosmonaut_goals_tab, ctrl.earning_index_tab = "learning", ""
    elif key == "goals_tab":
        ctrl.earning_index_tab = ""
    elif key == "rep_root":
        ctrl.reportee_tab, ctrl.reportee_index_tab, ctrl.reportee_menu = "learning", "", True      # the people list of Direct Reports opens
    elif key == "rep_person":
        ctrl.reportee_tab, ctrl.reportee_index_tab = "learning", ""
    elif key == "rep_tab":
        ctrl.reportee_index_tab = ""
    elif key == "rev_root":
        ctrl.assessment_selected_badge_id = None
        ctrl.assessment_selected_cosmonaut_id = None
    elif key == "rev_badge":
        ctrl.assessment_selected_cosmonaut_id = None
    elif key == "cb_root":
        ctrl.create_badge_band = None
