import logging
log=logging.getLogger(__name__)
def run_quality_checks(tables):
    fact=tables["fact_orders"]; errors=[]
    for name, dataframe in tables.items():
        log.info("Quality input table=%s rows=%s", name, len(dataframe))
    if fact.empty: errors.append("empty fact_orders")
    if fact["order_id"].isnull().any(): errors.append("null order_id")
    if fact["order_id"].duplicated().any(): errors.append("duplicate order_id in fact_orders")
    if (
        "order_purchase_timestamp" in fact
        and fact["order_purchase_timestamp"].isnull().any()
    ):
        errors.append("null or invalid order_purchase_timestamp in fact_orders")
    if "total_payment" in fact and (fact["total_payment"]<0).any(): errors.append("negative total_payment")

    for table_name, key in [
        ("dim_customers", "customer_id"),
        ("dim_products", "product_id"),
        ("dim_sellers", "seller_id"),
    ]:
        dimension = tables.get(table_name)
        if dimension is None:
            continue
        if dimension[key].isnull().any():
            errors.append(f"null {key} in {table_name}")
        if dimension[key].duplicated().any():
            errors.append(f"duplicate {key} in {table_name}")

    if "fact_order_items" in tables:
        fact_items = tables["fact_order_items"]
        for key, dimension_name, dimension_key in [
            ("order_id", "fact_orders", "order_id"),
            ("product_id", "dim_products", "product_id"),
            ("seller_id", "dim_sellers", "seller_id"),
        ]:
            if fact_items[key].isnull().any():
                errors.append(f"null {key} in fact_order_items")
            if dimension_name not in tables:
                errors.append(
                    f"missing {dimension_name} for fact_order_items.{key} check"
                )
                continue
            if (
                fact_items[key].notnull()
                & ~fact_items[key].isin(tables[dimension_name][dimension_key])
            ).any():
                errors.append(
                    f"orphan {key} in fact_order_items: "
                    f"not found in {dimension_name}"
                )

    if "customer_unique_id" in fact: log.info("Missing customer_unique_id: %s", int(fact["customer_unique_id"].isnull().sum()))
    log.info("fact_orders rows=%s unique_orders=%s", len(fact), fact["order_id"].nunique())
    if errors:
        log.error("Quality checks failed error_count=%s errors=%s", len(errors), "; ".join(errors))
        raise ValueError("Data quality failed: "+"; ".join(errors))
    log.info("Quality checks passed tables=%s", len(tables))
