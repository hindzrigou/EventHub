"""PostgreSQL + Idempotency journal + Outbox adapter for payment-service."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, AsyncContextManager

from sqlalchemy import DateTime, Numeric, String, Text, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from payment.domain.models import PaymentStatus
from payment.domain.ports import PaymentRepositoryPort
from shared.outbox import OutboxMixin, build_event_envelope, postgres_advisory_lock
from shared.problem import ProblemError

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://eventhub:eventhub_secret@postgres-payment:5432/payment_db"
)
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True, pool_size=10, max_overflow=20)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


class PaymentRow(Base):
    __tablename__ = "payments"

    payment_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    amount_mad: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    refunded_mad: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"))
    currency: Mapped[str] = mapped_column(String(10), default="MAD")
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    provider_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class RefundRow(Base):
    __tablename__ = "refunds"

    refund_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    payment_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    order_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    amount_mad: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="MAD")
    idempotency_key: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class PaymentOutboxRow(OutboxMixin, Base):
    __tablename__ = "outbox_events"


def _row_to_dict(r: PaymentRow) -> dict[str, Any]:
    return {
        "payment_id": r.payment_id,
        "order_id": r.order_id,
        "user_id": r.user_id,
        "amount_mad": float(r.amount_mad),
        "refunded_mad": float(r.refunded_mad),
        "currency": r.currency,
        "status": r.status,
        "idempotency_key": r.idempotency_key,
        "provider_ref": r.provider_ref,
        "failure_reason": r.failure_reason,
        "created_at": r.created_at.isoformat(),
    }


class PostgresPaymentRepository(PaymentRepositoryPort):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession] = SessionLocal) -> None:
        self.session_factory = session_factory

    def idempotency_lock(self, key: str) -> AsyncContextManager[None]:
        return postgres_advisory_lock(self.session_factory, key)

    async def get_by_idempotency_key(self, key: str) -> dict[str, Any] | None:
        async with self.session_factory() as session:
            row = (
                await session.execute(
                    select(PaymentRow).where(PaymentRow.idempotency_key == key)
                )
            ).scalar_one_or_none()
            return _row_to_dict(row) if row else None

    async def save_payment_with_event(
        self,
        *,
        payment_data: dict[str, Any],
        event_type: str,
        routing_key: str,
        correlation_id: str = "",
    ) -> dict[str, Any]:
        async with self.session_factory() as session:
            row = PaymentRow(
                payment_id=payment_data["payment_id"],
                order_id=payment_data["order_id"],
                user_id=payment_data["user_id"],
                amount_mad=Decimal(str(payment_data["amount_mad"])),
                refunded_mad=Decimal("0.00"),
                currency="MAD",
                status=payment_data["status"],
                idempotency_key=payment_data["idempotency_key"],
                provider_ref=payment_data.get("provider_ref"),
                failure_reason=payment_data.get("failure_reason"),
            )
            session.add(row)
            env = build_event_envelope(
                event_type=event_type,
                aggregate_type="Payment",
                aggregate_id=row.payment_id,
                data=_row_to_dict(row) if row.created_at else {
                    **payment_data,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                },
                correlation_id=correlation_id,
            )
            session.add(
                PaymentOutboxRow(
                    routing_key=routing_key,
                    event_type=event_type,
                    payload=env,
                )
            )
            await session.commit()
            await session.refresh(row)
            return _row_to_dict(row)

    async def record_refund_with_event(
        self,
        *,
        order_id: str,
        payment_id: str,
        amount_mad: float,
        idempotency_key: str,
        reason: str,
        correlation_id: str = "",
    ) -> dict[str, Any]:
        async with self.session_factory() as session:
            existing = (
                await session.execute(
                    select(RefundRow).where(RefundRow.idempotency_key == idempotency_key)
                )
            ).scalar_one_or_none()
            if existing:
                return {
                    "refund_id": existing.refund_id,
                    "payment_id": existing.payment_id,
                    "order_id": existing.order_id,
                    "amount_mad": float(existing.amount_mad),
                    "currency": "MAD",
                    "status": "REFUNDED",
                }

            pay = (
                await session.execute(
                    select(PaymentRow).where(PaymentRow.payment_id == payment_id).with_for_update()
                )
            ).scalar_one_or_none()
            if not pay:
                raise ProblemError(404, "Payment Not Found", f"Payment '{payment_id}' not found.")

            refund_dec = Decimal(str(amount_mad))
            pay.refunded_mad = min(pay.amount_mad, pay.refunded_mad + refund_dec)
            pay.status = (
                PaymentStatus.REFUNDED.value
                if pay.refunded_mad >= pay.amount_mad
                else PaymentStatus.PARTIALLY_REFUNDED.value
            )

            refund_id = f"ref_{uuid.uuid4().hex[:14]}"
            refund = RefundRow(
                refund_id=refund_id,
                payment_id=payment_id,
                order_id=order_id,
                amount_mad=refund_dec,
                currency="MAD",
                idempotency_key=idempotency_key,
                reason=reason,
            )
            session.add(refund)
            env = build_event_envelope(
                event_type="PaymentRefunded",
                aggregate_type="Payment",
                aggregate_id=payment_id,
                data={
                    "refund_id": refund_id,
                    "payment_id": payment_id,
                    "order_id": order_id,
                    "user_id": pay.user_id,
                    "amount_mad": float(refund_dec),
                    "currency": "MAD",
                    "status": pay.status,
                    "reason": reason,
                },
                correlation_id=correlation_id,
            )
            session.add(
                PaymentOutboxRow(
                    routing_key="payment.refunded",
                    event_type="PaymentRefunded",
                    payload=env,
                )
            )
            await session.commit()
            return {
                "refund_id": refund_id,
                "payment_id": payment_id,
                "order_id": order_id,
                "amount_mad": float(refund_dec),
                "currency": "MAD",
                "status": pay.status,
            }

    async def list_payments(self, user_id: str | None = None) -> list[dict[str, Any]]:
        async with self.session_factory() as session:
            stmt = select(PaymentRow).order_by(PaymentRow.created_at.desc()).limit(100)
            if user_id:
                stmt = stmt.where(PaymentRow.user_id == user_id)
            rows = (await session.execute(stmt)).scalars().all()
            return [_row_to_dict(r) for r in rows]
