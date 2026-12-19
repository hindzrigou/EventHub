"""PostgreSQL Event Store + Index + Outbox + Idempotency adapter for ticketing-service."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, Integer, String, UniqueConstraint, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from shared.outbox import OutboxMixin, ProcessedEventMixin, build_event_envelope
from shared.problem import ProblemError
from ticketing.domain.models import TicketAggregate
from ticketing.domain.ports import TicketEventStorePort

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://eventhub:eventhub_secret@postgres-ticketing:5432/ticketing_db"
)
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True, pool_size=10, max_overflow=20)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


class TicketEventRow(Base):
    __tablename__ = "ticket_events"
    __table_args__ = (UniqueConstraint("ticket_id", "version", name="uq_ticket_event_version"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    ticket_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class TicketIndexRow(Base):
    __tablename__ = "ticket_index"

    ticket_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticket_code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    order_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    qr_object_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pdf_object_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class TicketingOutboxRow(OutboxMixin, Base):
    __tablename__ = "outbox_events"


class TicketingProcessedEventRow(ProcessedEventMixin, Base):
    __tablename__ = "processed_events"


class PostgresTicketEventStore(TicketEventStorePort):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession] = SessionLocal) -> None:
        self.session_factory = session_factory

    async def append_event(
        self,
        ticket_id: str,
        event_type: str,
        expected_version: int,
        data: dict[str, Any],
        routing_key: str | None,
        schema_version: int = 2,
        index_fields: dict[str, Any] | None = None,
    ) -> TicketAggregate:
        async with self.session_factory() as session:
            existing = (
                await session.execute(
                    select(TicketEventRow)
                    .where(TicketEventRow.ticket_id == ticket_id)
                    .order_by(TicketEventRow.version.asc())
                )
            ).scalars().all()
            current_version = existing[-1].version if existing else 0
            if current_version != expected_version:
                raise ProblemError(
                    status=409,
                    title="Concurrency Conflict",
                    detail=f"Expected ticket version {expected_version}, found {current_version}.",
                )

            now = datetime.now(timezone.utc)
            row = TicketEventRow(
                id=str(uuid.uuid4()),
                ticket_id=ticket_id,
                version=current_version + 1,
                event_type=event_type,
                schema_version=schema_version,
                data=data,
                occurred_at=now,
            )
            session.add(row)

            idx = await session.get(TicketIndexRow, ticket_id)
            fields = index_fields or {}
            if idx is None:
                idx = TicketIndexRow(
                    ticket_id=ticket_id,
                    ticket_code=fields.get("ticket_code", data.get("ticket_code", "")),
                    order_id=fields.get("order_id", data.get("order_id", "")),
                    user_id=fields.get("user_id", data.get("user_id", "")),
                    event_id=fields.get("event_id", data.get("event_id", "")),
                    status=fields.get("status", "ISSUED"),
                    updated_at=now,
                )
                session.add(idx)
            else:
                for col in ("status", "qr_object_key", "pdf_object_key"):
                    if col in fields and fields[col] is not None:
                        setattr(idx, col, fields[col])
                idx.updated_at = now

            if routing_key:
                env = build_event_envelope(
                    event_type=event_type,
                    aggregate_type="Ticket",
                    aggregate_id=ticket_id,
                    data=data,
                    schema_version=schema_version,
                    event_id=row.id,
                )
                session.add(
                    TicketingOutboxRow(
                        routing_key=routing_key,
                        event_type=event_type,
                        payload=env,
                    )
                )
            await session.commit()

            all_events = [
                {
                    "event_type": r.event_type,
                    "schema_version": r.schema_version,
                    "data": r.data,
                    "occurred_at": r.occurred_at.isoformat(),
                }
                for r in [*existing, row]
            ]
            return TicketAggregate.rehydrate(ticket_id, all_events)

    async def load_ticket(self, ticket_id: str) -> TicketAggregate | None:
        async with self.session_factory() as session:
            rows = (
                await session.execute(
                    select(TicketEventRow)
                    .where(TicketEventRow.ticket_id == ticket_id)
                    .order_by(TicketEventRow.version.asc())
                )
            ).scalars().all()
            if not rows:
                return None
            return TicketAggregate.rehydrate(
                ticket_id,
                [
                    {
                        "event_type": r.event_type,
                        "schema_version": r.schema_version,
                        "data": r.data,
                        "occurred_at": r.occurred_at.isoformat(),
                    }
                    for r in rows
                ],
            )

    async def find_by_code(self, ticket_code: str) -> TicketAggregate | None:
        async with self.session_factory() as session:
            idx = (
                await session.execute(
                    select(TicketIndexRow).where(TicketIndexRow.ticket_code == ticket_code)
                )
            ).scalar_one_or_none()
            if not idx:
                return None
            tid = idx.ticket_id
        return await self.load_ticket(tid)

    async def list_tickets(
        self, *, user_id: str | None = None, order_id: str | None = None, event_id: str | None = None
    ) -> list[dict[str, Any]]:
        async with self.session_factory() as session:
            stmt = select(TicketIndexRow).order_by(TicketIndexRow.updated_at.desc()).limit(300)
            if user_id:
                stmt = stmt.where(TicketIndexRow.user_id == user_id)
            if order_id:
                stmt = stmt.where(TicketIndexRow.order_id == order_id)
            if event_id:
                stmt = stmt.where(TicketIndexRow.event_id == event_id)
            indices = (await session.execute(stmt)).scalars().all()

        results: list[dict[str, Any]] = []
        for idx in indices:
            agg = await self.load_ticket(idx.ticket_id)
            if agg:
                results.append(agg.to_dict())
        return results

    async def mark_event_processed(self, event_id: str, event_type: str) -> bool:
        async with self.session_factory() as session:
            existing = await session.get(TicketingProcessedEventRow, event_id)
            if existing:
                return False
            session.add(TicketingProcessedEventRow(event_id=event_id, event_type=event_type))
            await session.commit()
            return True
