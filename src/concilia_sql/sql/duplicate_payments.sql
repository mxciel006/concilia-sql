-- Point out payments that look like a repetition of the previous one: same
-- order, same amount and only a few days apart. The receipt codes differ, so
-- a UNIQUE constraint cannot catch them.
--
-- Equal installments are not a problem while they fit in the order total. A
-- payment for an unknown order has no total to compare, so it is reported.
INSERT INTO detected_problems (rule_code, reference_key, source_file_id, details)
WITH ordered AS (
  SELECT o.order_number, SUM(oi.quantity * oi.unit_price_cents) AS total_cents
  FROM orders AS o
  JOIN order_items AS oi ON oi.order_id = o.id
  GROUP BY o.order_number
),
sequenced AS (
  SELECT
    receipt_code,
    order_number,
    source_file_id,
    amount_cents,
    paid_on,
    LAG(receipt_code) OVER same_payment AS previous_receipt,
    LAG(paid_on) OVER same_payment AS previous_paid_on,
    SUM(amount_cents) OVER (PARTITION BY order_number) AS paid_cents
  FROM payments
  WINDOW same_payment AS (
    PARTITION BY order_number, amount_cents ORDER BY paid_on, id
  )
)
SELECT
  'duplicate_payment',
  s.receipt_code,
  s.source_file_id,
  json_object(
    'order_number', s.order_number,
    'amount_cents', s.amount_cents,
    'previous_receipt', s.previous_receipt,
    'days_apart', CAST(julianday(s.paid_on) - julianday(s.previous_paid_on) AS INTEGER)
  )
FROM sequenced AS s
LEFT JOIN ordered AS t ON t.order_number = s.order_number
WHERE julianday(s.paid_on) - julianday(s.previous_paid_on) <= :duplicate_window_days
  AND (
    t.total_cents IS NULL
    OR s.paid_cents > t.total_cents + :amount_tolerance_cents
  );
