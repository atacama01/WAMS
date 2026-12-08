---
marp: true
theme: default
paginate: true
size: 16:9
title: STAGELINK — Pipeline microservices
description: Projet WAMS 2026 — soutenance
---

<style>
section {
  font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
  font-size: 26px;
  color: #0f172a;
  background: #ffffff;
  padding: 48px 60px;
}
section.lead {
  background: linear-gradient(135deg, #0b1c3d 0%, #1d4ed8 100%);
  color: #ffffff;
}
section.lead h1 { font-size: 78px; color: #ffffff; margin-bottom: 4px; }
section.lead h2 { color: #dbeafe; font-size: 38px; border: 0; }
section.lead p { color: #cbd5e1; }
section.lead strong { color: #ffffff; }
h1 { color: #0b1c3d; font-size: 46px; }
h2 { color: #12306b; font-size: 38px; border-bottom: 3px solid #1d4ed8; padding-bottom: 6px; }
h3 { color: #1d4ed8; }
table { font-size: 21px; }
th { background: #e8eefb; color: #0b1c3d; }
code { background: #eef2f7; color: #0f172a; }
pre { background: #0f172a; color: #e2e8f0; font-size: 18px; border-radius: 8px; }
pre code { background: transparent; color: inherit; }
blockquote { border-left: 5px solid #1d4ed8; background: #f1f5f9; color: #1e293b; padding: 8px 18px; }
strong { color: #1d4ed8; }
img { display: block; margin: 0 auto; }
section::after { color: #64748b; }
</style>

<!-- _class: lead -->

# STAGELINK

## Pipeline microservices pour la gestion des stages

**Projet WAMS 2026** · ING4 GL · S7 · UMBB

Étudiants : _à compléter_ · Encadrant : _à compléter_

---

# Sommaire

1. Contexte et problématique
2. Besoins et acteurs
3. Architecture microservices
4. Authentification et sécurité
5. Communication asynchrone (RabbitMQ)
6. Découverte et routage (Consul + Traefik)
7. Déploiement multi-serveurs (Swarm)
8. Démonstration et preuves
9. Bilan et perspectives

---

# 1. Contexte

- Le stage étudiant implique **trois acteurs** : étudiant, entreprise, université.
- Aujourd'hui : courriels, tableurs, formulaires papier.
- Conséquences : offres dupliquées, candidatures perdues, décisions non tracées.
- **Objectif** : une plateforme unique qui couvre tout le cycle de vie du stage.

> Problématique : concilier cohérence métier, autonomie des services et
> résilience des notifications.

---

# 2. Besoins et acteurs

| Acteur | Actions |
| --- | --- |
| Étudiant | chercher, candidater, accepter, déposer des livrables |
| Entreprise | publier, examiner, décider, encadrer, évaluer |
| Encadrant | suivre, valider les livrables, noter |
| Université | vérifier les conventions, suivre, valider |
| Admin site | vérifier les comptes entreprise, administrer |

**13 besoins fonctionnels** · 5 services · 1 base par service

---

# 3. Architecture — vue d'ensemble

![w:1000](../report/architecture.svg)

---

# 3. Architecture — frontières

| Service | Possède | Ne possède pas |
| --- | --- | --- |
| `identity` | comptes, JWT, rôles, profils | offres, décisions |
| `offers` | offres, recherche, capacité | candidatures |
| `applications` | candidatures, historique, décisions | suivi de stage |
| `internships` | stages, livrables, évaluations | candidatures |
| `notifications` | notifications, préférences | entités métier |

Aucun service ne lit la base d'un autre.

---

# 3. Architecture — un flux, cinq étapes

1. `POST /svc/identity/api/auth/login/` → **access + refresh token**
2. `POST /svc/applications/api/applications/` → vérification de l'offre
3. Décision entreprise → **réservation de place** + appel interne
4. Après commit → événement `application.confirmed`
5. Worker → notification idempotente en base

> La transaction métier ne dépend jamais de la livraison du message.

---

# 4. Authentification et sécurité

- **Service dédié** : `identity` est le seul émetteur de jetons.
- **JWT HS256** : access court + refresh révocable, rotation.
- **Validation locale** : chaque service vérifie la signature, sans appel réseau.
- **Rôles** : `student`, `company`, `supervisor`, `university_admin`, `site_admin`.
- **Isolation tenant** : un admin universitaire ne voit que son établissement.
- **Appels internes** : `X-Service-Token`, jamais exposé publiquement.
- **Guard Traefik** : `/svc/<service>/api/internal/*` → `404`.

---

# 5. Asynchrone — topologie RabbitMQ

```text
applications ─┐
              ├─► exchange topic « stagelink.events »
internships ──┘        │
                       ├─ application.* ─┐
                       └─ internship.*  ─┴─► notifications.events
                                                    │
                                                    ▼
                                          notifications-worker
                                                    │
                          échec ──► retry TTL 10 s ──► exchange
                          poison ─► DLQ
```

---

# 5. Asynchrone — garanties

| Propriété | Mécanisme |
| --- | --- |
| Livraison | **au moins une fois**, ack après écriture |
| Idempotence | `deduplication_key` unique + `get_or_create` |
| Panne transitoire | file de retry TTL, 3 tentatives, puis DLQ |
| Message invalide | DLQ immédiate, sans réessai |
| Broker indisponible | publication retentée, transaction métier préservée |
| Contrat | **AsyncAPI 2.6** validé en CI |

---

# 6. Découverte — Consul

- `registrar.py` interroge l'API Docker et enregistre **chaque réplica**.
- Entrée = IP conteneur + port 8000 + check **TCP**.
- Pourquoi TCP ? Django rejette un `Host` IP brute → le check HTTP renvoie 400.
- Nettoyage automatique des entrées obsolètes.
- En Swarm : repli sur l'enregistrement DNS.
- UI et API : `http://localhost:8500/ui`.

---

# 6. Routage — Traefik

```text
Navigateur ──► Traefik :80 ──► Consul (catalogue)
                   ├─ /            → web (React)
                   ├─ /svc/identity    → identity
                   ├─ /svc/offers      → offers
                   ├─ /svc/applications→ applications
                   ├─ /svc/internships → internships
                   ├─ /svc/notifications → notifications
                   └─ /api/internal/*  → 404 (guard prioritaire)
```

- Découverte dynamique, aucun rechargement.
- Dashboard : `http://localhost:8081`.
- Journal d'accès JSON.

---

# 6. Preuve — équilibrage de charge

Deux réplicas `offers`, aucun port hôte fixe, en-tête `X-Service-Instance` :

```text
Requests distributed across 2 replicas:
  490dd3963952  ->  10 request(s)
  a1794e22d9a5  ->  10 request(s)

Proof from Consul:
  172.18.0.7:8000   (offers-490dd3963952)
  172.18.0.21:8000  (offers-a1794e22d9a5)
```

→ La répartition est réelle et observable.

---

# 7. Multi-serveurs — topologie

![w:1050](../report/multi-server.svg)

---

# 7. Multi-serveurs — placement

```yaml
deploy:
  placement:
    constraints: [node.labels.stagelink.role == identity]
```

- 6 VM : 1 manager + 5 workers (Vagrant + VirtualBox).
- Un microservice par worker, épinglé par label.
- Registre local `192.168.56.10:5000` pour distribuer les images.
- Réseau overlay Swarm partagé.

```bash
cd infra/vagrant && ./lab.ps1
```

---

# 7. Multi-serveurs — preuves

```text
$ docker node ls
manager   Ready   Active   Leader
worker1   Ready   Active
worker2   Ready   Active
worker3   Ready   Active
worker4   Ready   Active
worker5   Ready   Active

$ docker stack ps stagelink
stagelink_identity.1              worker1   Running
stagelink_offers.1                worker2   Running
stagelink_applications.1          worker3   Running
stagelink_internships.1           worker4   Running
stagelink_notifications.1         worker5   Running
```

---

# 7. Multi-serveurs — isolation de panne

```bash
vagrant halt worker2
vagrant ssh manager -c "docker service ps stagelink_offers"
```

```text
stagelink_offers.1  Pending  no suitable node
                    (scheduling constraints not satisfied)
```

→ La contrainte de placement est **réelle**, pas une coïncidence.

---

# 8. Démonstration — parcours

1. **Santé** : les cinq services via Traefik.
2. **Découverte** : catalogue Consul, checks `passing`.
3. **Sécurité** : route interne → `404`.
4. **Métier** : login étudiant, candidature, décision entreprise.
5. **Asynchrone** : RabbitMQ → worker → notification.
6. **Équilibrage** : deux réplicas, 10/10.
7. **Multi-serveurs** : `docker stack ps` + panne d'un worker.

> Script complet : `docs/demo-script.md`

---

# 8. Validation

| Niveau | Contenu | Résultat |
| --- | --- | --- |
| Unitaires | 5 services, bus, transitions, consommateur | suites vertes |
| Intégration | passerelle, Consul, guard, asynchrone | verts |
| Contrats | OpenAPI + AsyncAPI en CI | valides |
| Frontend | lint, build, smoke Playwright | vert |
| Charge | 2 réplicas, répartition 10/10 | prouvé |

---

# 9. Bilan

**Livré**

- 5 services Django + web React + 5 bases PostgreSQL
- RabbitMQ : exchange topic, retry, DLQ, idempotence
- Consul : découverte par réplica, checks TCP
- Traefik : routage, LB, guard interne
- Swarm : 6 nœuds, un service par serveur
- Rapport, slides, script de démo, matrice de conformité

**Perspectives**

- Outbox transactionnelle, OpenTelemetry, Prometheus/Grafana
- Consul avec ACL et quorum, registre TLS

---

# Merci

## Questions

**Dépôt** : `https://github.com/atacama01/WAMS`

**Démo** : `http://localhost/` · Consul `:8500` · RabbitMQ `:15672`

