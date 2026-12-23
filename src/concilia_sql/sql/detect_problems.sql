-- List every problem that exists now, with the values that explain it.
-- The rules here must agree with reconcile.sql: an order is matched only when
-- it has no problem, and pending only when a delivery or a payment is missing.
INSERT INTO detected_problems (rule_code, reference_key, source_file_id, details)
WITH ordered AS (
  SELECT order_id, SUM(quantity * unit_price_cents) AS total_cents
  FROM order_items
  GROUP BY order_id
),
paid AS (
  SELECT order_number, SUM(amount_cents) AS paid_cents
  FROM payments
  GROUP BY order_number
),
summary AS (
  SELECT
    o.order_number,
    o.source_file_id,
    t.total_cents,
    p.paid_cents,
    EXISTS (
      SELECT 1 FROM deliveries AS d WHERE d.order_number = o.order_number
    ) AS was_delivered
  FROM orders AS o
  JOIN ordered AS t ON t.order_id = o.id
  LEFT JOIN paid AS p ON p.order_number = o.order_number
),
movements AS (
  SELECT o.order_number, oi.sku, oi.quantity AS ordered, 0 AS delivered
  FROM order_items AS oi
  JOIN orders AS o ON o.id = oi.order_id
  UNION ALL
  SELECT d.order_number, di.sku, 0, di.quantity
  FROM delivery_items AS di
  JOIN deliveries AS d ON d.id = di.delivery_id
),
item_gaps AS (
  SELECT
    order_number,
    sku,
    SUM(ordered) AS ordered,
    SUM(delivered) AS delivered
  FROM movements
  GROUP BY order_number, sku
  HAVING SUM(ordered) <> SUM(delivered)
  ORDER BY order_number, sku
),
quantity_gaps AS (
  SELECT
    order_number,
    json_group_array(
      json_object('sku', sku, 'ordered', ordered, 'delivered', delivered)
    ) AS items
  FROM item_gaps
  GROUP BY order_number
)
SELECT
  'missing_delivery',
  order_number,
  source_file_id,
  json_object('total_cents', total_cents)
FROM summary
WHERE NOT was_delivered

UNION ALL
SELECT
  'missing_payment',
  order_number,
  source_file_id,
  json_object('total_cents', total_cents)
FROM summary
WHERE paid_cents IS NULL AND total_cents > 0

UNION ALL
SELECT
  'quantity_mismatch',
  s.order_number,
  s.source_file_id,
  json_object('items', json(g.items))
FROM summary AS s
JOIN quantity_gaps AS g ON g.order_number = s.order_number
WHERE s.was_delivered

UNION ALL
SELECT
  'amount_mismatch',
  order_number,
  source_file_id,
  json_object('total_cents', total_cents, 'paid_cents', paid_cents)
FROM summary
WHERE ABS(total_cents - paid_cents) > :amount_tolerance_cents

UNION ALL
SELECT
  'delivery_without_order',
  d.delivery_code,
  d.source_file_id,
  json_object('order_number', d.order_number)
FROM deliveries AS d
WHERE NOT EXISTS (SELECT 1 FROM orders AS o WHERE o.order_number = d.order_number)

UNION ALL
SELECT
  'payment_without_order',
  p.receipt_code,
  p.source_file_id,
  json_object('order_number', p.order_number, 'amount_cents', p.amount_cents)
FROM payments AS p
WHERE NOT EXISTS (SELECT 1 FROM orders AS o WHERE o.order_number = p.order_number);
