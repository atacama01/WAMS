# STAGELINK — Rapport technique

**Pipeline microservices pour la gestion des stages étudiants**

Projet WAMS 2026 — ING4 GL, S7, UMBB
Dépôt : `https://github.com/atacama01/WAMS`

---

## Résumé

STAGELINK est une plateforme qui relie étudiants, entreprises et universités
autour du stage : publication d'offres, candidatures, décisions, convention,
suivi, livrables et évaluation. Le système est découpé en cinq services Django
autonomes, chacun propriétaire de sa base de données, exposant une API REST
contractuelle. Une passerelle Traefik alimentée par le catalogue Consul forme le
point d'entrée unique et répartit la charge. Les notifications de candidature et
de stage transitent par RabbitMQ, ce qui découple les transactions métier de la
livraison des messages. Le déploiement cible est un cluster Docker Swarm de six
machines — un manager et cinq workers — où chaque microservice est épinglé à un
serveur distinct par contrainte de placement.

Ce rapport documente le contexte, les besoins, les choix d'architecture, les
mécanismes asynchrones, la sécurité, le déploiement multi-serveurs et les
preuves de validation.

---

## 1. Contexte

### 1.1 Domaine applicatif

La gestion des stages est un processus transverse à trois acteurs :

- l'**étudiant** cherche une offre, candidate, suit l'avancement, dépose ses
  livrables et consulte son évaluation ;
- l'**entreprise** publie des offres, examine les candidatures, décide, encadre
  le stagiaire et évalue ;
- l'**université** vérifie les conventions, suit les stages, valide les
  livrables et les notes.

Dans la plupart des établissements, ce processus reste éclaté entre courriels,
tableurs et formulaires papier. Les conséquences sont connues : offres
dupliquées, candidatures perdues, absence de traçabilité, délais de validation,
et impossibilité de produire des indicateurs fiables.

### 1.2 Problématique

> Comment concevoir une plateforme unique, fiable et évolutive qui couvre tout
> le cycle de vie du stage, tout en garantissant l'autonomie des services, la
> traçabilité des décisions et la résilience des notifications ?

La contrainte structurante est double : les données de chaque domaine doivent
rester cohérentes localement (une candidature ne doit jamais bloquer parce que
le service de notifications est indisponible), et le système doit pouvoir
évoluer service par service, y compris sur des serveurs séparés.

### 1.3 Justification du choix

Le domaine a été retenu pour quatre raisons :

1. **Un vrai cycle métier** : plusieurs états, plusieurs acteurs, des règles de
   gestion (capacité d'une offre, réservation de place, annulation) qui
   justifient un découpage par domaine plutôt qu'un monolithe CRUD.
2. **Des flux asynchrones naturels** : chaque changement d'état produit une
   notification pour un ou plusieurs acteurs — cas d'usage canonique d'une file
   de messages.
3. **Des frontières de données nettes** : offres, candidatures, stages,
   identités et notifications appartiennent à des équipes et à des cycles de vie
   différents.
4. **Un besoin de déploiement réaliste** : le volume de candidatures est
   irrégulier (pics en début d'année) ; la possibilité de répliquer un service
   et de le placer sur un serveur dédié a une valeur opérationnelle concrète.

---

## 2. Besoins

### 2.1 Besoins fonctionnels

| Réf. | Besoin | Service |
| --- | --- | --- |
| F1 | Inscription, connexion, rafraîchissement et révocation de session | `identity` |
| F2 | Gestion des profils et de l'annuaire (étudiants, entreprises, encadrants) | `identity` |
| F3 | Vérification des comptes entreprise par l'administration | `identity` |
| F4 | Création, modification, publication, clôture et recherche d'offres | `offers` |
| F5 | Dépôt d'une candidature, retrait, historique des états | `applications` |
| F6 | Décisions entreprise, université et étudiant | `applications` |
| F7 | Création automatique du stage à l'acceptation | `applications` → `internships` |
| F8 | Affectation d'un encadrant, démarrage, clôture, annulation | `internships` |
| F9 | Dépôt, téléchargement, validation et rejet des livrables | `internships` |
| F10 | Évaluation finale du stagiaire | `internships` |
| F11 | Notifications in-app, compteur de non-lues, marquage lu | `notifications` |
| F12 | Préférences de livraison par utilisateur | `notifications` |
| F13 | Journalisation des décisions et des transitions | `applications`, `internships` |

### 2.2 Utilisateurs cibles

| Acteur | Rôle technique | Actions principales |
| --- | --- | --- |
| Étudiant | `student` | Chercher une offre, candidater, accepter, déposer des livrables |
| Entreprise | `company` | Publier une offre, examiner, décider, encadrer, évaluer |
| Encadrant | `supervisor` | Suivre le stage, examiner les livrables, noter |
| Administration universitaire | `university_admin` | Vérifier les conventions, suivre les stages, valider |
| Administration du site | `site_admin` | Vérifier les comptes entreprise, administrer les comptes |

### 2.3 Contraintes fonctionnelles

- Une offre publiée ne peut plus être supprimée ; elle peut être clôturée.
- Une candidature suit une machine à états stricte ; une transition interdite
  renvoie `409 Conflict`.
- Le nombre de places d'une offre est réservé à l'acceptation puis consommé à la
  création du stage ; une annulation libère la place.
- Un étudiant ne peut avoir qu'une candidature active par offre.
- L'université ne voit que les données de son établissement (isolation tenant).
- Toute décision est horodatée et attribuée à son auteur.

### 2.4 Contraintes techniques

| Contrainte | Mise en œuvre |
| --- | --- |
| API REST métier | Django REST Framework, OpenAPI 3 par service |
| Authentification dédiée | service `identity`, JWT signés, rôles et permissions |
| UI web | React 18 + Vite, servie par nginx |
| Asynchrone | RabbitMQ, exchange topic, retry TTL, DLQ, idempotence |
| Découverte | Consul, une entrée par réplica, checks TCP |
| Frontal | Traefik, routage par préfixe, balance de charge |
| Multi-serveurs | Docker Swarm, 6 nœuds, placement par label |
| Traçabilité | logs structurés, historique des états, journal de livraison |

---

## 3. Architecture

### 3.1 Vue d'ensemble

![Architecture STAGELINK](architecture.svg)

Le navigateur n'appelle jamais un service directement. Il passe par Traefik,
qui résout la route `/svc/<service>` dans le catalogue Consul, retire le préfixe
et transmet la requête à une instance saine. Le service web React est servi sur
`/`. Un routeur prioritaire intercepte `/svc/<service>/api/internal/*` et
renvoie `404` : les endpoints de service à service ne sont pas publics.

### 3.2 Frontières de services

| Service | Propriétaire | Ne possède pas |
| --- | --- | --- |
| `identity` | comptes, identifiants, rôles, profils, sessions, annuaire | contenu des offres, décisions |
| `offers` | offres, exigences, visibilité, recherche, capacité | profils, candidatures |
| `applications` | candidatures, historique, décisions, pièces jointes | contenu d'offre, suivi de stage |
| `internships` | stages, encadrement, livrables, évaluations | candidatures, offres |
| `notifications` | notifications, tentatives, préférences | entités métier source |

Chaque service possède sa base PostgreSQL. Aucun service ne lit la base d'un
autre : il appelle son API ou stocke une projection minimale dont il est
propriétaire.

### 3.3 Flux principaux

1. **Connexion** : le client appelle `/svc/identity/api/auth/login/`, reçoit un
   access token court et un refresh token. Les autres services vérifient la
   signature localement avec `JWT_SIGNING_KEY`.
2. **Candidature** : l'étudiant crée une candidature ; `applications` vérifie la
   disponibilité de l'offre auprès d'`offers` via
   `/api/internal/offers/<id>/`, puis enregistre la candidature.
3. **Acceptation** : la décision déclenche, dans la même transaction, la
   réservation de place puis l'appel à `internships`. Après commit, un événement
   `application.confirmed` est publié sur RabbitMQ.
4. **Notification** : le worker consomme l'événement, résout le destinataire
   auprès d'`identity` si nécessaire, et écrit une notification idempotente.
5. **Suivi** : les transitions de stage publient `internship.*` ; les livrables
   et l'évaluation sont stockés par `internships` et notifiés de la même façon.

---

## 4. Choix technologiques

| Choix | Alternative écartée | Justification |
| --- | --- | --- |
| Django + DRF | FastAPI, Spring Boot | ORM, migrations, admin et permissions matures ; courbe d'apprentissage maîtrisée par l'équipe |
| PostgreSQL par service | base unique partagée | isolation réelle des données, migrations indépendantes, pas de couplage par schéma |
| Contrats OpenAPI d'abord | code d'abord | le contrat est la référence ; validation automatique en CI |
| RabbitMQ | Kafka, Redis Streams | routage par topic, DLX et TTL natifs, exploitation simple, UI de gestion |
| Consul | Eureka, etcd | catalogue HTTP/DNS, checks de santé, UI, intégration Traefik |
| Traefik | nginx + generation de config | découverte dynamique du catalogue, aucun rechargement manuel |
| Docker Swarm | Kubernetes | complexité proportionnée au besoin ; placement par label et overlay natifs |
| Vagrant + VirtualBox | cloud | reproductible hors ligne, coût nul, six machines réelles |

Les décisions détaillées sont consignées dans [`docs/decisions.md`](../decisions.md),
en particulier ADR-020 (RabbitMQ), ADR-021 (Consul + Traefik) et ADR-022
(Swarm).

---

## 5. Communication asynchrone

### 5.1 Topologie

```text
applications ─┐
              ├─► exchange topic « stagelink.events »
internships ──┘        │ routing key = <domaine>.<événement>
                       ├─ application.* ─┐
                       └─ internship.*  ─┴─► queue « notifications.events »
                                                  │
                                                  ▼
                                        notifications-worker
                                                  │
                              échec transitoire ──► retry TTL 10 s ──► retour exchange
                              message poison    ──► DLQ
```

| Élément | Valeur |
| --- | --- |
| Exchange | `stagelink.events`, type `topic`, durable |
| Queue principale | `notifications.events`, durable, `prefetch=10` |
| Retry | `notifications.events.retry.<type>`, TTL `EVENT_RETRY_TTL_MS` (10 s) |
| DLQ | `notifications.events.dlq` |
| Tentatives | `EVENT_MAX_RETRIES=3` |
| Contrat | AsyncAPI 2.6, [`contracts/events.yaml`](../../contracts/events.yaml) |

### 5.2 Enveloppe

```json
{
  "event_id": "0f6e2f7e-2f52-4f4e-9c95-3f8c0c3d6f7a",
  "event_type": "application.confirmed",
  "version": 1,
  "occurred_at": "2026-12-07T10:00:00+00:00",
  "producer": "applications",
  "payload": {
    "recipient_user_id": "…",
    "type": "application_confirmed",
    "title": "Candidature confirmée",
    "message": "Votre candidature a été confirmée.",
    "related_object_type": "application",
    "related_object_id": "…",
    "deduplication_key": "application:…:confirmed:recipient:…"
  }
}
```

### 5.3 Garanties

- **Au moins une fois** : l'acquittement intervient après l'écriture en base ;
  un crash avant l'ack provoque une redélivrance.
- **Idempotence** : `Notification.deduplication_key` est unique et le worker
  utilise `get_or_create` ; une redélivrance renvoie la ligne existante.
- **Ordre non garanti** : les événements sont indépendants.
- **Messages poison** (JSON invalide, version inconnue, payload invalide) :
  rejet immédiat vers la DLQ, sans réessai.
- **Panne transitoire** (base indisponible, verrou) : republication dans la file
  de retry, puis retour à l'exchange, jusqu'à trois fois.

### 5.4 Producteur non bloquant

```python
# services/applications/applications/notifications_client.py (extrait)
if settings.NOTIFICATIONS_TRANSPORT == "amqp":
    publish_event(event_type, payload)   # confirmations, 2 tentatives, log si échec
else:
    _post_internal(payload)              # repli HTTP pour les tests et le dev isolé
```

La publication a lieu **après** le commit de la transaction métier. Un broker
indisponible ne peut donc ni annuler ni bloquer une décision métier : l'échec
est journalisé et la transaction reste valide. Le repli HTTP
(`NOTIFICATIONS_TRANSPORT=http`) conserve le comportement synchrone d'origine
pour les exécutions sans broker.

### 5.5 Exploitation

```bash
# UI de gestion
http://localhost:15672        # stagelink / stagelink

# suivi du worker
docker compose logs -f notifications-worker

# drainage borné (tests d'intégration)
docker compose exec notifications-worker \
  python manage.py consume_events --max-messages 10
```

---

## 6. Découverte de services et routage

### 6.1 Consul

`infra/docker/consul/registrar.py` interroge l'API Docker en lecture seule,
énumère les conteneurs de chaque service et enregistre **chaque réplica** avec :

- son identifiant stable (`<service>-<id_conteneur>`) ;
- son adresse IP de conteneur et son port `8000` ;
- un check de santé **TCP** (un check HTTP échouerait : Django rejette l'en-tête
  `Host` correspondant à une IP brute) ;
- les tags Traefik : routeur `/svc/<service>`, service de load balancing, réseau.

Le registrar supprime les entrées obsolètes et les anciennes entrées nommées
afin que le catalogue ne contienne que des instances réelles. En Swarm, où le
socket Docker n'est pas monté, il se replie sur l'enregistrement DNS du service.

### 6.2 Traefik

- entrypoint public `:80` ; tableau de bord `:8081` ;
- routeur `/svc/<service>` → service Consul, préfixe retiré ;
- routeur `/` → conteneur `web` ;
- routeur prioritaire `internal-guard` pour `/api/internal/` → `404` ;
- journal d'accès JSON.

### 6.3 Preuve d'équilibrage

Deux réplicas `offers` sont démarrés sans port hôte fixe
(`infra/docker/docker-compose.lb.yml`). Chaque service expose son hostname dans
l'en-tête `X-Service-Instance`, ce qui rend la répartition observable :

```text
Requests distributed across 2 replicas:
  490dd3963952  ->  10 request(s)
  a1794e22d9a5  ->  10 request(s)

Proof from Consul:
  172.18.0.7:8000   (offers-490dd3963952)
  172.18.0.21:8000  (offers-a1794e22d9a5)
```

La sortie complète est conservée dans [`docs/lb-proof.txt`](../lb-proof.txt) et
reproductible avec `pwsh -File scripts/lb-demo.ps1`.

---

## 7. Sécurité

| Mécanisme | Détail |
| --- | --- |
| Mots de passe | hachage Django (PBKDF2), jamais journalisés |
| Jetons | JWT signés HS256, expiration courte, refresh révocable |
| Rôles | `student`, `company`, `supervisor`, `university_admin`, `site_admin` |
| Permissions | vérification par objet et par tenant dans chaque vue |
| Appels internes | en-tête `X-Service-Token`, secret partagé, hors du périmètre public |
| Périmètre réseau | seul Traefik est publié ; bases, broker, worker restent internes |
| Limitation de débit | throttling sur login et inscription |
| En-têtes | CORS restreint, CSRF, `SECURE_PROXY_SSL_HEADER` derrière TLS |
| Secrets | variables d'environnement, `.env` ignoré par Git ; secrets Swarm en production |
| Téléversements | taille maximale, type contrôlé, stockage hors Racine web, téléchargement autorisé |

Le guard interne mérite d'être souligné : même si un attaquant connaît le chemin
`/svc/applications/api/internal/...`, Traefik répond `404` avant tout routage
vers le service. Les appels légitimes passent par le réseau interne
(`http://applications:8000`).

---

## 8. Déploiement multi-serveurs

![Topologie Swarm](multi-server.svg)

### 8.1 Topologie

| Nœud | IP | Héberge |
| --- | --- | --- |
| manager | `192.168.56.10` | Traefik, Consul, RabbitMQ, registre, web, guard, bases |
| worker1 | `192.168.56.11` | `identity` |
| worker2 | `192.168.56.12` | `offers` |
| worker3 | `192.168.56.13` | `applications` |
| worker4 | `192.168.56.14` | `internships` |
| worker5 | `192.168.56.15` | `notifications` + worker |

Chaque service porte une contrainte de placement :

```yaml
deploy:
  placement:
    constraints: [node.labels.stagelink.role == identity]
```

Le label est posé par le script de laboratoire. Si le worker dédié tombe, Swarm
signale `no suitable node` au lieu de déplacer silencieusement la tâche : la
contrainte est réelle et vérifiable.

### 8.2 Reproductibilité

```bash
cd infra/vagrant
./lab.ps1        # Windows
./lab.sh         # Linux / macOS
```

Le script crée les six VM Ubuntu 22.04, installe Docker, initialise le swarm,
joint et étiquette les workers, puis exécute `infra/swarm/deploy.sh` sur le
manager : registre local, construction des six images, publication, déploiement
et affichage des preuves.

### 8.3 Preuves attendues

```text
$ docker node ls
ID       HOSTNAME   STATUS   AVAILABILITY   MANAGER STATUS
...      manager    Ready    Active         Leader
...      worker1    Ready    Active
...      worker2    Ready    Active
...      worker3    Ready    Active
...      worker4    Ready    Active
...      worker5    Ready    Active

$ docker stack ps stagelink --format 'table {{.Name}}\t{{.Node}}\t{{.CurrentState}}'
stagelink_identity.1              worker1   Running
stagelink_offers.1                worker2   Running
stagelink_applications.1          worker3   Running
stagelink_internships.1           worker4   Running
stagelink_notifications.1         worker5   Running
stagelink_notifications-worker.1  worker5   Running
```

### 8.4 Isolation de panne

```bash
vagrant halt worker2
vagrant ssh manager -c "docker service ps stagelink_offers"
# tâche Pending, erreur : no suitable node (scheduling constraints not satisfied)
```

Cette expérience prouve que le placement n'est pas fortuit et que la panne d'un
serveur reste localisée.

---

## 9. Validation et tests

### 9.1 Tests unitaires

Chaque service dispose de sa suite Django. Les fonctionnalités ajoutées sont
couvertes :

| Suite | Contenu | Résultat |
| --- | --- | --- |
| `applications` | bus d'événements, transitions, décisions | 122 tests OK |
| `internships` | notifications, flux de stage, livrables | 204 tests OK |
| `notifications` | consommateur, retry, DLQ, idempotence | 87 tests OK |
| `identity` | authentification, rôles, annuaire | suite verte |
| `offers` | cycle de vie, recherche, capacité | suite verte |
| `frontend` | lint, build, smoke Playwright | CI verte |

### 9.2 Tests d'intégration

| Fichier | Ce qui est vérifié |
| --- | --- |
| `tests/integration/test_gateway.py` | santé via Traefik, catalogue Consul, guard interne, login via la passerelle |
| `tests/integration/test_async_notifications.py` | publication RabbitMQ → worker → notification stockée, idempotence |
| `tests/integration/test_notifications.py` | parcours de notification avec attente asynchrone bornée |

### 9.3 Preuves manuelles

| Preuve | Commande | Résultat |
| --- | --- | --- |
| Santé via la passerelle | `curl http://localhost/svc/identity/health/` | `200`, en-tête `X-Service-Instance` |
| Découverte | `curl http://localhost:8500/v1/catalog/services` | cinq services + `web` |
| Checks | `curl http://localhost:8500/v1/health/service/offers` | `passing` |
| Guard | `curl -i http://localhost/svc/offers/api/internal/offers/x/` | `404` |
| Équilibrage | `scripts/lb-demo.ps1` | 10/10 sur deux réplicas |
| Asynchrone | `docker compose logs notifications-worker` | message consommé, ligne créée |

### 9.4 Intégration continue

`.github/workflows/tests.yml` exécute à chaque push :

1. les tests unitaires des cinq services ;
2. la validation des contrats OpenAPI et AsyncAPI ;
3. les tests d'intégration sur une pile Compose complète ;
4. le lint, le build et le smoke test navigateur du frontend.

---

## 10. Exploitation

- **Santé** : `GET /health/` sur chaque service, check Docker et check Consul.
- **Migrations** : exécutées au démarrage du conteneur, idempotentes.
- **Tâches planifiées** : fermeture des offres expirées, rappels de candidature,
  réconciliation des stages — sidecars toutes les cinq minutes en Compose.
- **Sauvegardes** : `pg_dump` par base + volume des livrables.
- **Journaux** : stdout structuré, journal d'accès Traefik en JSON.
- **Rollback** : redéploiement d'un tag d'image précédent.
- **Production** : TLS sur Traefik, ACL Consul, secrets Swarm, registre
  authentifié, réplication PostgreSQL.

---

## 11. Limites et perspectives

| Limite | Perspective |
| --- | --- |
| Les messages ne sont pas ordonnés | ajouter une clé de partition si un ordre devient nécessaire |
| Perte possible si le broker est indisponible au moment du commit | boîte d'envoi transactionnelle (*outbox*) et job de réconciliation |
| Consul en mode `-dev` dans le laboratoire | quorum de trois serveurs avec ACL en production |
| Swarm sans TLS sur le registre local | registre TLS authentifié ou registry managé |
| Pas de traçage distribué | ajouter OpenTelemetry et un identifiant de corrélation |
| Métriques limitées | Prometheus + Grafana sur les services et le broker |

---

## 12. Conclusion

STAGELINK couvre l'ensemble des contraintes du projet WAMS 2026 : API REST
métier, service d'authentification dédié, interface web, communication
asynchrone RabbitMQ, découverte Consul, frontal Traefik et déploiement
multi-serveurs. L'architecture sépare clairement les domaines, les données et
les responsabilités ; les mécanismes asynchrones sont durables, idempotents et
observables ; le déploiement est reproductible sur six machines et les preuves
d'exécution sont fournies avec le dépôt.

La matrice de conformité ([`docs/compliance.md`](../compliance.md)) relie chaque
exigence à son implémentation et à sa preuve. Le script de démonstration
([`docs/demo-script.md`](../demo-script.md)) permet de rejouer le parcours
complet devant le jury.

---

## Annexe A — Inventaire des API

| Service | Principaux endpoints publics |
| --- | --- |
| `identity` | `/api/auth/{register,login,refresh,logout}/`, `/api/users/me/`, `/api/users/lookup/`, `/api/admin/companies/{id}/{verify,reject}/` |
| `offers` | `/api/offers/`, `/api/offers/{id}/`, `/api/offers/{id}/{publish,close}/` |
| `applications` | `/api/applications/`, `/api/applications/{id}/{history,company-decision,university-decision,student-decision,withdraw}/` |
| `internships` | `/api/internships/`, `/api/internships/{id}/{assign-supervisor,start,complete,history,cancellation-requests,submissions,evaluation}/` |
| `notifications` | `/api/notifications/`, `/api/notifications/{id}/read/`, `/api/notifications/read-all/`, `/api/notifications/unread-count/` |

Endpoints internes (réseau uniquement) : `/api/internal/users/`,
`/api/internal/offers/{id}/`, `/api/internal/offers/{id}/capacity/`,
`/api/internal/applications/{id}/release-place/`,
`/api/internal/internships/`, `/api/internal/notifications/`.

## Annexe B — Variables d'environnement principales

| Variable | Rôle | Défaut |
| --- | --- | --- |
| `JWT_SIGNING_KEY` | signature et vérification des jetons | secret de développement |
| `INTERNAL_SERVICE_TOKEN` | appels de service à service | secret de développement |
| `NOTIFICATIONS_TRANSPORT` | `amqp` (défaut Compose) ou `http` | `http` dans le code |
| `RABBITMQ_URL` | connexion AMQP | `amqp://stagelink:stagelink@rabbitmq:5672/%2f` |
| `EVENT_EXCHANGE` | exchange topic | `stagelink.events` |
| `EVENT_QUEUE` | queue du worker | `notifications.events` |
| `EVENT_MAX_RETRIES` | tentatives avant DLQ | `3` |
| `CONSUL_HTTP_ADDR` | adresse du registre | `http://localhost:8500` |
| `GATEWAY_BASE_URL` | URL publique pour les tests | `http://localhost` |

## Annexe C — Commandes utiles

```bash
# Pile complète
docker compose --env-file .env -f infra/docker/docker-compose.yml up -d --build

# Données de démonstration
docker compose exec identity python manage.py seed_demo

# Tests d'un service
cd services/notifications && python manage.py test

# Tests d'intégration
python -m unittest discover -s tests/integration -v

# Preuve d'équilibrage
pwsh -File scripts/lb-demo.ps1

# Laboratoire multi-serveurs
cd infra/vagrant && ./lab.ps1

# Rapport PDF
pwsh -File docs/report/build-pdf.ps1
```
