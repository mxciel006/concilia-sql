"""Fictional orders in CSV, always identical for the same seed."""

import csv
import random
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

CSV_COLUMNS = (
    "order_number",
    "ordered_on",
    "customer_code",
    "customer_name",
    "sku",
    "quantity",
    "unit_price",
)

# A fixed date: using today's date would change the files every day.
FIRST_DAY = date(2026, 1, 5)
PERIOD_DAYS = 30

CUSTOMERS = tuple(
    (f"CLI-{number:03d}", f"Cliente Fictício {number:03d}") for number in range(1, 9)
)

# SKU and unit price in cents.
PRODUCTS = (
    ("SKU-001", 1990),
    ("SKU-002", 4550),
    ("SKU-003", 899),
    ("SKU-004", 12000),
    ("SKU-005", 3475),
    ("SKU-006", 25990),
    ("SKU-007", 605),
    ("SKU-008", 7825),
)


@dataclass(frozen=True)
class OrderItem:
    sku: str
    quantity: int
    unit_price_cents: int


@dataclass(frozen=True)
class Order:
    order_number: str
    ordered_on: date
    customer_code: str
    customer_name: str
    items: tuple[OrderItem, ...]


def generate_orders(count: int, seed: int) -> list[Order]:
    """Create fictional orders; the same count and seed give the same orders."""
    if count < 1:
        raise ValueError("count must be at least 1")

    # A private generator is not affected by other uses of the random module.
    rng = random.Random(seed)
    days = sorted(rng.randrange(PERIOD_DAYS) for _ in range(count))
    return [_generate_order(rng, number, day) for number, day in enumerate(days, 1)]


def _generate_order(rng: random.Random, number: int, day: int) -> Order:
    customer_code, customer_name = rng.choice(CUSTOMERS)
    products = sorted(rng.sample(PRODUCTS, rng.randint(1, 4)))
    return Order(
        order_number=f"PED-{number:05d}",
        ordered_on=FIRST_DAY + timedelta(days=day),
        customer_code=customer_code,
        customer_name=customer_name,
        items=tuple(
            OrderItem(sku, rng.randint(1, 10), price) for sku, price in products
        ),
    )


def write_orders_csv(orders: Iterable[Order], path: Path) -> None:
    """Write one line per order item, with the same bytes on any system."""
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(CSV_COLUMNS)
        for order in orders:
            for item in order.items:
                writer.writerow(
                    (
                        order.order_number,
                        order.ordered_on.isoformat(),
                        order.customer_code,
                        order.customer_name,
                        item.sku,
                        item.quantity,
                        _format_cents(item.unit_price_cents),
                    )
                )


def _format_cents(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"
