"""FastAPI HTTP adapter & background TTL worker for booking-service."""
from __future__ import annotations

import asyncio
import logging
import os
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, Query, Request
from pydantic import BaseModel, Field

from booking.application.use_cases import BookingUseCases
from booking.infrastructure.clients import HttpCatalogClient, HttpPaymentClient
from booking.infrastructure.db import Base, BookingOutboxRow, PostgresOrderEventStore, SessionLocal, engine
from shared.messaging import RabbitMQClient
from shared.observability import setup_observability
from shared.outbox import run_outbox_relay
from shared.problem import install_problem_handlers
from shared.security import UserClaims, require_user

SERVICE_NAME = os.getenv("SERVICE_NAME", "booking-service")
logger = logging.getLogger(SERVICE_NAME)

mq = RabbitMQClient(service_name=SERVICE_NAME)
store = PostgresOrderEventStore(SessionLocal)
catalog_client = HttpCatalogClient()
payment_client = HttpPaymentClient()
use_cases = BookingUseCases(store, catalog_client, payment_client)


class CreateOrderRequest(BaseModel):
    event_id: str
    quantity: int = Field(..., ge=1, le=20)
    locale: str = Field(default="fr", pattern="^(fr|en)$")


class PayOrderRequest(BaseModel):
    simulation_mode: str = Field(default="success", pattern="^(success|declined|timeout|outage)$")


async def _ttl_expiration_worker(stop_event: asyncio.Event) -> None:
    """Periodically scans for expired PENDING_PAYMENT orders and triggers compensation."""
    while not stop_event.is_set():
        try:
            expired_ids = await store.find_expired_pending_orders()
            for oid in expired_ids:
                await use_cases.expire_order(oid)
        except Exception as exc:
            logger.warning("TTL expiration worker error: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=15.0)
        except asyncio.TimeoutError:
            pass


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await mq.connect()
    stop_event = asyncio.Event()
    relay_task = asyncio.create_task(run_outbox_relay(SessionLocal, BookingOutboxRow, mq, stop_event))
    ttl_task = asyncio.create_task(_ttl_expiration_worker(stop_event))
    yield
    stop_event.set()
    relay_task.cancel()
    ttl_task.cancel()
    await mq.close()
    await engine.dispose()


app = FastAPI(title="EventHub Booking Service", version="1.0.0", lifespan=lifespan)
install_problem_handlers(app)
setup_observability(app, SERVICE_NAME)


@app.get("/health/live")
async def health_live() -> dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/health/ready")
async def health_ready() -> dict[str, str]:
    return {"status": "ready", "service": SERVICE_NAME}


@app.post("/api/v1/orders", status_code=201)
async def create_order(
    payload: CreateOrderRequest,
    request: Request,
    user: UserClaims = Depends(require_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    return await use_cases.create_order(
        user=user,
        event_id=payload.event_id,
        quantity=payload.quantity,
        locale=payload.locale,
        idempotency_key=idempotency_key,
        correlation_id=getattr(request.state, "correlation_id", ""),
    )


@app.get("/api/v1/orders")
async def list_orders(
    all: bool = Query(default=False),
    user: UserClaims = Depends(require_user),
) -> list[dict[str, Any]]:
    return await use_cases.list_orders(user, all_orders=all)


@app.get("/api/v1/orders/{order_id}")
async def get_order(order_id: str, user: UserClaims = Depends(require_user)) -> dict[str, Any]:
    return await use_cases.get_order(order_id, user)


@app.get("/api/v1/orders/{order_id}/cancellation-preview")
async def cancellation_preview(
    order_id: str, user: UserClaims = Depends(require_user)
) -> dict[str, Any]:
    return await use_cases.preview_cancellation(order_id, user)


@app.post("/api/v1/orders/{order_id}/pay")
async def pay_order(
    order_id: str,
    payload: PayOrderRequest,
    request: Request,
    user: UserClaims = Depends(require_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    key = idempotency_key or f"auto-pay-{order_id}-{uuid.uuid4().hex}"
    return await use_cases.pay_order(
        order_id=order_id,
        user=user,
        idempotency_key=key,
        simulation_mode=payload.simulation_mode,
        correlation_id=getattr(request.state, "correlation_id", ""),
    )


@app.post("/api/v1/orders/{order_id}/cancel")
async def cancel_order(
    order_id: str,
    request: Request,
    user: UserClaims = Depends(require_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    key = idempotency_key or f"auto-cancel-{order_id}"
    return await use_cases.cancel_order(
        order_id=order_id,
        user=user,
        idempotency_key=key,
        correlation_id=getattr(request.state, "correlation_id", ""),
    )
