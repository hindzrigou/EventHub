"""PostgreSQL Event Store + Order Summary + Outbox + Idempotency adapter for booking-service."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, AsyncContextManager

from sqlalchemy import DateTime, Integer, Numeric, String, UniqueConstraint, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from booking.domain.models import OrderAggregate
from booking.domain.ports import OrderEventStorePort
from shared.outbox import OutboxMixin, build_event_envelope, postgres_advisory_lock
from shared.problem import ProblemError

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://eventhub:eventhub_secret@postgres-booking:5432/booking_db"
)
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True, pool_size=10, max_overflow=20)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


class OrderEventRow(Base):
    """Append-only Event Store for orders."""
    __tablename__ = "order_events"
    __table_args__ = (UniqueConstraint("order_id", "version", name="uq_order_event_version"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    order_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class OrderIndexRow(Base):
    """Lightweight read index for querying orders & TTL expiration scans."""
    __tablename__ = "order_index"

    order_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    total_mad: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    refund_amount_mad: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"))
    payment_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class BookingOutboxRow(OutboxMixin, Base):
    __tablename__ = "outbox_events"


class BookingIdempotencyRow(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(180), primary_key=True)
    response: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class PostgresOrderEventStore(OrderEventStorePort):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession] = SessionLocal) -> None:
        self.session_factory = session_factory

    def idempotency_lock(self, key: str) -> AsyncContextManager[None]:
        return postgres_advisory_lock(self.session_factory, key)

    async def append_event(
        self,
        order_id: str,
        event_type: str,
        expected_version: int,
        data: dict[str, Any],
        routing_key: str,
        schema_version: int = 2,
        correlation_id: str = "",
        extra_projection_fields: dict[str, Any] | None = None,
    ) -> OrderAggregate:
        async with self.session_factory() as session:
            existing_rows = (
                await session.execute(
                    select(OrderEventRow)
                    .where(OrderEventRow.order_id == order_id)
                    .order_by(OrderEventRow.version.asc())
                )
            ).scalars().all()
            current_version = existing_rows[-1].version if existing_rows else 0
            if current_version != expected_version:
                raise ProblemError(
                    status=409,
                    title="Concurrency Conflict",
                    detail=f"Expected version {expected_version}, found {current_version}.",
                    type_uri="https://eventhub.ma/problems/concurrency-conflict",
                )

            now = datetime.now(timezone.utc)
            new_row = OrderEventRow(
                id=str(uuid.uuid4()),
                order_id=order_id,
                version=current_version + 1,
                event_type=event_type,
                schema_version=schema_version,
                data=data,
                occurred_at=now,
            )
            session.add(new_row)

            # Update lightweight query index
            idx = await session.get(OrderIndexRow, order_id)
            fields = extra_projection_fields or {}
            if idx is None:
                idx = OrderIndexRow(
                    order_id=order_id,
                    user_id=fields.get("user_id", data.get("user_id", "")),
                    event_id=fields.get("event_id", data.get("event_id", "")),
                    status=fields.get("status", "PENDING_PAYMENT"),
                    quantity=int(fields.get("quantity", data.get("quantity", 0))),
                    total_mad=Decimal(str(fields.get("total_mad", data.get("total_mad", "0.00")))),
                    expires_at=fields.get("expires_at"),
                    updated_at=now,
                )
                session.add(idx)
            else:
                if "status" in fields:
                    idx.status = fields["status"]
                if "payment_id" in fields:
                    idx.payment_id = fields["payment_id"]
                if "refund_amount_mad" in fields:
                    idx.refund_amount_mad = Decimal(str(fields["refund_amount_mad"]))
                idx.updated_at = now

            # Write Outbox row in the SAME ACID transaction
            env = build_event_envelope(
                event_type=event_type,
                aggregate_type="Order",
                aggregate_id=order_id,
                data=data,
                schema_version=schema_version,
                correlation_id=correlation_id,
                event_id=new_row.id,
            )
            session.add(
                BookingOutboxRow(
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
                for r in [*existing_rows, new_row]
            ]
            return OrderAggregate.rehydrate(order_id, all_events)

    async def load_order(self, order_id: str) -> OrderAggregate | None:
        async with self.session_factory() as session:
            rows = (
                await session.execute(
                    select(OrderEventRow)
                    .where(OrderEventRow.order_id == order_id)
                    .order_by(OrderEventRow.version.asc())
                )
            ).scalars().all()
            if not rows:
                return None
            return OrderAggregate.rehydrate(
                order_id,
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

    async def list_orders(
        self, *, user_id: str | None = None, status: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        async with self.session_factory() as session:
            stmt = select(OrderIndexRow).order_by(OrderIndexRow.updated_at.desc()).limit(limit)
            if user_id:
                stmt = stmt.where(OrderIndexRow.user_id == user_id)
            if status:
                stmt = stmt.where(OrderIndexRow.status == status)
            indices = (await session.execute(stmt)).scalars().all()

        results: list[dict[str, Any]] = []
        for idx in indices:
            agg = await self.load_order(idx.order_id)
            if agg:
                results.append(agg.to_dict())
        return results

    async def find_expired_pending_orders(self) -> list[str]:
        now = datetime.now(timezone.utc)
        async with self.session_factory() as session:
            stmt = select(OrderIndexRow.order_id).where(
                OrderIndexRow.status == "PENDING_PAYMENT",
                OrderIndexRow.expires_at.is_not(None),
                OrderIndexRow.expires_at <= now,
            )
            return list((await session.execute(stmt)).scalars().all())

    async def get_idempotency_response(self, key: str) -> dict[str, Any] | None:
        async with self.session_factory() as session:
            row = await session.get(BookingIdempotencyRow, key)
            return row.response if row else None

    async def save_idempotency_response(self, key: str, response: dict[str, Any]) -> None:
        async with self.session_factory() as session:
            existing = await session.get(BookingIdempotencyRow, key)
            if not existing:
                session.add(BookingIdempotencyRow(key=key, response=response))
                await session.commit()
