# DataTrust Security Review & Threat Mitigation Report

Reference standards: **OWASP Top 10 (2021)** and **OWASP ASVS v4.0**.

> **Important disclaimer:** Security controls reduce risk but never make an application "100% secure". Known limitations and remaining risks are documented explicitly at the end of this document.

## Implemented Controls by Vulnerability Class

| Category | Control Implemented | Verification |
|---|---|---|
| **A01 Broken Access Control** | Server-side `owner_id == current_user.id` enforced via `get_owned_dataset` / `get_owned_version` on every dataset, version, rule, job, report, cleaning action, and export. User IDs are never trusted from request payloads. | `test_cross_user_dataset_isolation` |
| **A02 Cryptographic Failures** | Passwords hashed with Argon2id (`argon2-cffi`, 64 MiB memory, t=3). Session tokens & single-use reset tokens are stored only as HMAC-SHA256 digests keyed by `SECRET_KEY`. Production startup fails closed if `SECRET_KEY` is weak, `DEBUG=true`, `COOKIE_SECURE=false`, or SQLite is configured. | `test_auth.py` |
| **A03 Injection (SQLi / XSS / CSV Injection)** | SQLAlchemy 2.0 ORM parameterized queries throughout. React auto-escaping + strict `Content-Security-Policy` headers. Spreadsheet exports (`exporter.py`) prefix `'` on cells starting with `=`, `+`, `-`, `@`, `\t`, or `\r` (including after leading spaces). | `test_formula_injection_protection_on_csv_and_xlsx_exports` |
| **A04 Insecure Design / Upload Attacks** | Magic-byte checks (`PK\x03\x04` for XLSX; binary/NUL rejection for CSV). XLSX inspected via `zipfile` + `defusedxml` *before* parsing: rejects encrypted archives, `vbaProject.bin` macros, external XML relationships, uncompressed size > limit, and compression ratios > `MAX_COMPRESSION_RATIO`. Parsing runs in an isolated child process with timeout (`PARSE_TIMEOUT_SECONDS`) and POSIX `RLIMIT_AS`. | `test_malicious_and_spoofed_uploads_rejected` |
| **A05 Security Misconfiguration** | Strict CORS origin allowlist (wildcards rejected by config validator). Security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store`, `CSP`, `HSTS` in prod). OpenAPI `/docs` disabled in production. | `test_health_and_security_headers` |
| **A07 Authentication & Session Attacks** | Sliding-window rate limiting on auth and API endpoints; progressive exponential account lockout after `AUTH_LOCKOUT_THRESHOLD` failures; session-bound `X-CSRF-Token` validation (`hmac.compare_digest`); password reset revokes all active sessions; password change revokes all other sessions. | `test_login_progressive_lockout_and_rate_limit`, `test_password_reset_single_use_and_session_revocation` |
| **A08 Path Traversal** | Uploaded files never use user-supplied filenames on disk; storage keys use server-generated UUIDs (`<owner>/<dataset>/<version>.<ext>`) verified with `Path.resolve().is_relative_to(STORAGE_ROOT)`. | `test_csv_and_xlsx_upload_preview_and_delete` |
| **A09 Logging & Data Exposure** | Structured JSON logger (`core/logging.py`) redacts passwords, tokens, secrets, cookies, and raw cell payloads. Unhandled errors return generic messages with `X-Request-ID`, never stack traces. | Code inspection + `JsonFormatter` |
| **A10 SSRF** | Application does not fetch arbitrary user-supplied URLs. External relationships inside uploaded XLSX files are blocked during validation. | `test_malicious_and_spoofed_uploads_rejected` |

## Remaining Risks & Testing Limitations

1. **In-Memory Rate Limiter Scope**: `SlidingWindowRateLimiter` stores counters in process memory. In a multi-replica deployment behind a load balancer, per-IP rate limits are per-worker unless backed by a shared Redis store.
2. **In-Process ThreadPool Worker**: Background jobs currently run inside the FastAPI container's bounded `ThreadPoolExecutor` (with subprocess isolation for initial file parsing). For high-volume multi-tenant production loads, move analysis jobs to a separate worker service (e.g., Celery/RQ + Redis) with OS-level cgroup memory limits.
3. **Storage Backend**: Local private disk storage (`STORAGE_ROOT`) requires a persistent volume in single-node deployments or an S3-compatible private bucket (with server-side encryption and presigned/proxied access) for horizontal scaling.
4. **Transactional Email Delivery**: `create_password_reset` is wired with a test sink in non-production environments and logs only the user ID in production; an operational SMTP/SES transport must be connected before enabling public self-service password resets in production.
5. **Test Environment Database**: Local automated tests executed on SQLite due to absence of local Docker/PostgreSQL binaries on the build workstation; CI (`.github/workflows/ci.yml`) runs full Alembic migrations and `pytest` directly against PostgreSQL 16.
6. **Live Browser / E2E UI**: Frontend component tests ran in Vitest + jsdom; full Playwright browser E2E tests against live backend + PostgreSQL should be executed in staging prior to production launch.
