#!/usr/bin/env bash
# Submits two tasks to a running stack and checks the outcomes.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a

submit() {
  curl -fsS --retry 30 --retry-delay 4 --retry-all-errors -X POST localhost:8088/api/tasks \
    -H "X-API-Key: $API_KEY" -H "Idempotency-Key: smoke-$1-$RANDOM" -H 'Content-Type: application/json' \
    -d "{\"goal\":\"Migrate the billing export\",\"submittedBy\":\"smoke\",\"context\":$2}" |
    python3 -c 'import json,sys; print(json.load(sys.stdin)["taskId"])'
}

expect() {
  for _ in $(seq 60); do
    status=$(curl -fsS -H "X-API-Key: $API_KEY" "localhost:8080/api/workflows/$1" 2>/dev/null |
      python3 -c 'import json,sys; print(json.load(sys.stdin)["workflow"]["status"])' || true)
    [ "$status" = "$2" ] && { echo "ok   $1 $2"; return; }
    sleep 3
  done
  echo "FAIL $1 expected $2, last status: ${status:-none}"; exit 1
}

approved=$(submit approve '{}')
denied=$(submit deny '{"risk_score":"0.95"}')
expect "$approved" ALLOWED
expect "$denied" HELD
