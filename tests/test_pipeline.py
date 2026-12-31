import sqlite3
from pathlib import Path
DB = Path(__file__).resolve().parents[1] / "data" / "warehouse.db"
def q(sql):
    with sqlite3.connect(DB) as c:
        return c.execute(sql).fetchone()[0]
def test_full_load_count():
    assert q("SELECT COUNT(*) FROM fact_orders") == 99441
def test_full_load_item_count():
    assert q("SELECT COUNT(*) FROM fact_order_items") == 112650
def test_fact_orders_grain():
    assert q("SELECT COUNT(*) FROM fact_orders") == q("SELECT COUNT(DISTINCT order_id) FROM fact_orders")
def test_no_negative_payment():
    assert q("SELECT COUNT(*) FROM fact_orders WHERE total_payment < 0") == 0
def test_january_2018_count():
    assert q("SELECT COUNT(*) FROM fact_orders WHERE order_month='2018-01'") == 7269
def test_fact_order_items_foreign_keys():
    assert q("""
        SELECT COUNT(*) FROM fact_order_items i
        LEFT JOIN fact_orders o ON i.order_id=o.order_id
        WHERE o.order_id IS NULL
    """) == 0
    assert q("""
        SELECT COUNT(*) FROM fact_order_items i
        LEFT JOIN dim_products p ON i.product_id=p.product_id
        WHERE p.product_id IS NULL
    """) == 0
    assert q("""
        SELECT COUNT(*) FROM fact_order_items i
        LEFT JOIN dim_sellers s ON i.seller_id=s.seller_id
        WHERE s.seller_id IS NULL
    """) == 0