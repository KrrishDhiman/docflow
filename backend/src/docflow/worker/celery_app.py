"""Celery application configured for reliable at-least-once task execution."""

import sys

from celery import Celery

from docflow.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "docflow",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["docflow.worker.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_connection_max_retries=2,
    broker_transport_options={
        "visibility_timeout": settings.celery_visibility_timeout,
        "max_retries": 1,
        "unacked_restore_interval": 2,
        "unacked_restore_throttle": 1,
    },
    result_backend_transport_options={"retry_policy": {"max_retries": 1}},
    task_track_started=True,
    # On Windows, Celery uses synchronous synloop where remote-control LISTEN events can
    # starve unacked message restoration; keep remote control enabled on Linux prefork/hub.
    worker_enable_remote_control=(sys.platform != "win32"),
)
