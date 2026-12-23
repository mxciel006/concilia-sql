-- Which rules cause most of the problems? Resolved exceptions also count,
-- because the goal is to find what keeps happening.
WITH totals AS (
  SELECT
    rule_code,
    COUNT(*) AS occurrences,
    SUM(resolved_at IS NULL) AS still_open
  FROM exceptions
  GROUP BY rule_code
)
SELECT
  RANK() OVER (ORDER BY occurrences DESC) AS position,
  rule_code,
  occurrences,
  still_open,
  ROUND(
    100.0 * SUM(occurrences) OVER (
      ORDER BY occurrences DESC, rule_code ROWS UNBOUNDED PRECEDING
    ) / SUM(occurrences) OVER (),
    1
  ) AS cumulative_pct
FROM totals
ORDER BY position, rule_code;
