#!/usr/bin/env bash
# Builds the Lambda package: backend/build/package (source + pure-Python dependencies).
set -euo pipefail
cd "$(dirname "$0")"
rm -rf build/package && mkdir -p build/package
python3 -m pip install --quiet --upgrade --target build/package -r requirements.txt
cp -r src/* build/package/
find build/package -name '__pycache__' -type d -prune -exec rm -rf {} +
echo "Lambda package ready: $(du -sh build/package | cut -f1)"
