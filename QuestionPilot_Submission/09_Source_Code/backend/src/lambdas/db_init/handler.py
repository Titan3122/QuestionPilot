"""Creates the database schema (idempotent). Invoked once by Terraform after the Aurora cluster exists."""
import os
import re

from common import db


def statements(sql: str) -> list:
    sql = re.sub(r"--[^\n]*", "", sql)
    return [s.strip() for s in sql.split(";") if s.strip()]


def handler(event, context=None):
    path = os.path.join(os.path.dirname(__file__), "..", "..", "schema.sql")
    stmts = statements(open(path, encoding="utf-8").read())
    for s in stmts:
        db.execute(s)
    return {"statements": len(stmts)}
