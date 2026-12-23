"""Input files for the tests: one order for each situation that can happen."""

import csv
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from fpdf import FPDF

from concilia_sql.labels import format_brl
from concilia_sql.models import Delivery, DeliveryItem, Order, OrderItem, Payment
from concilia_sql.parsers.csv_orders import REQUIRED_COLUMNS

DAY = date(2026, 1, 5)
# Every order has 2 x A (R$ 10,00) and 1 x B (R$ 5,00), total R$ 25,00.
ITEMS = (OrderItem("A", 2, 1000), OrderItem("B", 1, 500))
COMPLETE = {"A": 2, "B": 1}


@dataclass(frozen=True)
class Case:
    deliveries: tuple[dict[str, int], ...]
    payments: tuple[int, ...]
    status: str
    rules: tuple[str, ...] = ()


CASES = (
    Case((COMPLETE,), (2500,), "matched"),
    Case(({"A": 1, "B": 1}, {"A": 1}), (1000, 1500), "matched"),
    Case(({"A": 1, "B": 1},), (2500,), "divergent", ("quantity_mismatch",)),
    Case((COMPLETE | {"C": 1},), (2500,), "divergent", ("quantity_mismatch",)),
    Case((COMPLETE,), (2000,), "divergent", ("amount_mismatch",)),
    Case(
        (COMPLETE,), (2500, 2500), "divergent", ("amount_mismatch", "duplicate_payment")
    ),
    Case((), (2500,), "pending", ("missing_delivery",)),
    Case((COMPLETE,), (), "pending", ("missing_payment",)),
)


def numbered_cases(rounds: int = 1) -> dict[str, Case]:
    """Every case, once per round, by order number."""
    return {f"PED-{i:03d}": case for i, case in enumerate(CASES * rounds, 1)}


def make_orders(rounds: int = 1) -> list[Order]:
    return [
        Order(number, DAY, "CLI-1", "Cliente 1", ITEMS)
        for number in numbered_cases(rounds)
    ]


def write_input_files(folder: Path, rounds: int = 1) -> list[Path]:
    """Write the three files; each round also has records of an unknown order."""
    deliveries, payments = [], []
    unknown = {
        f"PED-9{i:03d}": Case((COMPLETE,), (900,), "") for i in range(1, rounds + 1)
    }
    for number, case in (numbered_cases(rounds) | unknown).items():
        for index, quantities in enumerate(case.deliveries, 1):
            items = tuple(DeliveryItem(*item) for item in quantities.items())
            deliveries.append(Delivery(f"{number}-E{index}", number, DAY, items))
        for index, amount in enumerate(case.payments, 1):
            payments.append(Payment(f"{number}-R{index}", number, DAY, amount))

    folder.mkdir(parents=True, exist_ok=True)
    paths = [
        folder / name for name in ("orders.csv", "deliveries.xml", "payments.pdf")
    ]
    write_orders_csv(make_orders(rounds), paths[0])
    write_deliveries_xml(deliveries, paths[1])
    write_payments_pdf(payments, paths[2])
    return paths


def write_orders_csv(orders: Iterable[Order], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(REQUIRED_COLUMNS)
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
                        f"{item.unit_price_cents / 100:.2f}",
                    )
                )


def write_deliveries_xml(deliveries: Iterable[Delivery], path: Path) -> None:
    root = ET.Element("deliveries")
    for delivery in deliveries:
        node = ET.SubElement(root, "delivery", code=delivery.delivery_code)
        ET.SubElement(node, "order_number").text = delivery.order_number
        ET.SubElement(node, "delivered_on").text = delivery.delivered_on.isoformat()
        items = ET.SubElement(node, "items")
        for item in delivery.items:
            ET.SubElement(items, "item", sku=item.sku, quantity=str(item.quantity))
    path.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))


def write_payments_pdf(payments: Iterable[Payment], path: Path) -> None:
    """One receipt per page, with dates and amounts in Brazilian format."""
    pdf = FPDF()
    pdf.set_font("Helvetica")
    for payment in payments:
        pdf.add_page()
        for line in (
            "Comprovante de pagamento",
            f"Código: {payment.receipt_code}",
            f"Pedido: {payment.order_number}",
            f"Data: {payment.paid_on:%d/%m/%Y}",
            f"Valor: {format_brl(payment.amount_cents)}",
        ):
            pdf.cell(h=9, text=line, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(path))
