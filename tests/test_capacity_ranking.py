from types import SimpleNamespace

import pytest
import numpy as np

from backend.ml_service import BankingModelService
from backend.schemas import CapacityAnalysisRequest, MAX_BATCH_CUSTOMERS, PrioritizationRequest


BASE_CUSTOMER = {
    "customer_id": "customer-0",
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


def service_with_predictions(predictions):
    service = object.__new__(BankingModelService)
    service._batch_frame = lambda customers: customers
    service._batch_probabilities = lambda customers: (
        np.asarray([predictions[customer.customer_id]["raw_ranking_score"] for customer in customers]),
        np.asarray([predictions[customer.customer_id]["calibrated_response_probability"] for customer in customers]),
    )
    return service


def prediction(probability, raw):
    return {
        "calibrated_response_probability": probability,
        "raw_ranking_score": raw,
        "priority_category": BankingModelService.priority_category(probability),
    }


def test_prioritize_orders_by_calibrated_probability_with_deterministic_ties():
    customers = [SimpleNamespace(customer_id=customer_id) for customer_id in ["z", "a", "m"]]
    service = service_with_predictions({
        "z": prediction(0.40, 0.90),
        "a": prediction(0.80, 0.10),
        "m": prediction(0.80, 0.10),
    })

    ranked = service.prioritize(customers)

    assert [row["customer_id"] for row in ranked] == ["a", "m", "z"]
    assert [row["priority_rank"] for row in ranked] == [1, 2, 3]
    assert [row["calibrated_response_probability"] for row in ranked] == [0.80, 0.80, 0.40]


def test_capacity_analysis_selects_top_k_from_full_probability_ranking():
    customers = [SimpleNamespace(customer_id=customer_id) for customer_id in ["a", "b", "c", "d"]]
    service = service_with_predictions({
        "a": prediction(0.20, 0.99),
        "b": prediction(0.90, 0.10),
        "c": prediction(0.70, 0.20),
        "d": prediction(0.40, 0.30),
    })

    result = service.capacity_analysis(customers, 50)

    assert result["customers_available"] == 4
    assert result["customers_selected"] == 2
    assert [row["customer_id"] for row in result["customers"]] == ["b", "c"]
    assert [row["customer_id"] for row in result["ranked_customers"]] == ["b", "c", "d", "a"]
    assert result["expected_responders_estimate"] == pytest.approx(1.60)


def test_capacity_at_full_contact_limit_returns_every_ranked_customer():
    customers = [SimpleNamespace(customer_id=customer_id) for customer_id in ["a", "b"]]
    service = service_with_predictions({
        "a": prediction(0.60, 0.20),
        "b": prediction(0.30, 0.90),
    })

    result = service.capacity_analysis(customers, 100)

    assert result["customers_selected"] == 2
    assert result["customers"] == result["ranked_customers"]


def test_batch_schemas_accept_the_full_official_dataset_size():
    customers = [{**BASE_CUSTOMER, "customer_id": f"customer-{index}"} for index in range(MAX_BATCH_CUSTOMERS)]
    assert len(PrioritizationRequest(customers=customers).customers) == MAX_BATCH_CUSTOMERS
    assert len(CapacityAnalysisRequest(customers=customers, capacity_percentage=100).customers) == MAX_BATCH_CUSTOMERS
