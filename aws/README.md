# Week 4 AWS
1. Enable MFA and billing alert first.
2. S3 bucket folders: raw/, processed/, athena-results/
3. Upload CSVs to raw/, Parquet output to processed/fact_orders/order_month=YYYY-MM/
4. Athena external table over processed Parquet; query monthly revenue.
5. Delete billable resources after learning. Prefer Athena over running Redshift.
