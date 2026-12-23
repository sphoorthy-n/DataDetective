import psycopg
import pytest

from database.connection import connect_owner, connect_readonly
from database.seed_data import TABLES, generate, load_scenario

MONTHLY_PROFIT = """
WITH item_totals AS (
    SELECT i.order_id,
           sum(i.quantity * i.unit_price - i.discount_amount
               - coalesce(r.refund_amount, 0)) AS net_revenue,
           sum(CASE WHEN r.restocked THEN 0 ELSE i.quantity * i.unit_cost END) AS cogs
    FROM order_items i
    LEFT JOIN returns r USING (order_item_id)
    GROUP BY i.order_id
),
shipping AS (
    SELECT order_id, sum(shipping_cost) AS shipping_cost
    FROM shipments
    GROUP BY order_id
)
SELECT to_char(o.order_date, 'YYYY-MM') AS month,
       sum(net_revenue) AS net_revenue,
       sum(cogs) AS cogs,
       sum(shipping_cost) AS shipping,
       sum(net_revenue - cogs - shipping_cost) AS profit
FROM orders o
JOIN item_totals USING (order_id)
JOIN shipping USING (order_id)
GROUP BY month
ORDER BY month
"""


@pytest.fixture
def reader():
    with connect_readonly() as conn:
        yield conn
        conn.rollback()


def test_every_row_was_loaded(reader):
    for name, frame in generate(load_scenario()).items():
        loaded = reader.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
        assert loaded == len(frame), name


def test_november_revenue_rises_but_profit_falls(reader):
    months = {row[0]: row[1:] for row in reader.execute(MONTHLY_PROFIT)}
    october, november = months["2026-10"], months["2026-11"]
    revenue_change = november[0] / october[0] - 1
    profit_change = november[3] / october[3] - 1
    assert 0.15 < revenue_change < 0.25
    assert -0.45 < profit_change < -0.35


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("command", ["DELETE FROM {}", "TRUNCATE {}", "DROP TABLE {}"])
def test_reader_cannot_change_data(reader, table, command):
    reader.execute("SET TRANSACTION READ WRITE")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        reader.execute(command.format(table))


def test_reader_is_read_only_by_default(reader):
    assert reader.execute("SHOW transaction_read_only").fetchone()[0] == "on"


def test_reader_cannot_become_the_owner(reader):
    with connect_owner() as owner:
        owner_name = owner.info.user
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        reader.execute(f'SET ROLE "{owner_name}"')
