import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
import shap


ROOT = Path(__file__).parents[1]
ARTIFACT = ROOT / "models" / "shap_background.json"
MODEL = ROOT / "models" / "calibrated_best_model.joblib"


def test_shap_background_is_leakage_safe_and_model_compatible():
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    expected = [
        "age", "job", "marital", "education", "default", "balance", "housing",
        "loan", "contact", "day", "month", "campaign", "pdays", "previous",
        "poutcome",
    ]
    assert payload["feature_columns"] == expected
    assert set(payload["excluded_columns"]) == {"customer_id", "duration", "y"}
    assert len(payload["prototypes"]) == payload["prototype_count"] == 32
    assert all(not ({"customer_id", "duration", "y"} & set(row)) for row in payload["prototypes"])

    model = joblib.load(MODEL)
    raw_background = pd.DataFrame(payload["prototypes"], columns=expected)
    transformed_background = model.base_model.named_steps["preprocessor"].transform(raw_background)
    estimator = model.base_model.named_steps["model"]
    positive_index = int(np.where(estimator.classes_ == "yes")[0][0])

    def calibrated_probability(transformed):
        raw = estimator.predict_proba(np.asarray(transformed))[:, positive_index]
        calibrated = model.calibrator.predict_proba(raw.reshape(-1, 1))[:, 1]
        return np.clip(np.asarray(calibrated, dtype=float), 0, 1)

    probabilities = calibrated_probability(transformed_background)
    assert len(probabilities) == 32
    assert np.all((probabilities >= 0) & (probabilities <= 1))

    explainer = shap.Explainer(
        calibrated_probability,
        transformed_background,
        algorithm="permutation",
    )
    explanation = explainer(
        transformed_background[[0]],
        max_evals=2 * transformed_background.shape[1] + 1,
    )
    reconstructed = float(np.asarray(explanation.base_values).reshape(-1)[0]) + float(
        np.asarray(explanation.values, dtype=float).reshape(-1).sum()
    )
    assert reconstructed == pytest.approx(float(probabilities[0]), abs=1e-8)
