"""Payment domain ports."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, AsyncContextManager


class PaymentRepositoryPort(ABC):
    @abstractmethod
    def idempotency_lock(self, key: str) -> AsyncContextManager[None]: ...

    @abstractmethod
    async def get_by_idempotency_key(self, key: str) -> dict[str, Any] | None: ...

    @abstractmethod
    async def save_payment_with_event(
        self,
        *,
        payment_data: dict[str, Any],
        event_type: str,
        routing_key: str,
        correlation_id: str = "",
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def record_refund_with_event(
        self,
        *,
        order_id: str,
        payment_id: str,
        amount_mad: float,
        idempotency_key: str,
        reason: str,
        correlation_id: str = "",
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def list_payments(self, user_id: str | None = None) -> list[dict[str, Any]]: ...
