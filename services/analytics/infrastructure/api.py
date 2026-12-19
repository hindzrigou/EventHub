"""FastAPI HTTP & RabbitMQ consumer adapter for analytics-service (CQRS + RED/SLOs)."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import Depends, FastAPI

from analytics.infrastructure.db import (
    Base,
    engine,
    get_dashboard_data,
    ingest_and_project,
    rebuild_projections,
)
from shared.messaging import RabbitMQClient
from shared.observability import setup_observability
from shared.problem import install_problem_handlers
from shared.security import UserClaims, require_roles

SERVICE_NAME = os.getenv("SERVICE_NAME", "analytics-service")
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://prometheus:9090").rstrip("/")
mq = RabbitMQClient(service_name=SERVICE_NAME)


async def _handle_any_event(routing_key: str, envelope: dict[str, Any]) -> None:
    event_id = str(envelope.get("event_id", ""))
    event_type = str(envelope.get("event_type", routing_key))
    data = envelope.get("data") or {}
    if event_id:
        await ingest_and_project(event_id, event_type, routing_key, data)


async def _prom_query(query: str, default: float = 0.0) -> float:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(f"{PROMETHEUS_URL}/api/v1/query", params={"query": query})
            if r.status_code != 200:
                return default
            result = r.json().get("data", {}).get("result", [])
            if not result:
                return default
            val = float(result[0]["value"][1])
            return default if val != val else round(val, 2)  # NaN guard
    except Exception:
        return default


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await mq.connect()
    await mq.start_consumer(
        queue_name="analytics.events",
        binding_keys=["#"],
        handler=_handle_any_event,
    )
    yield
    await mq.close()
    await engine.dispose()


app = FastAPI(title="EventHub Analytics Service (CQRS)", version="1.0.0", lifespan=lifespan)
install_problem_handlers(app)
setup_observability(app, SERVICE_NAME)


@app.get("/health/live")
async def health_live() -> dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/health/ready")
async def health_ready() -> dict[str, str]:
    return {"status": "ready", "service": SERVICE_NAME}


@app.get("/api/v1/analytics/dashboard")
async def dashboard(_: UserClaims = Depends(require_roles("organizer", "admin"))) -> dict[str, Any]:
    data = await get_dashboard_data()
    booking_success = await _prom_query(
        '(sum(rate(http_requests_total{service="booking-service",status!~"5.."}[15m])) / '
        'clamp_min(sum(rate(http_requests_total{service="booking-service"}[15m])), 0.0001)) * 100',
        default=100.0,
    )
    booking_p95_ms = await _prom_query(
        'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{service="booking-service"}[15m])) by (le)) * 1000',
        default=0.0,
    )
    payment_p95_ms = await _prom_query(
        'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{service="payment-service"}[15m])) by (le)) * 1000',
        default=0.0,
    )
    dlq_count = await _prom_query('sum(rabbitmq_queue_messages{queue=~".*dlq.*"})', default=0.0)
    total_rps = await _prom_query('sum(rate(http_requests_total[5m]))', default=0.0)
    error_rps = await _prom_query('sum(rate(http_requests_total{status=~"5.."}[5m]))', default=0.0)

    data["slos"] = [
        {
            "id": "booking_success_rate",
            "label_fr": "Taux de succès réservations",
            "label_en": "Booking Success Rate",
            "target": "≥ 99.5 %",
            "value": booking_success,
            "unit": "%",
            "healthy": booking_success >= 99.5,
        },
        {
            "id": "booking_p95_latency",
            "label_fr": "Latence p95 réservation",
            "label_en": "Booking p95 Latency",
            "target": "< 500 ms",
            "value": booking_p95_ms,
            "unit": "ms",
            "healthy": booking_p95_ms < 500.0,
        },
        {
            "id": "payment_p95_latency",
            "label_fr": "Latence p95 paiement",
            "label_en": "Payment p95 Latency",
            "target": "< 2500 ms",
            "value": payment_p95_ms,
            "unit": "ms",
            "healthy": payment_p95_ms < 2500.0,
        },
    ]
    data["red"] = {
        "rate_rps": total_rps,
        "error_rps": error_rps,
        "booking_p95_ms": booking_p95_ms,
        "payment_p95_ms": payment_p95_ms,
        "dlq_messages": int(dlq_count),
    }
    return data


@app.post("/api/v1/analytics/admin/replay")
async def replay_projections(_: UserClaims = Depends(require_roles("admin"))) -> dict[str, Any]:
    meta = await rebuild_projections()
    return {"status": "replayed", "meta": meta}
