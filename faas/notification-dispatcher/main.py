"""FaaS: notification-dispatcher — sends bilingual FR/EN responsive HTML emails via Mailpit."""
from __future__ import annotations

import asyncio
import logging
import os
import smtplib
from contextlib import asynccontextmanager
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from fastapi import FastAPI

from shared.messaging import RabbitMQClient
from shared.observability import setup_observability

SERVICE_NAME = os.getenv("SERVICE_NAME", "notification-dispatcher")
SMTP_HOST = os.getenv("SMTP_HOST", "mailpit")
SMTP_PORT = int(os.getenv("SMTP_PORT", "1025"))
SMTP_FROM = os.getenv("SMTP_FROM", "noreply@eventhub.ma")
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000").rstrip("/")

logger = logging.getLogger(SERVICE_NAME)
mq = RabbitMQClient(service_name=SERVICE_NAME)
_processed_ids: set[str] = set()


def _format_mad(amount: float, locale: str) -> str:
    s = f"{amount:,.2f}"
    if locale == "fr":
        s = s.replace(",", " ").replace(".", ",")
    return f"{s} MAD"


def _render_html(subject: str, heading: str, body_html: str, cta_label: str, cta_url: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="fr">
<body style="margin:0;padding:24px;background:#F3F8FC;font-family:Inter,Arial,sans-serif;color:#172A3A;">
  <div style="max-width:600px;margin:0 auto;background:#FFFFFF;border-radius:16px;overflow:hidden;border:1px solid #DDEFFA;">
    <div style="background:#0B5F9E;padding:24px 28px;color:#FFFFFF;">
      <div style="font-size:22px;font-weight:700;letter-spacing:-0.3px;">EventHub</div>
      <div style="font-size:13px;color:#DDEFFA;margin-top:4px;">{subject}</div>
    </div>
    <div style="padding:28px;">
      <h2 style="margin:0 0 14px;color:#0B5F9E;font-size:20px;">{heading}</h2>
      <div style="font-size:15px;line-height:1.6;color:#3E5363;">{body_html}</div>
      <div style="margin-top:24px;">
        <a href="{cta_url}" style="display:inline-block;background:#0B5F9E;color:#FFFFFF;text-decoration:none;padding:12px 22px;border-radius:10px;font-weight:600;font-size:14px;">{cta_label}</a>
      </div>
    </div>
    <div style="padding:16px 28px;background:#F3F8FC;border-top:1px solid #DDEFFA;font-size:12px;color:#526879;">
      EventHub Maroc • Devise : MAD • Email envoyé automatiquement (environnement local Mailpit)
    </div>
  </div>
</body>
</html>"""


def _send_email_sync(to_addr: str, subject: str, html_body: str) -> None:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = SMTP_FROM
    msg["To"] = to_addr
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=5) as server:
        server.send_message(msg)


async def _handle_event(routing_key: str, envelope: dict[str, Any]) -> None:
    event_id = str(envelope.get("event_id", ""))
    if event_id in _processed_ids:
        return
    data = envelope.get("data") or {}
    to_addr = data.get("user_email") or "attendee@eventhub.ma"
    locale = data.get("locale", "fr")
    is_fr = locale != "en"
    title = (data.get("event_title_fr") if is_fr else data.get("event_title_en")) or "EventHub"

    subject = ""
    heading = ""
    body_html = ""
    cta_label = "Mes commandes & billets" if is_fr else "My orders & tickets"
    cta_url = f"{FRONTEND_URL}/orders"

    if routing_key == "order.confirmed":
        amount = _format_mad(float(data.get("total_mad", 0.0)), locale)
        qty = data.get("quantity", 1)
        if is_fr:
            subject = f"Commande confirmée — {title}"
            heading = "Merci pour votre réservation !"
            body_html = (
                f"<p>Votre commande de <strong>{qty} place(s)</strong> pour <strong>{title}</strong> est confirmée.</p>"
                f"<p>Montant payé : <strong style='color:#0B5F9E;'>{amount}</strong></p>"
                f"<p>Vos billets électroniques avec QR code seront disponibles dans quelques instants.</p>"
            )
        else:
            subject = f"Order confirmed — {title}"
            heading = "Thank you for your booking!"
            body_html = (
                f"<p>Your order for <strong>{qty} ticket(s)</strong> to <strong>{title}</strong> is confirmed.</p>"
                f"<p>Amount paid: <strong style='color:#0B5F9E;'>{amount}</strong></p>"
                f"<p>Your QR e-tickets will be ready in a moment.</p>"
            )

    elif routing_key == "ticket.issued":
        code = data.get("ticket_code", "")
        price = _format_mad(float(data.get("price_mad", 0.0)), locale)
        if is_fr:
            subject = f"Votre billet est prêt — {code}"
            heading = "Billet électronique émis"
            body_html = (
                f"<p>Événement : <strong>{title}</strong></p>"
                f"<p>Code billet : <code style='background:#DDEFFA;color:#062D4A;padding:3px 8px;border-radius:6px;'>{code}</code></p>"
                f"<p>Tarif : <strong>{price}</strong></p>"
                f"<p>Téléchargez votre billet PDF depuis votre espace EventHub.</p>"
            )
        else:
            subject = f"Your ticket is ready — {code}"
            heading = "E-Ticket Issued"
            body_html = (
                f"<p>Event: <strong>{title}</strong></p>"
                f"<p>Ticket code: <code style='background:#DDEFFA;color:#062D4A;padding:3px 8px;border-radius:6px;'>{code}</code></p>"
                f"<p>Price: <strong>{price}</strong></p>"
                f"<p>Download your PDF ticket from your EventHub account.</p>"
            )

    elif routing_key == "order.payment_failed":
        reason = data.get("reason", "Refused")
        if is_fr:
            subject = f"Paiement échoué — {title}"
            heading = "Le paiement n'a pas abouti"
            body_html = (
                f"<p>Votre paiement pour <strong>{title}</strong> a échoué ({reason}).</p>"
                f"<p>Les places réservées ont été automatiquement remises en stock.</p>"
            )
        else:
            subject = f"Payment failed — {title}"
            heading = "Payment could not be completed"
            body_html = (
                f"<p>Your payment for <strong>{title}</strong> failed ({reason}).</p>"
                f"<p>Your reserved seats have been automatically released.</p>"
            )

    elif routing_key == "order.expired":
        if is_fr:
            subject = f"Réservation expirée — {title}"
            heading = "Votre délai de 10 minutes est écoulé"
            body_html = (
                f"<p>Votre réservation temporaire pour <strong>{title}</strong> a expiré.</p>"
                f"<p>Les places ont été libérées automatiquement.</p>"
            )
        else:
            subject = f"Booking expired — {title}"
            heading = "Your 10-minute hold has expired"
            body_html = (
                f"<p>Your temporary reservation for <strong>{title}</strong> has expired.</p>"
                f"<p>The seats have been automatically released.</p>"
            )

    elif routing_key == "order.cancelled":
        refund_amt = _format_mad(float(data.get("refund_amount_mad", 0.0)), locale)
        pct = int(data.get("refund_percentage", 0))
        if is_fr:
            subject = f"Commande annulée — {title}"
            heading = "Confirmation d'annulation"
            body_html = (
                f"<p>Votre commande pour <strong>{title}</strong> a été annulée.</p>"
                f"<p>Barème appliqué : <strong>{pct} %</strong> • Montant remboursé : <strong style='color:#0B5F9E;'>{refund_amt}</strong></p>"
            )
        else:
            subject = f"Order cancelled — {title}"
            heading = "Cancellation confirmation"
            body_html = (
                f"<p>Your order for <strong>{title}</strong> has been cancelled.</p>"
                f"<p>Refund policy applied: <strong>{pct}%</strong> • Refunded amount: <strong style='color:#0B5F9E;'>{refund_amt}</strong></p>"
            )
    else:
        return

    html = _render_html(subject, heading, body_html, cta_label, cta_url)
    await asyncio.to_thread(_send_email_sync, to_addr, subject, html)
    _processed_ids.add(event_id)
    logger.info("Sent email '%s' to %s (%s)", routing_key, to_addr, locale)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await mq.connect()
    await mq.start_consumer(
        queue_name="faas.notifications.events",
        binding_keys=["order.*", "payment.*", "ticket.issued"],
        handler=_handle_event,
    )
    yield
    await mq.close()


app = FastAPI(title="EventHub FaaS — Notification Dispatcher", version="1.0.0", lifespan=lifespan)
setup_observability(app, SERVICE_NAME)


@app.get("/health/live")
async def health_live() -> dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/health/ready")
async def health_ready() -> dict[str, str]:
    return {"status": "ready", "service": SERVICE_NAME}
