"""
Phase 4 TDVC Test Suite: Cloud Run Containerization, Stateless Entrypoints,
Headless Safeguards, and GCP Secret Manager / Cloud Run Deployment Scripts.
"""
import re
import sys
from pathlib import Path

import pytest

LOCAL_SERVER_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = LOCAL_SERVER_DIR.parent
PLAYWRIGHT_DIR = REPO_ROOT / "webai_playwright_python"
API_DIR = REPO_ROOT / "webai_api_server"

for p in (str(LOCAL_SERVER_DIR), str(PLAYWRIGHT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)


def test_dockerignore_excludes_local_and_sensitive_artifacts() -> None:
    """Root .dockerignore must exclude venvs, caches, graphify-out, .env, wavs, and .git."""
    dockerignore = REPO_ROOT / ".dockerignore"
    assert dockerignore.exists(), ".dockerignore missing at repo root"
    content = dockerignore.read_text(encoding="utf-8")
    for pattern in (".venv", "venv", "__pycache__", ".pytest_cache", "graphify-out", ".env", "*.wav", ".git"):
        assert pattern in content, f"Missing '{pattern}' in .dockerignore"


def test_api_server_dockerfile_configuration() -> None:
    """webai_api_server/Dockerfile must use python:3.11-slim, install requirements.txt, and bind $PORT (8000)."""
    dockerfile = API_DIR / "Dockerfile"
    assert dockerfile.exists(), "webai_api_server/Dockerfile missing"
    content = dockerfile.read_text(encoding="utf-8")
    assert "FROM python:3.11-slim" in content
    assert "requirements.txt" in content
    assert "uvicorn main:app" in content
    assert "0.0.0.0" in content
    assert "PORT" in content and "8000" in content


def test_local_server_dockerfile_and_cloud_entrypoint(monkeypatch: pytest.MonkeyPatch) -> None:
    """webai_local_server/Dockerfile and start_cloud_services.py must launch AI WS (8765) and Dashboard ($PORT/8080)."""
    dockerfile = LOCAL_SERVER_DIR / "Dockerfile"
    entrypoint = LOCAL_SERVER_DIR / "start_cloud_services.py"
    assert dockerfile.exists(), "webai_local_server/Dockerfile missing"
    assert entrypoint.exists(), "webai_local_server/start_cloud_services.py missing"

    df_content = dockerfile.read_text(encoding="utf-8")
    assert "FROM python:3.11-slim" in df_content
    assert "webai_playwright_python" in df_content
    assert "start_cloud_services.py" in df_content
    assert "PYTHONPATH" in df_content

    ep_content = entrypoint.read_text(encoding="utf-8")
    assert "8765" in ep_content
    assert "8080" in ep_content
    assert "local_webai_server_guided" in ep_content
    assert "dashboard_server" in ep_content
    assert "SIGTERM" in ep_content

    import start_cloud_services  # noqa: E402

    monkeypatch.setenv("PORT", "9090")
    ai_env, dash_env = start_cloud_services.build_service_environments()
    assert ai_env["HOST"] == "0.0.0.0"
    assert ai_env["PORT"] == "8765"
    assert dash_env["DASHBOARD_HOST"] == "0.0.0.0"
    assert dash_env["DASHBOARD_PORT"] == "9090"


def test_playwright_dockerfile_and_headless_safeguard(monkeypatch: pytest.MonkeyPatch) -> None:
    """webai_playwright_python/Dockerfile must use Playwright Jammy image and scripts must respect WEBAI_HEADLESS."""
    dockerfile = PLAYWRIGHT_DIR / "Dockerfile"
    assert dockerfile.exists(), "webai_playwright_python/Dockerfile missing"
    df_content = dockerfile.read_text(encoding="utf-8")
    assert "mcr.microsoft.com/playwright/python:v1.48.0-jammy" in df_content
    assert "requirements.txt" in df_content
    assert "HEADLESS=true" in df_content or "WEBAI_HEADLESS=true" in df_content

    from webai_playwright.skill_executor import resolve_headless_mode

    monkeypatch.setenv("WEBAI_HEADLESS", "true")
    assert resolve_headless_mode() is True

    monkeypatch.setenv("WEBAI_HEADLESS", "false")
    assert resolve_headless_mode() is False

    # Linux container without DISPLAY defaults to headless=True
    monkeypatch.delenv("WEBAI_HEADLESS", raising=False)
    monkeypatch.delenv("HEADLESS", raising=False)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    assert resolve_headless_mode() is True

    # Ensure runners no longer hardcode headless=False
    for script_name in ("run_from_task_txt_guided.py", "run_autonomous.py", "run_skill.py"):
        src = (PLAYWRIGHT_DIR / script_name).read_text(encoding="utf-8")
        assert "resolve_headless_mode" in src
        assert "headless=False" not in src


def test_gcp_cloudrun_deploy_scripts_configure_secrets_and_caps() -> None:
    """deploy_gcp_cloudrun.ps1 and .sh must configure Secret Manager and Cloud Run asia-south1 caps."""
    ps1 = REPO_ROOT / "scripts" / "deploy_gcp_cloudrun.ps1"
    sh = REPO_ROOT / "scripts" / "deploy_gcp_cloudrun.sh"
    assert ps1.exists(), "scripts/deploy_gcp_cloudrun.ps1 missing"
    assert sh.exists(), "scripts/deploy_gcp_cloudrun.sh missing"

    required_secrets = (
        "WEBAI_DATABASE_URL",
        "WEBAI_ENCRYPTION_KEY",
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "WEBAI_DEFAULT_API_KEY",
        "GEMINI_API_KEY",
        "KIMI_API_KEY",
    )

    for script_path in (ps1, sh):
        text = script_path.read_text(encoding="utf-8")
        assert "webai-browseruse" in text
        assert "asia-south1" in text
        assert "webai-api-server" in text
        assert "webai-dashboard-brain" in text
        assert "WEBAI_API_URL" in text
        assert "--min-instances 0" in text or "--min-instances=0" in text
        assert "--session-affinity" in text
        assert "--concurrency 80" in text or "--concurrency=80" in text
        assert "--timeout 3600" in text or "--timeout=3600" in text
        for sec in required_secrets:
            assert sec in text, f"{sec} missing in {script_path.name}"

        max_matches = re.findall(r"--max-instances[=\s]+(\d+)", text)
        assert max_matches, f"--max-instances missing in {script_path.name}"
        assert all(int(val) <= 5 for val in max_matches), f"--max-instances exceeds 5 in {script_path.name}"
