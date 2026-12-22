CREATE TABLE batches (
  id INTEGER PRIMARY KEY,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  rules_sha256 TEXT NOT NULL CHECK (length(rules_sha256) = 64),
  status TEXT NOT NULL CHECK (status IN ('running','completed','failed'))
) STRICT;

CREATE TABLE source_files (
  id INTEGER PRIMARY KEY,
  batch_id INTEGER NOT NULL REFERENCES batches(id),
  file_name TEXT NOT NULL,
  file_type TEXT NOT NULL CHECK (file_type IN ('csv','xml','pdf')),
  sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
  status TEXT NOT NULL CHECK (status IN ('accepted','rejected')),
  received_at TEXT NOT NULL
) STRICT;

-- A rejected file can be sent again after a fix; an accepted one cannot.
CREATE UNIQUE INDEX ux_source_files_accepted_hash
  ON source_files(sha256) WHERE status = 'accepted';

CREATE TABLE customers (
  id INTEGER PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL
) STRICT;

CREATE TABLE orders (
  id INTEGER PRIMARY KEY,
  order_number TEXT NOT NULL UNIQUE,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  source_file_id INTEGER NOT NULL REFERENCES source_files(id),
  ordered_on TEXT NOT NULL
) STRICT;

CREATE TABLE order_items (
  id INTEGER PRIMARY KEY,
  order_id INTEGER NOT NULL REFERENCES orders(id),
  sku TEXT NOT NULL,
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
  UNIQUE (order_id, sku)
) STRICT;

-- order_number has no foreign key on purpose: a delivery without an order is
-- an exception to report, and files may arrive in any order.
CREATE TABLE deliveries (
  id INTEGER PRIMARY KEY,
  delivery_code TEXT NOT NULL UNIQUE,
  order_number TEXT NOT NULL,
  source_file_id INTEGER NOT NULL REFERENCES source_files(id),
  delivered_on TEXT NOT NULL
) STRICT;

CREATE TABLE delivery_items (
  id INTEGER PRIMARY KEY,
  delivery_id INTEGER NOT NULL REFERENCES deliveries(id),
  sku TEXT NOT NULL,
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  UNIQUE (delivery_id, sku)
) STRICT;

-- order_number has no foreign key for the same reason as in deliveries.
CREATE TABLE payments (
  id INTEGER PRIMARY KEY,
  receipt_code TEXT NOT NULL UNIQUE,
  order_number TEXT NOT NULL,
  source_file_id INTEGER NOT NULL REFERENCES source_files(id),
  amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
  paid_on TEXT NOT NULL
) STRICT;

CREATE TABLE reconciliation_results (
  batch_id INTEGER NOT NULL REFERENCES batches(id),
  order_id INTEGER NOT NULL REFERENCES orders(id),
  status TEXT NOT NULL CHECK (status IN ('matched','divergent','pending')),
  PRIMARY KEY (batch_id, order_id)
) STRICT, WITHOUT ROWID;

CREATE TABLE exceptions (
  id INTEGER PRIMARY KEY,
  batch_id INTEGER NOT NULL REFERENCES batches(id),
  source_file_id INTEGER REFERENCES source_files(id),
  rule_code TEXT NOT NULL,
  reference_key TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('low','medium','high')),
  details TEXT NOT NULL,
  detected_at TEXT NOT NULL,
  resolved_at TEXT
) STRICT;

-- Only one open exception per problem; resolved ones stay as history.
CREATE UNIQUE INDEX ux_exceptions_open
  ON exceptions(rule_code, reference_key) WHERE resolved_at IS NULL;

CREATE TABLE audit_log (
  id INTEGER PRIMARY KEY,
  batch_id INTEGER REFERENCES batches(id),
  event TEXT NOT NULL,
  details TEXT NOT NULL,
  created_at TEXT NOT NULL
) STRICT;

CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;

CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;

CREATE INDEX ix_orders_customer ON orders(customer_id);
CREATE INDEX ix_deliveries_order_number ON deliveries(order_number);
CREATE INDEX ix_payments_order_number
  ON payments(order_number, amount_cents, paid_on);
CREATE INDEX ix_exceptions_batch_rule ON exceptions(batch_id, rule_code);

PRAGMA user_version = 1;
