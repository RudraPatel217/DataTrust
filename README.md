# DataTrust — Autonomous Data Quality Engine

Production-minded full-stack platform for profiling structured datasets (CSV & XLSX), configuring rule-based validation, detecting exact/normalized/fuzzy duplicates, scoring quality dimensions, training Scikit-learn Isolation Forest anomaly detectors, monitoring statistical data drift, reviewing human-approved cleaning changes, and exporting formula-injection-safe reports.

## Demo Video

- [DataTrust Demo — Verify Dataset Quality, Anomalies & Statistical Drift Before Models or Reports](https://www.youtube.com/watch?v=oBT_YlbxJWo)

## Tech Stack

- **Frontend**: Next.js 15 (App Router, TypeScript), Tailwind CSS, Lucide icons, Vitest + React Testing Library
- **Backend**: Python, FastAPI, Pydantic v2, Pandas, NumPy, Scikit-learn, SciPy, openpyxl, defusedxml, RapidFuzz
- **Database**: PostgreSQL 16, SQLAlchemy 2.0 ORM, Alembic migrations
- **Security**: Argon2id password hashing, HttpOnly/SameSite cookie sessions with hashed tokens, session-bound CSRF headers, progressive login lockout, rate limiting, isolated subprocess file parsing, ZIP-bomb & macro rejection, formula-injection-safe exports, structured redacted JSON logs
- **Infrastructure**: Docker, Docker Compose, GitHub Actions CI (`ruff`, `bandit`, `pytest`, `tsc`, `eslint`, `vitest`, `next build`)

## Project Structure

```
DataTrust/
├── .env.example
├── docker-compose.yml
├── .github/workflows/ci.yml
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── pyproject.toml
│   ├── alembic.ini & alembic/
│   ├── app/
│   │   ├── api/v1/          # Versioned REST endpoints
│   │   ├── core/            # Config, DB, security, logging, rate limiting
│   │   ├── models/          # Normalized SQLAlchemy 2.0 ORM models
│   │   ├── schemas/         # Pydantic v2 request/response contracts
│   │   ├── services/        # Profiling, validation, scoring, anomaly, drift, cleaning, export
│   │   └── workers/         # Bounded background job runner & isolated subprocess parser
│   └── tests/               # Auth, isolation, upload security, ML/drift, cleaning, E2E tests
├── frontend/
│   ├── Dockerfile
│   ├── package.json
│   └── src/
│       ├── app/             # All 13 application routes
│       ├── components/      # Reusable UI & responsive AppShell
│       ├── lib/             # Typed API client, auth context, validators
│       └── __tests__/       # Vitest component tests
└── docs/
    ├── ARCHITECTURE.md
    ├── API.md
    ├── SECURITY_REVIEW.md
    ├── DEPLOYMENT.md
    └── BACKUP_RECOVERY.md
```

## Quick Start

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for Docker Compose and local development setup, [docs/API.md](docs/API.md) for REST endpoints, and [docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md) for security controls and known limitations.
