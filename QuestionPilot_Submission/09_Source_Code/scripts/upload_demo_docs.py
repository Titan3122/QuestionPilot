#!/usr/bin/env python3
"""Uploads the synthetic Northwind documents from the command line (e.g. CloudShell).

Goes through the same code path as the web app: asks the documents Lambda for a presigned
upload URL (as an admin), PUTs the file, and the S3 event starts ingestion.

Usage: python3 scripts/upload_demo_docs.py            # the 6 documents in demo_data/northwind_docs
       python3 scripts/upload_demo_docs.py --v2       # the updated policy (tests OUTDATED detection)
       python3 scripts/upload_demo_docs.py --v3       # one section changed, one removed, one whitespace-only (tests the diff re-check)
       python3 scripts/upload_demo_docs.py --file path/to/Policy.docx
"""
import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
FUNCTION = "questionpilot-documents"
CATEGORY = {"compliance": "legal", "data_protection": "privacy", "incident": "security", "information": "security",
            "infrastructure": "infrastructure", "personnel": "hr"}


def call(lam, method, path, body=None):
    event = {"routeKey": f"{method} {path}", "rawPath": path,
             "requestContext": {"http": {"method": method, "path": path},
                                "authorizer": {"jwt": {"claims": {"sub": "cli", "email": "cli@questionpilot", "name": "Admin (CLI)",
                                                                  "cognito:groups": "[admin]"}}}},
             "body": json.dumps(body) if body is not None else None, "isBase64Encoded": False}
    res = lam.invoke(FunctionName=FUNCTION, Payload=json.dumps(event).encode())
    out = json.loads(res["Payload"].read())
    data = json.loads(out.get("body") or "{}")
    if out.get("statusCode", 500) >= 300:
        raise RuntimeError(f"{path}: {out.get('statusCode')} {data}")
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--v2", action="store_true", help="upload demo_data/northwind_docs_v2 instead")
    ap.add_argument("--v3", action="store_true", help="upload demo_data/northwind_docs_v3 instead")
    ap.add_argument("--file", help="upload one file")
    ap.add_argument("--region", default="us-east-1")
    args = ap.parse_args()
    folder = ROOT / "demo_data" / ("northwind_docs_v3" if args.v3 else "northwind_docs_v2" if args.v2 else "northwind_docs")
    files = [Path(args.file)] if args.file else sorted(folder.iterdir())
    lam = boto3.client("lambda", region_name=args.region)

    for f in files:
        data = f.read_bytes()
        cat = next((c for k, c in CATEGORY.items() if f.name.lower().startswith(k)), "general")
        up = call(lam, "POST", "/api/documents/upload-url", {"filename": f.name, "size": len(data), "category": cat})
        req = urllib.request.Request(up["upload_url"], data=data, method="PUT",
                                     headers={**up["headers"], "Content-Length": str(len(data))})
        urllib.request.urlopen(req).read()
        print(f"  uploaded {f.name}  ->  {up['doc_id']} v{up['version']} ({cat})")

    print("Waiting for processing...")
    for _ in range(30):
        time.sleep(10)
        items = call(lam, "GET", "/api/documents")["items"]
        pending = [d for d in items if d["status"] == "PROCESSING"]
        print("  " + ", ".join(f"{d['filename']}={d['status']}" for d in items))
        if not pending:
            failed = [d for d in items if d["status"] == "FAILED"]
            sys.exit(1 if failed else 0)
    sys.exit("Still processing after 5 minutes - check the documents page and CloudWatch logs.")


if __name__ == "__main__":
    main()
