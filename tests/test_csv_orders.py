from datetime import date

import pytest

from concilia_sql.models import Order, OrderItem
from concilia_sql.parsers import InvalidFileError
from concilia_sql.parsers.csv_orders import parse_orders_csv
from concilia_sql.synthetic.orders import generate_orders, write_orders_csv

HEADER = "order_number,ordered_on,customer_code,customer_name,sku,quantity,unit_price"
LINE = "PED-1,2026-01-31,CLI-1,Cliente Fictício,SKU-1,2,19.90"


def csv_file(*lines):
    return "\n".join(lines).encode()


def problems_of(content):
    with pytest.raises(InvalidFileError) as caught:
        parse_orders_csv(content)
    return [str(problem) for problem in caught.value.problems]


def test_generated_file_is_read_back_without_loss(tmp_path):
    orders = generate_orders(count=50, seed=42)
    path = tmp_path / "orders.csv"
    write_orders_csv(orders, path)

    assert parse_orders_csv(path.read_bytes()) == orders


def test_lines_of_the_same_order_become_one_order():
    content = csv_file(HEADER, LINE, LINE.replace("SKU-1,2,19.90", "SKU-2,1,0.05"))

    assert parse_orders_csv(content) == [
        Order(
            order_number="PED-1",
            ordered_on=date(2026, 1, 31),
            customer_code="CLI-1",
            customer_name="Cliente Fictício",
            items=(OrderItem("SKU-1", 2, 1990), OrderItem("SKU-2", 1, 5)),
        )
    ]


def test_file_saved_by_excel_is_accepted():
    content = b"\xef\xbb\xbf" + "\r\n".join([HEADER, LINE, ""]).encode()

    assert len(parse_orders_csv(content)) == 1


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b"", "O arquivo está vazio."),
        (csv_file(HEADER), "O arquivo não tem nenhum pedido."),
        ("ação".encode("latin-1"), "O arquivo não está em UTF-8."),
        (
            csv_file("order_number,ordered_on,sku", "PED-1,2026-01-31,SKU-1"),
            "Linha 1: Coluna ausente:"
            " customer_code, customer_name, quantity, unit_price.",
        ),
        (csv_file(f"{HEADER},sku", f"{LINE},X"), "Linha 1: Coluna repetida: sku."),
    ],
)
def test_unusable_file_is_rejected(content, problem):
    assert problems_of(content) == [problem]


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("PED-1", " ", "Campo vazio: order_number."),
        (",19.90", "", "O número de valores é diferente do cabeçalho."),
        ("19.90", "19,90", "O número de valores é diferente do cabeçalho."),
        ("2026-01-31", "2026-02-30", "Data inválida em ordered_on: '2026-02-30'."),
        ("2026-01-31", "20260131", "Data inválida em ordered_on: '20260131'."),
        (",2,", ",0,", "Quantidade inválida em quantity: '0'."),
        (",2,", ",-2,", "Quantidade inválida em quantity: '-2'."),
        (",2,", ",dois,", "Quantidade inválida em quantity: 'dois'."),
        ("19.90", '"19,90"', "Preço inválido em unit_price: '19,90'."),
        ("19.90", "-19.90", "Preço inválido em unit_price: '-19.90'."),
        ("19.90", "NaN", "Preço inválido em unit_price: 'NaN'."),
    ],
)
def test_invalid_line_has_a_clear_problem(old, new, problem):
    [found] = problems_of(csv_file(HEADER, LINE.replace(old, new)))

    assert found.startswith(f"Linha 2: {problem}")


def test_all_problems_are_reported_at_once():
    content = csv_file(
        HEADER,
        LINE.replace(",2,19.90", ",x,y"),
        LINE,
        LINE.replace("2026-01-31", "ontem"),
    )

    found = problems_of(content)

    assert [problem.split(":")[0] for problem in found] == [
        "Linha 2",
        "Linha 2",
        "Linha 4",
    ]


def test_repeated_item_in_the_same_order_is_rejected():
    assert problems_of(csv_file(HEADER, LINE, LINE)) == [
        "Linha 3: Item 'SKU-1' repetido no pedido 'PED-1'."
    ]


def test_order_with_two_customers_is_rejected():
    other = LINE.replace("CLI-1", "CLI-2").replace("SKU-1", "SKU-2")

    assert problems_of(csv_file(HEADER, LINE, other)) == [
        "Linha 3: O pedido 'PED-1' já apareceu com outra data ou outro cliente."
    ]


def test_unclosed_quote_is_rejected():
    [found] = problems_of(csv_file(HEADER, LINE.replace("Cliente", '"Cliente')))

    assert "CSV malformado" in found


def test_long_value_is_cut_in_the_message():
    [found] = problems_of(csv_file(HEADER, LINE.replace("19.90", "9" * 5000)))

    assert len(found) < 200
