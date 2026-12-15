"""Data drift monitoring API routes comparing a valid reference dataset to a target dataset."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    get_client_ip,
    get_current_user,
    get_owned_dataset,
    get_owned_version,
    rate_limit_api,
    require_csrf,
)
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.models.analysis import DriftReport
from app.models.user import User, UserSession
from app.schemas.analysis import DriftComparisonRequest, DriftReportResponse
from app.services.audit import record_audit
from app.services.data_loader import load_dataframe
from app.services.drift import compute_drift
from app.services.storage import PrivateStorage

router = APIRouter(
    prefix="/datasets/{dataset_id}/drift",
    tags=["Drift Monitoring"],
    dependencies=[Depends(rate_limit_api)],
)


@router.post("/compare", response_model=DriftReportResponse, status_code=status.HTTP_201_CREATED)
def compare_dataset_drift(
    dataset_id: uuid.UUID,
    payload: DriftComparisonRequest,
    request: Request,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DriftReportResponse:
    user, _ = auth
    target_ds, target_ver = get_owned_version(dataset_id, payload.target_version_id, db, user)
    ref_ds, ref_ver = get_owned_version(
        payload.reference_dataset_id, payload.reference_version_id, db, user
    )

    if ref_ver.id == target_ver.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot compare a dataset version against itself; select a distinct reference dataset or version.",
        )

    storage = PrivateStorage(settings)
    ref_fmt = "csv" if ref_ver.storage_key.endswith(".csv") else "xlsx"
    tgt_fmt = "csv" if target_ver.storage_key.endswith(".csv") else "xlsx"

    ref_df = load_dataframe(storage.resolve_safe_path(ref_ver.storage_key), ref_fmt, settings)
    tgt_df = load_dataframe(storage.resolve_safe_path(target_ver.storage_key), tgt_fmt, settings)

    if ref_df.empty or tgt_df.empty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both reference and target datasets must contain rows for drift comparison.",
        )

    result = compute_drift(
        ref_df,
        tgt_df,
        psi_threshold=payload.psi_threshold,
        ks_alpha=payload.ks_alpha,
        missing_delta_threshold=payload.missing_delta_threshold,
        categorical_js_threshold=payload.categorical_js_threshold,
    )

    report = DriftReport(
        owner_id=user.id,
        reference_dataset_id=ref_ds.id,
        reference_version_id=ref_ver.id,
        target_dataset_id=target_ds.id,
        target_version_id=target_ver.id,
        overall_drift_detected=result["overall_drift_detected"],
        drifted_column_count=result["drifted_column_count"],
        thresholds=result["thresholds"],
        column_results=result["column_results"],
        summary=result["summary"],
    )
    db.add(report)
    db.flush()
    record_audit(
        db,
        action="drift.compared",
        user_id=user.id,
        resource_type="drift_report",
        resource_id=str(report.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(report)
    return DriftReportResponse.model_validate(report)


@router.get("", response_model=list[DriftReportResponse])
def list_drift_reports(
    dataset_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DriftReportResponse]:
    dataset = get_owned_dataset(dataset_id, db, user)
    reports = db.scalars(
        select(DriftReport)
        .where(
            DriftReport.target_dataset_id == dataset.id,
            DriftReport.owner_id == user.id,
        )
        .order_by(DriftReport.created_at.desc())
        .limit(50)
    ).all()
    return [DriftReportResponse.model_validate(r) for r in reports]
