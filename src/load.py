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


def _count_rows(conn, name, month=None):
    quoted_name = _quote_identifier(name)
    if month is not None and name == "fact_orders":
        query = f"SELECT COUNT(*) FROM {quoted_name} WHERE order_month=?"
        parameters = (month,)
    elif month is not None and name == "fact_order_items":
        query = (
            f"SELECT COUNT(*) FROM {quoted_name} WHERE order_id IN "
            "(SELECT order_id FROM fact_orders WHERE order_month=?)"
        )
        parameters = (month,)
    else:
        query = f"SELECT COUNT(*) FROM {quoted_name}"
        parameters = ()
    return conn.execute(query, parameters).fetchone()[0]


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
    scope = f"month={month}" if month is not None else "full"
    log.info("SQLite load started scope=%s", scope)
    conn = sqlite3.connect(DB_PATH)
    loaded_tables = []
    reconciliations = []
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

        for name, dataframe in loaded_tables:
            count_month = (
                month
                if month is not None and name in ("fact_orders", "fact_order_items")
                else None
            )
            expected_rows = len(dataframe)
            loaded_rows = _count_rows(conn, name, count_month)
            table_scope = f"month={count_month}" if count_month is not None else "full"
            if loaded_rows != expected_rows:
                log.error(
                    "Row reconciliation failed table=%s scope=%s "
                    "transformed_rows=%s loaded_rows=%s",
                    name,
                    table_scope,
                    expected_rows,
                    loaded_rows,
                )
                raise RuntimeError(
                    f"Row reconciliation failed for {name} ({table_scope}): "
                    f"transformed rows={expected_rows}, loaded rows={loaded_rows}"
                )
            reconciliations.append(
                (name, dataframe, table_scope, expected_rows, loaded_rows)
            )

        conn.commit()
    except Exception:
        log.exception("SQLite load failed scope=%s", scope)
        conn.rollback()
        raise
    finally:
        conn.close()

    for name, df, table_scope, expected_rows, loaded_rows in reconciliations:
        log.info(
            "Reconciliation passed table=%s scope=%s transformed_rows=%s "
            "loaded_rows=%s",
            name,
            table_scope,
            expected_rows,
            loaded_rows,
        )
        log.info(
            "Loaded SQLite table=%s rows=%s scope=%s",
            name,
            loaded_rows,
            table_scope,
        )
        df.to_csv(PROCESSED / f"{name}.csv", index=False)
