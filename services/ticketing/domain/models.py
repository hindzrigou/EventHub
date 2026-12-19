"""Ticketing domain: Event-Sourced Ticket aggregate, upcasters, and HMAC anti-falsification token."""
from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

SIGNING_SECRET = os.getenv("TICKET_SIGNING_SECRET", "eventhub-ticket-hmac-secret-2026")


class TicketStatus(str, Enum):
    ISSUED = "ISSUED"
    CHECKED_IN = "CHECKED_IN"
    CANCELLED = "CANCELLED"


def sign_ticket_code(ticket_id: str, event_id: str) -> str:
    sig = hmac.new(
        SIGNING_SECRET.encode("utf-8"),
        f"{ticket_id}:{event_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:10].upper()
    return f"EVH-{ticket_id[:8].upper()}-{sig}"


def upcast_ticket_event(event_type: str, schema_version: int, data: dict[str, Any]) -> dict[str, Any]:
    upgraded = dict(data)
    if event_type == "TicketIssued" and schema_version < 2:
        upgraded.setdefault("currency", "MAD")
        upgraded.setdefault("locale", "fr")
        upgraded.setdefault("schema_upcasted_from", schema_version)
    return upgraded


@dataclass
class TicketAggregate:
    ticket_id: str
    ticket_code: str = ""
    order_id: str = ""
    user_id: str = ""
    user_email: str = ""
    user_name: str = ""
    event_id: str = ""
    event_title_fr: str = ""
    event_title_en: str = ""
    event_city: str = ""
    event_venue: str = ""
    event_starts_at: str = ""
    price_mad: float = 0.0
    currency: str = "MAD"
    locale: str = "fr"
    status: TicketStatus = TicketStatus.ISSUED
    qr_object_key: str | None = None
    pdf_object_key: str | None = None
    checked_in_at: str | None = None
    checked_in_by: str | None = None
    version: int = 0
    history: list[dict[str, Any]] = field(default_factory=list)

    def apply(self, event_type: str, schema_version: int, data: dict[str, Any], occurred_at: str) -> None:
        d = upcast_ticket_event(event_type, schema_version, data)
        if event_type == "TicketIssued":
            self.ticket_code = d["ticket_code"]
            self.order_id = d["order_id"]
            self.user_id = d["user_id"]
            self.user_email = d.get("user_email", "")
            self.user_name = d.get("user_name", "")
            self.event_id = d["event_id"]
            self.event_title_fr = d.get("event_title_fr", "")
            self.event_title_en = d.get("event_title_en", "")
            self.event_city = d.get("event_city", "")
            self.event_venue = d.get("event_venue", "")
            self.event_starts_at = d.get("event_starts_at", "")
            self.price_mad = float(d.get("price_mad", 0.0))
            self.currency = d.get("currency", "MAD")
            self.locale = d.get("locale", "fr")
            self.status = TicketStatus.ISSUED
        elif event_type == "TicketAssetsReady":
            self.qr_object_key = d.get("qr_object_key")
            self.pdf_object_key = d.get("pdf_object_key")
        elif event_type == "TicketCheckedIn":
            self.status = TicketStatus.CHECKED_IN
            self.checked_in_at = d.get("checked_in_at", occurred_at)
            self.checked_in_by = d.get("checked_in_by")
        elif event_type == "TicketCancelled":
            self.status = TicketStatus.CANCELLED
        self.version += 1
        self.history.append(
            {
                "event_type": event_type,
                "schema_version": schema_version,
                "occurred_at": occurred_at,
                "version": self.version,
            }
        )

    @classmethod
    def rehydrate(cls, ticket_id: str, events: list[dict[str, Any]]) -> "TicketAggregate":
        agg = cls(ticket_id=ticket_id)
        for ev in events:
            agg.apply(
                event_type=ev["event_type"],
                schema_version=int(ev.get("schema_version", 1)),
                data=ev["data"],
                occurred_at=ev["occurred_at"],
            )
        return agg

    def to_dict(self) -> dict[str, Any]:
        return {
            "ticket_id": self.ticket_id,
            "ticket_code": self.ticket_code,
            "order_id": self.order_id,
            "user_id": self.user_id,
            "user_email": self.user_email,
            "user_name": self.user_name,
            "event_id": self.event_id,
            "event_title_fr": self.event_title_fr,
            "event_title_en": self.event_title_en,
            "event_city": self.event_city,
            "event_venue": self.event_venue,
            "event_starts_at": self.event_starts_at,
            "price_mad": self.price_mad,
            "currency": self.currency,
            "locale": self.locale,
            "status": self.status.value,
            "has_qr": bool(self.qr_object_key),
            "has_pdf": bool(self.pdf_object_key),
            "qr_object_key": self.qr_object_key,
            "pdf_object_key": self.pdf_object_key,
            "checked_in_at": self.checked_in_at,
            "checked_in_by": self.checked_in_by,
            "version": self.version,
            "history": self.history,
        }
