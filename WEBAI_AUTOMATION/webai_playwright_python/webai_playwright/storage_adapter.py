"""
Stateless Artifact Storage Adapter for WebAI.

Supports seamless switching between local filesystem storage (``backend="local"``)
and Google Cloud Storage (``backend="gcs"``) for synthesized skills, recorded
steps, and extracted data artifacts.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any, List, Optional, Tuple

try:
    import httpx
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore[assignment]


def _default_gcs_client() -> Any:
    """Create a default Google Cloud Storage Client using ADC or configured credentials."""
    from google.cloud import storage

    return storage.Client()


class StorageAdapter:
    """
    Unified storage abstraction supporting local disk and Google Cloud Storage (GCS).
    """

    def __init__(
        self,
        backend: str = "local",
        bucket_name: str = "webai-enterprise-artifacts-demo",
        local_base_dir: Optional[Path] = None,
        gcs_client: Optional[Any] = None,
    ) -> None:
        """
        Initialize the storage adapter.

        Args:
            backend: Target storage backend (``"local"`` or ``"gcs"``).
            bucket_name: GCS bucket name when ``backend == "gcs"``.
            local_base_dir: Root directory used when ``backend == "local"``.
            gcs_client: Optional pre-configured GCS client (useful for testing/DI).
        """
        self.backend = (backend or "local").strip().lower()
        self.bucket_name = (bucket_name or "webai-enterprise-artifacts-demo").strip()
        self.local_base_dir = Path(local_base_dir) if local_base_dir else Path.cwd()
        self._gcs_client = gcs_client

    @staticmethod
    def _normalize_rel(relative_path: str) -> str:
        """Normalize relative paths to forward-slash form and reject parent traversal."""
        cleaned = str(relative_path or "").replace("\\", "/").lstrip("/")
        parts = [p for p in cleaned.split("/") if p and p != "."]
        if any(p == ".." for p in parts):
            raise ValueError(f"Invalid relative storage path: {relative_path}")
        if not parts:
            raise ValueError("Storage path cannot be empty")
        return "/".join(parts)

    def _local_path(self, relative_path: str) -> Path:
        rel = self._normalize_rel(relative_path)
        return self.local_base_dir / Path(rel)

    def _get_bucket(self) -> Any:
        if self._gcs_client is None:
            self._gcs_client = _default_gcs_client()
        return self._gcs_client.bucket(self.bucket_name)

    def save_json(self, relative_path: str, data: Any) -> str:
        """
        Persist JSON-serializable data to the configured backend.

        Args:
            relative_path: Relative object key / file path (e.g. ``"skills/login.json"``).
            data: JSON-serializable Python object.

        Returns:
            Local file path string or ``gs://<bucket>/<path>`` URI.
        """
        rel = self._normalize_rel(relative_path)
        payload = json.dumps(data, indent=2, ensure_ascii=False)

        if self.backend == "gcs":
            blob = self._get_bucket().blob(rel)
            blob.upload_from_string(payload, content_type="application/json")
            return f"gs://{self.bucket_name}/{rel}"

        target = self._local_path(rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(payload, encoding="utf-8")
        return str(target)

    def load_json(self, relative_path: str) -> Any:
        """
        Load and parse JSON data from the configured backend.

        Args:
            relative_path: Relative object key / file path.

        Returns:
            Parsed JSON value.
        """
        rel = self._normalize_rel(relative_path)
        if self.backend == "gcs":
            blob = self._get_bucket().blob(rel)
            if hasattr(blob, "download_as_text"):
                raw_text = blob.download_as_text(encoding="utf-8")
            else:
                raw_text = blob.download_as_bytes().decode("utf-8")
            return json.loads(raw_text)

        target = self._local_path(rel)
        return json.loads(target.read_text(encoding="utf-8"))

    def save_bytes(
        self,
        relative_path: str,
        content: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        """
        Persist raw bytes to the configured backend.

        Args:
            relative_path: Relative object key / file path.
            content: Binary payload.
            content_type: MIME type stored on GCS blobs.

        Returns:
            Local file path string or ``gs://<bucket>/<path>`` URI.
        """
        rel = self._normalize_rel(relative_path)
        if self.backend == "gcs":
            blob = self._get_bucket().blob(rel)
            blob.upload_from_string(content, content_type=content_type)
            return f"gs://{self.bucket_name}/{rel}"

        target = self._local_path(rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return str(target)

    def load_bytes(self, relative_path: str) -> bytes:
        """
        Load raw bytes from the configured backend.

        Args:
            relative_path: Relative object key / file path.

        Returns:
            File bytes from local disk or GCS.
        """
        rel = self._normalize_rel(relative_path)
        if self.backend == "gcs":
            blob = self._get_bucket().blob(rel)
            return blob.download_as_bytes()

        target = self._local_path(rel)
        return target.read_bytes()

    def list_objects_with_mtime(self, prefix: str = "") -> List[Tuple[str, datetime]]:
        """
        List relative object keys paired with their UTC modification timestamps.

        Args:
            prefix: Relative path prefix (e.g. ``"recordings/"``).

        Returns:
            List of ``(relative_path, updated_utc)`` tuples.
        """
        clean_prefix = str(prefix or "").replace("\\", "/").lstrip("/")
        if self.backend == "gcs":
            if self._gcs_client is None:
                self._gcs_client = _default_gcs_client()
            blobs = self._gcs_client.list_blobs(self.bucket_name, prefix=clean_prefix)
            results: List[Tuple[str, datetime]] = []
            for blob in blobs:
                name = getattr(blob, "name", None)
                if not name:
                    continue
                ts = getattr(blob, "updated", None) or getattr(blob, "time_created", None)
                if ts is None:
                    ts = datetime.now(timezone.utc)
                elif ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                results.append((name, ts))
            return results

        if not self.local_base_dir.exists():
            return []

        results = []
        for path in self.local_base_dir.rglob("*"):
            if path.is_file():
                rel = path.relative_to(self.local_base_dir).as_posix()
                if rel.startswith(clean_prefix):
                    ts = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
                    results.append((rel, ts))
        return sorted(results, key=lambda item: item[0])

    def list_files(self, prefix: str = "") -> List[str]:
        """
        List relative object keys / paths matching the given prefix.

        Args:
            prefix: Relative path prefix (e.g. ``"skills/"``).

        Returns:
            Sorted list of matching relative paths.
        """
        clean_prefix = str(prefix or "").replace("\\", "/").lstrip("/")
        if self.backend == "gcs":
            if self._gcs_client is None:
                self._gcs_client = _default_gcs_client()
            blobs = self._gcs_client.list_blobs(self.bucket_name, prefix=clean_prefix)
            return sorted(blob.name for blob in blobs if getattr(blob, "name", None))

        if not self.local_base_dir.exists():
            return []

        matches: List[str] = []
        for path in self.local_base_dir.rglob("*"):
            if path.is_file():
                rel = path.relative_to(self.local_base_dir).as_posix()
                if rel.startswith(clean_prefix):
                    matches.append(rel)
        return sorted(matches)

    def delete_file(self, relative_path: str) -> bool:
        """
        Delete an artifact from the configured backend.

        Args:
            relative_path: Relative object key / file path.

        Returns:
            True if the artifact existed and was deleted, False otherwise.
        """
        rel = self._normalize_rel(relative_path)
        if self.backend == "gcs":
            blob = self._get_bucket().blob(rel)
            if not blob.exists():
                return False
            blob.delete()
            return True

        target = self._local_path(rel)
        if not target.exists():
            return False
        target.unlink()
        return True


def get_storage_adapter(
    local_base_dir: Optional[Path] = None,
    api_url: Optional[str] = None,
) -> StorageAdapter:
    """
    Construct a ``StorageAdapter`` configured from live ``/settings`` with env fallback.

    Args:
        local_base_dir: Root directory for local filesystem storage.
        api_url: Optional API server URL override (defaults to ``WEBAI_API_URL``).

    Returns:
        Configured ``StorageAdapter`` instance.
    """
    backend = os.getenv("STORAGE_BACKEND", "local").strip().lower()
    bucket_name = os.getenv("GCS_BUCKET_NAME", "webai-enterprise-artifacts-demo").strip()

    target_api = (api_url or os.getenv("WEBAI_API_URL", "http://localhost:8000")).rstrip("/")
    if httpx is not None and not os.getenv("STORAGE_BACKEND"):
        try:
            resp = httpx.get(f"{target_api}/settings", timeout=2.0)
            if resp.status_code == 200:
                items = resp.json().get("settings") or []
                settings_map = {
                    str(item.get("key")): str(item.get("value"))
                    for item in items
                    if isinstance(item, dict) and item.get("key") is not None
                }
                backend = (settings_map.get("storage_backend") or backend).strip().lower()
                bucket_name = (settings_map.get("gcs_bucket_name") or bucket_name).strip()
        except Exception:
            pass

    return StorageAdapter(
        backend=backend,
        bucket_name=bucket_name,
        local_base_dir=local_base_dir,
    )
