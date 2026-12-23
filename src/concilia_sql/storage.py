"""Write parsed records to the database and find the ones already there.

These functions do not open a transaction: the caller groups them with the
registration of the source file, so both are saved or neither is.
"""

import sqlite3
from collections.abc import Iterable

from concilia_sql.models import Delivery, Order, Payment

FIND_ORDER = (
    "SELECT f.file_name FROM orders AS r"
    " JOIN source_files AS f ON f.id = r.source_file_id"
    " WHERE r.order_number = ?"
)
FIND_DELIVERY = (
    "SELECT f.file_name FROM deliveries AS r"
    " JOIN source_files AS f ON f.id = r.source_file_id"
    " WHERE r.delivery_code = ?"
)
FIND_PAYMENT = (
    "SELECT f.file_name FROM payments AS r"
    " JOIN source_files AS f ON f.id = r.source_file_id"
    " WHERE r.receipt_code = ?"
)


def find_stored(
    connection: sqlite3.Connection, query: str, keys: Iterable[str]
) -> dict[str, str]:
    """Return the keys already stored, each with the file it came from."""
    stored = {}
    for key in keys:
        row = connection.execute(query, (key,)).fetchone()
        if row:
            stored[key] = row["file_name"]
    return stored


def save_orders(
    connection: sqlite3.Connection, orders: Iterable[Order], source_file_id: int
) -> None:
    for order in orders:
        # A known customer keeps its id; the newest name replaces the old one.
        customer_id = connection.execute(
            "INSERT INTO customers (code, name) VALUES (?, ?)"
            " ON CONFLICT (code) DO UPDATE SET name = excluded.name"
            " RETURNING id",
            (order.customer_code, order.customer_name),
        ).fetchone()["id"]
        order_id = connection.execute(
            "INSERT INTO orders"
            " (order_number, customer_id, source_file_id, ordered_on)"
            " VALUES (?, ?, ?, ?)",
            (
                order.order_number,
                customer_id,
                source_file_id,
                order.ordered_on.isoformat(),
            ),
        ).lastrowid
        connection.executemany(
            "INSERT INTO order_items (order_id, sku, quantity, unit_price_cents)"
            " VALUES (?, ?, ?, ?)",
            [
                (order_id, item.sku, item.quantity, item.unit_price_cents)
                for item in order.items
            ],
        )


def save_deliveries(
    connection: sqlite3.Connection, deliveries: Iterable[Delivery], source_file_id: int
) -> None:
    for delivery in deliveries:
        delivery_id = connection.execute(
            "INSERT INTO deliveries"
            " (delivery_code, order_number, source_file_id, delivered_on)"
            " VALUES (?, ?, ?, ?)",
            (
                delivery.delivery_code,
                delivery.order_number,
                source_file_id,
                delivery.delivered_on.isoformat(),
            ),
        ).lastrowid
        connection.executemany(
            "INSERT INTO delivery_items (delivery_id, sku, quantity) VALUES (?, ?, ?)",
            [(delivery_id, item.sku, item.quantity) for item in delivery.items],
        )


def save_payments(
    connection: sqlite3.Connection, payments: Iterable[Payment], source_file_id: int
) -> None:
    connection.executemany(
        "INSERT INTO payments"
        " (receipt_code, order_number, source_file_id, amount_cents, paid_on)"
        " VALUES (?, ?, ?, ?, ?)",
        [
            (
                payment.receipt_code,
                payment.order_number,
                source_file_id,
                payment.amount_cents,
                payment.paid_on.isoformat(),
            )
            for payment in payments
        ],
    )
