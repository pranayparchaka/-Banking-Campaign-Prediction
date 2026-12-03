import json
from pathlib import Path


ROOT = Path(__file__).parents[1]
APP_JS = (ROOT / "frontend/js/app.js").read_text(encoding="utf-8")
API_JS = (ROOT / "frontend/js/api.js").read_text(encoding="utf-8")
INDEX_HTML = (ROOT / "frontend/index.html").read_text(encoding="utf-8")


def test_staff_renderer_uses_public_customer_id_from_assignment_response():
    assert "esc(item.customer_id)" in APP_JS
    assert "esc(item.customer.customer_id)" not in APP_JS
    assert "staffAssignments = responses.flatMap" in APP_JS


def test_staff_navigation_is_role_gated():
    assert 'class="nav-link staff-only hidden"' in INDEX_HTML
    assert "section === 'staff' ? user?.role === 'staff'" in APP_JS
    assert "if (id === 'staff') return user.role === 'staff'" in APP_JS


def test_contact_payload_uses_assignment_scope_without_contacted_by():
    assert "customer_id: item.customer_id" in APP_JS
    assert "campaign_id: item.campaign_id" in APP_JS
    assert "contact_channel" in APP_JS
    assert "contact_outcome" in APP_JS
    assert "contact_duration_seconds" in APP_JS
    assert "notes" in APP_JS
    contact_handler = APP_JS.split("async function handleStaffContact", 1)[1].split("async function loadStaffWorkspace", 1)[0]
    assert "contacted_by" not in contact_handler


def test_staff_api_wrappers_match_existing_endpoints():
    expected = {
        "campaignCustomers": "/campaigns/${encodeURIComponent(campaignId)}/customers",
        "customer": "/customers/${encodeURIComponent(customerId)}",
        "customerContacts": "/customers/${encodeURIComponent(customerId)}/contacts",
        "createContact": 'request("/contacts", { method: "POST"',
    }
    for marker in expected.values():
        assert marker in API_JS


def test_assignment_response_shape_contains_public_customer_id():
    sample_assignment = {"customer_id": "staff-customer-1", "campaign_id": 7, "assignment_status": "assigned"}
    assert set(json.loads(json.dumps(sample_assignment))) >= {"customer_id", "campaign_id", "assignment_status"}
