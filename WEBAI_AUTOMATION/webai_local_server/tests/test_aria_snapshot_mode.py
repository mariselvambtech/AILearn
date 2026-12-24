import json
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, patch

import pytest

from webai_local_server import local_webai_server_guided as srv
from webai_local_server.local_webai_server_guided import (
    LOCATOR_PRIORITY,
    _compact_context,
    _format_aria_snapshot_context,
    build_aria_freeform_context,
    build_system_prompt,
    handle_client,
    is_aria_snapshot_mode,
)


class _MockWebSocket:
    """Minimal mocked WebSocket speaking the local_webai_server_guided JSON protocol."""

    def __init__(
        self,
        start_msg: Dict[str, Any],
        command_responses: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.path = "/?key=test"
        self._incoming: List[str] = [json.dumps(start_msg)]
        self._command_responses = dict(command_responses or {})
        self.sent_messages: List[Dict[str, Any]] = []

    async def recv(self) -> str:
        if not self._incoming:
            raise RuntimeError("MockWebSocket ran out of incoming messages")
        return self._incoming.pop(0)

    async def send(self, payload: str) -> None:
        msg = json.loads(payload)
        self.sent_messages.append(msg)
        if msg.get("type") == "command-request":
            cmd_name = msg.get("name", "")
            idx = msg.get("index", 0)
            task_id = msg.get("taskId")
            result = self._command_responses.get(cmd_name, None)
            if callable(result):
                result = result(msg.get("arguments") or {})
            resp = {
                "type": "command-response",
                "taskId": task_id,
                "index": idx,
                "result": json.dumps(result) if result is not None else "null",
            }
            self._incoming.append(json.dumps(resp))


def test_aria_snapshot_mode_default_off_and_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default mode is OFF; explicit options or env var opt-in activates aria_snapshot mode."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    assert is_aria_snapshot_mode() is False
    assert is_aria_snapshot_mode({}) is False
    assert is_aria_snapshot_mode({"planning_mode": "freeform"}) is False

    # Opt-in via request options
    assert is_aria_snapshot_mode({"aria_snapshot_mode": True}) is True
    assert is_aria_snapshot_mode({"aria_snapshot_mode": "true"}) is True
    assert is_aria_snapshot_mode({"planning_mode": "aria_snapshot"}) is True
    assert is_aria_snapshot_mode({"mode": "aria_snapshot"}) is True

    # Opt-in via environment variable
    monkeypatch.setenv("WEBAI_ARIA_SNAPSHOT_MODE", "1")
    assert is_aria_snapshot_mode() is True
    assert is_aria_snapshot_mode({}) is True

    # Explicit option False overrides env var
    assert is_aria_snapshot_mode({"aria_snapshot_mode": False}) is False
    assert is_aria_snapshot_mode({"aria_snapshot_mode": "off"}) is False


def test_default_off_preserves_legacy_prompt_and_13_tier_locator_priority() -> None:
    """All 13 tiers of LOCATOR_PRIORITY and default build_system_prompt remain untouched."""
    expected_tiers = {
        "test-id": 0,
        "id": 1,
        "name": 2,
        "href": 3,
        "placeholder": 4,
        "alt": 5,
        "aria-label": 6,
        "title": 7,
        "label": 8,
        "css": 9,
        "role": 10,
        "text": 11,
        "xpath": 12,
    }
    assert LOCATOR_PRIORITY == expected_tiers
    assert len(LOCATOR_PRIORITY) == 13

    legacy_default = build_system_prompt("Search for Python", {"task_type": "search"})
    explicit_off = build_system_prompt(
        "Search for Python", {"task_type": "search"}, aria_snapshot_mode=False
    )
    assert legacy_default == explicit_off
    assert "ARIA SNAPSHOT MODE:" not in legacy_default


def test_opt_in_injects_bounded_aria_snapshot_context() -> None:
    """Opt-in formats YAML/dict aria snapshots within max_chars and updates system prompt."""
    yaml_tree = (
        '- document:\n'
        '  - heading "Welcome" [level=1]\n'
        '  - button "Submit Order"\n'
    )
    formatted = _format_aria_snapshot_context(
        yaml_tree, url="https://example.com", title="Home", max_chars=500
    )
    assert "URL: https://example.com" in formatted
    assert "TITLE: Home" in formatted
    assert "ARIA SNAPSHOT (accessibility tree):" in formatted
    assert 'button "Submit Order"' in formatted

    # Dict/JSON aria snapshot also supported and bounded
    large_dict = {"role": "WebArea", "children": [{"role": "button", "name": f"Btn {i}"} for i in range(100)]}
    bounded = _format_aria_snapshot_context(
        large_dict, url="https://example.com", title="Big", max_chars=180
    )
    assert "ARIA SNAPSHOT (accessibility tree):" in bounded
    snapshot_body = bounded.split("ARIA SNAPSHOT (accessibility tree):\n", 1)[1]
    assert len(snapshot_body) <= 180
    assert snapshot_body.endswith("... [truncated]")

    aria_prompt = build_system_prompt(
        "Click Submit Order", {"task_type": "navigation"}, aria_snapshot_mode=True
    )
    assert "ARIA SNAPSHOT MODE:" in aria_prompt
    assert "by='role'" in aria_prompt


def test_graceful_fallback_when_snapshot_missing_or_malformed() -> None:
    """Missing, empty, or malformed aria_snapshot gracefully falls back to _compact_context."""
    elements = [
        {"container": "main", "tag": "button", "role": "button", "text": "Continue", "ariaLabel": "Continue"}
    ]
    expected_legacy = _compact_context("https://example.com", "Fallback", elements)

    assert build_aria_freeform_context("https://example.com", "Fallback", elements, None) == expected_legacy
    assert build_aria_freeform_context("https://example.com", "Fallback", elements, "   ") == expected_legacy
    assert build_aria_freeform_context("https://example.com", "Fallback", elements, {}) == expected_legacy
    assert build_aria_freeform_context("https://example.com", "Fallback", elements, {"bad": object()}) == expected_legacy
    assert build_aria_freeform_context("https://example.com", "Fallback", elements, 12345) == expected_legacy


@pytest.mark.asyncio
async def test_handle_client_freeform_default_off_vs_opt_in_and_guided_untouched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify handle_client freeform default OFF vs opt-in ON, and guided mode untouched."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)

    async def _fake_fetch_settings() -> Dict[str, str]:
        return {"max_llm_rounds": "2", "max_actions_per_round": "2", "hitl_threshold": "2"}

    elements = [
        {"container": "main", "tag": "button", "role": "button", "text": "Go", "ariaLabel": "Go"}
    ]
    cmd_responses = {
        "getCurrentUrl": "https://example.com/start",
        "getTitle": "Example Start",
        "getInteractiveElements": elements,
    }

    # 1) Default OFF freeform run uses _compact_context ("VISIBLE INTERACTIVE ELEMENTS")
    captured_off: List[Dict[str, str]] = []

    async def _mock_llm_off(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        captured_off.append({"system": system, "user": user})
        return json.dumps([{"action": "done", "summary": "Completed legacy"}])

    ws_off = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-off",
            "task": "Click Go on https://example.com/start",
            "snapshot": {"screenshot": None, "aria_snapshot": '- button "Go"'},
            "options": {},
        },
        cmd_responses,
    )
    with patch.object(srv, "fetch_runtime_settings", return_value={"max_llm_rounds": "2", "max_actions_per_round": "2", "hitl_threshold": "2"}), \
         patch.object(srv, "llm_plan_chat", side_effect=_mock_llm_off):
        await handle_client(ws_off)

    assert len(captured_off) == 1
    assert "VISIBLE INTERACTIVE ELEMENTS (partial):" in captured_off[0]["user"]
    assert "ARIA SNAPSHOT (accessibility tree):" not in captured_off[0]["user"]
    assert "ARIA SNAPSHOT MODE:" not in captured_off[0]["system"]

    # 2) Opt-in ON freeform run injects bounded ARIA SNAPSHOT context
    captured_on: List[Dict[str, str]] = []

    async def _mock_llm_on(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        captured_on.append({"system": system, "user": user})
        return json.dumps([{"action": "done", "summary": "Completed aria"}])

    ws_on = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-on",
            "task": "Click Go on https://example.com/start",
            "snapshot": {"screenshot": None, "aria_snapshot": '- main:\n  - button "Go"'},
            "options": {"aria_snapshot_mode": True},
        },
        cmd_responses,
    )
    with patch.object(srv, "fetch_runtime_settings", return_value={"max_llm_rounds": "2", "max_actions_per_round": "2", "hitl_threshold": "2"}), \
         patch.object(srv, "llm_plan_chat", side_effect=_mock_llm_on):
        await handle_client(ws_on)

    assert len(captured_on) == 1
    assert "ARIA SNAPSHOT (accessibility tree):" in captured_on[0]["user"]
    assert 'button "Go"' in captured_on[0]["user"]
    assert "ARIA SNAPSHOT MODE:" in captured_on[0]["system"]

    # 3) Guided mode with recorded_steps + locators still uses 13-tier LOCATOR_PRIORITY and 0 LLM calls
    llm_guided_mock = AsyncMock()
    ws_guided = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-guided",
            "task": "Click Go",
            "snapshot": {"screenshot": None, "aria_snapshot": '- button "Go"'},
            "options": {
                "aria_snapshot_mode": True,
                "recorded_steps": [
                    {
                        "action": "click",
                        "name": "Go",
                        "locators": [
                            {"type": "xpath", "value": "//button"},
                            {"type": "test-id", "value": "go-btn"},
                        ],
                    }
                ],
            },
        },
        {**cmd_responses, "clickWithFallback": True},
    )
    with patch.object(srv, "fetch_runtime_settings", return_value={"max_llm_rounds": "2", "max_actions_per_round": "2", "hitl_threshold": "2"}), \
         patch.object(srv, "llm_plan_chat", llm_guided_mock):
        await handle_client(ws_guided)

    llm_guided_mock.assert_not_awaited()
    click_cmds = [m for m in ws_guided.sent_messages if m.get("name") == "clickWithFallback"]
    assert len(click_cmds) == 1
    sent_locs = click_cmds[0]["arguments"]["locators"]
    assert [loc["type"] for loc in sent_locs] == ["test-id", "xpath"]


@pytest.mark.asyncio
async def test_handle_client_aria_live_executescript_and_malformed_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify live executeScript ARIA capture when snapshot omits aria_snapshot, and fallback on error."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    elements = [
        {"container": "main", "tag": "button", "role": "button", "text": "Save", "ariaLabel": "Save"}
    ]

    # Case A: live executeScript returns valid ARIA tree
    captured_live: List[str] = []

    async def _mock_llm_live(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        captured_live.append(user)
        return json.dumps([{"action": "done", "summary": "Live ok"}])

    ws_live = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-live",
            "task": "Click Save",
            "snapshot": {"screenshot": None},
            "options": {"planning_mode": "aria_snapshot"},
        },
        {
            "getCurrentUrl": "https://example.com/form",
            "getTitle": "Form",
            "getInteractiveElements": elements,
            "executeScript": '- main:\n  - button "Save"',
        },
    )
    with patch.object(srv, "fetch_runtime_settings", return_value={"max_llm_rounds": "2", "max_actions_per_round": "2", "hitl_threshold": "2"}), \
         patch.object(srv, "llm_plan_chat", side_effect=_mock_llm_live):
        await handle_client(ws_live)

    assert len(captured_live) == 1
    assert "ARIA SNAPSHOT (accessibility tree):" in captured_live[0]
    assert 'button "Save"' in captured_live[0]

    # Case B: executeScript returns error payload -> graceful fallback to _compact_context
    captured_fb: List[str] = []

    async def _mock_llm_fb(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        captured_fb.append(user)
        return json.dumps([{"action": "done", "summary": "Fallback ok"}])

    ws_fb = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-fb",
            "task": "Click Save",
            "snapshot": {"screenshot": None},
            "options": {"aria_snapshot_mode": True},
        },
        {
            "getCurrentUrl": "https://example.com/form",
            "getTitle": "Form",
            "getInteractiveElements": elements,
            "executeScript": {"error": "Eval blocked"},
        },
    )
    with patch.object(srv, "fetch_runtime_settings", return_value={"max_llm_rounds": "2", "max_actions_per_round": "2", "hitl_threshold": "2"}), \
         patch.object(srv, "llm_plan_chat", side_effect=_mock_llm_fb):
        await handle_client(ws_fb)

    assert len(captured_fb) == 1
    assert "VISIBLE INTERACTIVE ELEMENTS (partial):" in captured_fb[0]
    assert "ARIA SNAPSHOT (accessibility tree):" not in captured_fb[0]
