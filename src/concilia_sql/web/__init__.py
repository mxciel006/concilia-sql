"""Read-only dashboard, for use on the same computer as the database."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flask import Flask, Response, render_template

from concilia_sql import labels, reports
from concilia_sql.db import connect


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
            "dashboard.html", labels=labels, **_load(database, datetime.now(UTC))
        )

    @app.errorhandler(sqlite3.Error)
    def database_unavailable(error: sqlite3.Error) -> tuple[str, int]:
        app.logger.error("Database unavailable: %s", error)
        return render_template("unavailable.html"), 503

    @app.after_request
    def protect(response: Response) -> Response:
        # Only our own style is allowed: no script, image or outside address.
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; base-uri 'none';"
            " form-action 'none'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    return app


def _load(database: Path, now: datetime) -> dict[str, Any]:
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
