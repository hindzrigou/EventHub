"""Ticketing application use cases."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from shared.problem import ProblemError
from shared.security import UserClaims
from ticketing.domain.models import TicketStatus, sign_ticket_code
from ticketing.domain.ports import TicketAssetStoragePort, TicketEventStorePort


class TicketingUseCases:
    def __init__(self, store: TicketEventStorePort, storage: TicketAssetStoragePort) -> None:
        self.store = store
        self.storage = storage

    async def handle_order_confirmed(self, event_id: str, data: dict[str, Any]) -> None:
        if not await self.store.mark_event_processed(event_id, "OrderConfirmed"):
            return
        quantity = int(data.get("quantity", 1))
        order_id = data["order_id"]
        existing = await self.store.list_tickets(order_id=order_id)
        if existing:
            return
        for _ in range(quantity):
            tid = str(uuid.uuid4())
            code = sign_ticket_code(tid, data["event_id"])
            ticket_data = {
                "ticket_id": tid,
                "ticket_code": code,
                "order_id": order_id,
                "user_id": data["user_id"],
                "user_email": data.get("user_email", ""),
                "user_name": data.get("user_name", ""),
                "event_id": data["event_id"],
                "event_title_fr": data.get("event_title_fr", ""),
                "event_title_en": data.get("event_title_en", ""),
                "event_city": data.get("event_city", ""),
                "event_venue": data.get("event_venue", ""),
                "event_starts_at": data.get("event_starts_at", ""),
                "price_mad": float(data.get("unit_price_mad", 0.0)),
                "currency": "MAD",
                "locale": data.get("locale", "fr"),
            }
            await self.store.append_event(
                ticket_id=tid,
                event_type="TicketIssued",
                expected_version=0,
                data=ticket_data,
                routing_key="ticket.issued",
                schema_version=2,
                index_fields={
                    "ticket_code": code,
                    "order_id": order_id,
                    "user_id": data["user_id"],
                    "event_id": data["event_id"],
                    "status": TicketStatus.ISSUED.value,
                },
            )

    async def handle_order_cancelled(self, event_id: str, data: dict[str, Any]) -> None:
        if not await self.store.mark_event_processed(event_id, "OrderCancelled"):
            return
        order_id = data["order_id"]
        tickets = await self.store.list_tickets(order_id=order_id)
        for t in tickets:
            if t["status"] == TicketStatus.CANCELLED.value:
                continue
            await self.store.append_event(
                ticket_id=t["ticket_id"],
                event_type="TicketCancelled",
                expected_version=t["version"],
                data={
                    "ticket_id": t["ticket_id"],
                    "ticket_code": t["ticket_code"],
                    "order_id": order_id,
                    "event_id": t["event_id"],
                    "reason": "Order cancelled and refunded",
                },
                routing_key="ticket.cancelled",
                index_fields={"status": TicketStatus.CANCELLED.value},
            )

    async def handle_assets_ready(self, event_id: str, data: dict[str, Any]) -> None:
        if not await self.store.mark_event_processed(event_id, "TicketAssetsReady"):
            return
        tid = data["ticket_id"]
        agg = await self.store.load_ticket(tid)
        if not agg:
            return
        await self.store.append_event(
            ticket_id=tid,
            event_type="TicketAssetsReady",
            expected_version=agg.version,
            data=data,
            routing_key=None,
            index_fields={
                "qr_object_key": data.get("qr_object_key"),
                "pdf_object_key": data.get("pdf_object_key"),
            },
        )

    async def list_tickets(
        self, user: UserClaims, all_tickets: bool = False, event_id: str | None = None
    ) -> list[dict[str, Any]]:
        if (all_tickets or event_id) and user.has_any_role({"admin", "organizer"}):
            return await self.store.list_tickets(event_id=event_id)
        return await self.store.list_tickets(user_id=user.sub)

    async def check_in(self, ticket_code: str, staff_user: UserClaims) -> dict[str, Any]:
        code = ticket_code.strip().upper()
        agg = await self.store.find_by_code(code)
        if not agg:
            raise ProblemError(
                status=404,
                title="Invalid Ticket",
                detail=f"No ticket matches code '{code}'.",
                type_uri="https://eventhub.ma/problems/ticket-invalid",
                extra={"check_in_result": "INVALID"},
            )
        if agg.status == TicketStatus.CANCELLED:
            raise ProblemError(
                status=409,
                title="Ticket Cancelled",
                detail="This ticket was cancelled and is no longer valid for entry.",
                type_uri="https://eventhub.ma/problems/ticket-cancelled",
                extra={"check_in_result": "CANCELLED", "ticket": agg.to_dict()},
            )
        if agg.status == TicketStatus.CHECKED_IN:
            raise ProblemError(
                status=409,
                title="Ticket Already Used",
                detail=f"This ticket was already checked in at {agg.checked_in_at}.",
                type_uri="https://eventhub.ma/problems/ticket-already-used",
                extra={"check_in_result": "ALREADY_USED", "ticket": agg.to_dict()},
            )

        checked_at = datetime.now(timezone.utc).isoformat()
        updated = await self.store.append_event(
            ticket_id=agg.ticket_id,
            event_type="TicketCheckedIn",
            expected_version=agg.version,
            data={
                "ticket_id": agg.ticket_id,
                "ticket_code": agg.ticket_code,
                "event_id": agg.event_id,
                "order_id": agg.order_id,
                "checked_in_at": checked_at,
                "checked_in_by": staff_user.username or staff_user.email or staff_user.sub,
            },
            routing_key="ticket.checked_in",
            index_fields={"status": TicketStatus.CHECKED_IN.value},
        )
        return {"check_in_result": "VALID", "ticket": updated.to_dict()}

    async def download_asset(self, ticket_id: str, kind: str, user: UserClaims) -> tuple[bytes, str, str]:
        agg = await self.store.load_ticket(ticket_id)
        if not agg:
            raise ProblemError(404, "Ticket Not Found", f"Ticket '{ticket_id}' not found.")
        if agg.user_id != user.sub and not user.has_any_role({"admin", "organizer"}):
            raise ProblemError(403, "Forbidden", "You cannot access this ticket.")
        key = agg.pdf_object_key if kind == "pdf" else agg.qr_object_key
        if not key:
            raise ProblemError(
                404,
                "Asset Pending",
                f"The {kind.upper()} file is still being generated. Please retry in a few seconds.",
            )
        data, content_type = await self.storage.get_object(key)
        ext = "pdf" if kind == "pdf" else "png"
        return data, content_type, f"{agg.ticket_code}.{ext}"
