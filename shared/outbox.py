"""Transactional Outbox & Idempotent Consumer SQL helpers."""
from __future__ import annotations

import asyncio
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from sqlalchemy import DateTime, Integer, String, Text, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from opentelemetry import propagate

from shared.messaging import RabbitMQClient

logger = logging.getLogger("eventhub.outbox")


@asynccontextmanager
async def postgres_advisory_lock(
    session_factory: async_sessionmaker[AsyncSession], key: str
) -> AsyncIterator[None]:
    async with session_factory() as session:
        statement = text("SELECT pg_advisory_lock(hashtextextended(:key, 0))")
        await session.execute(statement, {"key": key})
        try:
            yield
        finally:
            await session.execute(
                text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))"),
                {"key": key},
            )


class OutboxMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    routing_key: Mapped[str] = mapped_column(String(120), nullable=False)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProcessedEventMixin:
    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


def build_event_envelope(
    event_type: str,
    aggregate_type: str,
    aggregate_id: str,
    data: dict[str, Any],
    schema_version: int = 1,
    correlation_id: str = "",
    event_id: str | None = None,
) -> dict[str, Any]:
    trace_context: dict[str, str] = {}
    propagate.inject(trace_context)
    return {
        "event_id": event_id or str(uuid.uuid4()),
        "event_type": event_type,
        "schema_version": schema_version,
        "aggregate_type": aggregate_type,
        "aggregate_id": aggregate_id,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "correlation_id": correlation_id,
        "trace_context": trace_context,
        "data": data,
    }


async def run_outbox_relay(
    session_factory: async_sessionmaker[AsyncSession],
    outbox_model: type[Any],
    mq: RabbitMQClient,
    stop_event: asyncio.Event,
    poll_interval: float = 0.5,
) -> None:
    """Reliably polls PENDING outbox rows and publishes them to RabbitMQ."""
    while not stop_event.is_set():
        try:
            async with session_factory() as session:
                stmt = (
                    select(outbox_model)
                    .where(outbox_model.status == "PENDING")
                    .order_by(outbox_model.created_at.asc())
                    .limit(25)
                    .with_for_update(skip_locked=True)
                )
                rows = (await session.execute(stmt)).scalars().all()
                for row in rows:
                    try:
                        await mq.publish(row.routing_key, row.payload)
                        row.status = "PUBLISHED"
                        row.published_at = datetime.now(timezone.utc)
                        row.last_error = None
                    except Exception as exc:
                        row.attempts += 1
                        row.last_error = str(exc)
                        logger.warning("Outbox publish failed for %s: %s", row.id, exc)
                if rows:
                    await session.commit()
        except Exception as exc:
            logger.warning("Outbox relay loop error: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
        except asyncio.TimeoutError:
            pass
