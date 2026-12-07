from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INDEX_HTML = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
APP_JS = (ROOT / "frontend/js/app.js").read_text(encoding="utf-8")
API_JS = (ROOT / "frontend/js/api.js").read_text(encoding="utf-8")
ROUTES_PY = (ROOT / "backend/routes.py").read_text(encoding="utf-8")


def test_priority_selection_and_assignment_controls_exist():
    assert 'id="priorityFilter"' in INDEX_HTML
    assert 'data-priority-id' in APP_JS
    assert 'id="managerAssignmentPanel"' in INDEX_HTML
    assert 'id="assignmentStaffSelect"' in INDEX_HTML
    assert 'id="assignSelectedCustomersButton"' in INDEX_HTML


def test_only_high_and_medium_rows_are_selectable():
    priority_rows = APP_JS.split("function priorityTableRows", 1)[1].split("function renderPriority", 1)[0]
    assignment = APP_JS.split("async function assignSelectedCustomers", 1)[1].split("function filterPriority", 1)[0]
    assert "['high', 'medium'].includes(priority)" in priority_rows
    assert "disabled" in priority_rows
    assert "['high', 'medium'].includes(String(row.priority_category).toLowerCase())" in assignment


def test_assignment_uses_existing_staff_and_assignment_wrappers():
    assert 'assignmentStaff: () => request("/assignment-staff")' in API_JS
    assert 'createCampaignAssignment: (assignment)' in API_JS
    assert 'updateCampaignAssignment: (assignmentId, assignment)' in API_JS
    assert "BankingApi.assignmentStaff()" in APP_JS
    assert "BankingApi.createCampaignAssignment" in APP_JS
    assert "BankingApi.updateCampaignAssignment" in APP_JS
    assert "BankingApi.campaignCustomers(campaignId)" in APP_JS
    assert "assigned_to_user_id: staffId" in APP_JS
    assert "Promise.allSettled" in APP_JS


def test_csv_prioritization_uses_the_in_memory_wrapper_only():
    assert 'prioritizeInMemory: (customers) => request("/prioritize/in-memory"' in API_JS
    handler = APP_JS.split("async function handlePrioritize", 1)[1].split("function capacityComparison", 1)[0]
    assert "BankingApi.prioritizeInMemory(customers)" in handler


def test_existing_assignments_are_skipped_or_patched_before_new_posts():
    assignment = APP_JS.split("async function assignSelectedCustomers", 1)[1].split("function filterPriority", 1)[0]
    assert "const existing = (await BankingApi.campaignCustomers(campaignId)).items || [];" in assignment
    assert "kind: 'skipped'" in assignment
    assert "kind: 'updated'" in assignment
    assert "kind: 'created'" in assignment
    assert "created} created, ${updated} reassigned, ${skipped} skipped, ${failed.length} failed" in assignment


def test_staff_directory_is_limited_to_active_staff_and_roles():
    endpoint = ROUTES_PY.split('@router.get("/assignment-staff"', 1)[1].split('@router.patch', 1)[0]
    assert 'require_roles("admin", "campaign_manager")' in endpoint
    assert 'User.role == "staff"' in endpoint
    assert 'User.is_active.is_(True)' in endpoint


def test_staff_workspace_uses_authorized_customer_explanation():
    assert "AI priority" in APP_JS
    assert "customerExplanation" in APP_JS
    assert "Calculated from the authorized customer's current features." in APP_JS
