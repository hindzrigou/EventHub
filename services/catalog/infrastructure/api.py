"""FastAPI HTTP adapter for catalog-service."""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

from fastapi import Depends, FastAPI, File, Query, Response, UploadFile
from pydantic import BaseModel, Field

from catalog.application.use_cases import CatalogUseCases
from catalog.infrastructure.db import Base, CatalogOutboxRow, PostgresEventRepository, SessionLocal, engine
from catalog.infrastructure.minio_storage import MinIOStorageAdapter
from catalog.infrastructure.seed import seed_catalog_events
from shared.messaging import RabbitMQClient
from shared.observability import setup_observability
from shared.outbox import run_outbox_relay
from shared.problem import install_problem_handlers
from shared.security import UserClaims, require_roles

SERVICE_NAME = os.getenv("SERVICE_NAME", "catalog-service")
mq = RabbitMQClient(service_name=SERVICE_NAME)
repo = PostgresEventRepository(SessionLocal)
storage = MinIOStorageAdapter()
use_cases = CatalogUseCases(repo, storage)


class EventCreateRequest(BaseModel):
    title_fr: str = Field(..., min_length=3, max_length=200)
    title_en: str = Field(..., min_length=3, max_length=200)
    description_fr: str = Field(..., min_length=10)
    description_en: str = Field(..., min_length=10)
    category: str = Field(..., min_length=2, max_length=50)
    city: str = Field(..., min_length=2, max_length=80)
    venue: str = Field(..., min_length=2, max_length=160)
    starts_at: datetime
    ends_at: datetime | None = None
    price_mad: float = Field(..., ge=0)
    total_capacity: int = Field(..., gt=0)
    status: str = Field(default="PUBLISHED", pattern="^(DRAFT|PUBLISHED|ARCHIVED)$")
    image_url: str | None = None
    featured: bool = False


class EventUpdateRequest(BaseModel):
    title_fr: str | None = None
    title_en: str | None = None
    description_fr: str | None = None
    description_en: str | None = None
    category: str | None = None
    city: str | None = None
    venue: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    price_mad: float | None = Field(default=None, ge=0)
    total_capacity: int | None = Field(default=None, gt=0)
    status: str | None = Field(default=None, pattern="^(DRAFT|PUBLISHED|ARCHIVED)$")
    image_url: str | None = None
    featured: bool | None = None


class StockActionRequest(BaseModel):
    quantity: int = Field(..., gt=0)
    reservation_ref: str = Field(..., min_length=3)


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await seed_catalog_events(SessionLocal)
    await mq.connect()
    stop_event = asyncio.Event()
    relay_task = asyncio.create_task(run_outbox_relay(SessionLocal, CatalogOutboxRow, mq, stop_event))
    yield
    stop_event.set()
    relay_task.cancel()
    await mq.close()
    await engine.dispose()


app = FastAPI(title="EventHub Catalog Service", version="1.0.0", lifespan=lifespan)
install_problem_handlers(app)
setup_observability(app, SERVICE_NAME)


@app.get("/health/live")
async def health_live() -> dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/health/ready")
async def health_ready() -> dict[str, str]:
    return {"status": "ready", "service": SERVICE_NAME}


@app.get("/api/v1/events")
async def list_events(
    q: str | None = None,
    category: str | None = None,
    city: str | None = None,
    available_only: bool = False,
    min_price: float | None = None,
    max_price: float | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    status: str = "PUBLISHED",
    organizer_id: str | None = None,
    featured: bool | None = None,
    sort: str = "date_asc",
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=100),
) -> dict[str, Any]:
    return await use_cases.list_events(
        q=q,
        category=category,
        city=city,
        available_only=available_only,
        min_price=min_price,
        max_price=max_price,
        date_from=date_from,
        date_to=date_to,
        status=status,
        organizer_id=organizer_id,
        featured=featured,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@app.get("/api/v1/events/{event_id}")
async def get_event(event_id: str) -> dict[str, Any]:
    event = await use_cases.get_event(event_id)
    return event.to_dict()


@app.post("/api/v1/events", status_code=201)
async def create_event(
    payload: EventCreateRequest,
    user: UserClaims = Depends(require_roles("organizer", "admin")),
) -> dict[str, Any]:
    event = await use_cases.create_event(
        payload.model_dump(),
        organizer_id=user.sub,
        organizer_name=user.name or user.username,
    )
    return event.to_dict()


@app.put("/api/v1/events/{event_id}")
async def update_event(
    event_id: str,
    payload: EventUpdateRequest,
    _: UserClaims = Depends(require_roles("organizer", "admin")),
) -> dict[str, Any]:
    event = await use_cases.update_event(event_id, payload.model_dump(exclude_unset=True))
    return event.to_dict()


@app.delete("/api/v1/events/{event_id}", status_code=204, response_class=Response)
async def delete_event(
    event_id: str,
    _: UserClaims = Depends(require_roles("organizer", "admin")),
) -> Response:
    await use_cases.delete_event(event_id)
    return Response(status_code=204)


@app.post("/api/v1/events/{event_id}/image")
async def upload_event_image(
    event_id: str,
    file: UploadFile = File(...),
    _: UserClaims = Depends(require_roles("organizer", "admin")),
) -> dict[str, Any]:
    content = await file.read()
    event = await use_cases.upload_cover(
        event_id,
        file.filename or "cover.jpg",
        content,
        file.content_type or "image/jpeg",
    )
    return event.to_dict()


# Internal endpoints used by booking-service (not routed publicly by the gateway)
@app.post("/internal/events/{event_id}/reserve")
async def internal_reserve_seats(event_id: str, payload: StockActionRequest) -> dict[str, Any]:
    event = await use_cases.reserve_seats(event_id, payload.quantity, payload.reservation_ref)
    return event.to_dict()


@app.post("/internal/events/{event_id}/release")
async def internal_release_seats(event_id: str, payload: StockActionRequest) -> dict[str, Any]:
    event = await use_cases.release_seats(event_id, payload.quantity, payload.reservation_ref)
    return event.to_dict()
