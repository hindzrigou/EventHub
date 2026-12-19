"""Payment domain entities."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum


class PaymentStatus(str, Enum):
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"


@dataclass
class Payment:
    payment_id: str
    order_id: str
    user_id: str
    amount_mad: Decimal
    refunded_mad: Decimal
    currency: str
    status: PaymentStatus
    idempotency_key: str
    provider_ref: str | None
    failure_reason: str | None
    created_at: datetime

    def to_dict(self) -> dict:
        return {
            "payment_id": self.payment_id,
            "order_id": self.order_id,
            "user_id": self.user_id,
            "amount_mad": float(self.amount_mad),
            "refunded_mad": float(self.refunded_mad),
            "currency": self.currency,
            "status": self.status.value,
            "idempotency_key": self.idempotency_key,
            "provider_ref": self.provider_ref,
            "failure_reason": self.failure_reason,
            "created_at": self.created_at.isoformat(),
        }
