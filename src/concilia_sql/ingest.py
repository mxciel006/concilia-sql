"""Receive input files and skip the ones that were already accepted."""

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from concilia_sql.audit import record_event
from concilia_sql.parsers import FileProblem, InvalidFileError

FILE_TYPES = {".csv": "csv", ".xml": "xml", ".pdf": "pdf"}


@dataclass(frozen=True)
class IncomingFile:
    name: str
    file_type: str
    content: bytes
    sha256: str


def read_file(path: Path) -> IncomingFile:
    """Read the file once, so the hash always matches the content that is parsed."""
    file_type = FILE_TYPES.get(path.suffix.lower())
    if file_type is None:
        raise InvalidFileError(
            [FileProblem("Tipo de arquivo não aceito. Use .csv, .xml ou .pdf.")]
        )
    content = path.read_bytes()
    sha256 = hashlib.sha256(content).hexdigest()
    return IncomingFile(path.name, file_type, content, sha256)


def skip_if_accepted(
    connection: sqlite3.Connection, file: IncomingFile, batch_id: int
) -> bool:
    """Return True, and audit it, if the same content was accepted before.

    Only the content counts: a new name does not make it a new file. A file
    that was rejected can be sent again.
    """
    accepted = connection.execute(
        "SELECT id, file_name FROM source_files"
        " WHERE sha256 = ? AND status = 'accepted'",
        (file.sha256,),
    ).fetchone()
    if accepted is None:
        return False

    details = {
        "file": file.name,
        "sha256": file.sha256,
        "accepted_file_id": accepted["id"],
        "accepted_file": accepted["file_name"],
    }
    record_event(connection, "file_skipped", details, batch_id)
    return True


def register_file(
    connection: sqlite3.Connection, file: IncomingFile, status: str, batch_id: int
) -> int:
    """Save the file as 'accepted' or 'rejected' and return its id.

    Accept a file in the same transaction that saves its records. Otherwise a
    failure in between would block a file whose data was never stored.
    """
    cursor = connection.execute(
        "INSERT INTO source_files"
        " (batch_id, file_name, file_type, sha256, status, received_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (
            batch_id,
            file.name,
            file.file_type,
            file.sha256,
            status,
            datetime.now(UTC).isoformat(timespec="seconds"),
        ),
    )
    return cursor.lastrowid
