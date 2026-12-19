# EventHub — Plateforme Cloud-Native de Gestion d’Événements & Billetterie (MAD)

Plateforme complète de billetterie électronique en **Français / Anglais** avec devise **MAD**, charte **bleu / blanc / bleu clair**, architecture hexagonale, Saga hybride, Event Sourcing, CQRS rejouable, Transactional Outbox, 2 fonctions événementielles, 3 services BaaS-like locaux (Keycloak, MinIO, Mailpit) et observabilité (OpenTelemetry, Jaeger, Prometheus, Grafana).

---

## Démarrage rapide (1 commande)

```bash
docker compose up --build
```

Tous les services démarrent avec `healthcheck` et `condition: service_healthy`. Les bases PostgreSQL (5 instances isolées), le realm Keycloak `eventhub`, le bucket MinIO `eventhub`, les queues/DLQs RabbitMQ et les 9 événements marocains de démonstration sont initialisés automatiquement.

---

## URLs locales

| Composant | URL | Identifiants |
|---|---|---|
| **Frontend SPA (EventHub)** | http://localhost:3100 | Comptes démo ci-dessous |
| **API Gateway (FastAPI / Swagger)** | http://localhost:8080/docs | Bearer JWT Keycloak |
| **Keycloak** | http://localhost:8081 | `admin` / `admin` |
| **Grafana (Dashboards RED & SLOs)** | http://localhost:3001 | `admin` / `admin` (viewer anonyme actif) |
| **Prometheus** | http://localhost:9090 | — |
| **Jaeger (Traces OTel)** | http://localhost:16686 | — |
| **RabbitMQ Management** | http://localhost:15672 | `eventhub` / `eventhub_rabbit` |
| **MinIO Console** | http://localhost:9001 | `eventhub_minio` / `eventhub_minio_secret` |
| **Mailpit (Emails FR/EN)** | http://localhost:8025 | — |

---

## Tests

The unit tests cover W3C trace propagation into HTTP requests and outbox events. The live integration test checks concurrent seat reservations, duplicate idempotency keys, cleanup, and CQRS replay against the running Compose stack.

```powershell
pip install -r services/booking/requirements.txt
docker compose up -d
$env:EVENTHUB_RUN_INTEGRATION_TESTS = "1"
python -m unittest discover -s tests -v
```

The integration test creates and removes a temporary event. Demo account credentials can be overridden with `EVENTHUB_ATTENDEE_USERNAME`, `EVENTHUB_ATTENDEE_PASSWORD`, `EVENTHUB_ORGANIZER_USERNAME`, `EVENTHUB_ORGANIZER_PASSWORD`, `EVENTHUB_ADMIN_USERNAME`, and `EVENTHUB_ADMIN_PASSWORD`.

---

## Comptes de démonstration (Realm `eventhub`)

| Rôle | Utilisateur / Email | Mot de passe |
|---|---|---|
| **Participant (`attendee`)** | `attendee@eventhub.ma` | `Attendee123!` |
| **Organisateur (`organizer`)** | `organizer@eventhub.ma` | `Organizer123!` |
| **Administrateur (`admin`)** | `admin@eventhub.ma` | `Admin123!` |

---

## Architecture du dépôt

```
├── gateway/                         # API Gateway FastAPI (JWT Keycloak, RBAC, Rate Limit, CORS, OTel, RFC 9457)
├── shared/                          # Briques transverses (RFC 9457, OTel, Prometheus, RabbitMQ/DLQ, Outbox, CB, Security)
├── services/
│   ├── catalog/                     # CRUD événements, stock atomique anti-survente, seed Maroc (MAD), MinIO
│   ├── booking/                     # Saga hybride, Event Sourcing + upcasters, Outbox, TTL 10 min, barème 48h/24h
│   ├── payment/                     # Prestataire MAD simulé, Idempotency-Key, remboursements, Outbox
│   ├── ticketing/                   # Event Sourcing + upcasters, HMAC, check-in anti-double-scan, PDF/QR MinIO
│   └── analytics/                   # CQRS (réducteurs déterministes rejouables), RED/SLOs, replay admin
├── faas/
│   ├── ticket-qr-generator/         # QR PNG + PDF brandé bleu/blanc -> MinIO
│   └── notification-dispatcher/     # Emails HTML responsive FR/EN -> Mailpit
├── frontend/                        # React + TypeScript + Vite + Tailwind CSS (PKCE Keycloak)
├── infra/
│   ├── keycloak/eventhub-realm.json # Realm eventhub + client eventhub-web (PKCE) + realm_access.roles mapper
│   ├── rabbitmq/                    # Exchange topic eventhub.events + queues + DLQs + plugin Prometheus
│   ├── prometheus/prometheus.yml    # Scrape Gateway + 5 services + 2 FaaS + RabbitMQ
│   └── grafana/                     # Datasources + dashboard EventHub RED & SLOs
└── docker-compose.yml
```

---

## Scénarios de test & démonstration

1. **Parcours nominal (Saga complète)** :
   - Connectez-vous en tant que `attendee@eventhub.ma`.
   - Choisissez un événement (ex. *Soirée Symphonique — Voix du Maroc*, 350,00 MAD) et cliquez sur **Réserver maintenant**.
   - Payez avec le mode **Succès immédiat**.
   - Vérifiez :
     - **Mes billets** : QR plein écran + téléchargement PDF brandé depuis MinIO.
     - **Mailpit** (`localhost:8025`) : emails FR/EN de confirmation et d’émission de billet.
     - **Organisateur → Analytics CQRS** : revenus nets MAD et places vendues mis à jour.
2. **Paiement refusé / timeout / Circuit Breaker** :
   - Sur la page `/checkout/:orderId`, sélectionnez **Refus bancaire**, **Timeout prestataire** ou **Panne externe**.
   - Les places réservées sont libérées immédiatement en compensation et un email d’échec est envoyé dans Mailpit.
3. **Expiration TTL (10 minutes)** :
   - Créez une commande sans la payer : le compte à rebours se bloque à `00:00` et le worker `booking-service` émet `BookingExpired`, libère les places et notifie par email.
4. **Barème d’annulation / remboursement (100 % / 50 % / 0 %)** :
   - Les événements seedés couvrent les 3 tranches :
     - `≥ 48h` (ex. *Soirée Symphonique*) → **100 % remboursé**
     - `24–48h` (ex. *Nuits Jazz & Gnawa à la Menara*) → **50 % remboursé**
     - `< 24h` (ex. *Atelier Design System & UX Moderne*) → **0 % remboursé**
5. **Check-in QR anti-double-scan** :
   - Connectez-vous en `organizer@eventhub.ma` → **Scanner QR**.
   - Scannez ou collez le code d’un billet valide : premier scan → **Valide**, deuxième scan → **Billet déjà utilisé** avec horodatage.
6. **Replay CQRS & SLOs** :
   - Connectez-vous en `admin@eventhub.ma` → **Admin**.
   - Consultez la santé des services, les SLOs (`≥ 99,5 %`, `p95 < 500 ms` booking, `p95 < 2500 ms` payment) et déclenchez **Rejouer les projections CQRS**.
7. **Idempotence** :
   - Renvoyez deux fois la même requête `POST /api/v1/orders` ou `POST /api/v1/orders/{id}/pay` avec le même header `Idempotency-Key` : la seconde renvoie la réponse initiale sans double réservation ni double débit.
