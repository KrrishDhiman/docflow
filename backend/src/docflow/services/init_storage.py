"""Ensure S3/MinIO bucket exists during stack bootstrap."""

from docflow.core.config import get_settings
from docflow.services.storage import S3StorageService


def main() -> None:
    settings = get_settings()
    svc = S3StorageService(settings)
    svc.ensure_bucket()


if __name__ == "__main__":
    main()
