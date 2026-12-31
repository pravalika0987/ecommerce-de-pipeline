# E-Commerce DE Pipeline
Olist e-commerce ETL pipeline: raw CSV -> extract -> transform -> data quality -> SQLite star schema -> SQL/Power BI.

```mermaid
flowchart LR
  A[Olist CSVs data/raw] --> B[extract.py]
  B --> C[transform.py<br/>aggregate before joins]
  C --> D[quality.py<br/>nulls duplicates keys]
  D --> E[(SQLite warehouse<br/>fact + dimensions)]
  E --> F[SQL analysis / Power BI]
  G[Airflow daily] -. schedules .-> B
  H[PySpark + S3/Athena] -. Week 3-4 upgrade .-> E
```

## Tables
- fact_orders: one row per order
- fact_order_items: one row per item, for category/seller revenue
- dim_customers, dim_products, dim_sellers, dim_date

## Run in VS Code
1. Open this folder in VS Code.
2. Terminal: `python -m venv .venv` then `.venv\Scripts\activate`
3. `pip install -r requirements.txt`
4. Copy Olist CSVs into `data/raw/`
5. Full load: `python src/pipeline.py`
6. Incremental month: `python src/pipeline.py --month 2018-01`
Re-running the same month replaces that month's `fact_orders` and matching
`fact_order_items`; dimension tables are fully refreshed on each incremental run.
The monthly fact load is idempotent.
7. Tests: install `pytest` with `python -m pip install pytest`, then run
   `python -m pytest`.

## Roadmap inside this repo
Week 1-2 local ETL + star schema (src/), Week 3 PySpark (src/etl_pyspark.py), Week 4 AWS S3/Athena (aws/), Week 5 Airflow (airflow/dags/), Week 6 GitHub polish.
Add each tool to resume only after that stage runs and you can explain it.
