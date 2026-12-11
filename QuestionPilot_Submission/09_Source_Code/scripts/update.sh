#!/usr/bin/env bash
# Deploys a new version of the code to an existing installation: Lambda package, infrastructure changes
# (and database schema migration through the db_init Lambda), and the web app. Does not touch data or accounts.
# Usage: scripts/update.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "== 1/3 Building Lambda package"
"$ROOT/backend/build.sh"

echo "== 2/3 Applying infrastructure and schema changes"
cd "$ROOT/infra"
terraform init -input=false >/dev/null
terraform apply -input=false -auto-approve

echo "== 3/3 Building and uploading the web app"
WEB_BUCKET=$(terraform output -raw web_bucket)
DIST_ID=$(terraform output -raw cloudfront_distribution_id)
cd "$ROOT/frontend"
npm ci --silent
npm run build --silent
aws s3 sync dist "s3://$WEB_BUCKET" --delete --exclude config.json --only-show-errors
aws cloudfront create-invalidation --distribution-id "$DIST_ID" --paths "/*" >/dev/null
rm -rf "$ROOT/backend/build"

echo "== Done. After the first update to this version, run: python3 scripts/maintenance.py backfill"
