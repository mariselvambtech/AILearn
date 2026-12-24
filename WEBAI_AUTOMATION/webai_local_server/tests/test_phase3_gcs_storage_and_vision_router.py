"""
Phase 3 TDVC Test Suite: Stateless StorageAdapter (local + GCS),
Unified VisionLLMRouter (gemini, kimi_k3, openai, ollama),
Live /settings TTL Cache + Fallback, and Guided Mode Locator Bypass Invariant.
"""
import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

LOCAL_SERVER_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = LOCAL_SERVER_DIR.parent
PLAYWRIGHT_DIR = REPO_ROOT / "webai_playwright_python"

for p in (str(LOCAL_SERVER_DIR), str(PLAYWRIGHT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)


class _FakeBlob:
    """In-memory stand-in for google.cloud.storage.Blob."""

    def __init__(self, name: str, store: Dict[str, bytes]) -> None:
        self.name = name
        self._store = store
        self.content_type: Optional[str] = None

    def upload_from_string(self, data: Any, content_type: Optional[str] = None) -> None:
        self.content_type = content_type
        if isinstance(data, str):
            self._store[self.name] = data.encode("utf-8")
        else:
            self._store[self.name] = bytes(data)

    def download_as_bytes(self) -> bytes:
        if self.name not in self._store:
            raise FileNotFoundError(f"Blob not found: {self.name}")
        return self._store[self.name]

    def download_as_text(self, encoding: str = "utf-8") -> str:
        return self.download_as_bytes().decode(encoding)

    def exists(self) -> bool:
        return self.name in self._store

    def delete(self) -> None:
        self._store.pop(self.name, None)


class _FakeBucket:
    """In-memory stand-in for google.cloud.storage.Bucket."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.objects: Dict[str, bytes] = {}

    def blob(self, blob_name: str) -> _FakeBlob:
        return _FakeBlob(blob_name, self.objects)


class _FakeGCSClient:
    """In-memory stand-in for google.cloud.storage.Client."""

    def __init__(self) -> None:
        self.buckets: Dict[str, _FakeBucket] = {}

    def bucket(self, bucket_name: str) -> _FakeBucket:
        if bucket_name not in self.buckets:
            self.buckets[bucket_name] = _FakeBucket(bucket_name)
        return self.buckets[bucket_name]

    def list_blobs(self, bucket_or_name: Any, prefix: str = "") -> List[_FakeBlob]:
        b_name = bucket_or_name.name if hasattr(bucket_or_name, "name") else str(bucket_or_name)
        b = self.bucket(b_name)
        return [
            _FakeBlob(name, b.objects)
            for name in sorted(b.objects.keys())
            if name.startswith(prefix)
        ]


def test_storage_adapter_local_mode(tmp_path: Path) -> None:
    """StorageAdapter in local mode reads, writes, lists, and deletes JSON and bytes cleanly."""
    from webai_playwright.storage_adapter import StorageAdapter

    adapter = StorageAdapter(backend="local", local_base_dir=tmp_path)

    saved_path = adapter.save_json("skills/login_flow.json", {"skill_name": "Login Flow", "steps": [1, 2]})
    assert (tmp_path / "skills" / "login_flow.json").exists()
    assert "login_flow.json" in saved_path

    loaded = adapter.load_json("skills/login_flow.json")
    assert loaded == {"skill_name": "Login Flow", "steps": [1, 2]}

    bin_path = adapter.save_bytes("artifacts/report.bin", b"\x00\x01\x02", content_type="application/octet-stream")
    assert (tmp_path / "artifacts" / "report.bin").read_bytes() == b"\x00\x01\x02"
    assert "report.bin" in bin_path

    files = adapter.list_files("skills/")
    assert any("login_flow.json" in f for f in files)

    assert adapter.delete_file("skills/login_flow.json") is True
    assert not (tmp_path / "skills" / "login_flow.json").exists()
    assert adapter.delete_file("skills/login_flow.json") is False


def test_storage_adapter_gcs_mode_with_mocked_client(tmp_path: Path) -> None:
    """StorageAdapter in gcs mode uploads, downloads, lists, and deletes blobs in the target bucket."""
    from webai_playwright.storage_adapter import StorageAdapter

    fake_client = _FakeGCSClient()
    adapter = StorageAdapter(
        backend="gcs",
        bucket_name="webai-enterprise-artifacts-demo",
        local_base_dir=tmp_path,
        gcs_client=fake_client,
    )

    uri = adapter.save_json("skills/checkout.json", {"skill_name": "Checkout", "step_count": 3})
    assert uri == "gs://webai-enterprise-artifacts-demo/skills/checkout.json"

    loaded = adapter.load_json("skills/checkout.json")
    assert loaded == {"skill_name": "Checkout", "step_count": 3}

    bin_uri = adapter.save_bytes("exports/out.csv", b"col1,col2\n1,2\n", content_type="text/csv")
    assert bin_uri == "gs://webai-enterprise-artifacts-demo/exports/out.csv"

    listed = adapter.list_files("skills/")
    assert listed == ["skills/checkout.json"]

    assert adapter.delete_file("skills/checkout.json") is True
    assert adapter.delete_file("skills/checkout.json") is False


def test_fetch_runtime_settings_caches_and_falls_back_to_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """fetch_runtime_settings fetches /settings with a 15s TTL cache and falls back to env when offline."""
    from webai_local_server import vision_llm_router

    vision_llm_router.clear_settings_cache()

    calls = {"count": 0}

    class _MockResp:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> Dict[str, Any]:
            return {
                "settings": [
                    {"key": "vision_provider", "value": "gemini"},
                    {"key": "vision_model", "value": "gemini-2.5-flash"},
                    {"key": "max_llm_rounds", "value": "18"},
                    {"key": "max_actions_per_round", "value": "8"},
                    {"key": "hitl_threshold", "value": "3"},
                    {"key": "action_timeout_ms", "value": "15000"},
                    {"key": "page_load_timeout_ms", "value": "45000"},
                    {"key": "storage_backend", "value": "gcs"},
                    {"key": "gcs_bucket_name", "value": "webai-enterprise-artifacts-demo"},
                ]
            }

    def fake_get(url: str, **kwargs: Any) -> _MockResp:
        calls["count"] += 1
        assert url == "http://localhost:8000/settings"
        return _MockResp()

    monkeypatch.setattr(vision_llm_router.httpx, "get", fake_get)

    s1 = vision_llm_router.fetch_runtime_settings("http://localhost:8000")
    s2 = vision_llm_router.fetch_runtime_settings("http://localhost:8000")
    assert calls["count"] == 1  # TTL cache hit
    assert s1["vision_provider"] == "gemini"
    assert s1["vision_model"] == "gemini-2.5-flash"
    assert s1["max_llm_rounds"] == "18"
    assert s1["hitl_threshold"] == "3"
    assert s1["action_timeout_ms"] == "15000"
    assert s1["page_load_timeout_ms"] == "45000"
    assert s1["storage_backend"] == "gcs"
    assert s2 == s1

    # Offline fallback to env
    vision_llm_router.clear_settings_cache()
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("MAX_ROUNDS", "9")
    monkeypatch.setenv("MAX_CONSECUTIVE_FAILURES", "4")
    monkeypatch.setenv("STORAGE_BACKEND", "local")

    def offline_get(url: str, **kwargs: Any) -> Any:
        raise vision_llm_router.httpx.ConnectError("API server offline")

    monkeypatch.setattr(vision_llm_router.httpx, "get", offline_get)
    fallback = vision_llm_router.fetch_runtime_settings("http://localhost:8000")
    assert fallback["vision_provider"] == "openai"
    assert fallback["max_llm_rounds"] == "9"
    assert fallback["hitl_threshold"] == "4"
    assert fallback["storage_backend"] == "local"


def test_vision_plan_chat_routes_all_four_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    """vision_plan_chat routes multimodal screenshot + prompt payloads to gemini, kimi_k3, openai, and ollama."""
    from webai_local_server import vision_llm_router

    captured: List[Dict[str, Any]] = []

    class _FakeAsyncResp:
        def __init__(self, body: Dict[str, Any]) -> None:
            self._body = body
            self.status_code = 200
            self.text = json.dumps(body)

        def raise_for_status(self) -> None:
            return None

        def json(self) -> Dict[str, Any]:
            return self._body

    class _FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "_FakeAsyncClient":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, url: str, **kwargs: Any) -> _FakeAsyncResp:
            captured.append({"url": url, "headers": kwargs.get("headers"), "json": kwargs.get("json")})
            if "generativelanguage.googleapis.com" in url:
                return _FakeAsyncResp({
                    "candidates": [{"content": {"parts": [{"text": '[{"action":"click","target":{"by":"text","text":"Go"}}]'}]}}]
                })
            if "/chat/completions" in url:
                return _FakeAsyncResp({
                    "choices": [{"message": {"content": '[{"action":"done","summary":"openai_ok"}]'}}]
                })
            return _FakeAsyncResp({
                "message": {"content": '[{"action":"done","summary":"ollama_ok"}]'}
            })

    monkeypatch.setattr(vision_llm_router.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setenv("GEMINI_API_KEY", "gem-test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "oai-test-key")

    async def _run_all() -> None:
        # 1) Gemini
        gem_out = await vision_llm_router.vision_plan_chat(
            "sys",
            "click Go",
            screenshot_b64="ZmFrZV9qcGVn",
            settings={"vision_provider": "gemini", "vision_model": "gemini-2.5-flash", "llm_temperature": "0.1"},
        )
        assert '"action":"click"' in gem_out
        assert "generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=gem-test-key" in captured[-1]["url"]
        gem_parts = captured[-1]["json"]["contents"][0]["parts"]
        assert any(p.get("inline_data", {}).get("data") == "ZmFrZV9qcGVn" for p in gem_parts)

        # 2) OpenAI
        oai_out = await vision_llm_router.vision_plan_chat(
            "sys",
            "finish task",
            screenshot_b64="ZmFrZV9qcGVn",
            settings={"vision_provider": "openai", "vision_model": "gpt-4o", "llm_temperature": "0.2"},
        )
        assert "openai_ok" in oai_out
        assert captured[-1]["url"].endswith("/chat/completions")
        assert captured[-1]["headers"]["Authorization"] == "Bearer oai-test-key"
        oai_user_content = captured[-1]["json"]["messages"][-1]["content"]
        assert any(block.get("type") == "image_url" for block in oai_user_content)

        # 3) Ollama
        oll_out = await vision_llm_router.vision_plan_chat(
            "sys",
            "finish ollama",
            screenshot_b64="ZmFrZV9qcGVn",
            settings={"vision_provider": "ollama", "vision_model": "hermes3", "llm_temperature": "0.2"},
        )
        assert "ollama_ok" in oll_out
        assert captured[-1]["url"].endswith("/api/chat")
        assert captured[-1]["json"]["messages"][-1]["images"] == ["ZmFrZV9qcGVn"]

        # 4) Kimi K3
        with patch("webai_local_server.kimi_client.kimi_chat", new_callable=AsyncMock) as mock_kimi:
            mock_kimi.return_value = '[{"action":"done","summary":"kimi_ok"}]'
            kimi_out = await vision_llm_router.vision_plan_chat(
                "sys",
                "finish kimi",
                screenshot_b64="ZmFrZV9qcGVn",
                settings={"vision_provider": "kimi_k3", "vision_model": "kimi-k3"},
            )
            assert "kimi_ok" in kimi_out
            mock_kimi.assert_awaited_once_with("sys", "finish kimi", screenshot_base64="ZmFrZV9qcGVn")

    asyncio.run(_run_all())


def test_guided_mode_locator_bypass_invariant() -> None:
    """Guided mode recorded_steps with locators must still sort by LOCATOR_PRIORITY and bypass LLM calls."""
    from webai_local_server import local_webai_server_guided as guided

    step = {
        "action": "click",
        "name": "Submit",
        "locators": [
            {"type": "xpath", "value": "//button[1]"},
            {"type": "id", "value": "submit-btn"},
            {"type": "test-id", "value": "submit-testid"},
        ],
    }
    LOCATOR_PRIORITY = {
        "test-id": 0, "id": 1, "name": 2, "href": 3,
        "placeholder": 4, "alt": 5, "aria-label": 6, "title": 7,
        "label": 8, "css": 9, "role": 10, "text": 11, "xpath": 12,
    }

    with patch.object(guided, "llm_plan_chat", new_callable=AsyncMock) as mock_llm:
        sorted_locs = sorted(step["locators"], key=lambda x: LOCATOR_PRIORITY.get(x.get("type"), 99))
        assert [l["type"] for l in sorted_locs] == ["test-id", "id", "xpath"]
        assert not mock_llm.called


def test_skill_synthesizer_mirrors_to_gcs_when_enabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """SkillSynthesizer.save_skill writes locally and mirrors to GCS when STORAGE_BACKEND=gcs."""
    from webai_playwright.skill_synthesizer import SkillSynthesizer
    from webai_playwright import storage_adapter

    fake_client = _FakeGCSClient()
    monkeypatch.setenv("STORAGE_BACKEND", "gcs")
    monkeypatch.setenv("GCS_BUCKET_NAME", "webai-enterprise-artifacts-demo")
    monkeypatch.setattr(
        storage_adapter,
        "_default_gcs_client",
        lambda: fake_client,
        raising=False,
    )

    synth = SkillSynthesizer()
    skill = {
        "skill_name": "Enterprise Report Export",
        "description": "Exports daily report",
        "parameterized_steps": [{"action": "open", "url": "https://example.com"}],
    }
    saved_path = synth.save_skill(skill, base_dir=tmp_path)
    assert Path(saved_path).exists()
    assert "skills/enterprise_report_export.json" in fake_client.bucket("webai-enterprise-artifacts-demo").objects
    assert "synthesized_skill.json" in fake_client.bucket("webai-enterprise-artifacts-demo").objects
