import logging, sqlite3
from config import DB_PATH, PROCESSED
log=logging.getLogger(__name__)
def load(tables, month=None):
    PROCESSED.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        for name,df in tables.items():
            if df.empty: continue
            if month and name=="fact_orders":
                # Incremental + idempotent: replace only this month partition
                df=df[df["order_month"]==month]
                try: conn.execute("DELETE FROM fact_orders WHERE order_month=?", (month,))
                except sqlite3.OperationalError: pass
                df.to_sql(name,conn,if_exists="append",index=False)
            else:
                df.to_sql(name,conn,if_exists="replace",index=False)
            df.to_csv(PROCESSED/f"{name}.csv",index=False)
            log.info("Loaded %s rows=%s",name,len(df))
