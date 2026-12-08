import json
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings


@override_settings(
    RABBITMQ_URL="amqp://guest:guest@rabbitmq:5672/%2F",
    EVENT_EXCHANGE="stagelink.events",
)
class EventPublisherTests(SimpleTestCase):
    def tearDown(self):
        from applications import event_bus

        event_bus._reset()

    @patch("applications.event_bus.pika.BlockingConnection")
    def test_publish_sends_a_durable_versioned_event(self, connection_cls):
        connection = MagicMock(is_open=True)
        channel = MagicMock(is_open=True)
        connection.channel.return_value = channel
        connection_cls.return_value = connection

        from applications import event_bus

        published = event_bus.publish(
            "application.confirmed",
            {"deduplication_key": "application:1:confirmed:recipient:2"},
            producer="applications",
        )

        self.assertTrue(published)
        channel.exchange_declare.assert_called_once_with(
            exchange="stagelink.events",
            exchange_type="topic",
            durable=True,
        )
        channel.confirm_delivery.assert_called_once()

        kwargs = channel.basic_publish.call_args.kwargs
        self.assertEqual(kwargs["exchange"], "stagelink.events")
        self.assertEqual(kwargs["routing_key"], "application.confirmed")
        envelope = json.loads(kwargs["body"])
        self.assertEqual(envelope["event_type"], "application.confirmed")
        self.assertEqual(envelope["version"], 1)
        self.assertEqual(envelope["producer"], "applications")
        self.assertEqual(envelope["payload"]["deduplication_key"], "application:1:confirmed:recipient:2")
        self.assertTrue(envelope["event_id"])

    @patch("applications.event_bus.pika.BlockingConnection")
    def test_publish_never_raises_when_the_broker_is_down(self, connection_cls):
        connection_cls.side_effect = OSError("broker down")

        from applications import event_bus

        self.assertFalse(
            event_bus.publish(
                "application.confirmed",
                {"deduplication_key": "k"},
                producer="applications",
            )
        )
