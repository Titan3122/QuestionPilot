#!/usr/bin/env python3
"""Creates (or reuses) the QuestionPilot database: an Aurora PostgreSQL cluster in 'express configuration'.

Why a script and not Terraform: AWS accounts on the Free plan can only create Aurora clusters with express
configuration, and the Terraform AWS provider cannot create those yet. This script does what Terraform
would do for the database, and is safe to run again (every step checks what already exists):

  1. create the Aurora cluster (serverless, scales to zero, no VPC, IAM sign-in only)
  2. create an application user and database, enable the pgvector extension
  3. store the application user's password in AWS Secrets Manager
  4. enable the RDS Data API (the Lambda functions use it)
  5. run a test query through the Data API

Usage: python3 scripts/provision_db.py [--name questionpilot] [--region us-east-1] [--min 0] [--max 2]
       python3 scripts/provision_db.py --delete
"""
import argparse
import json
import secrets
import ssl
import string
import sys
import time

import boto3
import pg8000.native
from botocore.exceptions import ClientError

APP_USER = "qp_app"
DB_NAME = "questionpilot"


def log(msg):
    print(f"  [db] {msg}", flush=True)


def get_cluster(rds, name):
    try:
        return rds.describe_db_clusters(DBClusterIdentifier=name)["DBClusters"][0]
    except ClientError as e:
        if e.response["Error"]["Code"] == "DBClusterNotFoundFault":
            return None
        raise


def ensure_cluster(rds, name, lo, hi):
    c = get_cluster(rds, name)
    if c is None:
        log(f"creating Aurora express cluster '{name}' (about 1-2 minutes)")
        rds.create_db_cluster(DBClusterIdentifier=name, Engine="aurora-postgresql", WithExpressConfiguration=True,
                              ServerlessV2ScalingConfiguration={"MinCapacity": lo, "MaxCapacity": hi},
                              Tags=[{"Key": "project", "Value": "questionpilot"}])
    else:
        log(f"cluster '{name}' already exists ({c['Status']})")
    rds.get_waiter("db_cluster_available").wait(DBClusterIdentifier=name, WaiterConfig={"Delay": 10, "MaxAttempts": 60})
    return get_cluster(rds, name)


def connect(rds, cluster, region, database):
    host, port, user = cluster["Endpoint"], cluster.get("Port", 5432), cluster["MasterUsername"]
    last = None
    for attempt in range(8):  # a paused or new cluster needs a moment before it accepts connections
        try:
            token = rds.generate_db_auth_token(DBHostname=host, Port=port, DBUsername=user, Region=region)
            return pg8000.native.Connection(user=user, host=host, port=port, database=database, password=token,
                                            ssl_context=ssl.create_default_context(), timeout=60)
        except Exception as e:  # noqa: BLE001
            last = e
            log(f"waiting for the database to accept connections ({type(e).__name__}: {str(e)[:120]})")
            time.sleep(10)
    raise SystemExit(f"Could not connect to the database: {last}")


def ensure_secret(sm, secret_name, cluster):
    try:
        existing = json.loads(sm.get_secret_value(SecretId=secret_name)["SecretString"])
        return existing["password"], sm.describe_secret(SecretId=secret_name)["ARN"]
    except ClientError as e:
        if e.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
    password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(32))
    body = json.dumps({"username": APP_USER, "password": password, "engine": "postgres", "host": cluster["Endpoint"],
                       "port": 5432, "dbname": DB_NAME})
    try:
        arn = sm.create_secret(Name=secret_name, SecretString=body, Tags=[{"Key": "project", "Value": "questionpilot"}])["ARN"]
    except ClientError as e:
        if e.response["Error"]["Code"] != "InvalidRequestException":  # secret scheduled for deletion: bring it back
            raise
        sm.restore_secret(SecretId=secret_name)
        sm.put_secret_value(SecretId=secret_name, SecretString=body)
        arn = sm.describe_secret(SecretId=secret_name)["ARN"]
    return password, arn


def provision(args):
    session = boto3.Session(region_name=args.region)
    rds, sm = session.client("rds"), session.client("secretsmanager")
    cluster = ensure_cluster(rds, args.name, args.min, args.max)
    secret_name = f"{args.name}/db-app"
    password, secret_arn = ensure_secret(sm, secret_name, cluster)

    log("creating application user, database and the pgvector extension")
    conn = connect(rds, cluster, args.region, "postgres")
    if not conn.run("SELECT 1 FROM pg_roles WHERE rolname = :r", r=APP_USER):
        conn.run(f"CREATE ROLE {APP_USER} LOGIN PASSWORD '{password}'")
    else:
        conn.run(f"ALTER ROLE {APP_USER} PASSWORD '{password}'")
    conn.run(f"GRANT {APP_USER} TO {cluster['MasterUsername']}")
    if not conn.run("SELECT 1 FROM pg_database WHERE datname = :d", d=DB_NAME):
        conn.run(f"CREATE DATABASE {DB_NAME} OWNER {APP_USER}")
    conn.close()
    conn = connect(rds, cluster, args.region, DB_NAME)
    conn.run("CREATE EXTENSION IF NOT EXISTS vector")
    conn.run(f"GRANT ALL ON SCHEMA public TO {APP_USER}")
    conn.close()

    if not get_cluster(rds, args.name).get("HttpEndpointEnabled"):
        log("enabling the RDS Data API")
        rds.enable_http_endpoint(ResourceArn=cluster["DBClusterArn"])
        for _ in range(30):
            if get_cluster(rds, args.name).get("HttpEndpointEnabled"):
                break
            time.sleep(5)

    log("testing the Data API with a vector query")
    data = session.client("rds-data")
    for attempt in range(12):
        try:
            r = data.execute_statement(resourceArn=cluster["DBClusterArn"], secretArn=secret_arn, database=DB_NAME,
                                       sql="SELECT '[1,2,3]'::vector <=> '[1,2,4]'::vector AS d")
            log(f"Data API works (cosine distance test = {r['records'][0][0]['doubleValue']:.5f})")
            break
        except ClientError as e:
            if attempt == 11:
                raise
            log(f"Data API not ready yet ({e.response['Error']['Code']}), retrying")
            time.sleep(10)
    print(json.dumps({"cluster_arn": cluster["DBClusterArn"], "secret_arn": secret_arn}))


def delete(args):
    session = boto3.Session(region_name=args.region)
    rds, sm = session.client("rds"), session.client("secretsmanager")
    c = get_cluster(rds, args.name)
    if c:
        for m in c.get("DBClusterMembers", []):
            log(f"deleting instance {m['DBInstanceIdentifier']}")
            rds.delete_db_instance(DBInstanceIdentifier=m["DBInstanceIdentifier"])
        if c.get("DBClusterMembers"):
            rds.get_waiter("db_instance_deleted").wait(DBInstanceIdentifier=c["DBClusterMembers"][0]["DBInstanceIdentifier"],
                                                      WaiterConfig={"Delay": 15, "MaxAttempts": 60})
        log("deleting the cluster")
        rds.delete_db_cluster(DBClusterIdentifier=args.name, SkipFinalSnapshot=True)
        rds.get_waiter("db_cluster_deleted").wait(DBClusterIdentifier=args.name, WaiterConfig={"Delay": 15, "MaxAttempts": 60})
    try:
        sm.delete_secret(SecretId=f"{args.name}/db-app", ForceDeleteWithoutRecovery=True)
        log("deleted the secret")
    except ClientError:
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="questionpilot")
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--min", type=float, default=0, help="minimum capacity units (0 = pause when idle)")
    ap.add_argument("--max", type=float, default=2)
    ap.add_argument("--delete", action="store_true")
    a = ap.parse_args()
    sys.exit(delete(a) if a.delete else provision(a))
