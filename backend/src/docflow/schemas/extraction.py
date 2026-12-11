"""Pydantic schemas for document extraction, validation, and LLM outputs."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LineItemSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1)
    quantity: float = Field(ge=0.0, default=1.0)
    unit_price: float = Field(ge=0.0, default=0.0)
    amount: float = Field(ge=0.0, default=0.0)


class ClassificationSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_type: Literal["invoice", "receipt", "other"]
    confidence: float = Field(ge=0.0, le=1.0)


class ExtractionFieldsSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vendor: str = Field(default="")
    invoice_number: str = Field(default="")
    date: str = Field(default="")
    currency: str = Field(default="USD")
    subtotal: float = Field(ge=0.0, default=0.0)
    tax: float = Field(ge=0.0, default=0.0)
    total: float = Field(ge=0.0, default=0.0)
    line_items: list[LineItemSchema] = Field(default_factory=list)


class ExtractionConfidencesSchema(BaseModel):
    """Explicit per-field confidence schema compatible with strict structured outputs."""

    model_config = ConfigDict(extra="forbid")

    vendor: float = Field(ge=0.0, le=1.0, default=0.8)
    invoice_number: float = Field(ge=0.0, le=1.0, default=0.8)
    date: float = Field(ge=0.0, le=1.0, default=0.8)
    currency: float = Field(ge=0.0, le=1.0, default=0.8)
    subtotal: float = Field(ge=0.0, le=1.0, default=0.8)
    tax: float = Field(ge=0.0, le=1.0, default=0.8)
    total: float = Field(ge=0.0, le=1.0, default=0.8)
    line_items: float = Field(ge=0.0, le=1.0, default=0.8)


class StructuredExtractionPayloadSchema(BaseModel):
    """Strict structured-output schema without open additionalProperties dictionaries."""

    model_config = ConfigDict(extra="forbid")

    fields: ExtractionFieldsSchema
    confidences: ExtractionConfidencesSchema = Field(default_factory=ExtractionConfidencesSchema)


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
