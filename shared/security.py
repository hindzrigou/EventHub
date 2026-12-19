"""Keycloak JWT verification (JWKS) and RBAC helpers."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import Depends, Request
from jose import JWTError, jwt

from shared.problem import ProblemError


@dataclass
class UserClaims:
    sub: str
    email: str = ""
    username: str = ""
    name: str = ""
    roles: list[str] = field(default_factory=list)

    def has_any_role(self, required: set[str]) -> bool:
        return bool(set(self.roles).intersection(required))


class KeycloakJWTVerifier:
    def __init__(self) -> None:
        self.internal_url = os.getenv("KEYCLOAK_INTERNAL_URL", "http://keycloak:8080").rstrip("/")
        self.realm = os.getenv("KEYCLOAK_REALM", "eventhub")
        self.jwks_url = f"{self.internal_url}/realms/{self.realm}/protocol/openid-connect/certs"
        self._jwks: dict[str, Any] | None = None
        self._fetched_at: float = 0.0
        self._ttl: float = 300.0

    async def _get_jwks(self, force_refresh: bool = False) -> dict[str, Any]:
        if (
            not force_refresh
            and self._jwks is not None
            and (time.monotonic() - self._fetched_at) < self._ttl
        ):
            return self._jwks
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(self.jwks_url)
            resp.raise_for_status()
            self._jwks = resp.json()
            self._fetched_at = time.monotonic()
            return self._jwks

    async def verify_token(self, token: str) -> UserClaims:
        try:
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            jwks = await self._get_jwks()
            key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)
            if key is None:
                jwks = await self._get_jwks(force_refresh=True)
                key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)
            if key is None:
                raise ProblemError(
                    status=401,
                    title="Invalid Token",
                    detail="Signing key not found in Keycloak JWKS.",
                    type_uri="https://eventhub.ma/problems/invalid-token",
                )
            payload = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                options={"verify_aud": False, "verify_iss": False},
            )
            realm_access = payload.get("realm_access") or {}
            roles = list(realm_access.get("roles") or [])
            return UserClaims(
                sub=str(payload.get("sub", "")),
                email=str(payload.get("email", "")),
                username=str(payload.get("preferred_username", "")),
                name=str(payload.get("name") or payload.get("preferred_username") or ""),
                roles=roles,
            )
        except ProblemError:
            raise
        except JWTError as exc:
            raise ProblemError(
                status=401,
                title="Unauthorized",
                detail=f"Invalid or expired JWT token: {exc}",
                type_uri="https://eventhub.ma/problems/unauthorized",
            ) from exc
        except httpx.HTTPError as exc:
            raise ProblemError(
                status=503,
                title="Identity Provider Unavailable",
                detail=f"Could not contact Keycloak JWKS endpoint: {exc}",
                type_uri="https://eventhub.ma/problems/idp-unavailable",
            ) from exc


def extract_user_from_headers(request: Request) -> UserClaims | None:
    """Used by internal microservices receiving authenticated headers from the Gateway."""
    sub = request.headers.get("X-User-Id", "").strip()
    if not sub:
        return None
    roles_raw = request.headers.get("X-User-Roles", "")
    roles = [r.strip() for r in roles_raw.split(",") if r.strip()]
    return UserClaims(
        sub=sub,
        email=request.headers.get("X-User-Email", ""),
        username=request.headers.get("X-User-Name", ""),
        name=request.headers.get("X-User-Full-Name", ""),
        roles=roles,
    )


def require_user(request: Request) -> UserClaims:
    user = extract_user_from_headers(request)
    if user is None:
        raise ProblemError(
            status=401,
            title="Authentication Required",
            detail="Missing authenticated user context.",
            type_uri="https://eventhub.ma/problems/unauthorized",
        )
    return user


def require_roles(*allowed_roles: str):
    allowed = set(allowed_roles)

    def _checker(user: UserClaims = Depends(require_user)) -> UserClaims:
        if not user.has_any_role(allowed):
            raise ProblemError(
                status=403,
                title="Forbidden",
                detail=f"Required role(s): {', '.join(sorted(allowed))}.",
                type_uri="https://eventhub.ma/problems/forbidden",
            )
        return user

    return _checker
