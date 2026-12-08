#!/usr/bin/env bash
# Load-balancing demo (WAMS 2.6).
#
# Scales the `offers` service to two replicas behind Traefik, sends a burst of
# requests to the gateway and reports which instance answered each one through
# the `X-Service-Instance` response header. Both replicas must appear.
#
#   bash scripts/lb-demo.sh
#
# Scale back with:
#   docker compose -f infra/docker/docker-compose.yml up -d --scale offers=1

set -euo pipefail

cd "$(dirname "$0")/.."

compose=(docker compose --env-file .env
  -f infra/docker/docker-compose.yml
  -f infra/docker/docker-compose.lb.yml)

echo "Starting two offers replicas behind Traefik..."
"${compose[@]}" up -d --scale offers=2 offers > /dev/null

declare -A instances=()
deadline=$((SECONDS + 180))

while true; do
  instances=()
  for _ in $(seq 1 20); do
    instance=$(curl -fsS -D - -o /dev/null http://localhost/svc/offers/health/ 2>/dev/null \
      | tr -d '\r' | awk -F': ' 'tolower($1)=="x-service-instance" {print $2}') || true
    if [ -n "${instance:-}" ]; then
      instances["$instance"]=$(( ${instances["$instance"]:-0} + 1 ))
    fi
  done

  if [ "${#instances[@]}" -ge 2 ] || [ "$SECONDS" -ge "$deadline" ]; then
    break
  fi
  sleep 2
done

if [ "${#instances[@]}" -lt 2 ]; then
  echo "FAIL: only ${#instances[@]} instance(s) answered" >&2
  printf '  %s\n' "${!instances[@]}" >&2
  exit 1
fi

echo
echo "Requests distributed across ${#instances[@]} replicas:"
for instance in "${!instances[@]}"; do
  printf '  %s  ->  %s request(s)\n' "$instance" "${instances[$instance]}"
done

echo
echo "Proof from Consul:"
curl -fsS "http://localhost:8500/v1/health/service/offers?passing=true" \
  | python3 -c 'import json,sys
for item in json.load(sys.stdin):
    service = item["Service"]
    print(f"  {service[\"Address\"]}:{service[\"Port\"]}  ({service[\"ID\"]})")'

echo
echo "Both replicas served traffic: load balancing is active."
