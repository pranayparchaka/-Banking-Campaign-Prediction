"""Isolated tests for manager-scoped batch authorization."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.models import Campaign, CampaignCustomer, Customer
from backend.routes import capacity_analysis, prioritize
from backend.schemas import CapacityAnalysisRequest, PrioritizationRequest


CUSTOMER = {
    "customer_id": "CUST-TEST",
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
    def __init__(self, values):
        self.values = iter(values)

    def query(self, model):
        return Query(next(self.values))


class ModelService:
    def __init__(self):
        self.calls = 0

    def prioritize(self, customers):
        self.calls += 1
        return []

    def capacity_analysis(self, customers, capacity_percentage):
        self.calls += 1
        return {"customers": []}


def request_for(model_service):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(model_service=model_service, data_service=None)))


def test_manager_authorized_batch_is_validated_before_inference():
    manager = SimpleNamespace(user_id=7, role="campaign_manager")
    db = Database([
        SimpleNamespace(campaign_id=10, created_by=7),
        SimpleNamespace(customer_pk=20, customer_id="CUST-TEST"),
        SimpleNamespace(campaign_id=10, customer_pk=20),
    ])
    model_service = ModelService()

    result = prioritize(
        PrioritizationRequest(customers=[CUSTOMER]),
        request_for(model_service),
        db,
        manager,
    )

    assert result["customers"] == []
    assert model_service.calls == 1


def test_manager_cross_campaign_batch_is_rejected_before_inference():
    manager = SimpleNamespace(user_id=7, role="campaign_manager")
    db = Database([
        SimpleNamespace(campaign_id=10, created_by=7),
        SimpleNamespace(customer_pk=20, customer_id="CUST-TEST"),
        SimpleNamespace(campaign_id=10, customer_pk=20),
        SimpleNamespace(campaign_id=99, created_by=8),
    ])
    model_service = ModelService()
    second = dict(CUSTOMER, customer_id="CUST-OTHER", campaign_id=99)

    with pytest.raises(HTTPException) as error:
        prioritize(
            PrioritizationRequest(customers=[CUSTOMER, second]),
            request_for(model_service),
            db,
            manager,
        )

    assert error.value.status_code == 403
    assert model_service.calls == 0


def test_manager_membership_is_required_for_capacity_analysis():
    manager = SimpleNamespace(user_id=7, role="campaign_manager")
    db = Database([
        SimpleNamespace(campaign_id=10, created_by=7),
        SimpleNamespace(customer_pk=20, customer_id="CUST-TEST"),
        None,
    ])
    model_service = ModelService()

    with pytest.raises(HTTPException) as error:
        capacity_analysis(
            CapacityAnalysisRequest(customers=[CUSTOMER], capacity_percentage=50),
            request_for(model_service),
            db,
            manager,
        )

    assert error.value.status_code == 409
    assert model_service.calls == 0


def test_staff_batch_operations_are_rejected():
    staff = SimpleNamespace(user_id=12, role="staff")
    model_service = ModelService()
    db = Database([])

    with pytest.raises(HTTPException) as error:
        prioritize(
            PrioritizationRequest(customers=[CUSTOMER]),
            request_for(model_service),
            db,
            staff,
        )

    assert error.value.status_code == 403
    assert model_service.calls == 0
