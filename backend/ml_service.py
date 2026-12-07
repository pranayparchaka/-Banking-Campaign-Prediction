"""Model loading and inference logic for the banking campaign API."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from .model_storage import ModelArtifactStore


class BankingModelService:
    """Loads model artifacts once and serves inference without retraining."""

    FEATURE_COLUMNS = [
        "age", "job", "marital", "education", "default", "balance", "housing", "loan",
        "contact", "day", "month", "campaign", "pdays", "previous", "poutcome",
    ]

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.model_path, self.metadata_path = ModelArtifactStore(project_root).prepare()

        import json

        self.model = joblib.load(self.model_path)
        self.metadata = json.loads(self.metadata_path.read_text(encoding="utf-8"))
        if self.metadata.get("selected_calibration_method") != "sigmoid":
            raise ValueError("The API requires the selected sigmoid-calibrated Phase 3.5 artifact.")
        if not hasattr(self.model, "base_model") or not hasattr(self.model, "predict_proba"):
            raise TypeError("Calibrated model artifact does not expose the expected inference interface.")

    @property
    def model_name(self) -> str:
        return "Tuned Gradient Boosting"

    @property
    def calibration_method(self) -> str:
        return "sigmoid"

    def _frame(self, customer: Any) -> pd.DataFrame:
        values = customer.model_dump() if hasattr(customer, "model_dump") else dict(customer)
        values.pop("customer_id", None)
        missing = [column for column in self.FEATURE_COLUMNS if column not in values]
        if missing:
            raise ValueError(f"Missing pre-call features: {missing}")
        return pd.DataFrame([{column: values[column] for column in self.FEATURE_COLUMNS}], columns=self.FEATURE_COLUMNS)

    def _batch_frame(self, customers: list[Any]) -> pd.DataFrame:
        rows = []
        for customer in customers:
            values = customer.model_dump() if hasattr(customer, "model_dump") else dict(customer)
            values.pop("customer_id", None)
            missing = [column for column in self.FEATURE_COLUMNS if column not in values]
            if missing:
                raise ValueError(f"Missing pre-call features: {missing}")
            rows.append({column: values[column] for column in self.FEATURE_COLUMNS})
        return pd.DataFrame(rows, columns=self.FEATURE_COLUMNS)

    def _probabilities(self, frame: pd.DataFrame) -> tuple[float, float]:
        # Explicitly use the underlying base Gradient Boosting pipeline for the
        # raw ranking score. Never substitute this value for calibrated output.
        raw_probability = float(self.model.predict_raw_probability(frame)[0])
        # The calibrated artifact is sigmoid-selected. This is the only value
        # used for response probability and expected responder estimates.
        calibrated_probability = float(self.model.predict_proba(frame)[0, 1])
        return raw_probability, calibrated_probability

    def _batch_probabilities(self, frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        raw_probability = np.asarray(self.model.predict_raw_probability(frame), dtype=float)
        calibrated_probability = np.asarray(self.model.predict_proba(frame)[:, 1], dtype=float)
        return raw_probability, calibrated_probability

    @staticmethod
    def priority_category(probability: float) -> str:
        if probability >= 0.75:
            return "Very High"
        if probability >= 0.50:
            return "High"
        if probability >= 0.25:
            return "Medium"
        return "Low"

    def predict(self, customer: Any) -> dict[str, Any]:
        frame = self._frame(customer)
        raw_probability, calibrated_probability = self._probabilities(frame)
        return {
            "customer_id": customer.customer_id,
            "predicted_response_class": "yes" if calibrated_probability >= 0.5 else "no",
            "calibrated_response_probability": calibrated_probability,
            "raw_ranking_score": raw_probability,
            "priority_category": self.priority_category(calibrated_probability),
            "probability_note": "Calibrated estimate, not a guarantee of subscription.",
        }

    def prioritize(self, customers: list[Any]) -> list[dict[str, Any]]:
        if not customers:
            return []
        frame = self._batch_frame(customers)
        raw_probabilities, calibrated_probabilities = self._batch_probabilities(frame)
        rows = [
            {
                "customer_id": customer.customer_id,
                "predicted_response_class": "yes" if calibrated >= 0.5 else "no",
                "calibrated_response_probability": float(calibrated),
                "raw_ranking_score": float(raw),
                "priority_category": self.priority_category(float(calibrated)),
                "probability_note": "Calibrated estimate, not a guarantee of subscription.",
            }
            for customer, raw, calibrated in zip(customers, raw_probabilities, calibrated_probabilities)
        ]
        # Calibrated probability is the customer-response ranking signal. Raw
        # score remains available for transparency, but never determines order.
        # Raw score and customer ID provide deterministic tie-breakers.
        rows.sort(
            key=lambda row: (
                -row["calibrated_response_probability"],
                -row["raw_ranking_score"],
                str(row["customer_id"]),
            )
        )
        for rank, row in enumerate(rows, start=1):
            row["priority_rank"] = rank
        return rows

    def capacity_analysis(self, customers: list[Any], capacity_percentage: float) -> dict[str, Any]:
        ranked = self.prioritize(customers)
        available = len(ranked)
        # Floor ensures the selected count never exceeds requested capacity;
        # 100% explicitly selects all available customers.
        selected_count = available if capacity_percentage == 100 else max(1, int(np.floor(available * capacity_percentage / 100)))
        selected = ranked[:selected_count]
        average_probability = float(np.mean([row["calibrated_response_probability"] for row in selected]))
        expected_responders = float(sum(row["calibrated_response_probability"] for row in selected))
        return {
            "capacity_percentage": capacity_percentage,
            "rounding_method": "floor(N × capacity_percentage / 100), with 100% equal to N",
            "customers_available": available,
            "customers_selected": selected_count,
            "average_calibrated_response_probability": average_probability,
            "expected_responders_estimate": expected_responders,
            "customers": selected,
            "ranked_customers": ranked,
            "probability_note": "Expected responders are the sum of calibrated probabilities, not guaranteed subscriptions. Actual outcomes are unknown for future customers.",
        }

