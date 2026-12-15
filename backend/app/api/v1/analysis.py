"""Validation, quality scoring, issue retrieval, and background job status routes."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.deps import (
    get_client_ip,
    get_current_user,
    get_owned_dataset,
    get_owned_version,
    rate_limit_api,
    require_csrf,
)
from app.core.config import Settings
from app.core.database import get_db
from app.models.analysis import (
    AnalysisJob,
    DataQualityReport,
    DetectedIssue,
    ValidationRule,
)
from app.models.dataset import DatasetVersion
from app.models.user import User, UserSession
from app.schemas.analysis import (
    DetectedIssueResponse,
    QualityAnalysisRequest,
    QualityReportResponse,
)
from app.schemas.common import PaginatedResponse
from app.schemas.dataset import AnalysisJobResponse
from app.services.audit import record_audit
from app.services.data_loader import load_dataframe
from app.services.profiler import ANALYSIS_VERSION
from app.services.scorer import compute_quality_score
from app.services.storage import PrivateStorage
from app.services.validator import run_validation
from app.workers.runner import find_active_job, job_manager

router = APIRouter(tags=["Quality & Jobs"], dependencies=[Depends(rate_limit_api)])


def _execute_quality_job(db: Session, job: AnalysisJob, settings: Settings) -> None:
    version = db.get(DatasetVersion, job.dataset_version_id)
    if version is None:
        raise ValueError("Dataset version not found.")

    storage = PrivateStorage(settings)
    fmt = "csv" if version.storage_key.endswith(".csv") else "xlsx"
    df = load_dataframe(storage.resolve_safe_path(version.storage_key), fmt, settings)

    rules = db.scalars(
        select(ValidationRule).where(
            ValidationRule.dataset_id == version.dataset_id,
            ValidationRule.owner_id == job.owner_id,
            ValidationRule.is_enabled.is_(True),
        )
    ).all()

    validation_res = run_validation(
        df,
        columns_schema=version.columns_schema,
        user_rules=list(rules),
    )
    accuracy_evaluated = any(r.rule_type == "accuracy_reference" for r in rules)
    weights = (job.config or {}).get("weights")
    score_res = compute_quality_score(
        df,
        validation_issues=validation_res["issues"],
        weights=weights,
        accuracy_rule_evaluated=accuracy_evaluated,
    )

    report = DataQualityReport(
        owner_id=job.owner_id,
        dataset_id=job.dataset_id,
        dataset_version_id=version.id,
        job_id=job.id,
        report_type="quality_score",
        analysis_version=ANALYSIS_VERSION,
        overall_score=score_res["overall_score"],
        dimension_scores=score_res["dimension_scores"],
        summary={**score_res["summary"], **validation_res["summary"]},
        details={"issues_count": len(validation_res["issues"])},
    )
    db.add(report)
    db.flush()

    # Replace prior validation/missing/format/consistency/accuracy issues for this version
    db.execute(
        delete(DetectedIssue).where(
            DetectedIssue.dataset_version_id == version.id,
            DetectedIssue.category.in_(
                ("missing", "validation", "format", "consistency", "accuracy")
            ),
        )
    )
    for issue in validation_res["issues"]:
        db.add(
            DetectedIssue(
                owner_id=job.owner_id,
                dataset_id=job.dataset_id,
                dataset_version_id=version.id,
                report_id=report.id,
                rule_id=issue.get("rule_id"),
                category=issue["category"],
                severity=issue["severity"],
                column_name=issue.get("column_name"),
                row_indices=issue["row_indices"],
                affected_count=issue["affected_count"],
                confidence=issue.get("confidence"),
                explanation=issue["explanation"],
                sample_values=issue.get("sample_values", []),
            )
        )
    db.commit()


@router.post("/datasets/{dataset_id}/analyze/quality", response_model=AnalysisJobResponse)
def trigger_quality_analysis(
    dataset_id: uuid.UUID,
    payload: QualityAnalysisRequest,
    request: Request,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AnalysisJobResponse:
    user, _ = auth
    dataset, version = get_owned_version(dataset_id, payload.version_id, db, user)

    existing = find_active_job(db, dataset_version_id=version.id, job_type="quality_score")
    if existing is not None:
        return AnalysisJobResponse.model_validate(existing)

    job = AnalysisJob(
        owner_id=user.id,
        dataset_id=dataset.id,
        dataset_version_id=version.id,
        job_type="quality_score",
        status="queued",
        config={"weights": payload.weights} if payload.weights else {},
    )
    db.add(job)
    db.flush()
    record_audit(
        db,
        action="analysis.quality_triggered",
        user_id=user.id,
        resource_type="dataset_version",
        resource_id=str(version.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(job)

    job_manager.submit_job(job.id, _execute_quality_job, sync=not payload.run_async)
    db.refresh(job)
    return AnalysisJobResponse.model_validate(job)


@router.get("/datasets/{dataset_id}/quality", response_model=QualityReportResponse)
def get_quality_report(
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
            DataQualityReport.report_type == "quality_score",
        )
        .order_by(DataQualityReport.created_at.desc())
    )
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No quality score report exists for this dataset version yet.",
        )
    return QualityReportResponse.model_validate(report)


@router.get("/datasets/{dataset_id}/issues", response_model=PaginatedResponse[DetectedIssueResponse])
def list_detected_issues(
    dataset_id: uuid.UUID,
    version_id: uuid.UUID | None = Query(default=None),
    category: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[DetectedIssueResponse]:
    dataset, version = get_owned_version(dataset_id, version_id, db, user)
    filters = [
        DetectedIssue.dataset_id == dataset.id,
        DetectedIssue.dataset_version_id == version.id,
        DetectedIssue.owner_id == user.id,
    ]
    if category:
        filters.append(DetectedIssue.category == category)

    total = db.scalar(select(func.count(DetectedIssue.id)).where(*filters)) or 0
    rows = db.scalars(
        select(DetectedIssue)
        .where(*filters)
        .order_by(DetectedIssue.affected_count.desc(), DetectedIssue.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse(
        items=[DetectedIssueResponse.model_validate(r) for r in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )


@router.get("/datasets/{dataset_id}/jobs", response_model=list[AnalysisJobResponse])
def list_dataset_jobs(
    dataset_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AnalysisJobResponse]:
    dataset = get_owned_dataset(dataset_id, db, user)
    jobs = db.scalars(
        select(AnalysisJob)
        .where(AnalysisJob.dataset_id == dataset.id, AnalysisJob.owner_id == user.id)
        .order_by(AnalysisJob.created_at.desc())
        .limit(50)
    ).all()
    return [AnalysisJobResponse.model_validate(j) for j in jobs]


@router.get("/jobs/{job_id}", response_model=AnalysisJobResponse)
def get_job_status(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalysisJobResponse:
    job = db.scalar(
        select(AnalysisJob).where(AnalysisJob.id == job_id, AnalysisJob.owner_id == user.id)
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Analysis job not found.")
    return AnalysisJobResponse.model_validate(job)
