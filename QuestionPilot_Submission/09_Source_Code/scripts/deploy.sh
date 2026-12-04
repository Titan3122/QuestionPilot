#!/usr/bin/env bash
# Deploys QuestionPilot to the AWS account configured in your shell (aws configure / AWS_PROFILE).
# Usage: scripts/deploy.sh [admin-email]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ADMIN_EMAIL="${1:-}"

for tool in aws terraform node npm python3; do
  command -v "$tool" >/dev/null || { echo "Missing required tool: $tool (see INSTALL.md)"; exit 1; }
done
aws sts get-caller-identity >/dev/null || { echo "AWS credentials are not configured"; exit 1; }

echo "== 1/5 Building Lambda package"
"$ROOT/backend/build.sh"

echo "== 2/5 Creating the database (Aurora express configuration, about 3 minutes)"
python3 -m pip install --quiet pg8000 boto3 || pip install --quiet pg8000 boto3
python3 "$ROOT/scripts/provision_db.py" --region "${AWS_REGION:-us-east-1}"

echo "== 3/5 Provisioning the rest of the infrastructure (about 5 minutes)"
cd "$ROOT/infra"
terraform init -input=false
terraform apply -input=false -auto-approve

echo "== 4/5 Building and uploading the web app"
WEB_BUCKET=$(terraform output -raw web_bucket)
DIST_ID=$(terraform output -raw cloudfront_distribution_id)
cd "$ROOT/frontend"
npm ci --silent
npm run build --silent
aws s3 sync dist "s3://$WEB_BUCKET" --delete --exclude config.json --only-show-errors
aws cloudfront create-invalidation --distribution-id "$DIST_ID" --paths "/*" >/dev/null

echo "== 5/5 Creating the first accounts"
cd "$ROOT"
python3 scripts/seed.py ${ADMIN_EMAIL:+--admin-email "$ADMIN_EMAIL"}

echo "== Done"
cd "$ROOT/infra" && echo "Open: $(terraform output -raw site_url)"
