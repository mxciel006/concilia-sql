from datetime import date

import pytest
from fpdf import FPDF

from concilia_sql.models import Payment
from concilia_sql.parsers import InvalidFileError
from concilia_sql.parsers.pdf_payments import parse_payments_pdf
from concilia_sql.synthetic.orders import generate_orders
from concilia_sql.synthetic.payments import generate_payments, write_payments_pdf

RECEIPT = """\
Comprovante de pagamento
Código: REC-1
Pedido: PED-1
Data: 31/01/2026
Valor: R$ 1.234,56"""


def pdf_file(*pages, password=None):
    pdf = FPDF()
    if password:
        pdf.set_encryption(owner_password=password, user_password=password)
    pdf.set_font("Helvetica")
    for text in pages:
        pdf.add_page()
        for line in text.splitlines():
            pdf.cell(h=9, text=line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def problems_of(content):
    with pytest.raises(InvalidFileError) as caught:
        parse_payments_pdf(content)
    return [str(problem) for problem in caught.value.problems]


def test_generated_file_is_read_back_without_loss(tmp_path):
    payments, _ = generate_payments(generate_orders(count=50, seed=42), seed=42)
    path = tmp_path / "payments.pdf"
    write_payments_pdf(payments, path)

    assert parse_payments_pdf(path.read_bytes()) == payments


def test_receipt_values_are_converted():
    assert parse_payments_pdf(pdf_file(RECEIPT)) == [
        Payment("REC-1", "PED-1", date(2026, 1, 31), 123456)
    ]


@pytest.mark.parametrize(
    "content", [b"", b"not a pdf", b"%PDF-1.7\n", pdf_file(RECEIPT)[:400]]
)
def test_damaged_file_is_rejected(content):
    assert problems_of(content) == ["O arquivo não é um PDF válido ou está danificado."]


def test_password_protected_file_is_rejected():
    assert problems_of(pdf_file(RECEIPT, password="fictitious")) == [
        "O PDF está protegido por senha."
    ]


def test_page_without_text_is_rejected():
    assert problems_of(pdf_file(RECEIPT, "")) == [
        "Página 2: Sem texto para ler. Comprovante em imagem não é aceito."
    ]


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("Código: REC-1\n", "", "Campo Código ausente ou vazio."),
        ("PED-1", "", "Campo Pedido ausente ou vazio."),
        ("PED-1", "PED-1\nPedido: PED-2", "Campo Pedido repetido."),
        ("31/01/2026", "31/02/2026", "Data inválida: '31/02/2026'."),
        ("31/01/2026", "2026-01-31", "Data inválida: '2026-01-31'."),
        ("R$ 1.234,56", "1.234,56", "Valor inválido: '1.234,56'."),
        ("R$ 1.234,56", "R$ 1,234.56", "Valor inválido: 'R$ 1,234.56'."),
        ("R$ 1.234,56", "R$ 1.23,45", "Valor inválido: 'R$ 1.23,45'."),
        ("R$ 1.234,56", "R$ 0,00", "Valor inválido: 'R$ 0,00'."),
        ("R$ 1.234,56", "R$ -5,00", "Valor inválido: 'R$ -5,00'."),
    ],
)
def test_invalid_receipt_has_a_clear_problem(old, new, problem):
    [found] = problems_of(pdf_file(RECEIPT.replace(old, new)))

    assert found.startswith(f"Página 1: {problem}")


def test_all_problems_are_reported_at_once():
    found = problems_of(
        pdf_file(
            RECEIPT.replace("31/01/2026", "ontem").replace("R$ 1.234,56", "muito"),
            RECEIPT,
            RECEIPT,
        )
    )

    assert [problem.split(": ")[0] for problem in found] == [
        "Página 1",
        "Página 1",
        "Página 3",
    ]
    assert found[2] == "Página 3: Código 'REC-1' repetido no arquivo."
