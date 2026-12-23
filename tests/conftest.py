import csv
from datetime import date

import pytest

from concilia_sql import storage
from concilia_sql.db import connect, initialize
from concilia_sql.models import Delivery, DeliveryItem, Order, OrderItem, Payment
from concilia_sql.synthetic.deliveries import write_deliveries_xml

DAY = date(2026, 1, 5)


@pytest.fixture
def connection():
    connection = connect(":memory:")
    initialize(connection)
    yield connection
    connection.close()


@pytest.fixture
def batch_id(connection):
    cursor = connection.execute(
        "INSERT INTO batches (started_at, rules_sha256, status)"
        " VALUES ('2026-01-05T00:00:00+00:00', ?, 'running')",
        ("0" * 64,),
    )
    return cursor.lastrowid


@pytest.fixture
def add(connection, batch_id):
    """Save one order of 2 x A (R$ 10,00) and 1 x B (R$ 5,00), total R$ 25,00."""
    source_file_id = connection.execute(
        "INSERT INTO source_files"
        " (batch_id, file_name, file_type, sha256, status, received_at)"
        " VALUES (?, 'test.csv', 'csv', ?, 'accepted', '2026-01-05T00:00:00+00:00')",
        (batch_id, "0" * 64),
    ).lastrowid

    def save(deliveries=(), payments=(), number="PED-1", prices=(1000, 500)):
        items = (OrderItem("A", 2, prices[0]), OrderItem("B", 1, prices[1]))
        order = Order(number, DAY, "CLI-1", "Cliente Fictício", items)
        storage.save_orders(connection, [order], source_file_id)
        storage.save_deliveries(
            connection,
            [
                Delivery(
                    f"{number}-E{index}",
                    number,
                    DAY,
                    tuple(DeliveryItem(*item) for item in delivery.items()),
                )
                for index, delivery in enumerate(deliveries)
            ],
            source_file_id,
        )
        storage.save_payments(
            connection,
            [
                Payment(f"{number}-R{index}", number, DAY, amount)
                for index, amount in enumerate(payments)
            ],
            source_file_id,
        )

    return save


@pytest.fixture
def malicious_files(tmp_path):
    """Valid files with texts that try to become tags or formulas."""
    order = '"><img src=x onerror=alert(1)>'
    customer = "<script>alert('x')</script>&amp;$rows"
    sku = '=HYPERLINK("http://example.invalid";"clique")'
    orders = tmp_path / "orders.csv"
    with orders.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            "order_number ordered_on customer_code customer_name sku quantity"
            " unit_price".split()
        )
        writer.writerow([order, "2026-01-05", "CLI-1", customer, sku, 2, "10.00"])
        writer.writerow(["+1+1", "2026-01-05", "CLI-2", "@SUM(A1)", "A", 1, "1.00"])
    deliveries = tmp_path / "deliveries.xml"
    items = (DeliveryItem("OTHER", 1),)
    write_deliveries_xml(
        [Delivery("-2+3", order, date(2026, 1, 6), items)], deliveries
    )
    return order, customer, (orders, deliveries)
