"""EventHub API Gateway (FastAPI) — Zero business logic, central entry point."""
from __future__ import annotations

import asyncio
import os
import time
from collections import defaultdict, deque
from typing import Any

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry import propagate

from shared.observability import setup_observability
from shared.problem import PROBLEM_MEDIA_TYPE, ProblemError, install_problem_handlers
from shared.security import KeycloakJWTVerifier, UserClaims

SERVICE_NAME = os.getenv("SERVICE_NAME", "api-gateway")
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:8080").split(",")
    if o.strip()
]

UPSTREAMS = {
    "catalog": os.getenv("CATALOG_SERVICE_URL", "http://catalog-service:8000").rstrip("/"),
    "booking": os.getenv("BOOKING_SERVICE_URL", "http://booking-service:8000").rstrip("/"),
    "payment": os.getenv("PAYMENT_SERVICE_URL", "http://payment-service:8000").rstrip("/"),
    "ticketing": os.getenv("TICKETING_SERVICE_URL", "http://ticketing-service:8000").rstrip("/"),
    "analytics": os.getenv("ANALYTICS_SERVICE_URL", "http://analytics-service:8000").rstrip("/"),
}

app = FastAPI(
    title="EventHub API Gateway",
    version="1.0.0",
    description="Point d'entrée unique de la plateforme EventHub (JWT Keycloak, RBAC, Rate Limiting, OTel, RFC 9457).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Correlation-ID", "Idempotency-Key", "Content-Disposition"],
)

install_problem_handlers(app)
logger = setup_observability(app, SERVICE_NAME)
jwt_verifier = KeycloakJWTVerifier()

# Simple in-memory sliding-window rate limiter (per IP or authenticated user)
RATE_LIMIT_MAX = int(os.getenv("RATE_LIMIT_MAX", "240"))
RATE_LIMIT_WINDOW = float(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)
_rate_lock = asyncio.Lock()


async def _check_rate_limit(key: str) -> None:
    now = time.monotonic()
    async with _rate_lock:
        bucket = _rate_buckets[key]
        while bucket and (now - bucket[0]) > RATE_LIMIT_WINDOW:
            bucket.popleft()
        if len(bucket) >= RATE_LIMIT_MAX:
            raise ProblemError(
                status=429,
                title="Too Many Requests",
                detail="Rate limit exceeded. Please retry shortly.",
                type_uri="https://eventhub.ma/problems/rate-limit",
            )
        bucket.append(now)


def _match_route(method: str, path: str) -> tuple[str | None, bool, set[str]]:
    """
    Returns (upstream_key, auth_required, allowed_roles).
    Empty allowed_roles means any authenticated user.
    """
    if path.startswith("/api/v1/events"):
        if method in ("GET", "HEAD", "OPTIONS"):
            return "catalog", False, set()
        return "catalog", True, {"organizer", "admin"}

    if path.startswith("/api/v1/orders"):
        return "booking", True, {"attendee", "organizer", "admin"}

    if path.startswith("/api/v1/payments"):
        return "payment", True, {"attendee", "organizer", "admin"}

    if path.startswith("/api/v1/tickets"):
        if path.endswith("/check-in") and method == "POST":
            return "ticketing", True, {"organizer", "admin"}
        return "ticketing", True, {"attendee", "organizer", "admin"}

    if path.startswith("/api/v1/analytics"):
        if path.endswith("/replay") and method == "POST":
            return "analytics", True, {"admin"}
        if "/admin/" in path:
            return "analytics", True, {"admin"}
        return "analytics", True, {"organizer", "admin"}

    return None, False, set()


@app.get("/health/live", tags=["Health"])
async def health_live() -> dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/health/ready", tags=["Health"])
async def health_ready() -> dict[str, Any]:
    return {"status": "ready", "service": SERVICE_NAME, "upstreams": list(UPSTREAMS.keys())}


@app.get("/api/v1/health/services", tags=["Health"])
async def aggregate_services_health(request: Request) -> dict[str, Any]:
    """Checks live health of all backend microservices (used by Admin console)."""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        user = await jwt_verifier.verify_token(auth.removeprefix("Bearer ").strip())
        if not user.has_any_role({"admin", "organizer"}):
            raise ProblemError(
                status=403,
                title="Forbidden",
                detail="Admin or organizer role required.",
                type_uri="https://eventhub.ma/problems/forbidden",
            )
    results: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=3.0) as client:
        for name, base_url in UPSTREAMS.items():
            t0 = time.perf_counter()
            try:
                r = await client.get(f"{base_url}/health/ready")
                latency_ms = round((time.perf_counter() - t0) * 1000, 1)
                results.append(
                    {
                        "service": f"{name}-service",
                        "status": "UP" if r.status_code == 200 else "DEGRADED",
                        "http_status": r.status_code,
                        "latency_ms": latency_ms,
                    }
                )
            except Exception as exc:
                latency_ms = round((time.perf_counter() - t0) * 1000, 1)
                results.append(
                    {
                        "service": f"{name}-service",
                        "status": "DOWN",
                        "error": str(exc),
                        "latency_ms": latency_ms,
                    }
                )
    return {"gateway": "UP", "services": results}


@app.api_route(
    "/api/v1/{full_path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def proxy_api(full_path: str, request: Request) -> Response:
    path = f"/api/v1/{full_path}"
    method = request.method.upper()
    upstream_key, auth_required, allowed_roles = _match_route(method, path)

    if upstream_key is None:
        raise ProblemError(
            status=404,
            title="Not Found",
            detail=f"No upstream route matches '{path}'.",
            type_uri="https://eventhub.ma/problems/route-not-found",
        )

    user: UserClaims | None = None
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header.removeprefix("Bearer ").strip()
        user = await jwt_verifier.verify_token(token)
    elif auth_required:
        raise ProblemError(
            status=401,
            title="Authentication Required",
            detail="A valid Keycloak Bearer token is required to access this resource.",
            type_uri="https://eventhub.ma/problems/unauthorized",
        )

    if allowed_roles and (user is None or not user.has_any_role(allowed_roles)):
        raise ProblemError(
            status=403,
            title="Forbidden",
            detail=f"Insufficient permissions. Required role(s): {', '.join(sorted(allowed_roles))}.",
            type_uri="https://eventhub.ma/problems/forbidden",
        )

    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"user:{user.sub}" if user else f"ip:{client_ip}"
    await _check_rate_limit(rate_key)

    target_url = f"{UPSTREAMS[upstream_key]}{path}"
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"

    headers: dict[str, str] = {}
    for hdr in ("content-type", "accept", "accept-language", "idempotency-key"):
        val = request.headers.get(hdr)
        if val:
            headers[hdr] = val

    correlation_id = getattr(request.state, "correlation_id", "")
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id

    propagate.inject(headers)

    if user:
        headers["X-User-Id"] = user.sub
        headers["X-User-Email"] = user.email
        headers["X-User-Name"] = user.username
        headers["X-User-Full-Name"] = user.name
        headers["X-User-Roles"] = ",".join(user.roles)

    body = await request.body()

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            upstream_resp = await client.request(
                method=method,
                url=target_url,
                headers=headers,
                content=body if body else None,
            )
    except httpx.TimeoutException as exc:
        raise ProblemError(
            status=504,
            title="Gateway Timeout",
            detail=f"Upstream service '{upstream_key}' timed out.",
            type_uri="https://eventhub.ma/problems/gateway-timeout",
        ) from exc
    except httpx.RequestError as exc:
        raise ProblemError(
            status=502,
            title="Bad Gateway",
            detail=f"Upstream service '{upstream_key}' is unreachable: {exc}",
            type_uri="https://eventhub.ma/problems/bad-gateway",
        ) from exc

    resp_headers: dict[str, str] = {}
    for hdr in ("content-type", "content-disposition", "cache-control"):
        if hdr in upstream_resp.headers:
            resp_headers[hdr] = upstream_resp.headers[hdr]
    if correlation_id:
        resp_headers["X-Correlation-ID"] = correlation_id

    media_type = upstream_resp.headers.get("content-type", "application/json")
    if PROBLEM_MEDIA_TYPE in media_type:
        media_type = PROBLEM_MEDIA_TYPE

    return Response(
        content=upstream_resp.content,
        status_code=upstream_resp.status_code,
        headers=resp_headers,
        media_type=media_type,
    )
