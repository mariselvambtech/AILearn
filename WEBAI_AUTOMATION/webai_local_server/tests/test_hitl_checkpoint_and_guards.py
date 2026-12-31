import asyncio
import json
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, patch

import pytest

from webai_local_server import local_webai_server_guided as srv
from webai_local_server.local_webai_server_guided import LOCATOR_PRIORITY, handle_client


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


def test_normalize_url_for_guard_and_format_completed_interventions() -> None:
    """Verify URL normalization and completed interventions checkpoint formatting."""
    from webai_local_server.local_webai_server_guided import (
        _format_completed_interventions,
        _normalize_url_for_guard,
    )

    assert _normalize_url_for_guard("HTTPS://Example.COM/login/") == "https://example.com/login"
    assert _normalize_url_for_guard("  https://example.com/login  ") == "https://example.com/login"
    assert _normalize_url_for_guard("https://example.com/") == "https://example.com"
    assert _normalize_url_for_guard("https://example.com") == "https://example.com"
    assert _normalize_url_for_guard("") == ""
    assert _normalize_url_for_guard(None) == ""  # type: ignore[arg-type]

    assert _format_completed_interventions([]) == ""
    formatted = _format_completed_interventions([
        {
            "url": "https://app.example.test/login",
            "reason": "Login required",
            "guidance": "Signed in with SSO",
            "resolved_actions": [{"action": "click", "name": "SSO"}],
        },
        {
            "url": "https://app.example.test/otp",
            "reason": "OTP verification",
            "guidance": "Entered 6-digit code",
            "resolved_actions": [],
        },
    ])
    assert "COMPLETED INTERVENTIONS:" in formatted
    assert "https://app.example.test/login" in formatted
    assert "Signed in with SSO" in formatted
    assert "https://app.example.test/otp" in formatted
    assert "Entered 6-digit code" in formatted


@pytest.mark.asyncio
async def test_hitl_checkpoint_preserves_observations_and_replaces_system_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After request_help resolves, prompt gets COMPLETED INTERVENTIONS: and keeps prior observations."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    prompts: List[str] = []
    round_state = {"idx": 0}

    async def _mock_llm(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        prompts.append(user)
        idx = round_state["idx"]
        round_state["idx"] += 1
        if idx == 0:
            return json.dumps([
                {"action": "set_var", "key": "marker_obs", "value": "preserve_me"},
                {"action": "request_help", "message": "Please complete login"},
            ])
        return json.dumps([{"action": "done", "summary": "Finished after login"}])

    ws = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-checkpoint-obs",
            "task": "Log in and finish on https://app.example.test/login",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": "https://app.example.test/login",
            "getTitle": "Sign In",
            "getInteractiveElements": [{"tag": "button", "role": "button", "text": "Continue"}],
            "executeScript": "Welcome back",
            "request_help": {
                "status": "resolved",
                "audio_transcription": "I entered the credentials",
                "telemetry": [{"action": "click", "name": "Login"}],
            },
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "4", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm), patch(
        "webai_playwright.hitl_memory_store.save_hitl_memory", return_value=True
    ):
        await handle_client(ws)

    assert len(prompts) == 2
    assert "COMPLETED INTERVENTIONS:" in prompts[1]
    assert "https://app.example.test/login" in prompts[1]
    assert "I entered the credentials" in prompts[1]
    assert "SYSTEM OVERRIDE:" not in prompts[1]
    assert "Stored session variable 'marker_obs'" in prompts[1]

    complete_msgs = [m for m in ws.sent_messages if m.get("type") == "task-complete"]
    assert len(complete_msgs) == 1
    assert complete_msgs[0]["success"] is True


@pytest.mark.asyncio
async def test_consecutive_action_failures_hitl_appends_checkpoint_and_preserves_observations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Consecutive failure HITL appends to completed_interventions without SYSTEM OVERRIDE overwrite."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    prompts: List[str] = []
    round_state = {"idx": 0}

    async def _mock_llm(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        prompts.append(user)
        idx = round_state["idx"]
        round_state["idx"] += 1
        if idx == 0:
            return json.dumps([
                {"action": "set_var", "key": "kept_key", "value": "kept_val"},
                {"action": "click", "target": {"by": "text", "text": "Blocked Button"}},
            ])
        return json.dumps([{"action": "done", "summary": "Recovered"}])

    ws = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-hitl-fail",
            "task": "Click blocked button on https://app.example.test/form",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": "https://app.example.test/form",
            "getTitle": "Form",
            "getInteractiveElements": [],
            "executeScript": "Form body",
            "clickByText": {"error": "Element intercepted by CAPTCHA"},
            "request_human_intervention": {
                "audio_transcription": "Solved CAPTCHA manually",
                "telemetry": [{"action": "click", "name": "Verify"}],
            },
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "4", "max_actions_per_round": "5", "hitl_threshold": "1"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm), patch(
        "webai_playwright.hitl_memory_store.lookup_hitl_memory", return_value=[]
    ), patch(
        "webai_playwright.hitl_memory_store.save_hitl_memory", return_value=True
    ):
        await handle_client(ws)

    assert len(prompts) == 2
    assert "COMPLETED INTERVENTIONS:" in prompts[1]
    assert "Solved CAPTCHA manually" in prompts[1]
    assert "SYSTEM OVERRIDE:" not in prompts[1]
    assert "Stored session variable 'kept_key'" in prompts[1]


@pytest.mark.asyncio
async def test_duplicate_request_help_guard_blocks_immediate_repeat_same_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Duplicate request_help on same normalized URL with actions_since_last_hitl == 0 is skipped."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    prompts: List[str] = []
    round_state = {"idx": 0}
    urls = [
        "https://app.example.test/login",
        "https://APP.EXAMPLE.TEST/login/",
        "https://app.example.test/login",
    ]

    async def _mock_llm(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        prompts.append(user)
        idx = round_state["idx"]
        round_state["idx"] += 1
        if idx == 0:
            return json.dumps([{"action": "request_help", "message": "Please log in"}])
        if idx == 1:
            # Non-mutating set_var must NOT reset/increment actions_since_last_hitl,
            # so duplicate request_help on same normalized URL must be blocked.
            return json.dumps([
                {"action": "set_var", "key": "tmp", "value": "1"},
                {"action": "request_help", "message": "Please log in again"},
            ])
        return json.dumps([
            {"action": "click", "target": {"by": "text", "text": "Continue"}},
            {"action": "done", "summary": "Proceeded directly"},
        ])

    ws = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-dup-help",
            "task": "Log in and continue on https://app.example.test/login",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": lambda _args: urls.pop(0) if urls else "https://app.example.test/login",
            "getTitle": "Login",
            "getInteractiveElements": [{"tag": "button", "role": "button", "text": "Continue"}],
            "executeScript": "Continue button visible",
            "request_help": {
                "status": "resolved",
                "audio_transcription": "Logged in",
                "telemetry": [],
            },
            "clickByText": True,
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "5", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm), patch(
        "webai_playwright.hitl_memory_store.save_hitl_memory", return_value=True
    ):
        await handle_client(ws)

    help_cmds = [m for m in ws.sent_messages if m.get("name") == "request_help"]
    assert len(help_cmds) == 1

    assert len(prompts) == 3
    assert "already resolved" in prompts[2].lower()
    assert "do not call request_help again" in prompts[2].lower()

    click_cmds = [m for m in ws.sent_messages if m.get("name") == "clickByText"]
    assert len(click_cmds) == 1


@pytest.mark.asyncio
async def test_multi_pause_hitl_allowed_after_actions_or_new_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Multiple distinct HITL pauses are allowed after real actions or on a new URL, and all appear in checkpoint."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    prompts: List[str] = []
    round_state = {"idx": 0}
    help_responses = [
        {"status": "resolved", "audio_transcription": "Completed login", "telemetry": []},
        {"status": "resolved", "audio_transcription": "Entered OTP code", "telemetry": []},
        {"status": "resolved", "audio_transcription": "Solved CAPTCHA", "telemetry": []},
    ]
    urls = [
        "https://app.example.test/auth",
        "https://app.example.test/auth",  # same URL, but round 1 executes real click first
        "https://app.example.test/checkout",  # new URL for pause #3
        "https://app.example.test/checkout",
    ]

    async def _mock_llm(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        prompts.append(user)
        idx = round_state["idx"]
        round_state["idx"] += 1
        if idx == 0:
            # Pause #1: login on /auth
            return json.dumps([{"action": "request_help", "message": "Pause 1: Login"}])
        if idx == 1:
            # Real action on /auth increments actions_since_last_hitl, then Pause #2 (OTP) is allowed
            return json.dumps([
                {"action": "click", "target": {"by": "text", "text": "Send OTP"}},
                {"action": "request_help", "message": "Pause 2: Enter OTP"},
            ])
        if idx == 2:
            # Pause #3 on new URL /checkout is allowed
            return json.dumps([{"action": "request_help", "message": "Pause 3: Solve CAPTCHA"}])
        return json.dumps([{"action": "done", "summary": "All 3 pauses completed"}])

    ws = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-multi-pause",
            "task": "Authenticate and complete checkout",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": lambda _args: urls.pop(0) if urls else "https://app.example.test/checkout",
            "getTitle": "App",
            "getInteractiveElements": [],
            "executeScript": "Page text",
            "clickByText": True,
            "request_help": lambda _args: help_responses.pop(0),
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "6", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm), patch(
        "webai_playwright.hitl_memory_store.save_hitl_memory", return_value=True
    ):
        await handle_client(ws)

    help_cmds = [m for m in ws.sent_messages if m.get("name") == "request_help"]
    assert len(help_cmds) == 3

    final_prompt = prompts[-1]
    assert "COMPLETED INTERVENTIONS:" in final_prompt
    assert "Completed login" in final_prompt
    assert "Entered OTP code" in final_prompt
    assert "Solved CAPTCHA" in final_prompt
    assert "https://app.example.test/auth" in final_prompt
    assert "https://app.example.test/checkout" in final_prompt


@pytest.mark.asyncio
async def test_freeform_duplicate_goto_guard_skips_same_url_and_allows_different_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Freeform goto skips navigate for same normalized URL and navigates normally for a different URL."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    prompts: List[str] = []
    round_state = {"idx": 0}
    urls = [
        "https://app.example.test/dashboard",
        "https://app.example.test/dashboard",
        "https://app.example.test/settings",
    ]

    async def _mock_llm(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        prompts.append(user)
        idx = round_state["idx"]
        round_state["idx"] += 1
        if idx == 0:
            # Same URL (case-insensitive + trailing slash) -> must skip navigate
            return json.dumps([{"action": "goto", "url": "https://APP.EXAMPLE.TEST/dashboard/"}])
        if idx == 1:
            # Different URL -> must navigate normally
            return json.dumps([{"action": "goto", "url": "https://app.example.test/settings"}])
        return json.dumps([{"action": "done", "summary": "Navigated to settings"}])

    ws = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-dup-goto",
            "task": "Open settings page",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": lambda _args: urls.pop(0) if urls else "https://app.example.test/settings",
            "getTitle": "App",
            "getInteractiveElements": [],
            "navigate": True,
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "5", "max_actions_per_round": "4", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm), patch.object(
        srv, "validate_page_post_navigate", new=AsyncMock(return_value=True)
    ):
        await handle_client(ws)

    nav_cmds = [m for m in ws.sent_messages if m.get("name") == "navigate"]
    assert len(nav_cmds) == 1
    assert nav_cmds[0]["arguments"]["url"] == "https://app.example.test/settings"

    assert len(prompts) == 3
    assert "do not call goto again" in prompts[1].lower()


@pytest.mark.asyncio
async def test_guided_mode_and_13_tier_locator_priority_invariant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guided Mode recorded_steps with locators executes with zero LLM calls and 13-tier LOCATOR_PRIORITY intact."""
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
    assert len(LOCATOR_PRIORITY) == 13

    llm_mock = AsyncMock()
    ws_guided = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-guided-invariant",
            "task": "Open site and click Submit",
            "snapshot": {"screenshot": None},
            "options": {
                "recorded_steps": [
                    {"action": "navigate", "url": "https://app.example.test/home"},
                    {
                        "action": "click",
                        "name": "Submit",
                        "locators": [
                            {"type": "xpath", "value": "//button"},
                            {"type": "text", "value": "Submit"},
                            {"type": "id", "value": "submit-btn"},
                            {"type": "test-id", "value": "submit-test-id"},
                        ],
                    },
                ]
            },
        },
        {
            "navigate": True,
            "getCurrentUrl": "https://app.example.test/home",
            "getTitle": "Home",
            "getInteractiveElements": [],
            "clickWithFallback": True,
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "3", "max_actions_per_round": "3", "hitl_threshold": "2"},
    ), patch.object(srv, "llm_plan_chat", llm_mock):
        await handle_client(ws_guided)

    llm_mock.assert_not_awaited()
    click_cmds = [m for m in ws_guided.sent_messages if m.get("name") == "clickWithFallback"]
    assert len(click_cmds) == 1
    assert [loc["type"] for loc in click_cmds[0]["arguments"]["locators"]] == [
        "test-id",
        "id",
        "text",
        "xpath",
    ]
    complete_msgs = [m for m in ws_guided.sent_messages if m.get("type") == "task-complete"]
    assert len(complete_msgs) == 1
    assert complete_msgs[0]["success"] is True


@pytest.mark.asyncio
async def test_post_hitl_shopping_task_uses_act_header_and_resets_after_mutating_action(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-informational tasks keep SUBGOAL: ACTION after HITL, and mutating actions reset post_hitl_active."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)

    # Case 1: Search/shopping task where HITL resolves login without reading voice guidance.
    prompts_search: List[str] = []
    round_search = {"idx": 0}

    async def _mock_llm_search(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        prompts_search.append(user)
        idx = round_search["idx"]
        round_search["idx"] += 1
        if idx == 0:
            return json.dumps([{"action": "request_help", "message": "Login popup appeared"}])
        if idx == 1:
            return json.dumps([{"action": "type", "target": {"by": "placeholder", "text": "Search"}, "text": "laptop"}])
        return json.dumps([{"action": "done", "summary": "Searched for laptop"}])

    ws_search = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-post-hitl-search",
            "task": "Search for laptop on https://shop.example.test and open first result",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": "https://shop.example.test/",
            "getTitle": "Shop",
            "getInteractiveElements": [{"tag": "input", "placeholder": "Search"}],
            "executeScript": "Shop page body",
            "request_help": {
                "status": "resolved",
                "audio_transcription": "I closed the login popup, search for laptop",
                "telemetry": [{"action": "click", "name": "Close Dialog (X)"}],
            },
            "typeText": True,
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "4", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm_search), patch(
        "webai_playwright.hitl_memory_store.save_hitl_memory", return_value=True
    ):
        await handle_client(ws_search)

    assert len(prompts_search) == 3
    assert "SUBGOAL: ACTION" in prompts_search[1]
    assert "SUBGOAL: INFORMATIONAL / POST-HITL EXECUTION" not in prompts_search[1]
    assert 'immediately return [{"action": "done"' not in prompts_search[1]

    # Case 2: Even when HITL voice contains a reading keyword, once a mutating action
    # succeeds (type/click/goto/fill_form), post_hitl_active must reset to False for subsequent rounds.
    prompts_reset: List[str] = []
    round_reset = {"idx": 0}

    async def _mock_llm_reset(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        prompts_reset.append(user)
        idx = round_reset["idx"]
        round_reset["idx"] += 1
        if idx == 0:
            return json.dumps([{"action": "request_help", "message": "Login first"}])
        if idx == 1:
            return json.dumps([
                {"action": "click", "target": {"by": "text", "text": "Catalog"}},
            ])
        return json.dumps([{"action": "done", "summary": "Opened catalog"}])

    ws_reset = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-post-hitl-reset",
            "task": "Open catalog on https://shop.example.test",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": "https://shop.example.test/",
            "getTitle": "Shop",
            "getInteractiveElements": [{"tag": "button", "role": "button", "text": "Catalog"}],
            "executeScript": "Catalog visible",
            "request_help": {
                "status": "resolved",
                "audio_transcription": "Read the page and click Catalog",
                "telemetry": [],
            },
            "clickByText": True,
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "4", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm_reset), patch(
        "webai_playwright.hitl_memory_store.save_hitl_memory", return_value=True
    ):
        await handle_client(ws_reset)

    assert len(prompts_reset) == 3
    assert "SUBGOAL: INFORMATIONAL / POST-HITL EXECUTION" in prompts_reset[1]
    assert "SUBGOAL: ACTION" in prompts_reset[2]
    assert "SUBGOAL: INFORMATIONAL / POST-HITL EXECUTION" not in prompts_reset[2]


@pytest.mark.asyncio
async def test_informational_task_and_reading_voice_retain_informational_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Informational tasks and post-HITL reading/extracting voice transcripts still use read-first header."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)

    # Case A: Informational task type always receives SUBGOAL: INFORMATIONAL / POST-HITL EXECUTION.
    prompts_info: List[str] = []

    async def _mock_llm_info(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        prompts_info.append(user)
        return json.dumps([{"action": "done", "summary": "Extracted listed courses"}])

    ws_info = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-info-header",
            "task": "Check and list all courses on https://academy.example.test",
            "snapshot": {"screenshot": None},
            "options": {},
        },
        {
            "getCurrentUrl": "https://academy.example.test/",
            "getTitle": "Courses",
            "getInteractiveElements": [],
            "executeScript": "Course 1\nCourse 2",
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "3", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm_info):
        await handle_client(ws_info)

    assert len(prompts_info) == 1
    assert "SUBGOAL: INFORMATIONAL / POST-HITL EXECUTION" in prompts_info[0]
    assert 'immediately return [{"action": "done"' in prompts_info[0]

    # Case B: Non-informational task with explicit reading/extracting voice keywords after HITL.
    for keyword_phrase in (
        "The courses are listed on the page itself",
        "Please read and extract the table",
    ):
        prompts_voice: List[str] = []
        round_voice = {"idx": 0}

        async def _mock_llm_voice(
            system: str,
            user: str,
            screenshot_base64: Optional[str] = None,
            settings: Optional[Dict[str, str]] = None,
        ) -> str:
            prompts_voice.append(user)
            idx = round_voice["idx"]
            round_voice["idx"] += 1
            if idx == 0:
                return json.dumps([{"action": "request_help", "message": "Need help"}])
            return json.dumps([{"action": "done", "summary": "Extracted content"}])

        ws_voice = _MockWebSocket(
            {
                "type": "task-start",
                "taskId": "t-voice-read-header",
                "task": "Check items on https://academy.example.test",
                "snapshot": {"screenshot": None},
                "options": {},
            },
            {
                "getCurrentUrl": "https://academy.example.test/",
                "getTitle": "Courses",
                "getInteractiveElements": [],
                "executeScript": "Course A\nCourse B",
                "request_help": {
                    "status": "resolved",
                    "audio_transcription": keyword_phrase,
                    "telemetry": [],
                },
            },
        )

        with patch.object(
            srv,
            "fetch_runtime_settings",
            return_value={"max_llm_rounds": "3", "max_actions_per_round": "5", "hitl_threshold": "3"},
        ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm_voice), patch(
            "webai_playwright.hitl_memory_store.save_hitl_memory", return_value=True
        ):
            await handle_client(ws_voice)

        assert len(prompts_voice) == 2
        assert "SUBGOAL: INFORMATIONAL / POST-HITL EXECUTION" in prompts_voice[1]
