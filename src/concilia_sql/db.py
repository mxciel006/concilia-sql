"""SQLite connection and schema creation."""

import sqlite3
from importlib.resources import files
from pathlib import Path

SCHEMA_VERSION = 1


def connect(database: str | Path) -> sqlite3.Connection:
    """Open a connection with foreign keys enforced.

    SQLite leaves foreign keys off by default, so every connection must come
    from this function.
    """
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize(connection: sqlite3.Connection) -> None:
    """Create the schema in an empty database; do nothing if it is up to date."""
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version == SCHEMA_VERSION:
        return
    if version != 0:
        raise RuntimeError(
            f"Unsupported schema version {version}; expected {SCHEMA_VERSION}"
        )

    schema = files("concilia_sql").joinpath("sql/schema.sql").read_text("utf-8")
    try:
        connection.executescript(f"BEGIN;\n{schema}\nCOMMIT;")
    except sqlite3.Error:
        connection.rollback()
        raise
