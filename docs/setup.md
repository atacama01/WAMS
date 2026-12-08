# Setup

## Prerequisites

| Tool                  | Version            |
| --------------------- | ------------------ |
| Git                   | 2.30+              |
| Docker Engine         | 24+                |
| Docker Compose plugin | 2.24+              |
| Python (local runs)   | 3.12               |

You need roughly 4 GB of free memory to run all five services and databases.

## 1. Clone the repository

```bash
git clone <repository-url> stagelink
cd stagelink
```

## 2. Create the environment file

```bash
cp .env.example .env
```

Review `.env`. The defaults are intended for local development only. Use real
secrets and a strong database password for any shared environment. Each service
gets its own database from Compose; the shared `JWT_SIGNING_KEY` and
`INTERNAL_SERVICE_TOKEN` must be identical across the services that use them.

## 3. Start the stack

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml up --build
```

The first run builds five images and initialises five PostgreSQL databases. Use
`-d` to run in the background:

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml up --build -d
```

The stack also starts three scheduler sidecars, `scheduler-offers`,
`scheduler-applications` and `scheduler-internships`, which run the idempotent
maintenance commands every five minutes. Failed runs are retried on the next
interval; stop them with the rest of the stack.

## Account lifecycle

Registration, login and refresh are not the whole account API. The front end
should use these routes:

| Route | Purpose |
| --- | --- |
| `POST /api/auth/logout/` | Blacklist one refresh token. Idempotent. |
| `POST /api/users/me/password/` | Change password with `current_password` + `new_password`; revokes every refresh token. |
| `POST /api/users/me/deactivate/` | Deactivate the account with `password`; revokes every refresh token. |

Refresh tokens rotate on use: always store the new `refresh` value returned by
`POST /api/auth/refresh/`. Access tokens last 15 minutes by default and are not
individually revocable.

## Provisioning and user directory

Public registration is limited to `company`. Students, supervisors and
administrators must be provisioned:

| Caller | May create / edit | Scope |
| --- | --- | --- |
| `platform_admin` | `student`, `company`, `university_admin`, `supervisor` | All accounts; company verification allowed |
| `university_admin` | `student`, `supervisor` | Only accounts whose `university` matches their own profile (case-insensitive, trimmed) |

```bash
# Bootstrap platform admin token (the seeded admin is the bootstrap account)
ACCESS=$(curl -s -X POST http://localhost:8001/api/auth/login/ \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@stagelink.demo","password":"StagelinkDemo!2026"}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["access"])')

# Provision a university admin with an institution; their token can then create
# students and supervisors for that institution only.
curl -s -X POST http://localhost:8001/api/admin/users/ \
  -H "Authorization: Bearer $ACCESS" -H 'Content-Type: application/json' \
  -d '{"email":"admin@university.demo","name":"University Admin",
       "role":"university_admin","generate_password":true,
       "university":"Demo University"}'
```

`POST /api/admin/users/` accepts either `password` or `generate_password: true`;
a generated password is returned **once** as `one_time_password`. A non-blank
`university` is required for `student`, `supervisor` and `university_admin`
accounts, so every scoped account has an institution from the start. The same
endpoint supports `GET /api/admin/users/` (`role`, `q`, `university`, `page`)
and `PATCH /api/admin/users/{id}/` for name, email, profile fields and
activation. Platform admin may also verify/reject companies via
`POST /api/admin/companies/{id}/verify/` and `/reject/`.

Access and refresh tokens carry a `university` claim. Applications and
Internships use it to scope university-administrator reads and decisions to
students of the caller's institution; a blank claim yields an empty result, and
an Identity outage returns `503` rather than widening the scope.

Any signed-in user can resolve the UUIDs carried by applications and
internships:

- `GET /api/users/lookup/?ids=<uuid,uuid,...>` — up to 100 ids, requested order
  preserved, unknown ids omitted, deactivated users included.
- `GET /api/users/?q=&role=&university=&page=` — searchable directory, 20 per
  page (active accounts only).
- `GET /api/users/{id}/` — one visibility-filtered account.

Every caller receives `id`, `name` and `role`. Supervisors and companies also
receive a student's `university`, `department`, `specialty` and
`academic_year`. Email, phone and `matricule` are returned only to the account
owner and to university/platform administrators. Anonymous callers can read a
company's verification state from `GET /api/companies/{id}/verification/`
(`pending`, `active` or `rejected`); the full public profile remains available
only for verified, active companies.

## 4. Verify the services

The public entry point is Traefik (http://localhost). The control planes are:

| UI | URL |
| --- | --- |
| Web client | http://localhost/ |
| Consul | http://localhost:8500/ui |
| RabbitMQ | http://localhost:15672 (stagelink / stagelink) |
| Traefik dashboard | http://localhost:8081 |

Health through the gateway:

`ash
for svc in identity offers applications internships notifications; do
  curl --fail "http://localhost/svc//health/"
done
`

Direct service ports (8001–8005) remain published for debugging. The web
container serves the built client and proxies /svc/<service>/ to
the matching API, so the browser only uses one origin. It is part of the
default `docker compose up` stack; use `npm run dev` in `frontend/` for local
development with hot reload (the Vite proxy uses the same `/svc/*` prefixes).

Each response should be similar to:

```json
{"status": "ok", "service": "identity"}
```

## Seed demo data

One command creates the full demo tenant: 17 accounts, all role profiles, the
verification states needed by the platform screens, a published offer and the
front-end name directory:

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml \
  exec identity python manage.py seed_demo
```

| Role                            | Email                            | Verification |
| ------------------------------- | -------------------------------- | ------------ |
| Platform admin                  | `admin@stagelink.demo`           | —            |
| University admin                | `university@stagelink.demo`      | — (Demo University) |
| University admin (2nd institution) | `university-2@stagelink.demo` | — (Second University) |
| Company (Demo Company Ltd)      | `company@stagelink.demo`         | active       |
| Company (ABC Company)           | `abc-company@stagelink.demo`     | active       |
| Company (EURL FARISSIA)         | `eurl-farissia@stagelink.demo`   | active       |
| Company (Horizon Internships)   | `horizon@stagelink.demo`         | pending      |
| Company (Delta Services)        | `delta-services@stagelink.demo`  | pending      |
| Company (Vertex Consulting)     | `vertex@stagelink.demo`          | rejected     |
| Supervisors (3)                 | `supervisor@`, `supervisor-2@`, `supervisor-3@stagelink.demo` | — |
| Students (5)                    | `student@`, `student-2@` … `student-5@stagelink.demo` | — |

Every account uses the password `StagelinkDemo!2026`. Only active companies and
non-company accounts can log in immediately; pending and rejected companies are
inactive until the platform admin verifies them. Role profiles are complete,
and the active `company` account owns a published
`Software Engineering Internship` offer with capacity 3.

The command also rewrites `frontend/src/demo/directory.json` with the actual
user ids. Set `VITE_DEMO_DIRECTORY=1` (already in `.env.example`) when running
the client so student and supervisor ids resolve to names. New clients should
use the live directory instead: `GET /api/users/lookup/?ids=<uuid,uuid,...>`
returns names and a student's academic line to any signed-in user (max 100 ids
per request), and `GET /api/users/?q=&role=&university=` searches it. The demo
file remains a fallback for the existing client.

The command is idempotent. Rerunning it resets the demo account passwords,
converges profiles and verification states, and leaves an already-published
offer untouched. A verification decision made through the UI is preserved. It
refuses to run while `DJANGO_DEBUG` is false unless you pass `--force`, which
prevents accidental seeding of a production database.

Useful options:

```bash
# Identity only (Offers is not running yet)
... exec identity python manage.py seed_demo --skip-offer

# Machine-readable output
... exec identity python manage.py seed_demo --json

# Keep an existing front-end directory file
... exec identity python manage.py seed_demo --skip-directory

# Point at a different Offers instance or change the offer
... exec identity python manage.py seed_demo \
  --offers-url http://localhost:8002 \
  --offer-title "Data Engineering Internship" \
  --offer-capacity 5 \
  --offer-deadline-days 60
```

`--password` and `--domain` change the shared demo password and email domain;
`--directory-file` overrides the directory output path. Identity writes its own
accounts through the ORM and creates the offer through the Offers HTTP API; it
never reads another service's database.

### Cross-service demo data

After the identity seed, populate the domain screens with a second, idempotent
script that drives every flow through **public HTTP APIs only**:

```bash
python tests/integration/seed_rich_demo.py
python tests/integration/seed_rich_demo.py --json
```

It creates six offer states, applications in every status, four internships
(completed with a `17.50` evaluation and two submission versions, cancelled,
confirmed/unassigned, in-progress with a pending submission), cancellation
requests in all three states, and read/unread notifications for each role.
The script never calls `/api/internal/*`; service-to-service effects such as
internship creation and notification delivery happen inside the services.

Rerunning skips completed decisions and reuses objects by their exact demo
titles, so it is safe for a top-up. For a clean rehearsal, recreate the stack,
run both seeds in order, then perform the walkthrough; repeat once more before
the freeze. Override service URLs with `--identity-url`, `--offers-url`,
`--applications-url`, `--internships-url` and `--notifications-url` (or the
matching `*_BASE_URL` environment variables) when the stack is not on the
default local ports.

## Uploads and media

The internships service stores student submissions on the `internships-media`
Docker volume mounted at `/app/media`:

```bash
# The volume must be listed
docker volume ls | grep internships-media

# An upload created through the API must survive a recreate
docker compose --env-file .env -f infra/docker/docker-compose.yml \
  exec internships find /app/media -type f
```

Files are never served from a public URL; downloads use the authorised endpoint.
The 10 MB limit is controlled by `MAX_SUBMISSION_SIZE_BYTES`. If you add a
reverse proxy, set `client_max_body_size` slightly above it. Backup and restore
procedures are in [`media-storage.md`](media-storage.md).

## 5. Useful Compose commands

```bash
# Follow all logs
docker compose --env-file .env -f infra/docker/docker-compose.yml logs -f

# Follow one service
docker compose --env-file .env -f infra/docker/docker-compose.yml logs -f offers

# Rebuild one service after a dependency change
docker compose --env-file .env -f infra/docker/docker-compose.yml up --build offers

# Stop containers but keep database volumes
docker compose --env-file .env -f infra/docker/docker-compose.yml down

# Stop and remove local database volumes
docker compose --env-file .env -f infra/docker/docker-compose.yml down -v
```

## Run the web client and its checks

```bash
# Development server on http://localhost:3000 (needs the API stack running)
cd frontend
npm ci
VITE_DEMO_DIRECTORY=1 npm run dev
```

The four gates must pass before any client change is merged:

```bash
cd frontend
npm run typecheck
npm run lint
npm run test
npm run build
```

A browser smoke test checks that each seeded role can log in and reach its
dashboard. It needs the Compose stack (including `web`) running and seeded:

```bash
npx playwright install chromium       # once per machine
npm run test:e2e
```

CI runs the gates in the `web-gates` job and the smoke test in `web-smoke`.

## Run a service outside Docker

```bash
cd services/offers
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver 8002
```

Without database environment variables, every service uses SQLite at
`services/<service>/db.sqlite3`. This is convenient for unit tests but does not
exercise PostgreSQL-specific behaviour.

To use a running Compose database from the host, expose the database port in a
local override file and set `DB_ENGINE=django.db.backends.postgresql` plus
`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, and `DB_PASSWORD`. `identity` and
`applications` also accept a `DATABASE_URL`, which takes precedence when set.
By default, database ports are not published to the host.

## Run tests

```bash
cd services/identity
python manage.py check
python manage.py test
```

Repeat for the other services, or run all of them:

```bash
for service in identity offers applications internships notifications; do
  (cd "services/$service" && python manage.py test) || exit 1
done
```

The shared CI workflow runs every suite against PostgreSQL. To reproduce that
locally, provide `DB_ENGINE=django.db.backends.postgresql` plus the `DB_*`
variables; the notifications concurrency test in particular is only meaningful
against PostgreSQL.

Cross-service tests live in `tests/integration/` and run against the Compose
stack over real HTTP:

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml up -d --build \
  identity offers applications internships

# The real-account flow test uses the demo platform administrator.
docker compose --env-file .env -f infra/docker/docker-compose.yml \
  exec -T identity python manage.py seed_demo

python3.12 -m venv .venv
source .venv/bin/activate
pip install -r tests/integration/requirements.txt
python -m unittest discover -s tests/integration -v
```

The suite reads `JWT_SIGNING_KEY` and `INTERNAL_SERVICE_TOKEN` from the
environment; its defaults match `.env.example`. `tests/integration/test_identity.py`
creates real accounts through the API and signs them in, rather than minting
tokens. If the platform administrator has not been seeded, the full-flow test
skips with instructions. See
[`tests/integration/README.md`](../tests/integration/README.md) for the covered
scenarios and cleanup commands.

## Reset local data

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml down -v
docker compose --env-file .env -f infra/docker/docker-compose.yml up --build
```

This permanently removes the local databases.

## Frontend

The React web client is in `frontend/`. Run `npm install && npm run dev` there
to serve it on `http://localhost:3000`; see `frontend/README.md` for the full
workflow.

The APIs accept browser requests from the origins in `CORS_ALLOWED_ORIGINS`.
The Compose default allows `http://localhost:3000` and
`http://127.0.0.1:3000`. Update the root `.env` if the front end uses another
port. Authentication uses the `Authorization: Bearer <access>` header, not
cookies.

For production deployment, TLS, backups, schedulers and the security checklist,
see [deployment.md](deployment.md).

## Troubleshooting

### `env file .env not found`

The commands must run from the repository root, and the file must exist:

```bash
cp .env.example .env
```

### Port already in use

Change the host side of the mapping in
`infra/docker/docker-compose.yml` (for example `"8102:8000"`) or stop the
process using the port:

```bash
ss -ltnp | grep 8002
```

### A container exits immediately

Inspect its logs:

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml logs --tail=100 offers
```

Common causes are an unavailable database, a failed migration, or an invalid
environment value.

### Database authentication failure

The PostgreSQL volume keeps the credentials from its first initialisation.
After changing `POSTGRES_USER` or `POSTGRES_PASSWORD`, recreate the volumes with
`down -v` in local development only.

### Changes are not visible

Images copy source code at build time. Rebuild the affected service:

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml up --build offers
```
