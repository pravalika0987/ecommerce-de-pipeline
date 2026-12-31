# Week 5: Airflow DAG. Do not claim Airflow until this runs in Airflow.
from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.bash import BashOperator
with DAG("ecommerce_etl",start_date=datetime(2026,1,1),schedule="@daily",catchup=False,
         default_args={"retries":2,"retry_delay":timedelta(minutes=5)}) as dag:
    BashOperator(task_id="run_pipeline",bash_command="cd /path/to/ecommerce-de-pipeline-v2 && python src/pipeline.py --month {{ ds[:7] }}")
