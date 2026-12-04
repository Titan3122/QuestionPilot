"""Aurora PostgreSQL access through the RDS Data API (no VPC needed for Lambda)."""
import json
import time

import boto3
from botocore.exceptions import ClientError

from .config import env

_client = None
RETRY_MARKERS = ("resuming", "Communications link failure", "not available", "Database is paused", "timed out")


def client():
    global _client
    if _client is None:
        _client = boto3.client("rds-data")
    return _client


def _param(name, value):
    if value is None:
        return {"name": name, "value": {"isNull": True}}
    if isinstance(value, bool):
        return {"name": name, "value": {"booleanValue": value}}
    if isinstance(value, int):
        return {"name": name, "value": {"longValue": value}}
    if isinstance(value, float):
        return {"name": name, "value": {"doubleValue": value}}
    return {"name": name, "value": {"stringValue": str(value)}}


def _call(sql, params, transaction_id=None, fmt=False):
    kwargs = dict(resourceArn=env("DB_CLUSTER_ARN"), secretArn=env("DB_SECRET_ARN"), database=env("DB_NAME", "questionpilot"),
                  sql=sql, parameters=[_param(k, v) for k, v in (params or {}).items()])
    if transaction_id:
        kwargs["transactionId"] = transaction_id
    if fmt:
        kwargs["formatRecordsAs"] = "JSON"
    last = None
    for attempt in range(10):  # a paused Serverless v2 cluster needs up to ~30 s to resume
        try:
            return client().execute_statement(**kwargs)
        except ClientError as e:
            msg = str(e)
            if any(m in msg for m in RETRY_MARKERS):
                last = e
                time.sleep(4)
                continue
            raise
    raise last


def query(sql, params=None, transaction_id=None) -> list:
    """Run a SELECT and return a list of dicts."""
    res = _call(sql, params, transaction_id, fmt=True)
    return json.loads(res.get("formattedRecords") or "[]")


def execute(sql, params=None, transaction_id=None) -> int:
    """Run INSERT/UPDATE/DELETE and return the affected row count."""
    return _call(sql, params, transaction_id).get("numberOfRecordsUpdated", 0)


class transaction:
    """with transaction() as tx: execute(sql, params, tx)"""

    def __enter__(self):
        self.id = client().begin_transaction(resourceArn=env("DB_CLUSTER_ARN"), secretArn=env("DB_SECRET_ARN"),
                                             database=env("DB_NAME", "questionpilot"))["transactionId"]
        return self.id

    def __exit__(self, exc_type, exc, tb):
        args = dict(resourceArn=env("DB_CLUSTER_ARN"), secretArn=env("DB_SECRET_ARN"), transactionId=self.id)
        if exc_type:
            client().rollback_transaction(**args)
        else:
            client().commit_transaction(**args)
        return False


def ts(col, alias=None):
    """SQL fragment returning a timestamp column as ISO-8601 UTC text."""
    alias = alias or col.split(".")[-1]
    return f"to_char({col} AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"') AS {alias}"


def vec(values) -> str:
    """Python list of floats to a pgvector literal (cast with CAST(:v AS vector))."""
    return "[" + ",".join(f"{x:.6f}" for x in values) + "]"
