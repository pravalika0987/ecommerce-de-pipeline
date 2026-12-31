import logging
import sqlite3

from config import DB_PATH, PROCESSED

log = logging.getLogger(__name__)

ORDER_ID_DELETE_BATCH_SIZE = 900


def _table_exists(conn, name):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone() is not None


def _delete_order_items(conn, order_ids):
    for start in range(0, len(order_ids), ORDER_ID_DELETE_BATCH_SIZE):
        batch = order_ids[start : start + ORDER_ID_DELETE_BATCH_SIZE]
        placeholders = ",".join("?" for _ in batch)
        conn.execute(
            f"DELETE FROM fact_order_items WHERE order_id IN ({placeholders})",
            batch,
        )


def load(tables, month=None):
    PROCESSED.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        month_orders = None
        month_order_ids = []
        if month is not None:
            month_orders = tables["fact_orders"].loc[
                tables["fact_orders"]["order_month"] == month
            ]
            month_order_ids = month_orders["order_id"].dropna().tolist()
            existing_order_ids = []

            if _table_exists(conn, "fact_orders"):
                existing_order_ids = [
                    row[0]
                    for row in conn.execute(
                        "SELECT order_id FROM fact_orders WHERE order_month=?",
                        (month,),
                    )
                ]

            order_ids_to_replace = list(
                dict.fromkeys(month_order_ids + existing_order_ids)
            )
            if order_ids_to_replace and _table_exists(conn, "fact_order_items"):
                _delete_order_items(conn, order_ids_to_replace)
            if _table_exists(conn, "fact_orders"):
                conn.execute(
                    "DELETE FROM fact_orders WHERE order_month=?",
                    (month,),
                )

        for name, df in tables.items():
            if month is not None and name == "fact_orders":
                df = month_orders
                df.to_sql(name, conn, if_exists="append", index=False)
            elif month is not None and name == "fact_order_items":
                df = df[df["order_id"].isin(month_order_ids)]
                df.to_sql(name, conn, if_exists="append", index=False)
            else:
                if df.empty:
                    continue
                # Dimensions are fully replaced during an incremental fact load.
                if month is not None:
                    log.info(
                        "Refreshing %s with full replacement during month=%s",
                        name,
                        month,
                    )
                df.to_sql(name, conn, if_exists="replace", index=False)

            df.to_csv(PROCESSED / f"{name}.csv", index=False)
            log.info("Loaded %s rows=%s", name, len(df))
