"""Catalog domain entities and value objects."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum


class EventStatus(str, Enum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"


class EventCategory(str, Enum):
    CONCERT = "concert"
    TECH = "tech"
    CONFERENCE = "conference"
    ATELIER = "atelier"
    SPORT = "sport"
    CULTURE = "culture"


@dataclass
class Event:
    id: str
    title_fr: str
    title_en: str
    description_fr: str
    description_en: str
    category: str
    city: str
    venue: str
    starts_at: datetime
    ends_at: datetime | None
    price_mad: Decimal
    total_capacity: int
    available_seats: int
    status: EventStatus
    organizer_id: str
    organizer_name: str
    image_url: str | None
    featured: bool
    version: int
    created_at: datetime
    updated_at: datetime

    @property
    def is_sold_out(self) -> bool:
        return self.available_seats <= 0

    @property
    def is_limited_stock(self) -> bool:
        return 0 < self.available_seats <= max(5, int(self.total_capacity * 0.15))

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title_fr": self.title_fr,
            "title_en": self.title_en,
            "description_fr": self.description_fr,
            "description_en": self.description_en,
            "category": self.category,
            "city": self.city,
            "venue": self.venue,
            "starts_at": self.starts_at.isoformat(),
            "ends_at": self.ends_at.isoformat() if self.ends_at else None,
            "price_mad": float(self.price_mad),
            "total_capacity": self.total_capacity,
            "available_seats": self.available_seats,
            "sold_seats": max(0, self.total_capacity - self.available_seats),
            "status": self.status.value if isinstance(self.status, EventStatus) else str(self.status),
            "organizer_id": self.organizer_id,
            "organizer_name": self.organizer_name,
            "image_url": self.image_url,
            "featured": self.featured,
            "is_sold_out": self.is_sold_out,
            "is_limited_stock": self.is_limited_stock,
            "version": self.version,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
