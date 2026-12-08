"""Consume STAGELINK domain events and store notifications (ADR-011).

Run by the ``notifications-worker`` Compose service:

    python manage.py consume_events

Topology:
  stagelink.events (topic, durable)
    ├── notifications.events           main queue, DLX -> stagelink.events.dlx
    ├── notifications.events.retry.<type>  TTL delay, then dead-letters back
    └── notifications.events.dlq       terminal queue for poison messages

``--check`` connects, declares the topology and exits. It backs the container
health check. ``--max-messages`` is used by integration tests.
"""

import logging
import time

import pika
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, close_old_connections
from rest_framework.exceptions import ValidationError

from api import event_consumer

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Consume application and internship events from RabbitMQ."

    def add_arguments(self, parser):
        parser.add_argument(
            "--check",
            action="store_true",
            help="Connect, declare the topology and exit (health probe).",
        )
        parser.add_argument(
            "--max-messages",
            type=int,
            default=0,
            help="Stop after N messages (0 = consume forever).",
        )

    def handle(self, *args, **options):
        try:
            connection = pika.BlockingConnection(
                pika.URLParameters(settings.RABBITMQ_URL)
            )
        except (pika.exceptions.AMQPError, OSError) as exc:
            raise CommandError(
                f"Cannot connect to RabbitMQ at {settings.RABBITMQ_URL}: {exc}"
            ) from exc

        try:
            channel = connection.channel()
            self.declare_topology(channel)

            if options["check"]:
                self.stdout.write(self.style.SUCCESS("RabbitMQ topology ready."))
                return

            channel.basic_qos(prefetch_count=settings.EVENT_PREFETCH)
            max_messages = options["max_messages"]
            state = {"count": 0}

            def on_message(ch, method, properties, body):
                self.process_message(ch, method, properties, body)
                state["count"] += 1
                if max_messages and state["count"] >= max_messages:
                    ch.stop_consuming()

            channel.basic_consume(
                queue=settings.EVENT_QUEUE,
                on_message_callback=on_message,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Consuming {settings.EVENT_QUEUE} from {settings.EVENT_EXCHANGE}"
                )
            )
            channel.start_consuming()
        except KeyboardInterrupt:
            if "channel" in locals() and channel.is_open:
                channel.stop_consuming()
        finally:
            if connection.is_open:
                connection.close()

    # -- topology -----------------------------------------------------------

    def declare_topology(self, channel):
        channel.exchange_declare(
            settings.EVENT_EXCHANGE,
            exchange_type="topic",
            durable=True,
        )
        channel.exchange_declare(
            settings.EVENT_DLX,
            exchange_type="direct",
            durable=True,
        )
        channel.queue_declare(settings.EVENT_DLQ, durable=True)
        channel.queue_bind(
            settings.EVENT_DLQ,
            settings.EVENT_DLX,
            routing_key="dead",
        )
        channel.queue_declare(
            settings.EVENT_QUEUE,
            durable=True,
            arguments={
                "x-dead-letter-exchange": settings.EVENT_DLX,
                "x-dead-letter-routing-key": "dead",
            },
        )
        for prefix in event_consumer.SUPPORTED_PREFIXES:
            channel.queue_bind(
                settings.EVENT_QUEUE,
                settings.EVENT_EXCHANGE,
                routing_key=f"{prefix}*",
            )

    # -- message handling ---------------------------------------------------

    def process_message(self, channel, method, properties, body):
        close_old_connections()
        try:
            envelope = event_consumer.decode(body)
            _, created = event_consumer.handle_event(envelope)
        except event_consumer.InvalidEvent as exc:
            self._dead_letter(channel, method, body, f"invalid event: {exc}")
            return
        except ValidationError as exc:
            self._dead_letter(channel, method, body, f"invalid payload: {exc.detail}")
            return
        except OperationalError as exc:
            self._retry(channel, method, properties, body, exc)
            return
        except Exception as exc:  # noqa: BLE001 - unexpected failures are retried
            self._retry(channel, method, properties, body, exc)
            return

        channel.basic_ack(method.delivery_tag)
        logger.info(
            "Event %s handled (created=%s, event_id=%s)",
            envelope["event_type"],
            created,
            envelope["event_id"],
        )

    def _dead_letter(self, channel, method, body, reason):
        logger.warning("Dead-lettering message: %s", reason)
        channel.basic_nack(method.delivery_tag, requeue=False)

    def _retry(self, channel, method, properties, body, exc):
        headers = dict(properties.headers or {})
        attempt = int(headers.get("x-retry-count", 0))

        if attempt >= settings.EVENT_MAX_RETRIES:
            logger.error(
                "Event failed after %s attempt(s); dead-lettering: %s",
                attempt + 1,
                exc,
            )
            channel.basic_nack(method.delivery_tag, requeue=False)
            return

        headers["x-retry-count"] = attempt + 1
        queue = self._retry_queue(channel, properties.type or "unknown")
        channel.basic_publish(
            exchange="",
            routing_key=queue,
            body=body,
            properties=pika.BasicProperties(
                content_type=properties.content_type,
                content_encoding=properties.content_encoding,
                delivery_mode=2,
                message_id=properties.message_id,
                type=properties.type,
                headers=headers,
            ),
        )
        channel.basic_ack(method.delivery_tag)
        logger.warning(
            "Event retry %s/%s scheduled in %s: %s",
            attempt + 1,
            settings.EVENT_MAX_RETRIES,
            queue,
            exc,
        )
        # Tiny pause so a broker that is reachable but a database that is not
        # does not spin the consumer at full speed.
        time.sleep(0.2)

    def _retry_queue(self, channel, event_type):
        name = f"{settings.EVENT_RETRY_QUEUE}.{event_type}"
        channel.queue_declare(
            name,
            durable=True,
            arguments={
                "x-message-ttl": settings.EVENT_RETRY_TTL_MS,
                "x-dead-letter-exchange": settings.EVENT_EXCHANGE,
                "x-dead-letter-routing-key": event_type,
            },
        )
        return name
