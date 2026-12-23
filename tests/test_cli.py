import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from concilia_sql import batch
from concilia_sql.cli import main
from concilia_sql.db import connect

RULES = Path(__file__).resolve().parents[1] / "config" / "rules.toml"
DATABASE = Path("var/concilia.db")


@pytest.fixture(autouse=True)
def project_folder(tmp_path, monkeypatch):
    """Run every command in an empty folder that only has the rules."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CONCILIA_DB_PATH", raising=False)
    monkeypatch.delenv("CONCILIA_RULES_PATH", raising=False)
    Path("config").mkdir()
    shutil.copy(RULES, "config/rules.toml")


def query(sql, database=DATABASE):
    with closing(connect(database)) as connection:
        return [tuple(row) for row in connection.execute(sql)]


def test_demo_generates_ingests_and_reconciles(capsys):
    assert main(["demo", "--orders", "30"]) == 0

    statuses = dict(
        query("SELECT status, count(*) FROM reconciliation_results GROUP BY status")
    )
    [(open_exceptions,)] = query("SELECT count(*) FROM exceptions")
    assert sum(statuses.values()) == 30
    # The fictional files have problems on purpose.
    assert statuses.keys() == {"matched", "divergent", "pending"}
    output = capsys.readouterr().out
    assert "'orders.csv': aceito (30 registros)" in output
    assert f"Conciliados: {statuses['matched']}\n" in output
    assert f"Divergentes: {statuses['divergent']}\n" in output
    assert f"Pendentes:   {statuses['pending']}\n" in output
    assert f"Em aberto:   {open_exceptions}\n" in output
    [(status, finished_at)] = query("SELECT status, finished_at FROM batches")
    assert status == "completed"
    assert finished_at is not None


def test_running_the_demo_again_duplicates_nothing(capsys):
    tables = ("source_files", "orders", "deliveries", "payments", "exceptions")
    main(["demo"])
    before = [query(f"SELECT * FROM {table}") for table in tables]
    capsys.readouterr()

    assert main(["demo"]) == 0

    assert [query(f"SELECT * FROM {table}") for table in tables] == before
    output = capsys.readouterr().out
    assert output.count("ignorado, já importado antes") == 3
    assert "Novas:       0\n" in output


def test_generate_and_run_give_the_same_result_as_the_demo():
    results = (
        "SELECT o.order_number, r.status FROM reconciliation_results AS r"
        " JOIN orders AS o ON o.id = r.order_id ORDER BY o.order_number"
    )
    assert main(["demo", "--db", "demo.db"]) == 0
    assert main(["generate", "input"]) == 0
    assert main(["run", "input"]) == 0

    assert query(results) == query(results, "demo.db")


def test_rejected_file_does_not_stop_the_others(capsys):
    main(["generate", "input"])
    Path("input/payments.pdf").write_bytes(b"not a pdf")
    Path("input/notes.txt").write_text("fictitious", encoding="utf-8")
    Path("input/.hidden").write_text("ignored", encoding="utf-8")

    assert main(["run", "input"]) == 1

    output = capsys.readouterr().out
    assert "'payments.pdf': recusado\n    - O arquivo não é um PDF válido" in output
    assert "'notes.txt': recusado\n    - Tipo de arquivo não aceito" in output
    assert "hidden" not in output
    assert query("SELECT count(*) FROM orders") == [(50,)]
    assert query("SELECT status FROM batches") == [("completed",)]


def test_long_list_of_problems_is_shortened(capsys):
    main(["demo"])
    capsys.readouterr()

    assert main(["demo", "--seed", "8"]) == 1

    output = capsys.readouterr().out
    assert output.count("Pedido 'PED-") == 5
    assert "    - e mais 45\n" in output


@pytest.mark.parametrize(
    "error", [sqlite3.OperationalError("simulated failure"), KeyboardInterrupt()]
)
def test_interrupted_batch_is_marked_as_failed(monkeypatch, capsys, error):
    def fail(*_):
        raise error

    with monkeypatch.context() as patch:
        patch.setattr(batch, "reconcile", fail)
        if isinstance(error, KeyboardInterrupt):
            with pytest.raises(KeyboardInterrupt):
                main(["demo"])
        else:
            assert main(["demo"]) == 2
            assert "simulated failure" in capsys.readouterr().err

    [(status, finished_at)] = query("SELECT status, finished_at FROM batches")
    assert status == "failed"
    assert finished_at is not None
    [(details,)] = query("SELECT details FROM audit_log WHERE event = 'batch_failed'")
    assert type(error).__name__ in json.loads(details)["error"]

    # The files were already saved, so the next run only reconciles.
    assert main(["demo"]) == 0
    assert query("SELECT status FROM batches ORDER BY id") == [
        ("failed",),
        ("completed",),
    ]
    assert query("SELECT count(*) FROM source_files") == [(3,)]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["run", "missing"], "pasta não encontrada: missing"),
        (["run", "empty"], "nenhum arquivo na pasta: empty"),
        (["run", "config", "--rules", "missing.toml"], "regras não encontrado"),
    ],
)
def test_wrong_input_stops_before_the_database(capsys, arguments, message):
    Path("empty").mkdir()

    assert main(arguments) == 2

    assert message in capsys.readouterr().err
    assert not DATABASE.exists()


def test_file_that_is_not_a_database_is_refused(capsys):
    content = Path("config/rules.toml").read_bytes()

    assert main(["demo", "--db", "config/rules.toml"]) == 2

    assert "falha no banco de dados" in capsys.readouterr().err
    assert Path("config/rules.toml").read_bytes() == content


def test_paths_can_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("CONCILIA_DB_PATH", "other/data.db")

    assert main(["demo"]) == 0

    assert Path("other/data.db").exists()
    assert not DATABASE.exists()


@pytest.mark.parametrize("value", ["0", "-1", "abc"])
def test_number_of_orders_must_be_positive(capsys, value):
    with pytest.raises(SystemExit) as stop:
        main(["demo", "--orders", value])

    assert stop.value.code == 2
    assert "use um número inteiro a partir de 1" in capsys.readouterr().err
