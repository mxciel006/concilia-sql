from datetime import UTC, datetime, timedelta, timezone
from importlib.resources import files

import pytest

from concilia_sql.exceptions import CREATE_DETECTED
from concilia_sql.reports import exception_ranking, match_rate, pending_age

NOW = datetime(2026, 1, 20, 12, tzinfo=UTC)


@pytest.fixture
def add_exceptions(connection, batch_id):
    """Save exceptions as (rule code, days before NOW, already resolved)."""

    def save(*items):
        for key, (rule_code, days, resolved) in enumerate(items):
            detected_at = (NOW - timedelta(days=days)).isoformat()
            connection.execute(
                "INSERT INTO exceptions"
                " (batch_id, rule_code, reference_key, severity, details,"
                " detected_at, resolved_at)"
                " VALUES (?, ?, ?, 'high', '{}', ?, ?)",
                (
                    batch_id,
                    rule_code,
                    f"KEY-{key}",
                    detected_at,
                    NOW.isoformat() if resolved else None,
                ),
            )

    return save


def test_ranking_orders_the_rules_and_accumulates(connection, add_exceptions):
    add_exceptions(
        *[("missing_payment", 1, False)] * 4,
        *[("missing_payment", 1, True)] * 1,
        *[("amount_mismatch", 1, False)] * 2,
        *[("missing_delivery", 1, True)] * 2,
        ("duplicate_payment", 1, False),
    )

    rows = [tuple(row.values()) for row in exception_ranking(connection)]

    # Rules with the same number of problems share the position.
    assert rows == [
        (1, "missing_payment", 5, 4, 50.0),
        (2, "amount_mismatch", 2, 2, 70.0),
        (2, "missing_delivery", 2, 0, 90.0),
        (4, "duplicate_payment", 1, 1, 100.0),
    ]


def test_match_rate_compares_with_the_previous_batch(connection, batch_id, add):
    for number in ("PED-1", "PED-2", "PED-3"):
        add(number=number)
    second_batch = connection.execute(
        "INSERT INTO batches (started_at, rules_sha256, status)"
        " VALUES ('2026-01-06T00:00:00+00:00', ?, 'running')",
        ("0" * 64,),
    ).lastrowid
    statuses = {
        batch_id: ("matched", "pending", "divergent"),
        second_batch: ("matched", "matched", "divergent"),
    }
    for batch, values in statuses.items():
        for order_id, status in enumerate(values, 1):
            connection.execute(
                "INSERT INTO reconciliation_results VALUES (?, ?, ?)",
                (batch, order_id, status),
            )

    assert [tuple(row.values()) for row in match_rate(connection)] == [
        (batch_id, 3, 33.3, None),
        (second_batch, 3, 66.7, 33.4),
    ]


def test_pending_age_groups_only_open_exceptions(connection, add_exceptions):
    days_open = (0, 2, 3, 7, 8, 30)
    add_exceptions(
        *[("missing_payment", days, False) for days in days_open],
        ("missing_payment", 5, True),
    )

    assert [tuple(row.values()) for row in pending_age(connection, NOW)] == [
        ("0-2", 2, 1.0),
        ("3-7", 2, 5.0),
        ("8+", 2, 19.0),
    ]


def test_pending_age_counts_calendar_days_in_utc(connection, add_exceptions):
    add_exceptions(("missing_payment", 2, False))
    # January 20th, 23:30 in São Paulo is already the 21st in UTC.
    late = datetime(2026, 1, 20, 23, 30, tzinfo=timezone(timedelta(hours=-3)))

    [row] = pending_age(connection, late)

    assert (row["days_open"], row["average_days"]) == ("3-7", 3.0)


def test_pending_age_needs_a_time_zone(connection):
    with pytest.raises(ValueError, match="time zone"):
        pending_age(connection, datetime(2026, 1, 20))


def test_reports_of_an_empty_database_are_empty(connection):
    assert exception_ranking(connection) == []
    assert match_rate(connection) == []
    assert pending_age(connection, NOW) == []


@pytest.mark.parametrize(
    ("name", "index"),
    [
        ("reconcile.sql", "ix_deliveries_order_number"),
        ("reconcile.sql", "ix_payments_order_number"),
        ("duplicate_payments.sql", "ix_payments_order_number"),
        ("reports/pending_age.sql", "ux_exceptions_open"),
    ],
)
def test_query_uses_the_index(connection, name, index):
    connection.execute(CREATE_DETECTED)
    query = files("concilia_sql").joinpath("sql", *name.split("/")).read_text("utf-8")
    parameters = {
        "batch_id": 1,
        "amount_tolerance_cents": 5,
        "duplicate_window_days": 3,
        "as_of": NOW.isoformat(),
    }

    plan = connection.execute(f"EXPLAIN QUERY PLAN {query}", parameters)

    assert any(index in row["detail"] for row in plan)
