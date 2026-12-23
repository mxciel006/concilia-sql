"""Run the analytical queries over the reconciliation history."""

import sqlite3
from datetime import datetime
from importlib.resources import files
from typing import Any


def open_exceptions(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """Everything that still needs attention, the most severe first."""
    return _run(connection, "open_exceptions")


def exception_ranking(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """Rules ordered by number of problems, with the cumulative percentage."""
    return _run(connection, "exception_ranking")


def recent_batches(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """The last ten batches with the orders in each status, newest first."""
    return _run(connection, "recent_batches")


def match_rate(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """Percentage of matched orders per batch and its change since the last one."""
    return _run(connection, "match_rate")


def pending_age(
    connection: sqlite3.Connection, as_of: datetime
) -> list[dict[str, Any]]:
    """Open exceptions grouped by how many days they have been waiting.

    Dates are stored in UTC, so as_of must have a time zone.
    """
    if as_of.tzinfo is None:
        raise ValueError("as_of must have a time zone")
    return _run(connection, "pending_age", {"as_of": as_of.isoformat()})


def _run(
    connection: sqlite3.Connection, name: str, parameters: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    path = files("concilia_sql").joinpath("sql", "reports", f"{name}.sql")
    rows = connection.execute(path.read_text("utf-8"), parameters or {})
    return [dict(row) for row in rows]
