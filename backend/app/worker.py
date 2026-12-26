"""Celery worker. Redis is the broker; jobs are acked late so a crashed worker's job is
re-delivered, and failed jobs are retried with exponential backoff before being marked failed.

Run:  celery -A app.worker worker --pool=threads --concurrency=2 -l info
(thread pool so each job can itself fan out page-level OCR to a process pool.)
"""
import logging
from contextlib import contextmanager

import redis
from celery import Celery

from .config import get_settings

settings = get_settings()
TIME_LIMIT = 60 * 60 * 3
celery_app = Celery("docintel", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,          # long jobs: don't hoard
    task_time_limit=TIME_LIMIT,            # hard cap for a 1000-page scan
    task_soft_time_limit=TIME_LIMIT - 60,
    # Redis re-delivers an unacked message after the visibility timeout (default 1 h). With
    # acks_late, a job longer than that would run twice, so the timeout must exceed the time limit.
    broker_transport_options={"visibility_timeout": TIME_LIMIT + 1800},
    broker_connection_retry_on_startup=True,
    result_expires=3600,
)
log = logging.getLogger(__name__)


_redis = None


@contextmanager
def document_lock(document_id: str):
    """One run per document at a time, even if the broker delivers a message twice.
    Yields False when another worker already holds the lock."""
    global _redis
    _redis = _redis or redis.Redis.from_url(settings.redis_url)
    key, token = f"docintel:lock:{document_id}", object().__repr__()
    got = _redis.set(key, token, nx=True, ex=TIME_LIMIT + 300)
    try:
        yield bool(got)
    finally:
        if got and _redis.get(key) == token.encode():
            _redis.delete(key)


@celery_app.task(name="process_document", bind=True, max_retries=2, default_retry_delay=10)
def process_document_task(self, document_id: str) -> str:
    from .pipeline.service import process_document

    try:
        with document_lock(document_id) as mine:
            if not mine:
                log.warning("document %s is already being processed; duplicate delivery skipped", document_id)
                return "skipped: already running"
            return process_document(document_id)
    except Exception as e:  # infrastructure errors (DB down...) -> retry with backoff
        log.exception("task crashed")
        raise self.retry(exc=e, countdown=10 * (2 ** self.request.retries))


def enqueue(document_id: str) -> None:
    process_document_task.delay(document_id)
