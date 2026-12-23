-- Give each order one status in the batch:
--   pending    nothing was delivered, or nothing was paid
--   divergent  a quantity or the total paid does not match the order
--   matched    everything matches, within the amount tolerance
--
-- Each side is summed before the join. Joining first would multiply the
-- values of an order that has two deliveries and two payments.
INSERT INTO reconciliation_results (batch_id, order_id, status)
WITH ordered AS (
  SELECT order_id, SUM(quantity * unit_price_cents) AS total_cents
  FROM order_items
  GROUP BY order_id
),
-- Ordered items count up and delivered items count down, so a correct item
-- ends in zero. This also finds an item that was delivered but not ordered.
movements AS (
  SELECT o.order_number, oi.sku, oi.quantity
  FROM order_items AS oi
  JOIN orders AS o ON o.id = oi.order_id
  UNION ALL
  SELECT d.order_number, di.sku, -di.quantity
  FROM delivery_items AS di
  JOIN deliveries AS d ON d.id = di.delivery_id
),
item_gaps AS (
  SELECT order_number, sku
  FROM movements
  GROUP BY order_number, sku
  HAVING SUM(quantity) <> 0
),
paid AS (
  SELECT order_number, SUM(amount_cents) AS paid_cents
  FROM payments
  GROUP BY order_number
)
SELECT
  :batch_id,
  o.id,
  CASE
    WHEN NOT EXISTS (
      SELECT 1 FROM deliveries AS d WHERE d.order_number = o.order_number
    ) THEN 'pending'
    -- A free order has nothing to pay, so it does not wait for a payment.
    WHEN p.order_number IS NULL AND t.total_cents > 0 THEN 'pending'
    WHEN EXISTS (
      SELECT 1 FROM item_gaps AS g WHERE g.order_number = o.order_number
    ) THEN 'divergent'
    WHEN ABS(t.total_cents - COALESCE(p.paid_cents, 0)) > :amount_tolerance_cents
      THEN 'divergent'
    ELSE 'matched'
  END
FROM orders AS o
JOIN ordered AS t ON t.order_id = o.id
LEFT JOIN paid AS p ON p.order_number = o.order_number
WHERE TRUE -- SQLite needs a WHERE between a SELECT and ON CONFLICT.
ON CONFLICT (batch_id, order_id) DO UPDATE SET status = excluded.status;
