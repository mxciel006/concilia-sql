"""Records shared by the parsers, the database and the synthetic data."""

from dataclasses import dataclass
from datetime import date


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
