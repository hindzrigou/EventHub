"""Ticketing domain ports."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ticketing.domain.models import TicketAggregate


class TicketEventStorePort(ABC):
    @abstractmethod
    async def append_event(
        self,
        ticket_id: str,
        event_type: str,
        expected_version: int,
        data: dict[str, Any],
        routing_key: str | None,
        schema_version: int = 2,
        index_fields: dict[str, Any] | None = None,
    ) -> TicketAggregate: ...

    @abstractmethod
    async def load_ticket(self, ticket_id: str) -> TicketAggregate | None: ...

    @abstractmethod
    async def find_by_code(self, ticket_code: str) -> TicketAggregate | None: ...

    @abstractmethod
    async def list_tickets(
        self, *, user_id: str | None = None, order_id: str | None = None, event_id: str | None = None
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def mark_event_processed(self, event_id: str, event_type: str) -> bool: ...


class TicketAssetStoragePort(ABC):
    @abstractmethod
    async def get_object(self, object_key: str) -> tuple[bytes, str]: ...
