"""Analytics domain: Pure, deterministic, replayable CQRS reducer."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class EventProjection:
    event_id: str
    title_fr: str = ""
    title_en: str = ""
    city: str = ""
    category: str = ""
    price_mad: float = 0.0
    total_capacity: int = 0
    available_seats: int = 0
    organizer_id: str = ""
    organizer_name: str = ""
    gross_revenue_mad: float = 0.0
    refunded_mad: float = 0.0
    seats_sold: int = 0
    seats_reserved_active: int = 0
    tickets_checked_in: int = 0
    orders_confirmed: int = 0
    orders_cancelled: int = 0
    orders_expired: int = 0
    orders_failed: int = 0

    @property
    def net_revenue_mad(self) -> float:
        return round(max(0.0, self.gross_revenue_mad - self.refunded_mad), 2)

    @property
    def occupancy_rate(self) -> float:
        if self.total_capacity <= 0:
            return 0.0
        return round(min(100.0, (self.seats_sold / self.total_capacity) * 100.0), 1)

    @property
    def checkin_rate(self) -> float:
        if self.seats_sold <= 0:
            return 0.0
        return round(min(100.0, (self.tickets_checked_in / self.seats_sold) * 100.0), 1)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "title_fr": self.title_fr,
            "title_en": self.title_en,
            "city": self.city,
            "category": self.category,
            "price_mad": round(self.price_mad, 2),
            "total_capacity": self.total_capacity,
            "available_seats": self.available_seats,
            "organizer_id": self.organizer_id,
            "organizer_name": self.organizer_name,
            "gross_revenue_mad": round(self.gross_revenue_mad, 2),
            "refunded_mad": round(self.refunded_mad, 2),
            "net_revenue_mad": self.net_revenue_mad,
            "seats_sold": self.seats_sold,
            "seats_reserved_active": max(0, self.seats_reserved_active),
            "tickets_checked_in": self.tickets_checked_in,
            "occupancy_rate": self.occupancy_rate,
            "checkin_rate": self.checkin_rate,
            "orders_confirmed": self.orders_confirmed,
            "orders_cancelled": self.orders_cancelled,
            "orders_expired": self.orders_expired,
            "orders_failed": self.orders_failed,
        }


@dataclass
class AnalyticsState:
    events: dict[str, EventProjection] = field(default_factory=dict)
    total_events_processed: int = 0
    order_statuses: dict[str, int] = field(default_factory=dict)


def _get_or_create(state: AnalyticsState, event_id: str) -> EventProjection:
    if event_id not in state.events:
        state.events[event_id] = EventProjection(event_id=event_id)
    return state.events[event_id]


def reduce_event(state: AnalyticsState, event_type: str, data: dict[str, Any]) -> None:
    """Deterministic reducer applied to every domain event (used live and during replay)."""
    state.total_events_processed += 1
    eid = data.get("event_id")

    if event_type in ("EventCreated", "EventUpdated") and eid:
        p = _get_or_create(state, eid)
        p.title_fr = data.get("title_fr", p.title_fr)
        p.title_en = data.get("title_en", p.title_en)
        p.city = data.get("city", p.city)
        p.category = data.get("category", p.category)
        p.price_mad = float(data.get("price_mad", p.price_mad))
        p.total_capacity = int(data.get("total_capacity", p.total_capacity))
        p.available_seats = int(data.get("available_seats", p.available_seats))
        p.organizer_id = data.get("organizer_id", p.organizer_id)
        p.organizer_name = data.get("organizer_name", p.organizer_name)

    elif event_type in ("StockReserved", "StockReleased") and eid:
        p = _get_or_create(state, eid)
        p.available_seats = int(data.get("available_seats", p.available_seats))
        p.total_capacity = int(data.get("total_capacity", p.total_capacity))

    elif event_type == "OrderCreated" and eid:
        p = _get_or_create(state, eid)
        qty = int(data.get("quantity", 0))
        p.seats_reserved_active += qty
        state.order_statuses["PENDING_PAYMENT"] = state.order_statuses.get("PENDING_PAYMENT", 0) + 1

    elif event_type == "OrderConfirmed" and eid:
        p = _get_or_create(state, eid)
        qty = int(data.get("quantity", 0))
        p.seats_reserved_active = max(0, p.seats_reserved_active - qty)
        p.seats_sold += qty
        p.gross_revenue_mad += float(data.get("total_mad", 0.0))
        p.orders_confirmed += 1
        state.order_statuses["CONFIRMED"] = state.order_statuses.get("CONFIRMED", 0) + 1
        if state.order_statuses.get("PENDING_PAYMENT", 0) > 0:
            state.order_statuses["PENDING_PAYMENT"] -= 1

    elif event_type == "OrderPaymentFailed" and eid:
        p = _get_or_create(state, eid)
        qty = int(data.get("quantity", 0))
        p.seats_reserved_active = max(0, p.seats_reserved_active - qty)
        p.orders_failed += 1
        state.order_statuses["PAYMENT_FAILED"] = state.order_statuses.get("PAYMENT_FAILED", 0) + 1
        if state.order_statuses.get("PENDING_PAYMENT", 0) > 0:
            state.order_statuses["PENDING_PAYMENT"] -= 1

    elif event_type == "BookingExpired" and eid:
        p = _get_or_create(state, eid)
        qty = int(data.get("quantity", 0))
        p.seats_reserved_active = max(0, p.seats_reserved_active - qty)
        p.orders_expired += 1
        state.order_statuses["EXPIRED"] = state.order_statuses.get("EXPIRED", 0) + 1
        if state.order_statuses.get("PENDING_PAYMENT", 0) > 0:
            state.order_statuses["PENDING_PAYMENT"] -= 1

    elif event_type == "OrderCancelled" and eid:
        p = _get_or_create(state, eid)
        qty = int(data.get("quantity", 0))
        refund_amt = float(data.get("refund_amount_mad", 0.0))
        if p.seats_sold >= qty:
            p.seats_sold = max(0, p.seats_sold - qty)
        p.refunded_mad += refund_amt
        p.orders_cancelled += 1
        state.order_statuses["CANCELLED"] = state.order_statuses.get("CANCELLED", 0) + 1

    elif event_type == "TicketCheckedIn" and eid:
        p = _get_or_create(state, eid)
        p.tickets_checked_in += 1


def replay_events(events: list[tuple[str, dict[str, Any]]]) -> AnalyticsState:
    state = AnalyticsState()
    for ev_type, data in events:
        reduce_event(state, ev_type, data)
    return state
