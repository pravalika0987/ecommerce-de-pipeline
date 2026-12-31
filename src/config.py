from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
DB_PATH = ROOT / "data" / "warehouse.db"
FILES = {
 "orders":"olist_orders_dataset.csv","customers":"olist_customers_dataset.csv",
 "items":"olist_order_items_dataset.csv","payments":"olist_order_payments_dataset.csv",
 "reviews":"olist_order_reviews_dataset.csv","products":"olist_products_dataset.csv",
 "sellers":"olist_sellers_dataset.csv","translation":"product_category_name_translation.csv"}
