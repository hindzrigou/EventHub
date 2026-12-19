"""FastAPI HTTP adapter for payment-service."""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, Request
from pydantic import BaseModel, Field

from payment.application.use_cases import PaymentUseCases
from payment.infrastructure.db import Base, PaymentOutboxRow, PostgresPaymentRepository, SessionLocal, engine
from shared.messaging import RabbitMQClient
from shared.observability import setup_observability
from shared.outbox import run_outbox_relay
from shared.problem import install_problem_handlers
from shared.security import UserClaims, require_user

SERVICE_NAME = os.getenv("SERVICE_NAME", "payment-service")
mq = RabbitMQClient(service_name=SERVICE_NAME)
repo = PostgresPaymentRepository(SessionLocal)
use_cases = PaymentUseCases(repo)


class ChargeRequest(BaseModel):
    order_id: str
    user_id: str
    amount_mad: float = Field(..., gt=0)
    currency: str = "MAD"
    simulation_mode: str = Field(default="success", pattern="^(success|declined|timeout|outage)$")


class RefundRequest(BaseModel):
    order_id: str
    payment_id: str
    amount_mad: float = Field(..., gt=0)
    currency: str = "MAD"
    reason: str = "Customer cancellation"


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await mq.connect()
    stop_event = asyncio.Event()
    relay_task = asyncio.create_task(run_outbox_relay(SessionLocal, PaymentOutboxRow, mq, stop_event))
    yield
    stop_event.set()
    relay_task.cancel()
    await mq.close()
    await engine.dispose()


app = FastAPI(title="EventHub Payment Service", version="1.0.0", lifespan=lifespan)
install_problem_handlers(app)
setup_observability(app, SERVICE_NAME)


@app.get("/health/live")
async def health_live() -> dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/health/ready")
async def health_ready() -> dict[str, str]:
    return {"status": "ready", "service": SERVICE_NAME}


@app.get("/api/v1/payments")
async def list_payments(user: UserClaims = Depends(require_user)) -> list[dict[str, Any]]:
    if user.has_any_role({"admin"}):
        return await use_cases.list_payments()
    return await use_cases.list_payments(user_id=user.sub)


@app.post("/internal/payments/charge")
async def internal_charge(
    payload: ChargeRequest,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
) -> dict[str, Any]:
    return await use_cases.charge(
        order_id=payload.order_id,
        user_id=payload.user_id,
        amount_mad=payload.amount_mad,
        idempotency_key=idempotency_key,
        simulation_mode=payload.simulation_mode,
        correlation_id=getattr(request.state, "correlation_id", ""),
    )


@app.post("/internal/payments/refund")
async def internal_refund(
    payload: RefundRequest,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
) -> dict[str, Any]:
    return await use_cases.refund(
        order_id=payload.order_id,
        payment_id=payload.payment_id,
        amount_mad=payload.amount_mad,
        idempotency_key=idempotency_key,
        reason=payload.reason,
        correlation_id=getattr(request.state, "correlation_id", ""),
    )
