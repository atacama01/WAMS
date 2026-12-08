import uuid

from django.test import TestCase

from api import event_consumer
from api.event_consumer import InvalidEvent
from api.models import Notification


def make_envelope(**overrides):
    recipient = str(uuid.uuid4())
    application_id = str(uuid.uuid4())
    payload = {
        "recipient_user_id": recipient,
        "type": "application_confirmed",
        "title": "Application confirmed",
        "message": "Your application was confirmed.",
        "related_object_type": "application",
        "related_object_id": application_id,
        "deduplication_key": f"application:{application_id}:confirmed:recipient:{recipient}",
    }
    envelope = {
        "event_id": str(uuid.uuid4()),
        "event_type": "application.confirmed",
        "version": 1,
        "occurred_at": "2026-12-07T10:00:00+00:00",
        "producer": "applications",
        "payload": payload,
    }
    envelope.update(overrides)
    return envelope


class EventConsumerTests(TestCase):
    def test_handle_event_creates_the_notification(self):
        envelope = make_envelope()

        notification, created = event_consumer.handle_event(envelope)

        self.assertTrue(created)
        self.assertEqual(
            str(notification.recipient_user_id),
            envelope["payload"]["recipient_user_id"],
        )
        self.assertEqual(notification.deduplication_key, envelope["payload"]["deduplication_key"])
        self.assertIsNone(notification.read_at)

    def test_handle_event_is_idempotent(self):
        envelope = make_envelope()

        first, created_first = event_consumer.handle_event(envelope)
        second, created_second = event_consumer.handle_event(envelope)

        self.assertTrue(created_first)
        self.assertFalse(created_second)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Notification.objects.count(), 1)

    def test_decode_round_trips_a_valid_envelope(self):
        import json

        envelope = make_envelope()
        decoded = event_consumer.decode(json.dumps(envelope).encode("utf-8"))

        self.assertEqual(decoded["event_id"], envelope["event_id"])

    def test_decode_rejects_invalid_json(self):
        with self.assertRaises(InvalidEvent):
            event_consumer.decode(b"not-json")

    def test_decode_rejects_an_unsupported_event_type(self):
        with self.assertRaises(InvalidEvent):
            event_consumer.decode(
                __import__("json").dumps(make_envelope(event_type="offers.published")).encode()
            )

    def test_decode_rejects_an_unsupported_version(self):
        with self.assertRaises(InvalidEvent):
            event_consumer.decode(
                __import__("json").dumps(make_envelope(version=99)).encode()
            )
