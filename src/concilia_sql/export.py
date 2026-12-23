"""Write the open exceptions to a CSV for Excel and to a standalone HTML page.

Names and codes come from the input files, so they are untrusted: the CSV must
not turn them into formulas and the page must not turn them into tags.
"""

import csv
import json
import sqlite3
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from typing import Any

from concilia_sql.labels import RULE_LABELS, SEVERITY_LABELS, describe
from concilia_sql.reports import match_rate, open_exceptions

COLUMNS = (
    "Gravidade",
    "Problema",
    "Referência",
    "Pedido",
    "Cliente",
    "Detalhes",
    "Arquivo",
    "Detectada em (UTC)",
)

PAGE_TITLE = "Exceções da conciliação"
# The page needs nothing but its own style, so the browser blocks the rest.
PAGE_POLICY = "default-src 'none'; style-src 'unsafe-inline'"

# Excel runs a cell that starts with one of these, even inside quotes. The
# last four are the full-width forms used by some Asian keyboards.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")


def export_exceptions(
    connection: sqlite3.Connection, folder: Path, now: datetime
) -> list[Path]:
    """Write both reports, replacing older ones, and return their paths."""
    exceptions = open_exceptions(connection)
    rows = [_to_row(item) for item in exceptions]
    severities = Counter(item["severity"] for item in exceptions)
    rates = match_rate(connection)
    page = _render_html(rows, severities, rates[-1] if rates else None, now)

    folder.mkdir(parents=True, exist_ok=True)
    csv_path, html_path = folder / "exceptions.csv", folder / "exceptions.html"
    _write_csv(rows, csv_path)
    html_path.write_text(page, encoding="utf-8", newline="\n")
    return [csv_path, html_path]


def _to_row(item: dict[str, Any]) -> tuple[str, ...]:
    return (
        SEVERITY_LABELS[item["severity"]],
        RULE_LABELS[item["rule_code"]],
        item["reference_key"],
        item["order_number"],
        item["customer_name"] or "",
        describe(item["rule_code"], json.loads(item["details"])),
        item["file_name"] or "",
        _format_time(datetime.fromisoformat(item["detected_at"])),
    )


def _format_time(moment: datetime) -> str:
    return f"{moment.astimezone(UTC):%d/%m/%Y %H:%M}"


def _write_csv(rows: list[tuple[str, ...]], path: Path) -> None:
    # Excel in Portuguese expects semicolons, and the mark written by utf-8-sig
    # makes it read the accents correctly.
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(COLUMNS)
        writer.writerows([_neutralize(value) for value in row] for row in rows)


def _neutralize(value: str) -> str:
    """Add an apostrophe, so Excel reads the value as text."""
    return f"'{value}" if value.startswith(FORMULA_STARTS) else value


def _render_html(
    rows: list[tuple[str, ...]],
    severities: Counter[str],
    last_batch: dict[str, Any] | None,
    now: datetime,
) -> str:
    totals = [("Exceções em aberto", str(len(rows)))]
    totals += [
        (f"Gravidade {label.lower()}", str(severities[code]))
        for code, label in SEVERITY_LABELS.items()
    ]
    if last_batch is not None:
        rate = f"{last_batch['matched_pct']}%".replace(".", ",")
        totals.append(("Pedidos conciliados no último lote", rate))

    style = files("concilia_sql").joinpath("static", "report.css").read_text("utf-8")
    html = ET.Element("html", lang="pt-BR")
    head = ET.SubElement(html, "head")
    ET.SubElement(head, "meta", charset="utf-8")
    ET.SubElement(
        head, "meta", name="viewport", content="width=device-width, initial-scale=1"
    )
    ET.SubElement(
        head, "meta", {"http-equiv": "Content-Security-Policy", "content": PAGE_POLICY}
    )
    _add(head, "title", PAGE_TITLE)
    _add(head, "style", style)

    body = ET.SubElement(html, "body")
    _add(body, "h1", PAGE_TITLE)
    _add(body, "p", f"Gerado em {_format_time(now)} (UTC).")
    summary = ET.SubElement(body, "dl")
    for name, value in totals:
        group = ET.SubElement(summary, "div")
        _add(group, "dt", name)
        _add(group, "dd", value)

    table = ET.SubElement(ET.SubElement(body, "div", {"class": "table"}), "table")
    header = ET.SubElement(ET.SubElement(table, "thead"), "tr")
    for name in COLUMNS:
        _add(header, "th", name)
    content = ET.SubElement(table, "tbody")
    for row in rows:
        line = ET.SubElement(content, "tr")
        for value in row:
            _add(line, "td", value)

    ET.indent(html, space="")
    # Building the page as a tree escapes every text, with no step to forget.
    page = ET.tostring(html, encoding="unicode", method="html")
    return f"<!DOCTYPE html>\n{page}\n"


def _add(parent: ET.Element, tag: str, text: str) -> None:
    ET.SubElement(parent, tag).text = text
