"""Celery worker. Redis is the broker; jobs are acked late so a crashed worker's job is
re-delivered, and failed jobs are retried with exponential backoff before being marked failed.

Run:  celery -A app.worker worker --pool=threads --concurrency=2 -l info
(thread pool so each job can itself fan out page-level OCR to a process pool.)
"""
import logging
import threading
import uuid
from contextlib import contextmanager

import redis
from celery import Celery

from .config import get_settings

settings = get_settings()
TIME_LIMIT = 60 * 60 * 3
JOB_DEADLINE = TIME_LIMIT - 120   # seconds a single job may run (1000-page scans fit easily)
celery_app = Celery("docintel", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,          # long jobs: don't hoard
    # note: the thread pool does not enforce task time limits; process_document stops itself at
    # JOB_DEADLINE (pipeline/service.py), well before the broker would re-deliver the message
    # Redis re-delivers an unacked message after the visibility timeout (default 1 h). With
    # acks_late, a job longer than that would run twice, so the timeout must exceed the time limit.
    broker_transport_options={"visibility_timeout": TIME_LIMIT + 1800},
    broker_connection_retry_on_startup=True,
    result_expires=3600,
)
log = logging.getLogger(__name__)


_redis = None
LOCK_TTL = 120          # seconds; refreshed every LOCK_TTL/4 while the job runs, so a crashed
                        # worker's lock expires within ~2 minutes and the document can be retried


def _r():
    global _redis
    _redis = _redis or redis.Redis.from_url(settings.redis_url)
    return _redis


def lock_key(document_id: str) -> str:
    return f"docintel:lock:{document_id}"


def is_running(document_id: str) -> bool:
    """True while a live worker holds the document's lock (used to tell stuck jobs from busy ones)."""
    try:
        return bool(_r().exists(lock_key(document_id)))
    except redis.RedisError:
        return True   # cannot tell: be conservative


@contextmanager
def document_lock(document_id: str):
    """One run per document at a time, even if the broker delivers a message twice.
    Yields False when another worker already holds the lock. A heartbeat thread keeps the
    lock alive while the job runs."""
    r = _r()
    key, token = lock_key(document_id), uuid.uuid4().hex
    got = r.set(key, token, nx=True, ex=LOCK_TTL)
    stop = threading.Event()

    def beat():
        while not stop.wait(LOCK_TTL / 4):
            try:
                if r.get(key) == token.encode():
                    r.expire(key, LOCK_TTL)
                else:
                    return
            except redis.RedisError:
                pass

    hb = threading.Thread(target=beat, daemon=True) if got else None
    if hb:
        hb.start()
    try:
        yield bool(got)
    finally:
        stop.set()
        try:
            if got and r.get(key) == token.encode():
                r.delete(key)
        except redis.RedisError:
            pass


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
        raise self.retry(exc=e, countdown=10 * (2 ** self.request.retries)) from e


class QueueUnavailable(RuntimeError):
    pass


def enqueue(document_id: str) -> None:
    try:
        process_document_task.delay(document_id)
    except Exception as e:  # broker down: the caller marks the document failed (retryable later)
        log.error("could not queue %s: %s", document_id, e)
        raise QueueUnavailable("could not queue job: broker unavailable") from e
