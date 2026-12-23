import json
from pathlib import Path

import pytest

from concilia_sql.ingest import ingest_file
from concilia_sql.reconcile import reconcile
from concilia_sql.rules import load_rules
from input_files import COMPLETE, numbered_cases, write_input_files

RULES = load_rules(Path(__file__).parent.parent / "config" / "rules.toml")


def statuses(connection, batch_id):
    rows = connection.execute(
        "SELECT o.order_number, r.status FROM reconciliation_results AS r"
        " JOIN orders AS o ON o.id = r.order_id WHERE r.batch_id = ?",
        (batch_id,),
    )
    return {row["order_number"]: row["status"] for row in rows}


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


def test_files_with_every_case_are_reconciled(connection, batch_id, tmp_path):
    for path in write_input_files(tmp_path):
        assert ingest_file(connection, path, batch_id).status == "accepted"

    reconcile(connection, RULES, batch_id)

    cases = numbered_cases()
    assert statuses(connection, batch_id) == {
        number: case.status for number, case in cases.items()
    }
    rows = connection.execute("SELECT rule_code, reference_key FROM exceptions")
    assert sorted(tuple(row) for row in rows) == sorted(
        [
            (rule, f"{number}-R2" if rule == "duplicate_payment" else number)
            for number, case in cases.items()
            for rule in case.rules
        ]
        + [("delivery_without_order", "PED-9001-E1")]
        + [("payment_without_order", "PED-9001-R1")]
    )
