"""Payment application use cases with idempotency and simulated MAD gateway scenarios."""
from __future__ import annotations

import asyncio
import uuid
from typing import Any

from payment.domain.models import PaymentStatus
from payment.domain.ports import PaymentRepositoryPort
from shared.problem import ProblemError


class PaymentUseCases:
    def __init__(self, repo: PaymentRepositoryPort) -> None:
        self.repo = repo

    async def charge(
        self,
        *,
        order_id: str,
        user_id: str,
        amount_mad: float,
        idempotency_key: str,
        simulation_mode: str = "success",
        correlation_id: str = "",
    ) -> dict[str, Any]:
        async with self.repo.idempotency_lock(f"charge:{idempotency_key}"):
            return await self._charge(
                order_id=order_id,
                user_id=user_id,
                amount_mad=amount_mad,
                idempotency_key=idempotency_key,
                simulation_mode=simulation_mode,
                correlation_id=correlation_id,
            )

    async def _charge(
        self,
        *,
        order_id: str,
        user_id: str,
        amount_mad: float,
        idempotency_key: str,
        simulation_mode: str = "success",
        correlation_id: str = "",
    ) -> dict[str, Any]:
        if not idempotency_key:
            raise ProblemError(
                status=400,
                title="Missing Idempotency-Key",
                detail="The Idempotency-Key header is required for payment operations.",
                type_uri="https://eventhub.ma/problems/missing-idempotency-key",
            )

        existing = await self.repo.get_by_idempotency_key(idempotency_key)
        if existing:
            return existing

        payment_id = f"pay_{uuid.uuid4().hex[:16]}"

        if simulation_mode == "timeout":
            await asyncio.sleep(1.5)
            await self.repo.save_payment_with_event(
                payment_data={
                    "payment_id": payment_id,
                    "order_id": order_id,
                    "user_id": user_id,
                    "amount_mad": amount_mad,
                    "currency": "MAD",
                    "status": PaymentStatus.FAILED.value,
                    "idempotency_key": idempotency_key,
                    "provider_ref": None,
                    "failure_reason": "Payment provider timeout (simulated)",
                },
                event_type="PaymentFailed",
                routing_key="payment.failed",
                correlation_id=correlation_id,
            )
            raise ProblemError(
                status=504,
                title="Payment Provider Timeout",
                detail="The MAD payment provider timed out before confirming the charge.",
                type_uri="https://eventhub.ma/problems/payment-timeout",
            )

        if simulation_mode == "outage":
            await self.repo.save_payment_with_event(
                payment_data={
                    "payment_id": payment_id,
                    "order_id": order_id,
                    "user_id": user_id,
                    "amount_mad": amount_mad,
                    "currency": "MAD",
                    "status": PaymentStatus.FAILED.value,
                    "idempotency_key": idempotency_key,
                    "provider_ref": None,
                    "failure_reason": "External payment provider outage (simulated)",
                },
                event_type="PaymentFailed",
                routing_key="payment.failed",
                correlation_id=correlation_id,
            )
            raise ProblemError(
                status=503,
                title="Payment Provider Unavailable",
                detail="The external payment provider is temporarily unavailable.",
                type_uri="https://eventhub.ma/problems/payment-outage",
            )

        if simulation_mode == "declined":
            await self.repo.save_payment_with_event(
                payment_data={
                    "payment_id": payment_id,
                    "order_id": order_id,
                    "user_id": user_id,
                    "amount_mad": amount_mad,
                    "currency": "MAD",
                    "status": PaymentStatus.FAILED.value,
                    "idempotency_key": idempotency_key,
                    "provider_ref": f"CMI-DECL-{uuid.uuid4().hex[:8].upper()}",
                    "failure_reason": "Card declined by issuing bank (simulated)",
                },
                event_type="PaymentFailed",
                routing_key="payment.failed",
                correlation_id=correlation_id,
            )
            raise ProblemError(
                status=402,
                title="Payment Declined",
                detail="Card was declined by the issuing bank (insufficient funds or security block).",
                type_uri="https://eventhub.ma/problems/payment-declined",
            )

        # Success path
        return await self.repo.save_payment_with_event(
            payment_data={
                "payment_id": payment_id,
                "order_id": order_id,
                "user_id": user_id,
                "amount_mad": amount_mad,
                "currency": "MAD",
                "status": PaymentStatus.SUCCEEDED.value,
                "idempotency_key": idempotency_key,
                "provider_ref": f"CMI-OK-{uuid.uuid4().hex[:10].upper()}",
                "failure_reason": None,
            },
            event_type="PaymentSucceeded",
            routing_key="payment.succeeded",
            correlation_id=correlation_id,
        )

    async def refund(
        self,
        *,
        order_id: str,
        payment_id: str,
        amount_mad: float,
        idempotency_key: str,
        reason: str = "Customer cancellation",
        correlation_id: str = "",
    ) -> dict[str, Any]:
        async with self.repo.idempotency_lock(f"refund:{idempotency_key}"):
            return await self.repo.record_refund_with_event(
                order_id=order_id,
                payment_id=payment_id,
                amount_mad=amount_mad,
                idempotency_key=idempotency_key,
                reason=reason,
                correlation_id=correlation_id,
            )

    async def list_payments(self, user_id: str | None = None) -> list[dict[str, Any]]:
        return await self.repo.list_payments(user_id=user_id)
