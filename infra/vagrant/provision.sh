#!/usr/bin/env bash
# Provision one STAGELINK lab VM: Docker Engine, compose plugin and the local
# registry used by the swarm deployment.
set -euo pipefail

NODE_NAME="${1:-unknown}"
echo "Provisioning ${NODE_NAME}"

export DEBIAN_FRONTEND=noninteractive

if ! command -v docker >/dev/null 2>&1; then
  apt-get update -qq
  apt-get install -y -qq ca-certificates curl gnupg
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
    | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -qq
  apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

# The manager publishes the registry on 192.168.56.10:5000 over plain HTTP.
# Every node must accept it as insecure, otherwise `docker stack deploy`
# cannot pull the STAGELINK images built by the manager.
mkdir -p /etc/docker
cat > /etc/docker/daemon.json <<'JSON'
{
  "insecure-registries": ["192.168.56.10:5000"]
}
JSON

systemctl enable docker
systemctl restart docker
usermod -aG docker vagrant || true

# Swarm node labels and hostnames are used by the placement constraints.
hostnamectl set-hostname "${NODE_NAME}"

echo "Docker $(docker --version) ready on ${NODE_NAME}"
