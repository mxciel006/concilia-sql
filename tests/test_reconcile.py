import json
from pathlib import Path

import pytest

from concilia_sql.ingest import ingest_file
from concilia_sql.reconcile import reconcile
from concilia_sql.rules import load_rules
from concilia_sql.synthetic.deliveries import generate_deliveries, write_deliveries_xml
from concilia_sql.synthetic.orders import generate_orders, write_orders_csv
from concilia_sql.synthetic.payments import generate_payments, write_payments_pdf

RULES = load_rules(Path(__file__).parent.parent / "config" / "rules.toml")


def statuses(connection, batch_id):
    rows = connection.execute(
        "SELECT o.order_number, r.status FROM reconciliation_results AS r"
        " JOIN orders AS o ON o.id = r.order_id WHERE r.batch_id = ?",
        (batch_id,),
    )
    return {row["order_number"]: row["status"] for row in rows}


COMPLETE = {"A": 2, "B": 1}


@pytest.mark.parametrize(
    ("deliveries", "payments", "status"),
    [
        pytest.param([COMPLETE], [2500], "matched", id="one of each"),
        pytest.param(
            [{"A": 1, "B": 1}, {"A": 1}], [1000, 1500], "matched", id="two of each"
        ),
        pytest.param([{"A": 1, "B": 1}], [2500], "divergent", id="missing quantity"),
        pytest.param([{"A": 3, "B": 1}], [2500], "divergent", id="extra quantity"),
        pytest.param([{"A": 2}], [2500], "divergent", id="missing item"),
        pytest.param([COMPLETE | {"C": 1}], [2500], "divergent", id="unordered item"),
        pytest.param([COMPLETE], [2500, 2500], "divergent", id="paid twice"),
        pytest.param([], [2500], "pending", id="not delivered"),
        pytest.param([COMPLETE], [], "pending", id="not paid"),
        pytest.param([], [], "pending", id="order only"),
    ],
)
def test_each_scenario_has_the_right_status(
    connection, batch_id, add, deliveries, payments, status
):
    add(deliveries, payments)

    reconcile(connection, RULES, batch_id)

    assert statuses(connection, batch_id) == {"PED-1": status}


@pytest.mark.parametrize(
    ("paid", "status"),
    [
        (2494, "divergent"),
        (2495, "matched"),
        (2505, "matched"),
        (2506, "divergent"),
    ],
)
def test_amount_tolerance_comes_from_the_rules(
    connection, batch_id, add, paid, status
):
    assert RULES.amount_tolerance_cents == 5
    add([COMPLETE], [paid])

    reconcile(connection, RULES, batch_id)

    assert statuses(connection, batch_id) == {"PED-1": status}


def test_free_order_does_not_wait_for_a_payment(connection, batch_id, add):
    add([COMPLETE], [], prices=(0, 0))

    assert reconcile(connection, RULES, batch_id)["matched"] == 1


def test_running_again_updates_the_same_batch(connection, batch_id, add):
    add([COMPLETE], [])
    first = reconcile(connection, RULES, batch_id)
    connection.execute(
        "INSERT INTO payments"
        " (receipt_code, order_number, source_file_id, amount_cents, paid_on)"
        " SELECT 'REC-LATE', 'PED-1', id, 2500, '2026-01-06' FROM source_files"
    )
    second = reconcile(connection, RULES, batch_id)

    assert (first["matched"], first["pending"]) == (0, 1)
    assert (second["matched"], second["pending"]) == (1, 0)


def test_reconciliation_is_audited_with_its_counts(connection, batch_id, add):
    add([COMPLETE], [2500])
    counts = reconcile(connection, RULES, batch_id)

    event = connection.execute("SELECT * FROM audit_log").fetchone()
    assert (event["event"], event["batch_id"]) == ("reconciliation_completed", batch_id)
    assert json.loads(event["details"]) == {"rules_sha256": RULES.sha256, **counts}


@pytest.mark.parametrize("seed", [1, 7, 42])
def test_every_planted_problem_is_found(connection, batch_id, tmp_path, seed):
    orders = generate_orders(count=100, seed=seed)
    deliveries, delivery_problems = generate_deliveries(orders, seed=seed)
    payments, payment_problems = generate_payments(orders, seed=seed)
    write_orders_csv(orders, tmp_path / "orders.csv")
    write_deliveries_xml(deliveries, tmp_path / "deliveries.xml")
    write_payments_pdf(payments, tmp_path / "payments.pdf")
    for path in sorted(tmp_path.iterdir()):
        assert ingest_file(connection, path, batch_id).status == "accepted"

    reconcile(connection, RULES, batch_id)

    expected = {}
    for order in orders:
        number = order.order_number
        problems = {delivery_problems.get(number), payment_problems.get(number)}
        if problems & {"missing_delivery", "unknown_order", "missing_payment"}:
            expected[number] = "pending"
        elif problems != {None}:
            expected[number] = "divergent"
        else:
            expected[number] = "matched"
    assert statuses(connection, batch_id) == expected
