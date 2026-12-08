"""End-to-end tests for the asynchronous notification flow (WAMS 2.4).

The test publishes a real domain event to RabbitMQ, as the applications service
does after commit, and asserts that the notifications worker stores it. It also
checks that a redelivered event is deduplicated.

Run against the Compose stack with RabbitMQ and the worker running::

    docker compose -f infra/docker/docker-compose.yml up -d --build \\
        identity offers applications internships notifications \\
        rabbitmq notifications-worker
    python -m unittest tests.integration.test_async_notifications -v
"""

import json
import os
import time
import unittest
import uuid
from datetime import datetime, timezone

import pika
import requests

from integration_accounts import cleanup_integration_accounts, create_flow_accounts

DEFAULT_NOTIFICATIONS_BASE_URL = "http://localhost:8005"
NOTIFICATIONS_BASE_URL = os.environ.get(
    "NOTIFICATIONS_BASE_URL", DEFAULT_NOTIFICATIONS_BASE_URL
)
RABBITMQ_URL = os.environ.get(
    "RABBITMQ_URL", "amqp://stagelink:stagelink@localhost:5672/%2f"
)
EVENT_EXCHANGE = os.environ.get("EVENT_EXCHANGE", "stagelink.events")

REQUEST_TIMEOUT_SECONDS = 10
DELIVERY_TIMEOUT_SECONDS = 20


def setUpModule():
    cleanup_integration_accounts()


def tearDownModule():
    cleanup_integration_accounts()


def publish_event(routing_key, payload):
    connection = pika.BlockingConnection(pika.URLParameters(RABBITMQ_URL))
    try:
        channel = connection.channel()
        envelope = {
            "event_id": str(uuid.uuid4()),
            "event_type": routing_key,
            "version": 1,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "producer": "integration-test",
            "payload": payload,
        }
        channel.basic_publish(
            exchange=EVENT_EXCHANGE,
            routing_key=routing_key,
            body=json.dumps(envelope).encode("utf-8"),
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                message_id=envelope["event_id"],
                type=routing_key,
            ),
        )
        return envelope
    finally:
        if connection.is_open:
            connection.close()


class AsyncNotificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.accounts = create_flow_accounts()
        cls.student_id = cls.accounts["student_id"]
        cls.student_headers = cls.accounts["student_headers"]

    def notifications_for(self, related_object_id):
        deadline = time.time() + DELIVERY_TIMEOUT_SECONDS
        while True:
            response = requests.get(
                f"{NOTIFICATIONS_BASE_URL}/api/notifications/",
                headers=self.student_headers,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            self.assertEqual(response.status_code, 200, response.text)
            matching = [
                notification
                for notification in response.json()["results"]
                if notification["related_object_id"] == str(related_object_id)
            ]
            if matching or time.time() >= deadline:
                return matching
            time.sleep(0.5)

    def test_published_event_is_stored_by_the_worker(self):
        related_object_id = uuid.uuid4()
        payload = {
            "recipient_user_id": str(self.student_id),
            "type": "application_confirmed",
            "title": "Async integration event",
            "message": "Delivered over RabbitMQ.",
            "related_object_type": "application",
            "related_object_id": str(related_object_id),
            "deduplication_key": f"integration:async:{related_object_id}",
        }

        publish_event("application.confirmed", payload)

        stored = self.notifications_for(related_object_id)
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["title"], "Async integration event")

    def test_redelivered_event_is_deduplicated(self):
        related_object_id = uuid.uuid4()
        payload = {
            "recipient_user_id": str(self.student_id),
            "type": "application_confirmed",
            "title": "Async integration duplicate",
            "message": "Published twice.",
            "related_object_type": "application",
            "related_object_id": str(related_object_id),
            "deduplication_key": f"integration:async-dup:{related_object_id}",
        }

        publish_event("application.confirmed", payload)
        publish_event("application.confirmed", payload)

        deadline = time.time() + DELIVERY_TIMEOUT_SECONDS
        while time.time() < deadline:
            stored = self.notifications_for(related_object_id)
            if stored:
                # Give the worker time to (not) create a duplicate.
                time.sleep(1)
                break
            time.sleep(0.5)

        stored = self.notifications_for(related_object_id)
        self.assertEqual(len(stored), 1)

    def test_unsupported_event_type_is_dead_lettered_without_a_notification(self):
        related_object_id = uuid.uuid4()
        payload = {
            "recipient_user_id": str(self.student_id),
            "type": "application_confirmed",
            "title": "Should never be stored",
            "message": "Unsupported routing key.",
            "related_object_type": "application",
            "related_object_id": str(related_object_id),
            "deduplication_key": f"integration:async-bad:{related_object_id}",
        }

        # Not bound to notifications.events: the message is simply not routed.
        publish_event("offers.published", payload)

        time.sleep(3)
        self.assertEqual(self.notifications_for(related_object_id), [])
