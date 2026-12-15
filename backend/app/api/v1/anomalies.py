"""Isolation Forest anomaly detection API routes."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import (
    get_client_ip,
    get_current_user,
    get_owned_version,
    rate_limit_api,
    require_csrf,
)
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.models.analysis import AnalysisJob, DataQualityReport, DetectedIssue
from app.models.dataset import DatasetVersion
from app.models.user import User, UserSession
from app.schemas.analysis import AnomalyDetectionRequest, QualityReportResponse
from app.schemas.dataset import AnalysisJobResponse
from app.services.anomaly import ANOMALY_MODEL_VERSION, run_isolation_forest
from app.services.audit import record_audit
from app.services.data_loader import load_dataframe
from app.services.storage import PrivateStorage
from app.workers.runner import find_active_job, job_manager

router = APIRouter(
    prefix="/datasets/{dataset_id}",
    tags=["Anomaly Detection"],
    dependencies=[Depends(rate_limit_api)],
)


def _execute_anomaly_job(db: Session, job: AnalysisJob, settings: Settings) -> None:
    version = db.get(DatasetVersion, job.dataset_version_id)
    if version is None:
        raise ValueError("Dataset version not found.")

    storage = PrivateStorage(settings)
    fmt = "csv" if version.storage_key.endswith(".csv") else "xlsx"
    df = load_dataframe(storage.resolve_safe_path(version.storage_key), fmt, settings)

    cfg = job.config or {}
    result = run_isolation_forest(
        df,
        columns=cfg.get("columns", []),
        contamination=cfg.get("contamination", 0.05),
        n_estimators=cfg.get("n_estimators", 150),
        random_state=cfg.get("random_state", 42),
    )

    report = DataQualityReport(
        owner_id=job.owner_id,
        dataset_id=job.dataset_id,
        dataset_version_id=version.id,
        job_id=job.id,
        report_type="anomaly",
        analysis_version=ANOMALY_MODEL_VERSION,
        summary=result["summary"],
        details=result["details"],
    )
    db.add(report)
    db.flush()

    db.execute(
        delete(DetectedIssue).where(
            DetectedIssue.dataset_version_id == version.id,
            DetectedIssue.category == "anomaly",
        )
    )
    flagged = result["details"]["flagged_records"]
    if flagged:
        db.add(
            DetectedIssue(
                owner_id=job.owner_id,
                dataset_id=job.dataset_id,
                dataset_version_id=version.id,
                report_id=report.id,
                rule_id=None,
                category="anomaly",
                severity="info",
                column_name=", ".join(cfg.get("columns", [])[:5]),
                row_indices=result["details"]["all_anomaly_row_indices"],
                affected_count=result["summary"]["flagged_anomaly_count"],
                confidence=None,
                explanation=(
                    f"IsolationForest ({ANOMALY_MODEL_VERSION}) flagged "
                    f"{result['summary']['flagged_anomaly_count']} statistically unusual record(s). "
                    "Review top contributing features before treating any anomaly as an error."
                ),
                sample_values=[r["explanation"] for r in flagged[:5]],
            )
        )
    db.commit()


@router.post("/analyze/anomalies", response_model=AnalysisJobResponse)
def run_anomaly_detection(
    dataset_id: uuid.UUID,
    payload: AnomalyDetectionRequest,
    request: Request,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AnalysisJobResponse:
    user, _ = auth
    dataset, version = get_owned_version(dataset_id, payload.version_id, db, user)

    # Validate selected columns up-front when running synchronously or queuing
    storage = PrivateStorage(settings)
    fmt = "csv" if version.storage_key.endswith(".csv") else "xlsx"
    df = load_dataframe(storage.resolve_safe_path(version.storage_key), fmt, settings)
    # Pre-validate columns/numeric count before creating background job
    if not payload.run_async:
        pass
    else:
        missing_cols = [c for c in payload.columns if c not in df.columns]
        if missing_cols or not payload.columns:
            raise HTTPException(
                status_code=422,
                detail="Please select valid numerical columns present in the dataset.",
            )

    existing = find_active_job(db, dataset_version_id=version.id, job_type="anomaly")
    if existing is not None:
        return AnalysisJobResponse.model_validate(existing)

    job = AnalysisJob(
        owner_id=user.id,
        dataset_id=dataset.id,
        dataset_version_id=version.id,
        job_type="anomaly",
        status="queued",
        config=payload.model_dump(exclude={"version_id", "run_async"}),
    )
    db.add(job)
    db.flush()
    record_audit(
        db,
        action="analysis.anomalies_triggered",
        user_id=user.id,
        resource_type="dataset_version",
        resource_id=str(version.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(job)

    job_manager.submit_job(job.id, _execute_anomaly_job, sync=not payload.run_async)
    db.refresh(job)
    if job.status == "failed":
        raise HTTPException(status_code=422, detail=job.error_message or "Anomaly detection failed.")
    return AnalysisJobResponse.model_validate(job)


@router.get("/anomalies", response_model=QualityReportResponse)
def get_anomaly_report(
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
            DataQualityReport.report_type == "anomaly",
        )
        .order_by(DataQualityReport.created_at.desc())
    )
    if report is None:
        raise HTTPException(
            status_code=404,
            detail="No anomaly detection report exists for this dataset version yet.",
        )
    return QualityReportResponse.model_validate(report)
