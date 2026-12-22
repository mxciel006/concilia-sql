"""Fictional deliveries in XML, with known problems on purpose."""

import random
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from concilia_sql.models import Order
from concilia_sql.synthetic.orders import PRODUCTS

ANOMALIES = (
    "missing_delivery",
    "missing_quantity",
    "extra_quantity",
    "unordered_item",
    "unknown_order",
)

# One order in five has a problem; one correct order in four has two deliveries.
ORDERS_PER_ANOMALY = 5
SPLIT_CHANCE = 0.25


@dataclass(frozen=True)
class DeliveryItem:
    sku: str
    quantity: int


@dataclass(frozen=True)
class Delivery:
    delivery_code: str
    order_number: str
    delivered_on: date
    items: tuple[DeliveryItem, ...]


def generate_deliveries(
    orders: Sequence[Order], seed: int
) -> tuple[list[Delivery], dict[str, str]]:
    """Create the deliveries and the problem planted in each affected order.

    The second value maps the order number to one of ANOMALIES, so tests can
    compare what the reconciliation finds with what was really planted.
    """
    rng = random.Random(seed)
    anomalies = _choose_anomalies(rng, orders)

    shipments: list[tuple[date, str, dict[str, int]]] = []
    for order in orders:
        shipments.extend(_ship(rng, order, anomalies.get(order.order_number)))
    shipments.sort(key=lambda shipment: shipment[:2])

    deliveries = [
        Delivery(
            delivery_code=f"ENT-{number:05d}",
            order_number=order_number,
            delivered_on=delivered_on,
            items=tuple(DeliveryItem(*item) for item in sorted(quantities.items())),
        )
        for number, (delivered_on, order_number, quantities) in enumerate(shipments, 1)
    ]
    return deliveries, anomalies


def _choose_anomalies(rng: random.Random, orders: Sequence[Order]) -> dict[str, str]:
    # With a single unit, a missing quantity would be a missing delivery.
    candidates = [
        order.order_number
        for order in orders
        if sum(item.quantity for item in order.items) > 1
    ]
    total = min(len(orders) // ORDERS_PER_ANOMALY, len(candidates))
    chosen = rng.sample(candidates, total)
    return {
        order_number: ANOMALIES[index % len(ANOMALIES)]
        for index, order_number in enumerate(chosen)
    }


def _ship(
    rng: random.Random, order: Order, anomaly: str | None
) -> list[tuple[date, str, dict[str, int]]]:
    """Return the date, order number and quantities of each delivery."""
    order_number = order.order_number
    delivered_on = order.ordered_on + timedelta(days=rng.randint(1, 7))
    quantities = {item.sku: item.quantity for item in order.items}

    match anomaly:
        case None:
            if rng.random() < SPLIT_CHANCE:
                return _split(rng, order_number, delivered_on, quantities)
        case "missing_delivery":
            return []
        case "missing_quantity":
            sku = max(quantities, key=quantities.__getitem__)
            quantities[sku] -= rng.randint(1, max(1, quantities[sku] - 1))
            if quantities[sku] == 0:
                del quantities[sku]
        case "extra_quantity":
            quantities[rng.choice(list(quantities))] += rng.randint(1, 3)
        case "unordered_item":
            others = [sku for sku, _ in PRODUCTS if sku not in quantities]
            quantities[rng.choice(others)] = rng.randint(1, 3)
        case "unknown_order":
            # A typing error: the goods arrive under a number that does not exist.
            order_number = order_number.replace("PED-", "PED-9")
    return [(delivered_on, order_number, quantities)]


def _split(
    rng: random.Random, order_number: str, first_day: date, quantities: dict[str, int]
) -> list[tuple[date, str, dict[str, int]]]:
    second = {sku: total // 2 for sku, total in quantities.items() if total > 1}
    first = {sku: total - second.get(sku, 0) for sku, total in quantities.items()}
    second_day = first_day + timedelta(days=rng.randint(1, 5))
    shipments = [(first_day, order_number, first)]
    if second:
        shipments.append((second_day, order_number, second))
    return shipments


def write_deliveries_xml(deliveries: Iterable[Delivery], path: Path) -> None:
    """Write all deliveries to one file, with the same bytes on any system."""
    root = ET.Element("deliveries")
    for delivery in deliveries:
        node = ET.SubElement(root, "delivery", code=delivery.delivery_code)
        ET.SubElement(node, "order_number").text = delivery.order_number
        ET.SubElement(node, "delivered_on").text = delivery.delivered_on.isoformat()
        items = ET.SubElement(node, "items")
        for item in delivery.items:
            ET.SubElement(items, "item", sku=item.sku, quantity=str(item.quantity))
    ET.indent(root)
    # Bytes, because text mode would change the line endings on Windows.
    path.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n")
