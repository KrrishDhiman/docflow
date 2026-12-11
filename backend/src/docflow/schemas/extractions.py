"""Pydantic schemas for extraction retrieval, human corrections, approval, and rejection."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LineItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    line_index: int
    description: str
    quantity: float
    unit_price: float
    amount: float


class FieldCorrectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    field_name: str
    original_value: str | None
    corrected_value: str | None
    reviewer_id: uuid.UUID | None
    created_at: datetime


class ExtractionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    document_id: uuid.UUID
    version: int
    status: str
    fields: dict[str, Any]
    confidences: dict[str, float]
    field_bboxes: dict[str, Any]
    validation_errors: list[str]
    model: str
    prompt_version: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: int
    repair_attempts: int
    created_at: datetime
    updated_at: datetime
    line_items: list[LineItemOut] = Field(default_factory=list)
    corrections: list[FieldCorrectionOut] = Field(default_factory=list)


class LineItemPatch(BaseModel):
    description: str = Field(min_length=1)
    quantity: float = Field(ge=0.0)
    unit_price: float = Field(ge=0.0)
    amount: float = Field(ge=0.0)


class ExtractionPatchRequest(BaseModel):
    vendor: str | None = None
    invoice_number: str | None = None
    date: str | None = None
    currency: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    total: float | None = None
    line_items: list[LineItemPatch] | None = None


class ApproveRequest(BaseModel):
    edits: ExtractionPatchRequest | None = None


class RejectRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)
