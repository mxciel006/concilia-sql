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
        self.target = None
        self.feed(content)

    def handle_starttag(self, tag, attrs):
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


def test_page_only_uses_its_own_style(client, run_demo):
    run_demo()

    response = client.get("/")

    policy = response.headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy
    assert "unsafe" not in policy
    [style] = re.findall(r'href="([^"]+)"', response.text)
    with client.get(style) as stylesheet:
        assert stylesheet.status_code == 200


def test_web_command_listens_only_on_this_computer(monkeypatch):
    calls = []
    monkeypatch.setattr(Flask, "run", lambda self, **options: calls.append(options))

    assert main(["web", "--port", "8000"]) == 0

    assert calls == [{"host": "127.0.0.1", "port": 8000}]
    with pytest.raises(SystemExit):
        main(["web", "--port", "65536"])
