from __future__ import annotations

from typing import Protocol
import pika

from conferecar_workers.common.events import EventEnvelope
from conferecar_workers.common.logging import get_logger

logger = get_logger(__name__)


class EventPublisher(Protocol):
    """Port for publishing domain events."""

    def publish(self, routing_key: str, event: EventEnvelope) -> None:
        ...


class RabbitMqEventPublisher:
    """Publishes persistent JSON events to the ConfereCar RabbitMQ topic exchange."""

    def __init__(self, amqp_url: str, exchange: str = "conferecar.events") -> None:
        self._amqp_url = amqp_url
        self._exchange = exchange

    def publish(self, routing_key: str, event: EventEnvelope) -> None:
        params = pika.URLParameters(self._amqp_url)
        connection = pika.BlockingConnection(params)
        try:
            channel = connection.channel()
            body = event.model_dump_json(by_alias=True).encode("utf-8")
            properties = pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                message_id=str(event.event_id),
                correlation_id=str(event.correlation_id),
                type=event.event_type,
            )
            channel.basic_publish(
                exchange=self._exchange,
                routing_key=routing_key,
                body=body,
                properties=properties,
                mandatory=False,
            )
            logger.info(
                "Published %s eventId=%s routingKey=%s",
                event.event_type,
                event.event_id,
                routing_key,
            )
        finally:
            if connection.is_open:
                connection.close()
