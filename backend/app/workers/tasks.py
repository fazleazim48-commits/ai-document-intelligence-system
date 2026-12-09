import logging
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from celery import Celery

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.models import Document, ProcessingJob, ProcessingStatus
from app.workers.pipeline import _log_history, run_document_pipeline

logger = logging.getLogger("doc_intel.workers")
settings = get_settings()

celery_app = Celery(
    "doc_intel_worker",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    task_reject_on_worker_lost=True,
)

# ThreadPool fallback for local development when Redis/Celery is not running
_local_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="doc-worker")


@celery_app.task(
    name="process_document_task",
    bind=True,
    max_retries=2,
    default_retry_delay=5,
)
def process_document_celery_task(self, document_id: str, job_id: Optional[str] = None):
    try:
        run_document_pipeline(document_id, job_id)
    except Exception as exc:
        if job_id:
            db = SessionLocal()
            try:
                job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
                if job:
                    job.retry_count += 1
                    db.commit()
            finally:
                db.close()
        raise self.retry(exc=exc)


def _run_with_local_retry(document_id: str, job_id: str, max_retries: int) -> None:
    attempt = 0
    while True:
        run_document_pipeline(document_id, job_id)
        db = SessionLocal()
        try:
            doc = db.query(Document).filter(Document.id == document_id).first()
            job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
            # Only retry unexpected runtime errors, not permanent corrupted-file ValueErrors
            should_retry = (
                doc is not None
                and doc.processing_status == ProcessingStatus.FAILED.value
                and doc.error_message
                and "LLM API request failed" in doc.error_message
                and attempt < max_retries
            )
            if not should_retry:
                break
            attempt += 1
            if job:
                job.retry_count = attempt
                job.status = ProcessingStatus.QUEUED.value
                db.commit()
            _log_history(db, document_id, "RETRY", "QUEUED", f"Retrying job (attempt {attempt}/{max_retries}).", job_id)
        finally:
            db.close()


def enqueue_document_processing(document_id: str, db) -> ProcessingJob:
    """Enqueue document processing via Celery/Redis if enabled, else local ThreadPool fallback."""
    use_celery = settings.USE_CELERY
    queue_backend = "celery_redis" if use_celery else "local_async_pool"

    job = ProcessingJob(
        document_id=document_id,
        queue_backend=queue_backend,
        status=ProcessingStatus.QUEUED.value,
        max_retries=settings.MAX_JOB_RETRIES,
    )
    db.add(job)

    doc = db.query(Document).filter(Document.id == document_id).first()
    if doc:
        doc.processing_status = ProcessingStatus.QUEUED.value
    db.commit()
    db.refresh(job)

    _log_history(db, document_id, "QUEUE", "QUEUED", f"Enqueued job via {queue_backend}.", job.id)

    if use_celery:
        try:
            async_res = process_document_celery_task.delay(document_id, job.id)
            job.task_id = str(async_res.id)
            db.commit()
            return job
        except Exception as exc:
            logger.warning("Celery dispatch failed (%s), falling back to local async pool.", exc)
            job.queue_backend = "local_async_fallback"
            db.commit()

    if os.environ.get("VERCEL") == "1":
        # Serverless containers freeze background threads after returning a response;
        # execute inline so document processing finishes deterministically.
        job.queue_backend = "vercel_inline"
        db.commit()
        run_document_pipeline(document_id, job.id)
        return job

    future = _local_executor.submit(_run_with_local_retry, document_id, job.id, settings.MAX_JOB_RETRIES)
    job.task_id = f"local-{id(future)}"
    db.commit()
    return job
