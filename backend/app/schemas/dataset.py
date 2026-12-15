"""Pydantic schemas for datasets, versions, previews, jobs, and profiling reports."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ColumnSchemaInfo(BaseModel):
    name: str
    dtype: str
    nullable: bool = True


class DatasetVersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    version_number: int
    source_type: str
    parent_version_id: uuid.UUID | None
    file_sha256: str
    file_size_bytes: int
    row_count: int
    column_count: int
    columns_schema: list[dict[str, Any]]
    cleaning_summary: dict[str, Any] | None = None
    created_at: datetime


class DatasetSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    original_filename: str
    file_format: str
    status: str
    retention_days: int
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime
    latest_version: DatasetVersionSummary | None = None


class DatasetDetail(DatasetSummary):
    versions: list[DatasetVersionSummary] = []


class DatasetUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    retention_days: int | None = Field(default=None, ge=1, le=3650)


class DatasetPreviewResponse(BaseModel):
    dataset_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    total_rows: int
    total_columns: int
    page: int
    page_size: int
    columns: list[str]
    rows: list[dict[str, Any]]


class AnalysisJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_version_id: uuid.UUID
    job_type: str
    status: str
    config: dict[str, Any]
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class ProfilingReportResponse(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_version_id: uuid.UUID
    analysis_version: str
    summary: dict[str, Any]
    details: dict[str, Any]
    created_at: datetime
