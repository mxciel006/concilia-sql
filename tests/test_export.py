import csv
import re
from datetime import UTC, date, datetime
from html.parser import HTMLParser

import pytest

from concilia_sql.cli import main
from concilia_sql.export import COLUMNS, export_exceptions
from concilia_sql.ingest import ingest_file
from concilia_sql.labels import RULE_LABELS, describe
from concilia_sql.models import Delivery, DeliveryItem
from concilia_sql.reconcile import reconcile
from concilia_sql.rules import RULE_CODES, Rules
from concilia_sql.synthetic.deliveries import write_deliveries_xml

NOW = datetime(2026, 1, 20, 12, 30, tzinfo=UTC)
RULES = Rules(5, 3, dict.fromkeys(RULE_CODES, "high"), "0" * 64)


class Page(HTMLParser):
    """Collect what a browser would see: the tags, attributes and cells."""

    def __init__(self, content):
        super().__init__()
        self.tags = set()
        self.attributes = set()
        self.rows = []
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.attributes.update(name for name, _ in attrs)
        if tag == "tr":
            self.rows.append([])
        elif tag in ("th", "td"):
            self.rows[-1].append("")

    def handle_data(self, data):
        if self.rows and self.rows[-1] and data.strip():
            self.rows[-1][-1] += data


@pytest.fixture
def export(connection, tmp_path):
    def run():
        csv_path, html_path = export_exceptions(connection, tmp_path / "out", NOW)
        with csv_path.open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.reader(file, delimiter=";"))
        return rows, html_path.read_text("utf-8")

    return run


def test_both_reports_show_the_open_exceptions(connection, batch_id, add, export):
    add([{"A": 2, "B": 1}], [2500], number="PED-1")
    add([{"A": 2, "B": 1}], [], number="PED-2")
    add([{"A": 1, "B": 1}], [2000], number="PED-3")
    reconcile(connection, RULES, batch_id)

    rows, page = export()

    assert rows[0] == list(COLUMNS)
    assert [row[1:6] for row in rows[1:]] == [
        [
            "Valor divergente",
            "PED-3",
            "PED-3",
            "Cliente Fictício",
            "Pedido de R$ 25,00, pago R$ 20,00",
        ],
        [
            "Sem pagamento",
            "PED-2",
            "PED-2",
            "Cliente Fictício",
            "Pedido de R$ 25,00 sem pagamento",
        ],
        [
            "Quantidade divergente",
            "PED-3",
            "PED-3",
            "Cliente Fictício",
            "A: pedido 2, entregue 1",
        ],
    ]
    assert Page(page).rows == rows
    assert "Gerado em 20/01/2026 12:30 (UTC)" in page
    assert "33,3%" in page


def test_resolved_exceptions_are_left_out(connection, batch_id, add, export):
    add([{"A": 2, "B": 1}], [])
    reconcile(connection, RULES, batch_id)
    connection.execute("UPDATE exceptions SET resolved_at = detected_at")

    rows, _ = export()

    assert rows == [list(COLUMNS)]


def test_empty_database_gives_empty_reports(export):
    rows, page = export()

    assert rows == [list(COLUMNS)]
    assert Page(page).rows == [list(COLUMNS)]


def test_malicious_text_is_neutralized(connection, batch_id, tmp_path, export):
    order = '"><img src=x onerror=alert(1)>'
    customer = "<script>alert('x')</script>&amp;$rows"
    sku = '=HYPERLINK("http://example.invalid";"clique")'
    orders = tmp_path / "orders.csv"
    with orders.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            "order_number ordered_on customer_code customer_name sku quantity"
            " unit_price".split()
        )
        writer.writerow([order, "2026-01-05", "CLI-1", customer, sku, 2, "10.00"])
        writer.writerow(["+1+1", "2026-01-05", "CLI-2", "@SUM(A1)", "A", 1, "1.00"])
    deliveries = tmp_path / "deliveries.xml"
    items = (DeliveryItem("OTHER", 1),)
    write_deliveries_xml(
        [Delivery("-2+3", order, date(2026, 1, 6), items)], deliveries
    )
    for path in (orders, deliveries):
        assert ingest_file(connection, path, batch_id).status == "accepted"
    reconcile(connection, RULES, batch_id)

    rows, page = export()

    cells = [cell for row in rows for cell in row]
    assert not [cell for cell in cells if re.match(r"[=+\-@\t\r\n]", cell)]
    assert {"'+1+1", "'@SUM(A1)", order, customer} <= set(cells)
    assert any(cell.startswith("'=HYPERLINK(") for cell in cells)

    # The browser shows the text as it came and finds no tag that is not ours.
    seen = Page(page)
    assert not seen.tags & {"script", "img", "a"}
    assert "onerror" not in seen.attributes
    shown = {cell for row in seen.rows for cell in row}
    assert {order, customer, "+1+1", "@SUM(A1)"} <= shown


@pytest.mark.parametrize(
    ("rule_code", "details", "text"),
    [
        (
            "missing_delivery",
            {"total_cents": 123456789},
            "Pedido de R$ 1.234.567,89 sem entrega",
        ),
        (
            "delivery_without_order",
            {"order_number": "PED-9"},
            "O pedido PED-9 não existe",
        ),
        (
            "payment_without_order",
            {"order_number": "PED-9", "amount_cents": 5},
            "Pago R$ 0,05, mas o pedido PED-9 não existe",
        ),
        (
            "duplicate_payment",
            {
                "order_number": "PED-1",
                "amount_cents": 2500,
                "previous_receipt": "REC-1",
                "days_apart": 2,
            },
            "Mesmo valor (R$ 25,00) do comprovante REC-1, com 2 dia(s) de diferença",
        ),
    ],
)
def test_details_are_explained_in_portuguese(rule_code, details, text):
    assert describe(rule_code, details) == text


def test_every_rule_has_a_label():
    assert RULE_LABELS.keys() == set(RULE_CODES)
    with pytest.raises(ValueError, match="Unknown rule code"):
        describe("other", {})


def test_report_command(tmp_path, capsys):
    database = str(tmp_path / "concilia.db")
    output = tmp_path / "reports"
    arguments = ["report", "--db", database, "--output", str(output)]

    assert main(arguments) == 2
    assert "banco não encontrado" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []

    main(["generate", str(tmp_path / "input")])
    rules = str(tmp_path / "rules.toml")
    severities = "\n".join(f'{code} = "low"' for code in RULE_CODES)
    (tmp_path / "rules.toml").write_text(
        "[matching]\namount_tolerance_cents = 5\nduplicate_window_days = 3\n"
        f"[severity]\n{severities}\n",
        encoding="utf-8",
    )
    main(["run", str(tmp_path / "input"), "--db", database, "--rules", rules])

    assert main(arguments) == 0
    assert {path.name for path in output.iterdir()} == {
        "exceptions.csv",
        "exceptions.html",
    }
