"""FastAPI dependencies for authentication, RBAC, and tenant-scoped RLS sessions."""

import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from docflow.core.config import Settings, get_settings
from docflow.core.security import decode_token, hash_api_key
from docflow.db.session import get_async_session_factory, set_tenant_context_async

_bearer_scheme = HTTPBearer(auto_error=False)

ROLE_HIERARCHY = {
    "viewer": 1,
    "reviewer": 2,
    "admin": 3,
    "owner": 4,
}


@dataclass(frozen=True, slots=True)
class Principal:
    """Authenticated caller bound to a single tenant and role."""

    tenant_id: uuid.UUID
    role: str
    auth_type: str  # "jwt" | "api_key"
    user_id: uuid.UUID | None = None
    email: str | None = None
    api_key_id: uuid.UUID | None = None


async def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    settings: Settings = Depends(get_settings),
) -> Principal:
    """Authenticate caller via Bearer JWT or X-API-Key header."""
    if credentials is not None and credentials.scheme.lower() == "bearer":
        try:
            payload = decode_token(credentials.credentials, settings)
        except PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired access token",
            ) from exc

        if payload.get("type") != "access":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token type",
            )

        try:
            user_id = uuid.UUID(str(payload["sub"]))
            tenant_id = uuid.UUID(str(payload["tid"]))
        except (KeyError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Malformed token claims",
            ) from exc

        role = str(payload.get("role", "viewer"))
        email = str(payload.get("email", "")) or None
        return Principal(
            tenant_id=tenant_id,
            role=role,
            auth_type="jwt",
            user_id=user_id,
            email=email,
        )

    if x_api_key:
        key_hash = hash_api_key(x_api_key)
        factory = get_async_session_factory()
        async with factory() as session:
            async with session.begin():
                row = (
                    await session.execute(
                        text("SELECT api_key_id, tenant_id, role FROM resolve_api_key(:h)"),
                        {"h": key_hash},
                    )
                ).first()
                if row is None:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Invalid or revoked API key",
                    )
                api_key_id, tenant_id, role = row[0], row[1], str(row[2])
                await set_tenant_context_async(session, tenant_id)
                await session.execute(
                    text("UPDATE api_keys SET last_used_at = NOW() WHERE id = :kid"),
                    {"kid": str(api_key_id)},
                )
        return Principal(
            tenant_id=tenant_id,
            role=role,
            auth_type="api_key",
            api_key_id=api_key_id,
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
    )


def require_roles(*allowed_roles: str) -> Callable[[Principal], Principal]:
    """Enforce RBAC on endpoints while preserving tenant isolation."""
    allowed = set(allowed_roles)

    def _checker(principal: Principal = Depends(get_current_principal)) -> Principal:
        if principal.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{principal.role}' lacks permission for this operation",
            )
        return principal

    return _checker


async def get_tenant_db(
    principal: Principal = Depends(get_current_principal),
) -> AsyncIterator[AsyncSession]:
    """Provide an async SQLAlchemy session inside a transaction scoped by Postgres RLS."""
    factory = get_async_session_factory()
    async with factory() as session:
        async with session.begin():
            await set_tenant_context_async(session, principal.tenant_id)
            yield session
