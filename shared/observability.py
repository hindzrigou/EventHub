"""OpenTelemetry tracing, Prometheus RED metrics, and correlation ID middleware."""
from __future__ import annotations

import contextvars
import json
import logging
import os
import time
import uuid
from typing import Callable

from fastapi import FastAPI, Request, Response
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware

correlation_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar(
    "correlation_id", default=""
)

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests handled",
    ["service", "method", "path", "status"],
)

HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["service", "method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

DOMAIN_EVENTS_PUBLISHED = Counter(
    "domain_events_published_total",
    "Total domain events published to RabbitMQ",
    ["service", "event_type"],
)

DOMAIN_EVENTS_CONSUMED = Counter(
    "domain_events_consumed_total",
    "Total domain events consumed from RabbitMQ",
    ["service", "event_type", "status"],
)


class _JsonFormatter(logging.Formatter):
    def __init__(self, service_name: str) -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        span = trace.get_current_span()
        ctx = span.get_span_context() if span else None
        trace_id = format(ctx.trace_id, "032x") if ctx and ctx.is_valid else ""
        payload = {
            "service": self.service_name,
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": correlation_id_ctx.get(""),
            "trace_id": trace_id,
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(service_name: str) -> logging.Logger:
    handler = logging.StreamHandler()
    handler.setFormatter(_JsonFormatter(service_name))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(os.getenv("LOG_LEVEL", "INFO"))
    return logging.getLogger(service_name)


def setup_observability(app: FastAPI, service_name: str) -> logging.Logger:
    logger = configure_logging(service_name)

    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").rstrip("/")
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)
    if otlp_endpoint:
        try:
            exporter = OTLPSpanExporter(endpoint=f"{otlp_endpoint}/v1/traces")
            provider.add_span_processor(BatchSpanProcessor(exporter))
        except Exception as exc:
            logger.warning("OTLP exporter init failed: %s", exc)
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)

    class ObservabilityMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next: Callable) -> Response:
            cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
            token = correlation_id_ctx.set(cid)
            request.state.correlation_id = cid
            start = time.perf_counter()
            status_code = 500
            try:
                response = await call_next(request)
                status_code = response.status_code
                response.headers["X-Correlation-ID"] = cid
                return response
            finally:
                duration = time.perf_counter() - start
                path = request.url.path
                # Avoid unbounded cardinality on health/metrics and UUIDs
                if path not in ("/metrics", "/health/live", "/health/ready"):
                    normalized = _normalize_path(path)
                    HTTP_REQUESTS_TOTAL.labels(
                        service=service_name,
                        method=request.method,
                        path=normalized,
                        status=str(status_code),
                    ).inc()
                    HTTP_REQUEST_DURATION.labels(
                        service=service_name,
                        method=request.method,
                        path=normalized,
                    ).observe(duration)
                correlation_id_ctx.reset(token)

    app.add_middleware(ObservabilityMiddleware)

    @app.get("/metrics", include_in_schema=False)
    async def metrics_endpoint() -> Response:
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return logger


def _normalize_path(path: str) -> str:
    parts = path.split("/")
    out: list[str] = []
    for p in parts:
        if len(p) >= 20 and ("-" in p or p.isalnum()):
            out.append("{id}")
        elif p.isdigit():
            out.append("{id}")
        else:
            out.append(p)
    return "/".join(out) or "/"
