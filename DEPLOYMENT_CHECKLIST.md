# BankingAI Deployment Checklist

This is a preparation checklist only. It does not deploy the application.

## Status legend

- **Completed/implemented:** present in the inspected source/configuration.
- **Pending:** required before production use.
- **Unverified:** not proven by local inspection or automated tests.

## Repository and GitHub

- **Completed:** `.gitignore` excludes environment files, virtual environments, caches, model artifacts, customer-level data, SQL/database backups, private keys, and temporary runtime artifacts.
- **Completed:** application source, frontend, tests, scripts, `src`, Alembic source, `render.yaml`, `.env.example`, documentation, and runtime aggregate JSON reports are intended publishable files.
- **Pending:** confirm repository visibility, branch protection, and exact commit contents before publication.
- **Pending:** run a final secret scan against tracked files and Git history.
- **Pending:** verify no secret, model artifact, customer data, or database export was ever committed.

## Required environment variables

Never place real values in source or this checklist.

Application/CORS:

- `APP_ENV`
- `CORS_ALLOWED_ORIGINS`

Database:

- `DB_HOST`
- `DB_PORT`
- `DB_NAME`
- `DB_USER`
- `DB_PASSWORD`

JWT:

- `JWT_SECRET_KEY`
- `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`

Private model storage:

- `MODEL_STORAGE_BACKEND`
- `MODEL_RUNTIME_DIR`
- `MODEL_STORAGE_ENDPOINT_URL`
- `MODEL_STORAGE_BUCKET`
- `MODEL_STORAGE_REGION`
- `MODEL_STORAGE_ACCESS_KEY_ID`
- `MODEL_STORAGE_SECRET_ACCESS_KEY`
- `MODEL_STORAGE_PREFIX`
- `MODEL_VERSION`
- `MODEL_SHA256`
- `MODEL_METADATA_SHA256`

## Model artifact protection

- **Completed:** `backend/model_storage.py` supports local development and provider-neutral S3-compatible storage.
- **Completed:** S3 artifacts are downloaded to a private runtime directory outside `frontend/`.
- **Completed:** SHA-256 verification is required before deserialization in S3 mode.
- **Completed:** `BankingModelService` loads the model once during application startup rather than per prediction.
- **Completed:** model files are not returned by API routes or served as frontend assets.
- **Pending:** create a private bucket/prefix and upload approved artifacts through a controlled release process.
- **Pending:** create a least-privilege read-only storage credential for Render.
- **Pending:** configure the exact SHA-256 values.
- **Unverified:** no real provider download was performed in this audit.

## Render configuration

`render.yaml` currently defines:

```text
Build: pip install -r requirements.txt
Start: uvicorn backend.main:app --host 0.0.0.0 --port $PORT
Health check: /api/health
Python: 3.11.11
```

Configure database, JWT, CORS, and private storage variables manually in the Render service. Do not put secret values in `render.yaml`. Render supplies `$PORT`; provider credentials and database credentials must be configured as protected environment variables or through an approved integration.

**Live Render configuration and behavior are unverified.**

## Database readiness

- **Completed:** SQLAlchemy models represent users, customers, campaigns, campaign assignments, predictions, and contact logs.
- **Completed:** assignment uniqueness, foreign keys, optional staff allocation, transaction handling, and historical-record protections are implemented in application/database code.
- **Pending:** provision production MySQL with a least-privilege user and approved network/TLS settings.
- **Pending:** apply only reviewed Alembic migrations after backup and rollback approval.
- **Pending:** initialize a genuine admin password; never use the placeholder hash.
- **Pending:** verify backup, restore, monitoring, and connection-limit procedures.
- **Restriction:** use `bankingai_test_db` for isolated testing, never `bankingai_db` for destructive tests.

## FastAPI and CORS

- **Completed:** FastAPI serves the frontend at `/` and API routes under `/api`.
- **Completed:** `/docs` provides OpenAPI documentation.
- **Completed:** `/api/health` is the configured Render health-check path.
- **Completed:** explicit CORS allowlists use `CORS_ALLOWED_ORIGINS`; credentials are disabled because authentication uses bearer tokens.
- **Pending:** verify `/`, `/api/health`, `/api/summary`, `/api/model-info`, `/api/roc-curve`, and `/docs` from the actual deployed URL.
- **Pending:** verify protected login and role workflows with disposable production-like accounts.
- **Unverified:** live browser requests from the final deployed origin.

## Security checks before deployment

- [ ] Run `pytest -q` on a clean checkout.
- [ ] Run Python compilation and JavaScript syntax checks.
- [ ] Run a secret scan against tracked files and Git history.
- [ ] Confirm `.env`, model artifacts, customer-level data, SQL dumps, backups, keys, notebooks, and checkpoints are not staged.
- [ ] Confirm runtime aggregate JSON files remain available.
- [ ] Confirm public endpoints expose no password hashes, JWTs, credentials, internal paths, or stack traces.
- [ ] Confirm admin, manager, and staff authorization with disposable accounts.
- [ ] Confirm contact/prediction history is scoped before pagination and aggregation.
- [ ] Confirm batch requests enforce campaign ownership and assignment membership.

## Post-deployment smoke test

1. Open the final Render URL.
2. Check `/api/health`.
3. Check that `/` loads the dashboard and aggregate metrics.
4. Check `/docs` and route registration.
5. Test one safe prediction and one safe batch workflow.
6. Test manager ownership restrictions and staff assignment isolation.
7. Check browser console and network requests.
8. Confirm model artifacts are not downloadable from static paths or API responses.
9. Record the public URL only after successful verification.

## Current release assessment

- Source implementation includes authentication, RBAC, database workflows,
  calibrated prediction, SHAP explanation support, CSV/in-memory prioritization,
  capacity analysis, CORS allowlisting, and provider-neutral model storage.
- Historical test counts from earlier development sessions must not be treated as
  a current release gate; run the complete suite on the release candidate before
  publication.
- **Not production-ready until pending environment, database, private-storage,
  secret, backup, and live-Render checks are completed.**
- No public URL or successful production deployment is claimed here.
