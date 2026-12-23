-- What still needs attention? One line per open exception, the most severe
-- first. The customer is empty when the order does not exist.
WITH open_exceptions AS (
  SELECT
    *,
    -- The reference is the order itself, unless the details name another one.
    COALESCE(json_extract(details, '$.order_number'), reference_key) AS order_number
  FROM exceptions
  WHERE resolved_at IS NULL
)
SELECT
  e.severity,
  e.rule_code,
  e.reference_key,
  e.order_number,
  c.name AS customer_name,
  e.details,
  f.file_name,
  e.detected_at
FROM open_exceptions AS e
LEFT JOIN source_files AS f ON f.id = e.source_file_id
LEFT JOIN orders AS o ON o.order_number = e.order_number
LEFT JOIN customers AS c ON c.id = o.customer_id
ORDER BY
  CASE e.severity WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
  e.rule_code,
  e.reference_key;
