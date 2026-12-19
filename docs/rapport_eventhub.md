# EventHub

## Rapport d’architecture, d’implémentation et de validation

**Auteur :** à compléter  
**Établissement :** à compléter  
**Version :** rapport technique basé sur l’état du code et les vérifications disponibles

> **Périmètre et honnêteté des résultats.** EventHub est actuellement une application exécutable localement avec Docker Compose. Les composants de paiement, d’identité, de stockage et de messagerie présentés ici sont simulés ou auto-hébergés pour le développement local. Ce rapport distingue les fonctions présentes dans le code des résultats effectivement testés. Il ne certifie pas une mise en production ni l’atteinte durable des SLO.

## Résumé exécutif

EventHub permet de publier et rechercher des événements, réserver des places, simuler un paiement, émettre des billets électroniques et suivre les ventes. Le système est organisé autour d’un API Gateway, de cinq services métier possédant chacun leur base PostgreSQL, de RabbitMQ, de deux consommateurs événementiels de génération de billets et de notifications, et de services locaux d’identité, de stockage objet et de réception d’e-mails.

Les éléments les plus solides sont la réservation de stock sous verrou transactionnel, l’idempotence des commandes, l’Outbox transactionnelle, la persistance événementielle des commandes et billets, et la reconstruction du modèle de lecture analytique. Le test d’intégration exécuté a notamment obtenu une seule réservation gagnante sur une capacité de un, puis a vérifié la répétition idempotente et le replay CQRS.

Les preuves ne permettent toutefois pas de conclure que toutes les exigences obligatoires sont satisfaites. Une trace Jaeger unique traversant le Gateway, les services, RabbitMQ et une fonction n’a pas été observée. Le p95 paiement n’est pas mesurable avec l’échantillon disponible et l’API de dashboard le transforme en zéro. La sécurité d’accès aux événements, la gestion d’un échec après paiement, la déduplication persistante des fonctions, le rappel planifié, l’annulation globale d’un événement et plusieurs fonctions de modération doivent être renforcés avant toute exposition réelle.

## 1. Contexte, acteurs et périmètre

### 1.1 Problème métier

Une plateforme événementielle doit coordonner des ressources limitées et des acteurs indépendants : les organisateurs publient des événements et leurs capacités, les participants réservent et paient, puis les équipes d’accueil valident les billets. Les périodes d’ouverture des ventes créent des accès concurrents au même stock. Les paiements, l’envoi de courriels et la production de fichiers dépendent de systèmes qui peuvent être lents ou indisponibles.

EventHub traite ces responsabilités par capacités métier séparées et accepte une cohérence éventuelle pour les vues dérivées et les notifications. En revanche, la réservation d’une place et les transitions d’une commande doivent être protégées contre les répétitions et les accès concurrents.

### 1.2 Acteurs

| Acteur | Responsabilités principales |
|---|---|
| Participant | Parcourir les événements, créer et annuler ses commandes, consulter ses billets. |
| Organisateur | Créer et gérer des événements, consulter les ventes et effectuer le contrôle d’entrée. |
| Administrateur | Consulter la santé des services et demander la reconstruction des projections. |
| Services externes | Fournir l’identité, le stockage objet, le paiement et le transport des courriels. Dans la configuration locale, ces capacités sont fournies par des composants simulés ou auto-hébergés. |

### 1.3 Hypothèses et limites de périmètre

- Les montants sont exprimés en MAD.
- Le paiement est un scénario simulé, avec succès, refus, timeout ou indisponibilité. Aucun prestataire financier réel n’est intégré.
- Docker Compose fournit un environnement local reproductible ; le dépôt ne provisionne pas de ressources cloud gérées.
- Les données personnelles apparaissent dans les événements nécessaires aux confirmations et aux billets. Une politique de conservation et de minimisation doit être définie avant un usage réel.
- Les images d’événements et les billets sont stockés sur un service compatible S3 local.

## 2. Exigences et critères mesurables

Les objectifs ci-dessous reprennent les cibles de conception configurées dans l’application. Une cible configurée n’est pas, à elle seule, une preuve de conformité.

| Qualité | Cible proposée | Vérification prévue | État observé |
|---|---|---|---|
| Cohérence du stock | Aucun dépassement de capacité, même avec deux réservations concurrentes pour la dernière place. | Test d’intégration concurrent, puis lecture du stock. | Vérifié dans le test exécuté : une réponse `201`, une réponse `409`, stock cohérent. |
| Succès réservation | Au moins 99,5 % de requêtes non-5xx sur une fenêtre glissante de 15 minutes. | Métrique Prometheus `http_requests_total`. | Une observation locale a affiché 100 %, mais l’échantillon est trop petit pour conclure à un SLO durable. |
| Latence réservation | p95 inférieur à 500 ms. | Histogramme HTTP Prometheus sur 15 minutes. | Une mesure ponctuelle a affiché 97,5 ms ; ce résultat n’est pas une campagne de charge. |
| Latence paiement | p95 inférieur à 2 500 ms. | Histogramme HTTP Prometheus sur 15 minutes. | Non démontré : la requête Prometheus a retourné `NaN` faute d’échantillon exploitable. Le dashboard peut afficher 0 ms par défaut ; ce zéro ne prouve pas le respect de la cible. |
| Résilience | Détecter un service lent ou indisponible et limiter les effets sur la réservation. | Scénarios timeout, refus, panne du paiement, retry et circuit breaker. | Les modes de simulation et les mécanismes sont dans le code ; une campagne reproductible avec résultats et traces n’est pas conservée dans le dépôt. |
| Sécurité | Les acteurs ne peuvent agir que dans leur périmètre ; aucun secret de développement ne sert en production. | Tests d’accès négatifs, validation des claims, revue des secrets et autorisations. | Partiel : plusieurs écarts critiques sont détaillés à la section 8. |
| Observabilité | Une réservation doit être corrélable du Gateway jusqu’aux consommateurs de messages et aux fonctions. | Une trace Jaeger unique portant des spans de plusieurs services. | Non démontré lors de la vérification ; les spans de fonctions observés étaient des contrôles de santé et de métriques. |
| Portabilité | Même code démarré par configuration et dépendances déclarées. | `docker compose up --build` sur un poste propre. | Le README décrit cette commande ; la portabilité vers une plateforme cloud n’a pas été testée. |

## 3. Architecture proposée et observée

### 3.1 Vue des composants

```text
                         +--------------------+
 Participant / Organisateur -> SPA React       |
                         +---------+----------+
                                   | REST + JWT
                                   v
                         +---------+----------+
                         | API Gateway FastAPI|
                         +---+------+------+--+
                             |      |      |
                    REST     |      |      | REST
                             v      v      v
                       Catalogue  Booking  Paiement
                          |         |         |
                          |         |         |
                         DB        DB        DB
                                    |
                              Order Event Store
                                    |
                                    | Outbox -> RabbitMQ (topic)
                                    v
              +-------------------+---------------------+
              |                   |                     |
              v                   v                     v
          Ticketing          Analytics          Fonctions événementielles
          + ticket DB        + analytics DB      QR/PDF et notifications
              |                   |                     |
              +------ MinIO ------+----------------- Mailpit

  Identité : Keycloak       Traces : OpenTelemetry -> Jaeger
  Métriques : Prometheus    Tableaux : Grafana
  Chaque service métier possède sa propre base PostgreSQL.
```

Le schéma représente les frontières logiques constatées dans `docker-compose.yml`. Les composants de stockage et d’identité sont des conteneurs locaux, pas des offres cloud opérées par un fournisseur externe.

### 3.2 Services et justification des frontières

| Composant | Responsabilité | Données possédées |
|---|---|---|
| API Gateway | Point d’entrée HTTP, validation JWT, contrôle de rôles, limitation de débit et routage vers les services. | Aucune donnée métier. |
| Catalogue | CRUD et recherche d’événements, images, capacité et mouvements de réservation. | Événements et mouvements de stock. |
| Booking | Commandes, états du cycle de vie, réservation temporaire, expiration, annulation et orchestration du paiement. | Journal d’événements des commandes, index de lecture, Outbox et clés d’idempotence. |
| Paiement | Enregistrer les paiements et remboursements et émettre leurs événements. | État et événements de paiement. Le fournisseur est simulé. |
| Billetterie | Émettre les billets, stocker leur historique et valider un seul check-in. | Journal d’événements et index des billets. |
| Analytics | Consommer les événements et servir le tableau de bord organisateur. | Journal reçu et projections CQRS reconstructibles. |
| Générateur QR/PDF | Réagir à `ticket.issued`, produire les fichiers et les envoyer vers le stockage objet. | Aucun stockage métier propre ; déduplication actuellement en mémoire. |
| Dispatcher de notifications | Réagir aux événements et envoyer des courriels HTML bilingues. | Aucun stockage métier propre ; déduplication actuellement en mémoire. |

Ces frontières séparent les cycles de changement : catalogue et stock, cycle de commande, paiement, contrôle d’accès et lecture analytique. Le paiement peut ainsi être remplacé derrière son port/adaptateur, et les projections peuvent être reconstruites sans ralentir les commandes.

### 3.3 Communication

- **REST synchrone** : SPA vers Gateway pour les opérations utilisateur ; Booking vers Catalogue pour obtenir un événement, réserver ou libérer des places ; Booking vers Paiement pour demander une charge ou un remboursement. Le retour synchrone est nécessaire pour confirmer rapidement au participant le résultat d’une commande.
- **Événements RabbitMQ** : diffusion des changements durables vers Ticketing, Analytics et les fonctions. Ces interactions n’imposent pas que la génération PDF ou les courriels terminent pendant la requête du participant.
- **Transactional Outbox** : l’événement métier et sa ligne Outbox sont enregistrés dans la même transaction PostgreSQL ; un relais publie ensuite vers RabbitMQ.
- **File d’échec** : les queues ont des DLQ ; les consommateurs tentent jusqu’à trois reprises avant le rejet définitif. Les consommateurs doivent rester idempotents, car la livraison peut être répétée.

## 4. API et contrat événementiel

### 4.1 API HTTP principale

Le Gateway expose `/docs`, mais sa route proxy générique est explicitement exclue du schéma OpenAPI. Le tableau suivant est donc une référence synthétique à confronter aux versions réelles des contrats.

| Méthode et route | Usage | Accès prévu |
|---|---|---|
| `GET /api/v1/events` | Recherche par texte, ville, catégorie, dates, prix, disponibilité et pagination. | Public. |
| `GET /api/v1/events/{event_id}` | Consulter un événement. | Public. |
| `POST /api/v1/events`, `PUT /api/v1/events/{event_id}`, `DELETE /api/v1/events/{event_id}` | Créer, modifier ou supprimer un événement. | Organisateur ou administrateur ; voir la remarque d’autorisation ci-dessous. |
| `POST /api/v1/events/{event_id}/image` | Envoyer une image d’événement. | Organisateur ou administrateur ; voir la remarque d’autorisation ci-dessous. |
| `POST /api/v1/orders` | Créer une commande avec `event_id`, `quantity` et `locale`. | Utilisateur authentifié. |
| `GET /api/v1/orders`, `GET /api/v1/orders/{order_id}` | Lister ou consulter des commandes. | Utilisateur authentifié, avec contrôle partiel de propriété côté Booking. |
| `POST /api/v1/orders/{order_id}/pay` | Demander le paiement ; `simulation_mode` accepte `success`, `declined`, `timeout` ou `outage`. | Utilisateur authentifié. |
| `POST /api/v1/orders/{order_id}/cancel` | Annuler une commande selon le barème de remboursement. | Propriétaire de la commande ou administrateur. |
| `GET /api/v1/tickets` | Lister ses billets ou filtrer selon les droits organisateur/administrateur. | Utilisateur authentifié. |
| `POST /api/v1/tickets/check-in` | Valider un code de billet. | Organisateur ou administrateur. |
| `GET /api/v1/tickets/{ticket_id}/qr` et `/pdf` | Télécharger les fichiers du billet. | Propriétaire du billet, organisateur ou administrateur. |
| `GET /api/v1/analytics/dashboard` | Consulter les projections de ventes et les métriques. | Organisateur ou administrateur ; l’isolation par organisateur n’est pas complète. |
| `POST /api/v1/analytics/admin/replay` | Reconstruire les projections depuis le journal analytique. | Administrateur. |

Les requêtes de création de commande et de paiement devraient fournir l’en-tête `Idempotency-Key`. Le code de paiement génère actuellement une clé automatique si le client ne la fournit pas ; pour une intégration fiable, les clients doivent en fournir une stable lors des nouvelles tentatives.

**Remarque d’autorisation :** le Gateway exige un rôle organisateur/administrateur pour modifier les événements, mais l’adaptateur Catalogue ne vérifie pas que l’organisateur est propriétaire de l’événement. Un organisateur pourrait donc modifier ou supprimer un événement qui ne lui appartient pas. Le tableau Analytics agrège également les données sans filtrage solide par propriétaire.

### 4.2 Enveloppe d’événement

Les événements transportent un identifiant unique, le type et la version de schéma, l’agrégat, l’horodatage, le contexte de corrélation, le contexte W3C de trace et les données métier. Les événements importants comprennent :

| Routage | Type métier courant | Consommateurs/effet |
|---|---|---|
| `event.created`, `event.updated` | `EventCreated`, `EventUpdated` | Projections analytiques. |
| `event.stock_reserved`, `event.stock_released` | `StockReserved`, `StockReleased` | Projections analytiques et audit du stock. |
| `order.created` | `OrderCreated` | Projections analytiques. |
| `order.confirmed` | `OrderConfirmed` | Billetterie, Analytics, courriel et émission de billets. |
| `order.payment_failed` | `OrderPaymentFailed` | Analytics et notification d’échec. |
| `order.cancelled`, `order.expired` | `OrderCancelled`, `BookingExpired` | Billetterie, Analytics, notification et libération du stock selon le cas. |
| `payment.succeeded`, `payment.failed`, `payment.refunded` | `PaymentSucceeded`, `PaymentFailed`, `PaymentRefunded` | Analytics et suivi de paiement. |
| `ticket.issued` | `TicketIssued` | Fonction QR/PDF, notification et Analytics. |
| `ticket.assets_ready` | `TicketAssetsReady` | Mise à jour du billet dans la billetterie. |
| `ticket.cancelled`, `ticket.checked_in` | `TicketCancelled`, `TicketCheckedIn` | Analytics et historique de contrôle d’entrée. |

Les événements d’ordres et de billets portent un numéro de version de schéma et disposent de fonctions d’upcasting pour faire évoluer certains champs. Une politique de compatibilité et des tests de migration d’événements historiques restent à formaliser.

## 5. Données, cohérence, Saga, Event Sourcing et CQRS

### 5.1 Réservation atomique du stock

Le Catalogue verrouille la ligne de l’événement avec `SELECT ... FOR UPDATE`, vérifie l’état publié et le stock disponible, décrémente le stock et enregistre le mouvement dans une même transaction. Une référence de réservation empêche une seconde application du même mouvement. Le test de concurrence utilise une capacité égale à une place et observe exactement une création réussie et un conflit.

Cette garantie s’applique au chemin transactionnel de réservation. Elle ne constitue pas une transaction distribuée avec le paiement : la cohérence globale repose sur une Saga et des compensations.

### 5.2 Event Sourcing des commandes et billets

Les tables `order_events` et l’historique événementiel des billets sont append-only. Les événements sont ordonnés par agrégat ; la contrainte unique `(order_id, version)` et le contrôle de version attendue empêchent de valider deux transitions concurrentes à la même version. Les agrégats reconstruisent leur état en rejouant les événements et appliquent un upcaster en fonction de `schema_version`.

Les tables d’index de commande et de billet sont des vues de lecture pratiques ; elles ne remplacent pas le journal. Le catalogue et le paiement restent principalement orientés état, car leur journal d’événements sert surtout à publier les faits utiles plutôt qu’à reconstruire tout leur état métier.

### 5.3 Saga de réservation et paiement

La Saga est principalement orchestrée par `BookingUseCases` avec une étape synchrone et des réactions événementielles :

```text
Participant -> Gateway -> Booking
                         | 1. lire l’événement
                         | 2. réserver les places (REST)
                         | 3. écrire OrderCreated + Outbox
                         v
                    Paiement (REST)
                         |
              +----------+-----------+
              | succès               | échec / timeout
              v                      v
     OrderConfirmed + Outbox   libération du stock
              |                OrderPaymentFailed + Outbox
              v                      |
          RabbitMQ <-----------------+
       /       |         \
 Ticketing  Analytics  fonctions événementielles
     |                     |
  TicketIssued         QR/PDF + email
```

Pour un paiement refusé ou en panne, Booking tente de libérer les places, écrit l’échec dans son Event Store et publie un événement de compensation. Les commandes non payées expirent après dix minutes ; un worker de Booking recherche les commandes en attente et émet `BookingExpired`. Les annulations de commande appliquent un barème 100 %, 50 % ou 0 % selon le délai avant l’événement.

### 5.4 CQRS et replay

Analytics consomme le flux, déduplique les événements par identifiant, conserve un journal reçu, puis reconstruit un modèle de lecture déterministe à partir de ce journal. Le dashboard expose les ventes, capacités, remboursements, entrées et montants par événement et organisateur. Le replay complet remplace les projections calculées et conserve des métadonnées sur le nombre d’événements traités et l’heure de reconstruction.

Le test live vérifié compare le nombre d’événements rejoués à celui exposé après reconstruction. Ce test démontre le replay de la projection analytique ; il ne remplace pas un test dédié à chaque agrégat Event Sourced.

### 5.5 Limites de cohérence à corriger

1. Après une charge de paiement réussie, l’écriture `OrderConfirmed` intervient ensuite. Si la base Booking devient indisponible à ce moment, le paiement peut être accepté sans confirmation de commande ni billet. Le code n’effectue pas ici de compensation automatique ni de rapprochement durable.
2. Si le service Catalogue est indisponible pendant une compensation, `_safe_release` consigne l’erreur mais ne garantit pas la libération immédiate du stock. Une compensation réessayable et observable est nécessaire.
3. La fonction de billetterie marque un événement comme traité avant d’avoir terminé l’émission des billets. Une panne entre ces opérations peut empêcher une nouvelle livraison de réparer automatiquement l’émission.
4. Les consommateurs QR et courriel dédupliquent avec des ensembles en mémoire. Après redémarrage ou avec plusieurs instances, la déduplication n’est ni durable ni partagée.
5. L’annulation globale d’un événement et le remboursement de toutes ses commandes ne sont pas un workflow complet dans la version examinée.

## 6. Architecture hexagonale et principes de conception

Les services métier suivent une séparation `domain`, `application` et `infrastructure`. Le domaine contient les modèles, transitions et ports ; les cas d’utilisation orchestrent les règles ; les adaptateurs implémentent PostgreSQL, HTTP, RabbitMQ et MinIO. Les règles de domaine peuvent ainsi être testées sans démarrer le réseau ou la base.

| Motif ou principe | Usage et valeur apportée |
|---|---|
| Ports et adaptateurs (hexagonal) | Rend remplaçables les adaptateurs de paiement, stockage et persistance, sans faire dépendre les règles du framework HTTP. |
| Repository | Isole les cas d’utilisation des requêtes SQL et centralise la persistance des événements et des entités. |
| Aggregate / State | Les commandes et billets expriment des transitions métier explicites et sont reconstruits à partir de leur historique. |
| Saga orchestrée | Coordonne réservation, paiement et compensations entre plusieurs bases sans transaction distribuée. |
| Transactional Outbox | Évite de valider un changement métier sans conserver l’événement à publier dans la même base. |
| Consommateur idempotent | Réduit les effets des livraisons répétées ; la persistance de cette garantie doit être uniformisée. |
| Adapter | Fournit des ports interchangeables vers les services HTTP, S3/MinIO, RabbitMQ et SMTP. |
| Circuit breaker et retry | Protègent les appels sortants du service Booking face aux pannes du Catalogue et du Paiement. |
| CQRS | Sépare la lecture analytique optimisée des journaux de commandes et de billets. |
| Politique de remboursement | Une fonction métier pure calcule le taux de remboursement selon le temps restant ; elle peut évoluer vers plusieurs stratégies explicites si les règles se multiplient. |

Ces motifs sont présents parce qu’ils correspondent aux problèmes de cohérence, de remplacement de fournisseurs et de lecture. Il n’est pas nécessaire d’ajouter des couches ou des motifs supplémentaires tant qu’un besoin métier ne les justifie pas.

## 7. Résilience, BaaS et FaaS

### 7.1 Résilience

- Les clients HTTP utilisent des délais d’attente explicites : environ 4 secondes pour Catalogue, 5 secondes pour Paiement et 20 secondes pour le proxy Gateway.
- Les appels à Catalogue et au remboursement peuvent être réessayés avec délai exponentiel.
- Le circuit breaker Catalogue s’ouvre après quatre échecs, avec une fenêtre de récupération de dix secondes ; celui du Paiement s’ouvre après trois échecs, avec une fenêtre de quinze secondes.
- Le relais Outbox republie les lignes en attente ; RabbitMQ utilise des messages persistants, un préfetch et des DLQ.
- Les scénarios de paiement simulés permettent de déclencher refus, timeout et panne. Ils facilitent une démonstration contrôlée, mais ne prouvent pas la résilience face aux comportements d’un vrai prestataire.
- Les workers de réservation expirée, les limites de débit et certains états des circuit breakers sont locaux au processus. Une montée en nombre d’instances nécessite une coordination distribuée.

### 7.2 Services de type BaaS

| Capacité | Composant local | Justification | Limite de l’affirmation |
|---|---|---|---|
| Identité et accès | Keycloak | Délègue l’authentification, la gestion des rôles et les jetons JWT au lieu de bâtir un système de mots de passe dans le domaine. | Conteneur auto-hébergé en mode développement, pas un service géré. |
| Stockage objet | MinIO, API compatible S3 | Évite d’enregistrer les fichiers binaires dans PostgreSQL et facilite le remplacement par un service objet géré. | Auto-hébergé localement ; la configuration publique et les identifiants doivent être revus. |
| Réception des e-mails | Mailpit | Permet de tester le flux SMTP sans envoyer de courriels réels. | Puits de courrier local, pas un fournisseur de livraison de production. |

Ces trois composants illustrent des capacités souvent déléguées à un BaaS, mais la configuration actuelle ne démontre pas l’utilisation de trois BaaS managés.

### 7.3 Fonctions événementielles

Deux workers réagissent à RabbitMQ :

1. `ticket-qr-generator` reçoit `ticket.issued`, génère un QR PNG et un PDF puis les dépose dans MinIO.
2. `notification-dispatcher` reçoit les événements de commande et de billet et compose un e-mail HTML français ou anglais.

Le traitement métier d’un message est court et séparé du chemin HTTP principal : c’est la raison de l’isoler comme fonction événementielle. Dans Docker Compose, ces fonctions sont toutefois des conteneurs persistants qui consomment une queue ; elles ne tournent pas dans un runtime FaaS managé et ne sont pas véritablement stateless à cause de leur déduplication en mémoire. Le rapport les qualifie donc de workers « FaaS-like » locaux, sans les présenter comme des fonctions serverless cloud.

## 8. Sécurité et données personnelles

### 8.1 Contrôles présents

- Keycloak délivre des jetons ; le Gateway récupère les clés JWKS et vérifie la signature RS256.
- Le Gateway applique des rôles par catégorie de route et les services vérifient également les rôles transmis par le Gateway.
- Les modèles Pydantic bornent plusieurs valeurs d’entrée, notamment la quantité de billets, les dates, les statuts et les capacités.
- Les commandes vérifient le propriétaire dans plusieurs opérations ; les billets peuvent être consultés par leur propriétaire, l’organisateur ou l’administrateur.
- Les clés d’idempotence et les références de mouvement du stock réduisent les effets des répétitions.

### 8.2 Écarts critiques avant toute mise en production

1. **Validation JWT incomplète :** le vérificateur désactive la validation de l’émetteur (`iss`) et de l’audience (`aud`). Il faut vérifier ces claims selon la configuration exacte du realm et du client.
2. **Propriété des événements :** les routes de mise à jour, suppression et image contrôlent le rôle, mais ne comparent pas l’organisateur authentifié à `organizer_id`.
3. **Isolation Analytics :** le tableau de bord permet une lecture agrégée sans filtrage robuste par organisateur.
4. **Secrets de développement :** des valeurs par défaut faibles ou intégrées au code sont présentes pour l’environnement local, notamment le secret HMAC de billet. Elles doivent être retirées des chemins de production, rendues obligatoires par configuration et renouvelées.
5. **Déduplication en mémoire :** le rate limiter du Gateway et les ensembles de déduplication des fonctions ne sont pas partagés entre instances et disparaissent au redémarrage.
6. **Exposition des identifiants de démonstration :** les comptes et secrets de l’environnement local ne sont pas des identifiants de production et doivent être remplacés avant toute publication.
7. **Données personnelles dans les messages :** les courriels et noms sont copiés dans certains événements. Il faut définir une minimisation, une durée de rétention, des droits d’accès et une procédure de suppression.
8. **Code de billet :** la signature HMAC est tronquée ; la longueur et la rotation de la clé doivent être réévaluées avec un modèle de menace de production.

Les ports exposés de Docker Compose, le mode développement de Keycloak, le stockage local et Mailpit sont adaptés à une démonstration sur poste, pas à une exposition Internet.

## 9. Observabilité et SLO

### 9.1 Éléments disponibles

- OpenTelemetry est configuré pour les applications FastAPI ; les clients HTTP et les enveloppes d’événement injectent un contexte W3C `traceparent`.
- Jaeger reçoit les traces OTLP.
- Prometheus collecte les compteurs, histogrammes et mesures des services, du Gateway, des workers et de RabbitMQ.
- Grafana fournit un tableau RED/SLO.
- Les services exposent `/health/live` et `/health/ready`. Les points de santé « ready » de plusieurs services retournent toutefois un état statique et ne vérifient pas nécessairement leurs dépendances.

### 9.2 Résultats réellement constatés

| Vérification | Résultat |
|---|---|
| Cibles Prometheus | Toutes les cibles observées étaient `up=1` lors de la vérification. |
| Réservations | Une observation locale affichait un taux de succès de 100 % et un p95 de 97,5 ms. L’échantillon n’est pas une preuve d’atteinte durable des SLO. |
| Paiements | La requête p95 sur 15 minutes a renvoyé `NaN` lorsque le nombre d’échantillons était insuffisant. Le code Analytics substitue alors 0 ms et peut marquer l’objectif comme sain ; cette valeur est une absence de données, pas une mesure valide. |
| Propagation W3C | Les deux tests unitaires vérifient que l’en-tête HTTP et l’enveloppe Outbox transmettent `traceparent`. |
| Trace complète | Non démontrée. Les traces récentes consultées pour les workers QR et notifications montraient principalement `/health/live` et `/metrics`, pas le traitement d’une commande unique. |
| Preuves conservées | Les captures Jaeger/Grafana et un export de trace corrélée ne sont pas enregistrés dans le dépôt. |

### 9.3 Mesures nécessaires pour la démonstration

Avant de présenter un SLO comme atteint, lancer un flux de réservations et paiements pendant une fenêtre suffisante, conserver les résultats Prometheus, et faire distinguer explicitement « aucune donnée » de « zéro latence ». Pour la trace, créer une commande avec paiement réussi, attendre les consommateurs RabbitMQ, puis vérifier un même identifiant de trace avec des spans Gateway, Booking, Paiement, publication/consommation RabbitMQ et génération QR ou notification.

## 10. Les douze facteurs

| Facteur | Application dans EventHub | Évaluation |
|---|---|---|
| 1. Codebase | Un arbre de code contient le frontend, Gateway, services et workers. L’existence d’un dépôt distant n’a pas été vérifiée. | Partiel |
| 2. Dépendances | Dépendances Python et JavaScript déclarées ; images de services référencées dans Compose. | Présent, versions d’images à figer davantage |
| 3. Configuration | URL, ports et paramètres sont principalement configurés par environnement. Des secrets de développement ont encore des valeurs par défaut. | Partiel |
| 4. Services attachés | PostgreSQL, RabbitMQ, Keycloak, MinIO, Mailpit et observabilité sont des dépendances remplaçables. | Présent localement |
| 5. Build / release / run | `docker compose up --build` construit et lance l’environnement local. | Présent pour le développement |
| 6. Processus | Les API sont conçues pour être éphémères, mais le rate limiter, le circuit breaker et la déduplication des fonctions gardent de l’état mémoire. | Partiel |
| 7. Port binding | Les applications exposent des ports de service ; le Gateway fournit l’entrée HTTP publique locale. | Présent |
| 8. Concurrence | Les services peuvent être séparés et la réservation verrouille le stock en base. Les effets d’une multiplication d’instances n’ont pas été testés. | Partiel |
| 9. Disposabilité | Health checks, workers et fermeture des connexions sont prévus ; les arrêts pendant un traitement et les messages en cours doivent être testés. | Partiel |
| 10. Parité dev/prod | Compose reproduit localement les dépendances, mais plusieurs services sont des substituts locaux et aucune plateforme de production n’est validée. | Partiel |
| 11. Logs | Les applications écrivent des logs vers la sortie standard et utilisent des champs structurés. | Présent, rétention/masquage des données à compléter |
| 12. Processus d’administration | Le seed et le replay Analytics existent ; le replay est exposé par une route protégée. Les migrations sont surtout initialisées au démarrage. | Partiel |

## 11. Stratégie de migration depuis un monolithe

Une migration Strangler Fig limite le risque en remplaçant une capacité à la fois derrière une façade stable. La stratégie évite les doubles écritures non coordonnées et conserve le monolithe comme source de vérité tant que chaque extraction n’a pas passé ses critères de sortie.

1. **Préparer le monolithe :** isoler les modules métier, définir des contrats API, ajouter des tests de caractérisation et mesurer les parcours actuels.
2. **Installer la façade :** faire router les nouvelles requêtes via un Gateway compatible avec les mêmes routes ; conserver une route de retour vers le monolithe.
3. **Extraire la recherche de catalogue en lecture :** faible risque de cohérence ; comparer les résultats du nouveau service et du monolithe avant bascule.
4. **Extraire la gestion des événements et l’inventaire :** transférer les données avec rapprochement, désigner un seul propriétaire du stock, puis activer le verrouillage atomique et l’Outbox.
5. **Extraire commandes et paiement :** introduire les clés d’idempotence, l’Event Store et la Saga ; effectuer des tests de panne et de rapprochement avant de déplacer le paiement réel.
6. **Extraire billetterie et contrôle d’entrée :** migrer les billets et les scans avec unicité et historique vérifiés ; garder une période de lecture comparée.
7. **Construire Analytics depuis les événements :** amorcer le journal, reconstruire la projection, puis comparer les totaux métier.
8. **Déporter les capacités transversales :** identité, stockage et notification peuvent être remplacés séparément par des offres gérées après validation des contrats, secrets et exigences de confidentialité.
9. **Retirer le monolithe par routes :** uniquement après comparaison, période d’observation, procédure de retour testée et preuve qu’il ne reçoit plus de trafic.

À chaque phase, utiliser un propriétaire unique des écritures, des identifiants de corrélation stables et des messages rejouables. Un déploiement « double écriture » direct depuis deux bases sans journal ni rapprochement est à éviter.

## 12. Validation, démonstration et traçabilité

### 12.1 Tests disponibles

| Niveau | Scénario | Résultat vérifié / limite |
|---|---|---|
| Unitaire | Construction du `traceparent` dans l’enveloppe Outbox. | Réussi ; teste le helper, pas la trace complète en production. |
| Unitaire | Propagation du contexte dans les en-têtes HTTP de Booking. | Réussi ; ne prouve pas la corrélation visible dans Jaeger. |
| Intégration live | Deux demandes simultanées pour la dernière place. | Réussi : `201` et `409`, pas de survente. |
| Intégration live | Deux demandes avec la même clé d’idempotence. | Réussi : deux réponses `201` avec le même identifiant de commande et une seule réservation. |
| Intégration live | Annulation de test et vérification du stock. | Réussi : stock revenu à la capacité initiale. |
| Intégration live | Replay des projections Analytics. | Réussi : le nombre rejoué correspond aux métadonnées lues après replay. |
| End-to-end | Paiement réel, émission QR/PDF, e-mail, check-in et parcours complet sous trace unique. | Non couvert par le test automatisé exécuté ; à présenter manuellement et à automatiser. |
| Contrat | Compatibilité API et schémas d’événements entre versions. | Pas de suite de contrat dédiée repérée. |

Commande décrite dans le README pour exécuter les tests avec l’environnement local disponible :

```powershell
docker compose up -d
$env:EVENTHUB_RUN_INTEGRATION_TESTS = "1"
python -m unittest discover -s tests -v
```

Le test live crée un événement temporaire et le supprime après exécution. Il nécessite un système local déjà démarré et des dépendances Python de test.

### 12.2 Matrice de traçabilité fonctionnelle

| Exigence | Fonction correspondante | Couverture observée |
|---|---|---|
| FR1 Comptes et rôles | Keycloak, JWT, rôles `attendee`, `organizer`, `admin`. | Authentification et rôles présents ; gestion de profil limitée/non démontrée. |
| FR2 Gestion d’événements | CRUD, statuts, image, capacité et organisateur dans Catalogue. | Présent, mais propriété de l’événement non vérifiée à chaque mutation ; annulation globale incomplète. |
| FR3 Recherche | Filtres texte, catégorie, ville, dates, prix, disponibilité, pagination et tri. | Présent. |
| FR4 Réservation temporaire | Stock verrouillé, références idempotentes, expiration de 10 minutes. | Présent ; concurrence testée. |
| FR5 Paiement | Charge simulée avec succès, refus, timeout et panne. | Présent en simulation ; aucun fournisseur réel ; échec après charge avant confirmation à sécuriser. |
| FR6 Émission des billets | Code signé, Event Store, QR et PDF dans MinIO. | Présent ; exécution métier et résilience de la fonction à prouver par un test E2E. |
| FR7 Annulation/remboursement | Annulation participant et barème 100/50/0 %. | Présent pour les commandes individuelles ; remboursement global lors d’une annulation d’événement absent. |
| FR8 Notifications | E-mails événementiels français/anglais via Mailpit. | Présent pour plusieurs événements ; rappel planifié absent. |
| FR9 Tableau organisateur | Projection CQRS par événement et organisateur, replay administrateur. | Présent ; contrôle d’accès aux données par organisateur incomplet. |
| FR10 Modération | Statuts d’événements et rôles d’administration. | Partiel ; approbation/suspension complète et blocage des utilisateurs non démontrés. |
| FR11 Check-in | Vérification du code et transition `TicketCheckedIn`, rejet d’un second scan. | Présent dans le code ; test automatisé dédié non repéré. |

### 12.3 Déroulé de démonstration conseillé

1. Démarrer l’environnement avec `docker compose up --build` et vérifier la santé dans l’interface d’administration.
2. Rechercher un événement, créer une commande et payer avec le mode de succès.
3. Montrer le billet QR/PDF dans l’espace participant et l’e-mail reçu dans Mailpit.
4. Montrer les ventes dans Analytics, puis lancer un replay et vérifier les métadonnées.
5. Rejouer le test de concurrence sur un événement à une place et expliquer le résultat `201`/`409`.
6. Créer une commande de test avec le scénario de paiement `outage` ou `timeout`, puis vérifier la réponse, la compensation et les logs.
7. Ouvrir Jaeger et montrer une trace corrélée de bout en bout. Cette étape doit attendre la correction de propagation et une trace réellement observée ; ne pas présenter une suite de traces isolées comme une trace distribuée.
8. Présenter les métriques avec une fenêtre contenant suffisamment de requêtes. Expliquer explicitement les périodes sans données.

## 13. Discussion critique et plan de correction priorisé

### Priorité immédiate avant un usage public

- Valider `iss` et `aud` des JWT, et ajouter des tests négatifs sur les jetons invalides.
- Vérifier l’ownership de chaque événement pour toute mutation, et limiter les données Analytics à l’organisateur.
- Retirer les secrets par défaut et le secret HMAC intégré ; exiger une configuration sécurisée et définir la rotation des clés.
- Garantir le rapprochement entre paiement réussi et commande confirmée : état durable, retry idempotent et compensation/remboursement en cas d’échec de persistance.
- Rendre les compensations de stock persistantes et réessayables au lieu d’en rester à un log en cas d’indisponibilité.
- Rendre la déduplication des consommateurs durable et atomique avec les changements métier.

### Priorité avant la soutenance

- Produire et conserver une trace Jaeger unique allant du Gateway aux consommateurs et à une fonction.
- Faire distinguer « pas d’échantillon » d’une mesure à zéro pour les SLO ; afficher « indisponible » plutôt que « sain ».
- Ajouter des tests d’intégration pour les paiements simulés (succès, refus, timeout, panne), les billets, le double check-in et les transitions Event Sourced.
- Ajouter une documentation OpenAPI exploitable du Gateway, un catalogue versionné des événements et des exemples de requêtes/réponses.
- Enregistrer des captures de la trace, des métriques et du replay utilisées pendant la démonstration.

### Évolutions ensuite

- Implémenter l’annulation d’événement avec orchestration de remboursement et notification de tous les participants.
- Ajouter un mécanisme planifié de rappel.
- Remplacer les limites et clés en mémoire par des mécanismes partagés pour supporter plusieurs instances.
- Évaluer un fournisseur réel de paiement et de courrier seulement après revue juridique, sécurité et gestion des secrets.
- Mesurer la capacité sous charge et fixer des SLO fondés sur des échantillons représentatifs, pas uniquement sur les cibles du dashboard.

### Arbitrages

Les bases séparées et le broker ajoutent du travail opérationnel, mais rendent les propriétaires de données et les flux asynchrones explicites. Le coût accepté est une cohérence éventuelle et un besoin de compensation. Le paiement simulé rend les scénarios démontrables localement, mais ne valide ni les callbacks ni le rapprochement d’un prestataire réel. MinIO et Mailpit facilitent le développement hors ligne, mais ne valident pas la disponibilité, les politiques de conservation ou la délivrabilité d’un service managé. Les workers persistants sont simples à exécuter avec Compose, mais ne démontrent pas un runtime FaaS managé.

## 14. Conclusion

EventHub dispose d’une base cohérente pour démontrer des frontières de services, des bases séparées, une Saga, l’Event Sourcing des commandes et billets, une projection CQRS rejouable, une Outbox et une réservation atomique. Le test d’intégration de concurrence et de replay apporte une preuve utile de ces fonctions.

La version actuelle est un environnement local démontrable, pas un produit prêt à exposer en production. Les priorités sont la sécurité des autorisations et des secrets, la récupération après paiement réussi, la durabilité des compensations et de l’idempotence, puis la preuve de traçabilité complète et la correction des indicateurs SLO sans données.

## Annexe A — Références de code

| Sujet | Emplacement |
|---|---|
| Déploiement local et dépendances | `docker-compose.yml`, `.env.example` |
| Gateway et routage | `gateway/main.py` |
| JWT et rôles | `shared/security.py` |
| Saga et cas d’utilisation Booking | `services/booking/application/use_cases.py` |
| Event Store et Outbox Booking | `services/booking/infrastructure/db.py` |
| Appels HTTP, timeout, retry et circuit breaker | `services/booking/infrastructure/clients.py`, `shared/circuit_breaker.py` |
| Réservation atomique | `services/catalog/infrastructure/db.py` |
| Enveloppe Outbox et relais | `shared/outbox.py` |
| RabbitMQ, retries et DLQ | `shared/messaging.py`, `infra/rabbitmq/definitions.json` |
| Événements et replay Analytics | `services/analytics/infrastructure/db.py`, `services/analytics/infrastructure/api.py` |
| Émission et check-in des billets | `services/ticketing/application/use_cases.py`, `services/ticketing/domain/models.py` |
| Fonctions QR/PDF et courriels | `faas/ticket-qr-generator/main.py`, `faas/notification-dispatcher/main.py` |
| Tests | `tests/test_live_system.py`, `tests/test_trace_context.py` |
| Dashboard SLO | `infra/grafana/dashboards/eventhub-red-slos.json` |

## Annexe B — Démarrage local et outils d’observation

```bash
docker compose up --build
```

Le README fournit les URL locales du frontend, de Swagger, de Keycloak, de Grafana, Prometheus, Jaeger, RabbitMQ, MinIO et Mailpit. Les identifiants de démonstration et valeurs de configuration du README et de `.env.example` sont réservés au poste local. Ne pas les réutiliser dans un environnement public.

## Annexe C — Éléments à compléter sur la page de garde

- Nom de l’auteur
- Établissement
- Date de remise
- Captures de démonstration (flux nominal, panne, Jaeger, métriques, replay)
- Résultats chiffrés d’une campagne de mesure représentative
