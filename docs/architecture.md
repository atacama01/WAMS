# Architecture

## Overview

STAGELINK is split into five domain services. Each service owns its data and
exposes an HTTP API described by an OpenAPI contract. Services may call each
other, but they never read another service's database.

```mermaid
flowchart LR
    Browser[Web client] --> Traefik[Traefik :80]
    Traefik --> Web[web :3000/80]
    Traefik --> Identity[Identity :8001]
    Traefik --> Offers[Offers :8002]
    Traefik --> Applications[Applications :8003]
    Traefik --> Internships[Internships :8004]
    Traefik --> Notifications[Notifications :8005]

    Consul[(Consul :8500)] -.-> Traefik
    Consul -. registers .- Identity
    Consul -. registers .- Offers
    Consul -. registers .- Applications
    Consul -. registers .- Internships
    Consul -. registers .- Notifications

    Applications -->|offer and candidate data| Offers
    Applications -->|candidate identity and admin directory| Identity
    Applications -->|internship creation| Internships
    Applications -->|application events| RabbitMQ[(RabbitMQ)]
    Internships -->|participant data and admin directory| Identity
    Internships -->|place release after cancellation| Applications
    Internships -->|internship events| RabbitMQ
    RabbitMQ --> Worker[notifications-worker]
    Worker --> Notifications
    Notifications -->|delivery target data| Identity
```

Traefik is the only public entry point. It reads the service catalog from
Consul (fed by `infra/docker/consul/registrar.py`), strips the `/svc/<service>`
prefix, and load-balances across replicas. The services, their databases, the
broker and the worker stay on the internal Docker network.

## Service boundaries

| Service         | Owns                                                   | Does not own                         |
| --------------- | ------------------------------------------------------ | ------------------------------------ |
| `identity`      | Accounts, credentials, roles, profiles, sessions/tokens | Offer content, application decisions |
| `offers`        | Company offer content, requirements, visibility, search | Candidate profiles, applications     |
| `applications`  | Applications, status history, decisions, attachments    | Offer content, internship supervision|
| `internships`   | Internship records, supervision, submission files, reviews, evaluations | Applications, offer content |
| `notifications` | Notifications, delivery attempts, user preferences      | Source domain events and entities    |

If a service needs information from another domain, it either calls that
service's API or stores a minimal, explicitly-owned projection. Duplicating a
whole foreign model is not allowed.

## Communication

- **Synchronous:** REST over HTTP using the contracts in `contracts/`. Calls
  have short timeouts, retries only for idempotent operations, and degrade
  gracefully when a dependency is unavailable.
- **Asynchronous:** Applications and Internships publish versioned domain
  events to RabbitMQ after the business transaction commits. The
  `notifications-worker` consumes `application.*` and `internship.*` and stores
  notifications idempotently. Invalid messages are dead-lettered; transient
  failures are retried through a TTL queue. See
  [`async-events.md`](async-events.md) and
  [`contracts/events.yaml`](../contracts/events.yaml) (AsyncAPI 2.6).
  `NOTIFICATIONS_TRANSPORT=http` keeps the original synchronous internal
  endpoint as a fallback for standalone runs and unit tests.

## Service discovery and routing

- **Consul** is the registry. `infra/docker/consul/registrar.py` registers each
  service with its health check and Traefik tags. Consul also exposes a UI on
  port 8500 and an HTTP/DNS catalog.
- **Traefik** is the front door and load balancer on port 80. It discovers
  instances from the Consul catalog and strips the `/svc/<service>` prefix.
  Requests under `/svc/<service>/api/internal/` are answered with 404 by the
  `internal-guard` service, so internal endpoints never leave the network.
- **Multi-server:** `infra/swarm/` deploys the same services as a Docker Swarm
  stack with placement constraints (one microservice per node). The Vagrant lab
  in `infra/vagrant/` reproduces it on six virtual machines. See
  [`multi-server.md`](multi-server.md).

## Data

Each service has its own PostgreSQL database in Docker Compose. The local
fallback for a service run without Docker is SQLite. Cross-service reporting is
not performed directly against service databases; it should use an explicit
read model or data export.

The internships service also owns a media volume for uploaded submissions. It is
not a cache: files must be backed up with the database. See
[`media-storage.md`](media-storage.md).

## Authentication

`identity` is the authority for user identity. The target flow is:

1. A client authenticates with `identity` and receives a short-lived access
   token plus a refresh token.
2. The client sends the access token as a bearer token to other services.
3. Services validate token signatures and claims without calling `identity` on
   every request.

The services implement JWT-based authentication. `identity` issues tokens;
other services validate the signature locally with the shared
`JWT_SIGNING_KEY`. Trusted service-to-service calls use the shared
`X-Service-Token` secret from `INTERNAL_SERVICE_TOKEN`; they do not reuse user
access tokens.

## Configuration

All services read configuration from environment variables. `.env.example`
documents the supported values. Secrets must never be committed; production
values are injected by the deployment platform.

## Operational characteristics

- Every service exposes `GET /health/`.
- Services log to stdout as structured lines suitable for container log
  collection.
- A request that crosses service boundaries should carry a correlation ID once
  the shared middleware is introduced.
- Services are stateless apart from their databases and the internships
  submission media volume. Any other local file must not be treated as durable
  storage.

## Repository mapping

| Path                  | Purpose                                  |
| --------------------- | ---------------------------------------- |
| `services/<name>/`    | Django project, application and tests    |
| `contracts/<name>.yaml` | Public HTTP interface for the service  |
| `tests/integration/`  | Tests spanning two or more services      |
| `tests/end_to_end/`   | User-journey tests                       |
| `infra/docker/`       | Local container orchestration             |
| `docs/`               | Architecture, conventions and workflows  |
