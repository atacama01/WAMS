# STAGELINK

STAGELINK is a service-oriented platform that connects students with internship
opportunities and helps companies manage the full internship lifecycle.

The repository is organised as a set of independently deployable Django
services with explicit, contract-first HTTP APIs.

## Services

| Service         | Responsibility                                      | Local port |
| --------------- | --------------------------------------------------- | ---------- |
| `identity`      | Accounts, authentication and profiles               | `8001`     |
| `offers`        | Internship offers and search                        | `8002`     |
| `applications`  | Applications and their status transitions           | `8003`     |
| `internships`   | Active internships and supervision                  | `8004`     |
| `notifications` | User notifications and delivery preferences         | `8005`     |

The web client lives in [`frontend/`](frontend/README.md). It is a React 18
single-page application that consumes the contracts through `/svc/<service>/`.

## Repository layout

```text
services/    Django services, one database per service
contracts/   OpenAPI descriptions, one per service + AsyncAPI events
frontend/    React 18 web client
tests/       Cross-service integration, end-to-end tests and fixtures
infra/       Docker Compose stack, Swarm stack and Vagrant multi-server lab
scripts/     Operational scripts (load-balancing proof, …)
docs/        Architecture, report, slides, demo script, decisions
```

## Quick start

```bash
cp .env.example .env

docker compose --env-file .env -f infra/docker/docker-compose.yml up --build
```

Once the containers are healthy, the public entry point is Traefik on port 80:

```bash
curl http://localhost/svc/identity/health/
curl http://localhost/svc/offers/health/
curl http://localhost/svc/applications/health/
curl http://localhost/svc/internships/health/
curl http://localhost/svc/notifications/health/
```

Each service also keeps its direct port for debugging (`8001`–`8005`), and the
web client is served at `http://localhost/`. The control planes are available at
`http://localhost:8500/ui` (Consul), `http://localhost:15672` (RabbitMQ,
`stagelink`/`stagelink`) and `http://localhost:8081` (Traefik dashboard).

To run a single service without Docker:

```bash
cd services/offers
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver 8002
```

To create the demo accounts, a verified company and a published offer in one
step:

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml \
  exec identity python manage.py seed_demo
```

All demo accounts use the password `StagelinkDemo!2026`; see
[`docs/setup.md`](docs/setup.md#seed-demo-data) for the account list and flags.

See [`docs/setup.md`](docs/setup.md) for prerequisites and troubleshooting, and
[`docs/deployment.md`](docs/deployment.md) for production TLS, secrets,
backups, schedulers and the security checklist.

## WAMS 2026 — microservices pipeline (how to run / test)

> **Tester le projet en 3 commandes (Docker uniquement) :** voir [READMEWAMS.md](READMEWAMS.md).

The repository fulfils the WAMS 2026 requirements end to end:

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| REST business API + authentication service | five Django services, identity issues JWTs | [docs/architecture.md](docs/architecture.md) |
| Web UI/UX | React 18 client behind Traefik | rontend/, CI smoke test |
| Asynchronous communication (RabbitMQ) | topic exchange, TTL retry, DLQ, idempotent worker | [docs/async-events.md](docs/async-events.md) |
| Service registry (Consul) | per-replica registration with TCP checks | [docs/multi-server.md](docs/multi-server.md) |
| Reverse proxy / load balancer (Traefik) | /svc/<service> routing, internal guard, balancing | [docs/lb-proof.txt](docs/lb-proof.txt) |
| Multi-server deployment | Docker Swarm, one microservice per node | [infra/swarm/](infra/swarm), [infra/vagrant/](infra/vagrant) |

Deliverables:

- [READMEWAMS.md](READMEWAMS.md) — **run/test guide for the reviewer**.
- [docs/compliance.md](docs/compliance.md) — requirement ↔ implementation matrix.
- [docs/report/rapport-technique.pdf](docs/report/rapport-technique.pdf) — technical report.
- [docs/presentation/slides.pdf](docs/presentation/slides.pdf) — slides (Marp source in docs/presentation/slides.md).
- [docs/demo-script.md](docs/demo-script.md) — 12–15 minute live demo.

The Swarm lab creates one manager and five workers, pins each microservice to its
own server with a node label, and prints the placement evidence. See
[docs/multi-server.md](docs/multi-server.md) for the topology and the
reproduction steps. scripts/lb-demo.ps1 (or .sh) proves load balancing across
two replicas.
