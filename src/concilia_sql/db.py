"""SQLite connection, schema creation and transactions."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path

SCHEMA_VERSION = 1


def connect(database: str | Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Open a connection with foreign keys enforced.

    SQLite leaves foreign keys off by default, so every connection must come
    from this function. Transactions are explicit: use transaction() to group
    writes that must succeed or fail together.

    A read-only connection refuses writes and never creates a missing file.
    """
    if read_only:
        database = f"{Path(database).resolve().as_uri()}?mode=ro"
    connection = sqlite3.connect(database, isolation_level=None, uri=read_only)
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


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[None]:
    """Commit every write in the block, or none of them if anything fails."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
