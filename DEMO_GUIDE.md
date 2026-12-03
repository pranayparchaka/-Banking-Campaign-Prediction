# BankingAI 10–15 Minute Demonstration Guide

Use approved disposable or seeded accounts. Do not place real passwords, JWTs, database credentials, or private model files in the demonstration or this document.

```text
ADMIN_EMAIL / ADMIN_PASSWORD
MANAGER_EMAIL / MANAGER_PASSWORD
STAFF_EMAIL / STAFF_PASSWORD
```

## Before the demonstration

1. Start the backend: `python -m uvicorn backend.main:app --reload`.
2. If using the standalone frontend, start: `python -m http.server 5500 --directory frontend`.
3. Open the local dashboard or the FastAPI same-origin page.
4. Confirm the API status indicator is online.
5. Keep `/docs` available in a second tab for route inspection.

## 1. Landing page — 1 minute

Observe the BankingAI landing page.

Expected: the pre-call prediction headline, bank artwork, navigation, dashboard buttons, and API-backed customer/response/model statistics appear.

Demonstrates the problem statement, project branding, frontend presentation, and API integration.

## 2. Admin login and dashboard — 1 minute

Click **Sign in**, enter `ADMIN_EMAIL` and `ADMIN_PASSWORD`, then click **Sign in**.

Expected: the authenticated dashboard opens, the admin role is visible, admin navigation is available, and overview cards load aggregate statistics.

Demonstrates JWT login, active-user validation, role-aware navigation, and dashboard integration.

## 3. Campaign management — 1 minute

Open the campaign workflow or use Swagger at `/docs`. Create or inspect a safe demonstration campaign with valid dates.

Expected: allowed statuses are `planned`, `active`, `paused`, `completed`, and `cancelled`; an end date earlier than the start date is rejected; the creator is preserved.

Demonstrates database CRUD, validation, ownership metadata, and campaign management.

## 4. Customer prediction — 2 minutes

1. Open **AI Prediction**.
2. Use the sample values or enter a valid pre-call profile.
3. Complete Customer Details, Contact History, and Campaign Details.
4. Click **Run Prediction**.

Expected: predicted class, calibrated response probability, raw ranking score, priority category, and a non-guarantee disclaimer appear. `duration` is not requested because it is only known after a call.

Demonstrates model inference, calibration, leakage avoidance, and score/probability separation.

## 5. Customer prioritization — 2 minutes

1. Open **Customer Prioritization**.
2. For a manager, select an owned campaign. For an admin, select or leave campaign scope as permitted.
3. Click **Use sample batch** or enter a supported customer JSON batch.
4. Choose Top-N and click **Prioritize customers**.
5. Search using **Search Customer ID**.

Expected: rows are sorted by raw ranking score, calibrated probability is shown separately, priority rank/category are visible, and search filters Customer ID. Manager ownership/membership rules are enforced by the backend. Staff do not receive this batch operation.

Demonstrates practical outreach prioritization under capacity limits and server-side RBAC.

## 6. Capacity analysis — 1.5 minutes

1. Open **Capacity Analysis**.
2. Select an authorized campaign when required.
3. Load the sample customer batch.
4. Choose a capacity such as 20% and click **Analyze capacity**.

Expected: selected customer count, average calibrated probability, expected responders estimate, capacity usage, selected queue, and the API-backed chart appear. The queue preserves raw-score ranking. Explain that Top-K uses floor-based selection, with 100% selecting all available customers.

Demonstrates efficiency-versus-coverage decision support.

## 7. Campaign Insights — 30 seconds

Click the clover/insights control in the dashboard header.

Expected: a compact panel shows verified historical response rate, held-out ROC-AUC/PR-AUC, and calibration guidance. It identifies these as historical/evaluation signals rather than live performance.

## 8. Model Intelligence — 1 minute

Open **Model Intelligence** and point out Tuned Gradient Boosting, Sigmoid/Platt calibration, ROC-AUC, Brier score, the verified top-five global feature-importance values, and the duration-excluded note.

Expected: the section explains that importance is global model importance, not a customer-specific causal explanation.

## 9. Manager restrictions — 1 minute

Log out, sign in with `MANAGER_EMAIL` and `MANAGER_PASSWORD`, and open campaigns, assignments, prioritization, and capacity analysis. Attempt to select or request another manager's campaign.

Expected: only owned/authorized workflows are available and cross-manager access is rejected by the backend, even if a client supplies another campaign ID.

## 10. Staff assigned-customer workflow — 1.5 minutes

Log out and sign in with `STAFF_EMAIL` and `STAFF_PASSWORD`. Open **My Customers**, select an assigned customer, review details/history, enter channel/outcome/duration/notes, and click **Save contact**.

Expected: only assigned customer/campaign pairs are visible; permitted contact history is shown; the backend derives `contacted_by` from the authenticated user; staff cannot use prioritization or capacity analysis.

## 11. Logout — 30 seconds

Click **Log out**.

Expected: protected dashboard state closes, in-memory authentication is cleared, and protected sections request sign-in again.

## Optional Swagger handover

Show `/docs` routes including `/api/auth/login`, `/api/predict`, `/api/prioritize`, `/api/capacity-analysis`, `/api/campaign-assignments`, `/api/contacts`, and `/api/predictions`. Use only disposable test data and never point destructive tests at `bankingai_db`.
