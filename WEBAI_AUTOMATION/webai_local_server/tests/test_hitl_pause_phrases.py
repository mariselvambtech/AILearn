"""
TDVC tests for Hybrid HITL Pause Triggering.

Covers:
1. Unit tests for ``hitl_pause_phrases.py`` (``DEFAULT_HITL_PAUSE_PHRASES``,
   ``parse_pause_phrases``, ``matches_pause_phrase``).
2. DB seeding & upsert of ``hitl_pause_phrases`` in
   ``webai_api_server/crud.py`` (``DEFAULT_SYSTEM_SETTINGS``).
3. ``BASE_PROMPT`` LLM fallback rule for pause/wait/hold on/manual login or OTP.
4. ``local_webai_server_guided.handle_client`` wiring:
   - Natural phrases (e.g. "pause for me until i login manually") trigger
     upfront private ``request_help`` before planning.
   - Custom DB phrases via ``runtime_settings["hitl_pause_phrases"]`` (JSON
     array and comma-separated).
   - Graceful fallback to defaults when ``hitl_pause_phrases`` is missing.
   - Backward compatibility with ``"request_help immediately"`` and
     ``"request_help action immediately"``.
   - Non-private tasks remain unaffected by upfront private pause.
   - Guided Mode zero-LLM invariant and 13-tier ``LOCATOR_PRIORITY`` untouched.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, patch

import pytest

from webai_local_server import local_webai_server_guided as srv
from webai_local_server.local_webai_server_guided import (
    BASE_PROMPT,
    LOCATOR_PRIORITY,
    handle_client,
)

EXPECTED_DEFAULT_PAUSE_PHRASES: List[str] = [
    "pause the bot",
    "pause for me",
    "wait for me",
    "login manually",
    "manual login",
    "sign in manually",
    "let me login",
    "request_help immediately",
    "request_help action immediately",
]


class _MockWS:
    """Self-contained mock WebSocket speaking the guided server JSON protocol."""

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
            raise RuntimeError("MockWS ran out of incoming messages")
        return self._incoming.pop(0)

    async def send(self, payload: str) -> None:
        msg = json.loads(payload)
        self.sent_messages.append(msg)
        if msg.get("type") == "command-request":
            cmd_name = str(msg.get("name") or "")
            idx = msg.get("index", 0)
            task_id = msg.get("taskId")
            result = self._command_responses.get(cmd_name, None)
            if callable(result):
                result = result(msg.get("arguments") or {})
            self._incoming.append(
                json.dumps(
                    {
                        "type": "command-response",
                        "taskId": task_id,
                        "index": idx,
                        "result": json.dumps(result) if result is not None else "null",
                    }
                )
            )


def test_parse_pause_phrases_formats_and_offline_fallbacks() -> None:
    """Verify JSON, comma-separated, explicit empty opt-out, and invalid fallback parsing."""
    from webai_local_server.hitl_pause_phrases import (
        DEFAULT_HITL_PAUSE_PHRASES,
        parse_pause_phrases,
    )

    assert list(DEFAULT_HITL_PAUSE_PHRASES) == EXPECTED_DEFAULT_PAUSE_PHRASES

    # JSON array
    assert parse_pause_phrases('["hold for human", "  pause now  ", ""]') == [
        "hold for human",
        "pause now",
    ]
    # Comma-separated
    assert parse_pause_phrases("hold on, wait here , manual step") == [
        "hold on",
        "wait here",
        "manual step",
    ]
    # Sequence input
    assert parse_pause_phrases(("first phrase", "  second phrase ")) == [
        "first phrase",
        "second phrase",
    ]
    # Explicit JSON empty array opt-out
    assert parse_pause_phrases("[]") == []

    # Offline / missing / empty / malformed fall back to defaults
    for raw in (None, "", "   ", ", , ", "[broken json", "{not-a-list}", 123):
        assert parse_pause_phrases(raw) == EXPECTED_DEFAULT_PAUSE_PHRASES


def test_matches_pause_phrase_case_insensitive_and_word_boundary_safe() -> None:
    """Verify phrase matching is case-insensitive, whitespace-tolerant, and boundary-safe."""
    from webai_local_server.hitl_pause_phrases import matches_pause_phrase

    assert matches_pause_phrase("Please PAUSE FOR ME until i login manually") is True
    assert matches_pause_phrase("Open site and wait   for\tme before continuing") is True
    assert matches_pause_phrase("Let me login first.") is True
    assert matches_pause_phrase("Use request_help immediately!") is True
    assert matches_pause_phrase("Trigger the request_help action immediately.") is True

    # Word-boundary guards prevent false positives on substring matches
    assert matches_pause_phrase("Wait for metadata to finish loading") is False
    assert matches_pause_phrase("Await for me on the next page") is False
    assert matches_pause_phrase("Call my_request_help immediately") is False
    assert matches_pause_phrase("Do prelogin manually check") is False
    # Space-separated "log in manually" must not collide with "login manually"
    assert matches_pause_phrase("Log in manually and search") is False

    # Custom phrase with regex metacharacters
    assert matches_pause_phrase("Please pause (now) please", ["pause (now)"]) is True
    assert matches_pause_phrase("", ["pause for me"]) is False
    assert matches_pause_phrase("pause for me", []) is False


def test_default_system_settings_seeds_hitl_pause_phrases(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify DEFAULT_SYSTEM_SETTINGS seeds hitl_pause_phrases and supports upsert."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    api_dir = str(Path(__file__).resolve().parents[2] / "webai_api_server")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'api_import.db'}")
    monkeypatch.syspath_prepend(api_dir)

    import crud
    import database
    import schemas

    by_default_key = {item["key"]: item for item in crud.DEFAULT_SYSTEM_SETTINGS}
    assert "hitl_pause_phrases" in by_default_key
    seeded_default = by_default_key["hitl_pause_phrases"]
    assert seeded_default["category"] in ("hitl", "recording")
    assert json.loads(seeded_default["value"]) == EXPECTED_DEFAULT_PAUSE_PHRASES

    test_engine = create_engine(
        f"sqlite:///{tmp_path / 'seed_test.db'}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    database.Base.metadata.create_all(bind=test_engine)

    try:
        with TestingSession() as db:
            rows = crud.get_or_seed_settings(db)
            row_map = {r.key: r for r in rows}
            assert "hitl_pause_phrases" in row_map
            assert json.loads(row_map["hitl_pause_phrases"].value) == EXPECTED_DEFAULT_PAUSE_PHRASES

            updated = crud.upsert_settings(
                db,
                [
                    schemas.SystemSettingItem(
                        key="hitl_pause_phrases",
                        value=json.dumps(["hold for operator"]),
                        category="hitl",
                    )
                ],
            )
            updated_map = {r.key: r for r in updated}
            assert json.loads(updated_map["hitl_pause_phrases"].value) == ["hold for operator"]
    finally:
        test_engine.dispose()


def test_base_prompt_includes_human_pause_fallback_rule() -> None:
    """Verify BASE_PROMPT instructs the LLM planner to emit request_help on pause/manual requests."""
    lower = BASE_PROMPT.lower()
    assert "request_help" in BASE_PROMPT
    assert "pause" in lower
    assert "wait" in lower
    assert "hold on" in lower
    assert "otp" in lower
    assert "manually" in lower


@pytest.mark.asyncio
async def test_upfront_pause_natural_phrase_precedes_planner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Natural phrase like 'pause for me until i login manually' pauses upfront before planner."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    round_state = {"idx": 0}

    async def _mock_llm(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        round_state["idx"] += 1
        return json.dumps([{"action": "done", "summary": "Account verified"}])

    ws = _MockWS(
        {
            "type": "task-start",
            "taskId": "t-natural-pause",
            "task": "Open https://app.example.test/login and pause for me until i login manually then verify account",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": "https://app.example.test/login",
            "getTitle": "Account",
            "getInteractiveElements": [],
            "executeScript": "Account Ready",
            "request_help": {"status": "resolved", "audio_transcription": "", "telemetry": []},
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        # Deliberately omit hitl_pause_phrases to verify offline/missing fallback
        return_value={"max_llm_rounds": "4", "max_actions_per_round": "4", "hitl_threshold": "2"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm) as llm_mock:
        await handle_client(ws)

    cmd_names = [m["name"] for m in ws.sent_messages if m.get("type") == "command-request"]
    assert cmd_names[0] == "getCurrentUrl"
    assert cmd_names[1] == "request_help"
    req_help_args = next(m["arguments"] for m in ws.sent_messages if m.get("name") == "request_help")
    assert req_help_args.get("private") is True
    # Only called once AFTER request_help resolved
    assert llm_mock.call_count == 1
    assert ws.sent_messages[-1]["type"] == "task-complete"
    assert ws.sent_messages[-1]["success"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw_setting,task_phrase",
    [
        ('["hold for human", "stop at gate"]', "hold for human"),
        ("wait at checkpoint, hold for operator", "hold for operator"),
    ],
)
async def test_custom_db_pause_phrases_from_runtime_settings(
    monkeypatch: pytest.MonkeyPatch,
    raw_setting: str,
    task_phrase: str,
) -> None:
    """Custom hitl_pause_phrases from runtime_settings trigger upfront private pause."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)

    ws = _MockWS(
        {
            "type": "task-start",
            "taskId": "t-custom-db-pause",
            "task": f"Open https://app.example.test/portal and {task_phrase} to sign in",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": "https://app.example.test/portal",
            "request_help": {"status": "cancelled"},
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "3", "hitl_pause_phrases": raw_setting},
    ), patch.object(srv, "llm_plan_chat", new=AsyncMock(return_value="[]")) as llm_mock:
        await handle_client(ws)

    llm_mock.assert_not_awaited()
    cmd_names = [m["name"] for m in ws.sent_messages if m.get("type") == "command-request"]
    assert cmd_names == ["getCurrentUrl", "request_help"]
    assert ws.sent_messages[-1]["success"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "legacy_phrase",
    ["request_help immediately", "request_help action immediately"],
)
async def test_backward_compat_request_help_immediately_phrases(
    monkeypatch: pytest.MonkeyPatch,
    legacy_phrase: str,
) -> None:
    """Legacy 'request_help [action] immediately' phrases remain supported upfront."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)

    ws = _MockWS(
        {
            "type": "task-start",
            "taskId": "t-legacy-pause",
            "task": f"Open https://app.example.test/login and use {legacy_phrase} for login",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": "https://app.example.test/login",
            "request_help": {"status": "cancelled"},
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "2"},
    ), patch.object(srv, "llm_plan_chat", new=AsyncMock(return_value="[]")) as llm_mock:
        await handle_client(ws)

    llm_mock.assert_not_awaited()
    cmd_names = [m["name"] for m in ws.sent_messages if m.get("type") == "command-request"]
    assert cmd_names == ["getCurrentUrl", "request_help"]
    assert ws.sent_messages[-1]["success"] is False


@pytest.mark.asyncio
async def test_non_private_task_unaffected_by_upfront_pause(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-private tasks containing pause phrases must NOT trigger upfront private request_help."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)

    async def _mock_llm(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        return json.dumps([{"action": "done", "summary": "Completed without private pause"}])

    ws = _MockWS(
        {
            "type": "task-start",
            "taskId": "t-non-private",
            "task": "Open https://example.test/catalog and wait for me before reading prices",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": "https://example.test/catalog",
            "getTitle": "Catalog",
            "getInteractiveElements": [],
            "executeScript": "Price: $10",
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm) as llm_mock:
        await handle_client(ws)

    cmd_names = [m["name"] for m in ws.sent_messages if m.get("type") == "command-request"]
    assert "request_help" not in cmd_names
    assert llm_mock.call_count == 1
    assert ws.sent_messages[-1]["success"] is True


@pytest.mark.asyncio
async def test_guided_mode_and_locator_priority_untouched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guided Mode zero-LLM invariant and 13-tier LOCATOR_PRIORITY stay untouched."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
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

    llm_mock = AsyncMock()
    ws_guided = _MockWS(
        {
            "type": "task-start",
            "taskId": "t-guided-pause-invariant",
            "task": "Open https://app.example.test/login and pause for me until i login manually",
            "snapshot": {"screenshot": None},
            "options": {
                "recorded_steps": [
                    {"action": "navigate", "url": "https://app.example.test/login"},
                    {
                        "action": "click",
                        "name": "Continue",
                        "locators": [
                            {"type": "xpath", "value": "//button"},
                            {"type": "text", "value": "Continue"},
                            {"type": "test-id", "value": "continue-btn"},
                        ],
                    },
                ]
            },
        },
        {
            "navigate": True,
            "getCurrentUrl": "https://app.example.test/login",
            "getTitle": "Login",
            "getInteractiveElements": [],
            "clickWithFallback": True,
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "3"},
    ), patch.object(srv, "llm_plan_chat", llm_mock):
        await handle_client(ws_guided)

    llm_mock.assert_not_awaited()
    cmd_names = [m["name"] for m in ws_guided.sent_messages if m.get("type") == "command-request"]
    assert "request_help" not in cmd_names
    click_cmds = [m for m in ws_guided.sent_messages if m.get("name") == "clickWithFallback"]
    assert len(click_cmds) == 1
    assert [loc["type"] for loc in click_cmds[0]["arguments"]["locators"]] == [
        "test-id",
        "text",
        "xpath",
    ]
    assert ws_guided.sent_messages[-1]["success"] is True


@pytest.mark.asyncio
async def test_upfront_pause_skips_about_blank_until_site_loads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When prompt omits https:// and starts on about:blank, pause waits until target URL loads."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    browser_state: Dict[str, Any] = {
        "url": "about:blank",
        "request_help_urls": [],
    }
    llm_prompts: List[str] = []

    async def _mock_llm(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        llm_prompts.append(user)
        if len(llm_prompts) == 1:
            return json.dumps([{"action": "goto", "url": "https://flipkart.com/"}])
        return json.dumps([{"action": "done", "summary": "Finished after login"}])

    def _on_navigate(args: Dict[str, Any]) -> bool:
        browser_state["url"] = str(args.get("url") or browser_state["url"])
        return True

    def _on_request_help(args: Dict[str, Any]) -> Dict[str, Any]:
        browser_state["request_help_urls"].append(browser_state["url"])
        return {"status": "resolved", "audio_transcription": "", "telemetry": []}

    ws = _MockWS(
        {
            "type": "task-start",
            "taskId": "t-about-blank-guard",
            "task": "Open flipkart.com and pause for me until i login manually",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": lambda _args: browser_state["url"],
            "getTitle": lambda _args: "" if browser_state["url"] == "about:blank" else "Flipkart",
            "getInteractiveElements": [],
            "getAriaSnapshot": lambda _args: "" if browser_state["url"] == "about:blank" else "- main: Login",
            "executeScript": "",
            "navigate": _on_navigate,
            "validatePage": True,
            "request_help": _on_request_help,
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "4", "max_actions_per_round": "4"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm):
        await handle_client(ws)

    cmd_names = [m["name"] for m in ws.sent_messages if m.get("type") == "command-request"]
    assert "navigate" in cmd_names
    assert "request_help" in cmd_names
    # 1. Upfront pause must NOT fire while url == "about:blank"
    assert browser_state["request_help_urls"] == ["https://flipkart.com/"]
    assert cmd_names.index("navigate") < cmd_names.index("request_help")
    # 2. Once url changes to https://flipkart.com/, upfront pause fires immediately before planning
    req_idx = cmd_names.index("request_help")
    assert cmd_names[req_idx - 1] == "getCurrentUrl"
    assert len(llm_prompts) == 2
    assert "about:blank" in llm_prompts[0]
    assert "COMPLETED INTERVENTIONS:" in llm_prompts[1]
    assert ws.sent_messages[-1]["type"] == "task-complete"
    assert ws.sent_messages[-1]["success"] is True

