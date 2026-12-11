"""S3 / MinIO object storage adapter supporting internal & public presigned URLs."""

from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from docflow.core.config import Settings, get_settings

if TYPE_CHECKING:
    from mypy_boto3_s3.type_defs import ObjectIdentifierTypeDef

ALLOWED_MIME_TYPES: dict[str, set[str]] = {
    "application/pdf": {".pdf"},
    "image/png": {".png"},
    "image/jpeg": {".jpg", ".jpeg"},
    "image/webp": {".webp"},
}


class StorageProtocol(Protocol):
    def create_presigned_put_url(
        self, key: str, content_type: str, expires_in: int | None = None
    ) -> str: ...

    def create_presigned_get_url(self, key: str, expires_in: int | None = None) -> str: ...

    def head_object(self, key: str) -> int: ...

    def get_object_bytes(self, key: str) -> bytes: ...

    def put_object_bytes(self, key: str, data: bytes, content_type: str) -> None: ...

    def delete_object(self, key: str) -> None: ...

    def delete_prefix(self, prefix: str) -> None: ...


def sanitize_filename(filename: str) -> str:
    """Strip directory traversal and unsafe characters from an uploaded filename."""
    base = Path(filename).name.strip()
    cleaned = "".join(c if c.isalnum() or c in {".", "-", "_"} else "_" for c in base)
    return cleaned or "document.pdf"


def sniff_mime_type(data: bytes) -> str | None:
    """Verify actual file signature bytes to prevent disguised payloads."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class S3StorageService:
    """Boto3 S3 storage wrapper compatible with MinIO, AWS S3, and GCS S3-interop."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        cfg = Config(signature_version="s3v4", s3={"addressing_style": "path"})
        self._internal = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=cfg,
        )
        self._public = boto3.client(
            "s3",
            endpoint_url=settings.s3_public_endpoint_url,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=cfg,
        )

    def ensure_bucket(self) -> None:
        try:
            self._internal.head_bucket(Bucket=self._settings.s3_bucket)
        except ClientError:
            self._internal.create_bucket(Bucket=self._settings.s3_bucket)

    def create_presigned_put_url(
        self, key: str, content_type: str, expires_in: int | None = None
    ) -> str:
        ttl = expires_in or self._settings.presigned_expire_seconds
        return self._public.generate_presigned_url(
            ClientMethod="put_object",
            Params={
                "Bucket": self._settings.s3_bucket,
                "Key": key,
                "ContentType": content_type,
            },
            ExpiresIn=ttl,
        )

    def create_presigned_get_url(self, key: str, expires_in: int | None = None) -> str:
        ttl = expires_in or self._settings.presigned_expire_seconds
        return self._public.generate_presigned_url(
            ClientMethod="get_object",
            Params={
                "Bucket": self._settings.s3_bucket,
                "Key": key,
            },
            ExpiresIn=ttl,
        )

    def head_object(self, key: str) -> int:
        meta = self._internal.head_object(Bucket=self._settings.s3_bucket, Key=key)
        return int(meta["ContentLength"])

    def get_object_bytes(self, key: str) -> bytes:
        resp = self._internal.get_object(Bucket=self._settings.s3_bucket, Key=key)
        return bytes(resp["Body"].read())

    def put_object_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self._internal.put_object(
            Bucket=self._settings.s3_bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

    def delete_object(self, key: str) -> None:
        self._internal.delete_object(Bucket=self._settings.s3_bucket, Key=key)

    def delete_prefix(self, prefix: str) -> None:
        paginator = self._internal.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self._settings.s3_bucket, Prefix=prefix):
            objects: list[ObjectIdentifierTypeDef] = [
                {"Key": obj["Key"]} for obj in page.get("Contents", [])
            ]
            if objects:
                self._internal.delete_objects(
                    Bucket=self._settings.s3_bucket,
                    Delete={"Objects": objects},
                )


_storage_override: StorageProtocol | None = None


def set_storage_override(storage: StorageProtocol | None) -> None:
    """Override storage backend in unit/integration tests."""
    global _storage_override
    _storage_override = storage


def get_storage() -> StorageProtocol:
    if _storage_override is not None:
        return _storage_override
    return S3StorageService(get_settings())
