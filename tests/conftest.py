import pytest

from concilia_sql.db import connect, initialize


@pytest.fixture
def connection():
    connection = connect(":memory:")
    initialize(connection)
    yield connection
    connection.close()


@pytest.fixture
def batch_id(connection):
    cursor = connection.execute(
        "INSERT INTO batches (started_at, rules_sha256, status)"
        " VALUES ('2026-01-05T00:00:00+00:00', ?, 'running')",
        ("0" * 64,),
    )
    return cursor.lastrowid
