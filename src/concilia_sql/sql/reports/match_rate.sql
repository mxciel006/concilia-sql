-- How many orders match in each batch, and how much did it change since the
-- previous one, in percentage points?
WITH rates AS (
  SELECT
    batch_id,
    COUNT(*) AS orders,
    ROUND(100.0 * SUM(status = 'matched') / COUNT(*), 1) AS matched_pct
  FROM reconciliation_results
  GROUP BY batch_id
)
SELECT
  batch_id,
  orders,
  matched_pct,
  ROUND(matched_pct - LAG(matched_pct) OVER (ORDER BY batch_id), 1) AS change_pp
FROM rates
ORDER BY batch_id;
