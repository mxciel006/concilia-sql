"""Process a set of files as one batch: ingest, reconcile and record the result."""

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from concilia_sql.audit import record_event
from concilia_sql.db import transaction
from concilia_sql.ingest import IngestResult, ingest_file
from concilia_sql.reconcile import reconcile
from concilia_sql.rules import Rules


@dataclass(frozen=True)
class BatchResult:
    batch_id: int
    files: tuple[IngestResult, ...]
    counts: dict[str, int]


def run_batch(
    connection: sqlite3.Connection, paths: Iterable[Path], rules: Rules
) -> BatchResult:
    """Ingest each file and reconcile everything stored so far.

    A rejected file does not stop the others. An unexpected error does: the
    batch is marked as failed and the error is raised. Files saved before it
    stay saved, so running again only needs to process the rest.
    """
    batch_id = _start(connection, rules)
    try:
        files = tuple(ingest_file(connection, path, batch_id) for path in paths)
        counts = reconcile(connection, rules, batch_id)
    except BaseException as error:
        # BaseException also covers Ctrl+C, which would leave the batch running.
        details = {"error": f"{type(error).__name__}: {error}"}
        _finish(connection, batch_id, "failed", details)
        raise
    _finish(connection, batch_id, "completed", {"files": len(files)})
    return BatchResult(batch_id, files, counts)


def _start(connection: sqlite3.Connection, rules: Rules) -> int:
    with transaction(connection):
        batch_id = connection.execute(
            "INSERT INTO batches (started_at, rules_sha256, status)"
            " VALUES (?, ?, 'running')",
            (_now(), rules.sha256),
        ).lastrowid
        record_event(connection, "batch_started", {}, batch_id)
    return batch_id


def _finish(
    connection: sqlite3.Connection, batch_id: int, status: str, details: dict
) -> None:
    with transaction(connection):
        connection.execute(
            "UPDATE batches SET status = ?, finished_at = ? WHERE id = ?",
            (status, _now(), batch_id),
        )
        record_event(connection, f"batch_{status}", details, batch_id)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
