import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from concilia_sql.ingest import ingest_file
from concilia_sql.reconcile import reconcile
from concilia_sql.rules import load_rules
from concilia_sql.synthetic.orders import generate_orders, write_orders_csv
from concilia_sql.synthetic.payments import generate_payments, write_payments_pdf

RULES = load_rules(Path(__file__).parent.parent / "config" / "rules.toml")
COMPLETE = {"A": 2, "B": 1}


def pay(connection, *payments, order_number="PED-1"):
    """Save payments as (receipt code, days after January 5th, amount)."""
    for code, days, amount in payments:
        connection.execute(
            "INSERT INTO payments"
            " (receipt_code, order_number, source_file_id, amount_cents, paid_on)"
            " SELECT ?, ?, id, ?, ? FROM source_files",
            (
                code,
                order_number,
                amount,
                (date(2026, 1, 5) + timedelta(days=days)).isoformat(),
            ),
        )


def duplicates(connection):
    rows = connection.execute(
        "SELECT reference_key, details FROM exceptions"
        " WHERE rule_code = 'duplicate_payment' AND resolved_at IS NULL"
        " ORDER BY reference_key"
    )
    return {row["reference_key"]: json.loads(row["details"]) for row in rows}


def test_repeated_payment_points_to_the_previous_one(connection, batch_id, add):
    add([COMPLETE])
    pay(connection, ("REC-1", 0, 2500), ("REC-2", 2, 2500))

    reconcile(connection, RULES, batch_id)

    assert duplicates(connection) == {
        "REC-2": {
            "order_number": "PED-1",
            "amount_cents": 2500,
            "previous_receipt": "REC-1",
            "days_apart": 2,
        }
    }


@pytest.mark.parametrize(
    ("days", "found"), [(0, True), (3, True), (4, False), (30, False)]
)
def test_window_comes_from_the_rules(connection, batch_id, add, days, found):
    assert RULES.duplicate_window_days == 3
    add([COMPLETE])
    pay(connection, ("REC-1", 0, 2500), ("REC-2", days, 2500))

    reconcile(connection, RULES, batch_id)

    assert bool(duplicates(connection)) is found


@pytest.mark.parametrize(
    "payments",
    [
        pytest.param([("REC-1", 0, 1250), ("REC-2", 1, 1250)], id="equal parts"),
        pytest.param([("REC-1", 0, 1000), ("REC-2", 1, 1500)], id="different parts"),
        pytest.param([("REC-1", 0, 1000), ("REC-2", 1, 1000)], id="still unpaid"),
    ],
)
def test_installments_are_not_duplicates(connection, batch_id, add, payments):
    add([COMPLETE])
    pay(connection, *payments)

    reconcile(connection, RULES, batch_id)

    assert duplicates(connection) == {}


def test_every_extra_repetition_is_found(connection, batch_id, add):
    add([COMPLETE])
    pay(connection, *[(f"REC-{day}", day, 2500) for day in (1, 2, 3)])

    reconcile(connection, RULES, batch_id)

    assert {
        code: details["previous_receipt"]
        for code, details in duplicates(connection).items()
    } == {"REC-2": "REC-1", "REC-3": "REC-2"}


def test_same_amount_in_other_orders_is_not_a_duplicate(connection, batch_id, add):
    add([COMPLETE], [2500])
    pay(connection, ("REC-1", 0, 2500), order_number="PED-404")

    reconcile(connection, RULES, batch_id)

    assert duplicates(connection) == {}


def test_repetition_for_an_unknown_order_is_found(connection, batch_id, add):
    add([COMPLETE], [2500])
    pay(connection, ("REC-1", 0, 900), ("REC-2", 1, 900), order_number="PED-404")

    reconcile(connection, RULES, batch_id)

    assert set(duplicates(connection)) == {"REC-2"}


def test_smaller_window_resolves_the_exception(connection, batch_id, add):
    add([COMPLETE])
    pay(connection, ("REC-1", 0, 2500), ("REC-2", 2, 2500))
    reconcile(connection, RULES, batch_id)

    stricter = replace(RULES, duplicate_window_days=1)
    counts = reconcile(connection, stricter, batch_id)

    assert duplicates(connection) == {}
    assert counts["exceptions_resolved"] == 1


@pytest.mark.parametrize("seed", [1, 7, 42])
def test_only_planted_repetitions_are_found(connection, batch_id, tmp_path, seed):
    orders = generate_orders(count=100, seed=seed)
    payments, problems = generate_payments(orders, seed=seed)
    write_orders_csv(orders, tmp_path / "orders.csv")
    write_payments_pdf(payments, tmp_path / "payments.pdf")
    for name in ("orders.csv", "payments.pdf"):
        assert ingest_file(connection, tmp_path / name, batch_id).status == "accepted"

    reconcile(connection, RULES, batch_id)

    found = [details["order_number"] for details in duplicates(connection).values()]
    planted = [
        order_number
        for order_number, problem in problems.items()
        if problem == "duplicate_payment"
    ]
    assert planted
    assert sorted(found) == sorted(planted)
