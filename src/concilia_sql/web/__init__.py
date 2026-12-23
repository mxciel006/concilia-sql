"""Read-only dashboard, for use on the same computer as the database."""

import mimetypes
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flask import Flask, Response, render_template, request

from concilia_sql import labels, reports
from concilia_sql.db import connect
from concilia_sql.export import COLUMNS, to_row

# Windows can have another type registered for this extension, and then the
# browser would refuse to run the file.
mimetypes.add_type("text/javascript", ".js")

PAGE_SIZE = 50
MAX_PAGE = 1_000_000

# The options of each filter; an empty value means no filter.
CHOICES = (
    ("status", "Situação", {"open": "Em aberto", "resolved": "Resolvidas"}),
    ("severity", "Gravidade", {"": "Todas", **labels.SEVERITY_LABELS}),
    ("rule", "Problema", {"": "Todos", **labels.RULE_LABELS}),
)


class InvalidFilterError(ValueError):
    """An address with a filter or a page that the list does not offer."""


def create_app(database: Path) -> Flask:
    """Build the application; the database is opened again on each request."""
    app = Flask(__name__, static_folder="../static")
    # Refusing other names stops a site from reaching this server through a
    # domain that it points to 127.0.0.1.
    app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]
    app.jinja_env.filters["percent"] = labels.format_percent
    app.jinja_env.filters["time"] = labels.format_time

    @app.get("/")
    def dashboard() -> str:
        return render_template(
            "dashboard.html",
            labels=labels,
            **_load_indicators(database, datetime.now(UTC)),
        )

    @app.get("/exceptions")
    def exceptions() -> str:
        filters = {name: _read_choice(name, options) for name, _, options in CHOICES}
        return render_template(
            "exceptions.html",
            choices=CHOICES,
            filters=filters,
            **_load_exceptions(database, filters, _read_page()),
        )

    @app.errorhandler(InvalidFilterError)
    def invalid_request(error: InvalidFilterError) -> tuple[str, int]:
        return render_template("invalid.html"), 400

    @app.errorhandler(sqlite3.Error)
    def database_unavailable(error: sqlite3.Error) -> tuple[str, int]:
        app.logger.error("Database unavailable: %s", error)
        return render_template("unavailable.html"), 503

    @app.after_request
    def protect(response: Response) -> Response:
        # Only our own files are allowed: even if a text from an input file
        # became a tag, the browser would refuse to run it.
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; script-src 'self';"
            " form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    return app


def _read_choice(name: str, options: dict[str, str]) -> str:
    value = request.args.get(name, next(iter(options)))
    if value not in options:
        raise InvalidFilterError
    return value


def _read_page() -> int:
    page = request.args.get("page", 1, type=int)
    if not 1 <= page <= MAX_PAGE:
        raise InvalidFilterError
    return page


def _load_indicators(database: Path, now: datetime) -> dict[str, Any]:
    with closing(connect(database, read_only=True)) as connection:
        # One transaction, so a batch that ends now does not mix the numbers.
        connection.execute("BEGIN")
        batches = reports.recent_batches(connection)
        rates = reports.match_rate(connection)
        return {
            "now": now.isoformat(),
            "batches": batches,
            "last": next((b for b in batches if b["status"] == "completed"), None),
            "rate": rates[-1] if rates else None,
            "ranking": reports.exception_ranking(connection),
            "ages": reports.pending_age(connection, now),
        }


def _load_exceptions(
    database: Path, filters: dict[str, str], page: int
) -> dict[str, Any]:
    resolved = filters["status"] == "resolved"
    with closing(connect(database, read_only=True)) as connection:
        found = reports.list_exceptions(
            connection,
            resolved=resolved,
            severity=filters["severity"] or None,
            rule_code=filters["rule"] or None,
            limit=PAGE_SIZE,
            offset=(page - 1) * PAGE_SIZE,
        )
    columns, rows = COLUMNS, [to_row(item) for item in found]
    if resolved:
        columns += ("Resolvida em (UTC)",)
        rows = [
            (*row, labels.format_time(item["resolved_at"]))
            for row, item in zip(rows, found, strict=True)
        ]
    total = found[0]["total"] if found else 0
    return {
        "columns": columns,
        "rows": rows,
        "total": total,
        "page": page,
        "pages": -(-total // PAGE_SIZE),
    }
