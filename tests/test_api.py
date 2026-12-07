"""Basic Phase 4 API tests."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from backend.main import app
from backend.data_service import ProjectDataService
from backend.ml_service import BankingModelService
from backend.routes import capacity_analysis, health, model_info, prioritize, predict, roc_curve, summary
from backend.schemas import CapacityAnalysisRequest, CustomerPredictionRequest, PrioritizationRequest


SAMPLE_CUSTOMER = {
    "customer_id": "demo-001",
    "age": 35,
    "job": "management",
    "marital": "married",
    "education": "tertiary",
    "default": "no",
    "balance": 1500,
    "housing": "yes",
    "loan": "no",
    "contact": "cellular",
    "day": 15,
    "month": "may",
    "campaign": 1,
    "pdays": -1,
    "previous": 0,
    "poutcome": "unknown",
}


@pytest.fixture(scope="module", autouse=True)
def initialize_test_services():
    """Initialize the same services once without the environment's hanging TestClient."""
    project_root = Path(__file__).resolve().parents[1]
    app.state.model_service = BankingModelService(project_root)
    app.state.data_service = ProjectDataService(project_root)
    yield


class RequestStub:
    app = app


class FakeQuery:
    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return None


class FakeSession:
    """Minimal non-persistent session for direct route-function tests."""

    def __init__(self):
        self.added = []

    def query(self, *models):
        return FakeQuery()

    def add(self, value):
        self.added.append(value)

    def flush(self):
        for value in self.added:
            if hasattr(value, "customer_pk") and value.customer_pk is None:
                value.customer_pk = 1

    def commit(self):
        return None

    def rollback(self):
        return None


def test_health_and_model_info():
    health_body = health(RequestStub())
    assert health_body["model_loaded"] is True

    info_body = model_info(RequestStub())
    assert info_body["excluded_feature"] == "duration"
    assert "age" in info_body["features_used"]


def test_summary():
    body = summary(RequestStub())
    assert body["total_customers"] == 45211
    assert body["total_historical_responders"] == 5289
    assert body["historical_response_rate"] == 5289 / 45211
    assert body["calibration_method"] == "sigmoid"


def test_summary_service_does_not_load_raw_dataset():
    assert not hasattr(app.state.data_service, "dataset")
    assert not hasattr(app.state.data_service, "phase2_metadata")


def test_roc_curve_uses_aggregate_artifact():
    body = roc_curve(RequestStub())
    assert set(body) == {
        "model_name",
        "calibration_method",
        "evaluation_set",
        "roc_auc",
        "fpr",
        "tpr",
        "reference_fpr",
        "reference_tpr",
    }
    assert body["model_name"] == "Tuned Gradient Boosting"
    assert body["calibration_method"] == "sigmoid"
    assert body["roc_auc"] == pytest.approx(0.799841621755347, abs=1e-12)
    assert len(body["fpr"]) == len(body["tpr"])
    assert body["fpr"][0] == 0.0
    assert body["tpr"][0] == 0.0
    assert body["fpr"][-1] == 1.0
    assert body["tpr"][-1] == 1.0
    assert not hasattr(app.state.data_service, "calibrated_test_predictions")


def test_predict_exposes_separate_scores():
    fake_db = FakeSession()
    admin_user = SimpleNamespace(user_id=1, role="admin")
    body = predict(
        CustomerPredictionRequest(**SAMPLE_CUSTOMER),
        RequestStub(),
        fake_db,
        admin_user,
    )
    assert 0 <= body["calibrated_response_probability"] <= 1
    assert 0 <= body["raw_ranking_score"] <= 1
    assert body["probability_note"]


def test_prioritize_uses_raw_ranking_score_and_no_actual_outcome():
    customers = [dict(SAMPLE_CUSTOMER, customer_id="a"), dict(SAMPLE_CUSTOMER, customer_id="b", age=70, balance=5000)]
    payload = PrioritizationRequest(customers=customers)
    body = prioritize(payload, RequestStub(), FakeSession(), SimpleNamespace(user_id=1, role="admin"))
    assert body["customers"][0]["priority_rank"] == 1
    assert "actual_y" not in body["customers"][0]
    assert "ranking_method" in body


def test_capacity_analysis_and_validation():
    customers = [dict(SAMPLE_CUSTOMER, customer_id=f"c-{index}") for index in range(10)]
    payload = CapacityAnalysisRequest(customers=customers, capacity_percentage=50)
    body = capacity_analysis(payload, RequestStub(), FakeSession(), SimpleNamespace(user_id=1, role="admin"))
    assert body["customers_selected"] == 5
    assert body["capacity_percentage"] == 50
    assert len(body["ranked_customers"]) == 10
    assert body["customers"] == body["ranked_customers"][:5]
    assert "actual_y" not in body

    with pytest.raises(ValidationError):
        CapacityAnalysisRequest(customers=customers, capacity_percentage=0)


def test_openapi_documents_required_paths():
    paths = app.openapi()["paths"]
    assert "/api/health" in paths
    assert "/api/summary" in paths
    assert "/api/model-info" in paths
    assert "/api/predict" in paths
    assert "/api/prioritize" in paths
    assert "/api/capacity-analysis" in paths
    assert "/api/predict/explanation" in paths
    assert "/api/customers/{customer_id}/explanation" in paths

