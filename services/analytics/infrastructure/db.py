"""PostgreSQL CQRS event log + projection tables adapter for analytics-service."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, Float, Integer, String, delete, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from analytics.domain.reducer import AnalyticsState, EventProjection, reduce_event, replay_events

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://eventhub:eventhub_secret@postgres-analytics:5432/analytics_db"
)
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True, pool_size=10, max_overflow=20)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


class RawDomainEventRow(Base):
    """Immutable log of all consumed events enabling deterministic full CQRS replay."""
    __tablename__ = "analytics_event_log"

    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    routing_key: Mapped[str] = mapped_column(String(120), nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True
    )


class EventProjectionRow(Base):
    __tablename__ = "event_projections"

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title_fr: Mapped[str] = mapped_column(String(200), default="")
    title_en: Mapped[str] = mapped_column(String(200), default="")
    city: Mapped[str] = mapped_column(String(80), default="")
    category: Mapped[str] = mapped_column(String(50), default="")
    price_mad: Mapped[float] = mapped_column(Float, default=0.0)
    total_capacity: Mapped[int] = mapped_column(Integer, default=0)
    available_seats: Mapped[int] = mapped_column(Integer, default=0)
    organizer_id: Mapped[str] = mapped_column(String(120), default="")
    organizer_name: Mapped[str] = mapped_column(String(160), default="")
    gross_revenue_mad: Mapped[float] = mapped_column(Float, default=0.0)
    refunded_mad: Mapped[float] = mapped_column(Float, default=0.0)
    seats_sold: Mapped[int] = mapped_column(Integer, default=0)
    seats_reserved_active: Mapped[int] = mapped_column(Integer, default=0)
    tickets_checked_in: Mapped[int] = mapped_column(Integer, default=0)
    orders_confirmed: Mapped[int] = mapped_column(Integer, default=0)
    orders_cancelled: Mapped[int] = mapped_column(Integer, default=0)
    orders_expired: Mapped[int] = mapped_column(Integer, default=0)
    orders_failed: Mapped[int] = mapped_column(Integer, default=0)


class ProjectionMetaRow(Base):
    __tablename__ = "projection_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


async def ingest_and_project(event_id: str, event_type: str, routing_key: str, data: dict[str, Any]) -> None:
    async with SessionLocal() as session:
        existing = await session.get(RawDomainEventRow, event_id)
        if existing:
            return
        session.add(
            RawDomainEventRow(
                event_id=event_id,
                event_type=event_type,
                routing_key=routing_key,
                data=data,
            )
        )
        await session.commit()
    # Rebuild read projection deterministically (fast & guaranteed consistent)
    await rebuild_projections()


async def rebuild_projections() -> dict[str, Any]:
    async with SessionLocal() as session:
        rows = (
            await session.execute(
                select(RawDomainEventRow).order_by(RawDomainEventRow.received_at.asc())
            )
        ).scalars().all()
        state: AnalyticsState = replay_events([(r.event_type, r.data) for r in rows])

        await session.execute(delete(EventProjectionRow))
        for p in state.events.values():
            session.add(
                EventProjectionRow(
                    event_id=p.event_id,
                    title_fr=p.title_fr,
                    title_en=p.title_en,
                    city=p.city,
                    category=p.category,
                    price_mad=p.price_mad,
                    total_capacity=p.total_capacity,
                    available_seats=p.available_seats,
                    organizer_id=p.organizer_id,
                    organizer_name=p.organizer_name,
                    gross_revenue_mad=p.gross_revenue_mad,
                    refunded_mad=p.refunded_mad,
                    seats_sold=p.seats_sold,
                    seats_reserved_active=p.seats_reserved_active,
                    tickets_checked_in=p.tickets_checked_in,
                    orders_confirmed=p.orders_confirmed,
                    orders_cancelled=p.orders_cancelled,
                    orders_expired=p.orders_expired,
                    orders_failed=p.orders_failed,
                )
            )
        now = datetime.now(timezone.utc)
        meta = await session.get(ProjectionMetaRow, "summary")
        meta_val = {
            "total_events_replayed": state.total_events_processed,
            "order_statuses": state.order_statuses,
            "last_replayed_at": now.isoformat(),
        }
        if meta is None:
            session.add(ProjectionMetaRow(key="summary", value=meta_val, updated_at=now))
        else:
            meta.value = meta_val
            meta.updated_at = now
        await session.commit()
        return meta_val


async def get_dashboard_data() -> dict[str, Any]:
    async with SessionLocal() as session:
        rows = (await session.execute(select(EventProjectionRow))).scalars().all()
        meta = await session.get(ProjectionMetaRow, "summary")

    events_list: list[dict[str, Any]] = []
    totals = {
        "gross_revenue_mad": 0.0,
        "refunded_mad": 0.0,
        "net_revenue_mad": 0.0,
        "seats_sold": 0,
        "seats_reserved_active": 0,
        "available_seats": 0,
        "total_capacity": 0,
        "tickets_checked_in": 0,
        "orders_confirmed": 0,
        "orders_cancelled": 0,
        "orders_expired": 0,
        "orders_failed": 0,
    }
    by_organizer: dict[str, dict[str, Any]] = {}

    for r in rows:
        ep = EventProjection(
            event_id=r.event_id,
            title_fr=r.title_fr,
            title_en=r.title_en,
            city=r.city,
            category=r.category,
            price_mad=r.price_mad,
            total_capacity=r.total_capacity,
            available_seats=r.available_seats,
            organizer_id=r.organizer_id,
            organizer_name=r.organizer_name,
            gross_revenue_mad=r.gross_revenue_mad,
            refunded_mad=r.refunded_mad,
            seats_sold=r.seats_sold,
            seats_reserved_active=r.seats_reserved_active,
            tickets_checked_in=r.tickets_checked_in,
            orders_confirmed=r.orders_confirmed,
            orders_cancelled=r.orders_cancelled,
            orders_expired=r.orders_expired,
            orders_failed=r.orders_failed,
        )
        d = ep.to_dict()
        events_list.append(d)
        totals["gross_revenue_mad"] += d["gross_revenue_mad"]
        totals["refunded_mad"] += d["refunded_mad"]
        totals["net_revenue_mad"] += d["net_revenue_mad"]
        totals["seats_sold"] += d["seats_sold"]
        totals["seats_reserved_active"] += d["seats_reserved_active"]
        totals["available_seats"] += d["available_seats"]
        totals["total_capacity"] += d["total_capacity"]
        totals["tickets_checked_in"] += d["tickets_checked_in"]
        totals["orders_confirmed"] += d["orders_confirmed"]
        totals["orders_cancelled"] += d["orders_cancelled"]
        totals["orders_expired"] += d["orders_expired"]
        totals["orders_failed"] += d["orders_failed"]

        org_key = r.organizer_name or r.organizer_id or "Unknown"
        if org_key not in by_organizer:
            by_organizer[org_key] = {
                "organizer_name": org_key,
                "events_count": 0,
                "seats_sold": 0,
                "net_revenue_mad": 0.0,
            }
        by_organizer[org_key]["events_count"] += 1
        by_organizer[org_key]["seats_sold"] += d["seats_sold"]
        by_organizer[org_key]["net_revenue_mad"] = round(
            by_organizer[org_key]["net_revenue_mad"] + d["net_revenue_mad"], 2
        )

    totals["gross_revenue_mad"] = round(totals["gross_revenue_mad"], 2)
    totals["refunded_mad"] = round(totals["refunded_mad"], 2)
    totals["net_revenue_mad"] = round(totals["net_revenue_mad"], 2)
    totals["occupancy_rate"] = (
        round((totals["seats_sold"] / totals["total_capacity"]) * 100.0, 1)
        if totals["total_capacity"] > 0
        else 0.0
    )
    totals["checkin_rate"] = (
        round((totals["tickets_checked_in"] / totals["seats_sold"]) * 100.0, 1)
        if totals["seats_sold"] > 0
        else 0.0
    )

    events_list.sort(key=lambda x: x["net_revenue_mad"], reverse=True)
    meta_val = meta.value if meta else {"total_events_replayed": 0, "order_statuses": {}, "last_replayed_at": None}

    return {
        "kpis": totals,
        "by_event": events_list,
        "by_organizer": list(by_organizer.values()),
        "order_statuses": meta_val.get("order_statuses", {}),
        "projection_meta": meta_val,
    }
