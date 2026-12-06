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
