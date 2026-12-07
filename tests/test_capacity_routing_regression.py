from types import SimpleNamespace

from backend.main import app
from backend.routes import capacity_analysis_in_memory
from backend.schemas import CapacityAnalysisRequest


CUSTOMER = {
    "customer_id": "csv-000001",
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
    "campaign_id": 10,
}


class Query:
    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return SimpleNamespace(campaign_id=10, created_by=1)


class Database:
    def query(self, model):
        return Query()


class ModelService:
    def __init__(self):
        self.received = None

    def capacity_analysis(self, customers, capacity_percentage):
        self.received = (customers, capacity_percentage)
        return {
            "capacity_percentage": capacity_percentage,
            "rounding_method": "floor, with at least one customer",
            "customers_available": len(customers),
            "customers_selected": max(1, int(len(customers) * capacity_percentage / 100)),
            "average_calibrated_response_probability": 0.5,
            "expected_responders_estimate": 1.0,
            "customers": [],
            "probability_note": "Calibrated probabilities are estimates.",
            "ranked_customers": [],
        }


def request_for(model_service):
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(model_service=model_service, data_service=None)
        )
    )


def test_persisted_capacity_route_remains_registered():
    operation = app.openapi()["paths"]["/api/capacity-analysis"]["post"]
    assert operation["requestBody"]
    assert operation["responses"]["200"]["content"]
    assert operation["security"]


def test_in_memory_capacity_route_is_registered_with_authentication_contract():
    operation = app.openapi()["paths"]["/api/capacity-analysis/in-memory"]["post"]
    assert operation["requestBody"]
    assert operation["responses"]["200"]["content"]
    assert operation["security"]


def test_authenticated_in_memory_capacity_accepts_full_uci_batch_without_customer_lookup():
    customers = [dict(CUSTOMER, customer_id=f"csv-{index:06d}") for index in range(45211)]
    payload = CapacityAnalysisRequest(customers=customers, capacity_percentage=20)
    service = ModelService()

    result = capacity_analysis_in_memory(
        payload,
        request_for(service),
        Database(),
        SimpleNamespace(user_id=1, role="admin"),
    )

    assert result["customers_available"] == 45211
    assert service.received[1] == 20
    assert len(service.received[0]) == 45211
