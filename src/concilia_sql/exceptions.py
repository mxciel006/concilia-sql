"""Open, update and resolve the exceptions found by the reconciliation."""

import json
import sqlite3
from datetime import UTC, datetime
from importlib.resources import files

from concilia_sql.rules import Rules

DETECTION_QUERIES = ("detect_problems.sql", "duplicate_payments.sql")

CREATE_DETECTED = """
CREATE TEMP TABLE detected_problems (
  rule_code TEXT NOT NULL,
  reference_key TEXT NOT NULL,
  source_file_id INTEGER NOT NULL,
  details TEXT NOT NULL,
  PRIMARY KEY (rule_code, reference_key)
) STRICT, WITHOUT ROWID
"""

RESOLVE_GONE = """
UPDATE exceptions
SET resolved_at = :now
WHERE resolved_at IS NULL
  AND NOT EXISTS (
    SELECT 1 FROM detected_problems AS p
    WHERE p.rule_code = exceptions.rule_code
      AND p.reference_key = exceptions.reference_key
  )
"""

# An exception that is still open keeps its first batch and detection date.
# A resolved one is never touched: if the problem returns, it is a new row.
OPEN_OR_UPDATE = """
INSERT INTO exceptions
  (batch_id, source_file_id, rule_code, reference_key, severity, details,
   detected_at)
SELECT
  :batch_id, p.source_file_id, p.rule_code, p.reference_key, s.value, p.details,
  :now
FROM detected_problems AS p
JOIN json_each(:severity) AS s ON s.key = p.rule_code
WHERE TRUE
ON CONFLICT (rule_code, reference_key) WHERE resolved_at IS NULL
DO UPDATE SET severity = excluded.severity, details = excluded.details
"""


def track_exceptions(
    connection: sqlite3.Connection, rules: Rules, batch_id: int
) -> dict[str, int]:
    """Make the open exceptions match the problems that exist now.

    Must run inside the caller's transaction. Running it again without new
    data changes nothing.
    """
    limits = {
        "amount_tolerance_cents": rules.amount_tolerance_cents,
        "duplicate_window_days": rules.duplicate_window_days,
    }
    now = datetime.now(UTC).isoformat(timespec="seconds")

    connection.execute(CREATE_DETECTED)
    for name in DETECTION_QUERIES:
        query = files("concilia_sql").joinpath("sql", name).read_text("utf-8")
        connection.execute(query, limits)
    resolved = connection.execute(RESOLVE_GONE, {"now": now}).rowcount
    kept = _count_open(connection)
    connection.execute(
        OPEN_OR_UPDATE,
        {
            "batch_id": batch_id,
            "now": now,
            "severity": json.dumps(dict(rules.severity)),
        },
    )
    connection.execute("DROP TABLE detected_problems")

    total = _count_open(connection)
    return {
        "exceptions_opened": total - kept,
        "exceptions_resolved": resolved,
        "exceptions_open": total,
    }


def _count_open(connection: sqlite3.Connection) -> int:
    query = "SELECT count(*) FROM exceptions WHERE resolved_at IS NULL"
    return connection.execute(query).fetchone()[0]
