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


def test_full_load_writes_all_rows_and_primary_keys(tmp_path, monkeypatch):
    database = tmp_path / "warehouse.db"
    monkeypatch.setattr(load_module, "DB_PATH", database)
    monkeypatch.setattr(load_module, "PROCESSED", tmp_path / "processed")
    tables = _sample_tables()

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


def test_incremental_january_rerun_does_not_duplicate_rows(tmp_path, monkeypatch):
    database = tmp_path / "warehouse.db"
    monkeypatch.setattr(load_module, "DB_PATH", database)
    monkeypatch.setattr(load_module, "PROCESSED", tmp_path / "processed")
    tables = _sample_tables()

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


def test_missing_required_csv_raises_with_filename(tmp_path, monkeypatch):
    monkeypatch.setattr(extract_module, "RAW", tmp_path)
    missing_filename = extract_module.FILES["customers"]
    for filename in extract_module.FILES.values():
        if filename != missing_filename:
            pd.DataFrame({"sample": [1]}).to_csv(tmp_path / filename, index=False)

    with pytest.raises(FileNotFoundError, match=missing_filename):
        extract_module.extract()


def test_duplicate_dimension_key_fails_quality_checks():
    tables = _sample_tables()
    tables["dim_products"] = pd.DataFrame({"product_id": ["p1", "p1"]})

    with pytest.raises(ValueError, match="duplicate product_id in dim_products"):
        run_quality_checks(tables)
