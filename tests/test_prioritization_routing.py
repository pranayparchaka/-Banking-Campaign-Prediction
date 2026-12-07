from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
API_JS = (ROOT / "frontend/js/api.js").read_text(encoding="utf-8")
APP_JS = (ROOT / "frontend/js/app.js").read_text(encoding="utf-8")
MAIN_PY = (ROOT / "backend/main.py").read_text(encoding="utf-8")
ROUTES_PY = (ROOT / "backend/routes.py").read_text(encoding="utf-8")


def test_fastapi_registers_prioritize_router_before_static_frontend():
    assert '@router.post("/prioritize"' in ROUTES_PY
    assert "app.include_router(router)" in MAIN_PY
    assert MAIN_PY.index("app.include_router(router)") < MAIN_PY.index('app.mount("/"')


def test_local_frontend_builds_the_expected_prioritize_url():
    assert 'const LOCAL_API_BASE_URL = "http://127.0.0.1:8001/api"' in API_JS
    assert 'prioritize: (customers) => request("/prioritize"' in API_JS


def test_prioritize_payload_and_errors_are_preserved_for_the_user():
    assert 'JSON.stringify({ customers })' in API_JS
    assert 'prioritize: (customers) => request("/prioritize"' in API_JS
    handler = APP_JS.split("async function handlePrioritize", 1)[1].split("function capacityComparison", 1)[0]
    assert "BankingApi.prioritizeInMemory(customers)" in handler
    assert "alertMsg(error.message)" in handler


def test_login_uses_expected_email_password_payload_and_surfaces_401():
    assert 'body: JSON.stringify({ email, password })' in API_JS
    assert 'response.status === 401' in API_JS
    assert 'Invalid email or password.' not in API_JS
