# Week 3: same logic in PySpark. Install pyspark separately when ready.
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
spark=SparkSession.builder.appName("ecommerce-etl").getOrCreate()
orders=spark.read.csv("data/raw/olist_orders_dataset.csv",header=True,inferSchema=True)
items=spark.read.csv("data/raw/olist_order_items_dataset.csv",header=True,inferSchema=True)
item_agg=items.groupBy("order_id").agg(F.sum("price").alias("item_value"),F.sum("freight_value").alias("freight"))
fact=orders.join(item_agg,"order_id","left").withColumn("order_month",F.date_format("order_purchase_timestamp","yyyy-MM"))
fact.write.mode("overwrite").partitionBy("order_month").parquet("data/processed/fact_orders_parquet")
