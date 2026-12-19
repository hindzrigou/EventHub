"""RabbitMQ async topic publisher and resilient consumer with retry + DLQ + OTel propagation."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any, Awaitable, Callable

import aio_pika
from aio_pika.abc import AbstractIncomingMessage
from opentelemetry import propagate, trace

from shared.observability import DOMAIN_EVENTS_CONSUMED, DOMAIN_EVENTS_PUBLISHED

EXCHANGE_NAME = "eventhub.events"
DLX_NAME = "eventhub.dlx"
MAX_RETRIES = 3

logger = logging.getLogger("eventhub.messaging")
tracer = trace.get_tracer("eventhub.messaging")


class RabbitMQClient:
    def __init__(self, url: str | None = None, service_name: str = "service") -> None:
        self.url = url or os.getenv("RABBITMQ_URL", "amqp://eventhub:eventhub_rabbit@rabbitmq:5672/%2F")
        self.service_name = service_name
        self._connection: aio_pika.abc.AbstractRobustConnection | None = None
        self._channel: aio_pika.abc.AbstractRobustChannel | None = None
        self._exchange: aio_pika.abc.AbstractExchange | None = None
        self._consumer_tasks: list[asyncio.Task] = []

    async def connect(self, retries: int = 15, delay: float = 2.0) -> None:
        for attempt in range(1, retries + 1):
            try:
                self._connection = await aio_pika.connect_robust(self.url)
                self._channel = await self._connection.channel()
                await self._channel.set_qos(prefetch_count=10)
                self._exchange = await self._channel.declare_exchange(
                    EXCHANGE_NAME, aio_pika.ExchangeType.TOPIC, durable=True
                )
                logger.info("Connected to RabbitMQ (%s)", EXCHANGE_NAME)
                return
            except Exception as exc:
                logger.warning("RabbitMQ connect attempt %d/%d failed: %s", attempt, retries, exc)
                if attempt == retries:
                    raise
                await asyncio.sleep(delay)

    async def close(self) -> None:
        for task in self._consumer_tasks:
            task.cancel()
        if self._connection and not self._connection.is_closed:
            await self._connection.close()

    async def publish(
        self,
        routing_key: str,
        payload: dict[str, Any],
        headers: dict[str, Any] | None = None,
    ) -> None:
        if not self._exchange:
            await self.connect()
        assert self._exchange is not None

        msg_headers: dict[str, Any] = dict(headers or {})
        event_context = payload.get("trace_context")
        parent_context = propagate.extract(event_context) if isinstance(event_context, dict) else None
        with tracer.start_as_current_span(
            f"amqp.publish {routing_key}", context=parent_context
        ):
            propagate.inject(msg_headers)
            body = json.dumps(payload, default=str).encode("utf-8")
            message = aio_pika.Message(
                body=body,
                content_type="application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                message_id=str(payload.get("event_id", "")),
                type=str(payload.get("event_type", routing_key)),
                headers=msg_headers,
            )
            await self._exchange.publish(message, routing_key=routing_key)
            DOMAIN_EVENTS_PUBLISHED.labels(
                service=self.service_name,
                event_type=str(payload.get("event_type", routing_key)),
            ).inc()

    async def start_consumer(
        self,
        queue_name: str,
        binding_keys: list[str],
        handler: Callable[[str, dict[str, Any]], Awaitable[None]],
    ) -> None:
        if not self._channel:
            await self.connect()
        assert self._channel is not None
        assert self._exchange is not None

        dlx = await self._channel.declare_exchange(DLX_NAME, aio_pika.ExchangeType.TOPIC, durable=True)
        dlq = await self._channel.declare_queue(f"{queue_name}.dlq", durable=True)
        await dlq.bind(dlx, routing_key=f"dlq.{queue_name}")

        queue = await self._channel.declare_queue(
            queue_name,
            durable=True,
            arguments={
                "x-dead-letter-exchange": DLX_NAME,
                "x-dead-letter-routing-key": f"dlq.{queue_name}",
            },
        )
        for key in binding_keys:
            await queue.bind(self._exchange, routing_key=key)

        async def _on_message(message: AbstractIncomingMessage) -> None:
            raw_headers = dict(message.headers or {})
            str_headers = {k: str(v) for k, v in raw_headers.items()}
            ctx = propagate.extract(str_headers)
            routing_key = message.routing_key or ""
            event_type = message.type or routing_key
            retry_count = int(raw_headers.get("x-retry-count", 0))

            with tracer.start_as_current_span(f"amqp.consume {queue_name}:{routing_key}", context=ctx):
                try:
                    payload = json.loads(message.body.decode("utf-8"))
                    event_type = str(payload.get("event_type", event_type))
                    await handler(routing_key, payload)
                    await message.ack()
                    DOMAIN_EVENTS_CONSUMED.labels(
                        service=self.service_name,
                        event_type=event_type,
                        status="ok",
                    ).inc()
                except Exception as exc:
                    logger.exception(
                        "Failed processing message %s (retry %d/%d): %s",
                        message.message_id,
                        retry_count,
                        MAX_RETRIES,
                        exc,
                    )
                    if retry_count < MAX_RETRIES and self._channel is not None:
                        await asyncio.sleep(0.5 * (retry_count + 1))
                        new_headers = dict(raw_headers)
                        new_headers["x-retry-count"] = retry_count + 1
                        retry_msg = aio_pika.Message(
                            body=message.body,
                            content_type=message.content_type or "application/json",
                            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                            message_id=message.message_id,
                            type=message.type,
                            headers=new_headers,
                        )
                        await self._channel.default_exchange.publish(retry_msg, routing_key=queue_name)
                        await message.ack()
                        DOMAIN_EVENTS_CONSUMED.labels(
                            service=self.service_name,
                            event_type=event_type,
                            status="retried",
                        ).inc()
                    else:
                        await message.reject(requeue=False)
                        DOMAIN_EVENTS_CONSUMED.labels(
                            service=self.service_name,
                            event_type=event_type,
                            status="dlq",
                        ).inc()

        await queue.consume(_on_message)
        logger.info("Consuming queue=%s bindings=%s", queue_name, binding_keys)
