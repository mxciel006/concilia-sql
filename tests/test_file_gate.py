import json
import sqlite3

import pytest

from concilia_sql.db import transaction
from concilia_sql.ingest import read_file, register_file, skip_if_accepted
from concilia_sql.parsers import InvalidFileError


@pytest.fixture
def batch_id(connection):
    cursor = connection.execute(
        "INSERT INTO batches (started_at, rules_sha256, status)"
        " VALUES ('2026-01-05T00:00:00+00:00', ?, 'running')",
        ("0" * 64,),
    )
    return cursor.lastrowid


@pytest.fixture
def incoming(tmp_path):
    def create(name, content=b"fictitious content"):
        path = tmp_path / name
        path.write_bytes(content)
        return read_file(path)

    return create


def test_file_is_identified_by_its_content(incoming):
    file = incoming("orders.csv", b"abc")

    assert (file.name, file.file_type, file.content) == ("orders.csv", "csv", b"abc")
    # Published SHA-256 test vector for "abc".
    assert file.sha256 == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


@pytest.mark.parametrize(
    ("name", "file_type"), [("a.CSV", "csv"), ("b.Xml", "xml"), ("c.pdf", "pdf")]
)
def test_extension_defines_the_file_type(incoming, name, file_type):
    assert incoming(name).file_type == file_type


@pytest.mark.parametrize("name", ["orders.xlsx", "orders", "orders.csv.exe"])
def test_other_file_types_are_refused(incoming, name):
    with pytest.raises(InvalidFileError, match="Tipo de arquivo não aceito"):
        incoming(name)


def test_new_file_is_not_skipped(connection, batch_id, incoming):
    assert not skip_if_accepted(connection, incoming("orders.csv"), batch_id)
    assert connection.execute("SELECT count(*) FROM audit_log").fetchone()[0] == 0


def test_same_content_with_another_name_is_skipped(connection, batch_id, incoming):
    original = incoming("orders.csv")
    file_id = register_file(connection, original, "accepted", batch_id)
    renamed = incoming("orders-copy.csv")

    assert skip_if_accepted(connection, renamed, batch_id)

    event = connection.execute("SELECT * FROM audit_log").fetchone()
    assert (event["event"], event["batch_id"]) == ("file_skipped", batch_id)
    assert json.loads(event["details"]) == {
        "file": "orders-copy.csv",
        "sha256": original.sha256,
        "accepted_file_id": file_id,
        "accepted_file": "orders.csv",
    }


def test_same_name_with_other_content_is_not_skipped(connection, batch_id, incoming):
    register_file(connection, incoming("orders.csv", b"january"), "accepted", batch_id)

    february = incoming("orders.csv", b"february")
    assert not skip_if_accepted(connection, february, batch_id)


def test_rejected_file_can_be_sent_again(connection, batch_id, incoming):
    file = incoming("orders.csv")
    register_file(connection, file, "rejected", batch_id)

    assert not skip_if_accepted(connection, file, batch_id)
    register_file(connection, file, "accepted", batch_id)
    assert skip_if_accepted(connection, file, batch_id)


def test_database_refuses_a_duplicate_that_was_not_checked(
    connection, batch_id, incoming
):
    register_file(connection, incoming("orders.csv"), "accepted", batch_id)

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        register_file(connection, incoming("copy.csv"), "accepted", batch_id)


def test_failed_transaction_does_not_block_the_file(connection, batch_id, incoming):
    file = incoming("orders.csv")
    with pytest.raises(RuntimeError):
        with transaction(connection):
            register_file(connection, file, "accepted", batch_id)
            raise RuntimeError("records could not be saved")

    assert not skip_if_accepted(connection, file, batch_id)
