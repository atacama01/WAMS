#!/usr/bin/env bash
# Build, publish and deploy the STAGELINK stack on a Docker Swarm (WAMS 2.7).
#
# Run this from the manager node, inside the shared /vagrant checkout:
#
#   bash infra/swarm/deploy.sh
#
# It assumes the swarm is already initialised (infra/vagrant/lab.sh does that)
# and that every node can pull from ${REGISTRY}. The registry is a plain
# registry:2 container published on the manager at port 5000; provision.sh
# configures it as an insecure registry on every VM.

set -euo pipefail

cd "$(dirname "$0")/../.."

REGISTRY="${REGISTRY:-192.168.56.10:5000}"
STACK="${STACK:-stagelink}"
COMPOSE="infra/swarm/docker-compose.stack.yml"
IMAGES=(web identity offers applications internships notifications)

if ! docker node ls > /dev/null 2>&1; then
  echo "This node is not a swarm manager." >&2
  exit 1
fi

echo "==> Local registry on ${REGISTRY}"
if ! docker ps --format '{{.Names}}' | grep -qx stagelink-registry; then
  docker rm -f stagelink-registry > /dev/null 2>&1 || true
  docker run -d --name stagelink-registry --restart unless-stopped \
    -p 5000:5000 registry:2 > /dev/null
  sleep 2
fi

echo "==> Building images"
docker compose -f "${COMPOSE}" build

echo "==> Publishing images to ${REGISTRY}"
for image in "${IMAGES[@]}"; do
  docker tag "stagelink/${image}:latest" "${REGISTRY}/stagelink/${image}:latest"
  docker push "${REGISTRY}/stagelink/${image}:latest" > /dev/null
  echo "  ${REGISTRY}/stagelink/${image}:latest"
done

echo "==> Deploying stack ${STACK}"
REGISTRY_PREFIX="${REGISTRY}/" docker stack deploy -c "${COMPOSE}" "${STACK}"

echo
echo "==> Evidence"

echo "-- swarm nodes (one microservice per labelled worker)"
docker node ls

echo
echo "-- labels"
for node in $(docker node ls --format '{{.Hostname}}'); do
  labels=$(docker node inspect "$node" --format '{{json .Spec.Labels}}')
  printf '  %-8s %s\n' "$node" "$labels"
done

echo
echo "-- services and placement"
docker stack services "${STACK}"
docker stack ps "${STACK}" --format 'table {{.Name}}\t{{.Node}}\t{{.CurrentState}}\t{{.Error}}'

echo
echo "-- every domain service is running on its own node"
for service in identity offers applications internships notifications; do
  nodes=$(docker service ps "${STACK}_${service}" \
    --filter desired-state=running --format '{{.Node}}' | sort -u | tr '\n' ' ')
  printf '  %-14s -> %s\n' "$service" "${nodes:-not running}"
done

cat <<EOF

Stack deployed. From the host browser:

  http://192.168.56.10/              web client
  http://192.168.56.10/svc/identity/health/   gateway route
  http://192.168.56.10:8500/ui       Consul
  http://192.168.56.10:15672         RabbitMQ (stagelink/stagelink)
  http://192.168.56.10:8081          Traefik dashboard
EOF
