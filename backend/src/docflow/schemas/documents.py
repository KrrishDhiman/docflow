"""Pydantic schemas for document uploads, listing, jobs, and exports."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UploadUrlRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=512)
    mime_type: str = Field(min_length=3, max_length=128)
    file_size_bytes: int = Field(gt=0)


class UploadUrlResponse(BaseModel):
    document_id: uuid.UUID
    upload_url: str
    storage_key: str
    expires_in: int


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    filename: str
    storage_key: str
    sha256: str | None
    mime_type: str
    file_size_bytes: int
    page_count: int
    status: str
    doc_type: str
    error: str | None
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentOut]
    total: int


class FileUrlResponse(BaseModel):
    document_id: uuid.UUID
    url: str
    mime_type: str
    page_count: int
    page_image_urls: list[str]
    expires_in: int


class ReprocessResponse(BaseModel):
    document_id: uuid.UUID
    job_id: uuid.UUID
    status: str
