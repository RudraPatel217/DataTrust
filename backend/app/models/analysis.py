"""AnalysisJob, DataQualityReport, ValidationRule, DetectedIssue, CleaningSuggestion, DriftReport."""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.security import utc_now
from app.models.types import JSONVariant, UTCDateTime

if TYPE_CHECKING:
    from app.models.dataset import Dataset


class AnalysisJob(Base):
    """Background analysis job tracking to prevent duplicate concurrent work."""

    __tablename__ = "analysis_jobs"
    __table_args__ = (
        Index("ix_jobs_dataset_version_type", "dataset_version_id", "job_type", "status"),
        Index("ix_jobs_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_type: Mapped[str] = mapped_column(
        String(48), nullable=False
    )  # profiling | validation | duplicates | anomaly | drift | full_analysis
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="queued"
    )  # queued | running | completed | failed
    config: Mapped[dict] = mapped_column(JSONVariant, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[object | None] = mapped_column(UTCDateTime(), nullable=True)
    completed_at: Mapped[object | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class DataQualityReport(Base):
    """Structured profiling, scoring, duplicate, and anomaly report per dataset version."""

    __tablename__ = "data_quality_reports"
    __table_args__ = (
        Index("ix_quality_reports_version_type", "dataset_version_id", "report_type", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("analysis_jobs.id", ondelete="SET NULL"), nullable=True
    )
    report_type: Mapped[str] = mapped_column(
        String(48), nullable=False
    )  # profiling | quality_score | duplicates | anomaly | validation
    analysis_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    dimension_scores: Mapped[dict | None] = mapped_column(JSONVariant, nullable=True)
    summary: Mapped[dict] = mapped_column(JSONVariant, nullable=False, default=dict)
    details: Mapped[dict] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class ValidationRule(Base):
    """User-configurable validation rule scoped to a dataset."""

    __tablename__ = "validation_rules"
    __table_args__ = (
        Index("ix_validation_rules_dataset_enabled", "dataset_id", "is_enabled"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    rule_type: Mapped[str] = mapped_column(
        String(48), nullable=False
    )  # not_null | dtype | email | phone | range | date | regex | allowed_values | cross_column | accuracy_reference
    column_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="warning")  # info | warning | error
    config: Mapped[dict] = mapped_column(JSONVariant, nullable=False, default=dict)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[object] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    dataset: Mapped["Dataset"] = relationship(back_populates="validation_rules")  # type: ignore[name-defined]


class DetectedIssue(Base):
    """Normalized issue record explaining flagged rows/columns and responsible rule or detector."""

    __tablename__ = "detected_issues"
    __table_args__ = (
        Index("ix_issues_version_category", "dataset_version_id", "category"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    report_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("data_quality_reports.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("validation_rules.id", ondelete="SET NULL"), nullable=True
    )
    category: Mapped[str] = mapped_column(
        String(48), nullable=False
    )  # missing | validation | duplicate | anomaly | format | consistency
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="warning")
    column_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    row_indices: Mapped[list] = mapped_column(JSONVariant, nullable=False, default=list)
    affected_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    sample_values: Mapped[list] = mapped_column(JSONVariant, nullable=False, default=list)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class CleaningSuggestion(Base):
    """Reviewable data cleaning proposal requiring explicit user approval."""

    __tablename__ = "cleaning_suggestions"
    __table_args__ = (
        Index("ix_cleaning_version_status", "dataset_version_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action_type: Mapped[str] = mapped_column(
        String(48), nullable=False
    )  # impute_median | impute_mode | trim_whitespace | normalize_case | standardize_date | standardize_phone | drop_exact_duplicates | flag_for_review
    column_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    affected_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    parameters: Mapped[dict] = mapped_column(JSONVariant, nullable=False, default=dict)
    preview_diff: Mapped[list] = mapped_column(JSONVariant, nullable=False, default=list)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending"
    )  # pending | approved | rejected | applied
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[object | None] = mapped_column(UTCDateTime(), nullable=True)
    applied_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[object] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)


class DriftReport(Base):
    """Historical drift comparison between a valid reference dataset version and target version."""

    __tablename__ = "drift_reports"
    __table_args__ = (
        Index("ix_drift_target_created", "target_version_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reference_dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    reference_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False
    )
    target_dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    target_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False
    )
    overall_drift_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    drifted_column_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    thresholds: Mapped[dict] = mapped_column(JSONVariant, nullable=False, default=dict)
    column_results: Mapped[list] = mapped_column(JSONVariant, nullable=False, default=list)
    summary: Mapped[dict] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
