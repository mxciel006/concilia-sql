import pytest

from concilia_sql.db import connect, initialize


@pytest.fixture
def connection():
    connection = connect(":memory:")
    initialize(connection)
    yield connection
    connection.close()
