# Matrice de conformité — Projet WAMS 2026

Ce document relie chaque exigence de [`Projet_WAMS_2026.md`](Projet_WAMS_2026.md)
à son implémentation dans le dépôt et à la preuve vérifiable correspondante.
Il sert de checklist pour la soutenance.

Légende : ✅ conforme · 🟡 conforme avec alternative documentée.

## 1. Exigences générales

| # | Exigence | Implémentation | Preuve | État |
| --- | --- | --- | --- | --- |
| 1 | Document de contexte, besoins métier, utilisateurs cibles, contraintes, justification du domaine | `docs/report/rapport-technique.md` §1–§4 | Rapport PDF livré | ✅ |
| 2 | Problématique propre au groupe | STAGELINK : cycle de vie complet du stage étudiant (offre → candidature → convention → suivi → évaluation) | Rapport §2, `docs/workflows.md` | ✅ |
| 3 | Dépôt Git complet | Ce dépôt, historique de commits, `.github/workflows/tests.yml` | `git log`, CI verte | ✅ |

## 2. Contraintes techniques minimales

### 2.1 Application REST métier

| Exigence | Implémentation | Preuve | État |
| --- | --- | --- | --- |
| Endpoints CRUD | `offers` (`/api/offers/`), `applications` (`/api/applications/`), `internships` (`/api/internships/`), `notifications` (`/api/notifications/`) | `contracts/*.yaml`, tests unitaires | ✅ |
| Endpoints métier | transitions de candidature, décision entreprise/université/étudiant, publication/clôture d'offre, démarrage/clôture de stage, demandes d'annulation, livrables, évaluation | `contracts/applications.yaml`, `contracts/internships.yaml`, `docs/workflows.md` | ✅ |
| Contrats explicites | OpenAPI 3 par service + AsyncAPI 2.6 pour les événements | `contracts/`, validation en CI | ✅ |

### 2.2 Service d'authentification dédié

| Exigence | Implémentation | Preuve | État |
| --- | --- | --- | --- |
| Service dédié | `services/identity` (seul émetteur de tokens) | `contracts/identity.yaml` | ✅ |
| Délivrance de tokens | JWT access + refresh, rotation et révocation | `/api/auth/login/`, `/api/auth/refresh/`, `/api/auth/logout/` | ✅ |
| Rôles et permissions | `student`, `company`, `university_admin`, `site_admin`, `supervisor` ; permissions par objet et par tenant | tests `services/*/…/test_permissions.py`, ADR-007/019 | ✅ |
| Validation locale | les autres services vérifient la signature avec `JWT_SIGNING_KEY` sans appel réseau | tests d'intégration, `docs/architecture.md` §Authentication | ✅ |
| Appels internes | secret partagé `X-Service-Token` (`INTERNAL_SERVICE_TOKEN`) | `docs/api-conventions.md`, guard Traefik | ✅ |

### 2.3 Application UI/UX

| Exigence | Implémentation | Preuve | État |
| --- | --- | --- | --- |
| Application web | `frontend/` : React 18 + Vite, servie par nginx | `http://localhost/` | ✅ |
| Consommation de l'API | client typé par service via `/svc/<service>/` | tests navigateur Playwright en CI | ✅ |
| Gestion de l'authentification | login, refresh, déconnexion, routes protégées par rôle | `frontend/src/`, smoke test CI | ✅ |

### 2.4 Communication asynchrone (RabbitMQ)

| Exigence | Implémentation | Preuve | État |
| --- | --- | --- | --- |
| File de messages | RabbitMQ 3.13 (management) | `infra/docker/docker-compose.yml` service `rabbitmq` | ✅ |
| Au moins un flux asynchrone | notifications d'`applications` et `internships` vers `notifications` | `docs/async-events.md`, ADR-020 | ✅ |
| Producteur non bloquant | publication après commit, 2 tentatives, jamais d'échec de la transaction métier | `services/*/…/event_bus.py` | ✅ |
| Consommateur robuste | `notifications-worker`, ack manuel, prefetch, retry TTL, DLQ | `api/event_consumer.py`, `management/commands/consume_events.py` | ✅ |
| Idempotence | clé unique `deduplication_key` + `get_or_create` | tests `test_event_consumer.py` | ✅ |
| Contrat | AsyncAPI 2.6 `contracts/events.yaml` | validé en CI | ✅ |
| Preuve | publication → worker → ligne en base | `tests/integration/test_async_notifications.py`, capture RabbitMQ | ✅ |

### 2.5 Service Registry / Discovery (Consul)

| Exigence | Implémentation | Preuve | État |
| --- | --- | --- | --- |
| Registre Consul | `consul` 1.20, UI `:8500/ui` | `docker compose ps` | ✅ |
| Enregistrement des instances | `infra/docker/consul/registrar.py` : API Docker, une entrée par réplica, IP conteneur | `/v1/catalog/services` | ✅ |
| Health checks | check **TCP** par réplica (HTTP refusé : `Host` non autorisé par Django) | `/v1/health/service/<svc>` → `passing` | ✅ |
| Découverte | Traefik lit le catalogue Consul ; DNS Consul disponible | `docs/multi-server.md` §3 | ✅ |
| Multi-serveurs | en Swarm, le registrar bascule sur l'enregistrement DNS | ADR-021, `deploy.sh` | ✅ |

### 2.6 Reverse proxy / Load balancer (Traefik)

| Exigence | Implémentation | Preuve | État |
| --- | --- | --- | --- |
| Traefik en frontal | `traefik` v3.1, entrypoint `:80`, dashboard `:8081` | `http://localhost/` | ✅ |
| Routage | `/svc/<service>` → service, préfixe retiré ; `/` → web | `curl http://localhost/svc/offers/health/` | ✅ |
| Balance de charge | deux réplicas `offers` répartis équitablement | `docs/lb-proof.txt`, en-tête `X-Service-Instance` | ✅ |
| Sécurité du périmètre | routeur prioritaire `internal-guard` : `/api/internal/*` → 404 | `tests/integration/test_gateway.py` | ✅ |

### 2.7 Déploiement multi-serveurs

| Exigence | Implémentation | Preuve | État |
| --- | --- | --- | --- |
| Un microservice par serveur | `infra/swarm/docker-compose.stack.yml` : contrainte `node.labels.stagelink.role == <service>` | `docker stack ps` → un nœud par service | ✅ |
| 6 machines | `infra/vagrant/Vagrantfile` : manager + 5 workers | `vagrant status`, `docker node ls` | ✅ |
| Déploiement reproductible | `infra/vagrant/lab.ps1`/`lab.sh` puis `infra/swarm/deploy.sh` | exécution documentée | ✅ |
| Registre d'images | `registry:2` sur le manager, insecure registry configuré par `provision.sh` | `docker push` / pull sur les workers | ✅ |
| Isolation des pannes | arrêt d'un worker → tâche `Pending` « no suitable node » | `docs/multi-server.md` §5 | ✅ |
| Alternative sans VirtualBox | contextes Docker distants documentés | `docs/multi-server.md` §Single-host alternative | 🟡 |

### 2.8 Architecture et flux principaux (§3)

| Exigence | Implémentation | Preuve | État |
| --- | --- | --- | --- |
| UI → Auth → token | login via Traefik, JWT renvoyé au client | `tests/integration/test_gateway.py` | ✅ |
| Validation locale ou via Auth | signature JWT vérifiée dans chaque service | tests unitaires par service | ✅ |
| Tâches lourdes via RabbitMQ | notifications asynchrones, worker séparé | `docs/async-events.md` | ✅ |
| Registre + proxy pour le routage dynamique | Consul + Traefik | démo LB | ✅ |

## 3. Livrables (§4)

| Livrable | Fichier | État |
| --- | --- | --- |
| Dépôt Git complet | ce dépôt | ✅ |
| Rapport technique (PDF) | `docs/report/rapport-technique.pdf` (source `.md`) | ✅ |
| Présentation | `docs/presentation/slides.md` (Marp) + export PDF/HTML | ✅ |
| Démonstration live | `docs/demo-script.md` | ✅ |
| Preuve du déploiement multi-serveurs | `docs/multi-server.md` + `docs/report/multi-server.svg` + sorties `deploy.sh` | ✅ |

## 4. Guide de déploiement (§5)

| Étape | Où |
| --- | --- |
| 1. Préparation des serveurs | `docs/multi-server.md` §Prerequisites, `infra/vagrant/provision.sh` |
| 2. Démarrage du broker + registre | `docker compose up rabbitmq consul` ou stack Swarm |
| 3. Déploiement des microservices | `infra/docker/docker-compose.yml`, `infra/swarm/deploy.sh` |
| 4. Configuration du reverse proxy | `infra/docker/traefik/`, `docs/deployment.md` §4 |
| 5. Tests de la communication asynchrone | `docs/async-events.md` §Running it, `docs/demo-script.md` |

## 5. Critères d'évaluation (§6)

| Critère | Poids | Où il est démontré |
| --- | --- | --- |
| Conception | 25 % | `docs/architecture.md`, ADR-001…022, rapport §5–§7 |
| Implémentation | 30 % | 5 services, contrats, tests unitaires et d'intégration |
| Déploiement multi-serveurs | 20 % | `infra/swarm/`, `infra/vagrant/`, `docs/multi-server.md` |
| Asynchrone + sécurité | 15 % | `docs/async-events.md`, JWT, guard interne, DLQ |
| Présentation + documentation | 10 % | rapport PDF, slides Marp, script de démo, cette matrice |

## 6. Correspondance ADR ↔ exigences

| ADR | Sujet | Exigence |
| --- | --- | --- |
| ADR-001 | Services alignés sur le domaine | 2.1 |
| ADR-002 | Django + DRF | 2.1, 2.2 |
| ADR-003 | Contrats OpenAPI d'abord | 2.1 |
| ADR-004 | Une base par service | 2.1, 3.1 |
| ADR-005 | Docker Compose local | 2.1–2.7 |
| ADR-007 | UUID, rôles, jetons de service | 2.2 |
| ADR-011 | Réservations et capacité | 2.1 |
| ADR-020 | RabbitMQ pour les notifications | 2.4 |
| ADR-021 | Consul + Traefik | 2.5, 2.6 |
| ADR-022 | Déploiement Swarm multi-serveurs | 2.7 |

## 7. Vérification en une commande

```bash
# pile complète
docker compose --env-file .env -f infra/docker/docker-compose.yml up -d --build

# santé via la passerelle
curl -fsS http://localhost/svc/identity/health/ \
  http://localhost/svc/offers/health/ \
  http://localhost/svc/applications/health/ \
  http://localhost/svc/internships/health/ \
  http://localhost/svc/notifications/health/

# découverte
curl -s http://localhost:8500/v1/catalog/services

# asynchrone
docker compose --env-file .env -f infra/docker/docker-compose.yml \
  logs --tail 20 notifications-worker

# équilibrage de charge
pwsh -File scripts/lb-demo.ps1
```
