"""Read and validate the payment receipts PDF, with one receipt per page."""

import io

from pypdf import PdfReader

from concilia_sql.models import Payment
from concilia_sql.parsers import FileProblem, InvalidFileError
from concilia_sql.parsers.fields import parse_brl, parse_date_br, show

LABELS = ("Código", "Pedido", "Data", "Valor")


def parse_payments_pdf(content: bytes) -> list[Payment]:
    """Return the payments, or raise InvalidFileError with all problems at once."""
    payments: dict[str, Payment] = {}
    problems: list[FileProblem] = []
    for number, text in enumerate(_read_pages(content), 1):
        payment, messages = _read_receipt(text)
        if payment and payment.receipt_code in payments:
            messages.append(f"Código {show(payment.receipt_code)} repetido no arquivo.")
        elif payment:
            payments[payment.receipt_code] = payment
        for message in messages:
            problems.append(FileProblem(f"Página {number}: {message}"))

    if not payments and not problems:
        problems.append(FileProblem("O arquivo não tem nenhuma página."))
    if problems:
        raise InvalidFileError(problems)
    return list(payments.values())


def _read_pages(content: bytes) -> list[str]:
    try:
        reader = PdfReader(io.BytesIO(content))
        encrypted = reader.is_encrypted
        pages = [] if encrypted else [page.extract_text() for page in reader.pages]
    except Exception as error:
        # A damaged PDF can fail at any point inside pypdf, with any exception.
        problem = FileProblem("O arquivo não é um PDF válido ou está danificado.")
        raise InvalidFileError([problem]) from error
    if encrypted:
        raise InvalidFileError([FileProblem("O PDF está protegido por senha.")])
    return pages


def _read_receipt(text: str) -> tuple[Payment | None, list[str]]:
    """Return the payment, or None and what is wrong with the page."""
    if not text.strip():
        return None, ["Sem texto para ler. Comprovante em imagem não é aceito."]

    messages: list[str] = []
    values = {label: _read_value(text, label, messages) for label in LABELS}
    paid_on = parse_date_br(values["Data"])
    if values["Data"] and paid_on is None:
        messages.append(
            f"Data inválida: {show(values['Data'])}. Use o formato 31/01/2026."
        )
    amount = parse_brl(values["Valor"])
    if values["Valor"] and amount is None:
        messages.append(
            f"Valor inválido: {show(values['Valor'])}."
            " Use o formato R$ 1.234,56, maior que zero."
        )

    if messages:
        return None, messages
    return Payment(values["Código"], values["Pedido"], paid_on, amount), []


def _read_value(text: str, label: str, messages: list[str]) -> str:
    prefix = f"{label}:"
    found = [
        line.strip().removeprefix(prefix).strip()
        for line in text.splitlines()
        if line.strip().startswith(prefix)
    ]
    if len(found) > 1:
        messages.append(f"Campo {label} repetido.")
    elif not found or not found[0]:
        messages.append(f"Campo {label} ausente ou vazio.")
    return found[0] if found else ""
