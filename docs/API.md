# DataTrust REST API Reference (`/api/v1`)

Interactive OpenAPI documentation is served at `/docs` and `/redoc` in non-production environments (disabled when `ENVIRONMENT=production`).

## Authentication & CSRF Contract

- `POST /auth/login` sets an `HttpOnly`, `SameSite=Lax` (`Secure=true` in production) session cookie and returns `csrf_token`.
- All authenticated state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`) must send header `X-CSRF-Token: <csrf_token>`.

## Endpoints Summary

### Health
- `GET /api/v1/health/live` — Liveness probe.
- `GET /api/v1/health/ready` — Readiness probe verifying database connectivity.

### Authentication & Account
- `POST /api/v1/auth/register` — Register analyst account (Argon2id hash, password complexity enforced).
- `POST /api/v1/auth/login` — Authenticate and issue session cookie + CSRF token (rate-limited + progressive lockout).
- `POST /api/v1/auth/logout` — Revoke current session and clear cookie.
- `GET /api/v1/auth/me` — Return authenticated user and current CSRF token.
- `GET /api/v1/auth/csrf` — Retrieve current session CSRF token.
- `PATCH /api/v1/auth/profile` — Update full name / organization.
- `POST /api/v1/auth/password/change` — Change password and revoke other sessions.
- `POST /api/v1/auth/password-reset/request` — Request single-use 15-minute reset token (non-enumerating).
- `POST /api/v1/auth/password-reset/confirm` — Consume reset token and revoke all active sessions.
- `GET /api/v1/auth/sessions` — List active sessions.
- `POST /api/v1/auth/sessions/revoke-others` — Revoke all sessions except current.

### Datasets & Profiling
- `POST /api/v1/datasets/upload` — Multipart CSV/XLSX upload with magic-byte, macro, external-link, and size/row/column checks; runs initial profiling.
- `GET /api/v1/datasets` — Paginated list of owned datasets.
- `GET /api/v1/datasets/{dataset_id}` — Dataset metadata and version history.
- `PATCH /api/v1/datasets/{dataset_id}` — Update name, description, or retention days.
- `DELETE /api/v1/datasets/{dataset_id}` — Soft-delete metadata and remove stored files.
- `GET /api/v1/datasets/{dataset_id}/preview` — Paginated row preview (`version_id`, `page`, `page_size`).
- `GET /api/v1/datasets/{dataset_id}/profiling` — Structured profiling report.

### Validation, Quality Scoring & Jobs
- `GET /api/v1/datasets/{dataset_id}/validation-rules` — List rules.
- `POST /api/v1/datasets/{dataset_id}/validation-rules` — Create rule (`not_null`, `dtype`, `email`, `phone`, `range`, `date`, `regex`, `allowed_values`, `cross_column`, `accuracy_reference`).
- `PATCH /api/v1/datasets/{dataset_id}/validation-rules/{rule_id}` — Update/toggle rule.
- `DELETE /api/v1/datasets/{dataset_id}/validation-rules/{rule_id}` — Delete rule.
- `POST /api/v1/datasets/{dataset_id}/analyze/quality` — Run validation & quality scoring (sync or `run_async=true`).
- `GET /api/v1/datasets/{dataset_id}/quality` — Latest quality score report.
- `GET /api/v1/datasets/{dataset_id}/issues` — Paginated explained `DetectedIssue` list.
- `GET /api/v1/datasets/{dataset_id}/jobs` — Recent analysis jobs.
- `GET /api/v1/jobs/{job_id}` — Poll individual job status.

### Duplicates, Anomalies & Drift
- `POST /api/v1/datasets/{dataset_id}/analyze/duplicates` — Run exact/normalized/fuzzy duplicate detection.
- `GET /api/v1/datasets/{dataset_id}/duplicates` — Latest duplicate report.
- `POST /api/v1/datasets/{dataset_id}/analyze/anomalies` — Train & run Scikit-learn Isolation Forest on selected numerical columns.
- `GET /api/v1/datasets/{dataset_id}/anomalies` — Latest anomaly report.
- `POST /api/v1/datasets/{dataset_id}/drift/compare` — Compare against explicit `reference_dataset_id`.
- `GET /api/v1/datasets/{dataset_id}/drift` — Historical drift reports.

### Cleaning & Safe Exports
- `POST /api/v1/datasets/{dataset_id}/cleaning/recommendations` — Generate reviewable cleaning proposals with cell diffs.
- `GET /api/v1/datasets/{dataset_id}/cleaning/suggestions` — List suggestions.
- `POST /api/v1/datasets/{dataset_id}/cleaning/suggestions/{suggestion_id}/review` — Approve or reject suggestion.
- `POST /api/v1/datasets/{dataset_id}/cleaning/apply` — Apply approved actions into a new immutable `DatasetVersion`.
- `GET /api/v1/datasets/{dataset_id}/reports` — List all quality and drift reports.
- `GET /api/v1/datasets/{dataset_id}/export?format=csv|xlsx` — Formula-injection-safe dataset export.
- `GET /api/v1/datasets/{dataset_id}/reports/export?format=json|xlsx` — Report bundle export.
