"""Authentication routes: register, login, refresh, Google OAuth, demo bootstrap, and /me."""

import uuid
from decimal import Decimal

from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from jwt import PyJWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from docflow.api.deps import Principal, get_current_principal
from docflow.core.config import Settings, get_settings
from docflow.core.rate_limit import get_rate_limiter
from docflow.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from docflow.db.models import AuditLog, Membership, Tenant, User
from docflow.db.session import (
    async_db_session,
    set_tenant_context_async,
    set_user_context_async,
)
from docflow.schemas.auth import (
    LoginRequest,
    MembershipOut,
    MeResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _build_oauth(settings: Settings) -> OAuth | None:
    if not settings.google_client_id or not settings.google_client_secret:
        return None
    oauth = OAuth()
    oauth.register(
        name="google",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )
    return oauth


async def _issue_tokens_for_user(
    *,
    session: AsyncSession,
    user: User,
    tenant_id: uuid.UUID,
    role: str,
    settings: Settings,
) -> TokenResponse:
    access_token = create_access_token(
        user_id=user.id,
        tenant_id=tenant_id,
        role=role,
        email=user.email,
        settings=settings,
    )
    refresh_token = create_refresh_token(
        user_id=user.id,
        tenant_id=tenant_id,
        settings=settings,
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        tenant_id=tenant_id,
        role=role,
        user=UserOut.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    client_ip = request.client.host if request.client else "unknown"
    await get_rate_limiter().check_limit(f"login:{client_ip}", settings.login_rate_limit_per_min)

    normalized_email = payload.email.strip().lower()
    workspace_name = (
        payload.tenant_name.strip()
        if payload.tenant_name and payload.tenant_name.strip()
        else f"{normalized_email.split('@')[0]} Workspace"
    )

    async with async_db_session() as session:
        existing = (
            await session.execute(select(User).where(User.email == normalized_email))
        ).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists",
            )

        tenant = Tenant(
            name=workspace_name,
            monthly_budget_usd=Decimal(str(settings.tenant_monthly_budget_usd)),
        )
        user = User(
            email=normalized_email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name,
        )
        session.add(tenant)
        session.add(user)
        await session.flush()

        await set_tenant_context_async(session, tenant.id)
        await set_user_context_async(session, user.id)

        membership = Membership(user_id=user.id, tenant_id=tenant.id, role="owner")
        session.add(membership)
        session.add(
            AuditLog(
                tenant_id=tenant.id,
                actor_id=user.id,
                action="tenant.registered",
                entity="tenant",
                entity_id=str(tenant.id),
                metadata_json={"email": normalized_email},
            )
        )
        await session.flush()

        return await _issue_tokens_for_user(
            session=session,
            user=user,
            tenant_id=tenant.id,
            role=membership.role,
            settings=settings,
        )


@router.post("/demo", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def create_demo_workspace(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Create an isolated zero-cost demo workspace when running in demo/dev mode."""
    if settings.llm_provider != "demo" and settings.environment not in ("development", "test"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo mode is disabled in this environment",
        )
    client_ip = request.client.host if request.client else "unknown"
    await get_rate_limiter().check_limit(f"login:{client_ip}", settings.login_rate_limit_per_min)

    slug = uuid.uuid4().hex[:8]
    email = f"demo-{slug}@example.com"
    async with async_db_session() as session:
        tenant = Tenant(
            name=f"Demo Workspace {slug}",
            monthly_budget_usd=Decimal(str(settings.tenant_monthly_budget_usd)),
        )
        user = User(
            email=email,
            password_hash=hash_password(f"demo-{slug}-password"),
            full_name="Demo Reviewer",
        )
        session.add(tenant)
        session.add(user)
        await session.flush()

        await set_tenant_context_async(session, tenant.id)
        await set_user_context_async(session, user.id)
        membership = Membership(user_id=user.id, tenant_id=tenant.id, role="owner")
        session.add(membership)
        session.add(
            AuditLog(
                tenant_id=tenant.id,
                actor_id=user.id,
                action="tenant.demo_created",
                entity="tenant",
                entity_id=str(tenant.id),
                metadata_json={"mode": "demo"},
            )
        )
        await session.flush()
        return await _issue_tokens_for_user(
            session=session,
            user=user,
            tenant_id=tenant.id,
            role=membership.role,
            settings=settings,
        )


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    client_ip = request.client.host if request.client else "unknown"
    await get_rate_limiter().check_limit(f"login:{client_ip}", settings.login_rate_limit_per_min)

    normalized_email = payload.email.strip().lower()
    async with async_db_session() as session:
        user = (
            await session.execute(select(User).where(User.email == normalized_email))
        ).scalar_one_or_none()
        if user is None or not verify_password(payload.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )

        await set_user_context_async(session, user.id)
        stmt = select(Membership).where(Membership.user_id == user.id)
        if payload.tenant_id is not None:
            stmt = stmt.where(Membership.tenant_id == payload.tenant_id)
        membership = (await session.execute(stmt)).scalars().first()
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No workspace membership found for user",
            )

        return await _issue_tokens_for_user(
            session=session,
            user=user,
            tenant_id=membership.tenant_id,
            role=membership.role,
            settings=settings,
        )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    payload: RefreshRequest,
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    try:
        decoded = decode_token(payload.refresh_token, settings)
    except PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        ) from exc

    if decoded.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token type",
        )

    try:
        user_id = uuid.UUID(str(decoded["sub"]))
        tenant_id = uuid.UUID(str(decoded["tid"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed refresh token claims",
        ) from exc

    async with async_db_session() as session:
        user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

        await set_user_context_async(session, user.id)
        membership = (
            await session.execute(
                select(Membership).where(
                    Membership.user_id == user.id,
                    Membership.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Workspace membership no longer valid",
            )

        return await _issue_tokens_for_user(
            session=session,
            user=user,
            tenant_id=membership.tenant_id,
            role=membership.role,
            settings=settings,
        )


@router.get("/google")
async def google_login(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    oauth = _build_oauth(settings)
    if oauth is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured on this server",
        )
    client = oauth.create_client("google")
    redirect_uri = settings.google_redirect_uri
    response: RedirectResponse = await client.authorize_redirect(request, redirect_uri)
    return response


@router.get("/google/callback")
async def google_callback(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    oauth = _build_oauth(settings)
    if oauth is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured on this server",
        )
    client = oauth.create_client("google")
    token_data = await client.authorize_access_token(request)
    userinfo = token_data.get("userinfo")
    if not userinfo:
        userinfo = await client.userinfo(token=token_data)

    google_sub = str(userinfo["sub"])
    email = str(userinfo["email"]).strip().lower()
    full_name = str(userinfo.get("name", "")) or None

    async with async_db_session() as session:
        user = (
            await session.execute(
                select(User).where((User.google_sub == google_sub) | (User.email == email))
            )
        ).scalar_one_or_none()

        if user is None:
            tenant = Tenant(
                name=f"{email.split('@')[0]} Workspace",
                monthly_budget_usd=Decimal(str(settings.tenant_monthly_budget_usd)),
            )
            user = User(email=email, google_sub=google_sub, full_name=full_name)
            session.add(tenant)
            session.add(user)
            await session.flush()
            await set_tenant_context_async(session, tenant.id)
            await set_user_context_async(session, user.id)
            membership = Membership(user_id=user.id, tenant_id=tenant.id, role="owner")
            session.add(membership)
            await session.flush()
        else:
            if user.google_sub is None:
                user.google_sub = google_sub
            await set_user_context_async(session, user.id)
            existing_membership = (
                (await session.execute(select(Membership).where(Membership.user_id == user.id)))
                .scalars()
                .first()
            )
            if existing_membership is None:
                tenant = Tenant(
                    name=f"{email.split('@')[0]} Workspace",
                    monthly_budget_usd=Decimal(str(settings.tenant_monthly_budget_usd)),
                )
                session.add(tenant)
                await session.flush()
                await set_tenant_context_async(session, tenant.id)
                membership = Membership(user_id=user.id, tenant_id=tenant.id, role="owner")
                session.add(membership)
                await session.flush()
            else:
                membership = existing_membership

        tokens = await _issue_tokens_for_user(
            session=session,
            user=user,
            tenant_id=membership.tenant_id,
            role=membership.role,
            settings=settings,
        )

    redirect_target = (
        f"{settings.frontend_url}/auth/callback"
        f"#access_token={tokens.access_token}&refresh_token={tokens.refresh_token}"
    )
    return RedirectResponse(url=redirect_target, status_code=status.HTTP_302_FOUND)


me_router = APIRouter(tags=["auth"])


@me_router.get("/me", response_model=MeResponse)
async def get_me(
    principal: Principal = Depends(get_current_principal),
) -> MeResponse:
    async with async_db_session() as session:
        await set_tenant_context_async(session, principal.tenant_id)
        tenant = (
            await session.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
        ).scalar_one()

        user_out: UserOut | None = None
        memberships_out: list[MembershipOut] = []
        if principal.user_id is not None:
            await set_user_context_async(session, principal.user_id)
            user = (
                await session.execute(select(User).where(User.id == principal.user_id))
            ).scalar_one_or_none()
            if user is not None:
                user_out = UserOut.model_validate(user)
            rows = (
                await session.execute(
                    select(Membership, Tenant)
                    .join(Tenant, Tenant.id == Membership.tenant_id)
                    .where(Membership.user_id == principal.user_id)
                )
            ).all()
            memberships_out = [
                MembershipOut(tenant_id=m.tenant_id, tenant_name=t.name, role=m.role)
                for m, t in rows
            ]

        return MeResponse(
            user=user_out,
            tenant_id=principal.tenant_id,
            tenant_name=tenant.name,
            role=principal.role,
            auth_type=principal.auth_type,
            memberships=memberships_out,
        )
