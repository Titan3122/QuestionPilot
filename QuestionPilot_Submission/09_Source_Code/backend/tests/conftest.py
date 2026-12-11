"""Shared fixtures: moto-backed DynamoDB, S3 and Cognito, plus a fake Aurora (Data API) and fake Bedrock."""
import json
import os
import re
import sys
import types

import boto3
import pytest
from moto import mock_aws

os.environ.update({"AWS_DEFAULT_REGION": "us-east-1", "AWS_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test",
                   "USERS_TABLE": "qp-users", "QUESTIONNAIRES_TABLE": "qp-questionnaires", "QUESTIONS_TABLE": "qp-questions",
                   "TASKS_TABLE": "qp-tasks", "SETTINGS_TABLE": "qp-settings", "DOCS_BUCKET": "qp-docs", "QUESTIONNAIRES_BUCKET": "qp-q",
                   "FLAG_FUNCTION": "qp-flag", "STATE_MACHINE_ARN": "arn:aws:states:us-east-1:123456789012:stateMachine:qp"})

from common import bedrock, db, http, store, workflow  # noqa: E402


def make_event(route, user="u-admin", groups="[admin]", body=None, path=None, query=None, email="admin@x.io", name="Admin A"):
    method, _, resource = route.partition(" ")
    ev = {"routeKey": route, "pathParameters": path or {}, "queryStringParameters": query,
          "requestContext": {"http": {"method": method}, "authorizer": {"jwt": {"claims": {"sub": user, "email": email, "name": name, "cognito:groups": groups}}}}}
    if body is not None:
        ev["body"] = json.dumps(body)
    return ev


def call(handler_module, route, **kw):
    """Invoke a Lambda handler and return (status, parsed_body)."""
    res = handler_module.handler(make_event(route, **kw))
    return res["statusCode"], (json.loads(res["body"]) if res.get("body") else None)


@pytest.fixture
def aws():
    """Moto AWS with all DynamoDB tables (same keys and indexes as Terraform), buckets and a Cognito pool."""
    with mock_aws():
        ddb = boto3.client("dynamodb")
        def mk(name, key, range_key=None, gsis=()):
            attrs = {key: "S"}
            schema = [{"AttributeName": key, "KeyType": "HASH"}]
            if range_key:
                attrs[range_key[0]] = range_key[1]
                schema.append({"AttributeName": range_key[0], "KeyType": "RANGE"})
            g = []
            for gname, h, r in gsis:
                attrs[h] = "S"
                ks = [{"AttributeName": h, "KeyType": "HASH"}]
                if r:
                    attrs[r] = "S"
                    ks.append({"AttributeName": r, "KeyType": "RANGE"})
                g.append({"IndexName": gname, "KeySchema": ks, "Projection": {"ProjectionType": "ALL"}})
            ddb.create_table(TableName=name, KeySchema=schema, BillingMode="PAY_PER_REQUEST",
                             AttributeDefinitions=[{"AttributeName": a, "AttributeType": t} for a, t in attrs.items()],
                             **({"GlobalSecondaryIndexes": g} if g else {}))
        mk("qp-users", "user_id", gsis=[("email-index", "email", None)])
        mk("qp-questionnaires", "questionnaire_id")
        mk("qp-questions", "questionnaire_id", ("row", "N"))
        mk("qp-tasks", "task_id", gsis=[("assignee-index", "assignee_id", "status"), ("questionnaire-index", "questionnaire_id", None)])
        mk("qp-settings", "scope")
        s3 = boto3.client("s3")
        s3.create_bucket(Bucket="qp-docs")
        s3.create_bucket(Bucket="qp-q")
        cog = boto3.client("cognito-idp")
        pool = cog.create_user_pool(PoolName="qp")["UserPool"]["Id"]
        for g in ("admin", "user"):
            cog.create_group(UserPoolId=pool, GroupName=g)
        os.environ["USER_POOL_ID"] = pool
        # reset cached clients/resources created outside the mock
        store._res = None
        workflow._sfn = None
        for modname in list(sys.modules):
            m = sys.modules[modname]
            if modname.startswith("lambdas.") or modname == "common.db":
                for attr in ("_s3", "_cognito", "_lam", "_sfn", "_client"):
                    if hasattr(m, attr):
                        setattr(m, attr, None)
        yield {"ddb": ddb, "s3": s3, "cognito": cog, "pool": pool}


@pytest.fixture
def users(aws):
    """Three users in DynamoDB: an admin and two reviewers with different expertise."""
    t = store.table(lambda: "qp-users")
    for uid, name, role, exp in (("u-admin", "Admin A", "admin", []), ("u-sec", "Sam Security", "user", ["security"]), ("u-priv", "Pat Privacy", "user", ["privacy", "legal"])):
        t.put_item(Item={"user_id": uid, "email": f"{uid}@x.io", "name": name, "role": role, "expertise": exp, "active": True, "created_at": "2026-12-01T00:00:00Z"})


class FakeBedrock:
    """Deterministic stand-in for Titan embeddings and Claude: topic words decide the vector and the answer."""
    TOPICS = ["encrypt", "password", "incident", "insurance", "hipaa", "sso", "backup"]

    def embed(self, text):
        t = text.lower()
        v = [1.0 if k in t else 0.0 for k in self.TOPICS] + [0.05] * 3
        n = sum(x * x for x in v) ** 0.5
        return [x / n for x in v]

    def converse(self, system, user, max_tokens=700):
        q = user.split("QUESTION:")[-1].strip().lower()
        if "insurance" in q or "hipaa" in q:
            return json.dumps({"answer": "", "sufficient": False, "support": 0.1, "category": "legal"})
        return json.dumps({"answer": "We encrypt all data with AES-256 [1].", "sufficient": True, "support": 0.95, "category": "security"})


    tool_calls = None
    tool_override = None  # set in a test to force a reply: dict (tool input) or None (malformed)

    def converse_tool(self, system, user, tool, max_tokens=800):
        """Structured replies for the re-check and duplicate tools, keyed on the text, like a well-behaved model."""
        self.tool_calls = (self.tool_calls or []) + [(tool["name"], user)]
        usage = {"inputTokens": len(user) // 4, "outputTokens": 40}
        if self.tool_override is not None:
            data = self.tool_override if self.tool_override != "malformed" else {"decision": "maybe"}
        elif tool["name"] == "record_recheck":
            new = user.split("NEW SOURCE:")[-1]
            if "removed" in new or not new.strip():
                data = {"decision": "obsolete", "confidence": 0.9, "reason": "The section was removed.", "quote": ""}
            elif "180 days" in new and "90 days" in user.split("NEW SOURCE:")[0].split("OLD SOURCE")[0]:
                data = {"decision": "update", "new_answer": "We retain security logs for 180 days.", "confidence": 0.95,
                        "reason": "Retention changed from 90 to 180 days.", "quote": "Logs are retained for 180 days."}
            else:
                data = {"decision": "keep", "confidence": 0.9, "reason": "Still true.", "quote": new.strip().split("\n")[-1][:80]}
        else:
            ex, nw = user.split("NEW ENTRY")
            same_topic = any(k in ex.lower() and k in nw.lower() for k in self.TOPICS)
            data = ({"classification": "duplicate", "better": "new", "confidence": 0.95, "reason": "Same question."} if same_topic
                    else {"classification": "distinct", "better": "same", "confidence": 0.9, "reason": "Different topics."})
        return {"input": data, "usage": usage, "model_id": "fake-model"}


@pytest.fixture
def fake_bedrock(monkeypatch):
    fb = FakeBedrock()
    monkeypatch.setattr(bedrock, "embed", fb.embed)
    monkeypatch.setattr(bedrock, "converse", fb.converse)
    monkeypatch.setattr(bedrock, "converse_tool", fb.converse_tool)
    return fb


class FakeSfn:
    def __init__(self):
        self.started, self.successes = [], []

    def start_execution(self, **kw):
        self.started.append(kw)
        return {"executionArn": "arn:aws:states:us-east-1:1:execution:qp:run1"}

    def send_task_success(self, **kw):
        self.successes.append(kw)

    def stop_execution(self, **kw):
        pass


@pytest.fixture
def sfn(monkeypatch):
    f = FakeSfn()
    import lambdas.questionnaires.handler as qh
    monkeypatch.setattr(qh, "sfn", lambda: f)
    monkeypatch.setattr(workflow, "sfn", lambda: f)
    return f


class FakeDb:
    """Records Data API calls and answers SELECTs from registered responders (regex -> rows or callable)."""
    def __init__(self):
        self.calls, self.responders = [], []

    def on(self, pattern, rows):
        self.responders.append((re.compile(pattern, re.S | re.I), rows))
        return self

    def query(self, sql, params=None, transaction_id=None):
        self.calls.append(("query", sql, params or {}))
        for pat, rows in self.responders:
            if pat.search(sql):
                return rows(sql, params or {}) if callable(rows) else rows
        return []

    def execute(self, sql, params=None, transaction_id=None):
        self.calls.append(("execute", sql, params or {}))
        return 1

    def executed(self, fragment):
        return [c for c in self.calls if c[0] == "execute" and fragment.lower() in c[1].lower()]


class _Tx:
    def __enter__(self):
        return "tx"

    def __exit__(self, *a):
        return False


@pytest.fixture
def fakedb(monkeypatch):
    f = FakeDb()
    monkeypatch.setattr(db, "query", f.query)
    monkeypatch.setattr(db, "execute", f.execute)
    monkeypatch.setattr(db, "transaction", lambda: _Tx())
    return f
