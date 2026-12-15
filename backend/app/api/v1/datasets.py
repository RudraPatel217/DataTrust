"""Dataset upload, metadata, preview, version listing, retention, and deletion routes."""

import tempfile
import uuid
from datetime import timedelta
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import func, select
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
from app.core.security import utc_now
from app.models.analysis import AnalysisJob, DataQualityReport
from app.models.dataset import Dataset, DatasetVersion
from app.models.user import User, UserSession
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.dataset import (
    DatasetDetail,
    DatasetPreviewResponse,
    DatasetSummary,
    DatasetUpdateRequest,
    DatasetVersionSummary,
    ProfilingReportResponse,
)
from app.services.audit import record_audit
from app.services.data_loader import dataframe_preview, load_dataframe, parse_in_isolated_subprocess
from app.services.file_validator import (
    detect_declared_format,
    sanitize_display_filename,
    validate_file_content,
)
from app.services.profiler import ANALYSIS_VERSION, profile_dataframe
from app.services.storage import PrivateStorage

router = APIRouter(prefix="/datasets", tags=["Datasets"], dependencies=[Depends(rate_limit_api)])


def _to_summary(dataset: Dataset, latest_version: DatasetVersion | None) -> DatasetSummary:
    return DatasetSummary(
        id=dataset.id,
        name=dataset.name,
        description=dataset.description,
        original_filename=dataset.original_filename,
        file_format=dataset.file_format,
        status=dataset.status,
        retention_days=dataset.retention_days,
        expires_at=dataset.expires_at,
        created_at=dataset.created_at,
        updated_at=dataset.updated_at,
        latest_version=DatasetVersionSummary.model_validate(latest_version)
        if latest_version is not None
        else None,
    )


@router.post("/upload", response_model=DatasetDetail, status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    request: Request,
    file: UploadFile = File(...),
    name: str | None = Form(default=None, max_length=200),
    description: str | None = Form(default=None, max_length=2000),
    retention_days: int | None = Form(default=None, ge=1, le=3650),
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DatasetDetail:
    user, _ = auth
    file_format = detect_declared_format(file.filename)
    display_filename = sanitize_display_filename(file.filename)
    dataset_name = (name or Path(display_filename).stem).strip()[:200] or "Untitled Dataset"
    eff_retention = retention_days or settings.DEFAULT_RETENTION_DAYS

    storage = PrivateStorage(settings)
    dataset_id = uuid.uuid4()
    version_id = uuid.uuid4()
    storage_key = storage.build_key(user.id, dataset_id, version_id, file_format)

    tmp_file_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            delete=False, suffix=f".{file_format}", prefix="dt_upload_"
        ) as tmp:
            tmp_file_path = Path(tmp.name)
            total_written = 0
            while chunk := await file.read(65536):
                total_written += len(chunk)
                if total_written > settings.MAX_UPLOAD_SIZE_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_BYTES} bytes.",
                    )
                tmp.write(chunk)

        validate_file_content(tmp_file_path, file_format, settings)
        parsed_meta = parse_in_isolated_subprocess(tmp_file_path, file_format, settings)
        file_sha256, file_size = storage.save_from_temp(tmp_file_path, storage_key)
    except Exception:
        storage.delete_dataset_tree(user.id, dataset_id)
        raise
    finally:
        await file.close()
        if tmp_file_path is not None and tmp_file_path.exists():
            tmp_file_path.unlink(missing_ok=True)

    now = utc_now()
    try:
        dataset = Dataset(
            id=dataset_id,
            owner_id=user.id,
            name=dataset_name,
            description=description.strip() if description else None,
            original_filename=display_filename,
            file_format=file_format,
            status="ready",
            retention_days=eff_retention,
            expires_at=now + timedelta(days=eff_retention),
        )
        version = DatasetVersion(
            id=version_id,
            dataset_id=dataset_id,
            version_number=1,
            source_type="raw_upload",
            storage_key=storage_key,
            file_sha256=file_sha256,
            file_size_bytes=file_size,
            row_count=parsed_meta["row_count"],
            column_count=parsed_meta["column_count"],
            columns_schema=parsed_meta["columns_schema"],
            created_by_user_id=user.id,
        )
        db.add(dataset)
        db.flush()
        db.add(version)
        db.flush()

        # Automatically compute initial profiling report so upload yields immediate insight
        stored_path = storage.resolve_safe_path(storage_key)
        df = load_dataframe(stored_path, file_format, settings)
        profile_data = profile_dataframe(df, parsed_meta["columns_schema"])
        job = AnalysisJob(
            owner_id=user.id,
            dataset_id=dataset.id,
            dataset_version_id=version.id,
            job_type="profiling",
            status="completed",
            config={},
            started_at=now,
            completed_at=utc_now(),
        )
        db.add(job)
        db.flush()

        report = DataQualityReport(
            owner_id=user.id,
            dataset_id=dataset.id,
            dataset_version_id=version.id,
            job_id=job.id,
            report_type="profiling",
            analysis_version=ANALYSIS_VERSION,
            summary=profile_data["summary"],
            details=profile_data["details"],
        )
        db.add(report)

        record_audit(
            db,
            action="dataset.uploaded",
            user_id=user.id,
            resource_type="dataset",
            resource_id=str(dataset.id),
            ip_address=get_client_ip(request),
            details={
                "file_format": file_format,
                "row_count": version.row_count,
                "column_count": version.column_count,
                "file_size_bytes": file_size,
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        storage.delete_dataset_tree(user.id, dataset_id)
        raise
    db.refresh(dataset)
    db.refresh(version)

    return DatasetDetail(
        **_to_summary(dataset, version).model_dump(),
        versions=[DatasetVersionSummary.model_validate(version)],
    )


@router.get("", response_model=PaginatedResponse[DatasetSummary])
def list_datasets(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[DatasetSummary]:
    base_filter = (Dataset.owner_id == user.id, Dataset.is_deleted.is_(False))
    total = db.scalar(select(func.count(Dataset.id)).where(*base_filter)) or 0
    datasets = db.scalars(
        select(Dataset)
        .where(*base_filter)
        .order_by(Dataset.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items: list[DatasetSummary] = []
    for ds in datasets:
        latest = db.scalar(
            select(DatasetVersion)
            .where(DatasetVersion.dataset_id == ds.id)
            .order_by(DatasetVersion.version_number.desc())
        )
        items.append(_to_summary(ds, latest))
    return PaginatedResponse(items=items, total=int(total), page=page, page_size=page_size)


@router.get("/{dataset_id}", response_model=DatasetDetail)
def get_dataset(
    dataset_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DatasetDetail:
    dataset = get_owned_dataset(dataset_id, db, user)
    versions = db.scalars(
        select(DatasetVersion)
        .where(DatasetVersion.dataset_id == dataset.id)
        .order_by(DatasetVersion.version_number.desc())
    ).all()
    latest = versions[0] if versions else None
    return DatasetDetail(
        **_to_summary(dataset, latest).model_dump(),
        versions=[DatasetVersionSummary.model_validate(v) for v in versions],
    )


@router.patch("/{dataset_id}", response_model=DatasetDetail)
def update_dataset(
    dataset_id: uuid.UUID,
    payload: DatasetUpdateRequest,
    request: Request,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> DatasetDetail:
    user, _ = auth
    dataset = get_owned_dataset(dataset_id, db, user)
    if payload.name is not None:
        dataset.name = payload.name.strip()
    if payload.description is not None:
        dataset.description = payload.description.strip() or None
    if payload.retention_days is not None:
        dataset.retention_days = payload.retention_days
        dataset.expires_at = dataset.created_at + timedelta(days=payload.retention_days)
    record_audit(
        db,
        action="dataset.updated",
        user_id=user.id,
        resource_type="dataset",
        resource_id=str(dataset.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    return get_dataset(dataset_id, user=user, db=db)


@router.get("/{dataset_id}/preview", response_model=DatasetPreviewResponse)
def preview_dataset(
    dataset_id: uuid.UUID,
    version_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DatasetPreviewResponse:
    dataset, version = get_owned_version(dataset_id, version_id, db, user)
    storage = PrivateStorage(settings)
    fmt = "csv" if version.storage_key.endswith(".csv") else "xlsx"
    df = load_dataframe(storage.resolve_safe_path(version.storage_key), fmt, settings)
    columns, rows = dataframe_preview(df, page=page, page_size=page_size)
    return DatasetPreviewResponse(
        dataset_id=dataset.id,
        version_id=version.id,
        version_number=version.version_number,
        total_rows=version.row_count,
        total_columns=version.column_count,
        page=page,
        page_size=page_size,
        columns=columns,
        rows=rows,
    )


@router.get("/{dataset_id}/profiling", response_model=ProfilingReportResponse)
def get_profiling_report(
    dataset_id: uuid.UUID,
    version_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfilingReportResponse:
    dataset, version = get_owned_version(dataset_id, version_id, db, user)
    report = db.scalar(
        select(DataQualityReport)
        .where(
            DataQualityReport.dataset_id == dataset.id,
            DataQualityReport.dataset_version_id == version.id,
            DataQualityReport.owner_id == user.id,
            DataQualityReport.report_type == "profiling",
        )
        .order_by(DataQualityReport.created_at.desc())
    )
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profiling report not found for this dataset version.",
        )
    return ProfilingReportResponse(
        id=report.id,
        dataset_id=report.dataset_id,
        dataset_version_id=report.dataset_version_id,
        analysis_version=report.analysis_version,
        summary=report.summary,
        details=report.details,
        created_at=report.created_at,
    )


@router.delete("/{dataset_id}", response_model=MessageResponse)
def delete_dataset(
    dataset_id: uuid.UUID,
    request: Request,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    user, _ = auth
    dataset = get_owned_dataset(dataset_id, db, user)
    storage = PrivateStorage(settings)
    storage.delete_dataset_tree(user.id, dataset.id)
    dataset.is_deleted = True
    dataset.status = "deleted"
    record_audit(
        db,
        action="dataset.deleted",
        user_id=user.id,
        resource_type="dataset",
        resource_id=str(dataset.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    return MessageResponse(message="Dataset and stored files permanently deleted.")
