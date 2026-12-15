# Backup and Disaster Recovery

## What Must Be Backed Up Together

DataTrust splits state across two durable stores that must be backed up on matching schedules so metadata and stored files stay consistent:
1. **PostgreSQL Database**: `users`, `datasets`, `dataset_versions`, `validation_rules`, `data_quality_reports`, `drift_reports`, `cleaning_suggestions`, `audit_logs`.
2. **Private File Storage (`STORAGE_ROOT`)**: Immutable raw uploads and cleaned dataset versions referenced by `dataset_versions.storage_key` and verified by `dataset_versions.file_sha256`.

## Automated Backup Procedure

### PostgreSQL (Logical + Point-in-Time)
- Enable managed automated daily snapshots + Write-Ahead Log (WAL) archiving for Point-in-Time Recovery (PITR).
- Supplemental encrypted logical dump:
  ```bash
  pg_dump --format=custom --no-owner --no-privileges "$DATABASE_URL" \
    | gpg --symmetric --cipher-algo AES256 -o "datatrust_$(date +%F).dump.gpg"
  ```

### Private Storage (`STORAGE_ROOT`)
- Replicate `STORAGE_ROOT` to encrypted off-site/cross-region backup storage (`rsync` / object versioning with lifecycle retention).

## Recovery Verification Procedure

1. Provision a clean PostgreSQL 16 database and restore the encrypted dump:
   ```bash
   gpg -d datatrust_YYYY-MM-DD.dump.gpg | pg_restore --dbname="$NEW_DATABASE_URL" --no-owner
   ```
2. Restore `STORAGE_ROOT` files to the matching directory path.
3. Run schema verification: `alembic current` (confirm head revision).
4. Verify integrity: confirm `GET /api/v1/health/ready` returns `200`, then spot-check `dataset_versions.file_sha256` against restored files on disk.
5. Conduct quarterly restore drills in an isolated staging environment.
