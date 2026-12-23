import re
import sqlite3
from html.parser import HTMLParser
from pathlib import Path

import pytest
from flask import Flask

from concilia_sql.batch import run_batch
from concilia_sql.cli import main
from concilia_sql.db import connect, initialize
from concilia_sql.rules import load_rules
from concilia_sql.web import create_app

RULES = Path(__file__).resolve().parents[1] / "config" / "rules.toml"


class Page(HTMLParser):
    """Collect the text of each element that shows a value."""

    def __init__(self, content):
        super().__init__()
        self.names = []
        self.values = []
        self.rows = []
        self.tags = []
        self.target = None
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == "tr":
            self.rows.append([])
        targets = {"dt": self.names, "dd": self.values}
        if tag in ("td", "th"):
            targets[tag] = self.rows[-1]
        if tag in targets:
            self.target = targets[tag]
            self.target.append("")

    def handle_endtag(self, tag):
        if tag in ("dt", "dd", "td", "th"):
            self.target = None

    def handle_data(self, data):
        if self.target is not None:
            self.target[-1] += data.strip()


@pytest.fixture
def database(tmp_path):
    return tmp_path / "concilia.db"


@pytest.fixture
def client(database):
    return create_app(database).test_client()


@pytest.fixture
def run_demo(tmp_path, database):
    def run():
        main(["generate", str(tmp_path / "input")])
        return main(
            ["run", str(tmp_path / "input"), "--db", str(database)]
            + ["--rules", str(RULES)]
        )

    return run


def test_dashboard_shows_the_numbers_of_the_last_batch(client, run_demo, database):
    run_demo()
    connection = connect(database)
    statuses = dict(
        connection.execute(
            "SELECT status, count(*) FROM reconciliation_results GROUP BY status"
        ).fetchall()
    )
    [open_exceptions] = connection.execute("SELECT count(*) FROM exceptions").fetchone()
    connection.close()

    response = client.get("/")

    assert response.status_code == 200
    page = Page(response.text)
    assert dict(zip(page.names, page.values, strict=True)) == {
        "Taxa de conciliação": f"{statuses['matched'] * 2},0%",
        "Conciliados": str(statuses["matched"]),
        "Divergentes": str(statuses["divergent"]),
        "Pendentes": str(statuses["pending"]),
        "Exceções em aberto": str(open_exceptions),
    }
    assert ["0 a 2", str(open_exceptions), "0,0"] in page.rows
    totals = [row for row in page.rows if len(row) == 4][1:]
    assert sum(int(row[2]) for row in totals) == open_exceptions
    assert totals[-1][3] == "100,0%"


def test_failed_batch_does_not_hide_the_last_good_result(client, run_demo, database):
    run_demo()
    connection = connect(database)
    missing = database.parent / "missing.csv"
    with pytest.raises(FileNotFoundError):
        run_batch(connection, [missing], load_rules(RULES))
    connection.close()

    page = Page(client.get("/").text)

    assert page.values[0] != "0,0%"
    batches = [row for row in page.rows if len(row) == 7][1:]
    assert [row[2] for row in batches] == ["Falhou", "Concluído"]
    assert batches[0][3:] == ["0", "0", "0", "0"]


def test_batches_without_orders_are_listed_up_to_ten(client, database):
    connection = connect(database)
    initialize(connection)
    for _ in range(12):
        run_batch(connection, [], load_rules(RULES))
    connection.close()

    response = client.get("/")

    assert response.status_code == 200
    page = Page(response.text)
    # With no orders there is no percentage to show.
    assert "Taxa de conciliação" not in page.names
    batches = [row[0] for row in page.rows if len(row) == 7][1:]
    assert batches == [str(number) for number in range(12, 2, -1)]


def test_database_without_batches(client, database):
    connection = connect(database)
    initialize(connection)
    connection.close()

    response = client.get("/")

    assert response.status_code == 200
    assert "Nenhum lote concluído ainda." in response.text


def test_missing_database_is_explained_and_not_created(client, database):
    response = client.get("/")

    assert response.status_code == 503
    assert "concilia-sql demo" in response.text
    assert not database.exists()


def test_dashboard_connection_cannot_write(run_demo, database):
    run_demo()
    connection = connect(database, read_only=True)

    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        connection.execute("DELETE FROM payments")
    connection.close()


def test_only_local_addresses_are_accepted(client, run_demo):
    run_demo()

    assert client.get("/", headers={"Host": "127.0.0.1:5000"}).status_code == 200
    assert client.get("/", headers={"Host": "example.invalid"}).status_code == 400


def test_pages_only_use_their_own_files(client, run_demo):
    run_demo()

    for address in ("/", "/exceptions"):
        response = client.get(address)

        policy = response.headers["Content-Security-Policy"]
        assert "default-src 'none'" in policy
        assert "unsafe" not in policy
        names = re.findall(r'"(/static/[^"]+)"', response.text)
        assert names == ["/static/report.css", "/static/theme.js"]
        for name, kind in zip(names, ("text/css", "text/javascript"), strict=True):
            with client.get(name) as asset:
                assert (asset.status_code, asset.mimetype) == (200, kind)


def test_filters_agree_with_the_database(client, run_demo, database):
    run_demo()
    connection = connect(database)
    connection.execute(
        "UPDATE exceptions SET resolved_at = '2026-01-20T12:00:00+00:00'"
        " WHERE rule_code = 'missing_payment'"
    )
    expected = connection.execute(
        "SELECT rule_code, severity, resolved_at IS NOT NULL, count(*)"
        " FROM exceptions GROUP BY 1, 2, 3"
    ).fetchall()
    connection.close()

    def count(query):
        rows = Page(client.get(f"/exceptions?{query}").text).rows
        return max(len(rows) - 1, 0)

    assert count("") == sum(row[3] for row in expected if not row[2])
    assert count("status=resolved") == sum(row[3] for row in expected if row[2])
    for severity in ("high", "medium", "low"):
        assert count(f"severity={severity}") == sum(
            row[3] for row in expected if row[1] == severity and not row[2]
        )
    for rule_code, severity, resolved, total in expected:
        status = "resolved" if resolved else "open"
        query = f"rule={rule_code}&severity={severity}&status={status}"
        assert count(query) == total
    page = Page(client.get("/exceptions?status=resolved").text)
    assert page.rows[1][-1] == "20/01/2026 12:00"


def test_long_list_is_split_into_pages(client, tmp_path, database):
    main(["generate", str(tmp_path / "input"), "--orders", "150"])
    main(["run", str(tmp_path / "input"), "--db", str(database), "--rules", str(RULES)])
    connection = connect(database)
    [total] = connection.execute("SELECT count(*) FROM exceptions").fetchone()
    connection.close()
    assert 50 < total <= 100

    first = client.get("/exceptions")
    second = client.get("/exceptions?page=2")

    first_rows, second_rows = Page(first.text).rows[1:], Page(second.text).rows[1:]
    assert (len(first_rows), len(second_rows)) == (50, total - 50)
    references = {(row[1], row[2]) for row in first_rows + second_rows}
    assert len(references) == total
    assert "Próxima" in first.text and "Anterior" not in first.text
    assert "Anterior" in second.text and "Próxima" not in second.text
    assert "Nenhuma exceção encontrada." in client.get("/exceptions?page=3").text


@pytest.mark.parametrize(
    "query",
    ["severity=other", "rule=other", "status=other", "page=0", "page=9999999999"],
)
def test_unknown_filters_are_refused(client, run_demo, query):
    run_demo()

    response = client.get(f"/exceptions?{query}")

    assert response.status_code == 400
    assert "Endereço inválido." in response.text


def test_malicious_text_is_shown_as_text(client, malicious_files, database):
    order, customer, paths = malicious_files
    connection = connect(database)
    initialize(connection)
    result = run_batch(connection, paths, load_rules(RULES))
    connection.close()
    assert [file.status for file in result.files] == ["accepted", "accepted"]

    response = client.get("/exceptions")

    page = Page(response.text)
    assert {order, customer} <= {cell for row in page.rows for cell in row}
    # The only script is ours, loaded from a file.
    assert page.tags.count("script") == 1
    assert "img" not in page.tags


def test_web_command_listens_only_on_this_computer(monkeypatch):
    calls = []
    monkeypatch.setattr(Flask, "run", lambda self, **options: calls.append(options))

    assert main(["web", "--port", "8000"]) == 0

    assert calls == [{"host": "127.0.0.1", "port": 8000}]
    with pytest.raises(SystemExit):
        main(["web", "--port", "65536"])
