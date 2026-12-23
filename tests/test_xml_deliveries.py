from datetime import date

import pytest

from concilia_sql.models import Delivery, DeliveryItem
from concilia_sql.parsers import InvalidFileError
from concilia_sql.parsers.xml_deliveries import parse_deliveries_xml
from concilia_sql.synthetic.deliveries import generate_deliveries, write_deliveries_xml
from concilia_sql.synthetic.orders import generate_orders

DELIVERY = """\
<delivery code="ENT-1">
  <order_number>PED-1</order_number>
  <delivered_on>2026-01-31</delivered_on>
  <items><item sku="SKU-1" quantity="2"/></items>
</delivery>"""


def xml_file(*deliveries):
    return f"<deliveries>{''.join(deliveries)}</deliveries>".encode()


def problems_of(content):
    with pytest.raises(InvalidFileError) as caught:
        parse_deliveries_xml(content)
    return [str(problem) for problem in caught.value.problems]


def test_generated_file_is_read_back_without_loss(tmp_path):
    deliveries, _ = generate_deliveries(generate_orders(count=50, seed=42), seed=42)
    path = tmp_path / "deliveries.xml"
    write_deliveries_xml(deliveries, path)

    assert parse_deliveries_xml(path.read_bytes()) == deliveries


def test_delivery_values_are_converted():
    assert parse_deliveries_xml(xml_file(DELIVERY)) == [
        Delivery("ENT-1", "PED-1", date(2026, 1, 31), (DeliveryItem("SKU-1", 2),))
    ]


@pytest.mark.parametrize(
    "declaration",
    [
        '<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]>',
        '<!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]>',
        '<!DOCTYPE x SYSTEM "http://localhost/x.dtd">',
    ],
)
def test_malicious_xml_is_rejected(declaration):
    assert problems_of(declaration.encode() + xml_file(DELIVERY)) == [
        "O XML declara DTD ou entidades, o que não é permitido."
    ]


def test_malformed_xml_reports_the_line():
    [found] = problems_of(xml_file(DELIVERY.replace("</items>", "")))

    assert found.startswith("Linha 5: XML malformado")


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b"", "XML malformado"),
        (xml_file(), "O arquivo não tem nenhuma entrega."),
        (b"<orders/>", "O elemento principal é 'orders', não 'deliveries'."),
        (
            b'<?xml version="1.0" encoding="unknown"?><deliveries/>',
            "A codificação do XML não é aceita. Use UTF-8.",
        ),
    ],
)
def test_unusable_file_is_rejected(content, problem):
    [found] = problems_of(content)

    assert problem in found


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("PED-1", " ", "Elemento order_number ausente ou vazio."),
        ("<order_number>PED-1</order_number>", "", "Elemento order_number ausente"),
        ("<items>", "<order_number>X</order_number><items>", "order_number repetido."),
        ("2026-01-31", "31/01/2026", "Data inválida em delivered_on: '31/01/2026'."),
        ('<item sku="SKU-1" quantity="2"/>', "", "A entrega não tem nenhum item."),
        ('sku="SKU-1"', "", "Item sem o atributo sku."),
        ('quantity="2"', "", "Quantidade inválida no item 'SKU-1': ''."),
        ('quantity="2"', 'quantity="-1"', "Quantidade inválida no item 'SKU-1': '-1'."),
        ("</items>", '<item sku="SKU-1" quantity="1"/></items>', "'SKU-1' repetido."),
    ],
)
def test_invalid_delivery_has_a_clear_problem(old, new, problem):
    [found] = problems_of(xml_file(DELIVERY.replace(old, new)))

    assert found.startswith("Entrega 'ENT-1': ")
    assert problem in found


def test_all_problems_are_reported_at_once():
    content = xml_file(
        DELIVERY.replace("2026-01-31", "ontem").replace('quantity="2"', 'quantity="x"'),
        DELIVERY,
        DELIVERY,
        DELIVERY.replace(' code="ENT-1"', ""),
        "<pedido/>",
    )

    found = problems_of(content)

    assert [problem.split(": ")[0] for problem in found] == [
        "Entrega 'ENT-1'",
        "Entrega 'ENT-1'",
        "Entrega 'ENT-1'",
        "Entrega na posição 4",
        "Entrega na posição 5",
    ]
    assert "Código de entrega repetido no arquivo." in found[2]
