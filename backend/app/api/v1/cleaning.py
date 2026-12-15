"""Recommendations, reviewable cleaning approval, and versioned cleaned dataset creation."""

import tempfile
import uuid
from pathlib import Path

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
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.security import utc_now
from app.models.analysis import AnalysisJob, CleaningSuggestion, DataQualityReport
from app.models.dataset import DatasetVersion
from app.models.user import User, UserSession
from app.schemas.analysis import (
    CleaningApplyRequest,
    CleaningReviewRequest,
    CleaningSuggestionResponse,
)
from app.schemas.dataset import DatasetVersionSummary
from app.services.audit import record_audit
from app.services.cleaner import apply_approved_cleaning, generate_cleaning_suggestions
from app.services.data_loader import load_dataframe, parse_in_isolated_subprocess
from app.services.exporter import export_dataframe_to_csv_bytes, export_dataframe_to_xlsx_bytes
from app.services.profiler import ANALYSIS_VERSION, profile_dataframe
from app.services.storage import PrivateStorage

router = APIRouter(
    prefix="/datasets/{dataset_id}/cleaning",
    tags=["Cleaning & Recommendations"],
    dependencies=[Depends(rate_limit_api)],
)


@router.post("/recommendations", response_model=list[CleaningSuggestionResponse])
def generate_recommendations(
    dataset_id: uuid.UUID,
    version_id: uuid.UUID | None = Query(default=None),
    request: Request = None,  # type: ignore[assignment]
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[CleaningSuggestionResponse]:
    user, _ = auth
    dataset, version = get_owned_version(dataset_id, version_id, db, user)

    storage = PrivateStorage(settings)
    fmt = "csv" if version.storage_key.endswith(".csv") else "xlsx"
    df = load_dataframe(storage.resolve_safe_path(version.storage_key), fmt, settings)

    proposals = generate_cleaning_suggestions(df, version.columns_schema)

    # Refresh unapplied pending suggestions for this version
    db.execute(
        delete(CleaningSuggestion).where(
            CleaningSuggestion.dataset_version_id == version.id,
            CleaningSuggestion.owner_id == user.id,
            CleaningSuggestion.status == "pending",
        )
    )

    created: list[CleaningSuggestion] = []
    for p in proposals:
        sug = CleaningSuggestion(
            owner_id=user.id,
            dataset_id=dataset.id,
            dataset_version_id=version.id,
            action_type=p["action_type"],
            column_name=p["column_name"],
            affected_rows=p["affected_rows"],
            rationale=p["rationale"],
            parameters=p["parameters"],
            preview_diff=p["preview_diff"],
            status="pending",
        )
        db.add(sug)
        created.append(sug)

    if request is not None:
        record_audit(
            db,
            action="cleaning.recommendations_generated",
            user_id=user.id,
            resource_type="dataset_version",
            resource_id=str(version.id),
            ip_address=get_client_ip(request),
            details={"count": len(created)},
        )
    db.commit()
    for sug in created:
        db.refresh(sug)
    return [CleaningSuggestionResponse.model_validate(s) for s in created]


@router.get("/suggestions", response_model=list[CleaningSuggestionResponse])
def list_suggestions(
    dataset_id: uuid.UUID,
    version_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CleaningSuggestionResponse]:
    dataset, version = get_owned_version(dataset_id, version_id, db, user)
    rows = db.scalars(
        select(CleaningSuggestion)
        .where(
            CleaningSuggestion.dataset_id == dataset.id,
            CleaningSuggestion.dataset_version_id == version.id,
            CleaningSuggestion.owner_id == user.id,
        )
        .order_by(CleaningSuggestion.created_at.desc())
    ).all()
    return [CleaningSuggestionResponse.model_validate(r) for r in rows]


@router.post("/suggestions/{suggestion_id}/review", response_model=CleaningSuggestionResponse)
def review_suggestion(
    dataset_id: uuid.UUID,
    suggestion_id: uuid.UUID,
    payload: CleaningReviewRequest,
    request: Request,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> CleaningSuggestionResponse:
    user, _ = auth
    dataset = get_owned_dataset(dataset_id, db, user)
    sug = db.scalar(
        select(CleaningSuggestion).where(
            CleaningSuggestion.id == suggestion_id,
            CleaningSuggestion.dataset_id == dataset.id,
            CleaningSuggestion.owner_id == user.id,
        )
    )
    if sug is None:
        raise HTTPException(status_code=404, detail="Cleaning suggestion not found.")
    if sug.status == "applied":
        raise HTTPException(status_code=400, detail="Suggestion has already been applied to a version.")

    sug.status = payload.decision
    sug.reviewed_by_user_id = user.id
    sug.reviewed_at = utc_now()
    record_audit(
        db,
        action=f"cleaning.suggestion_{payload.decision}",
        user_id=user.id,
        resource_type="cleaning_suggestion",
        resource_id=str(sug.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(sug)
    return CleaningSuggestionResponse.model_validate(sug)


@router.post("/apply", response_model=DatasetVersionSummary, status_code=status.HTTP_201_CREATED)
def apply_cleaning_to_new_version(
    dataset_id: uuid.UUID,
    payload: CleaningApplyRequest,
    request: Request,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DatasetVersionSummary:
    user, _ = auth
    dataset, source_version = get_owned_version(dataset_id, payload.version_id, db, user)

    stmt = select(CleaningSuggestion).where(
        CleaningSuggestion.dataset_id == dataset.id,
        CleaningSuggestion.dataset_version_id == source_version.id,
        CleaningSuggestion.owner_id == user.id,
        CleaningSuggestion.status == "approved",
    )
    if payload.suggestion_ids:
        stmt = stmt.where(CleaningSuggestion.id.in_(payload.suggestion_ids))

    approved = list(db.scalars(stmt).all())
    if not approved:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No explicitly approved cleaning suggestions found to apply.",
        )

    storage = PrivateStorage(settings)
    src_fmt = "csv" if source_version.storage_key.endswith(".csv") else "xlsx"
    df = load_dataframe(storage.resolve_safe_path(source_version.storage_key), src_fmt, settings)

    cleaned_df, cleaning_summary = apply_approved_cleaning(df, approved)

    # Save cleaned dataset in a brand-new immutable DatasetVersion (never overwrite raw data)
    out_fmt = dataset.file_format
    raw_bytes = (
        export_dataframe_to_csv_bytes(cleaned_df)
        if out_fmt == "csv"
        else export_dataframe_to_xlsx_bytes(cleaned_df)
    )

    new_version_id = uuid.uuid4()
    max_ver = (
        db.scalar(
            select(func.max(DatasetVersion.version_number)).where(
                DatasetVersion.dataset_id == dataset.id
            )
        )
        or 1
    )
    storage_key = storage.build_key(user.id, dataset.id, new_version_id, out_fmt)

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=f".{out_fmt}", prefix="dt_clean_") as tmp:
            tmp.write(raw_bytes)
            tmp_path = Path(tmp.name)

        parsed_meta = parse_in_isolated_subprocess(tmp_path, out_fmt, settings)
        file_sha256, file_size = storage.save_from_temp(tmp_path, storage_key)
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    new_version = DatasetVersion(
        id=new_version_id,
        dataset_id=dataset.id,
        version_number=int(max_ver) + 1,
        source_type="cleaned",
        parent_version_id=source_version.id,
        storage_key=storage_key,
        file_sha256=file_sha256,
        file_size_bytes=file_size,
        row_count=parsed_meta["row_count"],
        column_count=parsed_meta["column_count"],
        columns_schema=parsed_meta["columns_schema"],
        cleaning_summary=cleaning_summary,
        created_by_user_id=user.id,
    )
    db.add(new_version)
    db.flush()

    for sug in approved:
        sug.status = "applied"
        sug.applied_version_id = new_version.id

    # Automatically compute profiling report for the new cleaned version
    profile_data = profile_dataframe(cleaned_df, parsed_meta["columns_schema"])
    now = utc_now()
    job = AnalysisJob(
        owner_id=user.id,
        dataset_id=dataset.id,
        dataset_version_id=new_version.id,
        job_type="profiling",
        status="completed",
        config={"source": "cleaning_apply"},
        started_at=now,
        completed_at=now,
    )
    db.add(job)
    db.flush()
    db.add(
        DataQualityReport(
            owner_id=user.id,
            dataset_id=dataset.id,
            dataset_version_id=new_version.id,
            job_id=job.id,
            report_type="profiling",
            analysis_version=ANALYSIS_VERSION,
            summary=profile_data["summary"],
            details=profile_data["details"],
        )
    )

    record_audit(
        db,
        action="cleaning.applied_new_version",
        user_id=user.id,
        resource_type="dataset_version",
        resource_id=str(new_version.id),
        ip_address=get_client_ip(request),
        details={"parent_version_id": str(source_version.id), "version_number": new_version.version_number},
    )
    db.commit()
    db.refresh(new_version)
    return DatasetVersionSummary.model_validate(new_version)
