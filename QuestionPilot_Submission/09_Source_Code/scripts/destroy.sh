#!/usr/bin/env bash
# Removes everything deploy.sh created (including all data). Asks for confirmation.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
read -r -p "This deletes ALL QuestionPilot resources and data. Type 'destroy' to continue: " ans
[ "$ans" = "destroy" ] || { echo "Cancelled"; exit 1; }
cd "$ROOT/infra" && terraform destroy -input=false -auto-approve
python3 "$ROOT/scripts/provision_db.py" --delete --region "${AWS_REGION:-us-east-1}"
