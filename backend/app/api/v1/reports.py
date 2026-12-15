"""Reports listing and formula-injection-safe CSV/XLSX/JSON export routes."""

import json
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    get_client_ip,
    get_current_user,
    get_owned_dataset,
    get_owned_version,
    rate_limit_api,
)
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.models.analysis import DataQualityReport, DriftReport
from app.models.user import User
from app.schemas.analysis import DriftReportResponse, QualityReportResponse
from app.services.audit import record_audit
from app.services.data_loader import load_dataframe
from app.services.exporter import (
    export_dataframe_to_csv_bytes,
    export_dataframe_to_xlsx_bytes,
    export_report_to_xlsx_bytes,
)
from app.services.storage import PrivateStorage

router = APIRouter(
    prefix="/datasets/{dataset_id}",
    tags=["Reports & Exports"],
    dependencies=[Depends(rate_limit_api)],
)


@router.get("/reports", response_model=dict)
def list_all_reports(
    dataset_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    dataset = get_owned_dataset(dataset_id, db, user)
    quality_reports = db.scalars(
        select(DataQualityReport)
        .where(
            DataQualityReport.dataset_id == dataset.id,
            DataQualityReport.owner_id == user.id,
        )
        .order_by(DataQualityReport.created_at.desc())
        .limit(50)
    ).all()
    drift_reports = db.scalars(
        select(DriftReport)
        .where(
            DriftReport.target_dataset_id == dataset.id,
            DriftReport.owner_id == user.id,
        )
        .order_by(DriftReport.created_at.desc())
        .limit(20)
    ).all()
    return {
        "quality_reports": [
            QualityReportResponse.model_validate(r).model_dump(mode="json")
            for r in quality_reports
        ],
        "drift_reports": [
            DriftReportResponse.model_validate(r).model_dump(mode="json")
            for r in drift_reports
        ],
    }


@router.get("/export")
def export_dataset_file(
    dataset_id: uuid.UUID,
    request: Request,
    format: Literal["csv", "xlsx"] = Query(default="csv"),
    version_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    dataset, version = get_owned_version(dataset_id, version_id, db, user)
    storage = PrivateStorage(settings)
    src_fmt = "csv" if version.storage_key.endswith(".csv") else "xlsx"
    df = load_dataframe(storage.resolve_safe_path(version.storage_key), src_fmt, settings)

    if format == "csv":
        content = export_dataframe_to_csv_bytes(df)
        media_type = "text/csv; charset=utf-8"
        ext = "csv"
    else:
        content = export_dataframe_to_xlsx_bytes(df, sheet_name=f"v{version.version_number}")
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ext = "xlsx"

    record_audit(
        db,
        action="dataset.exported",
        user_id=user.id,
        resource_type="dataset_version",
        resource_id=str(version.id),
        ip_address=get_client_ip(request),
        details={"format": format},
    )
    db.commit()

    safe_filename = f"datatrust_{dataset.id}_v{version.version_number}.{ext}"
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'},
    )


@router.get("/reports/export")
def export_reports_bundle(
    dataset_id: uuid.UUID,
    request: Request,
    format: Literal["json", "xlsx"] = Query(default="json"),
    version_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    dataset, version = get_owned_version(dataset_id, version_id, db, user)
    reports = db.scalars(
        select(DataQualityReport)
        .where(
            DataQualityReport.dataset_id == dataset.id,
            DataQualityReport.dataset_version_id == version.id,
            DataQualityReport.owner_id == user.id,
        )
        .order_by(DataQualityReport.created_at.desc())
    ).all()

    latest_by_type: dict[str, dict] = {}
    for r in reports:
        if r.report_type not in latest_by_type:
            latest_by_type[r.report_type] = {
                "overall_score": r.overall_score,
                "dimension_scores": r.dimension_scores,
                "summary": r.summary,
                "analysis_version": r.analysis_version,
                "created_at": str(r.created_at),
            }

    payload = {
        "dataset_id": str(dataset.id),
        "dataset_name": dataset.name,
        "version_number": version.version_number,
        "reports": latest_by_type,
    }

    record_audit(
        db,
        action="reports.exported",
        user_id=user.id,
        resource_type="dataset_version",
        resource_id=str(version.id),
        ip_address=get_client_ip(request),
        details={"format": format},
    )
    db.commit()

    if format == "json":
        return Response(
            content=json.dumps(payload, indent=2, default=str).encode("utf-8"),
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="datatrust_report_{dataset.id}_v{version.version_number}.json"'
            },
        )

    xlsx_bytes = export_report_to_xlsx_bytes(
        {
            "dataset_name": dataset.name,
            "version_number": version.version_number,
            **{k: v.get("summary", {}) for k, v in latest_by_type.items()},
        }
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="datatrust_report_{dataset.id}_v{version.version_number}.xlsx"'
        },
    )
