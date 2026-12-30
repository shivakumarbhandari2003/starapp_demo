"""Who takes part in a cycle. A person is left out only when their enrolment in that cycle says `removed`; nothing of theirs is deleted, so adding
them again brings it all back. Ended cycles are never changed."""
from typing import Any, Iterable, List, Optional, Set, Tuple

from starapp.accounts import ACTIVE, is_active
from starapp.models import CycleEnrollment, current_iso_timestamp

REMOVED = "removed"
_SAVED = "members_saved"                              # holds the cycle's own id once its people are chosen: a new cycle copies the old policy
_RUNNING = ("active", "evaluating")


def excluded_ids(store: Any, cycle_id: str) -> Set[str]:
    return {e.user_id for e in store.get_cycle_enrollments(cycle_id) if e.status == REMOVED} if cycle_id else set()


def is_member(store: Any, cycle_id: str, user_id: str) -> bool:
    return user_id not in excluded_ids(store, cycle_id)


def is_chosen(cycle: Any) -> bool:
    return (cycle.hike_policy or {}).get(_SAVED) == cycle.id


def _left_out_before(store: Any, cycle: Any) -> Set[str]:
    """Whoever the latest earlier cycle left out. A cycle nobody has set up or started yet has nothing to hand on."""
    earlier = [c for c in store.get_all_cycles() if c.id != cycle.id and str(c.start_date) < str(cycle.start_date) and (is_chosen(c) or c.status != "upcoming")]
    return excluded_ids(store, max(earlier, key=lambda c: str(c.start_date)).id) if earlier else set()


def default_excluded(store: Any, cycle: Any) -> Set[str]:
    """Who starts unticked: the cycle's own choice once saved (or running), otherwise whoever the cycle before it left out."""
    return excluded_ids(store, cycle.id) if is_chosen(cycle) or cycle.status != "upcoming" else _left_out_before(store, cycle)


def _write(store: Any, cycle: Any, user: Any, inside: bool, current: Optional[CycleEnrollment]) -> None:
    status = ACTIVE if inside else REMOVED
    if current is None:
        current = CycleEnrollment(
            id=f"enr_{cycle.id}_{user.id}", cycle_id=cycle.id, user_id=user.id, cycle_role="cosmonaut", band_code=getattr(user, "band", "B1") or "B1",
            track_code=getattr(user, "track_code", "") or "SD", base_salary=0.0, reporting_manager_id=getattr(user, "reporting_manager_id", "") or "",
            status=status, enrolled_at=current_iso_timestamp())
    elif current.status == status:
        return
    current.status = status
    store.save_cycle_enrollment(current)


def save(store: Any, actor: Any, cycle_id: str, chosen: Iterable[Any], employees: List[str]) -> Tuple[bool, str]:
    """Makes `chosen` the people of the cycle. `employees` are the ids that can be chosen (active employees)."""
    cycle = store.get_cycle(cycle_id)
    if cycle is None:
        return False, "Cycle not found."
    if cycle.status == "closed":
        return False, "An ended cycle cannot be changed."
    inside = {str(i) for i in chosen} & set(employees)
    if not inside:
        return False, "Choose at least one person for this cycle."
    rows = {e.user_id: e for e in store.get_cycle_enrollments(cycle_id)}
    for user_id in employees:
        _write(store, cycle, store.get_user_by_id(user_id), user_id in inside, rows.get(user_id))
    cycle.hike_policy = {**(cycle.hike_policy or {}), _SAVED: cycle.id}
    store.save_cycle(cycle)
    store.add_activity(event_type="cycle_members", actor_id=actor.id, actor_name=actor.name, cosmonaut_id="", badge_id="",
                       summary=f"Set the members of '{cycle.name}': {len(inside)} of {len(employees)} people.", cycle_id=cycle_id)
    return True, f"{len(inside)} people are in {cycle.name}."


def carry_over(store: Any, cycle: Any) -> None:
    """On the first start of a cycle whose people were never chosen: leave out whoever the cycle before left out."""
    if is_chosen(cycle):
        return
    out = _left_out_before(store, cycle)
    for enr in store.get_cycle_enrollments(cycle.id):
        if enr.user_id in out and enr.status != REMOVED:
            enr.status = REMOVED
            store.save_cycle_enrollment(enr)


def add_newcomer(store: Any, user_id: str) -> None:
    """A person added to the company does not join a running or already chosen cycle by themselves."""
    user = store.get_user_by_id(user_id)
    for cycle in store.get_all_cycles():
        if cycle.status in _RUNNING or (cycle.status == "upcoming" and is_chosen(cycle)):
            if is_active(store, user_id):
                _write(store, cycle, user, False, next((e for e in store.get_cycle_enrollments(cycle.id) if e.user_id == user_id), None))
