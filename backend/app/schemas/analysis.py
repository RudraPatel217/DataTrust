"""Pydantic schemas for validation rules, duplicates, quality scores, anomalies, drift, cleaning, and exports."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ValidationRuleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    rule_type: Literal[
        "not_null",
        "dtype",
        "email",
        "phone",
        "range",
        "date",
        "regex",
        "allowed_values",
        "cross_column",
        "accuracy_reference",
    ]
    column_name: str | None = Field(default=None, max_length=200)
    severity: Literal["info", "warning", "error"] = "warning"
    config: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True

    @field_validator("config")
    @classmethod
    def validate_rule_config(cls, v: dict[str, Any], info) -> dict[str, Any]:
        rule_type = info.data.get("rule_type")
        if rule_type == "cross_column":
            op = v.get("operator", "lt")
            if op not in {"lt", "lte", "eq", "neq", "if_present_then_required"}:
                raise ValueError("Invalid cross_column operator")
            if not v.get("left_column") or not v.get("right_column"):
                raise ValueError("cross_column rules require left_column and right_column")
        elif rule_type == "range":
            if v.get("min") is None and v.get("max") is None:
                raise ValueError("range rules require min and/or max")
            if v.get("min") is not None and v.get("max") is not None and float(v["min"]) > float(v["max"]):
                raise ValueError("range min cannot exceed max")
        elif rule_type == "regex" and not v.get("pattern"):
            raise ValueError("regex rules require a non-empty pattern")
        return v


class ValidationRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    severity: Literal["info", "warning", "error"] | None = None
    config: dict[str, Any] | None = None
    is_enabled: bool | None = None


class ValidationRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    name: str
    rule_type: str
    column_name: str | None
    severity: str
    config: dict[str, Any]
    is_enabled: bool
    created_at: datetime
    updated_at: datetime


class DuplicateDetectionRequest(BaseModel):
    version_id: uuid.UUID | None = None
    columns: list[str] | None = None
    trim_whitespace: bool = True
    case_insensitive: bool = True
    strip_punctuation: bool = False
    enable_fuzzy: bool = False
    fuzzy_threshold: float = Field(default=0.88, ge=0.5, le=1.0)
    run_async: bool = False


class QualityAnalysisRequest(BaseModel):
    version_id: uuid.UUID | None = None
    weights: dict[str, float] | None = None
    run_async: bool = False

    @field_validator("weights")
    @classmethod
    def validate_weights(cls, v: dict[str, float] | None) -> dict[str, float] | None:
        if v is None:
            return None
        allowed = {"completeness", "validity", "uniqueness", "consistency", "accuracy"}
        for key, val in v.items():
            if key not in allowed:
                raise ValueError(f"Unknown quality dimension: {key}")
            if val < 0.0 or val > 1.0:
                raise ValueError("Quality dimension weights must be between 0.0 and 1.0")
        return v


class AnomalyDetectionRequest(BaseModel):
    version_id: uuid.UUID | None = None
    columns: list[str]
    contamination: float = Field(default=0.05, gt=0.0, le=0.5)
    n_estimators: int = Field(default=150, ge=50, le=500)
    random_state: int = 42
    run_async: bool = False


class DriftComparisonRequest(BaseModel):
    reference_dataset_id: uuid.UUID
    reference_version_id: uuid.UUID | None = None
    target_version_id: uuid.UUID | None = None
    psi_threshold: float = Field(default=0.2, gt=0.0, le=5.0)
    ks_alpha: float = Field(default=0.05, gt=0.0, le=0.5)
    missing_delta_threshold: float = Field(default=0.05, gt=0.0, le=1.0)
    categorical_js_threshold: float = Field(default=0.15, gt=0.0, le=1.0)


class DetectedIssueResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_version_id: uuid.UUID
    report_id: uuid.UUID | None
    rule_id: uuid.UUID | None
    category: str
    severity: str
    column_name: str | None
    row_indices: list[int]
    affected_count: int
    confidence: float | None
    explanation: str
    sample_values: list[Any]
    created_at: datetime


class QualityReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_version_id: uuid.UUID
    job_id: uuid.UUID | None
    report_type: str
    analysis_version: str
    overall_score: float | None
    dimension_scores: dict[str, Any] | None
    summary: dict[str, Any]
    details: dict[str, Any]
    created_at: datetime


class DriftReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reference_dataset_id: uuid.UUID
    reference_version_id: uuid.UUID
    target_dataset_id: uuid.UUID
    target_version_id: uuid.UUID
    overall_drift_detected: bool
    drifted_column_count: int
    thresholds: dict[str, Any]
    column_results: list[dict[str, Any]]
    summary: dict[str, Any]
    created_at: datetime


class CleaningSuggestionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_version_id: uuid.UUID
    action_type: str
    column_name: str | None
    affected_rows: int
    rationale: str
    parameters: dict[str, Any]
    preview_diff: list[dict[str, Any]]
    status: str
    reviewed_at: datetime | None
    applied_version_id: uuid.UUID | None
    created_at: datetime


class CleaningReviewRequest(BaseModel):
    decision: Literal["approved", "rejected"]


class CleaningApplyRequest(BaseModel):
    version_id: uuid.UUID | None = None
    suggestion_ids: list[uuid.UUID] | None = None
