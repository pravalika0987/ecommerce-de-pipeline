import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import extract as extract_module
import load as load_module
from quality import run_quality_checks
from transform import transform


def _sample_tables():
    return {
        "fact_orders": pd.DataFrame(
            {
                "order_id": ["jan-1", "jan-2", "feb-1"],
                "order_month": ["2018-01", "2018-01", "2018-02"],
                "total_payment": [10.0, 20.0, 30.0],
            }
        ),
        "fact_order_items": pd.DataFrame(
            {
                "order_id": ["jan-1", "jan-1", "jan-2", "feb-1"],
                "order_item_id": [1, 2, 1, 1],
                "product_id": ["p1", "p2", "p1", "p2"],
                "seller_id": ["s1", "s1", "s2", "s2"],
            }
        ),
        "dim_customers": pd.DataFrame({"customer_id": ["c1", "c2"]}),
        "dim_products": pd.DataFrame({"product_id": ["p1", "p2"]}),
        "dim_sellers": pd.DataFrame({"seller_id": ["s1", "s2"]}),
        "dim_date": pd.DataFrame({"date": ["2018-01-01", "2018-02-01"]}),
    }


def _primary_key_columns(conn, table):
    rows = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
    return tuple(row[1] for row in sorted((row for row in rows if row[5]), key=lambda row: row[5]))


def _count(conn, table, where="", parameters=()):
    return conn.execute(
        f'SELECT COUNT(*) FROM "{table}" {where}',
        parameters,
    ).fetchone()[0]


def _database_snapshot(database):
    conn = sqlite3.connect(database)
    try:
        names = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
        ]
        return {
            name: sorted(conn.execute(f'SELECT * FROM "{name}"').fetchall())
            for name in names
        }
    finally:
        conn.close()


def test_full_load_writes_all_rows_and_primary_keys(tmp_path, monkeypatch, caplog):
    database = tmp_path / "warehouse.db"
    monkeypatch.setattr(load_module, "DB_PATH", database)
    monkeypatch.setattr(load_module, "PROCESSED", tmp_path / "processed")
    tables = _sample_tables()

    with caplog.at_level("INFO"):
        load_module.load(tables)

    with sqlite3.connect(database) as conn:
        assert _count(conn, "fact_orders") == len(tables["fact_orders"])
        assert _count(conn, "fact_order_items") == len(tables["fact_order_items"])
        assert _primary_key_columns(conn, "fact_orders") == ("order_id",)
        assert _primary_key_columns(conn, "fact_order_items") == (
            "order_id",
            "order_item_id",
        )
        assert _primary_key_columns(conn, "dim_customers") == ("customer_id",)
        assert _primary_key_columns(conn, "dim_products") == ("product_id",)
        assert _primary_key_columns(conn, "dim_sellers") == ("seller_id",)
        assert _primary_key_columns(conn, "dim_date") == ("date",)
    assert (
        "Reconciliation passed table=fact_orders scope=full "
        "transformed_rows=3 loaded_rows=3"
    ) in caplog.text
    assert (
        "Reconciliation passed table=fact_order_items scope=full "
        "transformed_rows=4 loaded_rows=4"
    ) in caplog.text


def test_incremental_january_rerun_does_not_duplicate_rows(
    tmp_path, monkeypatch, caplog
):
    database = tmp_path / "warehouse.db"
    monkeypatch.setattr(load_module, "DB_PATH", database)
    monkeypatch.setattr(load_module, "PROCESSED", tmp_path / "processed")
    tables = _sample_tables()

    with caplog.at_level("INFO"):
        load_module.load(tables)
        load_module.load(tables, month="2018-01")
        load_module.load(tables, month="2018-01")

    with sqlite3.connect(database) as conn:
        assert _count(conn, "fact_orders") == 3
        assert _count(
            conn,
            "fact_orders",
            "WHERE order_month=?",
            ("2018-01",),
        ) == 2
        assert _count(conn, "fact_order_items") == 4
        assert _count(
            conn,
            "fact_order_items",
            "WHERE order_id IN "
            "(SELECT order_id FROM fact_orders WHERE order_month=?)",
            ("2018-01",),
        ) == 3
        assert conn.execute(
            "SELECT COUNT(*) FROM ("
            "SELECT order_id, order_item_id FROM fact_order_items "
            "GROUP BY order_id, order_item_id HAVING COUNT(*) > 1"
            ")"
        ).fetchone()[0] == 0
    assert (
        "Reconciliation passed table=fact_order_items "
        "scope=month=2018-01 transformed_rows=3 loaded_rows=3"
    ) in caplog.text


def test_missing_required_csv_raises_with_filename(tmp_path, monkeypatch):
    monkeypatch.setattr(extract_module, "RAW", tmp_path)
    missing_filename = extract_module.FILES["customers"]
    for filename in extract_module.FILES.values():
        if filename != missing_filename:
            pd.DataFrame({"sample": [1]}).to_csv(tmp_path / filename, index=False)

    with pytest.raises(FileNotFoundError, match=missing_filename):
        extract_module.extract()


@pytest.mark.parametrize(
    ("table_name", "key", "message"),
    [
        ("fact_orders", "order_id", "duplicate order_id in fact_orders"),
        ("dim_customers", "customer_id", "duplicate customer_id in dim_customers"),
        ("dim_products", "product_id", "duplicate product_id in dim_products"),
        ("dim_sellers", "seller_id", "duplicate seller_id in dim_sellers"),
    ],
)
def test_duplicate_business_key_fails_quality_checks(table_name, key, message):
    tables = _sample_tables()
    frame = tables[table_name]
    frame.loc[len(frame)] = frame.iloc[0]

    with pytest.raises(ValueError, match=message):
        run_quality_checks(tables)


def test_null_important_keys_fail_quality_checks():
    tables = _sample_tables()
    tables["fact_orders"].loc[0, "order_id"] = None
    tables["dim_customers"].loc[0, "customer_id"] = None
    tables["dim_products"].loc[0, "product_id"] = None
    tables["dim_sellers"].loc[0, "seller_id"] = None
    tables["fact_order_items"].loc[0, ["order_id", "product_id", "seller_id"]] = None

    with pytest.raises(ValueError) as error:
        run_quality_checks(tables)

    message = str(error.value)
    for expected in [
        "null order_id",
        "null customer_id in dim_customers",
        "null product_id in dim_products",
        "null seller_id in dim_sellers",
        "null order_id in fact_order_items",
        "null product_id in fact_order_items",
        "null seller_id in fact_order_items",
    ]:
        assert expected in message


def test_orphan_item_keys_fail_quality_checks():
    tables = _sample_tables()
    tables["fact_order_items"].loc[
        0, ["order_id", "product_id", "seller_id"]
    ] = "missing"

    with pytest.raises(ValueError) as error:
        run_quality_checks(tables)

    message = str(error.value)
    assert "orphan order_id in fact_order_items" in message
    assert "orphan product_id in fact_order_items" in message
    assert "orphan seller_id in fact_order_items" in message


def test_transform_keeps_orders_with_empty_items():
    orders = pd.DataFrame(
        {
            "order_id": ["o1"],
            "order_purchase_timestamp": ["2018-01-01"],
            "order_delivered_customer_date": ["2018-01-02"],
            "order_estimated_delivery_date": ["2018-01-03"],
        }
    )
    items = pd.DataFrame(
        columns=["order_id", "order_item_id", "price", "freight_value"]
    )
    products = pd.DataFrame(
        {"product_id": ["p1"], "product_category_name": ["category"]}
    )
    translation = pd.DataFrame(
        {
            "product_category_name": ["category"],
            "product_category_name_english": ["translated"],
        }
    )

    result = transform(
        {
            "orders": orders,
            "items": items,
            "products": products,
            "translation": translation,
        }
    )

    assert len(result["fact_orders"]) == 1
    assert result["fact_order_items"].empty
    assert result["fact_orders"].loc[0, "order_value"] == 0
    assert result["dim_products"].loc[0, "product_category_name_english"] == "translated"


def test_transform_fails_when_required_order_column_is_missing():
    orders = pd.DataFrame(
        {
            "order_id": ["o1"],
            "order_purchase_timestamp": ["2018-01-01"],
            "order_delivered_customer_date": ["2018-01-02"],
        }
    )

    with pytest.raises(KeyError, match="order_estimated_delivery_date"):
        transform({"orders": orders})


def test_transform_coerces_invalid_order_date():
    orders = pd.DataFrame(
        {
            "order_id": ["valid", "invalid"],
            "order_purchase_timestamp": ["2018-01-01", "not-a-date"],
            "order_delivered_customer_date": ["2018-01-02", "2018-01-03"],
            "order_estimated_delivery_date": ["2018-01-03", "2018-01-04"],
        }
    )

    fact = transform({"orders": orders})["fact_orders"]

    assert pd.isna(fact.loc[1, "order_purchase_timestamp"])
    assert pd.isna(fact.loc[1, "order_month"])
    assert len(fact) == 2


def test_quality_rejects_empty_fact_orders():
    tables = _sample_tables()
    tables["fact_orders"] = tables["fact_orders"].iloc[0:0]

    with pytest.raises(ValueError, match="empty fact_orders"):
        run_quality_checks(tables)


def test_quality_rejects_invalid_purchase_timestamp():
    tables = _sample_tables()
    tables["fact_orders"]["order_purchase_timestamp"] = [
        pd.Timestamp("2018-01-01"),
        pd.NaT,
        pd.Timestamp("2018-02-01"),
    ]

    with pytest.raises(
        ValueError,
        match="null or invalid order_purchase_timestamp in fact_orders",
    ):
        run_quality_checks(tables)


def test_incremental_month_with_no_orders_removes_old_month_slice(
    tmp_path, monkeypatch
):
    database = tmp_path / "warehouse.db"
    monkeypatch.setattr(load_module, "DB_PATH", database)
    monkeypatch.setattr(load_module, "PROCESSED", tmp_path / "processed")
    tables = _sample_tables()
    load_module.load(tables)

    january_order_ids = set(
        tables["fact_orders"].loc[
            tables["fact_orders"]["order_month"] == "2018-01",
            "order_id",
        ]
    )
    tables["fact_orders"] = tables["fact_orders"].loc[
        tables["fact_orders"]["order_month"] != "2018-01"
    ]
    tables["fact_order_items"] = tables["fact_order_items"].loc[
        ~tables["fact_order_items"]["order_id"].isin(january_order_ids)
    ]

    load_module.load(tables, month="2018-01")

    with sqlite3.connect(database) as conn:
        assert _count(conn, "fact_orders") == 1
        assert _count(
            conn,
            "fact_orders",
            "WHERE order_month=?",
            ("2018-01",),
        ) == 0
        assert _count(
            conn,
            "fact_order_items",
            "WHERE order_id IN (?, ?)",
            tuple(january_order_ids),
        ) == 0


def test_full_load_replaces_existing_rows_with_empty_dataframe(
    tmp_path, monkeypatch
):
    database = tmp_path / "warehouse.db"
    monkeypatch.setattr(load_module, "DB_PATH", database)
    monkeypatch.setattr(load_module, "PROCESSED", tmp_path / "processed")
    tables = _sample_tables()
    load_module.load(tables)

    tables["fact_order_items"] = tables["fact_order_items"].iloc[0:0]
    load_module.load(tables)

    with sqlite3.connect(database) as conn:
        assert _count(conn, "fact_order_items") == 0
        assert _primary_key_columns(conn, "fact_order_items") == (
            "order_id",
            "order_item_id",
        )


def test_mid_load_failure_rolls_back_existing_database(
    tmp_path, monkeypatch
):
    database = tmp_path / "warehouse.db"
    monkeypatch.setattr(load_module, "DB_PATH", database)
    monkeypatch.setattr(load_module, "PROCESSED", tmp_path / "processed")
    tables = _sample_tables()
    load_module.load(tables)
    before = _database_snapshot(database)

    failing_tables = _sample_tables()
    failing_tables["fact_orders"].loc[0, "total_payment"] = 999.0
    failing_tables["dim_products"] = pd.DataFrame(
        {"product_id": ["duplicate", "duplicate"]}
    )

    with pytest.raises(sqlite3.IntegrityError):
        load_module.load(failing_tables)

    assert _database_snapshot(database) == before


def test_reconciliation_failure_rolls_back_existing_database(
    tmp_path, monkeypatch, caplog
):
    database = tmp_path / "warehouse.db"
    monkeypatch.setattr(load_module, "DB_PATH", database)
    monkeypatch.setattr(load_module, "PROCESSED", tmp_path / "processed")
    tables = _sample_tables()
    load_module.load(tables)
    before = _database_snapshot(database)

    count_rows = load_module._count_rows

    def incorrect_count(conn, name, month=None):
        actual = count_rows(conn, name, month)
        return actual + 1 if name == "fact_orders" else actual

    monkeypatch.setattr(load_module, "_count_rows", incorrect_count)
    with caplog.at_level("ERROR"), pytest.raises(
        RuntimeError, match="Row reconciliation failed for fact_orders"
    ):
        load_module.load(_sample_tables())

    assert _database_snapshot(database) == before
    assert "Row reconciliation failed table=fact_orders" in caplog.text
