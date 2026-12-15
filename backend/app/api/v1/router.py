"""Versioned API v1 router."""

from fastapi import APIRouter

from app.api.v1 import (
    analysis,
    anomalies,
    auth,
    cleaning,
    datasets,
    drift,
    duplicates,
    health,
    reports,
    validation,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(datasets.router)
api_router.include_router(validation.router)
api_router.include_router(analysis.router)
api_router.include_router(duplicates.router)
api_router.include_router(anomalies.router)
api_router.include_router(drift.router)
api_router.include_router(cleaning.router)
api_router.include_router(reports.router)
