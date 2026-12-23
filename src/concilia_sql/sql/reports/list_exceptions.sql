-- What still needs attention, or what was already solved? One line per
-- exception, the most severe first. A filter that is NULL is ignored, and the
-- customer is empty when the order does not exist.
WITH chosen AS (
  SELECT
    *,
    -- The reference is the order itself, unless the details name another one.
    COALESCE(json_extract(details, '$.order_number'), reference_key) AS order_number
  FROM exceptions
  WHERE (resolved_at IS NOT NULL) = :resolved
    AND (:severity IS NULL OR severity = :severity)
    AND (:rule_code IS NULL OR rule_code = :rule_code)
)
SELECT
  e.severity,
  e.rule_code,
  e.reference_key,
  e.order_number,
  c.name AS customer_name,
  e.details,
  f.file_name,
  e.detected_at,
  e.resolved_at,
  COUNT(*) OVER () AS total
FROM chosen AS e
LEFT JOIN source_files AS f ON f.id = e.source_file_id
LEFT JOIN orders AS o ON o.order_number = e.order_number
LEFT JOIN customers AS c ON c.id = o.customer_id
ORDER BY
  CASE e.severity WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
  e.rule_code,
  e.reference_key,
  e.id
LIMIT :limit OFFSET :offset;
