from collections import Counter
from datetime import date

import pytest
from pypdf import PdfReader

from concilia_sql.models import Payment
from concilia_sql.synthetic.deliveries import generate_deliveries
from concilia_sql.synthetic.orders import generate_orders
from concilia_sql.synthetic.payments import (
    ANOMALIES,
    generate_payments,
    write_payments_pdf,
)


@pytest.fixture(scope="module")
def orders():
    return generate_orders(count=150, seed=42)


@pytest.fixture(scope="module")
def generated(orders):
    return generate_payments(orders, seed=42)


def test_each_order_has_exactly_the_planted_problem(orders, generated):
    payments, anomalies = generated

    for order in orders:
        total = sum(item.quantity * item.unit_price_cents for item in order.items)
        amounts = [
            payment.amount_cents
            for payment in payments
            if payment.order_number == order.order_number
        ]
        match anomalies.get(order.order_number):
            case None:
                assert sum(amounts) == total
                assert len(amounts) == len(set(amounts))
            case "missing_payment":
                assert amounts == []
            case "wrong_amount":
                assert len(amounts) == 1 and 100 <= abs(amounts[0] - total) <= 500
            case "duplicate_payment":
                assert amounts == [total, total]


def test_every_kind_of_problem_appears_equally(generated):
    _, anomalies = generated

    assert Counter(anomalies.values()) == dict.fromkeys(ANOMALIES, 10)


def test_some_correct_orders_are_paid_in_two_parts(generated):
    payments, anomalies = generated
    per_order = Counter(payment.order_number for payment in payments)

    assert any(
        total == 2 and number not in anomalies for number, total in per_order.items()
    )


def test_problems_are_not_the_same_orders_as_in_deliveries(orders, generated):
    _, payment_anomalies = generated
    _, delivery_anomalies = generate_deliveries(orders, seed=42)

    assert set(payment_anomalies) != set(delivery_anomalies)


def test_payments_respect_the_database_rules(orders, generated):
    payments, _ = generated
    ordered_on = {order.order_number: order.ordered_on for order in orders}

    assert len({payment.receipt_code for payment in payments}) == len(payments)
    for payment in payments:
        assert payment.amount_cents > 0
        assert payment.paid_on >= ordered_on[payment.order_number]


def test_pdf_text_is_readable(tmp_path):
    path = tmp_path / "payments.pdf"
    payments = [
        Payment("REC-00001", "PED-00001", date(2026, 1, 6), 123456789),
        Payment("REC-00002", "PED-00002", date(2026, 1, 7), 605),
    ]

    write_payments_pdf(payments, path)

    pages = [page.extract_text().splitlines() for page in PdfReader(path).pages]
    assert pages == [
        [
            "Comprovante de pagamento",
            "Código: REC-00001",
            "Pedido: PED-00001",
            "Data: 06/01/2026",
            "Valor: R$ 1.234.567,89",
            "Documento fictício, sem valor fiscal.",
        ],
        [
            "Comprovante de pagamento",
            "Código: REC-00002",
            "Pedido: PED-00002",
            "Data: 07/01/2026",
            "Valor: R$ 6,05",
            "Documento fictício, sem valor fiscal.",
        ],
    ]


def test_same_seed_writes_identical_files(orders, tmp_path):
    first, second = tmp_path / "first.pdf", tmp_path / "second.pdf"

    write_payments_pdf(generate_payments(orders, seed=42)[0], first)
    write_payments_pdf(generate_payments(orders, seed=42)[0], second)

    assert first.read_bytes() == second.read_bytes()
