"""Fictional payment receipts in PDF, with known problems on purpose."""

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from fpdf import FPDF

from concilia_sql.synthetic.orders import Order

ANOMALIES = ("missing_payment", "wrong_amount", "duplicate_payment")

# One order in five has a problem; one correct order in four pays in two parts.
ORDERS_PER_ANOMALY = 5
INSTALLMENT_CHANCE = 0.25

# A fixed date: the current time would change the file on every run.
PDF_CREATED_AT = datetime(2026, 1, 5, tzinfo=UTC)


@dataclass(frozen=True)
class Payment:
    receipt_code: str
    order_number: str
    paid_on: date
    amount_cents: int


def generate_payments(
    orders: Sequence[Order], seed: int
) -> tuple[list[Payment], dict[str, str]]:
    """Create the payments and the problem planted in each affected order.

    The second value maps the order number to one of ANOMALIES.
    """
    # The prefix keeps the same seed from picking the same orders as deliveries.
    rng = random.Random(f"payments-{seed}")
    chosen = rng.sample(orders, len(orders) // ORDERS_PER_ANOMALY)
    anomalies = {
        order.order_number: ANOMALIES[index % len(ANOMALIES)]
        for index, order in enumerate(chosen)
    }

    entries: list[tuple[date, str, int]] = []
    for order in orders:
        entries.extend(
            (paid_on, order.order_number, amount)
            for paid_on, amount in _pay(rng, order, anomalies.get(order.order_number))
        )
    entries.sort()

    payments = [
        Payment(f"REC-{number:05d}", order_number, paid_on, amount)
        for number, (paid_on, order_number, amount) in enumerate(entries, 1)
    ]
    return payments, anomalies


def _pay(
    rng: random.Random, order: Order, anomaly: str | None
) -> list[tuple[date, int]]:
    """Return the date and amount of each payment."""
    total = sum(item.quantity * item.unit_price_cents for item in order.items)
    paid_on = order.ordered_on + timedelta(days=rng.randint(0, 10))

    match anomaly:
        case None:
            if rng.random() < INSTALLMENT_CHANCE:
                # Different amounts, so installments do not look like a repetition.
                first = total * 40 // 100
                second_day = paid_on + timedelta(days=rng.randint(15, 30))
                return [(paid_on, first), (second_day, total - first)]
        case "missing_payment":
            return []
        case "wrong_amount":
            total += rng.choice((-1, 1)) * rng.randint(100, 500)
        case "duplicate_payment":
            repeated_on = paid_on + timedelta(days=rng.randint(0, 2))
            return [(paid_on, total), (repeated_on, total)]
    return [(paid_on, total)]


def write_payments_pdf(payments: Iterable[Payment], path: Path) -> None:
    """Write one page per receipt, with dates and amounts in Brazilian format."""
    pdf = FPDF()
    pdf.set_creation_date(PDF_CREATED_AT)
    for payment in payments:
        pdf.add_page()
        pdf.set_font("Helvetica", style="B", size=14)
        _write_line(pdf, "Comprovante de pagamento")
        pdf.set_font("Helvetica", size=11)
        _write_line(pdf, f"Código: {payment.receipt_code}")
        _write_line(pdf, f"Pedido: {payment.order_number}")
        _write_line(pdf, f"Data: {payment.paid_on:%d/%m/%Y}")
        _write_line(pdf, f"Valor: {_format_brl(payment.amount_cents)}")
        _write_line(pdf, "Documento fictício, sem valor fiscal.")
    pdf.output(str(path))


def _write_line(pdf: FPDF, text: str) -> None:
    pdf.cell(h=9, text=text, new_x="LMARGIN", new_y="NEXT")


def _format_brl(cents: int) -> str:
    reais = f"{cents // 100:,}".replace(",", ".")
    return f"R$ {reais},{cents % 100:02d}"
