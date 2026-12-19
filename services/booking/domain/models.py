"""Booking domain: Order aggregate, Event Sourcing replay, upcasters, and refund policy."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Any


class OrderStatus(str, Enum):
    PENDING_PAYMENT = "PENDING_PAYMENT"
    CONFIRMED = "CONFIRMED"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


def calculate_refund_policy(event_starts_at: datetime, total_mad: Decimal, now: datetime | None = None) -> dict[str, Any]:
    """
    Refund scale required by EventHub:
      >= 48h before event -> 100%
      24h to 48h          -> 50%
      < 24h               -> 0%
    """
    ref_now = now or datetime.now(timezone.utc)
    if event_starts_at.tzinfo is None:
        event_starts_at = event_starts_at.replace(tzinfo=timezone.utc)
    hours_remaining = (event_starts_at - ref_now).total_seconds() / 3600.0
    if hours_remaining >= 48:
        pct = 100
        tier = "FULL"
    elif hours_remaining >= 24:
        pct = 50
        tier = "PARTIAL"
    else:
        pct = 0
        tier = "NONE"

    refund_amount = (total_mad * Decimal(pct) / Decimal(100)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return {
        "hours_remaining": round(max(0.0, hours_remaining), 2),
        "refund_percentage": pct,
        "refund_tier": tier,
        "refund_amount_mad": float(refund_amount),
        "original_amount_mad": float(total_mad),
    }


def upcast_order_event(event_type: str, schema_version: int, data: dict[str, Any]) -> dict[str, Any]:
    """Upcasts historical v1 events to the current v2 schema shape."""
    upgraded = dict(data)
    if event_type == "OrderCreated" and schema_version < 2:
        upgraded.setdefault("currency", "MAD")
        upgraded.setdefault("locale", "fr")
        upgraded.setdefault("schema_upcasted_from", schema_version)
    return upgraded


@dataclass
class OrderAggregate:
    order_id: str
    user_id: str = ""
    user_email: str = ""
    user_name: str = ""
    event_id: str = ""
    event_title_fr: str = ""
    event_title_en: str = ""
    event_city: str = ""
    event_venue: str = ""
    event_starts_at: str = ""
    organizer_id: str = ""
    quantity: int = 0
    unit_price_mad: Decimal = Decimal("0.00")
    total_mad: Decimal = Decimal("0.00")
    currency: str = "MAD"
    locale: str = "fr"
    status: OrderStatus = OrderStatus.PENDING_PAYMENT
    expires_at: str | None = None
    payment_id: str | None = None
    refund_amount_mad: Decimal = Decimal("0.00")
    refund_percentage: int = 0
    failure_reason: str | None = None
    version: int = 0
    created_at: str = ""
    updated_at: str = ""
    history: list[dict[str, Any]] = field(default_factory=list)

    def apply(self, event_type: str, schema_version: int, data: dict[str, Any], occurred_at: str) -> None:
        d = upcast_order_event(event_type, schema_version, data)
        if event_type == "OrderCreated":
            self.user_id = d["user_id"]
            self.user_email = d.get("user_email", "")
            self.user_name = d.get("user_name", "")
            self.event_id = d["event_id"]
            self.event_title_fr = d.get("event_title_fr", "")
            self.event_title_en = d.get("event_title_en", "")
            self.event_city = d.get("event_city", "")
            self.event_venue = d.get("event_venue", "")
            self.event_starts_at = d.get("event_starts_at", "")
            self.organizer_id = d.get("organizer_id", "")
            self.quantity = int(d["quantity"])
            self.unit_price_mad = Decimal(str(d["unit_price_mad"]))
            self.total_mad = Decimal(str(d["total_mad"]))
            self.currency = d.get("currency", "MAD")
            self.locale = d.get("locale", "fr")
            self.expires_at = d.get("expires_at")
            self.status = OrderStatus.PENDING_PAYMENT
            self.created_at = occurred_at
        elif event_type == "OrderConfirmed":
            self.status = OrderStatus.CONFIRMED
            self.payment_id = d.get("payment_id")
            self.failure_reason = None
        elif event_type == "OrderPaymentFailed":
            self.status = OrderStatus.PAYMENT_FAILED
            self.failure_reason = d.get("reason", "Payment declined")
        elif event_type == "BookingExpired":
            self.status = OrderStatus.EXPIRED
        elif event_type == "OrderCancelled":
            self.status = OrderStatus.CANCELLED
            self.refund_percentage = int(d.get("refund_percentage", 0))
            self.refund_amount_mad = Decimal(str(d.get("refund_amount_mad", "0.00")))

        self.version += 1
        self.updated_at = occurred_at
        self.history.append(
            {
                "event_type": event_type,
                "schema_version": schema_version,
                "occurred_at": occurred_at,
                "version": self.version,
            }
        )

    @classmethod
    def rehydrate(cls, order_id: str, events: list[dict[str, Any]]) -> "OrderAggregate":
        agg = cls(order_id=order_id)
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
            "organizer_id": self.organizer_id,
            "quantity": self.quantity,
            "unit_price_mad": float(self.unit_price_mad),
            "total_mad": float(self.total_mad),
            "currency": self.currency,
            "locale": self.locale,
            "status": self.status.value,
            "expires_at": self.expires_at,
            "payment_id": self.payment_id,
            "refund_amount_mad": float(self.refund_amount_mad),
            "refund_percentage": self.refund_percentage,
            "failure_reason": self.failure_reason,
            "version": self.version,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "history": self.history,
        }
