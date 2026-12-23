"""Command line: generate fictional files, ingest, reconcile and show results."""

import argparse
import os
import sqlite3
import sys
from collections.abc import Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from concilia_sql.batch import BatchResult, run_batch
from concilia_sql.db import connect, initialize
from concilia_sql.export import export_exceptions
from concilia_sql.parsers.fields import show
from concilia_sql.rules import InvalidRulesError, load_rules
from concilia_sql.synthetic.deliveries import generate_deliveries, write_deliveries_xml
from concilia_sql.synthetic.orders import generate_orders, write_orders_csv
from concilia_sql.synthetic.payments import generate_payments, write_payments_pdf
from concilia_sql.web import create_app

DEFAULT_DATABASE = "var/concilia.db"
DEFAULT_RULES = "config/rules.toml"
DEFAULT_REPORTS = "var/reports"
DEFAULT_PORT = 5000
DEMO_FOLDER = Path("var/demo")

# Exit codes, so a script or a scheduler knows what happened.
SUCCESS = 0
SOME_FILE_REJECTED = 1
FAILURE = 2

# The audit trail keeps more problems than the screen.
MAX_SHOWN_PROBLEMS = 5

FILE_STATUS = {
    "accepted": "aceito",
    "skipped": "ignorado, já importado antes",
    "rejected": "recusado",
}


class MissingInputError(Exception):
    """There is nothing to work with: no folder, no files or no database."""


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command and return its exit code."""
    for stream in (sys.stdout, sys.stderr):
        # Redirected output on Windows cannot represent every character.
        stream.reconfigure(errors="backslashreplace")

    arguments = _build_parser().parse_args(argv)
    try:
        return arguments.command(arguments)
    except InvalidRulesError as error:
        _print_error("regras inválidas", *error.problems)
    except MissingInputError as error:
        _print_error(str(error))
    except (sqlite3.Error, RuntimeError) as error:
        _print_error("falha no banco de dados", str(error))
    except OSError as error:
        _print_error("não foi possível ler ou gravar um arquivo", str(error))
    return FAILURE


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="concilia-sql",
        description="Concilia pedidos (CSV), entregas (XML) e pagamentos (PDF).",
    )
    commands = parser.add_subparsers(required=True, metavar="comando")

    synthetic = argparse.ArgumentParser(add_help=False)
    synthetic.add_argument(
        "--orders",
        type=_positive_integer,
        default=50,
        metavar="N",
        help="quantidade de pedidos (padrão: %(default)s)",
    )
    synthetic.add_argument(
        "--seed",
        type=int,
        default=7,
        metavar="N",
        help="a mesma semente gera os mesmos arquivos (padrão: %(default)s)",
    )

    storage = argparse.ArgumentParser(add_help=False)
    storage.add_argument(
        "--db",
        type=Path,
        default=os.environ.get("CONCILIA_DB_PATH") or DEFAULT_DATABASE,
        metavar="ARQUIVO",
        help="banco SQLite (padrão: %(default)s)",
    )

    rules = argparse.ArgumentParser(add_help=False)
    rules.add_argument(
        "--rules",
        type=Path,
        default=os.environ.get("CONCILIA_RULES_PATH") or DEFAULT_RULES,
        metavar="ARQUIVO",
        help="regras da conciliação (padrão: %(default)s)",
    )

    demo = commands.add_parser(
        "demo",
        parents=[synthetic, storage, rules],
        help="gera arquivos fictícios, importa e concilia",
    )
    demo.set_defaults(command=_demo)

    generate = commands.add_parser(
        "generate", parents=[synthetic], help="só gera os arquivos fictícios"
    )
    generate.add_argument(
        "folder",
        type=Path,
        metavar="pasta",
        help="onde gravar; substitui orders.csv, deliveries.xml e payments.pdf",
    )
    generate.set_defaults(command=_generate)

    run = commands.add_parser(
        "run",
        parents=[storage, rules],
        help="importa os arquivos de uma pasta e concilia",
    )
    run.add_argument(
        "folder", type=Path, metavar="pasta", help="pasta com os arquivos de entrada"
    )
    run.set_defaults(command=_run)

    report = commands.add_parser(
        "report", parents=[storage], help="exporta as exceções em aberto"
    )
    report.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_REPORTS,
        metavar="PASTA",
        help="onde gravar exceptions.csv e exceptions.html (padrão: %(default)s)",
    )
    report.set_defaults(command=_report)

    web = commands.add_parser(
        "web", parents=[storage], help="abre o painel, só neste computador"
    )
    web.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_PORT,
        metavar="N",
        help="porta do painel (padrão: %(default)s)",
    )
    web.set_defaults(command=_web)
    return parser


def _positive_integer(text: str) -> int:
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError("use um número inteiro a partir de 1")
    return int(text)


def _port(text: str) -> int:
    if not text.isdecimal() or not 1 <= int(text) <= 65535:
        raise argparse.ArgumentTypeError("use um número de 1 a 65535")
    return int(text)


def _demo(arguments: argparse.Namespace) -> int:
    paths = _write_files(DEMO_FOLDER, arguments.orders, arguments.seed)
    return _process(paths, arguments.db, arguments.rules)


def _generate(arguments: argparse.Namespace) -> int:
    _write_files(arguments.folder, arguments.orders, arguments.seed)
    return SUCCESS


def _run(arguments: argparse.Namespace) -> int:
    return _process(_list_files(arguments.folder), arguments.db, arguments.rules)


def _report(arguments: argparse.Namespace) -> int:
    # Connecting to a missing file would create an empty database.
    if not arguments.db.is_file():
        raise MissingInputError(f"banco não encontrado: {arguments.db}")
    with closing(connect(arguments.db)) as connection:
        initialize(connection)
        paths = export_exceptions(connection, arguments.output, datetime.now(UTC))
    for path in paths:
        print(f"Relatório gravado em {path}")
    return SUCCESS


def _web(arguments: argparse.Namespace) -> int:
    # The server that comes with Flask is meant for local use, so it only
    # accepts connections from this computer.
    create_app(arguments.db).run(host="127.0.0.1", port=arguments.port)
    return SUCCESS


def _write_files(folder: Path, order_count: int, seed: int) -> list[Path]:
    orders = generate_orders(order_count, seed)
    deliveries, _ = generate_deliveries(orders, seed)
    payments, _ = generate_payments(orders, seed)

    folder.mkdir(parents=True, exist_ok=True)
    paths = [
        folder / name for name in ("orders.csv", "deliveries.xml", "payments.pdf")
    ]
    write_orders_csv(orders, paths[0])
    write_deliveries_xml(deliveries, paths[1])
    write_payments_pdf(payments, paths[2])
    print(f"Arquivos fictícios gravados em {folder}")
    return paths


def _list_files(folder: Path) -> list[Path]:
    """Files directly in the folder, except hidden ones, in a stable order."""
    if not folder.is_dir():
        raise MissingInputError(f"pasta não encontrada: {folder}")
    paths = sorted(
        path
        for path in folder.iterdir()
        if path.is_file() and not path.name.startswith(".")
    )
    if not paths:
        raise MissingInputError(f"nenhum arquivo na pasta: {folder}")
    return paths


def _process(paths: list[Path], database: Path, rules_path: Path) -> int:
    # Invalid rules must stop the command before the database is created.
    rules = load_rules(rules_path)
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(database)) as connection:
        initialize(connection)
        result = run_batch(connection, paths, rules)

    _print_result(result)
    print(f"\nBanco: {database}")
    rejected = any(file.status == "rejected" for file in result.files)
    return SOME_FILE_REJECTED if rejected else SUCCESS


def _print_result(result: BatchResult) -> None:
    print(f"\nLote {result.batch_id}")
    for file in result.files:
        line = f"  {show(file.file_name)}: {FILE_STATUS[file.status]}"
        if file.status == "accepted":
            line += f" ({file.record_count} registros)"
        print(line)
        for problem in file.problems[:MAX_SHOWN_PROBLEMS]:
            print(f"    - {problem}")
        hidden = len(file.problems) - MAX_SHOWN_PROBLEMS
        if hidden > 0:
            print(f"    - e mais {hidden}")

    counts = result.counts
    print("\nPedidos")
    print(f"  Conciliados: {counts['matched']}")
    print(f"  Divergentes: {counts['divergent']}")
    print(f"  Pendentes:   {counts['pending']}")
    print("\nExceções")
    print(f"  Novas:       {counts['exceptions_opened']}")
    print(f"  Resolvidas:  {counts['exceptions_resolved']}")
    print(f"  Em aberto:   {counts['exceptions_open']}")


def _print_error(title: str, *details: str) -> None:
    print(f"Erro: {title}", file=sys.stderr)
    for detail in details:
        print(f"  - {detail}", file=sys.stderr)
