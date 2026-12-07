# BankingAI 10–15 Minute Demonstration Guide

Use disposable or locally seeded accounts only. Replace the placeholders below
with approved demonstration credentials; never place real passwords, JWTs,
database credentials, or private model files in this document.

```text
ADMIN_EMAIL / ADMIN_PASSWORD
MANAGER_EMAIL / MANAGER_PASSWORD
STAFF_EMAIL / STAFF_PASSWORD
```

## Before the demonstration

1. Start the backend from the project root with the approved isolated database
   selected explicitly.
2. For standalone frontend testing, serve `frontend/` on port 5500. The local
   frontend routes requests to `http://127.0.0.1:8001/api` when opened on
   `localhost:5500` or `127.0.0.1:5500`.
3. Open the dashboard and keep `/docs` available for API inspection.
4. Confirm the API status indicator is online before using protected features.

## 1. Public globe landing page and authenticated Home — 1 minute

Observe the unauthenticated BankingAI public landing page (`#globeLanding`), featuring the centered 3D Earth, `Home`, `Features`, `Model`, `About`, `Sign In`, `Explore Dashboard`, and `Watch Demo` controls. Click **Sign In** (or **Explore Dashboard** while logged out) to open the Sign In modal, and test close, Cancel, Escape, and outside-click if time permits.

After signing in, clicking **Home** in the dashboard topbar opens the authenticated bank-building landing view (`#landing`) with the bank artwork, project objective, and public summary cards.

Demonstrates the public presentation layer, protected entry flow, public aggregate endpoints, and login entry point.

## 2. Admin login and User Management — 1 minute

Click **Sign In**, enter the approved Admin credentials, and submit.

Expected: the dashboard opens, the authenticated role is visible, overview cards load, and Admin navigation is available. Open **User Management** (`#adminUsers`) in the sidebar to inspect the accounts table, search filter, **Create User** form, and **Activate/Deactivate** controls (use disposable test accounts only; self-deactivation and final-admin deactivation are blocked).

Demonstrates JWT authentication, active-user validation, role-aware navigation, and administrative user management.

## 3. Campaign management — 1 minute

Open the campaign workflow or use Swagger. Create or inspect a safe campaign
using a valid date range and one of these supported statuses:

- `planned`
- `active`
- `completed`
- `cancelled`

Expected: invalid date ranges are rejected and campaign ownership is preserved.
The status `paused` is not supported by the current validation contract.

## 4. AI Prediction — 2 minutes

1. Open **AI Prediction**.
2. Search or load an authorized customer where applicable.
3. Confirm the customer fields populate the form.
4. Select a campaign when the role requires one.
5. Click **Predict Customer Response**.

Expected: the result shows predicted class, calibrated response probability,
raw ranking score, priority category, and the probability disclaimer. `duration`
and `y` are not prediction inputs.

Expand **View explanation** to show the compact, collapsible customer-specific
SHAP explanation. It should show baseline, reconstruction information, and
positive/negative contributions when available. If a safe explanation cannot be
generated, the UI must say that it is unavailable rather than inventing values.

## 5. Customer prioritization with CSV — 2 minutes

1. Open **Customer Prioritization**.
2. For a Manager, select an owned campaign. Admin may use the permitted scope.
3. Choose a supported `.csv` file.
4. Confirm the filename appears and click **Load CSV**.
5. Review validation messages and the loaded customer count.
6. Click **Prioritize Customers**.
7. Use the search/filter controls and export the current queue if required.

Expected: the CSV is parsed in memory, not inserted into MySQL. Comma-separated
files and semicolon-delimited UCI-style files are supported; a UTF-8 BOM is
handled; `duration` and `y` are excluded from inference. Results show raw score,
calibrated probability, rank, and priority. CSV-only customers cannot be
assigned to staff until they are imported through the database customer-import
workflow.

## 6. Capacity Analysis — 1.5 minutes

1. Open **Capacity Analysis**.
2. Select an authorized campaign where required.
3. Load the available in-memory CSV/customer batch.
4. Choose a capacity percentage and enter a contact cost if supported by the
   current screen.
5. Click **Analyze Scenario**.

Expected: metric cards, selected customers, expected responders, average
probability, and the ranked queue appear from the API response. The selected
queue contains the top K customers according to the existing ranking. The
implementation uses `floor(N × capacity_percentage / 100)`, with 100% selecting
all available customers. Pagination is used for long ranked queues.

Expected responders are model estimates, not guaranteed subscriptions.

## 7. Campaign Insights and Model Intelligence — 1 minute

Open the Campaign Insights control and then **Model Intelligence**.

Expected: verified historical aggregate metrics, model name, calibration method,
evaluation metrics, and global top-five feature importance are shown. Explain
that global feature importance is not a customer-specific causal explanation.
Point out Tuned Gradient Boosting, Sigmoid/Platt calibration, duration
exclusion, and separate ranking/probability semantics.

## 8. Manager restrictions — 1 minute

Log out and sign in with the approved Manager credentials.

Expected:

- Only owned or otherwise authorized campaigns are available.
- Prioritization and Capacity Analysis require an authorized campaign.
- Staff allocation lists eligible active staff only.
- Another Manager's campaign is rejected by the backend even if a client sends
  its ID manually.

Frontend visibility is not the security boundary; the backend performs the
authorization checks.

## 9. Staff Customer Info and contact logging — 1.5 minutes

Log out and sign in with the approved Staff credentials. Open **My Customers**
and select an assigned customer.

Expected: only authorized customer-campaign assignments are visible. Customer
details, permitted contact history, last contacted date, previous outcome, and a
contact timeline appear. The compact **AI Priority / View explanation** panel
uses the same customer-specific SHAP behavior as AI Prediction.

Submit one safe contact outcome using approved disposable data. The backend
derives `contacted_by` from the authenticated user. Eligibility is shown as
unavailable when consent and cooldown policy data are not stored; the UI must
not invent a contact rule.

## 10. Logout — 30 seconds

Click **Log out**.

Expected: in-memory authentication is cleared, protected sections close or
request sign-in, and no token is persisted in localStorage or sessionStorage.

## Optional Swagger handover

Use `/docs` to show the implemented authentication, CRUD, customer import,
assignment, contact, prediction, explanation, in-memory prioritization, and
in-memory capacity-analysis APIs. Use disposable test data only and never point
destructive operations at a production database.
