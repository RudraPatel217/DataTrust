# DataTrust Deployment Guide

## 1. Local Development (Docker Compose)

1. Copy `.env.example` to `.env` and set a strong `SECRET_KEY` and `POSTGRES_PASSWORD`.
2. Start PostgreSQL, FastAPI backend (with automatic `alembic upgrade head`), and Next.js frontend:
   ```bash
   docker compose up --build
   ```
3. Access:
   - Frontend: `http://localhost:3000`
   - Backend API & OpenAPI docs: `http://localhost:8000/docs`

## 2. Local Development (Without Docker)

### Backend
```bash
cd backend
python -m venv .venv
# Windows: .\.venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
# Configure DATABASE_URL in .env (PostgreSQL recommended; SQLite works for dev)
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install --legacy-peer-deps
npm run dev
```

## 3. Production Deployment Checklist

1. **Environment Variables (`ENVIRONMENT=production`)**:
   - `DEBUG=false`
   - `COOKIE_SECURE=true` (requires HTTPS termination at reverse proxy / load balancer)
   - `SECRET_KEY` >= 48 random bytes (`python -c "import secrets; print(secrets.token_urlsafe(48))"`)
   - `DATABASE_URL=postgresql+psycopg://<least_priv_user>:<strong_pass>@<managed_pg_host>:5432/datatrust`
   - `CORS_ALLOWED_ORIGINS=https://app.yourdomain.com`
2. **Database**:
   - Use Managed PostgreSQL 16+ with TLS (`?sslmode=require`) and a least-privilege application role (no superuser).
   - Run `alembic upgrade head` as a pre-deploy migration step before rolling new backend containers.
3. **Private Storage**:
   - Mount `STORAGE_ROOT` to an encrypted persistent private volume (never `/tmp` inside ephemeral containers) or attach private S3-compatible object storage.
4. **Reverse Proxy & TLS**:
   - Terminate TLS 1.2/1.3 at Nginx, Caddy, or cloud ALB; forward `X-Forwarded-For` and `X-Forwarded-Proto`.
   - Enforce `client_max_body_size` matching `MAX_UPLOAD_SIZE_BYTES` (default 25 MB).
5. **Monitoring & Logging**:
   - Ship stdout JSON logs to centralized log aggregation (Datadog / CloudWatch / Loki).
   - Probe `/api/v1/health/live` and `/api/v1/health/ready` from orchestrator health checks.
