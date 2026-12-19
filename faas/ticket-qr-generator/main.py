"""FaaS: ticket-qr-generator — generates high-res QR PNG + branded blue/white PDF e-ticket."""
from __future__ import annotations

import asyncio
import io
import logging
import os
from contextlib import asynccontextmanager
from typing import Any

import boto3
import qrcode
from botocore.client import Config
from fastapi import FastAPI
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from shared.messaging import RabbitMQClient
from shared.observability import setup_observability
from shared.outbox import build_event_envelope

SERVICE_NAME = os.getenv("SERVICE_NAME", "ticket-qr-generator")
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "http://minio:9000").rstrip("/")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "eventhub")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "eventhub_minio")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "eventhub_minio_secret")

logger = logging.getLogger(SERVICE_NAME)
mq = RabbitMQClient(service_name=SERVICE_NAME)
_processed_ids: set[str] = set()

s3 = boto3.client(
    "s3",
    endpoint_url=MINIO_ENDPOINT,
    aws_access_key_id=MINIO_ACCESS_KEY,
    aws_secret_access_key=MINIO_SECRET_KEY,
    config=Config(signature_version="s3v4"),
    region_name="us-east-1",
)

OCEAN = colors.HexColor("#0B5F9E")
OCEAN_DARK = colors.HexColor("#062D4A")
BLUE_BG = colors.HexColor("#F3F8FC")
BLUE_BADGE = colors.HexColor("#DDEFFA")
TEXT_DARK = colors.HexColor("#172A3A")
TEXT_MUTED = colors.HexColor("#526879")


def _format_mad(amount: float, locale: str) -> str:
    formatted = f"{amount:,.2f}"
    if locale == "fr":
        formatted = formatted.replace(",", " ").replace(".", ",")
    return f"{formatted} MAD"


def _generate_qr_png(ticket_code: str) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=3,
    )
    qr.add_data(ticket_code)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0B5F9E", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _generate_pdf_ticket(data: dict[str, Any], qr_bytes: bytes) -> bytes:
    locale = data.get("locale", "fr")
    is_fr = locale != "en"
    title = data.get("event_title_fr") if is_fr else data.get("event_title_en")
    title = title or data.get("event_title_fr") or "EventHub Ticket"
    price_str = _format_mad(float(data.get("price_mad", 0.0)), locale)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    # Soft blue page background
    c.setFillColor(BLUE_BG)
    c.rect(0, 0, w, h, stroke=0, fill=1)

    # Ticket card
    card_x, card_y, card_w, card_h = 48, h - 500, w - 96, 430
    c.setFillColor(colors.white)
    c.roundRect(card_x, card_y, card_w, card_h, 16, stroke=0, fill=1)

    # Blue header band
    c.setFillColor(OCEAN)
    c.roundRect(card_x, card_y + card_h - 92, card_w, 92, 16, stroke=0, fill=1)
    c.rect(card_x, card_y + card_h - 92, card_w, 24, stroke=0, fill=1)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 24)
    c.drawString(card_x + 28, card_y + card_h - 46, "EventHub")
    c.setFont("Helvetica", 11)
    subtitle = "BILLET ÉLECTRONIQUE OFFICIEL" if is_fr else "OFFICIAL E-TICKET"
    c.drawString(card_x + 28, card_y + card_h - 68, subtitle)

    # Price badge on header right
    c.setFillColor(BLUE_BADGE)
    c.roundRect(card_x + card_w - 160, card_y + card_h - 66, 132, 36, 8, stroke=0, fill=1)
    c.setFillColor(OCEAN_DARK)
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(card_x + card_w - 94, card_y + card_h - 52, price_str)

    # Event title
    c.setFillColor(TEXT_DARK)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(card_x + 28, card_y + card_h - 134, title[:52])

    # Details column
    y_cursor = card_y + card_h - 178
    rows = [
        ("LIEU / VENUE" if is_fr else "VENUE", f"{data.get('event_venue', '')}, {data.get('event_city', '')}"),
        ("DATE", str(data.get("event_starts_at", ""))[:19].replace("T", " ")),
        ("TITULAIRE" if is_fr else "ATTENDEE", data.get("user_name") or data.get("user_email") or "Guest"),
        ("CODE UNIQUE" if is_fr else "UNIQUE CODE", data.get("ticket_code", "")),
        ("COMMANDE" if is_fr else "ORDER ID", str(data.get("order_id", ""))[:18]),
    ]
    for label, value in rows:
        c.setFillColor(TEXT_MUTED)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(card_x + 28, y_cursor, label)
        c.setFillColor(TEXT_DARK)
        c.setFont("Helvetica", 12)
        c.drawString(card_x + 28, y_cursor - 16, value[:42])
        y_cursor -= 46

    # QR code panel on right
    qr_box_x = card_x + card_w - 205
    qr_box_y = card_y + 72
    c.setFillColor(BLUE_BG)
    c.roundRect(qr_box_x - 10, qr_box_y - 10, 180, 180, 12, stroke=0, fill=1)
    qr_reader = ImageReader(io.BytesIO(qr_bytes))
    c.drawImage(qr_reader, qr_box_x, qr_box_y, width=160, height=160, mask="auto")

    c.setFillColor(TEXT_MUTED)
    c.setFont("Helvetica", 8.5)
    hint = "Présentez ce QR code à l'entrée" if is_fr else "Present this QR code at entry"
    c.drawCentredString(qr_box_x + 80, qr_box_y - 26, hint)

    # Footer bar
    c.setStrokeColor(BLUE_BADGE)
    c.setLineWidth(1)
    c.line(card_x + 28, card_y + 38, card_x + card_w - 28, card_y + 38)
    c.setFillColor(TEXT_MUTED)
    c.setFont("Helvetica", 8.5)
    footer = (
        "Billet personnel signé cryptographiquement (usage unique) — eventhub.ma"
        if is_fr
        else "Cryptographically signed single-use personal ticket — eventhub.ma"
    )
    c.drawString(card_x + 28, card_y + 20, footer)

    c.showPage()
    c.save()
    return buf.getvalue()


def _upload_to_minio(key: str, body: bytes, content_type: str) -> None:
    s3.put_object(Bucket=MINIO_BUCKET, Key=key, Body=body, ContentType=content_type)


async def _handle_ticket_issued(routing_key: str, envelope: dict[str, Any]) -> None:
    event_id = str(envelope.get("event_id", ""))
    if event_id in _processed_ids:
        return
    data = envelope.get("data") or {}
    ticket_id = data["ticket_id"]
    ticket_code = data["ticket_code"]

    qr_bytes = await asyncio.to_thread(_generate_qr_png, ticket_code)
    pdf_bytes = await asyncio.to_thread(_generate_pdf_ticket, data, qr_bytes)

    qr_key = f"tickets/{ticket_id}/qr.png"
    pdf_key = f"tickets/{ticket_id}/ticket.pdf"

    await asyncio.to_thread(_upload_to_minio, qr_key, qr_bytes, "image/png")
    await asyncio.to_thread(_upload_to_minio, pdf_key, pdf_bytes, "application/pdf")

    ready_env = build_event_envelope(
        event_type="TicketAssetsReady",
        aggregate_type="Ticket",
        aggregate_id=ticket_id,
        data={
            "ticket_id": ticket_id,
            "ticket_code": ticket_code,
            "qr_object_key": qr_key,
            "pdf_object_key": pdf_key,
        },
    )
    await mq.publish("ticket.assets_ready", ready_env)
    _processed_ids.add(event_id)
    logger.info("Generated QR & PDF for ticket %s (%s)", ticket_id, ticket_code)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await mq.connect()
    await mq.start_consumer(
        queue_name="faas.ticket_qr.events",
        binding_keys=["ticket.issued"],
        handler=_handle_ticket_issued,
    )
    yield
    await mq.close()


app = FastAPI(title="EventHub FaaS — Ticket QR & PDF Generator", version="1.0.0", lifespan=lifespan)
setup_observability(app, SERVICE_NAME)


@app.get("/health/live")
async def health_live() -> dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/health/ready")
async def health_ready() -> dict[str, str]:
    return {"status": "ready", "service": SERVICE_NAME}
