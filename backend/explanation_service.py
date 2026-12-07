"""Customer-specific SHAP explanations for calibrated response probabilities."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


class ExplanationService:
    """Explain the calibrated positive-class probability with grouped SHAP values."""

    FEATURE_COLUMNS = [
        "age", "job", "marital", "education", "default", "balance", "housing",
        "loan", "contact", "day", "month", "campaign", "pdays", "previous",
        "poutcome",
    ]
    TOLERANCE = 1e-5

    def __init__(self, project_root: Path, model_service: Any):
        self.model_service = model_service
        self.status = "available"
        self.unavailable_reason: str | None = None
        try:
            import shap

            artifact_path = project_root / "models" / "shap_background.json"
            artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
            self._validate_artifact(artifact)
            self.artifact = artifact
            self.background = pd.DataFrame(
                artifact["prototypes"], columns=self.FEATURE_COLUMNS
            )
            calibrated = model_service.model
            self.preprocessor = calibrated.base_model.named_steps["preprocessor"]
            self.estimator = calibrated.base_model.named_steps["model"]
            self.calibrator = calibrated.calibrator
            self.positive_index = int(np.where(self.estimator.classes_ == "yes")[0][0])
            self.transformed_background = self.preprocessor.transform(self.background)
            self.transformed_names = list(self.preprocessor.get_feature_names_out())
            self.feature_groups = self._build_feature_groups(self.transformed_names)
            self.explainer = shap.Explainer(
                self._calibrated_from_transformed,
                self.transformed_background,
                algorithm="permutation",
            )
        except Exception as exc:  # explanation failure must not break prediction
            self.status = "unavailable"
            self.unavailable_reason = (
                "Individual SHAP explanations are unavailable for the loaded model."
            )
            self._initialization_error = type(exc).__name__

    @classmethod
    def _validate_artifact(cls, artifact: dict[str, Any]) -> None:
        if artifact.get("feature_columns") != cls.FEATURE_COLUMNS:
            raise ValueError("SHAP background feature schema does not match the model.")
        if set(artifact.get("excluded_columns", [])) != {"customer_id", "duration", "y"}:
            raise ValueError("SHAP background leakage metadata is invalid.")
        prototypes = artifact.get("prototypes")
        if not isinstance(prototypes, list) or not prototypes:
            raise ValueError("SHAP background contains no prototypes.")
        if any(set(row) & {"customer_id", "duration", "y"} for row in prototypes):
            raise ValueError("SHAP background contains forbidden fields.")

    @classmethod
    def _build_feature_groups(cls, transformed_names: list[str]) -> dict[str, list[int]]:
        groups = {feature: [] for feature in cls.FEATURE_COLUMNS}
        for index, name in enumerate(transformed_names):
            matches = [
                feature for feature in cls.FEATURE_COLUMNS
                if name == feature or name.startswith(f"{feature}_")
            ]
            if len(matches) != 1:
                raise ValueError(f"Unable to map transformed feature '{name}'.")
            groups[matches[0]].append(index)
        if any(not indexes for indexes in groups.values()):
            raise ValueError("One or more original features have no transformed columns.")
        return groups

    def _calibrated_from_transformed(self, values: Any) -> np.ndarray:
        transformed = np.asarray(values)
        raw = self.estimator.predict_proba(transformed)[:, self.positive_index]
        calibrated = self.calibrator.predict_proba(raw.reshape(-1, 1))[:, 1]
        return np.clip(np.asarray(calibrated, dtype=float), 0.0, 1.0)

    def _unavailable(self, customer_id: str, message: str | None = None) -> dict[str, Any]:
        return {
            "status": "unavailable",
            "message": message or self.unavailable_reason or "Explanation unavailable.",
            "customer_id": customer_id,
            "calibrated_probability": None,
            "baseline_probability": None,
            "reconstruction_error": None,
            "contributions": [],
            "positive_contributions": [],
            "negative_contributions": [],
        }

    def explain(self, customer: Any) -> dict[str, Any]:
        customer_values = customer.model_dump() if hasattr(customer, "model_dump") else dict(customer)
        customer_id = str(customer_values.get("customer_id", ""))
        if self.status != "available":
            return self._unavailable(customer_id)
        try:
            raw_frame = pd.DataFrame(
                [{feature: customer_values[feature] for feature in self.FEATURE_COLUMNS}],
                columns=self.FEATURE_COLUMNS,
            )
            transformed = self.preprocessor.transform(raw_frame)
            probability = float(self._calibrated_from_transformed(transformed)[0])
            explanation = self.explainer(
                transformed,
                max_evals=2 * transformed.shape[1] + 1,
            )
            values = np.asarray(explanation.values, dtype=float).reshape(-1)
            baseline = float(np.asarray(explanation.base_values).reshape(-1)[0])
            contributions = []
            for feature, indexes in self.feature_groups.items():
                contribution = float(values[indexes].sum())
                contributions.append({
                    "feature": feature,
                    "value": customer_values[feature],
                    "contribution": contribution,
                    "contribution_percentage_points": contribution * 100.0,
                    "direction": "positive" if contribution >= 0 else "negative",
                })
            reconstruction_error = abs(baseline + sum(item["contribution"] for item in contributions) - probability)
            if reconstruction_error > self.TOLERANCE:
                return self._unavailable(
                    customer_id,
                    "The SHAP explanation failed calibrated-probability reconstruction.",
                )
            positive = sorted(
                (item for item in contributions if item["contribution"] > 0),
                key=lambda item: item["contribution"],
                reverse=True,
            )[:5]
            negative = sorted(
                (item for item in contributions if item["contribution"] < 0),
                key=lambda item: item["contribution"],
            )[:5]
            return {
                "status": "available",
                "message": "SHAP contributions describe model behavior relative to the background baseline; they are not causal effects.",
                "customer_id": customer_id,
                "calibrated_probability": probability,
                "baseline_probability": baseline,
                "reconstruction_error": reconstruction_error,
                "contributions": contributions,
                "positive_contributions": positive,
                "negative_contributions": negative,
            }
        except Exception:
            return self._unavailable(customer_id)
