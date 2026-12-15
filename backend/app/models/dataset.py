"""Dataset and DatasetVersion ORM models."""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.security import utc_now
from app.models.types import JSONVariant, UTCDateTime

if TYPE_CHECKING:
    from app.models.analysis import ValidationRule
    from app.models.user import User


class Dataset(Base):
    """Logical dataset owned by a user; immutable raw version plus cleaned versions."""

    __tablename__ = "datasets"
    __table_args__ = (
        Index("ix_datasets_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(16), nullable=False)  # csv | xlsx
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded")
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    expires_at: Mapped[object | None] = mapped_column(UTCDateTime(), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[object] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )

    owner: Mapped["User"] = relationship(back_populates="datasets")  # type: ignore[name-defined]
    versions: Mapped[list["DatasetVersion"]] = relationship(
        back_populates="dataset",
        cascade="all, delete-orphan",
        order_by="DatasetVersion.version_number",
    )
    validation_rules: Mapped[list["ValidationRule"]] = relationship(  # type: ignore[name-defined]
        back_populates="dataset", cascade="all, delete-orphan"
    )


class DatasetVersion(Base):
    """Immutable snapshot of dataset file on private disk + structural metadata."""

    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "version_number", name="uq_dataset_version_num"),
        Index("ix_dataset_versions_dataset_num", "dataset_id", "version_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)  # raw_upload | cleaned
    parent_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True
    )
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    columns_schema: Mapped[list] = mapped_column(JSONVariant, nullable=False, default=list)
    cleaning_summary: Mapped[dict | None] = mapped_column(JSONVariant, nullable=True)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[object] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    dataset: Mapped["Dataset"] = relationship(back_populates="versions")
