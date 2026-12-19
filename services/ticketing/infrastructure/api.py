"""FastAPI HTTP & RabbitMQ consumer adapter for ticketing-service."""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Query, Response
from pydantic import BaseModel

from shared.messaging import RabbitMQClient
from shared.observability import setup_observability
from shared.outbox import run_outbox_relay
from shared.problem import install_problem_handlers
from shared.security import UserClaims, require_roles, require_user
from ticketing.application.use_cases import TicketingUseCases
from ticketing.infrastructure.db import (
    Base,
    PostgresTicketEventStore,
    SessionLocal,
    TicketingOutboxRow,
    engine,
)
from ticketing.infrastructure.minio_storage import MinIOTicketStorageAdapter

SERVICE_NAME = os.getenv("SERVICE_NAME", "ticketing-service")
mq = RabbitMQClient(service_name=SERVICE_NAME)
store = PostgresTicketEventStore(SessionLocal)
storage = MinIOTicketStorageAdapter()
use_cases = TicketingUseCases(store, storage)


class CheckInRequest(BaseModel):
    ticket_code: str


async def _handle_event(routing_key: str, envelope: dict[str, Any]) -> None:
    event_id = str(envelope.get("event_id", ""))
    data = envelope.get("data") or {}
    if routing_key == "order.confirmed":
        await use_cases.handle_order_confirmed(event_id, data)
    elif routing_key == "order.cancelled":
        await use_cases.handle_order_cancelled(event_id, data)
    elif routing_key == "ticket.assets_ready":
        await use_cases.handle_assets_ready(event_id, data)


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await mq.connect()
    await mq.start_consumer(
        queue_name="ticketing.events",
        binding_keys=["order.confirmed", "order.cancelled", "ticket.assets_ready"],
        handler=_handle_event,
    )
    stop_event = asyncio.Event()
    relay_task = asyncio.create_task(run_outbox_relay(SessionLocal, TicketingOutboxRow, mq, stop_event))
    yield
    stop_event.set()
    relay_task.cancel()
    await mq.close()
    await engine.dispose()


app = FastAPI(title="EventHub Ticketing Service", version="1.0.0", lifespan=lifespan)
install_problem_handlers(app)
setup_observability(app, SERVICE_NAME)


@app.get("/health/live")
async def health_live() -> dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/health/ready")
async def health_ready() -> dict[str, str]:
    return {"status": "ready", "service": SERVICE_NAME}


@app.get("/api/v1/tickets")
async def list_tickets(
    all: bool = Query(default=False),
    event_id: str | None = Query(default=None),
    user: UserClaims = Depends(require_user),
) -> list[dict[str, Any]]:
    return await use_cases.list_tickets(user, all_tickets=all, event_id=event_id)


@app.post("/api/v1/tickets/check-in")
async def check_in_ticket(
    payload: CheckInRequest,
    user: UserClaims = Depends(require_roles("organizer", "admin")),
) -> dict[str, Any]:
    return await use_cases.check_in(payload.ticket_code, user)


@app.get("/api/v1/tickets/{ticket_id}/pdf")
async def download_ticket_pdf(
    ticket_id: str,
    user: UserClaims = Depends(require_user),
) -> Response:
    data, content_type, filename = await use_cases.download_asset(ticket_id, "pdf", user)
    return Response(
        content=data,
        media_type=content_type or "application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/v1/tickets/{ticket_id}/qr")
async def download_ticket_qr(
    ticket_id: str,
    user: UserClaims = Depends(require_user),
) -> Response:
    data, content_type, filename = await use_cases.download_asset(ticket_id, "qr", user)
    return Response(
        content=data,
        media_type=content_type or "image/png",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )
