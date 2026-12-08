"""Register STAGELINK services in Consul (WAMS 2.5-2.6).

Why this exists: the original plan used gliderlabs/registrator, but its image
still ships a Docker manifest v1, which containerd >= 2.1 refuses to pull. This
sidecar does the same job with the standard library.

Behaviour:

* it asks the Docker API (through the read-only socket) for every running
  container of each Compose service;
* each replica is registered as its own Consul instance with the container IP,
  an HTTP health check and the ``traefik.*`` tags, so Traefik discovers every
  replica and balances across them;
* instances that disappeared (scale down, redeploy) are deregistered;
* when the Docker socket is not available (Docker Swarm deploy, where every
  service has a single replica and the socket is not mounted) it falls back to
  registering the Compose/Swarm DNS name.

Consul runs in ``-dev`` mode (in-memory), so the loop also re-registers after a
Consul restart.
"""

import http.client
import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

CONSUL_URL = os.environ.get("CONSUL_URL", "http://consul:8500").rstrip("/")
INTERVAL_SECONDS = int(os.environ.get("REGISTRAR_INTERVAL_SECONDS", "30"))
DOCKER_SOCKET = os.environ.get("DOCKER_SOCKET", "/var/run/docker.sock")


def router_tags(name, rule, *, port, priority=None, middleware=None):
    tags = [
        "traefik.enable=true",
        f"traefik.http.routers.{name}.rule={rule}",
        f"traefik.http.routers.{name}.entrypoints=web",
        f"traefik.http.services.{name}.loadbalancer.server.port={port}",
    ]
    if priority is not None:
        tags.append(f"traefik.http.routers.{name}.priority={priority}")
    if middleware is not None:
        tags.append(f"traefik.http.routers.{name}.middlewares={middleware}")
        tags.append(
            f"traefik.http.middlewares.{middleware}.stripprefix.prefixes=/svc/{name}"
        )
    return tags


SERVICES = {
    "identity": {
        "port": 8000,
        "path": "/health/",
        "tags": router_tags(
            "identity",
            "PathPrefix(`/svc/identity`)",
            port=8000,
            middleware="identity-strip",
        ),
    },
    "offers": {
        "port": 8000,
        "path": "/health/",
        "tags": router_tags(
            "offers",
            "PathPrefix(`/svc/offers`)",
            port=8000,
            middleware="offers-strip",
        ),
    },
    "applications": {
        "port": 8000,
        "path": "/health/",
        "tags": router_tags(
            "applications",
            "PathPrefix(`/svc/applications`)",
            port=8000,
            middleware="applications-strip",
        ),
    },
    "internships": {
        "port": 8000,
        "path": "/health/",
        "tags": router_tags(
            "internships",
            "PathPrefix(`/svc/internships`)",
            port=8000,
            middleware="internships-strip",
        ),
    },
    "notifications": {
        "port": 8000,
        "path": "/health/",
        "tags": router_tags(
            "notifications",
            "PathPrefix(`/svc/notifications`)",
            port=8000,
            middleware="notifications-strip",
        ),
    },
    "web": {
        "port": 80,
        "path": "/",
        "tags": router_tags("web", "PathPrefix(`/`)", port=80),
    },
    "internal-guard": {
        "port": 80,
        "path": "/health",
        "tags": router_tags(
            "internal-guard",
            "PathRegexp(`^/svc/[^/]+/api/internal/`)",
            port=80,
            priority=1000,
        ),
    },
}


class UnixHTTPConnection(http.client.HTTPConnection):
    """Minimal HTTP-over-unix-socket client for the Docker Engine API."""

    def __init__(self, socket_path, timeout=5):
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self.socket_path)
        self.sock = sock


def docker_get(path):
    connection = UnixHTTPConnection(DOCKER_SOCKET)
    try:
        connection.request("GET", path, headers={"Host": "docker"})
        response = connection.getresponse()
        if response.status != 200:
            raise OSError(f"Docker API {path} returned {response.status}")
        return json.loads(response.read().decode("utf-8"))
    finally:
        connection.close()


def container_ip(container):
    networks = (container.get("NetworkSettings") or {}).get("Networks") or {}
    for network in networks.values():
        address = (network or {}).get("IPAddress")
        if address:
            return address
    return None


def replicas(service):
    """Return ``[(id, address, hostname), ...]`` for one Compose service."""

    filters = urllib.parse.quote(
        json.dumps(
            {
                "label": [f"com.docker.compose.service={service}"],
                "status": ["running"],
            }
        )
    )
    containers = docker_get(f"/containers/json?filters={filters}")
    found = []
    for summary in containers:
        container = docker_get(f"/containers/{summary['Id']}/json")
        address = container_ip(container)
        if not address:
            continue
        hostname = (container.get("Config") or {}).get("Hostname") or summary["Id"][:12]
        found.append((summary["Id"][:12], address, hostname))
    return found


def register(name, config, *, instance_id, address, port, extra_tags=()):
    payload = {
        "ID": instance_id,
        "Name": name,
        "Address": address,
        "Port": port,
        "Tags": list(config["tags"]) + list(extra_tags),
        "Check": {
            # A TCP check per replica: an instance whose socket is closed is
            # removed from Traefik even if the other replica is still healthy.
            # Django rejects unknown Host headers, so an HTTP check addressed
            # to a raw container IP would answer 400 and mark it critical.
            "TCP": f"{address}:{port}",
            "Interval": "10s",
            "Timeout": "3s",
            "DeregisterCriticalServiceAfter": "1m",
        },
    }
    request = urllib.request.Request(
        f"{CONSUL_URL}/v1/agent/service/register",
        data=json.dumps(payload).encode("utf-8"),
        method="PUT",
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(request, timeout=5).read()


def deregister(instance_id):
    request = urllib.request.Request(
        f"{CONSUL_URL}/v1/agent/service/deregister/{instance_id}",
        method="PUT",
    )
    urllib.request.urlopen(request, timeout=5).read()


def sync(registered):
    """Reconcile Consul with the containers that are running now."""

    current = set()
    docker_available = True

    for name, config in SERVICES.items():
        try:
            instances = replicas(name)
        except (OSError, ValueError) as exc:
            print(f"docker API unavailable ({exc}); using DNS registration", flush=True)
            docker_available = False
            break

        if not instances:
            print(f"no running container for {name}", flush=True)
            continue

        for instance_id, address, hostname in instances:
            service_id = f"{name}-{instance_id}"
            register(
                name,
                config,
                instance_id=service_id,
                address=address,
                port=config["port"],
                extra_tags=[f"instance.hostname={hostname}"],
            )
            current.add(service_id)

    if not docker_available:
        for name, config in SERVICES.items():
            register(
                name,
                config,
                instance_id=name,
                address=name,
                port=config["port"],
            )
            current.add(name)
    else:
        # Drop registrations created by the DNS fallback (or an older version
        # of this sidecar) so each service only exposes its real replicas.
        for name in SERVICES:
            try:
                deregister(name)
            except (urllib.error.URLError, OSError):
                pass

    for stale in registered - current:
        try:
            deregister(stale)
            print(f"deregistered {stale}", flush=True)
        except (urllib.error.URLError, OSError) as exc:
            print(f"cannot deregister {stale}: {exc}", flush=True)

    return current


def main():
    registered = set()
    while True:
        try:
            registered = sync(registered)
            print(f"consul in sync: {len(registered)} instance(s)", flush=True)
        except (urllib.error.URLError, OSError) as exc:
            print(f"consul sync failed: {exc}", flush=True)
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
