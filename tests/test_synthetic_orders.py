import csv
import hashlib
import random

import pytest

from concilia_sql.synthetic.orders import (
    CSV_COLUMNS,
    generate_orders,
    write_orders_csv,
)


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_same_seed_writes_identical_files(tmp_path):
    first, second = tmp_path / "first.csv", tmp_path / "second.csv"

    write_orders_csv(generate_orders(count=50, seed=42), first)
    random.random()  # other uses of the random module must not interfere
    write_orders_csv(generate_orders(count=50, seed=42), second)

    assert first.read_bytes() == second.read_bytes()


def test_file_is_the_same_on_every_system_and_python_version(tmp_path):
    path = tmp_path / "orders.csv"

    write_orders_csv(generate_orders(count=50, seed=42), path)

    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "bad350eae1c127fb8666e08d72b4b3cb4dd5dacb38feebe0dd8111ae52cd9ad5"
    )


def test_different_seeds_create_different_orders():
    assert generate_orders(count=50, seed=1) != generate_orders(count=50, seed=2)


def test_csv_has_one_line_per_item_with_the_order_values(tmp_path):
    orders = generate_orders(count=50, seed=42)
    path = tmp_path / "orders.csv"

    write_orders_csv(orders, path)

    rows = read_rows(path)
    assert tuple(rows[0]) == CSV_COLUMNS
    assert [
        (
            row["order_number"],
            row["ordered_on"],
            row["customer_code"],
            row["customer_name"],
            row["sku"],
            int(row["quantity"]),
            row["unit_price"],
        )
        for row in rows
    ] == [
        (
            order.order_number,
            order.ordered_on.isoformat(),
            order.customer_code,
            order.customer_name,
            item.sku,
            item.quantity,
            f"{item.unit_price_cents / 100:.2f}",
        )
        for order in orders
        for item in order.items
    ]


def test_orders_respect_the_database_rules():
    orders = generate_orders(count=200, seed=7)

    assert len({order.order_number for order in orders}) == 200
    for order in orders:
        skus = [item.sku for item in order.items]
        assert skus and len(skus) == len(set(skus))
        assert all(item.quantity > 0 for item in order.items)


@pytest.mark.parametrize("count", [0, -1])
def test_count_must_be_positive(count):
    with pytest.raises(ValueError, match="at least 1"):
        generate_orders(count=count, seed=42)
