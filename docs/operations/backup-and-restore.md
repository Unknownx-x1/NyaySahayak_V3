# Backup and restore

## What to back up

1. **PostgreSQL** (`pgdata` volume): source of truth for all metadata,
   extraction, graph versions, citations, reports.
2. **Object storage** (`miniodata` volume / S3 bucket): document bytes and
   report artifacts, keyed by tenant-scoped UUIDs.
3. **Configuration**: environment files and secret-manager entries
   (never the secrets themselves in git).

## Procedure

```powershell
# database (from a host with the stack running)
docker compose exec db pg_dump -U nyay nyaysahayak > backup-YYYYMMDD.sql
# objects
docker compose exec silo silo mirror /data ./backup-objects  # or mc mirror
```

Retain 7 daily + 4 weekly copies; encrypt at rest.

## Restore (isolated project only)

```powershell
docker compose -p restore-test up -d db silo
cat backup-YYYYMMDD.sql | docker compose -p restore-test exec -T db psql -U nyay nyaysahayak
# then run `alembic upgrade head` inside the api image and the app smoke test
```

Verify: row counts per tenant, `storage_key` reachability sample, report
download hash check. **Restore-into-production and backup reliability are NOT
TESTED** — no live stack in this environment. Test before relying on it.
