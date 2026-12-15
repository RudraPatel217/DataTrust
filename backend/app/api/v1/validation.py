"""Validation rule CRUD endpoints scoped strictly to dataset owner."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    get_client_ip,
    get_current_user,
    get_owned_dataset,
    rate_limit_api,
    require_csrf,
)
from app.core.database import get_db
from app.models.analysis import ValidationRule
from app.models.user import User, UserSession
from app.schemas.analysis import (
    ValidationRuleCreate,
    ValidationRuleResponse,
    ValidationRuleUpdate,
)
from app.schemas.common import MessageResponse
from app.services.audit import record_audit

router = APIRouter(
    prefix="/datasets/{dataset_id}/validation-rules",
    tags=["Validation Rules"],
    dependencies=[Depends(rate_limit_api)],
)


@router.get("", response_model=list[ValidationRuleResponse])
def list_rules(
    dataset_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ValidationRuleResponse]:
    dataset = get_owned_dataset(dataset_id, db, user)
    rules = db.scalars(
        select(ValidationRule)
        .where(ValidationRule.dataset_id == dataset.id, ValidationRule.owner_id == user.id)
        .order_by(ValidationRule.created_at.desc())
    ).all()
    return [ValidationRuleResponse.model_validate(r) for r in rules]


@router.post("", response_model=ValidationRuleResponse, status_code=status.HTTP_201_CREATED)
def create_rule(
    dataset_id: uuid.UUID,
    payload: ValidationRuleCreate,
    request: Request,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ValidationRuleResponse:
    user, _ = auth
    dataset = get_owned_dataset(dataset_id, db, user)
    if payload.rule_type != "cross_column" and not payload.column_name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="column_name is required for single-column validation rules.",
        )

    rule = ValidationRule(
        owner_id=user.id,
        dataset_id=dataset.id,
        name=payload.name.strip(),
        rule_type=payload.rule_type,
        column_name=payload.column_name,
        severity=payload.severity,
        config=payload.config,
        is_enabled=payload.is_enabled,
    )
    db.add(rule)
    db.flush()
    record_audit(
        db,
        action="validation_rule.created",
        user_id=user.id,
        resource_type="validation_rule",
        resource_id=str(rule.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(rule)
    return ValidationRuleResponse.model_validate(rule)


@router.patch("/{rule_id}", response_model=ValidationRuleResponse)
def update_rule(
    dataset_id: uuid.UUID,
    rule_id: uuid.UUID,
    payload: ValidationRuleUpdate,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ValidationRuleResponse:
    user, _ = auth
    dataset = get_owned_dataset(dataset_id, db, user)
    rule = db.scalar(
        select(ValidationRule).where(
            ValidationRule.id == rule_id,
            ValidationRule.dataset_id == dataset.id,
            ValidationRule.owner_id == user.id,
        )
    )
    if rule is None:
        raise HTTPException(status_code=404, detail="Validation rule not found.")
    if payload.name is not None:
        rule.name = payload.name.strip()
    if payload.severity is not None:
        rule.severity = payload.severity
    if payload.config is not None:
        rule.config = payload.config
    if payload.is_enabled is not None:
        rule.is_enabled = payload.is_enabled
    db.commit()
    db.refresh(rule)
    return ValidationRuleResponse.model_validate(rule)


@router.delete("/{rule_id}", response_model=MessageResponse)
def delete_rule(
    dataset_id: uuid.UUID,
    rule_id: uuid.UUID,
    auth: tuple[User, UserSession] = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    user, _ = auth
    dataset = get_owned_dataset(dataset_id, db, user)
    rule = db.scalar(
        select(ValidationRule).where(
            ValidationRule.id == rule_id,
            ValidationRule.dataset_id == dataset.id,
            ValidationRule.owner_id == user.id,
        )
    )
    if rule is None:
        raise HTTPException(status_code=404, detail="Validation rule not found.")
    db.delete(rule)
    db.commit()
    return MessageResponse(message="Validation rule deleted.")
