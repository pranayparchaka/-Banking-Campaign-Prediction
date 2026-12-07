# Banking Campaign Response Prediction and Contact Prioritization

BankingAI is a decision-support application for predicting whether a bank customer may subscribe to a term deposit after a marketing campaign. It keeps two related tasks separate:

- the raw Gradient Boosting score orders customers for outreach;
- the sigmoid-calibrated probability estimates response likelihood and expected responders.

Probabilities and expected responders are estimates, not guarantees of subscription.

## Problem statement

Bank campaigns often have more customers to contact than available calling capacity. A pre-call model can help a campaign team estimate response potential, prioritize a contact queue, and examine the trade-off between the number of customers contacted and expected responses.

The project excludes `duration` from pre-call features because call duration is known only after contact and would introduce target leakage. Historical `y` is the target used during training and evaluation; it is not accepted as a future prediction input.

## Objectives

1. Validate and preprocess the UCI Bank Marketing data.
2. Compare several classification models.
3. Select and tune a Gradient Boosting model.
4. Calibrate response probabilities with leakage-safe sigmoid/Platt scaling.
5. Predict one customer's response estimate.
6. Rank customers when contact capacity is limited.
7. Estimate expected responders for a selected Top-K queue.
8. Persist customers, campaigns, assignments, predictions, and contact history through MySQL.
9. Provide authenticated, role-aware workflows for administrators, campaign managers, and staff.
10. Provide customer-specific SHAP explanations when the loaded model and explanation artifact support them.
11. Import and score CSV customer batches in memory without automatically inserting them into MySQL.

## Technology stack

- Python 3.11-compatible application code
- Pandas, NumPy, scikit-learn, and Joblib
- FastAPI, Pydantic v2, Uvicorn, SQLAlchemy, and PyMySQL
- MySQL 8
- JWT access tokens and Argon2 password hashing
- HTML, CSS, and vanilla JavaScript
- Chart.js loaded by the frontend
- Pytest
- Optional Alembic development tooling

## System architecture

```text
Browser
  |
  | same-origin deployment or configurable local API base URL
  v
HTML/CSS/JavaScript dashboard
  |
  v
FastAPI /api router
  |-- public aggregate endpoints
  |-- JWT authentication and role checks
  |-- customer, campaign, assignment, contact, and prediction APIs
  |
  +--> ProjectDataService
  |      |-- aggregate reports for summary/model information/ROC curve
  |
  +--> BankingModelService
  |      |-- preprocessing + calibrated model artifact
  |      |-- raw ranking score
  |      |-- sigmoid-calibrated probability
  |
  +--> SQLAlchemy/MySQL
         users, customers, campaigns, campaign_customers,
         predictions, contact_logs
```

In production-style same-origin serving, `backend/main.py` serves `frontend/` at `/` and includes the API at `/api`. For standalone local frontend development, `frontend/js/api.js` selects a configurable API base URL.

## Dataset

The project uses the UCI Bank Marketing dataset, specifically the `bank-full.csv` variant for the training/evaluation workflow.

Official source: [UCI Machine Learning Repository — Bank Marketing](https://archive.ics.uci.edu/dataset/222/bank+marketing).

Dataset citation:

> Moro, S., Rita, P., & Cortez, P. (2014). A data-driven approach to predict the success of bank telemarketing. *Decision Support Systems, 62*, 22–31. https://doi.org/10.1016/j.dss.2014.03.001

The raw dataset is a development/training artifact and should not be published in a public repository unless separately approved. Runtime summary values are stored as verified aggregates in `backend/data_service.py`; ROC coordinates are stored in `reports/phase3_5_roc_curve.json`.

## Machine-learning methodology

The preprocessing pipeline validates the input, separates the target, excludes leakage-prone `duration`, and applies the project encoding/scaling transformations. The model comparison includes Logistic Regression, Decision Tree, Random Forest, and Gradient Boosting.

The selected model is Tuned Gradient Boosting. Its saved calibrated artifact is loaded by `backend/ml_service.py`; requests do not retrain the model.

### Explainability

`backend/explanation_service.py` provides customer-specific SHAP explanations for the calibrated response probability. It uses the compact `models/shap_background.json` artifact, validates the feature schema, excludes `duration` and `y`, and reports an explicit unavailable state if a safe explanation cannot be generated. The frontend distinguishes global feature importance from individual SHAP contributions; SHAP values describe model contribution relative to a background baseline and are not causal effects.

### Verified outer-test metrics

The selected model's untouched outer-test metrics are recorded in `reports/phase2_model_results.json`:

| Metric | Tuned Gradient Boosting |
|---|---:|
| Accuracy | 0.8033 |
| Precision | 0.3268 |
| Recall | 0.6427 |
| F1 | 0.4333 |
| ROC-AUC | 0.7998 |
| PR-AUC | 0.4466 |

The complete comparison is available in `reports/phase2_model_comparison.csv` and `reports/phase2_model_results.json`.

## Probability calibration

Phase 3.5 generated development out-of-fold predictions using five folds. The base pipeline was separated from its validation rows during out-of-fold generation. Calibration selection did not use the untouched outer test set.

The selected method is sigmoid/Platt scaling:

- raw outer-test Brier score: `0.168232`
- sigmoid-calibrated outer-test Brier score: `0.081487`
- actual outer-test responders: `1,058`
- raw expected responders: approximately `3,627.9`
- sigmoid expected responders: approximately `1,053.1`
- isotonic expected responders: approximately `1,048.4`

Lower Brier score indicates better probability reliability. The calibrated artifact is `models/calibrated_best_model.joblib` when local model files are available. The model service explicitly extracts the base model's positive-class score for ranking and the calibrated model's positive-class probability for response estimates.

## Customer prioritization and capacity analysis

`POST /api/prioritize` sorts customers in descending raw ranking score. Each response keeps the raw score and calibrated probability in separate fields.

`POST /api/capacity-analysis` applies the documented rule:

```text
selected_count = floor(N × capacity_percentage / 100)
```

with 100% explicitly selecting all available customers. The response sums calibrated probabilities to produce `expected_responders_estimate`. Historical actual outcomes are not returned for future customer inputs.

CSV customer batches can be loaded by the frontend and sent to `POST /api/prioritize/in-memory` and `POST /api/capacity-analysis/in-memory`. The parser supports comma-separated project files and semicolon-delimited UCI `bank-full.csv` files, handles a UTF-8 BOM, generates deterministic IDs when needed, and excludes `duration` and `y` from inference. These requests do not insert uploaded rows into MySQL.

## Database design

The SQLAlchemy models in `backend/models.py` represent six tables:

- `users`: identity, role, active status, and password hash.
- `customers`: public `customer_id` plus validated pre-call attributes.
- `campaigns`: campaign metadata and `created_by` foreign key.
- `campaign_customers`: campaign/customer assignments, assignment status, timestamps, and optional `assigned_to_user_id` for staff allocation.
- `predictions`: customer/campaign prediction history, raw score, calibrated probability, and `predicted_by`.
- `contact_logs`: append-only contact history with optional campaign and user references.

The campaign/customer pair has a uniqueness constraint. Foreign keys protect relationships, and route logic protects historical predictions and contacts from unsafe deletion.

Campaign assignments may optionally contain `assigned_to_user_id` for staff allocation. Contact and prediction history is filtered by role and campaign/customer scope before pagination or aggregation.

## Authentication and roles

Authentication is implemented with Argon2 password hashing, HS256 JWT access tokens, required `sub`/`iat`/`exp` claims, configurable expiration (default 30 minutes), database lookup of the current user on every protected request, and rejection of inactive or deleted users. Role checks use the current database record rather than client-supplied role data.

Roles:

- `admin`: user management and full authorized operational access.
- `campaign_manager`: owned campaign workflows, authorized customers, staff allocation, prioritization, and capacity analysis within permitted campaigns.
- `staff`: assigned customer/campaign workflows and permitted contact logging; no batch prioritization or capacity analysis.

The frontend keeps the access token in JavaScript memory. Backend authorization remains the security boundary.

## API documentation

Start the backend, then open `http://127.0.0.1:8000/docs`.

### Public endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/auth/login` | Issue a JWT for valid active-user credentials |
| GET | `/api/health` | Minimal application/model status |
| GET | `/api/summary` | Aggregate project and evaluation statistics |
| GET | `/api/model-info` | Model features, metrics, calibration, and verified importance values |
| GET | `/api/roc-curve` | Aggregate held-out ROC coordinates and AUC |

### Authentication and user management

| Method | Endpoint | Access |
|---|---|---|
| GET | `/api/auth/me` | Authenticated user |
| POST | `/api/users` | Admin only |
| GET | `/api/users` | Admin only |
| PATCH | `/api/users/{user_id}/status` | Admin only; protects final active admin and self-deactivation |

### Customer and campaign APIs

Customer and campaign business endpoints require authentication. Managers are scoped to campaigns they created and associated customers. Staff are scoped to assigned customer/campaign pairs. Admins retain full access allowed by each route.

| Method | Endpoint |
|---|---|
| POST/GET | `/api/customers` |
| GET/PUT/DELETE | `/api/customers/{customer_id}` |
| POST/GET | `/api/campaigns` |
| GET/PUT/DELETE | `/api/campaigns/{campaign_id}` |
| POST | `/api/campaign-assignments` |
| GET | `/api/campaigns/{campaign_id}/customers` |
| GET | `/api/customers/{customer_id}/campaigns` |
| PATCH/DELETE | `/api/campaign-assignments/{campaign_customer_id}` |

### Contacts and predictions

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/contacts` | Append a permitted contact record |
| GET | `/api/contacts` | Authorized contact history with pagination/filters |
| GET | `/api/contacts/summary` | Authorized aggregate contact summary |
| GET | `/api/contacts/{contact_log_id}` | One authorized contact record |
| GET | `/api/customers/{customer_id}/contacts` | Customer-scoped authorized history |
| GET | `/api/campaigns/{campaign_id}/contacts` | Campaign-scoped authorized history |
| POST | `/api/predict` | Authenticated single-customer prediction |
| POST | `/api/predict/explanation` | Authenticated customer-specific SHAP explanation |
| GET | `/api/customers/{customer_id}/explanation` | Authorized customer-specific SHAP explanation |
| POST | `/api/prioritize` | Admin/manager batch prioritization with campaign scope rules |
| POST | `/api/prioritize/in-memory` | Admin/manager prioritization of non-persisted CSV customers |
| POST | `/api/capacity-analysis` | Admin/manager capacity analysis with campaign scope rules |
| POST | `/api/capacity-analysis/in-memory` | Admin/manager capacity analysis of non-persisted CSV customers |
| GET | `/api/predictions` | Authorized prediction history with pagination/filtering |

Customer ingestion is available through `POST /api/customers/import` for authenticated Admin and Campaign Manager users. The import validates CSV structure and rows and can create database customers and campaign assignments transactionally. CSV prioritization is separate: the in-memory endpoints score uploaded rows without inserting them.

Prediction inputs use `customer_id`, `age`, `job`, `marital`, `education`, `default`, `balance`, `housing`, `loan`, `contact`, `day`, `month`, `campaign`, `pdays`, `previous`, and `poutcome`. `duration` and `y` are rejected.

## Installation

```powershell
python -m pip install -r .\requirements.txt
```

For development/testing tools:

```powershell
python -m pip install -r .\requirements-dev.txt
```

Create a local `.env` from `.env.example`. Never commit `.env` or real credentials. Local database-backed operation requires database settings and `DB_PASSWORD`; protected endpoints require a strong `JWT_SECRET_KEY` of at least 32 bytes. The model loader defaults to local artifact mode; S3-compatible mode requires private storage configuration and SHA-256 values.

## Local execution

For local demonstration, run the backend from the project root with an explicitly selected database. Use a dedicated isolated database for database-backed testing; do not point destructive tests at a production database:

```powershell
$env:DB_NAME="bankingai_test_db"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8001 --reload
```

In a second terminal, run the standalone frontend:

```powershell
.\.venv\Scripts\python.exe -m http.server 5500 --directory frontend
```

Open `http://localhost:5500`. When served by FastAPI, use `http://127.0.0.1:8000/`.
The standalone frontend at port `5500` is configured to call the local backend at
`http://127.0.0.1:8001/api`. For same-origin FastAPI serving on port `8000`, open
the FastAPI URL directly; still set `DB_NAME` explicitly when using the isolated
test database.

For isolated database testing, configure `TEST_DATABASE_URL` using the project's test-database isolation rules. The test URL is validated independently and must never fall back to `DB_NAME`.

## Configuration

Safe variable names and placeholders are documented in `.env.example`:

- `APP_ENV`, `CORS_ALLOWED_ORIGINS`
- `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`
- `JWT_SECRET_KEY`, `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`
- `MODEL_STORAGE_BACKEND`, `MODEL_RUNTIME_DIR`
- `MODEL_STORAGE_ENDPOINT_URL`, `MODEL_STORAGE_BUCKET`, `MODEL_STORAGE_REGION`
- `MODEL_STORAGE_ACCESS_KEY_ID`, `MODEL_STORAGE_SECRET_ACCESS_KEY`
- `MODEL_STORAGE_PREFIX`, `MODEL_VERSION`, `MODEL_SHA256`, `MODEL_METADATA_SHA256`

Production CORS uses explicit origins. Credentials are disabled because the API uses bearer tokens rather than cookie authentication.

## Testing

```powershell
python -m pytest -q
node --check .\frontend\js\api.js
node --check .\frontend\js\app.js
node --check .\frontend\js\charts.js
python -m compileall -q backend tests
```

The existing verified suite result is **116 passed**. It covers API behavior, separate raw/calibrated scores, ranking and capacity validation, frontend payload/workflow checks, model storage, CORS, and RBAC-related behavior. This does not prove live Render deployment or complete mobile/tablet browser coverage.

## Limitations

- The model uses historical UCI data; live campaign drift is not measured.
- Calibration improves held-out probability reliability but does not guarantee future calibration.
- Expected responders are estimates, not guaranteed subscriptions.
- Feature importance is global model importance, not a customer-specific causal explanation.
- Actual future outcomes are not exposed by the API.
- Public Render behavior and production database configuration require separate verification.
- Mobile/tablet responsive behavior has not been certified as a complete device matrix.
- Proprietary model artifacts, customer-level data, credentials, and database exports must remain private.
- Chart.js is loaded from a CDN.

## Disclaimer

Predictions and expected responders are statistical estimates based on historical data. They are not guarantees of customer behavior, subscription, approval, profitability, or suitability. Operational use should include appropriate bank policy, privacy, fairness, compliance, and human-review controls.
