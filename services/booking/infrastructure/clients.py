"""HTTP client adapters with explicit timeouts, retries, and Circuit Breaker."""
from __future__ import annotations

import os
from typing import Any

import httpx
from opentelemetry import propagate

from booking.domain.ports import CatalogClientPort, PaymentClientPort
from shared.circuit_breaker import AsyncCircuitBreaker, CircuitBreakerOpenError, retry_with_backoff
from shared.observability import correlation_id_ctx
from shared.problem import ProblemError


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    h: dict[str, str] = {}
    cid = correlation_id_ctx.get("")
    if cid:
        h["X-Correlation-ID"] = cid
    if extra:
        h.update(extra)
    propagate.inject(h)
    return h


class HttpCatalogClient(CatalogClientPort):
    def __init__(self) -> None:
        self.base_url = os.getenv("CATALOG_SERVICE_URL", "http://catalog-service:8000").rstrip("/")
        self.cb = AsyncCircuitBreaker("catalog-service", failure_threshold=4, recovery_timeout=10.0)

    async def get_event(self, event_id: str) -> dict[str, Any]:
        async def _call() -> dict[str, Any]:
            async with httpx.AsyncClient(timeout=4.0) as client:
                r = await client.get(f"{self.base_url}/api/v1/events/{event_id}", headers=_headers())
                if r.status_code == 404:
                    raise ProblemError(404, "Event Not Found", f"Event '{event_id}' not found.")
                r.raise_for_status()
                return r.json()

        return await self.cb.call(lambda: retry_with_backoff(_call, attempts=2))

    async def reserve_seats(self, event_id: str, quantity: int, reservation_ref: str) -> None:
        async def _call() -> None:
            async with httpx.AsyncClient(timeout=4.0) as client:
                r = await client.post(
                    f"{self.base_url}/internal/events/{event_id}/reserve",
                    json={"quantity": quantity, "reservation_ref": reservation_ref},
                    headers=_headers(),
                )
                if r.status_code in (400, 404, 409):
                    body = r.json()
                    raise ProblemError(
                        status=r.status_code,
                        title=body.get("title", "Reservation Failed"),
                        detail=body.get("detail", "Could not reserve seats."),
                        type_uri=body.get("type", "https://eventhub.ma/problems/insufficient-stock"),
                    )
                r.raise_for_status()

        try:
            await self.cb.call(_call)
        except CircuitBreakerOpenError as exc:
            raise ProblemError(503, "Catalog Unavailable", str(exc)) from exc

    async def release_seats(self, event_id: str, quantity: int, reservation_ref: str) -> None:
        async def _call() -> None:
            async with httpx.AsyncClient(timeout=4.0) as client:
                r = await client.post(
                    f"{self.base_url}/internal/events/{event_id}/release",
                    json={"quantity": quantity, "reservation_ref": reservation_ref},
                    headers=_headers(),
                )
                r.raise_for_status()

        await retry_with_backoff(_call, attempts=3, base_delay=0.2)


class HttpPaymentClient(PaymentClientPort):
    def __init__(self) -> None:
        self.base_url = os.getenv("PAYMENT_SERVICE_URL", "http://payment-service:8000").rstrip("/")
        self.cb = AsyncCircuitBreaker("payment-service", failure_threshold=3, recovery_timeout=15.0)

    async def charge(
        self,
        order_id: str,
        user_id: str,
        amount_mad: float,
        idempotency_key: str,
        simulation_mode: str = "success",
    ) -> dict[str, Any]:
        async def _call() -> dict[str, Any]:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.post(
                    f"{self.base_url}/internal/payments/charge",
                    json={
                        "order_id": order_id,
                        "user_id": user_id,
                        "amount_mad": amount_mad,
                        "currency": "MAD",
                        "simulation_mode": simulation_mode,
                    },
                    headers=_headers({"Idempotency-Key": idempotency_key}),
                )
                if r.status_code >= 400:
                    detail = r.json().get("detail", f"Payment error HTTP {r.status_code}")
                    raise RuntimeError(detail)
                return r.json()

        return await self.cb.call(_call)

    async def refund(
        self,
        order_id: str,
        payment_id: str,
        amount_mad: float,
        idempotency_key: str,
        reason: str = "Customer cancellation",
    ) -> dict[str, Any]:
        async def _call() -> dict[str, Any]:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.post(
                    f"{self.base_url}/internal/payments/refund",
                    json={
                        "order_id": order_id,
                        "payment_id": payment_id,
                        "amount_mad": amount_mad,
                        "currency": "MAD",
                        "reason": reason,
                    },
                    headers=_headers({"Idempotency-Key": idempotency_key}),
                )
                r.raise_for_status()
                return r.json()

        return await retry_with_backoff(_call, attempts=2)
