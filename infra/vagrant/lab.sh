#!/usr/bin/env bash
# STAGELINK multi-server lab (WAMS 2.7).
#
# Creates the swarm (manager + five workers), labels every node with the
# microservice it hosts, then delegates the build/publish/deploy to
# infra/swarm/deploy.sh inside the manager VM.
#
#   cd infra/vagrant
#   ./lab.sh
#
# Prerequisites: Vagrant and VirtualBox on the host, ~10 GB RAM available for
# the six VMs. First run downloads the Ubuntu box and provisions Docker.
set -euo pipefail

cd "$(dirname "$0")"

manager="manager"
manager_ip="192.168.56.10"
workers=(worker1:identity worker2:offers worker3:applications worker4:internships worker5:notifications)

echo "==> Bringing up the six VMs (this can take a while on first run)"
vagrant up

echo "==> Initialising the swarm on ${manager}"
vagrant ssh "$manager" -c "docker swarm init --advertise-addr ${manager_ip} 2>/dev/null || true" || true
token=$(vagrant ssh "$manager" -c "docker swarm join-token -q worker" | tr -d '\r\n')
if [ -z "$token" ]; then
  echo "Could not read the worker join token" >&2
  exit 1
fi

for entry in "${workers[@]}"; do
  worker="${entry%%:*}"
  echo "==> Joining ${worker}"
  vagrant ssh "$worker" -c "docker swarm join --token $token ${manager_ip}:2377 2>/dev/null || true" || true
done

echo "==> Labelling nodes"
for entry in "${workers[@]}"; do
  worker="${entry%%:*}"
  role="${entry##*:}"
  vagrant ssh "$manager" -c "docker node update --label-add stagelink.role=${role} ${worker}"
done

echo "==> Building, publishing and deploying the stack"
vagrant ssh "$manager" -c "bash /vagrant/infra/swarm/deploy.sh"

echo
echo "Lab is ready. Open http://${manager_ip}/ for the web client."
