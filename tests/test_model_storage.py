"""Tests for provider-neutral private model artifact storage."""

import hashlib
from pathlib import Path

import numpy as np
import pytest

from backend import ml_service
from backend.model_storage import ModelArtifactStore, ModelStorageConfig, ModelStorageError
from backend.schemas import CustomerPredictionRequest


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class FakeBody:
    def __init__(self, data: bytes):
        self.data = data
        self.position = 0

    def read(self, size: int) -> bytes:
        chunk = self.data[self.position : self.position + size]
        self.position += len(chunk)
        return chunk


class FakeS3Client:
    def __init__(self, objects: dict[tuple[str, str], bytes]):
        self.objects = objects
        self.calls = []

    def get_object(self, *, Bucket: str, Key: str):
        self.calls.append((Bucket, Key))
        return {"Body": FakeBody(self.objects[(Bucket, Key)])}


def s3_config(tmp_path: Path, model: bytes, metadata: bytes) -> ModelStorageConfig:
    return ModelStorageConfig(
        backend="s3",
        endpoint_url="https://storage.example.test",
        bucket="private-bankingai",
        region="auto",
        access_key_id="access-key-for-test",
        secret_access_key="secret-key-for-test",
        prefix="bankingai/models",
        version="v2026-11-29",
        model_sha256=sha256(model),
        metadata_sha256=sha256(metadata),
        runtime_dir=tmp_path / "runtime-artifacts",
    )


def test_local_loading_compatibility(tmp_path: Path):
    model = tmp_path / "models" / "calibrated_best_model.joblib"
    metadata = tmp_path / "models" / "calibrated_model_metadata.json"
    model.parent.mkdir()
    model.write_bytes(b"local-model")
    metadata.write_bytes(b"local-metadata")

    model_path, metadata_path = ModelArtifactStore(tmp_path).prepare()

    assert model_path == model
    assert metadata_path == metadata


def test_s3_download_uses_versioned_keys_and_verifies_hash(tmp_path: Path):
    model = b"model-bytes"
    metadata = b"metadata-bytes"
    config = s3_config(tmp_path, model, metadata)
    client = FakeS3Client(
        {
            ("private-bankingai", "bankingai/models/v2026-11-29/calibrated_best_model.joblib"): model,
            ("private-bankingai", "bankingai/models/v2026-11-29/calibrated_model_metadata.json"): metadata,
        }
    )

    paths = ModelArtifactStore(tmp_path, config, lambda _: client).prepare()

    assert paths[0].read_bytes() == model
    assert paths[1].read_bytes() == metadata
    assert client.calls == [
        ("private-bankingai", "bankingai/models/v2026-11-29/calibrated_best_model.joblib"),
        ("private-bankingai", "bankingai/models/v2026-11-29/calibrated_model_metadata.json"),
    ]
    assert not str(paths[0]).startswith(str(tmp_path / "frontend"))


def test_s3_rejects_incorrect_checksum(tmp_path: Path):
    model = b"model-bytes"
    metadata = b"metadata-bytes"
    config = s3_config(tmp_path, model, metadata)
    config = ModelStorageConfig(**{**config.__dict__, "model_sha256": sha256(b"wrong")})
    client = FakeS3Client(
        {
            ("private-bankingai", "bankingai/models/v2026-11-29/calibrated_best_model.joblib"): model,
            ("private-bankingai", "bankingai/models/v2026-11-29/calibrated_model_metadata.json"): metadata,
        }
    )

    with pytest.raises(ModelStorageError, match="checksum validation failed"):
        ModelArtifactStore(tmp_path, config, lambda _: client).prepare()

    assert not (config.runtime_dir / "calibrated_best_model.joblib").exists()


def test_s3_requires_configuration(tmp_path: Path):
    config = ModelStorageConfig(
        backend="s3",
        endpoint_url=None,
        bucket=None,
        region=None,
        access_key_id=None,
        secret_access_key=None,
        prefix="",
        version="latest",
        model_sha256=None,
        metadata_sha256=None,
        runtime_dir=tmp_path,
    )

    with pytest.raises(ModelStorageError, match="missing required configuration"):
        ModelArtifactStore(tmp_path, config).prepare()


def test_missing_local_artifact_is_rejected(tmp_path: Path):
    with pytest.raises(ModelStorageError, match="Calibrated model not found"):
        ModelArtifactStore(tmp_path).prepare()


def test_prediction_does_not_download_artifacts_again(tmp_path: Path, monkeypatch):
    model_path = tmp_path / "calibrated_best_model.joblib"
    metadata_path = tmp_path / "calibrated_model_metadata.json"
    model_path.write_bytes(b"model")
    metadata_path.write_text('{"selected_calibration_method": "sigmoid"}', encoding="utf-8")

    prepare_calls = 0

    def prepare_once(self):
        nonlocal prepare_calls
        prepare_calls += 1
        return model_path, metadata_path

    class FakeModel:
        base_model = object()

        def predict_raw_probability(self, frame):
            return [0.4]

        def predict_proba(self, frame):
            return np.array([[0.9, 0.1]])

    monkeypatch.setattr(ml_service.ModelArtifactStore, "prepare", prepare_once)
    monkeypatch.setattr(ml_service.joblib, "load", lambda _: FakeModel())
    service = ml_service.BankingModelService(tmp_path)

    customer = CustomerPredictionRequest(
        customer_id="download-once",
        age=35,
        job="management",
        marital="married",
        education="tertiary",
        default="no",
        balance=1500,
        housing="yes",
        loan="no",
        contact="cellular",
        day=15,
        month="may",
        campaign=1,
        pdays=-1,
        previous=0,
        poutcome="unknown",
    )
    service.predict(customer)
    service.predict(customer)

    assert prepare_calls == 1
