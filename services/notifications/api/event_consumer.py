"""Idempotent domain-event consumer for the Notifications service (ADR-011).

The consumer deliberately contains no RabbitMQ code: ``handle_event`` is a pure
Django function that can be unit-tested without a broker. The management
command owns the transport, retries and dead-lettering.
"""

import json

from rest_framework.exceptions import ValidationError

from .models import Notification
from .serializers import InternalNotificationCreateSerializer

SUPPORTED_PREFIXES = ("application.", "internship.")
SUPPORTED_VERSION = 1


class InvalidEvent(ValueError):
    """The envelope is malformed and must be dead-lettered, not retried."""


def decode(body):
    """Parse and validate a raw AMQP message body into an envelope."""

    try:
        raw = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else body
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise InvalidEvent(f"invalid JSON body: {exc}") from exc
    return validate_envelope(data)


def validate_envelope(data):
    if not isinstance(data, dict):
        raise InvalidEvent("envelope must be a JSON object")
    if data.get("version") != SUPPORTED_VERSION:
        raise InvalidEvent(f"unsupported event version: {data.get('version')!r}")
    event_type = data.get("event_type")
    if not isinstance(event_type, str) or not event_type.startswith(SUPPORTED_PREFIXES):
        raise InvalidEvent(f"unsupported event type: {event_type!r}")
    if not data.get("event_id"):
        raise InvalidEvent("event_id is required")
    if not isinstance(data.get("payload"), dict):
        raise InvalidEvent("payload must be an object")
    return data


def handle_event(envelope):
    """Store the notification carried by a validated envelope.

    Returns ``(notification, created)``. Safe to call twice with the same
    event: ``deduplication_key`` is unique, so the second call returns the row
    created by the first one.
    """

    serializer = InternalNotificationCreateSerializer(data=envelope["payload"])
    serializer.is_valid(raise_exception=True)

    data = dict(serializer.validated_data)
    deduplication_key = data.pop("deduplication_key")

    return Notification.objects.get_or_create(
        deduplication_key=deduplication_key,
        defaults=data,
    )
