"""Receive input files and save each one completely or not at all."""

import hashlib
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from concilia_sql import storage
from concilia_sql.audit import audited_transaction, record_event
from concilia_sql.db import transaction
from concilia_sql.parsers import FileProblem, InvalidFileError
from concilia_sql.parsers.csv_orders import parse_orders_csv
from concilia_sql.parsers.fields import show
from concilia_sql.parsers.pdf_payments import parse_payments_pdf
from concilia_sql.parsers.xml_deliveries import parse_deliveries_xml

FILE_TYPES = {".csv": "csv", ".xml": "xml", ".pdf": "pdf"}

# A broken file can have thousands of problems; the audit keeps the first ones.
MAX_AUDITED_PROBLEMS = 20


@dataclass(frozen=True)
class RecordKind:
    """How to read, identify and save the records of one file type."""

    label: str
    key: str
    parse: Callable[[bytes], list[Any]]
    find_query: str
    save: Callable[[sqlite3.Connection, list[Any], int], None]


RECORD_KINDS = {
    "csv": RecordKind(
        "Pedido",
        "order_number",
        parse_orders_csv,
        storage.FIND_ORDER,
        storage.save_orders,
    ),
    "xml": RecordKind(
        "Entrega",
        "delivery_code",
        parse_deliveries_xml,
        storage.FIND_DELIVERY,
        storage.save_deliveries,
    ),
    "pdf": RecordKind(
        "Comprovante",
        "receipt_code",
        parse_payments_pdf,
        storage.FIND_PAYMENT,
        storage.save_payments,
    ),
}


@dataclass(frozen=True)
class IncomingFile:
    name: str
    file_type: str
    content: bytes
    sha256: str


@dataclass(frozen=True)
class IngestResult:
    file_name: str
    status: str  # "accepted", "skipped" or "rejected"
    record_count: int = 0
    problems: tuple[FileProblem, ...] = ()


def ingest_file(
    connection: sqlite3.Connection, path: Path, batch_id: int
) -> IngestResult:
    """Validate one file and save all its records, or none of them.

    Running it again with the same file changes nothing. A file with problems
    is rejected and returned with them; an unexpected error is audited and
    raised, and leaves the file free to be sent again.
    """
    try:
        file = read_file(path)
    except InvalidFileError as error:
        # The type is unknown, so there is no source_files row to save.
        details = {"file": path.name, **_summary(error)}
        record_event(connection, "file_rejected", details, batch_id)
        return IngestResult(path.name, "rejected", problems=error.problems)

    if skip_if_accepted(connection, file, batch_id):
        return IngestResult(file.name, "skipped")

    kind = RECORD_KINDS[file.file_type]
    try:
        records = kind.parse(file.content)
        _refuse_stored_records(connection, kind, records)
    except InvalidFileError as error:
        details = {"file": file.name, "sha256": file.sha256, **_summary(error)}
        with transaction(connection):
            register_file(connection, file, "rejected", batch_id)
            record_event(connection, "file_rejected", details, batch_id)
        return IngestResult(file.name, "rejected", problems=error.problems)

    details = {"file": file.name, "sha256": file.sha256, "records": len(records)}
    with audited_transaction(connection, "file_ingest", details, batch_id):
        source_file_id = register_file(connection, file, "accepted", batch_id)
        kind.save(connection, records, source_file_id)
    return IngestResult(file.name, "accepted", record_count=len(records))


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


def _refuse_stored_records(
    connection: sqlite3.Connection, kind: RecordKind, records: list[Any]
) -> None:
    """Refuse a new file that repeats records saved from another file."""
    keys = [getattr(record, kind.key) for record in records]
    stored = storage.find_stored(connection, kind.find_query, keys)
    if stored:
        raise InvalidFileError(
            [
                FileProblem(
                    f"{kind.label} {show(key)} já existe no banco,"
                    f" vindo do arquivo {show(file_name)}."
                )
                for key, file_name in stored.items()
            ]
        )


def _summary(error: InvalidFileError) -> dict[str, Any]:
    return {
        "problem_count": len(error.problems),
        "problems": [str(item) for item in error.problems[:MAX_AUDITED_PROBLEMS]],
    }
