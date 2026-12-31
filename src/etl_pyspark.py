# Week 3: same logic in PySpark.
import os
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DATA = PROJECT_ROOT / "data" / "raw"
OUTPUT_PATH = PROJECT_ROOT / "data" / "processed" / "fact_orders_parquet"

spark = SparkSession.builder.appName("ecommerce-etl").getOrCreate()

try:
    orders = spark.read.csv(
        str(RAW_DATA / "olist_orders_dataset.csv"),
        header=True,
        inferSchema=True,
    )
    items = spark.read.csv(
        str(RAW_DATA / "olist_order_items_dataset.csv"),
        header=True,
        inferSchema=True,
    )

    item_agg = items.groupBy("order_id").agg(
        F.sum("price").alias("item_value"),
        F.sum("freight_value").alias("freight"),
    )
    fact = orders.join(item_agg, "order_id", "left").withColumn(
        "order_month",
        F.date_format("order_purchase_timestamp", "yyyy-MM"),
    )

    print("ROWS:", fact.count(), flush=True)

    if os.name == "nt":
        hadoop_home = os.environ.get("HADOOP_HOME")
        winutils_path = (
            Path(hadoop_home) / "bin" / "winutils.exe" if hadoop_home else None
        )
        if winutils_path is None or not winutils_path.is_file():
            expected_path = (
                str(winutils_path)
                if winutils_path
                else r"C:\hadoop\bin\winutils.exe"
            )
            raise RuntimeError(
                "Windows Parquet writes require HADOOP_HOME to contain "
                f"bin\\winutils.exe. Expected file: {expected_path}"
            )

    fact.write.mode("overwrite").partitionBy("order_month").parquet(
        str(OUTPUT_PATH)
    )
    print("DONE", flush=True)
finally:
    spark.stop()
