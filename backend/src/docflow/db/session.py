"""Async (FastAPI) and Sync (Celery worker) database session factories with RLS support."""

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from docflow.core.config import get_settings

_async_engine: AsyncEngine | None = None
_async_session_factory: async_sessionmaker[AsyncSession] | None = None
_sync_engine: Engine | None = None
_sync_session_factory: sessionmaker[Session] | None = None


def get_async_engine() -> AsyncEngine:
    global _async_engine
    if _async_engine is None:
        settings = get_settings()
        _async_engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    return _async_engine


def get_async_session_factory() -> async_sessionmaker[AsyncSession]:
    global _async_session_factory
    if _async_session_factory is None:
        _async_session_factory = async_sessionmaker(
            get_async_engine(),
            expire_on_commit=False,
            class_=AsyncSession,
        )
    return _async_session_factory


def get_sync_engine() -> Engine:
    global _sync_engine
    if _sync_engine is None:
        settings = get_settings()
        _sync_engine = create_engine(settings.sync_database_url, pool_pre_ping=True)
    return _sync_engine


def get_sync_session_factory() -> sessionmaker[Session]:
    global _sync_session_factory
    if _sync_session_factory is None:
        _sync_session_factory = sessionmaker(
            get_sync_engine(),
            expire_on_commit=False,
            class_=Session,
        )
    return _sync_session_factory


def reset_engines() -> None:
    """Reset cached engines (useful when overriding Settings in tests)."""
    global _async_engine, _async_session_factory, _sync_engine, _sync_session_factory
    _async_engine = None
    _async_session_factory = None
    _sync_engine = None
    _sync_session_factory = None


async def set_tenant_context_async(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Scope Postgres RLS to tenant_id for the current transaction."""
    await session.execute(
        text("SELECT set_config('app.tenant_id', :tid, true)"),
        {"tid": str(tenant_id)},
    )


async def set_user_context_async(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Scope Postgres membership RLS to user_id for login/me lookup."""
    await session.execute(
        text("SELECT set_config('app.user_id', :uid, true)"),
        {"uid": str(user_id)},
    )


def set_tenant_context_sync(session: Session, tenant_id: uuid.UUID) -> None:
    """Scope Postgres RLS to tenant_id for the current sync transaction."""
    session.execute(
        text("SELECT set_config('app.tenant_id', :tid, true)"),
        {"tid": str(tenant_id)},
    )


@asynccontextmanager
async def async_db_session() -> AsyncIterator[AsyncSession]:
    """Yield an async session without tenant context (for auth/public ops)."""
    factory = get_async_session_factory()
    async with factory() as session:
        async with session.begin():
            yield session


@asynccontextmanager
async def tenant_async_session(tenant_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
    """Yield an async session inside a transaction with app.tenant_id set."""
    factory = get_async_session_factory()
    async with factory() as session:
        async with session.begin():
            await set_tenant_context_async(session, tenant_id)
            yield session


@contextmanager
def tenant_sync_session(tenant_id: uuid.UUID) -> Iterator[Session]:
    """Yield a sync session inside a transaction with app.tenant_id set (for Celery workers)."""
    factory = get_sync_session_factory()
    with factory() as session:
        with session.begin():
            set_tenant_context_sync(session, tenant_id)
            yield session
