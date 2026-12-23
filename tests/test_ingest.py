import json
import sqlite3

import pytest

from concilia_sql.db import connect, initialize
from concilia_sql.ingest import ingest_file
from concilia_sql.synthetic.deliveries import generate_deliveries, write_deliveries_xml
from concilia_sql.synthetic.orders import generate_orders, write_orders_csv
from concilia_sql.synthetic.payments import generate_payments, write_payments_pdf

DATA_TABLES = (
    "source_files",
    "customers",
    "orders",
    "order_items",
    "deliveries",
    "delivery_items",
    "payments",
)


@pytest.fixture
def orders():
    return generate_orders(count=30, seed=7)


@pytest.fixture
def paths(tmp_path, orders):
    deliveries, _ = generate_deliveries(orders, seed=7)
    payments, _ = generate_payments(orders, seed=7)
    write_orders_csv(orders, tmp_path / "orders.csv")
    write_deliveries_xml(deliveries, tmp_path / "deliveries.xml")
    write_payments_pdf(payments, tmp_path / "payments.pdf")
    return [
        tmp_path / name for name in ("orders.csv", "deliveries.xml", "payments.pdf")
    ]


def counts(connection):
    return {
        table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in DATA_TABLES
    }


def audit_events(connection):
    rows = connection.execute("SELECT event, details FROM audit_log ORDER BY id")
    return [(row["event"], json.loads(row["details"])) for row in rows]


def test_the_three_files_are_saved(connection, batch_id, orders, paths):
    results = [ingest_file(connection, path, batch_id) for path in paths]

    assert [result.status for result in results] == ["accepted"] * 3
    saved = counts(connection)
    assert saved["source_files"] == 3
    assert [saved[name] for name in ("orders", "deliveries", "payments")] == [
        result.record_count for result in results
    ]
    assert saved["orders"] == len(orders)
    assert saved["order_items"] == sum(len(order.items) for order in orders)
    assert [event for event, _ in audit_events(connection)] == [
        "file_ingest_completed"
    ] * 3


def test_order_values_are_saved_without_loss(connection, batch_id, orders, paths):
    ingest_file(connection, paths[0], batch_id)

    rows = connection.execute(
        "SELECT o.order_number, o.ordered_on, c.code, c.name,"
        " i.sku, i.quantity, i.unit_price_cents"
        " FROM orders AS o"
        " JOIN customers AS c ON c.id = o.customer_id"
        " JOIN order_items AS i ON i.order_id = o.id"
    )
    assert {tuple(row) for row in rows} == {
        (
            order.order_number,
            order.ordered_on.isoformat(),
            order.customer_code,
            order.customer_name,
            item.sku,
            item.quantity,
            item.unit_price_cents,
        )
        for order in orders
        for item in order.items
    }


def test_running_twice_keeps_the_counts(connection, batch_id, paths):
    for path in paths:
        ingest_file(connection, path, batch_id)
    before = counts(connection)

    again = [ingest_file(connection, path, batch_id) for path in paths]

    assert [result.status for result in again] == ["skipped"] * 3
    assert counts(connection) == before


def test_files_can_arrive_in_any_order(connection, batch_id, paths):
    results = [ingest_file(connection, path, batch_id) for path in reversed(paths)]

    assert [result.status for result in results] == ["accepted"] * 3


def test_failure_in_the_middle_saves_nothing(tmp_path, orders, paths):
    database = tmp_path / "concilia.db"
    connection = connect(database)
    initialize(connection)
    batch_id = connection.execute(
        "INSERT INTO batches (started_at, rules_sha256, status)"
        " VALUES ('2026-01-05T00:00:00+00:00', ?, 'running')",
        ("0" * 64,),
    ).lastrowid
    # The database itself fails on the last order, after the others were written.
    connection.execute(
        "CREATE TRIGGER disk_failure BEFORE INSERT ON orders"
        f" WHEN NEW.order_number = '{orders[-1].order_number}'"
        " BEGIN SELECT RAISE(ABORT, 'simulated failure'); END"
    )

    with pytest.raises(sqlite3.IntegrityError, match="simulated failure"):
        ingest_file(connection, paths[0], batch_id)
    connection.close()

    connection = connect(database)
    assert set(counts(connection).values()) == {0}
    [(event, details)] = audit_events(connection)
    assert event == "file_ingest_failed"
    assert "simulated failure" in details["error"]

    connection.execute("DROP TRIGGER disk_failure")
    assert ingest_file(connection, paths[0], batch_id).status == "accepted"
    connection.close()


def test_invalid_file_is_rejected_and_audited(connection, batch_id, tmp_path):
    path = tmp_path / "payments.pdf"
    path.write_bytes(b"not a pdf")

    result = ingest_file(connection, path, batch_id)

    message = "O arquivo não é um PDF válido ou está danificado."
    assert result.status == "rejected"
    assert [str(problem) for problem in result.problems] == [message]
    status = connection.execute("SELECT status FROM source_files").fetchone()[0]
    assert status == "rejected"
    [(event, details)] = audit_events(connection)
    assert event == "file_rejected"
    assert (details["problem_count"], details["problems"]) == (1, [message])


def test_unknown_file_type_is_rejected_and_audited(connection, batch_id, tmp_path):
    path = tmp_path / "orders.xlsx"
    path.write_bytes(b"fictitious content")

    assert ingest_file(connection, path, batch_id).status == "rejected"
    assert counts(connection)["source_files"] == 0
    assert [event for event, _ in audit_events(connection)] == ["file_rejected"]


def test_new_file_with_stored_records_is_rejected(
    connection, batch_id, tmp_path, orders, paths
):
    ingest_file(connection, paths[0], batch_id)
    before = counts(connection)
    new_orders = generate_orders(count=31, seed=7)
    write_orders_csv(new_orders, tmp_path / "more.csv")

    result = ingest_file(connection, tmp_path / "more.csv", batch_id)

    assert result.status == "rejected"
    assert len(result.problems) == len(orders)
    assert str(result.problems[0]) == (
        f"Pedido '{orders[0].order_number}' já existe no banco,"
        " vindo do arquivo 'orders.csv'."
    )
    assert counts(connection) == {
        **before,
        "source_files": before["source_files"] + 1,
    }
    _, details = audit_events(connection)[-1]
    assert (details["problem_count"], len(details["problems"])) == (30, 20)
