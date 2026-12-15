"""Duplicate detection API routes."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    get_client_ip,
    get_current_user,
    get_owned_version,
    rate_limit_api,
    require_csrf,
)
from app.core.config import Settings
from app.core.database import get_db
from app.models.analysis import AnalysisJob, DataQualityReport
from app.models.dataset import DatasetVersion
from app.models.user import User, UserSession
from app.schemas.analysis import DuplicateDetectionRequest, QualityReportResponse
from app.schemas.dataset import AnalysisJobResponse
from app.services.audit import record_audit
from app.services.data_loader import load_dataframe
from app.services.duplicates import detect_duplicates
from app.services.profiler import ANALYSIS_VERSION
from app.services.storage import PrivateStorage
from app.workers.runner import find_active_job, job_manager

router = APIRouter(
    prefix="/datasets/{dataset_id}",
    tags=["Duplicates"],
    dependencies=[Depends(rate_limit_api)],
)


def _execute_duplicates_job(db: Session, job: AnalysisJob, settings: Settings) -> None:
    version = db.get(DatasetVersion, job.dataset_version_id)
    if version is None:
        raise ValueError("Dataset version not found.")

    storage = PrivateStorage(settings)
    fmt = "csv" if version.storage_key.endswith(".csv") else "xlsx"
    df = load_dataframe(storage.resolve_safe_path(version.storage_key), fmt, settings)

    cfg = job.config or {}
    result = detect_duplicates(
        df,
        columns=cfg.get("columns"),
        trim_whitespace=cfg.get("trim_whitespace", True),
        case_insensitive=cfg.get("case_insensitive", True),
        strip_punctuation=cfg.get("strip_punctuation", False),
        enable_fuzzy=cfg.get("enable_fuzzy", False),
        fuzzy_threshold=cfg.get("fuzzy_threshold", 0.88),
    )

    report = DataQualityReport(
        owner_id=job.owner_id,
        dataset_id=job.dataset_id,
        dataset_version_id=version.id,
        job_id=job.id,
        report_type="duplicates",
        analysis_version=ANALYSIS_VERSION,
        summary=result["summary"],
        details=result["details"],
    )
    db.add(report)
    db.commit()


@router.post("/analyze/duplicates", response_model=AnalysisJobResponse)
def run_duplicate_detection(
    dataset_id: uuid.UUID,
    payload: DuplicateDetectionRequest,
    request: Request,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AnalysisJobResponse:
    user, _ = auth
    dataset, version = get_owned_version(dataset_id, payload.version_id, db, user)

    existing = find_active_job(db, dataset_version_id=version.id, job_type="duplicates")
    if existing is not None:
        return AnalysisJobResponse.model_validate(existing)

    job = AnalysisJob(
        owner_id=user.id,
        dataset_id=dataset.id,
        dataset_version_id=version.id,
        job_type="duplicates",
        status="queued",
        config=payload.model_dump(exclude={"version_id", "run_async"}),
    )
    db.add(job)
    db.flush()
    record_audit(
        db,
        action="analysis.duplicates_triggered",
        user_id=user.id,
        resource_type="dataset_version",
        resource_id=str(version.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(job)

    job_manager.submit_job(job.id, _execute_duplicates_job, sync=not payload.run_async)
    db.refresh(job)
    return AnalysisJobResponse.model_validate(job)


@router.get("/duplicates", response_model=QualityReportResponse)
def get_duplicate_report(
    dataset_id: uuid.UUID,
    version_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QualityReportResponse:
    dataset, version = get_owned_version(dataset_id, version_id, db, user)
    report = db.scalar(
        select(DataQualityReport)
        .where(
            DataQualityReport.dataset_id == dataset.id,
            DataQualityReport.dataset_version_id == version.id,
            DataQualityReport.owner_id == user.id,
            DataQualityReport.report_type == "duplicates",
        )
        .order_by(DataQualityReport.created_at.desc())
    )
    if report is None:
        raise HTTPException(
            status_code=404,
            detail="No duplicate detection report exists for this dataset version yet.",
        )
    return QualityReportResponse.model_validate(report)
