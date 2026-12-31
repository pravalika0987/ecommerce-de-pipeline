import logging
import sqlite3

import pandas as pd

from config import DB_PATH, PROCESSED

log = logging.getLogger(__name__)

ORDER_ID_DELETE_BATCH_SIZE = 900
PRIMARY_KEYS = {
    "fact_orders": ("order_id",),
    "fact_order_items": ("order_id", "order_item_id"),
    "dim_customers": ("customer_id",),
    "dim_products": ("product_id",),
    "dim_sellers": ("seller_id",),
    "dim_date": ("date",),
}


def _quote_identifier(name):
    return '"' + name.replace('"', '""') + '"'


def _sqlite_type(series):
    dtype = series.dtype
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return "TIMESTAMP"
    if pd.api.types.is_bool_dtype(dtype) or pd.api.types.is_integer_dtype(dtype):
        return "INTEGER"
    if pd.api.types.is_float_dtype(dtype):
        return "REAL"
    return "TEXT"


def _sqlite_value(value):
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime().isoformat(sep=" ")
    if hasattr(value, "item"):
        return value.item()
    return value


def _insert_rows(df, name, conn):
    columns = list(df.columns)
    if not columns:
        raise ValueError(f"Cannot load {name}: DataFrame has no columns")
    quoted_columns = ", ".join(_quote_identifier(column) for column in columns)
    placeholders = ", ".join("?" for _ in columns)
    rows = (
        tuple(_sqlite_value(value) for value in row)
        for row in df.itertuples(index=False, name=None)
    )
    conn.executemany(
        f"INSERT INTO {_quote_identifier(name)} ({quoted_columns}) "
        f"VALUES ({placeholders})",
        rows,
    )


def _create_table(df, name, conn):
    primary_key = PRIMARY_KEYS.get(name, ())
    column_names = list(df.columns)
    missing_keys = [key for key in primary_key if key not in column_names]
    if missing_keys:
        raise ValueError(
            f"Cannot add primary key to {name}; missing columns: "
            f"{', '.join(missing_keys)}"
        )

    definitions = []
    for column_name in column_names:
        column_type = _sqlite_type(df[column_name])
        not_null = " NOT NULL" if column_name in primary_key else ""
        definitions.append(
            f"{_quote_identifier(column_name)} {column_type}{not_null}"
        )
    if primary_key:
        primary_key_sql = ", ".join(
            _quote_identifier(key) for key in primary_key
        )
        definitions.append(f"PRIMARY KEY ({primary_key_sql})")

    conn.execute(
        f"CREATE TABLE {_quote_identifier(name)} ({', '.join(definitions)})"
    )
    _insert_rows(df, name, conn)


def _replace_table(df, name, conn):
    conn.execute(f"DROP TABLE IF EXISTS {_quote_identifier(name)}")
    _create_table(df, name, conn)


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
    conn = sqlite3.connect(DB_PATH)
    loaded_tables = []
    try:
        conn.execute("BEGIN")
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
                if _table_exists(conn, name):
                    _insert_rows(df, name, conn)
                else:
                    _replace_table(df, name, conn)
            elif month is not None and name == "fact_order_items":
                df = df[df["order_id"].isin(month_order_ids)]
                if _table_exists(conn, name):
                    _insert_rows(df, name, conn)
                else:
                    _replace_table(df, name, conn)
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
                _replace_table(df, name, conn)

            loaded_tables.append((name, df))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    for name, df in loaded_tables:
        df.to_csv(PROCESSED / f"{name}.csv", index=False)
        log.info("Loaded %s rows=%s", name, len(df))
