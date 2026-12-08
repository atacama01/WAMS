# STAGELINK — WAMS 2026 (guide de test)

Ce dépôt contient le projet STAGELINK, conforme aux exigences du sujet
`docs/Projet_WAMS_2026.md` (microservices REST, auth JWT, UI web, RabbitMQ,
Consul, Traefik, déploiement multi-serveurs, livrables).

Tout le projet se lance avec **Docker** : aucune installation Python/Node n'est
nécessaire pour tester la pile.

## Prérequis

- **Docker Desktop** (ou Docker Engine + plugin Compose) installé et démarré.
- ~4 Go de RAM libres pour la pile complète.
- Ports libres : `80`, `3000`, `5672`, `8001-8005`, `8081`, `8500`, `15672`.

Vérification :

```bash
docker --version
docker compose version
```

## 1. Lancer le projet (pile complète)

Depuis la racine du dépôt :

```bash
# 1) Créer le fichier d'environnement (valeurs de démo prêtes à l'emploi)
cp .env.example .env        # Linux / macOS / Git Bash
# copy .env.example .env    # Windows PowerShell / CMD

# 2) Démarrer toute la pile (build + bases + broker + Consul + Traefik + web)
docker compose --env-file .env -f infra/docker/docker-compose.yml up -d --build

# 3) Charger les comptes de démonstration
docker compose --env-file .env -f infra/docker/docker-compose.yml exec identity python manage.py seed_demo
```

Le premier démarrage prend quelques minutes (construction des images). Les
migrations s'exécutent automatiquement au démarrage des services.

Pour suivre l'état :

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml ps
```

Attendre que les services applicatifs soient `healthy`.

## 2. Accéder à l'application

| Interface | URL | Identifiants |
| --- | --- | --- |
| **Application web (point d'entrée)** | http://localhost/ | voir comptes ci-dessous |
| Consul (registre / découverte) | http://localhost:8500/ui | — |
| RabbitMQ (broker) | http://localhost:15672 | `stagelink` / `stagelink` |
| Traefik (dashboard) | http://localhost:8081 | — |

Comptes de démonstration (mot de passe commun : `StagelinkDemo!2026`) :

| Rôle | Email |
| --- | --- |
| Étudiant | `student@stagelink.demo` |
| Entreprise | `company@stagelink.demo` |
| Université | `university@stagelink.demo` |
| Encadrant | `supervisor@stagelink.demo` |
| Admin site | `admin@stagelink.demo` |

> Les services exposent aussi les ports directs `8001`–`8005` pour le débogage,
> mais le point d'entrée WAMS est Traefik sur `http://localhost` (`/svc/<service>/...`).

## 3. Vérifications rapides (preuves WAMS)

### Santé des services via la passerelle Traefik

```bash
curl http://localhost/svc/identity/health/
curl http://localhost/svc/offers/health/
curl http://localhost/svc/applications/health/
curl http://localhost/svc/internships/health/
curl http://localhost/svc/notifications/health/
```

Chaque réponse contient `"status":"ok"` et l'en-tête `X-Service-Instance`.

### Découverte Consul

```bash
curl http://localhost:8500/v1/catalog/services
```

Ou ouvrir http://localhost:8500/ui (services `identity`, `offers`,
`applications`, `internships`, `notifications`, `web` en vert).

### Communication asynchrone RabbitMQ

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml logs --tail 30 notifications-worker
```

La preuve de bout en bout (publication → worker → notification stockée) est
décrite dans `docs/demo-script.md` et couverte par
`tests/integration/test_async_notifications.py`.

### Preuve load balancing (2 réplicas)

```powershell
pwsh -File scripts/lb-demo.ps1        # Windows
```
```bash
bash scripts/lb-demo.sh               # Linux / macOS
```

Le script démarre 2 réplicas `offers`, envoie des requêtes via Traefik et montre
la répartition par `X-Service-Instance` + les instances Consul.

## 4. Déploiement multi-serveurs (exigence 2.7)

Le déploiement "un microservice par serveur" est fourni en **Docker Swarm** :

- `infra/swarm/docker-compose.stack.yml` — stack Swarm (contrainte de placement
  par nœud : un microservice par worker).
- `infra/swarm/deploy.sh` — build/push/deploy + affichage des preuves.
- `infra/vagrant/` — laboratoire reproductible de 6 VM (1 manager + 5 workers).

Lancement du labo (nécessite Vagrant + VirtualBox) :

```bash
cd infra/vagrant
./lab.ps1        # Windows
# ./lab.sh       # Linux / macOS
```

Détails et preuves attendues : `docs/multi-server.md`.

## 5. Arrêter / réinitialiser

```bash
# Arrêter
docker compose --env-file .env -f infra/docker/docker-compose.yml down

# Réinitialiser complètement (supprime aussi les bases/volumes)
docker compose --env-file .env -f infra/docker/docker-compose.yml down -v
```

## Livrables

- `docs/Projet_WAMS_2026.md` — sujet.
- `docs/compliance.md` — matrice exigence → implémentation → preuve.
- `docs/report/rapport-technique.pdf` — rapport technique.
- `docs/presentation/slides.pdf` — présentation (source Marp `slides.md`).
- `docs/demo-script.md` — script de démonstration live.
- `docs/architecture.md`, `docs/async-events.md`, `docs/multi-server.md` — détails techniques.