#!/usr/bin/env python3
"""Creates the first accounts and, optionally, uploads the demo knowledge base.

Reads the deployment outputs from Terraform, creates one admin and one user in Cognito
(permanent passwords, printed once) and the matching rows in the users table.

Usage: python3 scripts/seed.py [--admin-email a@b.com] [--user-email c@d.com] [--demo-docs]
"""
import argparse
import json
import secrets
import string
import subprocess
import sys
import time
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent


def tf_outputs():
    out = subprocess.run(["terraform", "output", "-json"], cwd=ROOT / "infra", check=True, capture_output=True, text=True)
    return {k: v["value"] for k, v in json.loads(out.stdout).items()}


def password():
    chars = string.ascii_letters + string.digits
    core = "".join(secrets.choice(chars) for _ in range(14))
    return core + "aA1!"  # guarantees every character class required by the pool policy


def create_user(cog, table, pool, email, name, group, expertise):
    pw = password()
    try:
        cog.admin_create_user(UserPoolId=pool, Username=email, MessageAction="SUPPRESS",
                              UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"},
                                              {"Name": "name", "Value": name}])
    except cog.exceptions.UsernameExistsException:
        print(f"  {email} already exists - skipped")
        return None
    cog.admin_set_user_password(UserPoolId=pool, Username=email, Password=pw, Permanent=True)
    cog.admin_add_user_to_group(UserPoolId=pool, Username=email, GroupName=group)
    sub = next(a["Value"] for a in cog.admin_get_user(UserPoolId=pool, Username=email)["UserAttributes"] if a["Name"] == "sub")
    table.put_item(Item={"user_id": sub, "email": email, "name": name, "role": group, "expertise": expertise,
                         "active": True,
                         "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    return pw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--admin-email", default="admin@questionpilot.example")
    ap.add_argument("--user-email", default="reviewer@questionpilot.example")
    ap.add_argument("--demo-docs", action="store_true", help="upload the synthetic Northwind documents")
    args = ap.parse_args()

    o = tf_outputs()
    session = boto3.Session(region_name=o["region"])
    cog = session.client("cognito-idp")
    table = session.resource("dynamodb").Table(o["users_table"])

    print("Creating accounts (passwords are shown only once):")
    for email, name, group, exp in [(args.admin_email, "Admin", "admin", ["security", "legal"]),
                                    (args.user_email, "Reviewer", "user", ["privacy", "hr"])]:
        pw = create_user(cog, table, o["user_pool_id"], email, name, group, exp)
        if pw:
            print(f"  {group:5} {email}  password: {pw}")

    if args.demo_docs:
        demo = ROOT / "demo_data" / "northwind_docs"
        if not demo.exists():
            sys.exit("Run demo_data/generate_demo_data.py first")
        print("Demo documents are uploaded from the web app (Knowledge base > Upload) so they pass validation.")


if __name__ == "__main__":
    main()
