"""PostgreSQL + SQLAlchemy async adapter for catalog-service (with Outbox & strict stock locking)."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Integer,
    Numeric,
    String,
    Text,
    func,
    or_,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from catalog.domain.models import Event, EventStatus
from catalog.domain.ports import EventRepositoryPort
from shared.outbox import OutboxMixin, build_event_envelope
from shared.problem import ProblemError

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://eventhub:eventhub_secret@postgres-catalog:5432/catalog_db"
)

engine = create_async_engine(DATABASE_URL, pool_pre_ping=True, pool_size=10, max_overflow=20)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


class EventRow(Base):
    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    title_fr: Mapped[str] = mapped_column(String(200), nullable=False)
    title_en: Mapped[str] = mapped_column(String(200), nullable=False)
    description_fr: Mapped[str] = mapped_column(Text, nullable=False)
    description_en: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    venue: Mapped[str] = mapped_column(String(160), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    price_mad: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    total_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    available_seats: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT", index=True)
    organizer_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    organizer_name: Mapped[str] = mapped_column(String(160), nullable=False)
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    featured: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class CatalogOutboxRow(OutboxMixin, Base):
    __tablename__ = "outbox_events"


class StockMovementRow(Base):
    __tablename__ = "stock_movements"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    event_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    reservation_ref: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(20), nullable=False)  # RESERVE | RELEASE
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


def _to_domain(row: EventRow) -> Event:
    return Event(
        id=row.id,
        title_fr=row.title_fr,
        title_en=row.title_en,
        description_fr=row.description_fr,
        description_en=row.description_en,
        category=row.category,
        city=row.city,
        venue=row.venue,
        starts_at=row.starts_at,
        ends_at=row.ends_at,
        price_mad=Decimal(row.price_mad),
        total_capacity=row.total_capacity,
        available_seats=row.available_seats,
        status=EventStatus(row.status),
        organizer_id=row.organizer_id,
        organizer_name=row.organizer_name,
        image_url=row.image_url,
        featured=row.featured,
        version=row.version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class PostgresEventRepository(EventRepositoryPort):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession] = SessionLocal) -> None:
        self.session_factory = session_factory

    async def list_events(
        self,
        *,
        q: str | None = None,
        category: str | None = None,
        city: str | None = None,
        available_only: bool = False,
        min_price: float | None = None,
        max_price: float | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        status: str | None = "PUBLISHED",
        organizer_id: str | None = None,
        featured: bool | None = None,
        sort: str = "date_asc",
        page: int = 1,
        page_size: int = 12,
    ) -> tuple[list[Event], int]:
        async with self.session_factory() as session:
            stmt = select(EventRow)
            count_stmt = select(func.count(EventRow.id))
            filters = []
            if status and status != "ALL":
                filters.append(EventRow.status == status)
            if category:
                filters.append(EventRow.category == category)
            if city:
                filters.append(func.lower(EventRow.city) == city.lower())
            if available_only:
                filters.append(EventRow.available_seats > 0)
            if min_price is not None:
                filters.append(EventRow.price_mad >= Decimal(str(min_price)))
            if max_price is not None:
                filters.append(EventRow.price_mad <= Decimal(str(max_price)))
            if date_from is not None:
                filters.append(EventRow.starts_at >= date_from)
            if date_to is not None:
                filters.append(EventRow.starts_at <= date_to)
            if organizer_id:
                filters.append(EventRow.organizer_id == organizer_id)
            if featured is not None:
                filters.append(EventRow.featured == featured)
            if q:
                pattern = f"%{q.strip()}%"
                filters.append(
                    or_(
                        EventRow.title_fr.ilike(pattern),
                        EventRow.title_en.ilike(pattern),
                        EventRow.description_fr.ilike(pattern),
                        EventRow.description_en.ilike(pattern),
                        EventRow.city.ilike(pattern),
                        EventRow.venue.ilike(pattern),
                    )
                )
            if filters:
                stmt = stmt.where(*filters)
                count_stmt = count_stmt.where(*filters)

            if sort == "price_asc":
                stmt = stmt.order_by(EventRow.price_mad.asc())
            elif sort == "price_desc":
                stmt = stmt.order_by(EventRow.price_mad.desc())
            elif sort == "date_desc":
                stmt = stmt.order_by(EventRow.starts_at.desc())
            elif sort == "popular":
                stmt = stmt.order_by((EventRow.total_capacity - EventRow.available_seats).desc())
            else:
                stmt = stmt.order_by(EventRow.starts_at.asc())

            total = int((await session.execute(count_stmt)).scalar() or 0)
            stmt = stmt.offset((page - 1) * page_size).limit(page_size)
            rows = (await session.execute(stmt)).scalars().all()
            return [_to_domain(r) for r in rows], total

    async def get_by_id(self, event_id: str) -> Event | None:
        async with self.session_factory() as session:
            row = await session.get(EventRow, event_id)
            return _to_domain(row) if row else None

    async def create(self, data: dict[str, Any]) -> Event:
        async with self.session_factory() as session:
            event_id = data.get("id") or str(uuid.uuid4())
            row = EventRow(
                id=event_id,
                title_fr=data["title_fr"],
                title_en=data["title_en"],
                description_fr=data["description_fr"],
                description_en=data["description_en"],
                category=data["category"],
                city=data["city"],
                venue=data["venue"],
                starts_at=data["starts_at"],
                ends_at=data.get("ends_at"),
                price_mad=Decimal(str(data["price_mad"])),
                total_capacity=int(data["total_capacity"]),
                available_seats=int(data.get("available_seats", data["total_capacity"])),
                status=data.get("status", "DRAFT"),
                organizer_id=data["organizer_id"],
                organizer_name=data["organizer_name"],
                image_url=data.get("image_url"),
                featured=bool(data.get("featured", False)),
                version=1,
            )
            session.add(row)
            env = build_event_envelope(
                event_type="EventCreated",
                aggregate_type="Event",
                aggregate_id=row.id,
                data={
                    "event_id": row.id,
                    "title_fr": row.title_fr,
                    "title_en": row.title_en,
                    "city": row.city,
                    "category": row.category,
                    "price_mad": float(row.price_mad),
                    "total_capacity": row.total_capacity,
                    "available_seats": row.available_seats,
                    "organizer_id": row.organizer_id,
                    "organizer_name": row.organizer_name,
                    "status": row.status,
                },
            )
            session.add(
                CatalogOutboxRow(
                    routing_key="event.created",
                    event_type="EventCreated",
                    payload=env,
                )
            )
            await session.commit()
            await session.refresh(row)
            return _to_domain(row)

    async def update(self, event_id: str, data: dict[str, Any]) -> Event | None:
        async with self.session_factory() as session:
            row = (
                await session.execute(
                    select(EventRow).where(EventRow.id == event_id).with_for_update()
                )
            ).scalar_one_or_none()
            if not row:
                return None

            if "total_capacity" in data and data["total_capacity"] is not None:
                sold = row.total_capacity - row.available_seats
                new_cap = int(data["total_capacity"])
                if new_cap < sold:
                    raise ProblemError(
                        status=409,
                        title="Capacity Conflict",
                        detail=f"Cannot reduce capacity below already sold/reserved seats ({sold}).",
                        type_uri="https://eventhub.ma/problems/capacity-conflict",
                    )
                row.total_capacity = new_cap
                row.available_seats = new_cap - sold

            for field in (
                "title_fr",
                "title_en",
                "description_fr",
                "description_en",
                "category",
                "city",
                "venue",
                "starts_at",
                "ends_at",
                "status",
                "image_url",
                "featured",
            ):
                if field in data and data[field] is not None:
                    setattr(row, field, data[field])

            if "price_mad" in data and data["price_mad"] is not None:
                row.price_mad = Decimal(str(data["price_mad"]))

            row.version += 1
            row.updated_at = datetime.now(timezone.utc)

            env = build_event_envelope(
                event_type="EventUpdated",
                aggregate_type="Event",
                aggregate_id=row.id,
                data={
                    "event_id": row.id,
                    "title_fr": row.title_fr,
                    "title_en": row.title_en,
                    "city": row.city,
                    "category": row.category,
                    "price_mad": float(row.price_mad),
                    "total_capacity": row.total_capacity,
                    "available_seats": row.available_seats,
                    "organizer_id": row.organizer_id,
                    "organizer_name": row.organizer_name,
                    "status": row.status,
                },
            )
            session.add(
                CatalogOutboxRow(
                    routing_key="event.updated",
                    event_type="EventUpdated",
                    payload=env,
                )
            )
            await session.commit()
            await session.refresh(row)
            return _to_domain(row)

    async def delete(self, event_id: str) -> bool:
        async with self.session_factory() as session:
            row = await session.get(EventRow, event_id)
            if not row:
                return False
            await session.delete(row)
            await session.commit()
            return True

    async def reserve_seats_atomic(self, event_id: str, quantity: int, reservation_ref: str) -> Event:
        """Strictly serialized with SELECT ... FOR UPDATE to guarantee zero overselling."""
        async with self.session_factory() as session:
            # Idempotency check for the same reservation_ref
            existing = (
                await session.execute(
                    select(StockMovementRow).where(
                        StockMovementRow.event_id == event_id,
                        StockMovementRow.reservation_ref == reservation_ref,
                        StockMovementRow.action == "RESERVE",
                    )
                )
            ).scalar_one_or_none()
            row = (
                await session.execute(
                    select(EventRow).where(EventRow.id == event_id).with_for_update()
                )
            ).scalar_one_or_none()
            if not row:
                raise ProblemError(
                    status=404,
                    title="Event Not Found",
                    detail=f"Event '{event_id}' does not exist.",
                    type_uri="https://eventhub.ma/problems/event-not-found",
                )
            if existing:
                return _to_domain(row)
            if row.status != EventStatus.PUBLISHED.value:
                raise ProblemError(
                    status=409,
                    title="Event Not Available",
                    detail="This event is not open for booking.",
                    type_uri="https://eventhub.ma/problems/event-not-bookable",
                )
            if row.available_seats < quantity:
                raise ProblemError(
                    status=409,
                    title="Insufficient Stock",
                    detail=f"Only {row.available_seats} seat(s) left for this event.",
                    type_uri="https://eventhub.ma/problems/insufficient-stock",
                    extra={"available_seats": row.available_seats, "requested": quantity},
                )
            row.available_seats -= quantity
            row.version += 1
            row.updated_at = datetime.now(timezone.utc)
            session.add(
                StockMovementRow(
                    event_id=event_id,
                    reservation_ref=reservation_ref,
                    action="RESERVE",
                    quantity=quantity,
                )
            )
            env = build_event_envelope(
                event_type="StockReserved",
                aggregate_type="Event",
                aggregate_id=row.id,
                data={
                    "event_id": row.id,
                    "reservation_ref": reservation_ref,
                    "quantity": quantity,
                    "available_seats": row.available_seats,
                    "total_capacity": row.total_capacity,
                },
            )
            session.add(
                CatalogOutboxRow(
                    routing_key="event.stock_reserved",
                    event_type="StockReserved",
                    payload=env,
                )
            )
            await session.commit()
            await session.refresh(row)
            return _to_domain(row)

    async def release_seats_atomic(self, event_id: str, quantity: int, reservation_ref: str) -> Event:
        async with self.session_factory() as session:
            existing = (
                await session.execute(
                    select(StockMovementRow).where(
                        StockMovementRow.event_id == event_id,
                        StockMovementRow.reservation_ref == reservation_ref,
                        StockMovementRow.action == "RELEASE",
                    )
                )
            ).scalar_one_or_none()
            row = (
                await session.execute(
                    select(EventRow).where(EventRow.id == event_id).with_for_update()
                )
            ).scalar_one_or_none()
            if not row:
                raise ProblemError(
                    status=404,
                    title="Event Not Found",
                    detail=f"Event '{event_id}' does not exist.",
                    type_uri="https://eventhub.ma/problems/event-not-found",
                )
            if existing:
                return _to_domain(row)
            row.available_seats = min(row.total_capacity, row.available_seats + quantity)
            row.version += 1
            row.updated_at = datetime.now(timezone.utc)
            session.add(
                StockMovementRow(
                    event_id=event_id,
                    reservation_ref=reservation_ref,
                    action="RELEASE",
                    quantity=quantity,
                )
            )
            env = build_event_envelope(
                event_type="StockReleased",
                aggregate_type="Event",
                aggregate_id=row.id,
                data={
                    "event_id": row.id,
                    "reservation_ref": reservation_ref,
                    "quantity": quantity,
                    "available_seats": row.available_seats,
                    "total_capacity": row.total_capacity,
                },
            )
            session.add(
                CatalogOutboxRow(
                    routing_key="event.stock_released",
                    event_type="StockReleased",
                    payload=env,
                )
            )
            await session.commit()
            await session.refresh(row)
            return _to_domain(row)
