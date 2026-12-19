"""Booking application use cases: Hybrid Saga orchestrator."""
from __future__ import annotations

import logging
import os
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from booking.domain.models import OrderAggregate, OrderStatus, calculate_refund_policy
from booking.domain.ports import CatalogClientPort, OrderEventStorePort, PaymentClientPort
from shared.problem import ProblemError
from shared.security import UserClaims

logger = logging.getLogger("booking.saga")
ORDER_TTL_MINUTES = int(os.getenv("ORDER_TTL_MINUTES", "10"))


def _idempotency_scope(operation: str, user_id: str, order_id: str, key: str) -> str:
    digest = hashlib.sha256(f"{user_id}:{order_id}:{key}".encode()).hexdigest()
    return f"{operation}:{digest}"


class BookingUseCases:
    def __init__(
        self,
        store: OrderEventStorePort,
        catalog: CatalogClientPort,
        payment: PaymentClientPort,
    ) -> None:
        self.store = store
        self.catalog = catalog
        self.payment = payment

    async def create_order(
        self,
        *,
        user: UserClaims,
        event_id: str,
        quantity: int,
        locale: str = "fr",
        idempotency_key: str | None = None,
        correlation_id: str = "",
    ) -> dict[str, Any]:
        if idempotency_key:
            scoped_key = _idempotency_scope("create", user.sub, "", idempotency_key)
            async with self.store.idempotency_lock(scoped_key):
                return await self._create_order(
                    user=user,
                    event_id=event_id,
                    quantity=quantity,
                    locale=locale,
                    idempotency_key=scoped_key,
                    correlation_id=correlation_id,
                )
        return await self._create_order(
            user=user,
            event_id=event_id,
            quantity=quantity,
            locale=locale,
            idempotency_key=None,
            correlation_id=correlation_id,
        )

    async def _create_order(
        self,
        *,
        user: UserClaims,
        event_id: str,
        quantity: int,
        locale: str = "fr",
        idempotency_key: str | None = None,
        correlation_id: str = "",
    ) -> dict[str, Any]:
        if idempotency_key:
            cached = await self.store.get_idempotency_response(f"create:{idempotency_key}")
            if cached:
                return cached

        if quantity <= 0 or quantity > 20:
            raise ProblemError(
                status=400,
                title="Invalid Quantity",
                detail="Quantity must be between 1 and 20 tickets per order.",
                type_uri="https://eventhub.ma/problems/invalid-quantity",
            )

        event_data = await self.catalog.get_event(event_id)
        order_id = str(uuid.uuid4())

        # Step 1 of Saga: atomically lock seats in catalog-service (zero overselling)
        await self.catalog.reserve_seats(event_id, quantity, order_id)

        unit_price = Decimal(str(event_data["price_mad"]))
        total_mad = unit_price * Decimal(quantity)
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=ORDER_TTL_MINUTES)).isoformat()

        payload = {
            "order_id": order_id,
            "user_id": user.sub,
            "user_email": user.email,
            "user_name": user.name or user.username,
            "event_id": event_id,
            "event_title_fr": event_data["title_fr"],
            "event_title_en": event_data["title_en"],
            "event_city": event_data["city"],
            "event_venue": event_data["venue"],
            "event_starts_at": event_data["starts_at"],
            "organizer_id": event_data.get("organizer_id", ""),
            "quantity": quantity,
            "unit_price_mad": float(unit_price),
            "total_mad": float(total_mad),
            "currency": "MAD",
            "locale": locale if locale in ("fr", "en") else "fr",
            "expires_at": expires_at,
        }

        try:
            agg = await self.store.append_event(
                order_id=order_id,
                event_type="OrderCreated",
                expected_version=0,
                data=payload,
                routing_key="order.created",
                schema_version=2,
                correlation_id=correlation_id,
                extra_projection_fields={
                    "status": OrderStatus.PENDING_PAYMENT.value,
                    "user_id": user.sub,
                    "event_id": event_id,
                    "quantity": quantity,
                    "total_mad": float(total_mad),
                    "expires_at": datetime.fromisoformat(expires_at),
                },
            )
        except Exception:
            # Compensate immediately if event store persistence fails
            await self.catalog.release_seats(event_id, quantity, order_id)
            raise

        result = agg.to_dict()
        if idempotency_key:
            await self.store.save_idempotency_response(f"create:{idempotency_key}", result)
        return result

    async def get_order(self, order_id: str, user: UserClaims) -> dict[str, Any]:
        agg = await self.store.load_order(order_id)
        if not agg:
            raise ProblemError(
                status=404,
                title="Order Not Found",
                detail=f"Order '{order_id}' does not exist.",
                type_uri="https://eventhub.ma/problems/order-not-found",
            )
        if agg.user_id != user.sub and not user.has_any_role({"admin", "organizer"}):
            raise ProblemError(
                status=403,
                title="Forbidden",
                detail="You do not have access to this order.",
                type_uri="https://eventhub.ma/problems/forbidden",
            )
        return agg.to_dict()

    async def list_orders(self, user: UserClaims, all_orders: bool = False) -> list[dict[str, Any]]:
        if all_orders and user.has_any_role({"admin", "organizer"}):
            return await self.store.list_orders(limit=200)
        return await self.store.list_orders(user_id=user.sub, limit=100)

    async def preview_cancellation(self, order_id: str, user: UserClaims) -> dict[str, Any]:
        agg = await self.store.load_order(order_id)
        if not agg:
            raise ProblemError(
                status=404,
                title="Order Not Found",
                detail=f"Order '{order_id}' does not exist.",
                type_uri="https://eventhub.ma/problems/order-not-found",
            )
        if agg.user_id != user.sub and not user.has_any_role({"admin"}):
            raise ProblemError(
                status=403,
                title="Forbidden",
                detail="You cannot preview cancellation for this order.",
                type_uri="https://eventhub.ma/problems/forbidden",
            )
        starts_at = datetime.fromisoformat(agg.event_starts_at.replace("Z", "+00:00"))
        policy = calculate_refund_policy(starts_at, agg.total_mad)
        return {
            "order_id": agg.order_id,
            "status": agg.status.value,
            "can_cancel": agg.status in (OrderStatus.CONFIRMED, OrderStatus.PENDING_PAYMENT),
            **policy,
        }

    async def pay_order(
        self,
        *,
        order_id: str,
        user: UserClaims,
        idempotency_key: str,
        simulation_mode: str = "success",
        correlation_id: str = "",
    ) -> dict[str, Any]:
        scoped_key = _idempotency_scope("pay", user.sub, order_id, idempotency_key)
        async with self.store.idempotency_lock(scoped_key):
            return await self._pay_order(
                order_id=order_id,
                user=user,
                idempotency_key=scoped_key,
                simulation_mode=simulation_mode,
                correlation_id=correlation_id,
            )

    async def _pay_order(
        self,
        *,
        order_id: str,
        user: UserClaims,
        idempotency_key: str,
        simulation_mode: str = "success",
        correlation_id: str = "",
    ) -> dict[str, Any]:
        agg = await self.store.load_order(order_id)
        if not agg:
            raise ProblemError(
                status=404,
                title="Order Not Found",
                detail=f"Order '{order_id}' does not exist.",
                type_uri="https://eventhub.ma/problems/order-not-found",
            )
        if agg.user_id != user.sub and not user.has_any_role({"admin"}):
            raise ProblemError(
                status=403,
                title="Forbidden",
                detail="You can only pay for your own orders.",
                type_uri="https://eventhub.ma/problems/forbidden",
            )
        if agg.status == OrderStatus.CONFIRMED:
            return agg.to_dict()
        if agg.status != OrderStatus.PENDING_PAYMENT:
            raise ProblemError(
                status=409,
                title="Order Cannot Be Paid",
                detail=f"Order is currently in status '{agg.status.value}'.",
                type_uri="https://eventhub.ma/problems/invalid-order-state",
            )

        # Check strict TTL expiration before attempting payment
        if agg.expires_at:
            exp = datetime.fromisoformat(agg.expires_at.replace("Z", "+00:00"))
            if datetime.now(timezone.utc) >= exp:
                await self.expire_order(order_id)
                raise ProblemError(
                    status=409,
                    title="Booking Expired",
                    detail="Your 10-minute reservation TTL has expired. Please create a new order.",
                    type_uri="https://eventhub.ma/problems/booking-expired",
                )

        try:
            payment_result = await self.payment.charge(
                order_id=order_id,
                user_id=user.sub,
                amount_mad=float(agg.total_mad),
                idempotency_key=idempotency_key,
                simulation_mode=simulation_mode,
            )
        except Exception as exc:
            reason = str(exc)
            # Compensation: immediately release reserved seats in catalog-service
            await self._safe_release(agg.event_id, agg.quantity, order_id)
            failed = await self.store.append_event(
                order_id=order_id,
                event_type="OrderPaymentFailed",
                expected_version=agg.version,
                data={
                    "order_id": order_id,
                    "user_id": agg.user_id,
                    "user_email": agg.user_email,
                    "event_id": agg.event_id,
                    "event_title_fr": agg.event_title_fr,
                    "event_title_en": agg.event_title_en,
                    "quantity": agg.quantity,
                    "amount_mad": float(agg.total_mad),
                    "reason": reason,
                    "locale": agg.locale,
                },
                routing_key="order.payment_failed",
                correlation_id=correlation_id,
                extra_projection_fields={"status": OrderStatus.PAYMENT_FAILED.value},
            )
            raise ProblemError(
                status=402 if "declined" in reason.lower() else 503,
                title="Payment Failed",
                detail=f"Payment could not be completed and reserved seats were released: {reason}",
                type_uri="https://eventhub.ma/problems/payment-failed",
                extra={"order": failed.to_dict()},
            ) from exc

        confirmed = await self.store.append_event(
            order_id=order_id,
            event_type="OrderConfirmed",
            expected_version=agg.version,
            data={
                "order_id": order_id,
                "user_id": agg.user_id,
                "user_email": agg.user_email,
                "user_name": agg.user_name,
                "event_id": agg.event_id,
                "event_title_fr": agg.event_title_fr,
                "event_title_en": agg.event_title_en,
                "event_city": agg.event_city,
                "event_venue": agg.event_venue,
                "event_starts_at": agg.event_starts_at,
                "organizer_id": agg.organizer_id,
                "quantity": agg.quantity,
                "unit_price_mad": float(agg.unit_price_mad),
                "total_mad": float(agg.total_mad),
                "currency": "MAD",
                "payment_id": payment_result.get("payment_id"),
                "locale": agg.locale,
            },
            routing_key="order.confirmed",
            correlation_id=correlation_id,
            extra_projection_fields={
                "status": OrderStatus.CONFIRMED.value,
                "payment_id": payment_result.get("payment_id"),
            },
        )
        return confirmed.to_dict()

    async def cancel_order(
        self,
        *,
        order_id: str,
        user: UserClaims,
        idempotency_key: str,
        correlation_id: str = "",
    ) -> dict[str, Any]:
        scoped_key = _idempotency_scope("cancel", user.sub, order_id, idempotency_key)
        async with self.store.idempotency_lock(scoped_key):
            return await self._cancel_order(
                order_id=order_id,
                user=user,
                idempotency_key=scoped_key,
                correlation_id=correlation_id,
            )

    async def _cancel_order(
        self,
        *,
        order_id: str,
        user: UserClaims,
        idempotency_key: str,
        correlation_id: str = "",
    ) -> dict[str, Any]:
        cached = await self.store.get_idempotency_response(f"cancel:{idempotency_key}")
        if cached:
            return cached

        agg = await self.store.load_order(order_id)
        if not agg:
            raise ProblemError(
                status=404,
                title="Order Not Found",
                detail=f"Order '{order_id}' does not exist.",
                type_uri="https://eventhub.ma/problems/order-not-found",
            )
        if agg.user_id != user.sub and not user.has_any_role({"admin"}):
            raise ProblemError(
                status=403,
                title="Forbidden",
                detail="You cannot cancel this order.",
                type_uri="https://eventhub.ma/problems/forbidden",
            )
        if agg.status == OrderStatus.CANCELLED:
            return agg.to_dict()
        if agg.status not in (OrderStatus.CONFIRMED, OrderStatus.PENDING_PAYMENT):
            raise ProblemError(
                status=409,
                title="Cannot Cancel Order",
                detail=f"Order in status '{agg.status.value}' cannot be cancelled.",
                type_uri="https://eventhub.ma/problems/invalid-order-state",
            )

        refund_pct = 0
        refund_amount = 0.0
        refund_id = None

        if agg.status == OrderStatus.CONFIRMED:
            starts_at = datetime.fromisoformat(agg.event_starts_at.replace("Z", "+00:00"))
            policy = calculate_refund_policy(starts_at, agg.total_mad)
            refund_pct = int(policy["refund_percentage"])
            refund_amount = float(policy["refund_amount_mad"])
            if refund_amount > 0 and agg.payment_id:
                refund_res = await self.payment.refund(
                    order_id=order_id,
                    payment_id=agg.payment_id,
                    amount_mad=refund_amount,
                    idempotency_key=f"refund-{idempotency_key}",
                )
                refund_id = refund_res.get("refund_id")

        # Return seats to catalog stock
        await self._safe_release(agg.event_id, agg.quantity, f"cancel-{order_id}")

        cancelled = await self.store.append_event(
            order_id=order_id,
            event_type="OrderCancelled",
            expected_version=agg.version,
            data={
                "order_id": order_id,
                "user_id": agg.user_id,
                "user_email": agg.user_email,
                "user_name": agg.user_name,
                "event_id": agg.event_id,
                "event_title_fr": agg.event_title_fr,
                "event_title_en": agg.event_title_en,
                "quantity": agg.quantity,
                "original_amount_mad": float(agg.total_mad),
                "refund_percentage": refund_pct,
                "refund_amount_mad": refund_amount,
                "refund_id": refund_id,
                "locale": agg.locale,
            },
            routing_key="order.cancelled",
            correlation_id=correlation_id,
            extra_projection_fields={
                "status": OrderStatus.CANCELLED.value,
                "refund_amount_mad": refund_amount,
            },
        )
        result = cancelled.to_dict()
        await self.store.save_idempotency_response(f"cancel:{idempotency_key}", result)
        return result

    async def expire_order(self, order_id: str) -> None:
        agg = await self.store.load_order(order_id)
        if not agg or agg.status != OrderStatus.PENDING_PAYMENT:
            return
        await self._safe_release(agg.event_id, agg.quantity, f"expire-{order_id}")
        await self.store.append_event(
            order_id=order_id,
            event_type="BookingExpired",
            expected_version=agg.version,
            data={
                "order_id": order_id,
                "user_id": agg.user_id,
                "user_email": agg.user_email,
                "event_id": agg.event_id,
                "event_title_fr": agg.event_title_fr,
                "event_title_en": agg.event_title_en,
                "quantity": agg.quantity,
                "amount_mad": float(agg.total_mad),
                "locale": agg.locale,
            },
            routing_key="order.expired",
            extra_projection_fields={"status": OrderStatus.EXPIRED.value},
        )
        logger.info("Expired booking %s and released %d seat(s)", order_id, agg.quantity)

    async def _safe_release(self, event_id: str, quantity: int, ref: str) -> None:
        try:
            await self.catalog.release_seats(event_id, quantity, ref)
        except Exception as exc:
            logger.exception("Failed to release seats for %s (%s): %s", event_id, ref, exc)
