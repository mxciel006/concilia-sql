-- What happened in the last batches? A failed one has no result, so its
-- counts are zero.
WITH recent AS (
  SELECT id, started_at, status
  FROM batches
  ORDER BY id DESC
  LIMIT 10
)
SELECT
  b.id AS batch_id,
  b.started_at,
  b.status,
  COUNT(r.order_id) AS orders,
  COUNT(*) FILTER (WHERE r.status = 'matched') AS matched,
  COUNT(*) FILTER (WHERE r.status = 'divergent') AS divergent,
  COUNT(*) FILTER (WHERE r.status = 'pending') AS pending
FROM recent AS b
LEFT JOIN reconciliation_results AS r ON r.batch_id = b.id
GROUP BY b.id
ORDER BY b.id DESC;
