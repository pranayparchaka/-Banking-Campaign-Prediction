"""Private, provider-neutral storage for ML model artifacts.

LOCAL mode preserves the repository-relative development layout. S3 mode uses
the boto3 S3 API, which is compatible with AWS S3, Cloudflare R2, MinIO, and
other S3-compatible providers.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


MODEL_FILENAME = "calibrated_best_model.joblib"
METADATA_FILENAME = "calibrated_model_metadata.json"


class ModelStorageError(RuntimeError):
    """Raised when model artifacts cannot be safely prepared for loading."""


@dataclass(frozen=True)
class ModelStorageConfig:
    backend: str
    endpoint_url: str | None
    bucket: str | None
    region: str | None
    access_key_id: str | None
    secret_access_key: str | None
    prefix: str
    version: str
    model_sha256: str | None
    metadata_sha256: str | None
    runtime_dir: Path

    @classmethod
    def from_environment(cls) -> "ModelStorageConfig":
        backend = os.getenv("MODEL_STORAGE_BACKEND", "local").strip().lower()
        if backend not in {"local", "s3"}:
            raise ModelStorageError("MODEL_STORAGE_BACKEND must be either 'local' or 's3'.")

        runtime_dir = Path(
            os.getenv(
                "MODEL_RUNTIME_DIR",
                str(Path(tempfile.gettempdir()) / "bankingai-models"),
            )
        )
        return cls(
            backend=backend,
            endpoint_url=os.getenv("MODEL_STORAGE_ENDPOINT_URL") or None,
            bucket=os.getenv("MODEL_STORAGE_BUCKET") or None,
            region=os.getenv("MODEL_STORAGE_REGION") or None,
            access_key_id=os.getenv("MODEL_STORAGE_ACCESS_KEY_ID") or None,
            secret_access_key=os.getenv("MODEL_STORAGE_SECRET_ACCESS_KEY") or None,
            prefix=os.getenv("MODEL_STORAGE_PREFIX", "").strip("/"),
            version=os.getenv("MODEL_VERSION", "latest").strip("/"),
            model_sha256=os.getenv("MODEL_SHA256") or None,
            metadata_sha256=os.getenv("MODEL_METADATA_SHA256") or None,
            runtime_dir=runtime_dir,
        )

    def validate_for_s3(self) -> None:
        missing = [
            name
            for name, value in (
                ("MODEL_STORAGE_BUCKET", self.bucket),
                ("MODEL_STORAGE_ACCESS_KEY_ID", self.access_key_id),
                ("MODEL_STORAGE_SECRET_ACCESS_KEY", self.secret_access_key),
                ("MODEL_SHA256", self.model_sha256),
                ("MODEL_METADATA_SHA256", self.metadata_sha256),
            )
            if not value
        ]
        if missing:
            raise ModelStorageError(
                "S3 model storage is missing required configuration: " + ", ".join(missing)
            )
        if not self.version:
            raise ModelStorageError("MODEL_VERSION must not be empty in S3 mode.")


class ModelArtifactStore:
    """Prepare verified model artifacts before the ML service deserializes them."""

    def __init__(
        self,
        project_root: Path,
        config: ModelStorageConfig | None = None,
        client_factory: Callable[[ModelStorageConfig], Any] | None = None,
    ):
        self.project_root = project_root
        self.config = config or ModelStorageConfig.from_environment()
        self._client_factory = client_factory

    def prepare(self) -> tuple[Path, Path]:
        if self.config.backend == "local":
            model_path = self.project_root / "models" / MODEL_FILENAME
            metadata_path = self.project_root / "models" / METADATA_FILENAME
            self._require_files(model_path, metadata_path)
            self._verify_optional_hash(model_path, self.config.model_sha256, "model")
            self._verify_optional_hash(metadata_path, self.config.metadata_sha256, "metadata")
            return model_path, metadata_path

        self.config.validate_for_s3()
        self.config.runtime_dir.mkdir(parents=True, exist_ok=True)
        model_path = self.config.runtime_dir / MODEL_FILENAME
        metadata_path = self.config.runtime_dir / METADATA_FILENAME
        client = self._client()
        self._download_verified(
            client,
            self._object_key(MODEL_FILENAME),
            model_path,
            self.config.model_sha256,
            "model",
        )
        self._download_verified(
            client,
            self._object_key(METADATA_FILENAME),
            metadata_path,
            self.config.metadata_sha256,
            "metadata",
        )
        return model_path, metadata_path

    def _client(self) -> Any:
        if self._client_factory is not None:
            return self._client_factory(self.config)
        try:
            import boto3
        except ImportError as exc:  # pragma: no cover - depends on deployment environment
            raise ModelStorageError(
                "S3 mode requires the boto3 dependency; install requirements.txt first."
            ) from exc

        return boto3.client(
            "s3",
            endpoint_url=self.config.endpoint_url,
            region_name=self.config.region,
            aws_access_key_id=self.config.access_key_id,
            aws_secret_access_key=self.config.secret_access_key,
        )

    def _object_key(self, filename: str) -> str:
        parts = [part for part in (self.config.prefix, self.config.version, filename) if part]
        return "/".join(parts)

    def _download_verified(
        self,
        client: Any,
        key: str,
        target: Path,
        expected_sha256: str | None,
        label: str,
    ) -> None:
        temporary_path: Path | None = None
        try:
            response = client.get_object(Bucket=self.config.bucket, Key=key)
            body = response["Body"]
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=target.parent, prefix=f".{target.name}.", delete=False
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                while True:
                    chunk = body.read(1024 * 1024)
                    if not chunk:
                        break
                    temporary_file.write(chunk)
            self._verify_hash(temporary_path, expected_sha256, label)
            os.replace(temporary_path, target)
            temporary_path = None
        except ModelStorageError:
            raise
        except Exception as exc:
            raise ModelStorageError(f"Unable to download {label} artifact from private storage.") from exc
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    @staticmethod
    def _require_files(model_path: Path, metadata_path: Path) -> None:
        if not model_path.is_file():
            raise ModelStorageError(f"Calibrated model not found: {model_path}")
        if not metadata_path.is_file():
            raise ModelStorageError(f"Calibrated model metadata not found: {metadata_path}")

    @classmethod
    def _verify_optional_hash(cls, path: Path, expected: str | None, label: str) -> None:
        if expected:
            cls._verify_hash(path, expected, label)

    @staticmethod
    def _verify_hash(path: Path, expected: str | None, label: str) -> None:
        if not expected:
            raise ModelStorageError(f"No SHA-256 checksum configured for {label} artifact.")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual.lower() != expected.strip().lower():
            raise ModelStorageError(f"SHA-256 checksum validation failed for {label} artifact.")
