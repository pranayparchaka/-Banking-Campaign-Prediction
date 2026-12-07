from pathlib import Path


ROOT = Path(__file__).parents[1]
APP_JS = (ROOT / "frontend/js/app.js").read_text(encoding="utf-8")
CHARTS_JS = (ROOT / "frontend/js/charts.js").read_text(encoding="utf-8")
INDEX_HTML = (ROOT / "frontend/index.html").read_text(encoding="utf-8")


def test_priority_export_preserves_order_and_uses_csv_escaping():
    assert 'id="exportPriorityButton"' in INDEX_HTML
    assert "function csvCell(value)" in APP_JS
    assert "function downloadPriorityCsv()" in APP_JS
    assert "latestPriorityRows.forEach" in APP_JS
    assert "'customer_id', 'priority_rank', 'calibrated_response_probability', 'priority'" in APP_JS
    assert "bankingai-prioritized-customers.csv" in APP_JS


def test_capacity_simulator_uses_returned_probabilities_and_explicit_cost():
    assert 'id="contactCost"' in INDEX_HTML
    assert 'id="capacityComparisonTable"' in INDEX_HTML
    assert "function capacityComparison(result, cost)" in APP_JS
    assert "calibrated_response_probability" in APP_JS
    assert "selectedCount * cost" in APP_JS
    assert "no campaign cost is assumed" in APP_JS
    assert "DashboardCharts.capacityScenario(result, rows)" in APP_JS
    assert "capacityScenario(result,comparison)" in CHARTS_JS


def test_capacity_dashboard_displays_selected_and_remaining_ranked_customers():
    assert "result.ranked_customers || result.customers" in APP_JS
    assert "capacityRemainingTable" in APP_JS
    assert "renderCapacityQueues()" in APP_JS
    assert "capacityRemainingPagination" in APP_JS


def test_ranked_queues_use_bounded_pagination_controls():
    assert "priorityPageSize = 50" in APP_JS
    assert "value=\"200\"" in APP_JS
    assert "priorityPagination" in APP_JS
    assert "Showing ${start.toLocaleString()}" in APP_JS
    assert "rows.slice(start, start + pageSize)" in APP_JS
    assert "Total eligible customers" in APP_JS
    assert "capacityAvailable" in APP_JS


def test_prediction_explanation_is_transparent_when_instance_values_are_unavailable():
    assert '<details class="ai-explanation-details">' in APP_JS
    assert '<details class="ai-explanation-details" open' not in APP_JS
    assert "View explanation" in APP_JS
    assert 'class="ai-explanation-content"' in APP_JS
    assert "Individual explanation unavailable" in APP_JS
    assert "SHAP values describe model contribution relative to the background baseline" in APP_JS


def test_prediction_customer_lookup_populates_fields_and_invalidates_stale_results():
    assert "loadPredictionCustomer" in APP_JS
    assert "BankingApi.customer(customerId)" in APP_JS
    assert "Object.keys(wizardData)" in APP_JS
    assert "loadedPredictionCustomerId = null" in APP_JS
    assert "resetPredictionResult()" in APP_JS


def test_prediction_prevents_duplicate_requests_and_checks_response_identity():
    assert "if (predictionInFlight) return" in APP_JS
    assert "predictionInFlight = true" in APP_JS
    assert "Prediction response did not match the selected customer." in APP_JS
    assert "loading(button, true, 'Predicting…')" in APP_JS


def test_contact_history_uses_actual_timestamps_and_does_not_invent_eligibility():
    assert "contact.contacted_at" in APP_JS
    assert "function formatContactDate(value)" in APP_JS
    assert 'class="contact-summary-grid"' in APP_JS
    assert "No consent or cooldown policy is stored." in APP_JS
    assert "customerContacts" in APP_JS
