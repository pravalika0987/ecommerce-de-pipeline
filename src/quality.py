import logging
log=logging.getLogger(__name__)
def run_quality_checks(tables):
    fact=tables["fact_orders"]; errors=[]
    if fact["order_id"].isnull().any(): errors.append("null order_id")
    if fact["order_id"].duplicated().any(): errors.append("duplicate order_id in fact_orders")
    if "total_payment" in fact and (fact["total_payment"]<0).any(): errors.append("negative total_payment")
    if "customer_unique_id" in fact: log.info("Missing customer_unique_id: %s", int(fact["customer_unique_id"].isnull().sum()))
    log.info("fact_orders rows=%s unique_orders=%s", len(fact), fact["order_id"].nunique())
    if errors: raise ValueError("Data quality failed: "+"; ".join(errors))
    log.info("Data quality checks passed")
