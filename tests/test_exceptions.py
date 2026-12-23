import json
from dataclasses import replace
from pathlib import Path

import pytest

from concilia_sql.reconcile import reconcile
from concilia_sql.rules import load_rules

RULES = load_rules(Path(__file__).parent.parent / "config" / "rules.toml")
COMPLETE = {"A": 2, "B": 1}


def exceptions(connection):
    rows = connection.execute("SELECT * FROM exceptions ORDER BY id")
    return [dict(row) | {"details": json.loads(row["details"])} for row in rows]


def pay(connection, order_number, amount, code="REC-LATE"):
    connection.execute(
        "INSERT INTO payments"
        " (receipt_code, order_number, source_file_id, amount_cents, paid_on)"
        " SELECT ?, ?, id, ?, '2026-01-06' FROM source_files",
        (code, order_number, amount),
    )


@pytest.mark.parametrize(
    ("deliveries", "payments", "expected"),
    [
        ([COMPLETE], [2500], []),
        ([], [2500], [("missing_delivery", "medium", {"total_cents": 2500})]),
        ([COMPLETE], [], [("missing_payment", "medium", {"total_cents": 2500})]),
        (
            [COMPLETE],
            [2000],
            [("amount_mismatch", "high", {"total_cents": 2500, "paid_cents": 2000})],
        ),
        (
            [{"A": 1, "B": 1, "C": 3}],
            [2500],
            [
                (
                    "quantity_mismatch",
                    "medium",
                    {
                        "items": [
                            {"sku": "A", "ordered": 2, "delivered": 1},
                            {"sku": "C", "ordered": 0, "delivered": 3},
                        ]
                    },
                )
            ],
        ),
    ],
)
def test_exception_explains_the_problem(
    connection, batch_id, add, deliveries, payments, expected
):
    add(deliveries, payments)

    reconcile(connection, RULES, batch_id)

    found = exceptions(connection)
    assert [
        (item["rule_code"], item["severity"], item["details"]) for item in found
    ] == expected
    assert all(item["reference_key"] == "PED-1" for item in found)
    assert all(item["batch_id"] == batch_id for item in found)


def test_order_can_have_more_than_one_problem(connection, batch_id, add):
    add([{"A": 1, "B": 1}], [])

    reconcile(connection, RULES, batch_id)

    assert {item["rule_code"] for item in exceptions(connection)} == {
        "quantity_mismatch",
        "missing_payment",
    }


def test_delivery_and_payment_without_order_are_found(connection, batch_id, add):
    add([COMPLETE], [2500])
    pay(connection, "PED-404", 900)
    connection.execute(
        "INSERT INTO deliveries"
        " (delivery_code, order_number, source_file_id, delivered_on)"
        " SELECT 'ENT-LOST', 'PED-404', id, '2026-01-06' FROM source_files"
    )

    counts = reconcile(connection, RULES, batch_id)

    assert (counts["matched"], counts["exceptions_open"]) == (1, 2)
    assert {
        (item["rule_code"], item["reference_key"]): item["details"]
        for item in exceptions(connection)
    } == {
        ("delivery_without_order", "ENT-LOST"): {"order_number": "PED-404"},
        ("payment_without_order", "REC-LATE"): {
            "order_number": "PED-404",
            "amount_cents": 900,
        },
    }


def test_running_again_does_not_duplicate(connection, batch_id, add):
    add([], [])
    reconcile(connection, RULES, batch_id)
    before = exceptions(connection)

    counts = reconcile(connection, RULES, batch_id)

    assert exceptions(connection) == before
    assert (counts["exceptions_opened"], counts["exceptions_open"]) == (0, 2)


def test_exception_is_resolved_and_opens_again_as_a_new_one(connection, batch_id, add):
    add([COMPLETE], [])
    opened = reconcile(connection, RULES, batch_id)
    pay(connection, "PED-1", 2500)
    resolved = reconcile(connection, RULES, batch_id)
    connection.execute("DELETE FROM payments")
    reopened = reconcile(connection, RULES, batch_id)

    names = ("exceptions_opened", "exceptions_resolved", "exceptions_open")
    assert [opened[name] for name in names] == [1, 0, 1]
    assert [resolved[name] for name in names] == [0, 1, 0]
    assert [reopened[name] for name in names] == [1, 0, 1]
    first, second = exceptions(connection)
    assert first["resolved_at"] is not None
    assert second["resolved_at"] is None


def test_open_exception_follows_the_data_and_the_rules(connection, batch_id, add):
    add([COMPLETE], [1000])
    reconcile(connection, RULES, batch_id)
    [before] = exceptions(connection)
    pay(connection, "PED-1", 500)
    calmer = replace(RULES, severity={**RULES.severity, "amount_mismatch": "low"})

    reconcile(connection, calmer, batch_id)

    [after] = exceptions(connection)
    assert after == before | {
        "severity": "low",
        "details": {"total_cents": 2500, "paid_cents": 1500},
    }
