"""Airflow DAG: hourly AIS ingest from S3 with a data-quality gate.

    list new objects under s3://<raw-bucket>/ais/  ->  ETL each (mapped tasks)
    ->  publish batch metrics  ->  move processed objects to archive/

A batch whose reject rate exceeds DQ_MAX_REJECT_RATE fails its task: the file
stays in the landing prefix and the failure is alerted on in Splunk
(see observability/splunk/savedsearches.conf).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow.decorators import dag, task

RAW_BUCKET = os.environ.get("MDA_RAW_BUCKET", "mda-dev-raw")
LANDING = "ais/landing/"
ARCHIVE = "ais/archive/"


@dag(
    dag_id="ais_ingest",
    schedule="@hourly",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5), "owner": "mda-data"},
    tags=["mda", "etl", "ais"],
)
def ais_ingest():
    @task
    def list_new_objects() -> list[str]:
        import boto3

        s3 = boto3.client("s3")
        keys = []
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=RAW_BUCKET, Prefix=LANDING):
            keys += [o["Key"] for o in page.get("Contents", []) if o["Key"].endswith(".jsonl")]
        return keys

    @task(max_active_tis_per_dag=4)
    def etl(key: str) -> dict:
        from mda.db import get_engine
        from mda.pipeline.etl import run

        summary = run(get_engine(), f"s3://{RAW_BUCKET}/{key}",
                      max_reject_rate=float(os.environ.get("DQ_MAX_REJECT_RATE", "0.05")))
        return {"key": key, **{k: v for k, v in summary.items() if k != "finished_at"}}

    @task
    def archive(results: list[dict]) -> int:
        import boto3

        s3 = boto3.client("s3")
        for r in results:
            dest = r["key"].replace(LANDING, ARCHIVE, 1)
            s3.copy_object(Bucket=RAW_BUCKET, Key=dest, CopySource={"Bucket": RAW_BUCKET, "Key": r["key"]},
                           ServerSideEncryption="aws:kms")
            s3.delete_object(Bucket=RAW_BUCKET, Key=r["key"])
        return len(results)

    archive(etl.expand(key=list_new_objects()))


ais_ingest()
