"""Schema for the tool the Ask agent picks for one question."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AskToolChoice(BaseModel):
    """Which fixed tool answers the question, and its (optional) filters."""

    tool: Literal["spend_summary", "search_documents", "none"]
    vendor: str | None = Field(default=None, description="Vendor name filter")
    month: int | None = Field(default=None, ge=1, le=12)
    year: int | None = Field(default=None, ge=1990, le=2100)
    currency: str | None = Field(default=None, description="ISO code such as USD")
    group_by: Literal["currency", "vendor", "month"] = "currency"
    query: str | None = Field(default=None, description="Search text for search_documents")
