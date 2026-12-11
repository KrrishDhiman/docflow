"""Pydantic schemas for document extraction, validation, and LLM outputs."""

from typing import Literal

from pydantic import BaseModel, Field


class LineItemSchema(BaseModel):
    description: str = Field(min_length=1)
    quantity: float = Field(ge=0.0, default=1.0)
    unit_price: float = Field(ge=0.0, default=0.0)
    amount: float = Field(ge=0.0, default=0.0)


class ClassificationSchema(BaseModel):
    doc_type: Literal["invoice", "receipt", "other"]
    confidence: float = Field(ge=0.0, le=1.0)


class ExtractionFieldsSchema(BaseModel):
    vendor: str = Field(default="")
    invoice_number: str = Field(default="")
    date: str = Field(default="")
    currency: str = Field(default="USD")
    subtotal: float = Field(ge=0.0, default=0.0)
    tax: float = Field(ge=0.0, default=0.0)
    total: float = Field(ge=0.0, default=0.0)
    line_items: list[LineItemSchema] = Field(default_factory=list)


class ExtractionPayloadSchema(BaseModel):
    fields: ExtractionFieldsSchema
    confidences: dict[str, float] = Field(default_factory=dict)


class LLMCallMeta(BaseModel):
    model: str
    prompt_version: str
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
