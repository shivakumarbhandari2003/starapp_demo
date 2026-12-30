"""One page or one table of people asks for the same rows again and again. Inside `batched_reads()` each such read is done once and reused;
outside it every call goes to the database. Only wrap code that does not write the tables read through here."""
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Dict, List, Optional

_batch: ContextVar[Optional[dict]] = ContextVar("starapp_read_batch", default=None)


@contextmanager
def batched_reads():
    if _batch.get() is not None:                 # already inside one: share it
        yield
        return
    token = _batch.set({})
    try:
        yield
    finally:
        _batch.reset(token)


def once(key: Any, build: Callable[[], Any]) -> Any:
    batch = _batch.get()
    if batch is None:
        return build()
    if key not in batch:
        batch[key] = build()
    return batch[key]


def person_rows(conn: Any, table: str, columns: str, cycle_id: str, cosmonaut_id: str) -> List[tuple]:
    """One person's rows of a (cycle_id, cosmonaut_id) table. `table` and `columns` are constants of the calling module, never user input."""
    if _batch.get() is None:
        return conn.execute(f"SELECT {columns} FROM {table} WHERE cycle_id = ? AND cosmonaut_id = ?", (cycle_id, cosmonaut_id)).fetchall()

    def load() -> Dict[str, List[tuple]]:
        by_person: Dict[str, List[tuple]] = {}
        for row in conn.execute(f"SELECT cosmonaut_id, {columns} FROM {table} WHERE cycle_id = ?", (cycle_id,)).fetchall():
            by_person.setdefault(row[0], []).append(tuple(row)[1:])
        return by_person

    return once((id(conn), table, columns, cycle_id), load).get(cosmonaut_id, [])
