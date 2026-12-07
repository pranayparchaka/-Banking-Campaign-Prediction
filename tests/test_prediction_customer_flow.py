from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from backend.routes import predict
from backend.schemas import CustomerPredictionRequest


BASE = {
    "customer_id": "customer-a",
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
    def __init__(self, value):
        self.value = value

    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return self.value


class Database:
    def __init__(self, customer):
        self.customer = customer
        self.added = []

    def query(self, model):
        name = getattr(model, "__name__", "")
        if name == "Customer":
            return Query(self.customer)
        if name == "Campaign":
            return Query(SimpleNamespace(campaign_id=10, created_by=7))
        if name == "CampaignCustomer":
            return Query(SimpleNamespace(assigned_to_user_id=7))
        raise AssertionError(f"Unexpected query for {name}")

    def add(self, value):
        self.added.append(value)

    def commit(self):
        return None

    def rollback(self):
        return None


class ModelService:
    model_name = "Tuned Gradient Boosting"
    calibration_method = "sigmoid"

    def __init__(self):
        self.received = []

    def predict(self, customer):
        self.received.append(customer)
        return {
            "customer_id": customer.customer_id,
            "predicted_response_class": "yes",
            "calibrated_response_probability": 0.61,
            "raw_ranking_score": 0.57,
            "priority_category": "High",
            "probability_note": "Calibrated estimate, not a guarantee of subscription.",
        }


def request_for(model_service):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(model_service=model_service, data_service=None)))


def test_manager_prediction_uses_submitted_edited_features_after_authorization():
    stored = SimpleNamespace(customer_pk=4, customer_id="customer-a", age=22)
    service = ModelService()
    payload = CustomerPredictionRequest(**{**BASE, "age": 67, "balance": 9200})

    result = predict(
        payload,
        request_for(service),
        Database(stored),
        SimpleNamespace(user_id=7, role="campaign_manager"),
    )

    assert result["customer_id"] == "customer-a"
    assert service.received[0].age == 67
    assert service.received[0].balance == 9200
    assert service.received[0].customer_id == stored.customer_id


def test_different_customer_payloads_are_scored_independently():
    stored_a = SimpleNamespace(customer_pk=4, customer_id="customer-a", age=35)
    stored_b = SimpleNamespace(customer_pk=5, customer_id="customer-b", age=58)
    service = ModelService()
    manager = SimpleNamespace(user_id=7, role="campaign_manager")

    predict(
        CustomerPredictionRequest(**BASE),
        request_for(service),
        Database(stored_a),
        manager,
    )
    predict(
        CustomerPredictionRequest(**{**BASE, "customer_id": "customer-b", "age": 58}),
        request_for(service),
        Database(stored_b),
        manager,
    )

    assert [item.customer_id for item in service.received] == ["customer-a", "customer-b"]
    assert [item.age for item in service.received] == [35, 58]


def test_manager_missing_customer_returns_not_found_without_fallback_scoring():
    service = ModelService()
    with pytest.raises(HTTPException) as error:
        predict(
            CustomerPredictionRequest(**BASE),
            request_for(service),
            Database(None),
            SimpleNamespace(user_id=7, role="campaign_manager"),
        )

    assert getattr(error.value, "status_code", None) == 404
    assert service.received == []


def test_prediction_schema_rejects_duration_and_actual_outcome():
    with pytest.raises(ValidationError):
        CustomerPredictionRequest(**{**BASE, "duration": 180})
    with pytest.raises(ValidationError):
        CustomerPredictionRequest(**{**BASE, "y": "yes"})


def test_prediction_input_preserves_customer_identity_but_not_as_model_feature():
    payload = CustomerPredictionRequest(**BASE)
    assert payload.customer_id == "customer-a"
    assert "customer_id" not in payload.model_dump(exclude={"customer_id"})
    assert "duration" not in payload.model_dump()
    assert "y" not in payload.model_dump()
