# BankingAI Code Walkthrough & Evaluator Guide

This walkthrough maps every major BankingAI capability to its exact source files, classes, and functions in the current repository.

---

## 1. Evaluator Quick-Reference Table

| Question / Topic | Primary File(s) | Key Symbol(s) |
|---|---|---|
| How does JWT + Argon2 login work? | [backend/auth.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/auth.py), [backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py) | `hash_password`, `verify_password`, `create_access_token`, `decode_access_token`, `login` |
| How are Admin, Manager, and Staff RBAC enforced? | [backend/auth_dependencies.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/auth_dependencies.py), [backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py) | `get_current_user`, `require_roles`, `_visible_campaign_query`, `_visible_customer_query` |
| Where are the MySQL tables and relationships defined? | [backend/models.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/models.py), [alembic/versions/](file:///c:/Users/hi/Documents/Banking_Campaign_Project/alembic/versions) | `User`, `Customer`, `Campaign`, `CampaignCustomer`, `Prediction`, `ContactLog` |
| How does ML prediction & sigmoid calibration work? | [backend/ml_service.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/ml_service.py), [src/calibration.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/src/calibration.py), [src/preprocessing.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/src/preprocessing.py) | `BankingModelService.predict`, `_probabilities`, `ProbabilityCalibratedModel`, `prepare_features_target` |
| How are customer-specific SHAP explanations generated? | [backend/explanation_service.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/explanation_service.py), [frontend/js/app.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/app.js) | `ExplanationService.explain`, `_build_feature_groups`, `renderExplanationPanel` |
| How does CSV customer import (DB) vs. in-memory CSV work? | [backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py), [frontend/js/app.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/app.js) | `_parse_customer_csv`, `prioritize_in_memory`, `parseDatasetCsv`, `handleCustomerImport` |
| How are customer prioritization and capacity analysis computed? | [backend/ml_service.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/ml_service.py), [frontend/js/app.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/app.js) | `BankingModelService.prioritize`, `BankingModelService.capacity_analysis`, `handleCapacity` |
| How does Manager-to-Staff allocation work? | [backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py), [frontend/js/app.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/app.js) | `list_assignment_staff`, `create_campaign_assignment`, `assignSelectedCustomers` |
| How is contact history scoped and recorded? | [backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py), [frontend/js/app.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/app.js) | `create_contact`, `list_contacts`, `_apply_contact_scope`, `handleStaffContact` |
| How do frontend routing, alerts, and API calls work? | [frontend/index.html](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/index.html), [frontend/js/app.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/app.js), [frontend/js/api.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/api.js) | `openDashboard`, `handleHashRoute`, `showLogin`, `BankingApi.request` |
| How does the 3D Earth public landing page work? | [frontend/js/globe-landing.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/globe-landing.js), [frontend/css/globe-landing.css](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/css/globe-landing.css) | `BankingGlobeLanding`, `createController`, `onBeforeCompile` |

---

## 2. Architecture & Feature Walkthrough

### Authentication and JWT
- **Password hashing & tokens ([backend/auth.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/auth.py)):** `hash_password()` and `verify_password()` use Argon2 (`argon2-cffi` / `PasswordHasher`). `create_access_token()` signs an HS256 JWT with `sub`, `iat`, and `exp` claims using `_jwt_secret()` (`JWT_SECRET_KEY`, minimum 32 bytes) and `_jwt_expiration_minutes()` (default 30 minutes).
- **Login & current user ([backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py)):** `login()` (`POST /api/auth/login`) verifies email/password against `User.password_hash`, rejects inactive users, and returns `access_token` + user metadata. `auth_me()` (`GET /api/auth/me`) returns the authenticated user's current database record.
- **In-memory browser session ([frontend/js/api.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/api.js)):** `accessToken` and `currentUser` are stored in closure variables in JavaScript memory only (never `localStorage` or `sessionStorage`), clearing automatically on logout (`clearAuth()`) or page refresh.

### Admin, Manager, and Staff RBAC
- **Dependencies ([backend/auth_dependencies.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/auth_dependencies.py)):** `get_current_user()` decodes the Bearer JWT via `decode_access_token()`, queries `User` from MySQL on every protected request, and rejects inactive/deleted users with `401`. `require_roles(*allowed_roles)` enforces role membership (`403`) from the database record rather than client-supplied claims.
- **Row-level scoping ([backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py)):**
  - **Admin:** Full operational access plus `/api/users` (`create_user`, `list_users`, `update_user_status`, which blocks self-deactivation and deactivating the final active admin).
  - **Campaign Manager:** Scoped by `_visible_campaign_query()`, `_visible_customer_query()`, `_validate_batch_scope()`, and `_validate_in_memory_batch_scope()` to campaigns where `Campaign.created_by == current_user.user_id`.
  - **Staff:** Scoped to `CampaignCustomer.assigned_to_user_id == current_user.user_id` for customers/campaigns, `_apply_contact_scope()` for contacts, and `_authorized_prediction_customer()` for explanations; denied batch prioritization and capacity analysis.

### Database Models and Relationships
- **ORM models ([backend/models.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/models.py)):**
  - `User` (`users`): identity, `role`, `is_active`, `password_hash`.
  - `Customer` (`customers`): public string `customer_id` plus validated pre-call attributes (`age`, `job`, `marital`, `education`, `default`, `balance`, `housing`, `loan`, `contact`, `day`, `month`, `campaign`, `pdays`, `previous`, `poutcome`).
  - `Campaign` (`campaigns`): campaign metadata and `created_by` foreign key to `users.user_id`.
  - `CampaignCustomer` (`campaign_customers`): unique `(campaign_id, customer_id)` pair, `assignment_status`, and nullable `assigned_to_user_id` referencing `users.user_id`.
  - `Prediction` (`predictions`): `customer_id`, optional `campaign_id`, `predicted_response_class`, `calibrated_response_probability`, `raw_ranking_score`, and `predicted_by`.
  - `ContactLog` (`contact_logs`): append-only outreach history (`contact_channel`, `contact_outcome`, `contact_duration_seconds`, `notes`, `contacted_at`, `contacted_by`).
- **Connection & isolation ([backend/database.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/database.py)):** Loads `.env` (`override=False`), builds `DATABASE_URL` (`mysql+pymysql`), and isolates integration tests via `validate_test_database_url()`.

### ML Prediction and Calibration
- **Pre-call feature contract ([src/preprocessing.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/src/preprocessing.py)):** `prepare_features_target()` and `build_preprocessor()` enforce the 15 pre-call features and explicitly exclude post-call `duration` and historical target `y`.
- **Calibration wrapper ([src/calibration.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/src/calibration.py)):** `ProbabilityCalibratedModel` wraps the tuned Gradient Boosting estimator with out-of-fold sigmoid/Platt calibration (`calibrated_best_model.joblib`).
- **Inference service ([backend/ml_service.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/ml_service.py)):** `BankingModelService` loads the artifact once at FastAPI startup (`backend/main.py` lifespan). `_probabilities()` / `_batch_probabilities()` separate `predict_raw_probability()` (raw score) from `predict_proba()[:, 1]` (sigmoid-calibrated probability), and `predict()` classifies priority via `priority_category()`. `predict()` in [backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py) persists the prediction to `predictions`.

### SHAP Explanations
- **Backend ([backend/explanation_service.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/explanation_service.py)):** `ExplanationService` loads and validates `models/shap_background.json` (`_validate_artifact()`), groups one-hot encoded contributions back to original features (`_build_feature_groups()`), computes customer-specific SHAP contributions for the calibrated probability (`explain()`), verifies reconstruction error, and returns an explicit unavailable state (`_unavailable()`) if safe generation fails.
- **Endpoints & UI ([backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py), [frontend/js/app.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/app.js)):** `prediction_explanation()` (`POST /api/predict/explanation`) and `customer_explanation()` (`GET /api/customers/{customer_id}/explanation`) power `renderExplanationPanel()`, which renders the collapsible `<details class="ai-explanation-details">` **AI Priority** panel on both **AI Prediction** (`#predictionExplanation`) and **My Customers** (`#staffExplanation`).

### CSV Customer Import & In-Memory Batch Parsing
- **Database import ([backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py)):** `POST /api/customers/import` uses `_detect_csv_delimiter()` and `_parse_customer_csv()` to validate rows and transactionally insert customers + optional campaign assignments for Admin/Manager users.
- **In-memory CSV scoring ([frontend/js/app.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/app.js), [backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py)):** `parseDatasetCsv()` supports both project CSVs and semicolon-delimited UCI `bank-full.csv` (excluding `duration` and `y`, generating deterministic `uci-XXXXXX` IDs) and sends batches to `prioritize_in_memory()` (`POST /api/prioritize/in-memory`) or `capacity_analysis_in_memory()` (`POST /api/capacity-analysis/in-memory`) without writing to MySQL.

### Customer Prioritization & Capacity Analysis
- **Prioritization (`BankingModelService.prioritize`):** Scores all batch rows (up to `MAX_BATCH_CUSTOMERS = 45211` in [backend/schemas.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/schemas.py)), sorts deterministically by descending calibrated probability, raw score, and `customer_id`, and assigns `priority_rank`.
- **Capacity analysis (`BankingModelService.capacity_analysis`):** Applies `floor(N × capacity_percentage / 100)` (with `100%` selecting all `N` rows), sums calibrated probabilities for `expected_responders_estimate`, and returns both `customers` (selected) and `ranked_customers` (for selected/remaining pagination in `renderCapacityQueues()` and charts in [frontend/js/charts.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/charts.js)).

### Staff Assignment
- **Backend ([backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py)):** `list_assignment_staff()` (`GET /api/assignment-staff`) returns only active `staff` users; `create_campaign_assignment()` (`POST /api/campaign-assignments`) and `update_campaign_assignment()` (`PATCH /api/campaign-assignments/{campaign_customer_id}`) validate campaign ownership and assignee eligibility (`_validate_staff_assignee()`).
- **Frontend ([frontend/js/app.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/app.js)):** `renderPriority()` calls `updatePrioritySelectionUI()` to reveal `#managerAssignmentPanel`, allowing Managers/Admins to select `High`/`Medium` DB-persisted customers and assign them via `assignSelectedCustomers()`.

### Contact History
- **Backend ([backend/routes.py](file:///c:/Users/hi/Documents/Banking_Campaign_Project/backend/routes.py)):** `create_contact()` (`POST /api/contacts`) derives `contacted_by` from the authenticated user and appends to `contact_logs`; `list_contacts()`, `list_customer_contacts()`, and `contact_summary()` apply `_apply_contact_scope()` before pagination or aggregation.
- **Frontend ([frontend/js/app.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/app.js)):** `loadStaffWorkspace()`, `renderStaffDetails()`, and `handleStaffContact()` display customer profile, timeline, and outreach logging, explicitly marking eligibility `Unavailable` (`No consent or cooldown policy is stored.`).

### Frontend Routing and API Integration
- **Routing ([frontend/js/app.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/app.js)):** `init()` wires `handleHashRoute()` (`hashchange`) and `openDashboard()`, enforcing `isAllowedSection(id, user)`. Unauthenticated visitors at `/` or `#home` see `#globeLanding`; `Sign In` (`#globeSignIn`) and `Explore Dashboard` (`#globeExplore`) open `#loginPanel`; authenticated `Home` (`#backHome`) shows `#landing`; `Log out` (`#logoutButton`) clears auth and returns to `#globeLanding`.
- **API client ([frontend/js/api.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/api.js)):** `getApiBaseUrl()` routes `localhost:5500` / `127.0.0.1:5500` to `http://127.0.0.1:8001/api` and same-origin deployments to `${location.origin}/api`; `request()` attaches the in-memory Bearer token and handles timeouts/401s.

### Three.js Earth Rendering
- **Implementation ([frontend/js/globe-landing.js](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/js/globe-landing.js), [frontend/css/globe-landing.css](file:///c:/Users/hi/Documents/Banking_Campaign_Project/frontend/css/globe-landing.css)):** `createController()` initializes a Three.js `r149` `WebGLRenderer` (`sRGBEncoding`, `ACESFilmicToneMapping`) with 4 local textures under `frontend/assets/earth/` (`earth_atmos_2048.jpg`, `earth_lights_2048.png`, `earth_clouds_1024.png`, `earth_normal_2048.jpg`), custom `onBeforeCompile` day/night ocean & warm city-light blending, an independent cloud sphere, a single electric-blue Fresnel atmospheric rim, a limb-anchored sunrise sprite, a subtle starfield, `ResizeObserver` responsiveness, `prefers-reduced-motion` support, WebGL fallback, and `start()` / `stop()` / `dispose()` lifecycle hooks.
