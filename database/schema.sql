CREATE TABLE IF NOT EXISTS products (
    product_id  integer PRIMARY KEY,
    name        text NOT NULL,
    category    text NOT NULL,
    list_price  numeric(12, 2)
);

CREATE TABLE IF NOT EXISTS product_costs (
    product_id      integer NOT NULL REFERENCES products,
    effective_from  date NOT NULL,
    unit_cost       numeric(12, 2),
    PRIMARY KEY (product_id, effective_from)
);

CREATE TABLE IF NOT EXISTS customers (
    customer_id       integer PRIMARY KEY,
    first_order_date  date NOT NULL,
    region            text NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    order_id      integer PRIMARY KEY,
    order_number  text NOT NULL,
    customer_id   integer NOT NULL REFERENCES customers,
    order_date    date NOT NULL,
    region        text NOT NULL
);

CREATE TABLE IF NOT EXISTS order_items (
    order_item_id    integer PRIMARY KEY,
    order_id         integer NOT NULL REFERENCES orders,
    product_id       integer NOT NULL REFERENCES products,
    quantity         integer NOT NULL CHECK (quantity > 0),
    unit_price       numeric(12, 2),
    discount_amount  numeric(12, 2),
    unit_cost        numeric(12, 2)
);

CREATE TABLE IF NOT EXISTS shipments (
    shipment_id    integer PRIMARY KEY,
    order_id       integer NOT NULL REFERENCES orders,
    shipping_cost  numeric(12, 2)
);

CREATE TABLE IF NOT EXISTS returns (
    return_id      integer PRIMARY KEY,
    order_item_id  integer NOT NULL REFERENCES order_items,
    return_date    date NOT NULL,
    quantity       integer NOT NULL CHECK (quantity > 0),
    refund_amount  numeric(12, 2),
    restocked      boolean NOT NULL
);

CREATE INDEX IF NOT EXISTS orders_order_date_idx ON orders (order_date);
CREATE INDEX IF NOT EXISTS orders_customer_id_idx ON orders (customer_id);
CREATE INDEX IF NOT EXISTS order_items_order_id_idx ON order_items (order_id);
CREATE INDEX IF NOT EXISTS shipments_order_id_idx ON shipments (order_id);
CREATE INDEX IF NOT EXISTS returns_order_item_id_idx ON returns (order_item_id);

COMMENT ON COLUMN order_items.discount_amount IS 'Total discount for the line, not per unit';
COMMENT ON COLUMN order_items.unit_cost IS 'Supplier cost per unit on the order date';
COMMENT ON TABLE shipments IS
    'Order-level cost. Aggregate per order before joining to order_items, or it is double counted';
COMMENT ON COLUMN returns.restocked IS
    'True if the goods went back into stock, so their cost is removed from COGS';

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'datadetective_reader') THEN
        CREATE ROLE datadetective_reader LOGIN;
    END IF;
    EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database());
END
$$;

ALTER ROLE datadetective_reader SET default_transaction_read_only = on;
ALTER ROLE datadetective_reader SET statement_timeout = '10s';
GRANT USAGE ON SCHEMA public TO datadetective_reader;
GRANT SELECT ON products, product_costs, customers, orders, order_items, shipments, returns
    TO datadetective_reader;
