#!/usr/bin/env bash
# Usage: backend/scripts/setup-paypal.sh [sandbox|live]
# Asks for the PayPal REST app credentials (input hidden), creates plans + webhook, redeploys the API.
set -euo pipefail
cd "$(dirname "$0")/.."
MODE="${1:-sandbox}"
BASE=$([ "$MODE" = live ] && echo https://api-m.paypal.com || echo https://api-m.sandbox.paypal.com)
API_URL=$(aws cloudformation describe-stacks --stack-name lottery-live-usa --region ap-southeast-2 --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text)
read -r -p "PayPal ${MODE} Client ID: " CLIENT_ID
read -r -s -p "PayPal ${MODE} Secret (hidden): " CLIENT_SECRET; echo
PAYPAL_CLIENT_ID="$CLIENT_ID" PAYPAL_CLIENT_SECRET="$CLIENT_SECRET" PAYPAL_API_BASE="$BASE" API_URL="$API_URL" node scripts/paypal-setup.js
./deploy.sh
