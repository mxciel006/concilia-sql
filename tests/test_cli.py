import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from concilia_sql import batch
from concilia_sql.cli import main
from concilia_sql.db import connect
from input_files import write_input_files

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


def test_run_ingests_and_reconciles(capsys):
    write_input_files(Path("input"))

    assert main(["run", "input"]) == 0

    output = capsys.readouterr().out
    assert "'orders.csv': aceito (8 registros)" in output
    assert "Conciliados: 2\n" in output
    assert "Divergentes: 4\n" in output
    assert "Pendentes:   2\n" in output
    assert "Em aberto:   9\n" in output
    [(status, finished_at)] = query("SELECT status, finished_at FROM batches")
    assert status == "completed"
    assert finished_at is not None


def test_running_again_duplicates_nothing(capsys):
    tables = ("source_files", "orders", "deliveries", "payments", "exceptions")
    write_input_files(Path("input"))
    main(["run", "input"])
    before = [query(f"SELECT * FROM {table}") for table in tables]
    capsys.readouterr()

    assert main(["run", "input"]) == 0

    assert [query(f"SELECT * FROM {table}") for table in tables] == before
    output = capsys.readouterr().out
    assert output.count("ignorado, já importado antes") == 3
    assert "Novas:       0\n" in output


def test_rejected_file_does_not_stop_the_others(capsys):
    write_input_files(Path("input"))
    Path("input/payments.pdf").write_bytes(b"not a pdf")
    Path("input/notes.txt").write_text("any", encoding="utf-8")
    Path("input/.hidden").write_text("ignored", encoding="utf-8")

    assert main(["run", "input"]) == 1

    output = capsys.readouterr().out
    assert "'payments.pdf': recusado\n    - O arquivo não é um PDF válido" in output
    assert "'notes.txt': recusado\n    - Tipo de arquivo não aceito" in output
    assert "hidden" not in output
    assert query("SELECT count(*) FROM orders") == [(8,)]
    assert query("SELECT status FROM batches") == [("completed",)]


def test_long_list_of_problems_is_shortened(capsys):
    write_input_files(Path("input"))
    main(["run", "input"])
    capsys.readouterr()
    write_input_files(Path("more"), rounds=2)

    assert main(["run", "more"]) == 1

    output = capsys.readouterr().out
    assert output.count("Pedido 'PED-") == 5
    assert "    - e mais 3\n" in output


@pytest.mark.parametrize(
    "error", [sqlite3.OperationalError("simulated failure"), KeyboardInterrupt()]
)
def test_interrupted_batch_is_marked_as_failed(monkeypatch, capsys, error):
    def fail(*_):
        raise error

    write_input_files(Path("input"))
    with monkeypatch.context() as patch:
        patch.setattr(batch, "reconcile", fail)
        if isinstance(error, KeyboardInterrupt):
            with pytest.raises(KeyboardInterrupt):
                main(["run", "input"])
        else:
            assert main(["run", "input"]) == 2
            assert "simulated failure" in capsys.readouterr().err

    [(status, finished_at)] = query("SELECT status, finished_at FROM batches")
    assert status == "failed"
    assert finished_at is not None
    [(details,)] = query("SELECT details FROM audit_log WHERE event = 'batch_failed'")
    assert type(error).__name__ in json.loads(details)["error"]

    # The files were already saved, so the next run only reconciles.
    assert main(["run", "input"]) == 0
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

    assert main(["run", "config", "--db", "config/rules.toml"]) == 2

    assert "falha no banco de dados" in capsys.readouterr().err
    assert Path("config/rules.toml").read_bytes() == content


def test_paths_can_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("CONCILIA_DB_PATH", "other/data.db")
    write_input_files(Path("input"))

    assert main(["run", "input"]) == 0

    assert Path("other/data.db").exists()
    assert not DATABASE.exists()
