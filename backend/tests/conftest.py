"""Pytest configuration ensuring tests default to zero-cost deterministic demo mode."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from docflow.core.config import get_settings
from docflow.services.llm import set_llm_override


@pytest.fixture(autouse=True)
def _force_demo_mode_in_tests(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Ensure unit and integration tests never accidentally invoke real external LLM APIs."""
    monkeypatch.setenv("LLM_PROVIDER", "demo")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local_hash")
    get_settings.cache_clear()
    set_llm_override(None)
    yield
    get_settings.cache_clear()
    set_llm_override(None)
