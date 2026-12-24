"""
Phase 2 TDVC Test Suite: Corporate LDAP / SSO Auth (Supabase Auth),
Role-Based Access Control (RBAC), Settings Proxy, and Dialect-Safe init_db.py.
"""
import base64
import io
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import pytest
import requests
from fastapi.testclient import TestClient

LOCAL_SERVER_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = LOCAL_SERVER_DIR.parent
if str(LOCAL_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(LOCAL_SERVER_DIR))

from webai_dashboard import dashboard_server  # noqa: E402

client = TestClient(dashboard_server.app)

API_KEY = "test-phase2-api-key"


class FakeResponse:
    """Minimal stand-in for requests.Response used by monkeypatched HTTP calls."""

    def __init__(self, status_code: int = 200, payload: Optional[Any] = None) -> None:
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = json.dumps(self._payload)

    def json(self) -> Any:
        return self._payload


def _make_fake_jwt(claims: Dict[str, Any]) -> str:
    """Create an unsigned JWT string with base64url-encoded header and claims payload."""
    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).decode().rstrip("=")
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"{header}.{body}.signature"


def test_sso_login_authenticates_against_supabase_and_extracts_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    """POST /api/auth/sso-login calls Supabase Auth and maps corporate LDAP metadata + API key."""
    monkeypatch.setenv("SUPABASE_URL", "https://demo-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key-123")
    monkeypatch.setenv("WEBAI_DEFAULT_API_KEY", "mapped-default-api-key")

    captured: Dict[str, Any] = {}

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        captured["url"] = url
        captured["headers"] = kwargs.get("headers")
        captured["json"] = kwargs.get("json")
        return FakeResponse(
            200,
            {
                "access_token": "supabase-jwt-token",
                "user": {
                    "email": "admin.priya@acmecorp.in",
                    "user_metadata": {
                        "full_name": "Priya Nair",
                        "role": "ADMIN",
                        "department": "Platform Engineering",
                        "ldap_dn": "cn=priya.nair,ou=Engineering,dc=acmecorp,dc=in",
                    },
                },
            },
        )

    monkeypatch.setattr(requests, "post", fake_post)

    resp = client.post(
        "/api/auth/sso-login",
        json={"email": "admin.priya@acmecorp.in", "password": "CorpPassword!1"},
    )
    assert resp.status_code == 200
    assert captured["url"] == "https://demo-project.supabase.co/auth/v1/token?grant_type=password"
    assert captured["headers"]["apikey"] == "anon-key-123"
    assert captured["json"] == {"email": "admin.priya@acmecorp.in", "password": "CorpPassword!1"}

    body = resp.json()
    assert body["access_token"] == "supabase-jwt-token"
    assert body["api_key"] == "mapped-default-api-key"
    assert body["user"] == {
        "email": "admin.priya@acmecorp.in",
        "full_name": "Priya Nair",
        "role": "ADMIN",
        "department": "Platform Engineering",
        "ldap_dn": "cn=priya.nair,ou=Engineering,dc=acmecorp,dc=in",
    }


def test_sso_login_defaults_role_to_operator_and_propagates_400(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing role metadata defaults to OPERATOR; invalid Supabase login returns upstream error."""
    monkeypatch.setenv("SUPABASE_URL", "https://demo-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key-123")
    monkeypatch.setenv("WEBAI_DEFAULT_API_KEY", "mapped-default-api-key")

    def fake_post_no_role(url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(
            200,
            {
                "access_token": "jwt-op",
                "user": {
                    "email": "ops.karthik@acmecorp.in",
                    "user_metadata": {
                        "full_name": "Karthik Rao",
                        "department": "NOC Operations",
                        "ldap_dn": "cn=karthik.rao,ou=Operations,dc=acmecorp,dc=in",
                    },
                },
            },
        )

    monkeypatch.setattr(requests, "post", fake_post_no_role)
    resp = client.post(
        "/api/auth/sso-login",
        json={"email": "ops.karthik@acmecorp.in", "password": "pw"},
    )
    assert resp.status_code == 200
    assert resp.json()["user"]["role"] == "OPERATOR"

    def fake_post_fail(url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(400, {"error_description": "Invalid login credentials"})

    monkeypatch.setattr(requests, "post", fake_post_fail)
    fail_resp = client.post(
        "/api/auth/sso-login",
        json={"email": "bad@acmecorp.in", "password": "wrong"},
    )
    assert fail_resp.status_code == 400


def test_rbac_operator_blocked_on_admin_and_dev_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    """OPERATOR role gets 403 on delete, settings update, synthesize, and import, but can read/list."""
    op_headers = {"X-API-Key": API_KEY, "X-User-Role": "OPERATOR"}

    # Blocked actions
    assert client.delete("/api/automations/1", headers=op_headers).status_code == 403
    assert client.delete("/api/skills/sample_skill", headers=op_headers).status_code == 403
    assert client.put("/api/settings", json={"settings": []}, headers=op_headers).status_code == 403
    assert client.post("/api/automations/1/synthesize", headers=op_headers).status_code == 403

    files = {"file": ("recorded_steps.json", io.BytesIO(b"[]"), "application/json")}
    assert client.post("/api/automations/import", files=files, data={"name": "X"}, headers=op_headers).status_code == 403

    # Also verify JWT Bearer claim enforcement without X-User-Role header
    jwt_op = _make_fake_jwt({"user_metadata": {"role": "OPERATOR"}})
    jwt_headers = {"X-API-Key": API_KEY, "Authorization": f"Bearer {jwt_op}"}
    assert client.put("/api/settings", json={"settings": []}, headers=jwt_headers).status_code == 403
    assert client.delete("/api/automations/1", headers=jwt_headers).status_code == 403

    # Allowed read action
    monkeypatch.setattr(
        requests,
        "get",
        lambda url, **kwargs: FakeResponse(200, [{"id": 1, "name": "Ops Flow"}]),
    )
    list_resp = client.get("/api/automations", headers=op_headers)
    assert list_resp.status_code == 200


def test_rbac_developer_and_admin_permissions(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """DEVELOPER can import/synthesize but gets 403 on delete/settings; ADMIN has full access."""
    dev_headers = {"X-API-Key": API_KEY, "X-User-Role": "DEVELOPER"}
    admin_headers = {"X-API-Key": API_KEY, "X-User-Role": "ADMIN"}

    # DEVELOPER blocked on delete & settings update
    assert client.delete("/api/automations/1", headers=dev_headers).status_code == 403
    assert client.delete("/api/skills/sample_skill", headers=dev_headers).status_code == 403
    assert client.put("/api/settings", json={"settings": []}, headers=dev_headers).status_code == 403

    # DEVELOPER permitted to synthesize
    monkeypatch.setattr(
        dashboard_server.subprocess,
        "run",
        lambda *args, **kwargs: None,
    )
    synth_resp = client.post("/api/automations/1/synthesize", headers=dev_headers)
    assert synth_resp.status_code == 200
    assert synth_resp.json()["status"] == "success"

    # ADMIN permitted on DELETE /api/automations/{id}
    monkeypatch.setattr(
        requests,
        "delete",
        lambda url, **kwargs: FakeResponse(204, {}),
    )
    del_auto = client.delete("/api/automations/1", headers=admin_headers)
    assert del_auto.status_code == 200
    assert del_auto.json()["success"] is True

    # ADMIN permitted on DELETE /api/skills/{slug}
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(parents=True, exist_ok=True)
    (skills_dir / "demo_skill.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(dashboard_server, "CLIENT_DIR", tmp_path)

    del_skill = client.delete("/api/skills/demo_skill", headers=admin_headers)
    assert del_skill.status_code == 200
    assert del_skill.json()["success"] is True


def test_settings_proxy_get_and_put(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /api/settings and PUT /api/settings proxy cleanly to port 8000 /settings."""
    sample_settings = {
        "settings": [
            {"key": "vision_provider", "value": "kimi_k3", "category": "llm"},
            {"key": "max_llm_rounds", "value": "12", "category": "guardrails"},
        ]
    }
    captured: Dict[str, Any] = {}

    def fake_get(url: str, **kwargs: Any) -> FakeResponse:
        captured["get_url"] = url
        return FakeResponse(200, sample_settings)

    def fake_put(url: str, **kwargs: Any) -> FakeResponse:
        captured["put_url"] = url
        captured["put_json"] = kwargs.get("json")
        return FakeResponse(
            200,
            {
                "settings": [
                    {"key": "vision_provider", "value": "gemini", "category": "llm"},
                    {"key": "max_llm_rounds", "value": "18", "category": "guardrails"},
                ]
            },
        )

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "put", fake_put)

    get_resp = client.get("/api/settings", headers={"X-User-Role": "OPERATOR"})
    assert get_resp.status_code == 200
    assert captured["get_url"].endswith("/settings")
    assert get_resp.json()["settings"][0]["key"] == "vision_provider"

    update_body = {
        "settings": [
            {"key": "vision_provider", "value": "gemini", "category": "llm"},
            {"key": "max_llm_rounds", "value": "18", "category": "guardrails"},
        ]
    }
    put_resp = client.put(
        "/api/settings",
        json=update_body,
        headers={"X-API-Key": API_KEY, "X-User-Role": "ADMIN"},
    )
    assert put_resp.status_code == 200
    assert captured["put_url"].endswith("/settings")
    assert captured["put_json"] == update_body
    assert put_resp.json()["settings"][0]["value"] == "gemini"


def test_init_db_step2_is_dialect_safe_for_postgresql() -> None:
    """webai_api_server/init_db.py uses current_database() on PostgreSQL instead of DB_NAME()."""
    init_db_path = REPO_ROOT / "webai_api_server" / "init_db.py"
    source = init_db_path.read_text(encoding="utf-8")
    assert "current_database()" in source
    assert "engine.dialect.name" in source
    assert "DB_NAME()" in source


def test_dashboard_spa_includes_sso_rbac_and_settings_ui() -> None:
    """Dashboard SPA HTML and JS include Corporate SSO login, demo chips, role badges, and Settings modal."""
    static_dir = LOCAL_SERVER_DIR / "webai_dashboard" / "static"
    index_html = (static_dir / "index.html").read_text(encoding="utf-8")
    app_js = (static_dir / "app.js").read_text(encoding="utf-8")

    assert "admin.priya@acmecorp.in" in index_html
    assert "dev.arjun@acmecorp.in" in index_html
    assert "ops.karthik@acmecorp.in" in index_html
    assert "settingsModal" in index_html
    assert "ssoForm" in index_html
    assert "/api/auth/sso-login" in app_js
    assert "/api/settings" in app_js


def test_parse_cors_origins_and_credentials_flag() -> None:
    """CORS_ORIGINS helper strips entries, defaults cleanly, and disables credentials on '*'."""
    origins, allow_creds = dashboard_server._parse_cors_origins(None)
    assert origins == [
        "http://localhost:8080",
        "http://127.0.0.1:8080",
        "https://webai-dashboard-brain-121130827270.asia-south1.run.app",
    ]
    assert allow_creds is True

    custom_origins, custom_creds = dashboard_server._parse_cors_origins(
        " https://app.example.com , http://localhost:3000 , "
    )
    assert custom_origins == ["https://app.example.com", "http://localhost:3000"]
    assert custom_creds is True

    wild_origins, wild_creds = dashboard_server._parse_cors_origins("*")
    assert wild_origins == ["*"]
    assert wild_creds is False

    cors_mw = next(
        (m for m in dashboard_server.app.user_middleware if m.cls.__name__ == "CORSMiddleware"),
        None,
    )
    assert cors_mw is not None
    assert cors_mw.kwargs.get("allow_origins") != ["*"]


def test_production_mode_verifies_supabase_jwt_with_ttl_cache_and_ignores_spoofed_role(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In non-test mode, Bearer tokens verify against Supabase /auth/v1/user (TTL cached) and X-User-Role is ignored."""
    monkeypatch.setattr(dashboard_server, "_is_test_mode", lambda: False)
    monkeypatch.setenv("SUPABASE_URL", "https://demo-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key-123")
    monkeypatch.delenv("WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK", raising=False)
    if hasattr(dashboard_server, "_supabase_token_cache"):
        dashboard_server._supabase_token_cache.clear()

    auth_calls: list[Dict[str, Any]] = []

    def fake_get(url: str, **kwargs: Any) -> FakeResponse:
        auth_calls.append({"url": url, "headers": kwargs.get("headers") or {}})
        hdr_auth = (kwargs.get("headers") or {}).get("Authorization", "")
        if hdr_auth == "Bearer valid-dev-token":
            return FakeResponse(
                200,
                {
                    "id": "user-1",
                    "user_metadata": {"role": "DEVELOPER"},
                },
            )
        return FakeResponse(401, {"msg": "Invalid JWT"})

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(dashboard_server.subprocess, "run", lambda *a, **kw: None)

    spoofed_dev_headers = {
        "X-API-Key": API_KEY,
        "X-User-Role": "ADMIN",
        "Authorization": "Bearer valid-dev-token",
    }
    # Verified role is DEVELOPER despite spoofed X-User-Role: ADMIN
    assert client.post("/api/automations/1/synthesize", headers=spoofed_dev_headers).status_code == 200
    assert client.delete("/api/automations/1", headers=spoofed_dev_headers).status_code == 403

    # TTL cache prevents duplicate upstream /auth/v1/user calls for the same token
    assert len(auth_calls) == 1
    assert auth_calls[0]["url"] == "https://demo-project.supabase.co/auth/v1/user"
    assert auth_calls[0]["headers"].get("apikey") == "anon-key-123"
    assert auth_calls[0]["headers"].get("Authorization") == "Bearer valid-dev-token"

    # Invalid/unverifiable Bearer token fails closed with 401
    bad_headers = {
        "X-API-Key": API_KEY,
        "X-User-Role": "ADMIN",
        "Authorization": "Bearer bad-token",
    }
    assert client.post("/api/automations/1/synthesize", headers=bad_headers).status_code == 401


def test_production_mode_legacy_admin_fallback_gated_by_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In non-test mode without Bearer token, WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK defaults to false (fail closed)."""
    monkeypatch.setattr(dashboard_server, "_is_test_mode", lambda: False)
    monkeypatch.delenv("WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK", raising=False)
    monkeypatch.setattr(requests, "delete", lambda url, **kwargs: FakeResponse(204, {}))

    no_bearer_headers = {"X-API-Key": API_KEY, "X-User-Role": "ADMIN"}
    assert client.delete("/api/automations/1", headers=no_bearer_headers).status_code == 403

    monkeypatch.setenv("WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK", "false")
    assert client.delete("/api/automations/1", headers=no_bearer_headers).status_code == 403

    monkeypatch.setenv("WEBAI_ALLOW_LEGACY_ADMIN_FALLBACK", "true")
    assert client.delete("/api/automations/1", headers=no_bearer_headers).status_code == 200


def test_execute_skill_requires_api_key() -> None:
    """POST /api/skills/execute rejects requests missing X-API-Key with 401."""
    resp = client.post(
        "/api/skills/execute",
        json={"skill_id": "demo", "filename": "demo.json", "parameters": {}},
    )
    assert resp.status_code == 401


def test_settings_models_live_fetch_for_all_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /api/settings/models parses live model lists for gemini, openai, kimi_k3, and ollama."""
    import httpx

    monkeypatch.setenv("GEMINI_API_KEY", "gem-secret-key")
    monkeypatch.setenv("OPENAI_API_KEY", "oa-secret-key")
    monkeypatch.setenv("KIMI_API_KEY", "km-secret-key")
    monkeypatch.setenv("KIMI_BASE_URL", "https://api.moonshot.cn/v1")
    monkeypatch.setenv("WEBAI_OLLAMA_URL", "http://127.0.0.1:11434")

    recorded: list[Dict[str, Any]] = []

    class FakeHttpxResponse:
        def __init__(self, status_code: int, payload: Any) -> None:
            self.status_code = status_code
            self._payload = payload

        def json(self) -> Any:
            return self._payload

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=httpx.Request("GET", "http://test"), response=httpx.Response(self.status_code))

    class FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "FakeAsyncClient":
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def get(self, url: str, headers: Optional[Dict[str, str]] = None, **_kwargs: Any) -> FakeHttpxResponse:
            recorded.append({"url": url, "headers": headers or {}})
            if "generativelanguage.googleapis.com/v1beta/models" in url:
                return FakeHttpxResponse(200, {
                    "models": [
                        {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                        {"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent", "countTokens"]},
                        {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
                    ]
                })
            if "api.openai.com/v1/models" in url:
                return FakeHttpxResponse(200, {
                    "data": [
                        {"id": "gpt-4o"},
                        {"id": "gpt-4o-mini"},
                    ]
                })
            if "api.moonshot.cn/v1/models" in url:
                return FakeHttpxResponse(200, {
                    "data": [
                        {"id": "kimi-k3"},
                        {"id": "kimi-k2-0711-preview"},
                    ]
                })
            if url.endswith("/api/tags"):
                return FakeHttpxResponse(200, {
                    "models": [
                        {"name": "hermes3"},
                        {"name": "llama3.2-vision"},
                    ]
                })
            return FakeHttpxResponse(404, {})

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    r_gem = client.get("/api/settings/models?provider=gemini")
    assert r_gem.status_code == 200
    assert r_gem.json() == {"provider": "gemini", "models": ["gemini-2.5-flash", "gemini-2.5-pro"], "source": "live"}
    assert recorded[-1]["headers"].get("x-goog-api-key") == "gem-secret-key"

    r_oa = client.get("/api/settings/models?provider=openai")
    assert r_oa.status_code == 200
    assert r_oa.json() == {"provider": "openai", "models": ["gpt-4o", "gpt-4o-mini"], "source": "live"}
    assert recorded[-1]["headers"].get("Authorization") == "Bearer oa-secret-key"

    r_km = client.get("/api/settings/models?provider=kimi_k3")
    assert r_km.status_code == 200
    assert r_km.json() == {"provider": "kimi_k3", "models": ["kimi-k3", "kimi-k2-0711-preview"], "source": "live"}
    assert recorded[-1]["headers"].get("Authorization") == "Bearer km-secret-key"

    r_ol = client.get("/api/settings/models?provider=ollama")
    assert r_ol.status_code == 200
    assert r_ol.json() == {"provider": "ollama", "models": ["hermes3", "llama3.2-vision"], "source": "live"}


def test_settings_models_fallback_on_missing_key_or_upstream_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing keys or upstream httpx errors fall back gracefully without exposing secrets."""
    import httpx

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    r_missing = client.get("/api/settings/models?provider=gemini")
    assert r_missing.status_code == 200
    body_missing = r_missing.json()
    assert body_missing["provider"] == "gemini"
    assert body_missing["source"] == "fallback"
    assert len(body_missing["models"]) > 0

    monkeypatch.setenv("OPENAI_API_KEY", "sk-super-secret-leak-check")

    class FailingAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "FailingAsyncClient":
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def get(self, url: str, **_kwargs: Any) -> Any:
            raise httpx.ConnectError("Connection refused", request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "AsyncClient", FailingAsyncClient)

    r_err = client.get("/api/settings/models?provider=openai")
    assert r_err.status_code == 200
    body_err = r_err.json()
    assert body_err["provider"] == "openai"
    assert body_err["source"] == "fallback"
    assert len(body_err["models"]) > 0
    assert "sk-super-secret-leak-check" not in r_err.text


def test_settings_models_rejects_unknown_provider() -> None:
    """GET /api/settings/models rejects unsupported provider names with 400."""
    resp = client.get("/api/settings/models?provider=nonexistent_provider")
    assert resp.status_code == 400


def test_settings_modal_uses_dynamic_vision_model_select() -> None:
    """#settingsModal uses a <select id='settingVisionModel'> populated via loadProviderModels in app.js."""
    static_dir = LOCAL_SERVER_DIR / "webai_dashboard" / "static"
    index_html = (static_dir / "index.html").read_text(encoding="utf-8")
    app_js = (static_dir / "app.js").read_text(encoding="utf-8")

    assert '<select id="settingVisionModel"' in index_html
    assert '<input type="text" id="settingVisionModel"' not in index_html
    assert "loadProviderModels" in app_js
    assert "/api/settings/models" in app_js
    assert "settingVisionProvider" in app_js


def test_settings_modal_relabels_kimi_and_exposes_curated_manager_ui() -> None:
    """index.html relabels kimi_k3 as OpenRouter (kimi_k3), adds + Manage UI, and bumps app.js?v=3."""
    static_dir = LOCAL_SERVER_DIR / "webai_dashboard" / "static"
    index_html = (static_dir / "index.html").read_text(encoding="utf-8")

    assert '<option value="kimi_k3">OpenRouter (kimi_k3)</option>' in index_html
    assert 'id="manageCuratedModelsBtn"' in index_html
    assert 'id="curatedModelsManager"' in index_html
    assert 'id="curatedModelsList"' in index_html
    assert 'id="curatedModelIdInput"' in index_html
    assert 'id="curatedModelLabelInput"' in index_html
    assert 'id="addCuratedModelBtn"' in index_html
    assert 'id="loadLiveSuggestionsBtn"' in index_html
    assert 'src="app.js?v=3"' in index_html


def test_app_js_curated_vision_models_lifecycle() -> None:
    """app.js renders curated {id, label} models, supports add/remove, and saves curated_vision_models."""
    import shutil
    import subprocess

    static_dir = LOCAL_SERVER_DIR / "webai_dashboard" / "static"
    app_js_path = static_dir / "app.js"
    app_js = app_js_path.read_text(encoding="utf-8")

    assert "curated_vision_models" in app_js
    assert "DEFAULT_CURATED_VISION_MODELS" in app_js
    assert "parseCuratedModels" in app_js

    node_exe = shutil.which("node")
    assert node_exe is not None, "node is required to execute app.js behavioral test"

    js_probe = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const appSource = fs.readFileSync(process.argv[1], "utf8");

function makeClassList(initialHidden = false) {
  const set = new Set(initialHidden ? ["hidden"] : []);
  return {
    add: (c) => set.add(c),
    remove: (c) => set.delete(c),
    toggle: (c, force) => {
      if (force === undefined) {
        if (set.has(c)) set.delete(c); else set.add(c);
      } else if (force) set.add(c); else set.delete(c);
    },
    contains: (c) => set.has(c),
  };
}

function makeEl(id, extra = {}) {
  return {
    id,
    value: "",
    textContent: "",
    innerHTML: "",
    disabled: false,
    options: [],
    selectedIndex: 0,
    dataset: {},
    classList: makeClassList(extra.hidden || false),
    listeners: {},
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    querySelectorAll() { return []; },
    appendChild() {},
    focus() {},
    ...extra,
  };
}

const elements = {
  settingVisionProvider: makeEl("settingVisionProvider", { value: "kimi_k3" }),
  settingVisionModel: makeEl("settingVisionModel"),
  settingActionTimeoutMs: makeEl("settingActionTimeoutMs", { value: "10000" }),
  settingPageLoadTimeoutMs: makeEl("settingPageLoadTimeoutMs", { value: "30000" }),
  settingMaxLlmRounds: makeEl("settingMaxLlmRounds", { value: "12" }),
  settingHitlThreshold: makeEl("settingHitlThreshold", { value: "2" }),
  settingVoiceModel: makeEl("settingVoiceModel", { value: "whisper" }),
  settingStorageBackend: makeEl("settingStorageBackend", { value: "local" }),
  settingJobRecordingMode: makeEl("settingJobRecordingMode", { value: "failed_only" }),
  settingRecordingRetentionDays: makeEl("settingRecordingRetentionDays", { value: "7" }),
  settingsModal: makeEl("settingsModal", { hidden: true }),
  settingsError: makeEl("settingsError", { hidden: true }),
  settingsRbacNotice: makeEl("settingsRbacNotice"),
  saveSettingsBtn: makeEl("saveSettingsBtn"),
  manageCuratedModelsBtn: makeEl("manageCuratedModelsBtn"),
  curatedModelsManager: makeEl("curatedModelsManager", { hidden: true }),
  curatedModelsList: makeEl("curatedModelsList"),
  curatedModelIdInput: makeEl("curatedModelIdInput"),
  curatedModelLabelInput: makeEl("curatedModelLabelInput"),
  addCuratedModelBtn: makeEl("addCuratedModelBtn"),
  loadLiveSuggestionsBtn: makeEl("loadLiveSuggestionsBtn"),
  liveModelSuggestions: makeEl("liveModelSuggestions"),
  toastContainer: makeEl("toastContainer"),
};

const fetchCalls = [];
let storedSettings = [
  { key: "vision_provider", value: "kimi_k3", category: "llm" },
  { key: "vision_model", value: "moonshotai/kimi-k2.5", category: "llm" },
];

const ctx = {
  console,
  setTimeout: () => 0,
  clearTimeout: () => {},
  setInterval: () => 0,
  clearInterval: () => {},
  encodeURIComponent,
  localStorage: {
    _m: { webai_api_key: "dev-key", webai_user: JSON.stringify({ role: "ADMIN" }) },
    getItem(k) { return this._m[k] || null; },
    setItem(k, v) { this._m[k] = String(v); },
    removeItem(k) { delete this._m[k]; },
  },
  document: {
    getElementById: (id) => elements[id] || null,
    querySelectorAll: () => [],
    addEventListener: () => {},
    createElement: (tag) => {
      if (tag === "div") {
        let _t = "";
        return {
          set textContent(v) { _t = String(v); },
          get textContent() { return _t; },
          get innerHTML() { return _t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); },
          className: "",
          remove() {},
        };
      }
      return makeEl(tag);
    },
  },
  fetch: async (url, opts = {}) => {
    fetchCalls.push({ url, method: opts.method || "GET", body: opts.body ? JSON.parse(opts.body) : null });
    if (url === "/api/settings" && (!opts.method || opts.method === "GET")) {
      return { ok: true, status: 200, json: async () => ({ settings: storedSettings }) };
    }
    if (url === "/api/settings" && opts.method === "PUT") {
      storedSettings = opts.body ? JSON.parse(opts.body).settings : storedSettings;
      return { ok: true, status: 200, json: async () => ({ settings: storedSettings }) };
    }
    if (url.startsWith("/api/settings/models")) {
      return { ok: true, status: 200, json: async () => ({ provider: "kimi_k3", models: ["moonshotai/kimi-k2.5", "kimi-k3"], source: "live" }) };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  },
};
vm.createContext(ctx);
vm.runInContext(appSource, ctx);

(async () => {
  // 1) Load settings when curated_vision_models is unset -> uses concise defaults and does NOT hit /api/settings/models
  await ctx.loadSystemSettings();
  assert(!fetchCalls.some((c) => c.url.includes("/api/settings/models")), "Should not auto-fetch raw upstream dump");
  assert(elements.settingVisionModel.innerHTML.includes("moonshotai/kimi-k2.5"));
  assert.strictEqual(elements.settingVisionModel.value, "moonshotai/kimi-k2.5");

  // 2) Add a curated model with custom label and verify dropdown + manager update
  elements.curatedModelIdInput.value = "google/gemini-2.5-pro";
  elements.curatedModelLabelInput.value = "1M | High";
  ctx.addCuratedModel();
  assert(elements.settingVisionModel.innerHTML.includes("1M | High"));
  assert(elements.curatedModelsList.innerHTML.includes("google/gemini-2.5-pro"));
  assert(elements.curatedModelsList.innerHTML.includes("1M | High"));

  // 3) Save settings persists curated_vision_models JSON
  await ctx.saveSystemSettings();
  const putCall = fetchCalls.find((c) => c.url === "/api/settings" && c.method === "PUT");
  assert(putCall, "Expected PUT /api/settings call");
  const curatedItem = putCall.body.settings.find((s) => s.key === "curated_vision_models");
  assert(curatedItem, "Expected curated_vision_models in PUT payload");
  const parsedCurated = JSON.parse(curatedItem.value);
  assert(parsedCurated.kimi_k3.some((m) => m.id === "google/gemini-2.5-pro" && m.label === "1M | High"));

  // 4) Remove entry & reload persisted curated_vision_models
  ctx.removeCuratedModel("kimi_k3", "google/gemini-2.5-pro");
  assert(!elements.settingVisionModel.innerHTML.includes("google/gemini-2.5-pro"));
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    proc = subprocess.run(
        [node_exe, "-e", js_probe, str(app_js_path)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, f"JS curated models test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
