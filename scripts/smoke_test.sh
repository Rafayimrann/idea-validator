#!/usr/bin/env bash
# End-to-end smoke test through the public API (used by Jenkins after deploy, and by hand).
#   BASE_URL=http://localhost:8080 ./scripts/smoke_test.sh
# Registers a fresh user, saves a profile, submits an idea, waits for the verdict.
set -euo pipefail
BASE_URL="${BASE_URL:-http://localhost:8080}"
API="$BASE_URL/api"
EMAIL="smoke-$(date +%s)-$RANDOM@example.com"
TIMEOUT_S="${TIMEOUT_S:-180}"
# The first python that really runs: on Windows "python3" is often a Microsoft Store shortcut that only
# prints an install hint, so `command -v` alone picks the wrong one.
find_python() {
  local c
  for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c "import sys" >/dev/null 2>&1; then echo "$c"; return; fi
  done
  echo "python not found: activate the virtual environment first" >&2; exit 1
}
PY="$(find_python)"

json() { "$PY" -c "import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1], {}, {'d': d}))" "$1"; }

echo "1. register $EMAIL"
TOKEN=$(curl -sf -X POST "$API/auth/register" -H 'content-type: application/json' \
  -d "{\"email\":\"$EMAIL\",\"password\":\"smoke-test-password\"}" | json "d['access_token']")
AUTH="Authorization: Bearer $TOKEN"

echo "2. save profile"
curl -sf -X PUT "$API/profile" -H "$AUTH" -H 'content-type: application/json' -d '{
  "skills":["python","react"],"hours_per_week":10,"weeks_available":12,"team_size":2,
  "compute":"laptop","goal":"portfolio","interests":["education","finance"]}' >/dev/null

echo "3. submit idea"
RUN=$(curl -sf -X POST "$API/validate" -H "$AUTH" -H 'content-type: application/json' -d '{
  "title":"Budget tracker for university students",
  "text":"A web app that helps university students track spending, split rent with roommates and get alerts before they overspend."}' \
  | json "d['run_id']")
echo "   run $RUN"

echo "4. wait for the verdict"
for _ in $(seq 1 "$TIMEOUT_S"); do
  RUNJSON=$(curl -sf "$API/runs/$RUN" -H "$AUTH")
  STATUS=$(echo "$RUNJSON" | json "d['status']")
  case "$STATUS" in
    SUCCEEDED) break ;;
    WAITING_FOR_ANSWER)   # answer every clarifying question with its first option
      BODY=$(echo "$RUNJSON" | json "__import__('json').dumps({'answers': [{'question_id': q['question_id'], 'value': q['options'][0]['value']} for q in d['pending']['questions']]})")
      echo "   answering: $BODY"
      curl -sf -X POST "$API/runs/$RUN/answer" -H "$AUTH" -H 'content-type: application/json' -d "$BODY" >/dev/null ;;
    WAITING_FOR_APPROVAL)
      echo "   approving: $(echo "$RUNJSON" | json "d['pending']['approval']['step']")"
      curl -sf -X POST "$API/runs/$RUN/approve" -H "$AUTH" -H 'content-type: application/json' -d '{"approve":true}' >/dev/null ;;
    FAILED) echo "run failed:"; curl -s "$API/runs/$RUN" -H "$AUTH"; exit 1 ;;
  esac
  sleep 1
done
[ "$STATUS" = "SUCCEEDED" ] || { echo "timed out in status $STATUS"; exit 1; }
curl -sf "$API/runs/$RUN" -H "$AUTH" | json "'   verdict: %s %s score=%s confidence=%s' % (d['verdict']['verdict'], d['verdict']['stability'], d['verdict']['score'], d['verdict']['confidence'])"
echo "smoke test passed"
