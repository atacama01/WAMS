"""RabbitMQ publisher for domain events (ADR-011).

Notifications are the first asynchronous flow in STAGELINK. Instead of calling
the Notifications service over HTTP after commit, producers publish a small,
versioned event to a durable topic exchange. The notifications worker consumes
it with its own retry/dead-letter policy.

Failures never break the business transaction: publishing happens after commit
and every broker error is logged and swallowed. A missing broker therefore
degrades to "no notification", never to a failed internship or application.
"""

import json
import logging
import threading
import uuid
from datetime import datetime, timezone

import pika
from django.conf import settings

logger = logging.getLogger(__name__)

EVENT_VERSION = 1

_lock = threading.Lock()
_connection = None
_channel = None


def _parameters():
    return pika.URLParameters(settings.RABBITMQ_URL)


def _reset():
    global _connection, _channel
    try:
        if _connection is not None and _connection.is_open:
            _connection.close()
    except Exception:  # noqa: BLE001 - closing a broken connection is best effort
        pass
    _connection = None
    _channel = None


def _ensure_channel():
    """Return an open, confirm-mode channel, reconnecting when needed."""

    global _connection, _channel
    if (
        _channel is not None
        and _channel.is_open
        and _connection is not None
        and _connection.is_open
    ):
        return _channel

    _connection = pika.BlockingConnection(_parameters())
    _channel = _connection.channel()
    _channel.exchange_declare(
        exchange=settings.EVENT_EXCHANGE,
        exchange_type="topic",
        durable=True,
    )
    # Publisher confirms make basic_publish block until the broker accepted the
    # message, so a dropped connection is detected instead of silently losing it.
    _channel.confirm_delivery()
    return _channel


def build_envelope(event_type, payload, *, producer):
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "version": EVENT_VERSION,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "producer": producer,
        "payload": payload,
    }


def publish(event_type, payload, *, producer):
    """Publish one durable event. Returns True on success and never raises."""

    if not settings.RABBITMQ_URL or not settings.EVENT_EXCHANGE:
        logger.debug("Event bus unconfigured; skipping %s", event_type)
        return False

    envelope = build_envelope(event_type, payload, producer=producer)
    body = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
    properties = pika.BasicProperties(
        content_type="application/json",
        content_encoding="utf-8",
        delivery_mode=2,  # persistent
        message_id=envelope["event_id"],
        type=event_type,
    )

    with _lock:
        for attempt in (1, 2):
            try:
                channel = _ensure_channel()
                channel.basic_publish(
                    exchange=settings.EVENT_EXCHANGE,
                    routing_key=event_type,
                    body=body,
                    properties=properties,
                )
                return True
            except (pika.exceptions.AMQPError, OSError) as exc:
                logger.warning(
                    "Event publish failed (attempt %s/%s) for %s: %s",
                    attempt,
                    2,
                    event_type,
                    exc,
                )
                _reset()

    return False
