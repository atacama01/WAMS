# Multi-server deployment (WAMS 2.7)

This document proves and reproduces the requirement "each microservice runs on a
distinct server". The development stack in
[`infra/docker/docker-compose.yml`](../infra/docker/docker-compose.yml) stays
single-host; the multi-server stack lives in
[`infra/swarm/docker-compose.stack.yml`](../infra/swarm/docker-compose.stack.yml)
and is deployed with Docker Swarm.

## Topology

| Node | IP | Hosts |
| --- | --- | --- |
| `manager` | `192.168.56.10` | Traefik, Consul, RabbitMQ, registry, web client, all five databases |
| `worker1` | `192.168.56.11` | `identity` + its database |
| `worker2` | `192.168.56.12` | `offers` + its database |
| `worker3` | `192.168.56.13` | `applications` + its database |
| `worker4` | `192.168.56.14` | `internships` + its database |
| `worker5` | `192.168.56.15` | `notifications` + its database + `notifications-worker` |

Each microservice is pinned with a Swarm placement constraint on a node label:

```yaml
deploy:
  placement:
    constraints: [node.labels.stagelink.role == identity]
```

`infra/vagrant/lab.ps1` (or `lab.sh`) labels the nodes, so a service can only
start on its dedicated worker. If that worker is down, Swarm reports
`no suitable node` instead of silently moving the service elsewhere — which is
exactly the proof the assignment asks for.

## Prerequisites

On the workstation:

- Vagrant ≥ 2.4
- VirtualBox ≥ 7.0
- ~10 GB free RAM (manager 4 GB, five workers 1.5 GB each)
- ~15 GB free disk

Install on Windows:

```powershell
winget install Hashicorp.Vagrant
winget install Oracle.VirtualBox
```

## Run the lab

```bash
cd infra/vagrant
./lab.ps1        # Windows PowerShell
./lab.sh         # Linux / macOS
```

The script:

1. `vagrant up` — creates and provisions the six Ubuntu 22.04 VMs (Docker
   Engine, Compose plugin, insecure registry `192.168.56.10:5000`);
2. initialises the swarm on the manager and joins the five workers;
3. labels each worker with `stagelink.role=<microservice>`;
4. runs [`infra/swarm/deploy.sh`](../infra/swarm/deploy.sh) on the manager:
   starts a local registry, builds the six images, pushes them, runs
   `docker stack deploy` and prints the evidence.

First run takes 15–30 minutes (box download + Docker install + image builds).
Later runs only rebuild what changed.

## Evidence checklist

### 1. Six nodes, one manager and five workers

```bash
vagrant ssh manager -c "docker node ls"
```

Expected: one `Leader` and five `Ready` workers.

### 2. Each microservice on its own node

```bash
vagrant ssh manager -c "docker stack ps stagelink \
  --format 'table {{.Name}}\t{{.Node}}\t{{.CurrentState}}'"
```

Expected (one line per task):

| Service | Node |
| --- | --- |
| `stagelink_identity` | `worker1` |
| `stagelink_offers` | `worker2` |
| `stagelink_applications` | `worker3` |
| `stagelink_internships` | `worker4` |
| `stagelink_notifications` | `worker5` |
| `stagelink_notifications-worker` | `worker5` |

`deploy.sh` prints the computed `service -> node` table at the end, which is the
artifact to screenshot for the report.

### 3. Registry and discovery across servers

```bash
curl http://192.168.56.10:8500/v1/catalog/services
curl http://192.168.56.10/svc/identity/health/
```

Traefik reads the Consul catalog and routes to the task IP on the worker,
across the overlay network.

### 4. Asynchronous flow across servers

```bash
curl -X POST http://192.168.56.10/svc/identity/api/auth/login/ \
  -H 'Content-Type: application/json' \
  -d '{"email":"student@stagelink.demo","password":"StagelinkDemo!2026"}'

curl http://192.168.56.10:15672   # RabbitMQ UI, stagelink / stagelink
```

The applications task on `worker3` publishes to RabbitMQ on the manager; the
worker task on `worker5` consumes it and writes to the notifications database
on `worker5`.

### 5. Failure isolation (optional but convincing)

```bash
vagrant halt worker2
vagrant ssh manager -c "docker service ps stagelink_offers"
```

The offers task is rescheduled but stays `Pending` with
`no suitable node (scheduling constraints not satisfied)`: proof that placement
is a real constraint, not a coincidence.

## Single-host alternative: Docker contexts

If installing VirtualBox is not possible, the same stack can run on remote
Docker hosts reached through `docker context`. The requirement is about
separate servers; the contexts must point at different machines.

```bash
docker context create worker1 --docker "host=ssh://user@server1"
docker context create worker2 --docker "host=ssh://user@server2"
# ... one context per worker, then join them to the swarm
docker --context worker1 swarm join --token <token> 192.168.56.10:2377
```

Then label the nodes and run `bash infra/swarm/deploy.sh` from the manager.
This path is documented for completeness; the Vagrant lab is the reproducible
one and the one used for the demo.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `no suitable node` | The worker label is missing. Re-run the label step or `docker node update --label-add stagelink.role=<svc> <node>`. |
| Image pull fails on a worker | The worker cannot reach `192.168.56.10:5000`. Check `/etc/docker/daemon.json` has the insecure registry and restart Docker. |
| `docker swarm init` says already part of a swarm | The VM kept state; `docker swarm leave --force` on the node and re-run. |
| VMs are slow / host swaps | Close Docker Desktop and other heavy apps; the lab needs ~10 GB RAM. |
| Port 80 already used on the host | The lab is isolated inside VirtualBox; only the host's own port 80 matters for the Compose stack. |
| `vagrant up` fails on Hyper-V | Disable Hyper-V or use the VirtualBox provider explicitly (`VAGRANT_DEFAULT_PROVIDER=virtualbox`). |

## Security notes

The lab is a demonstration environment. For a real deployment:

- run Consul with ACLs and a three-node server quorum, not `-dev`;
- terminate TLS at Traefik (`--entrypoints.websecure`) and redirect HTTP;
- keep RabbitMQ credentials and `JWT_SIGNING_KEY` in Swarm secrets, not the
  stack file;
- publish the registry with TLS and authentication, or use a managed registry;
- restrict the Docker socket used by `consul-registrar` (Compose only).
