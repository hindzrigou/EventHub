"""Catalog application use cases."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from catalog.domain.models import Event, EventStatus
from catalog.domain.ports import EventRepositoryPort, ObjectStoragePort
from shared.problem import ProblemError


class CatalogUseCases:
    def __init__(self, repo: EventRepositoryPort, storage: ObjectStoragePort) -> None:
        self.repo = repo
        self.storage = storage

    async def list_events(self, **filters: Any) -> dict[str, Any]:
        items, total = await self.repo.list_events(**filters)
        page = int(filters.get("page", 1))
        page_size = int(filters.get("page_size", 12))
        return {
            "items": [e.to_dict() for e in items],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        }

    async def get_event(self, event_id: str) -> Event:
        event = await self.repo.get_by_id(event_id)
        if not event:
            raise ProblemError(
                status=404,
                title="Event Not Found",
                detail=f"Event '{event_id}' does not exist.",
                type_uri="https://eventhub.ma/problems/event-not-found",
            )
        return event

    async def create_event(self, data: dict[str, Any], organizer_id: str, organizer_name: str) -> Event:
        if data["total_capacity"] <= 0:
            raise ProblemError(
                status=400,
                title="Invalid Capacity",
                detail="Total capacity must be strictly positive.",
                type_uri="https://eventhub.ma/problems/invalid-capacity",
            )
        if data["price_mad"] < 0:
            raise ProblemError(
                status=400,
                title="Invalid Price",
                detail="Price in MAD cannot be negative.",
                type_uri="https://eventhub.ma/problems/invalid-price",
            )
        payload = {
            **data,
            "organizer_id": organizer_id,
            "organizer_name": organizer_name or "EventHub Organizer",
            "available_seats": data["total_capacity"],
            "status": data.get("status", EventStatus.DRAFT.value),
        }
        return await self.repo.create(payload)

    async def update_event(self, event_id: str, data: dict[str, Any]) -> Event:
        event = await self.repo.update(event_id, data)
        if not event:
            raise ProblemError(
                status=404,
                title="Event Not Found",
                detail=f"Event '{event_id}' does not exist.",
                type_uri="https://eventhub.ma/problems/event-not-found",
            )
        return event

    async def delete_event(self, event_id: str) -> None:
        ok = await self.repo.delete(event_id)
        if not ok:
            raise ProblemError(
                status=404,
                title="Event Not Found",
                detail=f"Event '{event_id}' does not exist.",
                type_uri="https://eventhub.ma/problems/event-not-found",
            )

    async def reserve_seats(self, event_id: str, quantity: int, reservation_ref: str) -> Event:
        if quantity <= 0:
            raise ProblemError(
                status=400,
                title="Invalid Quantity",
                detail="Quantity must be at least 1.",
                type_uri="https://eventhub.ma/problems/invalid-quantity",
            )
        return await self.repo.reserve_seats_atomic(event_id, quantity, reservation_ref)

    async def release_seats(self, event_id: str, quantity: int, reservation_ref: str) -> Event:
        if quantity <= 0:
            raise ProblemError(
                status=400,
                title="Invalid Quantity",
                detail="Quantity must be at least 1.",
                type_uri="https://eventhub.ma/problems/invalid-quantity",
            )
        return await self.repo.release_seats_atomic(event_id, quantity, reservation_ref)

    async def upload_cover(
        self, event_id: str, filename: str, content: bytes, content_type: str
    ) -> Event:
        await self.get_event(event_id)
        image_url = await self.storage.upload_event_image(event_id, filename, content, content_type)
        updated = await self.repo.update(event_id, {"image_url": image_url})
        assert updated is not None
        return updated
