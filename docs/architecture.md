# BankingAI System Architecture

This document describes the current source implementation. Production
connectivity, deployment configuration, and browser behavior still require
environment-specific verification.

## Component architecture

```mermaid
flowchart TD
    U[User] --> FE[HTML CSS JavaScript dashboard]
    FE -->|JWT bearer API requests| API[FastAPI /api router]
    API --> AUTH[Argon2 authentication and database-backed RBAC]
    API --> DB[SQLAlchemy and MySQL]
    API --> ML[BankingModelService]
    API --> EX[ExplanationService]
    API --> DS[ProjectDataService]
    ML --> MODEL[Calibrated Gradient Boosting artifact]
    MODEL --> PRE[Pre-call preprocessing]
    MODEL --> CAL[Sigmoid calibration]
    EX --> BG[shap_background.json]
    DS --> REPORTS[Aggregate JSON reports]
```

## Frontend

The dashboard is implemented in:

- `frontend/index.html`: landing page, login interface, dashboard sections,
  forms, result containers, and navigation.
- `frontend/js/api.js`: API base URL selection, JWT-in-memory handling, request
  wrappers, error handling, and endpoint payload construction.
- `frontend/js/app.js`: authentication state, role-aware navigation, customer
  lookup, prediction, explanations, CSV parsing, prioritization, capacity
  analysis, assignments, contacts, and rendering.
- `frontend/js/charts.js`: dashboard and model/capacity visualizations.
- `frontend/css/styles.css`: dark navy/blue theme, cards, tables, forms,
  responsive layout, modal behavior, and collapsible explanation styling.

When hosted on `localhost:5500` or `127.0.0.1:5500`, `api.js` uses
`http://127.0.0.1:8001/api`. When the frontend is served by FastAPI on the same
origin, it uses `${location.origin}/api`. Other hosted environments use the
configured/deployed API behavior in `api.js`. Bearer tokens remain in JavaScript
memory and are not persisted in browser storage.

## FastAPI application

`backend/main.py` creates the FastAPI application, configures explicit CORS
origins, initializes the model/data/explanation services during lifespan, mounts
the `/api` router, and serves the frontend for same-origin deployment.

`backend/routes.py` contains the API routes. Pydantic request/response contracts
are in `backend/schemas.py`. Protected routes obtain the current user through
`get_current_user()` or `require_roles()`; authorization is enforced on the
backend rather than by frontend visibility.

## Authentication and RBAC

`backend/auth.py` provides Argon2 password hashing and HS256 JWT creation and
validation. Tokens require identity and time claims, expire, and require a
strong configured secret. `backend/auth_dependencies.py` loads the current user
from MySQL on each protected request and rejects inactive or deleted users.

Roles:

- **Admin:** full authorized customer, campaign, assignment, contact, prediction,
  and user-management access. User status controls protect the final active
  admin and prevent self-deactivation.
- **Campaign Manager:** owns and manages campaigns, sees associated customers,
  assigns eligible active staff, and runs scoped prediction, prioritization,
  capacity, contact, and import workflows.
- **Staff:** sees only assigned customer-campaign pairs, can view permitted
  details/history and log contacts, and cannot use batch prioritization or
  capacity analysis.

## Database and persistence

`backend/database.py` provides the application engine/session dependency and a
separate explicitly validated test-database configuration. `backend/models.py`
defines:

- `users`
- `customers`
- `campaigns`
- `campaign_customers`
- `predictions`
- `contact_logs`

Campaign/customer pairs are unique. `campaign_customers.assigned_to_user_id`
supports nullable staff allocation and references `users.user_id`. Foreign keys,
status validation, transaction handling, and route-level historical protections
preserve relationships and prevent unsafe deletion. Contact and prediction
queries are scoped before pagination or aggregation.

## API surface

Public aggregate/authentication routes include:

- `POST /api/auth/login`
- `GET /api/health`
- `GET /api/summary`
- `GET /api/model-info`
- `GET /api/roc-curve`

Protected API groups include:

- `GET /api/auth/me`
- Admin user management: `/api/users` and `/api/users/{user_id}/status`
- Customer CRUD and `POST /api/customers/import`
- Campaign CRUD
- Campaign assignment creation, update, deletion, and scoped retrieval
- Contact creation, history, summaries, customer history, and campaign history
- `POST /api/predict`
- `POST /api/predict/explanation`
- `GET /api/customers/{customer_id}/explanation`
- `GET /api/predictions`
- `POST /api/prioritize`
- `POST /api/prioritize/in-memory`
- `POST /api/capacity-analysis`
- `POST /api/capacity-analysis/in-memory`

The in-memory endpoints are for CSV/future-customer batches. They validate role
and campaign scope, run inference without customer lookups or inserts, and do
not create predictions, assignments, or contact logs.

## Machine-learning service

`backend/ml_service.py` loads the calibrated model once during application
startup. `src/preprocessing.py` defines the pre-call feature contract:

`age`, `job`, `marital`, `education`, `default`, `balance`, `housing`, `loan`,
`contact`, `day`, `month`, `campaign`, `pdays`, `previous`, and `poutcome`.

Historical target `y` and post-call `duration` are excluded. Customer IDs are
metadata only and are never model features. The underlying tuned Gradient
Boosting pipeline produces a raw positive-class score for ranking. The calibrated
wrapper applies sigmoid/Platt scaling to produce the response probability used
for expected responders and priority classification.

Prioritization sorts deterministically by calibrated probability, raw score, and
customer ID according to the current service implementation. Capacity analysis
selects the top K from the ranked list using
`floor(N × capacity_percentage / 100)`, with 100% selecting all available rows.
Selected and remaining ranked customers are returned for frontend pagination.

## CSV import and in-memory CSV scoring

The database import route `POST /api/customers/import` validates uploaded CSV
rows and transactionally inserts valid customers and optional campaign
assignments for authorized Admin/Manager users. Staff are denied.

The frontend CSV prioritization path is separate. It supports comma-separated
project files, semicolon-delimited UCI-style files, UTF-8 BOMs, deterministic
generated IDs, quoted fields, and row-level validation. It excludes `duration`
and `y`, then sends the validated rows to the in-memory prioritization or
capacity endpoint without inserting them into MySQL.

## Explainability

`backend/explanation_service.py` provides customer-specific SHAP explanations
for the calibrated response probability. It loads and validates
`models/shap_background.json`, which contains compact aggregate background
prototypes rather than customer-level records. The service preserves feature
order, excludes `duration`, `y`, and customer IDs, groups transformed SHAP values
back to original features, and checks probability reconstruction error.

The frontend also displays verified global feature importance in Model
Intelligence. Global importance is not presented as a customer-specific causal
explanation. If individual SHAP generation is unavailable, the API and frontend
report that state explicitly instead of fabricating contributions.

## Runtime data services and artifacts

`backend/data_service.py` does not require `bank-full.csv` for dashboard summary
or ROC generation. Summary totals are verified aggregate constants and model
metadata/ROC values are loaded from aggregate JSON reports:

- `reports/phase2_model_results.json`
- `reports/phase3_5_calibration_results.json`
- `reports/phase3_5_roc_curve.json`

The trained model and metadata are loaded through `backend/model_storage.py`.
Local mode uses project model files; S3-compatible mode can download private
versioned artifacts to a private runtime directory and validates SHA-256 hashes
before deserialization. Real provider configuration remains deployment work.
