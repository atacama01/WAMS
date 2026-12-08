# Script de démonstration live

**Durée cible : 12–15 minutes.** Le script est linéaire : chaque étape produit
une preuve visible. Les commandes sont données pour PowerShell (poste Windows) ;
l'équivalent bash est indiqué quand il diffère.

## Préparation (avant la soutenance)

```powershell
# 1. Pile complète (Traefik, Consul, RabbitMQ, worker, services, web)
docker compose --env-file .env -f infra/docker/docker-compose.yml up -d --build

# 2. Attendre que tout soit sain
docker compose --env-file .env -f infra/docker/docker-compose.yml ps

# 3. Données de démonstration (idempotent)
docker compose --env-file .env -f infra/docker/docker-compose.yml `
  exec identity python manage.py seed_demo

# 4. Vérification rapide
curl.exe -s http://localhost/svc/identity/health/
```

Ouvrir dans des onglets séparés :

| Onglet | URL |
| --- | --- |
| Application | `http://localhost/` |
| Consul | `http://localhost:8500/ui` |
| RabbitMQ | `http://localhost:15672` (`stagelink` / `stagelink`) |
| Traefik | `http://localhost:8081` |

Comptes (mot de passe unique `StagelinkDemo!2026`) :

| Rôle | Courriel |
| --- | --- |
| Étudiant | `student@stagelink.demo` |
| Entreprise | `company@stagelink.demo` |
| Université | `university@stagelink.demo` |
| Encadrant | `supervisor@stagelink.demo` |
| Admin site | `admin@stagelink.demo` |

---

## Étape 1 — Santé derrière la passerelle (1 min)

```powershell
foreach ($svc in "identity","offers","applications","internships","notifications") {
  $r = Invoke-WebRequest -UseBasicParsing "http://localhost/svc/$svc/health/"
  "{0,-15} {1}  instance={2}" -f $svc, $r.StatusCode, $r.Headers["X-Service-Instance"]
}
```

**À dire :** « Le navigateur ne connaît aucun service : tout entre par Traefik.
Chaque réponse porte le hostname de l'instance qui a servi la requête. »

**Attendu :** cinq lignes `200`, une instance différente par service.

---

## Étape 2 — Découverte Consul (1 min)

```powershell
(Invoke-RestMethod http://localhost:8500/v1/catalog/services).PSObject.Properties.Name
```

Puis dans l'UI : `http://localhost:8500/ui` → onglet **Services**.

```powershell
# Chaque réplica doit être « passing »
(Invoke-RestMethod "http://localhost:8500/v1/health/service/offers?passing=true") |
  ForEach-Object { "{0} {1}:{2}" -f $_.Service.ID, $_.Service.Address, $_.Service.Port }
```

**À dire :** « Le registrar interroge l'API Docker et enregistre chaque réplica
avec son IP et un check TCP. Le check HTTP serait rejeté par Django à cause de
l'en-tête Host. »

**Attendu :** `offers-<id> 172.x.x.x:8000`, statut `passing`.

---

## Étape 3 — Sécurité du périmètre interne (1 min)

```powershell
# Route interne : doit répondre 404 via la passerelle
curl.exe -i http://localhost/svc/offers/api/internal/offers/00000000-0000-0000-0000-000000000000/

# Depuis le réseau Docker uniquement : le service répond (401/404 métier, pas 404 de guard)
docker compose -f infra/docker/docker-compose.yml exec offers `
  curl -s -o NUL -w "%{http_code}`n" http://offers:8000/api/internal/offers/00000000-0000-0000-0000-000000000000/
```

**À dire :** « Les endpoints de service à service ne sont jamais publiés. Un
routeur Traefik prioritaire les intercepte et répond 404 avant tout routage. »

**Attendu :** `404` depuis l'extérieur ; code métier (`401`, `404` ou `200`)
depuis le réseau interne, sans passer par Traefik.

---

## Étape 4 — Parcours métier dans l'UI (4 min)

1. **Connexion étudiant** : `student@stagelink.demo` / `StagelinkDemo!2026`.
   Montrer le tableau de bord et les offres publiées.
2. **Candidature** : ouvrir une offre, postuler, vérifier la candidature dans
   « Mes candidatures ».
3. **Décision entreprise** : se déconnecter, se connecter en
   `company@stagelink.demo`, ouvrir la candidature, accepter.
4. **Validation université** : se connecter en `university@stagelink.demo`,
   valider la candidature.
5. **Acceptation étudiant** : revenir en étudiant, accepter. Le stage est créé
   automatiquement.
6. **Notification** : cloche de notifications → le message correspondant à
   chaque transition est présent.

**À dire :** « Chaque transition est contrôlée par une machine à états ; une
transition interdite renvoie 409. Les décisions sont horodatées et attribuées. »

> Si le temps manque, les étapes 1–3 suffisent ; l'asynchrone est prouvé à
> l'étape 5.

---

## Étape 5 — Asynchrone RabbitMQ (2 min)

```powershell
# 1. Vider le journal du worker pour lire la suite
docker compose -f infra/docker/docker-compose.yml logs --since 1m notifications-worker

# 2. Déclencher une transition (remplacer <ID> par l'id de candidature affiché dans l'UI)
#    Exemple : décision entreprise via l'API, avec le token du compte entreprise.
```

Dans RabbitMQ (`http://localhost:15672` → **Queues**) :

| Queue | Attendu |
| --- | --- |
| `notifications.events` | messages consommés, `0` en attente |
| `notifications.events.dlq` | `0` message |
| `stagelink.events` | exchange `topic`, durable |

```powershell
# Preuve en base : la notification a bien été écrite par le worker
docker compose -f infra/docker/docker-compose.yml exec notifications `
  python manage.py shell -c "from api.models import Notification; print(Notification.objects.count())"
```

**À dire :** « La publication a lieu après le commit. Le worker acquitte après
écriture ; la clé de déduplication rend la redélivrance inoffensive. Un échec
transitoire passe par une file de retry TTL, un message invalide part en DLQ. »

**Option forte** : arrêter le worker, provoquer une transition, montrer le
message en attente dans la queue, redémarrer le worker, montrer la notification
créée.

```powershell
docker compose -f infra/docker/docker-compose.yml stop notifications-worker
# … déclencher une transition dans l'UI …
docker compose -f infra/docker/docker-compose.yml start notifications-worker
docker compose -f infra/docker/docker-compose.yml logs --tail 20 notifications-worker
```

---

## Étape 6 — Équilibrage de charge (1 min 30)

```powershell
pwsh -File scripts/lb-demo.ps1
```

**Attendu :**

```text
Requests distributed across 2 replicas:
  <id-1>  ->  10 request(s)
  <id-2>  ->  10 request(s)

Proof from Consul:
  172.18.0.x:8000  (offers-<id-1>)
  172.18.0.y:8000  (offers-<id-2>)
```

**À dire :** « Deux réplicas, aucun port hôte fixe : c'est Traefik qui répartit
à partir du catalogue Consul. L'en-tête X-Service-Instance rend la répartition
observable. »

Le script remet l'échelle à 1 à la fin.

---

## Étape 7 — Multi-serveurs (3 min)

Si le laboratoire a été démarré avant la soutenance :

```powershell
cd infra/vagrant
vagrant status
vagrant ssh manager -c "docker node ls"
vagrant ssh manager -c "docker stack ps stagelink --format 'table {{.Name}}\t{{.Node}}\t{{.CurrentState}}'"
```

**Attendu :** 1 manager `Leader`, 5 workers `Ready` ; une tâche par service, sur
un nœud distinct.

Preuve d'isolation (optionnelle, 30 s) :

```powershell
vagrant halt worker2
vagrant ssh manager -c "docker service ps stagelink_offers"
# Pending / no suitable node (scheduling constraints not satisfied)
vagrant up worker2
```

**À dire :** « Le placement est une contrainte, pas une coïncidence : si le
serveur dédié tombe, Swarm refuse de déplacer le service ailleurs. »

> Si VirtualBox n'est pas disponible le jour J, montrer les captures et la
> sortie de `deploy.sh` conservées dans `docs/multi-server.md`, et expliquer
> l'alternative par contextes Docker.

---

## Étape 8 — Tests et CI (1 min)

```powershell
# Tests d'un service (exemple notifications)
docker compose -f infra/docker/docker-compose.yml exec notifications python manage.py test

# Rappel CI : capture de l'onglet GitHub Actions, jobs verts
```

**À dire :** « Les tests unitaires, la validation des contrats OpenAPI/AsyncAPI,
les tests d'intégration et le smoke test navigateur passent à chaque push. »

---

## Plan B (si un composant tombe)

| Panne | Contournement |
| --- | --- |
| RabbitMQ indisponible | montrer `NOTIFICATIONS_TRANSPORT=http` et le repli synchrone, expliquer la garantie « la transaction métier reste valide » |
| Traefik indisponible | appeler les ports directs `8001`–`8005` et expliquer que c'est le mode débogage |
| Consul indisponible | montrer la configuration Traefik statique de secours (non utilisée en démo) |
| Vagrant/VirtualBox absent | captures + `deploy.sh` + alternative contextes Docker |
| UI bloquée | poursuivre avec les commandes API et les journaux |

---

## Check-list finale

- [ ] Pile saine (`docker compose ps`)
- [ ] Données de démonstration chargées
- [ ] Onglets ouverts (app, Consul, RabbitMQ, Traefik)
- [ ] `docs/lb-proof.txt` prêt
- [ ] Rapport PDF et slides ouverts
- [ ] Sorties `docker node ls` / `docker stack ps` prêtes
- [ ] Chronomètre : 12–15 min
