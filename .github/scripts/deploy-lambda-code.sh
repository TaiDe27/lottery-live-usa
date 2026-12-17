#!/usr/bin/env bash
# Uploads the API Lambda's code (backend/src/api, exactly what `sam build` packages) from the latest
# main. Only the code changes: no CloudFormation deploy, so the function's environment (PayPal and
# session secrets) is never touched. Skips with a notice when no AWS credentials are configured.
set -euo pipefail
if [ -z "${AWS_ACCESS_KEY_ID:-}" ] || [ -z "${AWS_SECRET_ACCESS_KEY:-}" ]; then
  echo "::notice::AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY are not set; skipping the Lambda update. Deploy with backend/deploy.sh after a git pull."
  exit 0
fi
git fetch -q origin main
git checkout -q origin/main -- backend/src/api
work=$(mktemp -d)
(cd backend/src/api && zip -q -X "$work/api.zip" index.js wheel.js wheels-data.json)
aws lambda update-function-code --region "$AWS_REGION" --function-name "$LAMBDA_FUNCTION" \
  --zip-file "fileb://$work/api.zip" --query '{size:CodeSize,status:LastUpdateStatus}' --output text
aws lambda wait function-updated --region "$AWS_REGION" --function-name "$LAMBDA_FUNCTION"
echo "Lambda code updated from origin/main $(git rev-parse --short origin/main)"
