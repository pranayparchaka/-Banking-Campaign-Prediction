from pathlib import Path

from backend.explanation_service import ExplanationService
from backend.ml_service import BankingModelService
from backend.schemas import CustomerPredictionRequest


ROOT = Path(__file__).parents[1]
BASE = {
    "customer_id": "explain-a",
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


def test_explanation_uses_calibrated_probability_and_original_features():
    model = BankingModelService(ROOT)
    service = ExplanationService(ROOT, model)
    result = service.explain(CustomerPredictionRequest(**BASE))

    assert result["status"] == "available"
    assert result["customer_id"] == "explain-a"
    assert len(result["contributions"]) == 15
    assert result["reconstruction_error"] <= 1e-5
    assert {item["feature"] for item in result["contributions"]} == set(model.FEATURE_COLUMNS)
    assert all("customer_id" not in item["feature"] for item in result["contributions"])
    assert all(item["direction"] in {"positive", "negative"} for item in result["contributions"])


def test_explanations_are_independent_for_different_feature_payloads():
    model = BankingModelService(ROOT)
    service = ExplanationService(ROOT, model)
    first = service.explain(CustomerPredictionRequest(**BASE))
    second = service.explain(
        CustomerPredictionRequest(
            **{**BASE, "customer_id": "explain-b", "age": 65, "balance": 9000, "housing": "no"}
        )
    )

    assert first["customer_id"] != second["customer_id"]
    assert first["contributions"] != second["contributions"]
    assert 0 <= first["calibrated_probability"] <= 1
    assert 0 <= second["calibrated_probability"] <= 1
