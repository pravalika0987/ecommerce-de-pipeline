import logging

import pandas as pd, numpy as np

log = logging.getLogger(__name__)

def transform(t):
    orders=t["orders"].copy()
    for c in [c for c in orders.columns if "timestamp" in c or "date" in c]:
        orders[c]=pd.to_datetime(orders[c], errors="coerce")
    orders["is_approval_missing"]=orders.get("order_approved_at", pd.Series(index=orders.index)).isnull().astype(int)
    orders["delivery_days"]=(orders["order_delivered_customer_date"]-orders["order_purchase_timestamp"]).dt.days
    orders["delivery_delay"]=(orders["order_delivered_customer_date"]-orders["order_estimated_delivery_date"]).dt.days
    orders["order_month"]=orders["order_purchase_timestamp"].dt.strftime("%Y-%m")
    fact=orders.copy()
    if "customers" in t:
        fact=fact.merge(t["customers"][["customer_id","customer_unique_id","customer_state"]], on="customer_id", how="left", validate="many_to_one")
    if "items" in t:
        items=t["items"].copy()
        agg=items.groupby("order_id",as_index=False).agg(items_count=("order_item_id","count"),item_value=("price","sum"),freight=("freight_value","sum"))
        fact=fact.merge(agg,on="order_id",how="left")
    else:
        items=pd.DataFrame(); fact["item_value"]=np.nan; fact["freight"]=np.nan
    if "payments" in t:
        pay=t["payments"].groupby("order_id",as_index=False).agg(total_payment=("payment_value","sum"),max_installments=("payment_installments","max"))
        fact=fact.merge(pay,on="order_id",how="left")
    if "reviews" in t:
        rev=t["reviews"].groupby("order_id",as_index=False).agg(review_score=("review_score","mean"))
        fact=fact.merge(rev,on="order_id",how="left")
    fact["order_value"]=fact["item_value"].fillna(0)+fact["freight"].fillna(0)
    fact["payment_diff"]=(fact.get("total_payment",0)-fact["order_value"]).abs()
    # item-grain fact for category/seller revenue
    fact_items=items.copy()
    if "products" in t and not fact_items.empty:
        products=t["products"].copy()
        if "translation" in t: products=products.merge(t["translation"],on="product_category_name",how="left",validate="many_to_one")
        cols=[c for c in ["product_id","product_category_name","product_category_name_english"] if c in products]
        fact_items=fact_items.merge(products[cols],on="product_id",how="left",validate="many_to_one")
    out={"fact_orders":fact,"fact_order_items":fact_items}
    if "customers" in t: out["dim_customers"]=t["customers"].drop_duplicates("customer_id")
    if "products" in t: out["dim_products"]=products.drop_duplicates("product_id") if "translation" in t else t["products"].drop_duplicates("product_id")
    if "sellers" in t: out["dim_sellers"]=t["sellers"].drop_duplicates("seller_id")
    dates=pd.date_range(fact["order_purchase_timestamp"].min(),fact["order_purchase_timestamp"].max(),freq="D")
    out["dim_date"]=pd.DataFrame({"date":dates,"year":dates.year,"month":dates.month,"day":dates.day,"day_name":dates.day_name()})
    for name, dataframe in out.items():
        log.info("Transformed table=%s rows=%s", name, len(dataframe))
    return out
