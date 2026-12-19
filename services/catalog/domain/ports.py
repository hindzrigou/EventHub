"""Catalog domain ports (interfaces)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from catalog.domain.models import Event


class EventRepositoryPort(ABC):
    @abstractmethod
    async def list_events(
        self,
        *,
        q: str | None = None,
        category: str | None = None,
        city: str | None = None,
        available_only: bool = False,
        min_price: float | None = None,
        max_price: float | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        status: str | None = "PUBLISHED",
        organizer_id: str | None = None,
        featured: bool | None = None,
        sort: str = "date_asc",
        page: int = 1,
        page_size: int = 12,
    ) -> tuple[list[Event], int]: ...

    @abstractmethod
    async def get_by_id(self, event_id: str) -> Event | None: ...

    @abstractmethod
    async def create(self, data: dict[str, Any]) -> Event: ...

    @abstractmethod
    async def update(self, event_id: str, data: dict[str, Any]) -> Event | None: ...

    @abstractmethod
    async def delete(self, event_id: str) -> bool: ...

    @abstractmethod
    async def reserve_seats_atomic(self, event_id: str, quantity: int, reservation_ref: str) -> Event: ...

    @abstractmethod
    async def release_seats_atomic(self, event_id: str, quantity: int, reservation_ref: str) -> Event: ...


class ObjectStoragePort(ABC):
    @abstractmethod
    async def upload_event_image(self, event_id: str, filename: str, content: bytes, content_type: str) -> str: ...
