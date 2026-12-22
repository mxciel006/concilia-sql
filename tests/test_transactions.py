import json
import sqlite3

import pytest

from concilia_sql.audit import audited_transaction, record_event
from concilia_sql.db import connect, initialize, transaction


def add_customer(connection, code):
    connection.execute(
        "INSERT INTO customers (code, name) VALUES (?, 'Cliente Fictício')", (code,)
    )


def customer_codes(connection):
    rows = connection.execute("SELECT code FROM customers ORDER BY code")
    return [row["code"] for row in rows]


def audit_events(connection):
    rows = connection.execute("SELECT event, details FROM audit_log ORDER BY id")
    return [(row["event"], json.loads(row["details"])) for row in rows]


def test_transaction_saves_every_write(tmp_path):
    database = tmp_path / "concilia.db"
    writer = connect(database)
    initialize(writer)

    with transaction(writer):
        add_customer(writer, "CLI-001")
        add_customer(writer, "CLI-002")
    writer.close()

    reader = connect(database)
    assert customer_codes(reader) == ["CLI-001", "CLI-002"]
    reader.close()


def test_failure_in_the_middle_saves_nothing(connection):
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        with transaction(connection):
            add_customer(connection, "CLI-001")
            add_customer(connection, "CLI-001")

    assert customer_codes(connection) == []


def test_connection_still_works_after_rollback(connection):
    with pytest.raises(ValueError):
        with transaction(connection):
            raise ValueError("invalid file")

    with transaction(connection):
        add_customer(connection, "CLI-001")

    assert customer_codes(connection) == ["CLI-001"]


def test_nested_transaction_is_refused(connection):
    with pytest.raises(sqlite3.OperationalError, match="within a transaction"):
        with transaction(connection):
            add_customer(connection, "CLI-001")
            with transaction(connection):
                pass

    assert customer_codes(connection) == []


def test_success_is_audited_with_the_data(connection):
    with audited_transaction(connection, "import", {"file": "orders.csv"}):
        add_customer(connection, "CLI-001")

    assert customer_codes(connection) == ["CLI-001"]
    assert audit_events(connection) == [("import_completed", {"file": "orders.csv"})]


def test_failure_undoes_the_data_but_stays_audited(connection):
    with pytest.raises(sqlite3.IntegrityError):
        with audited_transaction(connection, "import", {"file": "orders.csv"}):
            add_customer(connection, "CLI-001")
            add_customer(connection, "CLI-001")

    assert customer_codes(connection) == []
    assert audit_events(connection) == [
        (
            "import_failed",
            {
                "error": "IntegrityError: UNIQUE constraint failed: customers.code",
                "file": "orders.csv",
            },
        )
    ]


def test_event_time_is_stored_in_utc(connection):
    record_event(connection, "batch_started", {})

    created_at = connection.execute("SELECT created_at FROM audit_log").fetchone()[0]
    assert created_at.endswith("+00:00")
