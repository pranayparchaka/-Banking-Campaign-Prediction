"""Read-only project statistics for summary and model-information endpoints."""

from __future__ import annotations

import json
from pathlib import Path


class ProjectDataService:
    # Verified project aggregates. These preserve the dashboard output without
    # requiring the raw training dataset at runtime.
    SUMMARY_TOTAL_CUSTOMERS = 45211
    SUMMARY_HISTORICAL_RESPONDERS = 5289

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.phase2 = json.loads((project_root / "reports" / "phase2_model_results.json").read_text(encoding="utf-8"))
        self.calibration = json.loads((project_root / "reports" / "phase3_5_calibration_results.json").read_text(encoding="utf-8"))
        self.roc_artifact = json.loads(
            (project_root / "reports" / "phase3_5_roc_curve.json").read_text(
                encoding="utf-8"
            )
        )

    def summary(self) -> dict:
        total_customers = self.SUMMARY_TOTAL_CUSTOMERS
        responders = self.SUMMARY_HISTORICAL_RESPONDERS
        return {
            "total_customers": total_customers,
            "total_historical_responders": responders,
            "historical_response_rate": responders / total_customers,
            "selected_model": self.phase2.get("best_model", "Tuned Gradient Boosting"),
            "roc_auc": self.phase2["test_results"]["Tuned Gradient Boosting"]["roc_auc"],
            "pr_auc": self.phase2["test_results"]["Tuned Gradient Boosting"]["pr_auc"],
            "calibration_method": self.calibration.get("selected_method", "sigmoid"),
        }

    def model_info(self, feature_columns: list[str]) -> dict:
        metrics = self.phase2["test_results"]["Tuned Gradient Boosting"]
        selected_model = self.phase2.get("best_model", "Tuned Gradient Boosting")
        tuned_model = self.phase2.get("tuned_model")
        top_feature_importance = []
        if selected_model == "Tuned Gradient Boosting" and tuned_model == "Gradient Boosting":
            candidates = self.phase2.get("top_feature_importance", [])
            if isinstance(candidates, list):
                for item in candidates[:5]:
                    if not isinstance(item, dict):
                        continue
                    feature = item.get("feature")
                    importance = item.get("importance")
                    if isinstance(feature, str) and feature and isinstance(importance, (int, float)) and importance >= 0:
                        top_feature_importance.append({"feature": feature, "importance": float(importance)})
        return {
            "model_name": "Tuned Gradient Boosting",
            "features_used": feature_columns,
            "excluded_feature": "duration",
            "evaluation_metrics": metrics,
            "calibration": {
                "method": self.calibration.get("selected_method", "sigmoid"),
                "brier_score_outer_test": self.calibration["outer_test_metrics"]["sigmoid"]["brier_score"],
                "calibrated_expected_responders_outer_test": self.calibration["sigmoid_expected_responders"],
                "calibration_fit": "5-fold development out-of-fold predictions",
            },
            "ranking_score_definition": "Raw positive-class probability from the underlying base Gradient Boosting pipeline.",
            "probability_definition": "Sigmoid-calibrated positive-class probability from calibrated_best_model.joblib.",
            "top_feature_importance": top_feature_importance,
        }

    def roc_curve(self) -> dict:
        required = {
            "model_name",
            "calibration_method",
            "evaluation_set",
            "roc_auc",
            "fpr",
            "tpr",
            "reference_fpr",
            "reference_tpr",
        }
        missing = required.difference(self.roc_artifact)
        if missing:
            raise ValueError(f"ROC artifact is missing required fields: {sorted(missing)}")

        fpr = self.roc_artifact["fpr"]
        tpr = self.roc_artifact["tpr"]
        if len(fpr) != len(tpr) or not fpr or fpr[0] != 0.0 or tpr[0] != 0.0:
            raise ValueError("ROC artifact contains invalid curve coordinates")

        roc_auc = float(self.roc_artifact["roc_auc"])
        expected_auc = float(self.phase2["test_results"]["Tuned Gradient Boosting"]["roc_auc"])
        if abs(roc_auc - expected_auc) > 1e-12:
            raise ValueError(f"Stored ROC-AUC {roc_auc} does not match saved ROC-AUC {expected_auc}")

        return {
            "model_name": self.roc_artifact["model_name"],
            "calibration_method": self.roc_artifact["calibration_method"],
            "evaluation_set": self.roc_artifact["evaluation_set"],
            "roc_auc": roc_auc,
            "fpr": fpr,
            "tpr": tpr,
            "reference_fpr": self.roc_artifact["reference_fpr"],
            "reference_tpr": self.roc_artifact["reference_tpr"],
        }

