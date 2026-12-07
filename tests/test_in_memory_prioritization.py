from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.routes import prioritize_in_memory
from backend.schemas import PrioritizationRequest


CUSTOMER = {
    "customer_id": "CSV-ONLY-001",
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


class CampaignOnlyDatabase:
    def __init__(self, campaigns):
        self.campaigns = campaigns
        self.queried_models = []
        self.writes = 0

    def query(self, model):
        self.queried_models.append(model.__name__)
        if model.__name__ != "Campaign":
            raise AssertionError("in-memory prioritization must not query customer records")
        return Query(self.campaigns)


class ModelService:
    def prioritize(self, customers):
        return [{"customer_id": customers[0].customer_id, "priority_rank": 1,
                 "raw_ranking_score": 0.8, "calibrated_response_probability": 0.7,
                 "priority_category": "High"}]


def request_for(model_service):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(model_service=model_service, data_service=None)))


def test_admin_can_prioritize_unknown_csv_customer_without_customer_lookup():
    db = CampaignOnlyDatabase(SimpleNamespace(campaign_id=10, created_by=99))
    result = prioritize_in_memory(
        PrioritizationRequest(customers=[CUSTOMER]),
        request_for(ModelService()),
        db,
        SimpleNamespace(user_id=1, role="admin"),
    )
    assert result["customers"][0]["customer_id"] == "CSV-ONLY-001"
    assert db.queried_models == ["Campaign"]


def test_manager_can_prioritize_unknown_csv_customer_in_owned_campaign():
    db = CampaignOnlyDatabase(SimpleNamespace(campaign_id=10, created_by=7))
    result = prioritize_in_memory(
        PrioritizationRequest(customers=[CUSTOMER]),
        request_for(ModelService()),
        db,
        SimpleNamespace(user_id=7, role="campaign_manager"),
    )
    assert result["customers"]
    assert db.queried_models == ["Campaign"]


def test_manager_cannot_prioritize_another_managers_campaign():
    db = CampaignOnlyDatabase(SimpleNamespace(campaign_id=10, created_by=8))
    with pytest.raises(HTTPException) as error:
        prioritize_in_memory(
            PrioritizationRequest(customers=[CUSTOMER]),
            request_for(ModelService()),
            db,
            SimpleNamespace(user_id=7, role="campaign_manager"),
        )
    assert error.value.status_code == 403


def test_staff_is_rejected():
    db = CampaignOnlyDatabase(SimpleNamespace(campaign_id=10, created_by=7))
    with pytest.raises(HTTPException) as error:
        prioritize_in_memory(
            PrioritizationRequest(customers=[CUSTOMER]),
            request_for(ModelService()),
            db,
            SimpleNamespace(user_id=12, role="staff"),
        )
    assert error.value.status_code == 403


def test_missing_campaign_id_is_rejected():
    db = CampaignOnlyDatabase(SimpleNamespace(campaign_id=10, created_by=7))
    missing_campaign = dict(CUSTOMER, campaign_id=None)
    with pytest.raises(HTTPException) as error:
        prioritize_in_memory(
            PrioritizationRequest(customers=[missing_campaign]),
            request_for(ModelService()),
            db,
            SimpleNamespace(user_id=7, role="campaign_manager"),
        )
    assert error.value.status_code == 422
