import sqlite3

import pytest

from concilia_sql.db import connect, initialize

TODAY = "2026-01-05"
HASH_A = "a" * 64
HASH_B = "b" * 64


def add_file(connection, sha256=HASH_A, status="accepted"):
    return connection.execute(
        "INSERT INTO source_files"
        " (batch_id, file_name, file_type, sha256, status, received_at)"
        " VALUES (1, 'orders.csv', 'csv', ?, ?, ?)",
        (sha256, status, TODAY),
    ).lastrowid


def add_order(connection, number="PED-001", customer_id=1):
    return connection.execute(
        "INSERT INTO orders (order_number, customer_id, source_file_id, ordered_on)"
        " VALUES (?, ?, 1, ?)",
        (number, customer_id, TODAY),
    ).lastrowid


def add_item(connection, order_id, sku="SKU-1", quantity=1):
    connection.execute(
        "INSERT INTO order_items (order_id, sku, quantity, unit_price_cents)"
        " VALUES (?, ?, ?, 1000)",
        (order_id, sku, quantity),
    )


def add_exception(connection, resolved_at=None):
    connection.execute(
        "INSERT INTO exceptions (batch_id, rule_code, reference_key, severity,"
        " details, detected_at, resolved_at)"
        " VALUES (1, 'AMOUNT_MISMATCH', 'PED-001', 'high', 'test', ?, ?)",
        (TODAY, resolved_at),
    )


@pytest.fixture
def seeded(connection):
    connection.execute(
        "INSERT INTO batches (started_at, rules_sha256, status)"
        " VALUES (?, ?, 'running')",
        (TODAY, HASH_A),
    )
    add_file(connection)
    connection.execute(
        "INSERT INTO customers (code, name) VALUES ('CLI-001', 'Cliente Fictício')"
    )
    return connection


def test_creates_every_table(connection):
    rows = connection.execute(
        "SELECT name FROM sqlite_schema"
        " WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )

    assert {row["name"] for row in rows} == {
        "audit_log",
        "batches",
        "customers",
        "deliveries",
        "delivery_items",
        "exceptions",
        "order_items",
        "orders",
        "payments",
        "reconciliation_results",
        "source_files",
    }


def test_initialize_twice_keeps_existing_data(tmp_path):
    database = tmp_path / "concilia.db"
    first = connect(database)
    initialize(first)
    first.execute("INSERT INTO customers (code, name) VALUES ('CLI-001', 'Teste')")
    first.commit()
    first.close()

    second = connect(database)
    initialize(second)
    total = second.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    second.close()

    assert total == 1


def test_rejects_unknown_schema_version():
    connection = connect(":memory:")
    connection.execute("PRAGMA user_version = 99")

    with pytest.raises(RuntimeError, match="99"):
        initialize(connection)
    connection.close()


def test_order_requires_existing_customer(seeded):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_order(seeded, customer_id=999)


def test_order_number_is_unique(seeded):
    add_order(seeded)

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_order(seeded)


def test_accepted_file_hash_is_unique(seeded):
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_file(seeded, HASH_A)


def test_rejected_file_can_be_sent_again(seeded):
    add_file(seeded, HASH_B, status="rejected")
    add_file(seeded, HASH_B, status="accepted")


@pytest.mark.parametrize("quantity", [0, -1])
def test_quantity_must_be_positive(seeded, quantity):
    order_id = add_order(seeded)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_item(seeded, order_id, quantity=quantity)


def test_strict_tables_reject_wrong_type(seeded):
    order_id = add_order(seeded)

    with pytest.raises(sqlite3.IntegrityError, match="cannot store TEXT"):
        add_item(seeded, order_id, quantity="two")


def test_delivery_without_order_is_stored(seeded):
    seeded.execute(
        "INSERT INTO deliveries"
        " (delivery_code, order_number, source_file_id, delivered_on)"
        " VALUES ('ENT-001', 'PED-404', 1, ?)",
        (TODAY,),
    )


def test_only_one_open_exception_per_problem(seeded):
    add_exception(seeded)

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_exception(seeded)


def test_resolved_exception_can_happen_again(seeded):
    add_exception(seeded, resolved_at=TODAY)
    add_exception(seeded)


@pytest.mark.parametrize(
    "statement", ["UPDATE audit_log SET event = 'changed'", "DELETE FROM audit_log"]
)
def test_audit_log_is_append_only(seeded, statement):
    seeded.execute(
        "INSERT INTO audit_log (batch_id, event, details, created_at)"
        " VALUES (1, 'batch_started', '{}', ?)",
        (TODAY,),
    )

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        seeded.execute(statement)
