"""Run the SQL that compares orders, deliveries and payments."""

import sqlite3
from importlib.resources import files

from concilia_sql.audit import audited_transaction
from concilia_sql.exceptions import track_exceptions
from concilia_sql.rules import Rules

STATUSES = ("matched", "divergent", "pending")


def reconcile(
    connection: sqlite3.Connection, rules: Rules, batch_id: int
) -> dict[str, int]:
    """Save the status of every order and track the problems behind them.

    Return how many orders have each status and how many exceptions were
    opened, resolved and are still open. Running it again in the same batch
    updates the results.
    """
    query = files("concilia_sql").joinpath("sql/reconcile.sql").read_text("utf-8")
    parameters = {
        "batch_id": batch_id,
        "amount_tolerance_cents": rules.amount_tolerance_cents,
    }
    # The audit saves the details when the block ends, with the counts included.
    details = {"rules_sha256": rules.sha256}
    with audited_transaction(connection, "reconciliation", details, batch_id):
        connection.execute(query, parameters)
        counts = _count_statuses(connection, batch_id)
        counts |= track_exceptions(connection, rules, batch_id)
        details.update(counts)
    return counts


def _count_statuses(connection: sqlite3.Connection, batch_id: int) -> dict[str, int]:
    rows = connection.execute(
        "SELECT status, count(*) AS total FROM reconciliation_results"
        " WHERE batch_id = ? GROUP BY status",
        (batch_id,),
    )
    return dict.fromkeys(STATUSES, 0) | {row["status"]: row["total"] for row in rows}
