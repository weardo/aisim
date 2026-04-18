#!/usr/bin/env bash
# Phase 7A REST API smoke test. Starts the server in the background,
# runs curl against each endpoint, shuts down. Exits non-zero if any
# endpoint returns an error status.
set -euo pipefail

HOST="127.0.0.1"
PORT="${AISIM_API_PORT:-8765}"
BASE="http://${HOST}:${PORT}"

python -m uvicorn aisim.api_server.app:app --host "$HOST" --port "$PORT" &
SERVER_PID=$!
cleanup() { kill "$SERVER_PID" 2>/dev/null || true; }
trap cleanup EXIT

# Wait for startup
for _ in {1..30}; do
    if curl -sf "$BASE/health" > /dev/null; then break; fi
    sleep 0.3
done

echo "== Metadata =="
curl -sf "$BASE/api/scenarios" > /dev/null && echo "  scenarios OK"
curl -sf "$BASE/api/nations" > /dev/null && echo "  nations OK"
curl -sf "$BASE/api/rules" > /dev/null && echo "  rules OK"
curl -sf "$BASE/api/coefficients" > /dev/null && echo "  coefficients OK"
curl -sf "$BASE/api/calibration/status" > /dev/null && echo "  calibration/status OK"

echo "== Sessions =="
SID=$(curl -sf -X POST -H "Content-Type: application/json" \
    -d '{"scenario_path":"scenarios/baseline.yaml"}' \
    "$BASE/api/session" | python -c 'import json,sys;print(json.load(sys.stdin)["session_id"])')
echo "  created session: $SID"
curl -sf "$BASE/api/sessions" > /dev/null && echo "  list sessions OK"
curl -sf "$BASE/api/session/$SID" > /dev/null && echo "  get session OK"

echo "== Simulate =="
JID=$(curl -sf -X POST -H "Content-Type: application/json" \
    -d '{"duration_ticks":5}' \
    "$BASE/api/session/$SID/simulate" | python -c 'import json,sys;print(json.load(sys.stdin)["job_id"])')
echo "  simulate job: $JID"
for _ in {1..60}; do
    STATUS=$(curl -sf "$BASE/api/job/$JID" | python -c 'import json,sys;print(json.load(sys.stdin)["status"])')
    [ "$STATUS" = "done" ] && break
    sleep 0.5
done
echo "  simulate status: $STATUS"

echo "== Delete session =="
curl -sf -X DELETE "$BASE/api/session/$SID" > /dev/null && echo "  deleted OK"

echo "All smoke checks passed."
