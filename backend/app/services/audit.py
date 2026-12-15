"""Structured audit log service."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import redact_value
from app.models.audit import AuditLog


def record_audit(
    db: Session,
    *,
    action: str,
    user_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    outcome: str = "success",
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist a sanitized audit event inside the current transaction."""
    safe_details = redact_value("details", details) if details else None
    entry = AuditLog(
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        ip_address=ip_address,
        details=safe_details,
    )
    db.add(entry)
    return entry
