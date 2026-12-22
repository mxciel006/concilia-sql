"""Read and validate the orders CSV."""

import csv
import io
import re
from dataclasses import replace
from datetime import date

from concilia_sql.models import Order, OrderItem
from concilia_sql.parsers import FileProblem, InvalidFileError

REQUIRED_COLUMNS = (
    "order_number",
    "ordered_on",
    "customer_code",
    "customer_name",
    "sku",
    "quantity",
    "unit_price",
)

# At most 9 digits, so the values always fit in an SQLite integer.
QUANTITY = re.compile(r"[0-9]{1,9}")
PRICE = re.compile(r"([0-9]{1,9})\.([0-9]{2})")


def parse_orders_csv(content: bytes) -> list[Order]:
    """Return the orders, or raise InvalidFileError with all problems at once.

    One invalid line rejects the whole file: saving only the valid lines would
    leave incomplete orders in the database.
    """
    try:
        # utf-8-sig also accepts the invisible mark that Excel adds.
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise InvalidFileError([FileProblem("O arquivo não está em UTF-8.")]) from error

    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    orders: dict[str, Order] = {}
    problems: list[FileProblem] = []
    try:
        _check_header(reader.fieldnames)
        for row in reader:
            for message in _add_row(orders, row):
                problems.append(FileProblem(message, reader.line_num))
    except csv.Error as error:
        problems.append(FileProblem(f"CSV malformado ({error}).", reader.line_num))

    if not orders and not problems:
        problems.append(FileProblem("O arquivo não tem nenhum pedido."))
    if problems:
        raise InvalidFileError(problems)
    return list(orders.values())


def _check_header(columns: list[str] | None) -> None:
    if not columns:
        raise InvalidFileError([FileProblem("O arquivo está vazio.")])

    missing = [name for name in REQUIRED_COLUMNS if name not in columns]
    repeated = [name for name in REQUIRED_COLUMNS if columns.count(name) > 1]
    problems = []
    if missing:
        problems.append(FileProblem(f"Coluna ausente: {', '.join(missing)}.", 1))
    if repeated:
        problems.append(FileProblem(f"Coluna repetida: {', '.join(repeated)}.", 1))
    if problems:
        raise InvalidFileError(problems)


def _add_row(orders: dict[str, Order], row: dict[str | None, str | None]) -> list[str]:
    """Add the item to its order, or return what is wrong with the line."""
    # DictReader uses None as the key of extra values and as a missing value.
    if None in row or None in row.values():
        return ["O número de valores é diferente do cabeçalho."]

    values = {name: row[name].strip() for name in REQUIRED_COLUMNS}
    empty = [name for name, value in values.items() if not value]
    if empty:
        return [f"Campo vazio: {', '.join(empty)}."]

    messages = []
    ordered_on = _parse_date(values["ordered_on"])
    if ordered_on is None:
        messages.append(
            f"Data inválida em ordered_on: {_show(values['ordered_on'])}."
            " Use o formato 2026-01-31."
        )
    quantity = _parse_quantity(values["quantity"])
    if quantity is None:
        messages.append(
            f"Quantidade inválida em quantity: {_show(values['quantity'])}."
            " Use um número inteiro maior que zero."
        )
    price = _parse_price(values["unit_price"])
    if price is None:
        messages.append(
            f"Preço inválido em unit_price: {_show(values['unit_price'])}."
            " Use o formato 19.90."
        )
    if messages:
        return messages

    item = OrderItem(values["sku"], quantity, price)
    new = Order(
        order_number=values["order_number"],
        ordered_on=ordered_on,
        customer_code=values["customer_code"],
        customer_name=values["customer_name"],
        items=(item,),
    )
    current = orders.get(new.order_number)
    if current is None:
        orders[new.order_number] = new
    elif replace(current, items=()) != replace(new, items=()):
        return [
            f"O pedido {_show(new.order_number)} já apareceu"
            " com outra data ou outro cliente."
        ]
    elif any(item.sku == other.sku for other in current.items):
        return [f"Item {_show(item.sku)} repetido no pedido {_show(new.order_number)}."]
    else:
        orders[new.order_number] = replace(current, items=(*current.items, item))
    return []


def _parse_date(value: str) -> date | None:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    # fromisoformat also accepts other forms, such as 20260131.
    return parsed if parsed.isoformat() == value else None


def _parse_quantity(value: str) -> int | None:
    return int(value) or None if QUANTITY.fullmatch(value) else None


def _parse_price(value: str) -> int | None:
    match = PRICE.fullmatch(value)
    return int(match[1]) * 100 + int(match[2]) if match else None


def _show(value: str) -> str:
    """Quote a value from the file, cutting very long ones."""
    return repr(value if len(value) <= 40 else f"{value[:40]}...")
