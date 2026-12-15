"""Bounded background job runner for non-blocking dataset analysis."""

import logging
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import SessionLocal
from app.core.security import utc_now
from app.models.analysis import AnalysisJob

logger = logging.getLogger(__name__)


class BackgroundJobManager:
    """ThreadPool-backed worker queue with bounded concurrency and duplicate-job protection."""

    def __init__(self, max_workers: int = 4) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="datatrust-worker")
        self._semaphore = threading.Semaphore(max_workers)
        self._session_factory: sessionmaker[Session] = SessionLocal

    def set_session_factory(self, factory: sessionmaker[Session]) -> None:
        self._session_factory = factory

    def submit_job(
        self,
        job_id: uuid.UUID,
        task_fn: Callable[[Session, AnalysisJob, Settings], None],
        *,
        sync: bool = False,
    ) -> None:
        """Schedule job execution in background worker (or synchronously when requested)."""
        if sync:
            self._execute(job_id, task_fn)
            return
        self._executor.submit(self._execute, job_id, task_fn)

    def _execute(
        self,
        job_id: uuid.UUID,
        task_fn: Callable[[Session, AnalysisJob, Settings], None],
    ) -> None:
        settings = get_settings()
        with self._semaphore:
            db = self._session_factory()
            try:
                job = db.get(AnalysisJob, job_id)
                if job is None:
                    return
                job.status = "running"
                job.started_at = utc_now()
                db.commit()

                task_fn(db, job, settings)

                job = db.get(AnalysisJob, job_id)
                if job is not None and job.status != "failed":
                    job.status = "completed"
                    job.completed_at = utc_now()
                    db.commit()
            except Exception as exc:
                logger.error(
                    "Background analysis job failed",
                    exc_info=exc,
                    extra={"extra_data": {"job_id": str(job_id)}},
                )
                db.rollback()
                job = db.get(AnalysisJob, job_id)
                if job is not None:
                    job.status = "failed"
                    job.error_message = str(exc)[:500]
                    job.completed_at = utc_now()
                    db.commit()
            finally:
                db.close()


job_manager = BackgroundJobManager(max_workers=get_settings().WORKER_CONCURRENCY)


def find_active_job(
    db: Session,
    *,
    dataset_version_id: uuid.UUID,
    job_type: str,
) -> AnalysisJob | None:
    """Prevent duplicate concurrent analysis jobs on the same dataset version."""
    return db.scalar(
        select(AnalysisJob).where(
            AnalysisJob.dataset_version_id == dataset_version_id,
            AnalysisJob.job_type == job_type,
            AnalysisJob.status.in_(("queued", "running")),
        )
    )
