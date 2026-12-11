#!/usr/bin/env python3
"""Runs the maintenance jobs of the deployed system (the questionpilot-maintenance Lambda).

  python3 scripts/maintenance.py backfill            one-time after upgrading: re-chunk the current document versions by
                                                     section (with content hashes), map every library entry to its source
                                                     chunks (anchors) and start the version history.
  python3 scripts/maintenance.py recheck-outdated    re-check answers flagged OUTDATED by the old full-document logic with the
                                                     structured re-check; confident results are applied and their tasks closed
  python3 scripts/maintenance.py dedupe              find near-duplicate library entries and propose merges (dry run:
                                                     writes dedupe_report.md and dedupe_report.json, changes nothing)
  python3 scripts/maintenance.py dedupe --apply      same, and creates a DEDUP review task for every proposal marked
                                                     "Review task: yes" (duplicates, and overlapping pairs at or above
                                                     the library auto-apply threshold)
  python3 scripts/maintenance.py embed-answers       one-time: embed the answer text of entries saved before the duplicate
                                                     check compared answers (also part of backfill)
"""
import argparse
import json
import sys

import boto3
from botocore.config import Config

FUNCTION = "questionpilot-maintenance"


def invoke(payload, region):
    lam = boto3.client("lambda", region_name=region, config=Config(read_timeout=910, retries={"max_attempts": 0}))
    res = lam.invoke(FunctionName=FUNCTION, Payload=json.dumps(payload).encode())
    out = json.loads(res["Payload"].read() or "null")
    if res.get("FunctionError"):
        sys.exit(f"The job failed: {out}")
    return out


def write_report(rep):
    lines = [f"# Library duplicate report ({'dry run' if rep['dry_run'] else 'tasks created'})", "",
             f"Similarity cutoff: {rep['cutoff']} | similar pairs: {rep['similar_pairs']} | clusters: {len(rep['clusters'])} | "
             f"proposals: {len(rep['proposals'])} | review tasks created: {rep['tasks_created']}", ""]
    if rep["proposals"]:
        lines += ["| Keep | Merge | Model says | Confidence | Similarity | Review task | Reason |", "|---|---|---|---|---|---|---|"]
        for p in rep["proposals"]:
            lines.append(f"| {p['keep_question']} | {p['merge_question']} | {p['classification']} | {p['confidence']:.2f} | {p['similarity']:.2f} | "
                         f"{'yes' if p.get('review', True) else 'no'} | {p['reason']} |")
    else:
        lines.append("No near-duplicates found.")
    open("dedupe_report.md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
    json.dump(rep, open("dedupe_report.json", "w", encoding="utf-8"), indent=2)
    print("\n".join(lines))
    print("\nSaved dedupe_report.md and dedupe_report.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job", choices=["backfill", "recheck-outdated", "dedupe", "embed-answers"])
    ap.add_argument("--apply", action="store_true", help="dedupe: create review tasks instead of a dry run")
    ap.add_argument("--force", action="store_true", help="backfill: re-chunk even documents that already have hashes")
    ap.add_argument("--redo", action="store_true", help="recheck-outdated: also re-check tasks that already carry an AI proposal")
    ap.add_argument("--region", default="us-east-1")
    a = ap.parse_args()
    if a.job == "backfill":
        rep = invoke({"action": "backfill", "force": a.force}, a.region)
        for d in rep["documents"]:
            print(f"  {d['doc_id']:42} v{d['version']}  {'re-chunked into ' + str(d['chunks']) + ' sections' if d['rechunked'] else 'already had hashes'}"
                  f", {d['entries']} library entries")
        print(f"Anchors mapped: {rep['anchors_mapped']}, history started for {rep['baseline_versions']} entries, "
              f"answers embedded: {rep.get('answers_embedded', 0)}")
    elif a.job == "recheck-outdated":
        rep = invoke({"action": "recheck_outdated", "redo": a.redo}, a.region)
        print(f"Open re-validate tasks: {rep['tasks']} | re-checked: {rep['rechecked']} | applied automatically and closed: {rep['auto_applied']} | "
              f"kept for review with the AI proposal: {rep['kept_for_review']} | skipped: {rep['skipped']} | tokens: {rep['input_tokens'] + rep['output_tokens']}")
    elif a.job == "embed-answers":
        print(f"Answers embedded: {invoke({'action': 'embed_answers'}, a.region)['answers_embedded']}")
    else:
        write_report(invoke({"action": "dedupe", "dry_run": not a.apply}, a.region))


if __name__ == "__main__":
    main()
