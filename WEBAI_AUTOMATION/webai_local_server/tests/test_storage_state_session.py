"""
TDVC test suite for Playwright session ``storage_state.json`` save/restore support
in ``webai_playwright.job_recorder`` and ``webai_playwright.skill_executor``.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

PLAYWRIGHT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../webai_playwright_python"))
if PLAYWRIGHT_ROOT not in sys.path:
    sys.path.insert(0, PLAYWRIGHT_ROOT)


class FakeBrowser:
    """Mock Playwright Browser capturing ``new_context`` kwargs."""

    def __init__(self, context_factory: Optional[Any] = None) -> None:
        self.calls: List[Dict[str, Any]] = []
        self._context_factory = context_factory

    async def new_context(self, **kwargs: Any) -> Any:
        """Record kwargs passed to ``new_context`` and return a mock context."""
        self.calls.append(dict(kwargs))
        if self._context_factory is not None:
            return self._context_factory(kwargs)
        return FakeContext()


class FakeContext:
    """Mock Playwright BrowserContext tracking ``storage_state`` and ``close`` order."""

    def __init__(
        self,
        state_payload: Optional[Dict[str, Any]] = None,
        raise_on_save: Optional[Exception] = None,
    ) -> None:
        self.events: List[str] = []
        self.closed: bool = False
        self.state_payload: Dict[str, Any] = state_payload or {
            "cookies": [{"name": "sid", "value": "abc123", "domain": "example.com", "path": "/"}],
            "origins": [],
        }
        self.raise_on_save = raise_on_save
        self.saved_paths: List[str] = []

    async def new_page(self) -> "FakePage":
        """Create a mock page bound to this context."""
        return FakePage(context=self)

    async def storage_state(self, path: Optional[str] = None) -> Dict[str, Any]:
        """Persist or return mock storage state; fail if called after ``close()``."""
        if self.closed:
            raise RuntimeError("Target page, context or browser has been closed")
        self.events.append("storage_state")
        if self.raise_on_save is not None:
            raise self.raise_on_save
        if path is not None:
            self.saved_paths.append(str(path))
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(json.dumps(self.state_payload), encoding="utf-8")
        return dict(self.state_payload)

    async def close(self) -> None:
        """Mark context closed."""
        self.events.append("close")
        self.closed = True


class FakePage:
    """Minimal mock Playwright Page with context reference."""

    def __init__(self, context: Optional[FakeContext] = None) -> None:
        self.context = context
        self.url = "https://example.com/dashboard"
        self.video = None

    async def goto(self, url: str, **_kwargs: Any) -> None:
        """Record navigation target URL."""
        self.url = url

    async def screenshot(self, path: str, **_kwargs: Any) -> None:
        """Write dummy PNG bytes."""
        Path(path).write_bytes(b"PNG")


def _clear_storage_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "WEBAI_STORAGE_STATE_PATH",
        "WEBAI_STORAGE_STATE_SESSION",
        "WEBAI_STORAGE_STATE_SAVE",
    ):
        monkeypatch.delenv(var, raising=False)


def test_default_opt_in_off_preserves_legacy_new_context_kwargs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Without explicit opt-in, new_context receives exact legacy kwargs and nothing is saved."""
    from webai_playwright.job_recorder import (
        create_recorded_context,
        finalize_job_recording,
        resolve_storage_state_config,
    )

    _clear_storage_env(monkeypatch)
    cfg = resolve_storage_state_config(client_dir=tmp_path)
    assert cfg["enabled"] is False
    assert cfg["save_enabled"] is False
    assert cfg["path"] is None

    browser = FakeBrowser()
    ctx = asyncio.run(create_recorded_context(browser, "off", client_dir=tmp_path))
    assert browser.calls == [{}]

    page = asyncio.run(ctx.new_page())
    asyncio.run(
        finalize_job_recording(
            context=ctx,
            page=page,
            recording_mode="off",
            run_id=1,
            execution_id=None,
            success=True,
            client_dir=tmp_path,
        )
    )
    assert ctx.events == ["close"]
    assert not (tmp_path / "sessions").exists()


def test_resolve_storage_state_config_session_slug_and_traversal_safety(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Session names sanitize path traversal and stay confined under <client_dir>/sessions/."""
    from webai_playwright.job_recorder import resolve_storage_state_config

    _clear_storage_env(monkeypatch)
    monkeypatch.setenv("WEBAI_STORAGE_STATE_SESSION", "../../etc/passwd?daily")
    monkeypatch.setenv("WEBAI_STORAGE_STATE_SAVE", "true")

    cfg = resolve_storage_state_config(client_dir=tmp_path)
    assert cfg["enabled"] is True
    assert cfg["save_enabled"] is True
    resolved_path = Path(cfg["path"])
    sessions_root = (tmp_path / "sessions").resolve()
    assert sessions_root in resolved_path.resolve().parents
    assert resolved_path.name == "storage_state.json"
    assert ".." not in resolved_path.parts


def test_load_valid_storage_state_handles_missing_and_corrupt_json(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Missing, directory, empty, invalid-JSON, or non-dict storage_state.json degrades safely."""
    from webai_playwright.job_recorder import (
        create_recorded_context,
        load_valid_storage_state_path,
    )

    _clear_storage_env(monkeypatch)

    missing = tmp_path / "missing.json"
    assert load_valid_storage_state_path(missing) is None

    dir_path = tmp_path / "a_dir"
    dir_path.mkdir()
    assert load_valid_storage_state_path(dir_path) is None

    empty_file = tmp_path / "empty.json"
    empty_file.write_text("   ", encoding="utf-8")
    assert load_valid_storage_state_path(empty_file) is None

    corrupt_file = tmp_path / "corrupt.json"
    corrupt_file.write_text("{bad json", encoding="utf-8")
    assert load_valid_storage_state_path(corrupt_file) is None

    list_json = tmp_path / "list.json"
    list_json.write_text("[1, 2, 3]", encoding="utf-8")
    assert load_valid_storage_state_path(list_json) is None

    monkeypatch.setenv("WEBAI_STORAGE_STATE_PATH", str(corrupt_file))
    browser = FakeBrowser()
    asyncio.run(create_recorded_context(browser, "off", client_dir=tmp_path))
    assert browser.calls == [{}]


def test_create_recorded_context_loads_valid_storage_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Valid storage_state.json is passed to browser.new_context alongside recording kwargs."""
    from webai_playwright.job_recorder import create_recorded_context

    _clear_storage_env(monkeypatch)
    state_file = tmp_path / "sessions" / "erp_login" / "storage_state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps({"cookies": [{"name": "auth", "value": "ok"}], "origins": []}),
        encoding="utf-8",
    )

    monkeypatch.setenv("WEBAI_STORAGE_STATE_SESSION", "erp_login")
    browser = FakeBrowser()

    asyncio.run(create_recorded_context(browser, "failed_only", client_dir=tmp_path))
    assert len(browser.calls) == 1
    assert browser.calls[0]["storage_state"] == str(state_file)
    assert "record_video_dir" in browser.calls[0]


def test_finalize_job_recording_saves_storage_state_before_close_only_on_success(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Persists storage_state before context.close() on success; leaves prior state intact on failure."""
    from webai_playwright.job_recorder import (
        finalize_job_recording,
        prune_expired_recordings,
        save_context_storage_state,
    )

    _clear_storage_env(monkeypatch)
    state_file = tmp_path / "sessions" / "sched_1" / "storage_state.json"

    # Success run saves storage_state BEFORE close
    ctx_ok = FakeContext(state_payload={"cookies": [{"name": "s", "value": "fresh"}], "origins": []})
    page_ok = FakePage(context=ctx_ok)
    monkeypatch.setenv("WEBAI_STORAGE_STATE_SESSION", "sched_1")
    monkeypatch.setenv("WEBAI_STORAGE_STATE_SAVE", "1")

    asyncio.run(
        finalize_job_recording(
            context=ctx_ok,
            page=page_ok,
            recording_mode="off",
            run_id=501,
            execution_id=10,
            success=True,
            client_dir=tmp_path,
        )
    )
    assert ctx_ok.events == ["storage_state", "close"]
    assert state_file.exists()
    assert json.loads(state_file.read_text(encoding="utf-8"))["cookies"][0]["value"] == "fresh"

    # Failure run must NOT overwrite valid saved state
    ctx_fail = FakeContext(state_payload={"cookies": [], "origins": []})
    page_fail = FakePage(context=ctx_fail)
    asyncio.run(
        finalize_job_recording(
            context=ctx_fail,
            page=page_fail,
            recording_mode="off",
            run_id=502,
            execution_id=11,
            success=False,
            client_dir=tmp_path,
        )
    )
    assert ctx_fail.events == ["close"]
    assert json.loads(state_file.read_text(encoding="utf-8"))["cookies"][0]["value"] == "fresh"

    # Save errors degrade gracefully without crashing
    ctx_err = FakeContext(raise_on_save=RuntimeError("save boom"))
    assert asyncio.run(save_context_storage_state(ctx_err, state_file)) is None
    assert json.loads(state_file.read_text(encoding="utf-8"))["cookies"][0]["value"] == "fresh"

    # Recording retention pruning never deletes sessions/storage_state.json
    prune_expired_recordings(tmp_path, retention_days=1)
    assert state_file.exists()


def test_skill_executor_create_context_and_save_session_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """SkillExecutor.create_context restores valid state and execute_skill persists updated state."""
    from webai_playwright.skill_executor import SkillExecutor

    _clear_storage_env(monkeypatch)
    state_file = tmp_path / "sessions" / "portal" / "storage_state.json"

    recipe = {
        "skill_name": "Portal Check",
        "description": "Navigate and verify",
        "trigger_phrases": ["portal check"],
        "parameters_schema": {},
        "parameterized_steps": [
            {"action": "goto", "url": "https://example.com/portal", "name": "open_portal"},
        ],
    }
    executor = SkillExecutor(recipe)

    # First run: no existing storage_state.json -> omitted from new_context, saved after execute_skill
    ctx1 = FakeContext(state_payload={"cookies": [{"name": "tok", "value": "v1"}], "origins": []})
    browser1 = FakeBrowser(context_factory=lambda _kw: ctx1)

    created_ctx1 = asyncio.run(executor.create_context(browser1, storage_state_path=state_file))
    assert browser1.calls == [{}]
    page1 = asyncio.run(created_ctx1.new_page())

    res1 = asyncio.run(
        executor.execute_skill(
            page1,
            storage_state_path=state_file,
            save_storage_state=True,
        )
    )
    assert res1["status"] == "success"
    assert res1["steps_executed"] == 1
    assert state_file.exists()
    assert json.loads(state_file.read_text(encoding="utf-8"))["cookies"][0]["value"] == "v1"

    # Second run: valid storage_state.json exists -> passed into browser.new_context
    ctx2 = FakeContext()
    browser2 = FakeBrowser(context_factory=lambda _kw: ctx2)
    asyncio.run(executor.create_context(browser2, storage_state_path=state_file))
    assert browser2.calls == [{"storage_state": str(state_file)}]

    # Default execute_skill without save opt-in leaves state untouched
    ctx3 = FakeContext(state_payload={"cookies": [], "origins": []})
    page3 = asyncio.run(ctx3.new_page())
    res3 = asyncio.run(executor.execute_skill(page3))
    assert res3["status"] == "success"
    assert ctx3.events == []
    assert json.loads(state_file.read_text(encoding="utf-8"))["cookies"][0]["value"] == "v1"
