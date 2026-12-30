"""Whether an account may be used. A leaf module: cycles, employees and the controller all ask."""
from typing import Any

ACTIVE, INACTIVE = "active", "inactive"


def is_active(store: Any, user_id: str) -> bool:
    row = store.db.conn.execute("SELECT status FROM users WHERE id = ?", (user_id,)).fetchone()
    return not row or str(row[0] or ACTIVE).lower() == ACTIVE
