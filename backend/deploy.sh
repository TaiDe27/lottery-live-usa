#!/usr/bin/env bash
# Deploys the backend stack. Secrets come from backend/.secrets.env (never committed).
set -euo pipefail
cd "$(dirname "$0")"
set -a; source .secrets.env; set +a
sam build --cached
params=()
add() { [ -n "$2" ] && params+=("$1=$2") || true; }
add SessionSecret "${SESSION_SECRET}"
add PaypalClientId "${PAYPAL_CLIENT_ID}"
add PaypalClientSecret "${PAYPAL_CLIENT_SECRET}"
add PaypalApiBase "${PAYPAL_API_BASE}"
add PaypalWebhookId "${PAYPAL_WEBHOOK_ID}"
add PaypalPlanGoldMonthly "${PAYPAL_PLAN_GOLD_MONTHLY}"
add PaypalPlanGoldYearly "${PAYPAL_PLAN_GOLD_YEARLY}"
add PaypalPlanPlatinumMonthly "${PAYPAL_PLAN_PLATINUM_MONTHLY}"
add PaypalPlanPlatinumYearly "${PAYPAL_PLAN_PLATINUM_YEARLY}"
sam deploy --stack-name lottery-live-usa --region ap-southeast-2 --resolve-s3 --capabilities CAPABILITY_IAM \
  --no-confirm-changeset --no-fail-on-empty-changeset --parameter-overrides "${params[@]}"
aws cloudformation describe-stacks --stack-name lottery-live-usa --region ap-southeast-2 --query 'Stacks[0].Outputs' --output table
