"""Booking domain ports."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, AsyncContextManager

from booking.domain.models import OrderAggregate


class OrderEventStorePort(ABC):
    @abstractmethod
    def idempotency_lock(self, key: str) -> AsyncContextManager[None]: ...

    @abstractmethod
    async def append_event(
        self,
        order_id: str,
        event_type: str,
        expected_version: int,
        data: dict[str, Any],
        routing_key: str,
        schema_version: int = 2,
        correlation_id: str = "",
        extra_projection_fields: dict[str, Any] | None = None,
    ) -> OrderAggregate: ...

    @abstractmethod
    async def load_order(self, order_id: str) -> OrderAggregate | None: ...

    @abstractmethod
    async def list_orders(
        self, *, user_id: str | None = None, status: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def find_expired_pending_orders(self) -> list[str]: ...

    @abstractmethod
    async def get_idempotency_response(self, key: str) -> dict[str, Any] | None: ...

    @abstractmethod
    async def save_idempotency_response(self, key: str, response: dict[str, Any]) -> None: ...


class CatalogClientPort(ABC):
    @abstractmethod
    async def get_event(self, event_id: str) -> dict[str, Any]: ...

    @abstractmethod
    async def reserve_seats(self, event_id: str, quantity: int, reservation_ref: str) -> None: ...

    @abstractmethod
    async def release_seats(self, event_id: str, quantity: int, reservation_ref: str) -> None: ...


class PaymentClientPort(ABC):
    @abstractmethod
    async def charge(
        self,
        order_id: str,
        user_id: str,
        amount_mad: float,
        idempotency_key: str,
        simulation_mode: str = "success",
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def refund(
        self,
        order_id: str,
        payment_id: str,
        amount_mad: float,
        idempotency_key: str,
        reason: str = "Customer cancellation",
    ) -> dict[str, Any]: ...
