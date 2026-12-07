"""Generate a compact, leakage-safe SHAP background artifact.

The artifact contains deterministic aggregate prototypes from the training
partition only. It contains no customer identifiers, duration, or target y.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.model_selection import train_test_split

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.preprocessing import prepare_features_target


DATA_PATH = PROJECT_ROOT / "bank-full.csv"
MODEL_PATH = PROJECT_ROOT / "models" / "calibrated_best_model.joblib"
OUTPUT_PATH = PROJECT_ROOT / "models" / "shap_background.json"
RANDOM_STATE = 42
PROTOTYPE_COUNT = 32
FEATURE_COLUMNS = [
    "age", "job", "marital", "education", "default", "balance", "housing",
    "loan", "contact", "day", "month", "campaign", "pdays", "previous",
    "poutcome",
]
NUMERIC_COLUMNS = {"age", "balance", "day", "campaign", "pdays", "previous"}


def main() -> None:
    frame = pd.read_csv(DATA_PATH, sep=";", quotechar='"')
    features, target = prepare_features_target(frame)
    features = features.loc[:, FEATURE_COLUMNS]
    x_dev, _, y_dev, _ = train_test_split(
        features,
        target,
        test_size=0.20,
        random_state=RANDOM_STATE,
        stratify=target,
    )
    x_fit, _, _, _ = train_test_split(
        x_dev,
        y_dev,
        test_size=0.20,
        random_state=RANDOM_STATE,
        stratify=y_dev,
    )

    calibrated = joblib.load(MODEL_PATH)
    preprocessor = calibrated.base_model.named_steps["preprocessor"]
    transformed = preprocessor.transform(x_fit)
    clustering = KMeans(
        n_clusters=PROTOTYPE_COUNT,
        random_state=RANDOM_STATE,
        n_init=10,
    )
    labels = clustering.fit_predict(transformed)

    prototypes: list[dict[str, object]] = []
    for cluster_id in range(PROTOTYPE_COUNT):
        group = x_fit.iloc[labels == cluster_id]
        if group.empty:
            raise RuntimeError(f"Empty SHAP background cluster: {cluster_id}")
        prototype: dict[str, object] = {}
        for column in FEATURE_COLUMNS:
            if column in NUMERIC_COLUMNS:
                prototype[column] = float(group[column].median())
            else:
                counts = group[column].astype("string").value_counts()
                top_count = counts.max()
                prototype[column] = sorted(
                    str(value) for value in counts[counts == top_count].index
                )[0]
        prototypes.append(prototype)

    background = pd.DataFrame(prototypes, columns=FEATURE_COLUMNS)
    probabilities = calibrated.predict_proba(background)[:, 1]
    if len(probabilities) != PROTOTYPE_COUNT:
        raise RuntimeError("Calibrated model rejected the generated background artifact.")

    payload = {
        "artifact_version": "1",
        "method": "KMeans on fitted training-partition preprocessing space; median numeric and deterministic mode categorical prototypes",
        "random_state": RANDOM_STATE,
        "training_partition_rows": int(len(x_fit)),
        "prototype_count": PROTOTYPE_COUNT,
        "feature_columns": FEATURE_COLUMNS,
        "excluded_columns": ["customer_id", "duration", "y"],
        "prototypes": prototypes,
    }
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {PROTOTYPE_COUNT} prototypes from {len(x_fit)} training rows.")
    print(f"Artifact bytes: {OUTPUT_PATH.stat().st_size}")
    print(f"Probability range: {float(probabilities.min()):.6f}..{float(probabilities.max()):.6f}")


if __name__ == "__main__":
    main()
