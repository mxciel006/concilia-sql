-- How long have the open exceptions been waiting? Only the calendar days
-- count, so the time of the day does not move an exception to another range.
WITH open_exceptions AS (
  SELECT
    CAST(julianday(date(:as_of)) - julianday(date(detected_at)) AS INTEGER)
      AS age_days
  FROM exceptions
  WHERE resolved_at IS NULL
)
SELECT
  CASE
    WHEN age_days <= 2 THEN '0-2'
    WHEN age_days <= 7 THEN '3-7'
    ELSE '8+'
  END AS days_open,
  COUNT(*) AS exceptions,
  ROUND(AVG(age_days), 1) AS average_days
FROM open_exceptions
GROUP BY days_open
ORDER BY MIN(age_days);
