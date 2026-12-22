"""Append-only audit trail."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from concilia_sql.db import transaction


def record_event(
    connection: sqlite3.Connection,
    event: str,
    details: dict[str, Any],
    batch_id: int | None = None,
) -> None:
    """Add one event to the audit trail."""
    connection.execute(
        "INSERT INTO audit_log (batch_id, event, details, created_at)"
        " VALUES (?, ?, ?, ?)",
        (
            batch_id,
            event,
            json.dumps(details, ensure_ascii=False, sort_keys=True),
            datetime.now(UTC).isoformat(timespec="seconds"),
        ),
    )


@contextmanager
def audited_transaction(
    connection: sqlite3.Connection,
    operation: str,
    details: dict[str, Any],
    batch_id: int | None = None,
) -> Iterator[None]:
    """Run a transaction and record whether it completed or failed.

    Success is saved together with the data. Failure is saved after the
    rollback, otherwise the record of the error would be undone as well.
    The batch must already exist before the block starts.
    """
    try:
        with transaction(connection):
            yield
            record_event(connection, f"{operation}_completed", details, batch_id)
    except Exception as error:
        failure = {**details, "error": f"{type(error).__name__}: {error}"}
        record_event(connection, f"{operation}_failed", failure, batch_id)
        raise
