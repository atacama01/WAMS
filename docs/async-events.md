# Asynchronous events (RabbitMQ)

STAGELINK uses RabbitMQ for the notification flow. This is the WAMS
"communication asynchrone" requirement: the application and internship services
never block a business transaction on notification delivery, and a broker
outage cannot roll back a business change.

## Topology

```mermaid
flowchart LR
    A[applications] -->|application.confirmed| EX{{stagelink.events<br/>topic exchange}}
    I[internships] -->|internship.created| EX
    EX -->|application.*| Q[notifications.events]
    EX -->|internship.*| Q
    Q --> W[notifications-worker]
    W --> DB[(notifications DB)]
    Q -. nack/TTL .-> R[notifications.events.retry.&lt;type&gt;]
    R -. dead-letter .-> EX
    Q -. poison .-> DLQ[notifications.events.dlq]
```

| Element | Value | Notes |
| --- | --- | --- |
| Exchange | `stagelink.events` | topic, durable |
| Main queue | `notifications.events` | durable, `prefetch=10`, DLX `stagelink.events.dlx` |
| Retry queue | `notifications.events.retry.<event_type>` | TTL `EVENT_RETRY_TTL_MS` (10 s), dead-letters back to the exchange with the original routing key |
| Dead-letter queue | `notifications.events.dlq` | terminal queue for invalid or exhausted messages |
| Max retries | `EVENT_MAX_RETRIES` (3) | transient DB/broker errors only |

## Envelope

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
    "title": "Application confirmed",
    "message": "Your application has been confirmed.",
    "related_object_type": "application",
    "related_object_id": "…",
    "deduplication_key": "application:…:confirmed:recipient:…"
  }
}
```

The contract lives in [`contracts/events.yaml`](../contracts/events.yaml)
(AsyncAPI 2.6).

## Delivery guarantees

- **At-least-once.** The worker acknowledges after the notification is written.
  If it crashes before the ack, RabbitMQ redelivers.
- **Idempotent.** `Notification.deduplication_key` is unique, and the worker uses
  `get_or_create`, so a redelivery returns the existing row.
- **Ordering is not guaranteed.** Events are independent; consumers must not
  rely on arrival order.
- **Poison messages** (invalid JSON, unsupported version, invalid payload) are
  dead-lettered immediately, never retried.
- **Transient failures** (database down, deadlock) are republished to a TTL
  retry queue and then back to the exchange, up to `EVENT_MAX_RETRIES` times.

## Failure modes

| Failure | Behaviour |
| --- | --- |
| Broker unavailable when a business action commits | Publish is retried twice, then logged; the business action stays committed. The notification is lost unless a reconciliation job is added. |
| Notifications database unavailable | Message is retried through the TTL queue; after 3 attempts it lands in the DLQ. |
| Malformed envelope | Dead-lettered immediately. |
| `notifications-worker` stopped | Messages accumulate in the durable queue and are processed when it restarts. |

## Running it

```bash
# Whole stack, including RabbitMQ, Consul, Traefik and the worker
docker compose --env-file .env -f infra/docker/docker-compose.yml up -d --build

# Inspect
open http://localhost:15672   # RabbitMQ management, stagelink/stagelink
docker compose --env-file .env -f infra/docker/docker-compose.yml logs -f notifications-worker

# Drain a fixed number of messages (used by integration tests)
docker compose --env-file .env -f infra/docker/docker-compose.yml \
  exec notifications-worker python manage.py consume_events --max-messages 10
```

## Configuration

| Variable | Default | Used by |
| --- | --- | --- |
| `NOTIFICATIONS_TRANSPORT` | `http` (code) / `amqp` (Compose) | applications, internships |
| `RABBITMQ_URL` | `amqp://stagelink:stagelink@localhost:5672/%2f` | producers, worker |
| `EVENT_EXCHANGE` | `stagelink.events` | producers, worker |
| `EVENT_QUEUE` | `notifications.events` | worker |
| `EVENT_RETRY_TTL_MS` | `10000` | worker |
| `EVENT_MAX_RETRIES` | `3` | worker |
| `EVENT_PREFETCH` | `10` | worker |

`NOTIFICATIONS_TRANSPORT=http` keeps the original synchronous endpoint
(`POST /api/internal/notifications/` with `X-Service-Token`) for standalone
development and unit tests. It is not used by the Compose stack.
