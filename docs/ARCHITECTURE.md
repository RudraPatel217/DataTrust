# DataTrust — System Architecture

## Overview

DataTrust is a full-stack data quality inspection, monitoring, and human-approved remediation platform designed around strict user isolation, non-destructive dataset versioning, and explainable statistics.

## Component Boundaries

```
Next.js Frontend (TypeScript + Tailwind)
   │  HttpOnly Cookie + X-CSRF-Token (fetch credentials: "include")
   ▼
FastAPI API Layer (app/api/v1/*)
   │  Pydantic v2 Validation + Rate Limiting + Ownership Guards
   ├── Auth & Session Service (Argon2id, SHA-256 HMAC session/reset tokens)
   ├── Ingestion & Security Layer
   │     ├── file_validator.py (magic bytes, ZIP bomb, macro/external XML rejection)
   │     └── subprocess_parse.py (resource-bounded child process parser)
   ├── Private Storage (storage.py -> UUID-keyed files outside web root)
   ├── Background Job Runner (workers/runner.py -> bounded ThreadPool + dedup)
   ├── Analytical Engines
   │     ├── profiler.py (types, missingness, distributions, IQR outliers)
   │     ├── duplicates.py (exact, normalized, blocked RapidFuzz)
   │     ├── validator.py (user rules + schema/format/cross-column checks)
   │     ├── scorer.py (0-100 configurable weights; accuracy strictly gated)
   │     ├── anomaly.py (Scikit-learn SimpleImputer -> StandardScaler -> IsolationForest)
   │     └── drift.py (KS test, PSI, Wasserstein, Jensen-Shannon, missing delta)
   └── Cleaning & Safe Export
         ├── cleaner.py (reviewable diffs -> new DatasetVersion, raw stays immutable)
         └── exporter.py (CSV/XLSX formula-injection neutralization)
   ▼
PostgreSQL 16 (SQLAlchemy 2.0 ORM + Alembic migrations)
```

## Key Design Decisions

1. **Immutable Raw Data**: Uploaded files are saved as `DatasetVersion` `v1` (`source_type="raw_upload"`). Applying approved cleaning suggestions always writes a brand-new `DatasetVersion` (`v2`, `v3`, ...) with `parent_version_id` lineage.
2. **No File Content in PostgreSQL**: Large tabular payloads live in private server-side storage keyed by `<owner_uuid>/<dataset_uuid>/<version_uuid>.<ext>`; PostgreSQL stores normalized metadata, jobs, rules, reports, issues, suggestions, drift history, and audit logs.
3. **Honest Metrics**:
   - `Accuracy` in quality scoring is `null` unless the user supplies an `accuracy_reference` verification rule.
   - `IsolationForest` explicitly notes that statistical isolation does not prove a record is erroneous.
   - `Drift` cannot run without a distinct, valid reference dataset.
