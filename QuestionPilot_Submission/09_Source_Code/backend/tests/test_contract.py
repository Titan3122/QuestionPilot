"""The code, the OpenAPI contract and the Terraform routes must describe the same API."""
import importlib
import os
import re

import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OPENAPI = os.path.join(ROOT, "..", "11_Developer_Documentation", "openapi.yaml")
API_LAMBDAS = ["me", "users", "documents", "questionnaires", "tasks", "library", "dashboard", "settings"]


def openapi_routes():
    spec = yaml.safe_load(open(OPENAPI, encoding="utf-8"))
    return {f"{m.upper()} {p}" for p, ops in spec["paths"].items() for m in ops if m in ("get", "post", "put", "patch", "delete")}


def code_routes():
    routes = {}
    for name in API_LAMBDAS:
        mod = importlib.import_module(f"lambdas.{name}.handler")
        for r in mod.router.routes:
            assert r not in routes, f"{r} registered twice"
            routes[r] = name
    return routes


def test_every_openapi_operation_is_implemented_and_vice_versa():
    assert set(code_routes()) == openapi_routes()


def test_terraform_routes_match_code():
    tf = open(os.path.join(ROOT, "infra", "api.tf"), encoding="utf-8").read()
    found = {}
    for fn, block in re.findall(r'^\s{4}(\w+)\s*=\s*\{.*?routes\s*=\s*\[(.*?)\]', tf, re.S | re.M):
        for r in re.findall(r'"((?:GET|POST|PUT|PATCH|DELETE) [^"]+)"', block):
            found[r] = fn
    assert found == code_routes()


def test_every_lambda_referenced_in_terraform_has_a_handler():
    tf = open(os.path.join(ROOT, "infra", "lambdas.tf"), encoding="utf-8").read() + open(os.path.join(ROOT, "infra", "api.tf"), encoding="utf-8").read()
    for module in sorted(set(re.findall(r'"lambdas\.(\w+)\.handler\.handler"', tf))):
        assert hasattr(importlib.import_module(f"lambdas.{module}.handler"), "handler"), module


def test_enums_in_openapi_match_code():
    from common.validation import CATEGORIES, EXPERTISE
    spec = yaml.safe_load(open(OPENAPI, encoding="utf-8"))["components"]["schemas"]
    assert spec["Category"]["enum"] == CATEGORIES and spec["Expertise"]["enum"] == EXPERTISE


def test_settings_schema_in_openapi_matches_defaults():
    from common.config import DEFAULT_SETTINGS
    props = yaml.safe_load(open(OPENAPI, encoding="utf-8"))["components"]["schemas"]["Settings"]["properties"]
    assert set(props) == set(DEFAULT_SETTINGS)
    for k in ("auto_approve_threshold", "reuse_similarity", "manual_minutes_per_question", "review_minutes_per_question"):
        assert props[k]["default"] == DEFAULT_SETTINGS[k]


def test_state_machine_references_only_known_workflow_lambdas():
    asl = open(os.path.join(ROOT, "infra", "state_machine.asl.json.tftpl"), encoding="utf-8").read()
    names = set(re.findall(r"\$\{(\w+)\}", asl))
    assert names == {"parse_arn", "answer_arn", "wait_arn", "export_arn", "fail_arn"}
