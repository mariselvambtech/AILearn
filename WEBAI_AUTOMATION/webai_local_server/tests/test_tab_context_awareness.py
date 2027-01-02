"""
TDVC tests for new-tab context awareness & navigation loop guards.

Covers:
- ``tab_context_tracker.detect_tab_change`` (new-tab observation string)
- ``tab_context_tracker.should_block_repeat_goto`` (3rd-visit goto loop breaker)
- ``tab_context_tracker.normalize_url_key`` parity with
  ``local_webai_server_guided._normalize_url_for_guard``
- Freeform wiring: post-click tab-change observation + ``ACTIVE TABS`` prompt line
- ``GotoLoopGuard`` wiring: 3rd goto to the same URL blocked with an advisory
- Guided-mode invariance: no ``tabList`` queries, no guards, zero LLM calls
- Graceful degradation: ``tabList`` unavailable -> flow completes without observations
"""
from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional, Tuple
from unittest.mock import patch

import pytest

from webai_local_server import local_webai_server_guided as srv
from webai_local_server.local_webai_server_guided import (
    _normalize_url_for_guard,
    handle_client,
)


# -----------------------------
# Mock infrastructure
# -----------------------------

class StatefulMockWS:
    """Mock WebSocket speaking the local_webai_server_guided JSON protocol.

    Maintains mutable browser state (``url``, ``tab_count``) so clicks can
    simulate ``target="_blank"`` new-tab openings and gotos can simulate
    navigation, exactly like the Media5 failure scenario.
    """

    def __init__(self, start_msg: Dict[str, Any], state: Dict[str, Any]) -> None:
        self.path = "/?key=test"
        self._incoming: List[str] = [json.dumps(start_msg)]
        self.state = state
        self.sent_messages: List[Dict[str, Any]] = []
        self.command_names: List[str] = []

    async def recv(self) -> str:
        if not self._incoming:
            raise RuntimeError("StatefulMockWS ran out of incoming messages")
        return self._incoming.pop(0)

    async def send(self, payload: str) -> None:
        msg = json.loads(payload)
        self.sent_messages.append(msg)
        if msg.get("type") != "command-request":
            return
        name = str(msg.get("name", ""))
        self.command_names.append(name)
        result = self._handle(name, msg.get("arguments") or {})
        self._incoming.append(json.dumps({
            "type": "command-response",
            "taskId": msg.get("taskId"),
            "index": msg.get("index"),
            "result": json.dumps(result) if result is not None else "null",
        }))

    def _handle(self, name: str, args: Dict[str, Any]) -> Any:
        state = self.state
        if name == "getCurrentUrl":
            return state["url"]
        if name == "getTitle":
            return state["title"]
        if name == "getInteractiveElements":
            return state["elements"]
        if name == "getAriaSnapshot":
            return state["aria_snapshot"]
        if name == "tabList":
            if state.get("tab_list_error"):
                return {"error": "Unknown command: tabList"}
            return {
                "active_index": state["tab_count"] - 1,
                "count": state["tab_count"],
                "tabs": [],
            }
        if name == "clickByText":
            return self._click(str(args.get("text", "")))
        if name == "clickByRole":
            return self._click(str(args.get("name", "")))
        if name == "clickByLabel":
            return self._click(str(args.get("label", "")))
        if name == "clickWithFallback":
            return True
        if name == "navigate":
            state["url"] = str(args.get("url", state["url"]))
            state["navigate_count"] = int(state.get("navigate_count", 0)) + 1
            return True
        if name == "validatePage":
            return True
        if name == "request_help":
            return {"status": "resolved", "audio_transcription": "", "telemetry": []}
        return None

    def _click(self, label: str) -> bool:
        state = self.state
        state.setdefault("clicks", []).append(label)
        if label == state.get("new_tab_trigger") and state.get("open_new_tab"):
            state["tab_count"] = int(state["tab_count"]) + 1
            state["url"] = str(state["new_tab_url"])
        return True


def _make_llm_sequence(plans: List[str]) -> Tuple[Callable[..., Any], List[str]]:
    """Build an ``llm_plan_chat`` mock returning canned plans in order, capturing prompts."""
    calls = {"idx": 0}
    prompts: List[str] = []

    async def _mock(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        prompts.append(user)
        idx = calls["idx"]
        calls["idx"] += 1
        if idx >= len(plans):
            raise AssertionError(f"Unexpected LLM call #{idx + 1}")
        return plans[idx]

    return _mock, prompts


def _default_state() -> Dict[str, Any]:
    return {
        "url": "https://site.test/",
        "title": "Home",
        "tab_count": 1,
        "elements": [
            {"tag": "a", "role": "link", "text": "Departments"},
            {"tag": "a", "role": "link", "text": "ECE"},
        ],
        "aria_snapshot": '- link "Departments"\n- link "ECE"',
        "open_new_tab": False,
        "new_tab_trigger": "",
        "new_tab_url": "",
        "navigate_count": 0,
    }


def _start_msg(task: str) -> Dict[str, Any]:
    return {
        "type": "task-start",
        "taskId": "t-tabctx",
        "task": task,
        "snapshot": {"screenshot": None},
        "options": {},
    }


def _complete_msgs(ws: StatefulMockWS) -> List[Dict[str, Any]]:
    return [m for m in ws.sent_messages if m.get("type") == "task-complete"]


# -----------------------------
# Part A: pure-function units
# -----------------------------

def test_detect_tab_change_fires_on_tab_count_increase() -> None:
    from webai_local_server.tab_context_tracker import detect_tab_change

    msg = detect_tab_change(1, "https://site.test/", 2, "https://site.test/ece")
    assert msg is not None
    assert "New tab opened" in msg
    assert "https://site.test/ece" in msg
    assert "Do NOT re-click" in msg


def test_detect_tab_change_none_when_tab_count_unchanged() -> None:
    from webai_local_server.tab_context_tracker import detect_tab_change

    assert detect_tab_change(1, "https://site.test/", 1, "https://site.test/ece") is None


def test_detect_tab_change_none_when_tab_closed() -> None:
    from webai_local_server.tab_context_tracker import detect_tab_change

    assert detect_tab_change(2, "https://site.test/", 1, "https://site.test/") is None


def test_detect_tab_change_none_without_baseline() -> None:
    from webai_local_server.tab_context_tracker import detect_tab_change

    assert detect_tab_change(None, "", 2, "https://site.test/ece") is None


def test_detect_tab_change_handles_missing_url() -> None:
    from webai_local_server.tab_context_tracker import detect_tab_change

    msg = detect_tab_change(1, "", 2, "")
    assert msg is not None
    assert "New tab opened" in msg


def test_should_block_repeat_goto_allows_first_two_visits() -> None:
    from webai_local_server.tab_context_tracker import should_block_repeat_goto

    counts: Dict[str, int] = {}
    assert should_block_repeat_goto("https://site.test/departments", counts) is None
    assert should_block_repeat_goto("https://site.test/departments", counts) is None


def test_should_block_repeat_goto_blocks_third_visit() -> None:
    from webai_local_server.tab_context_tracker import should_block_repeat_goto

    counts: Dict[str, int] = {}
    should_block_repeat_goto("https://site.test/departments", counts)
    should_block_repeat_goto("https://site.test/departments", counts)
    msg = should_block_repeat_goto("https://site.test/departments", counts)
    assert msg is not None
    assert "Already navigated to" in msg
    assert "https://site.test/departments" in msg
    assert "Do NOT goto again" in msg


def test_should_block_repeat_goto_normalization_matches_guard() -> None:
    from webai_local_server.tab_context_tracker import (
        normalize_url_key,
        should_block_repeat_goto,
    )

    samples = [
        "HTTPS://Example.COM/x/",
        "  https://example.com/x  ",
        "https://example.com/x",
        "https://example.com/x/",
    ]
    for sample in samples:
        assert normalize_url_key(sample) == _normalize_url_for_guard(sample)

    counts: Dict[str, int] = {}
    assert should_block_repeat_goto("HTTPS://Example.COM/x/", counts) is None
    assert should_block_repeat_goto("https://example.com/x", counts) is None
    msg = should_block_repeat_goto("https://example.com/x/", counts)
    assert msg is not None


def test_should_block_repeat_goto_ignores_empty_url() -> None:
    from webai_local_server.tab_context_tracker import should_block_repeat_goto

    counts: Dict[str, int] = {}
    assert should_block_repeat_goto("", counts) is None
    assert counts == {}


# -----------------------------
# Part B: handle_client wiring
# -----------------------------

@pytest.mark.asyncio
async def test_freeform_new_tab_click_emits_observation_and_tab_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A click that opens a new tab injects a tab observation + ACTIVE TABS line into prompts."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    state = _default_state()
    state.update({
        "open_new_tab": True,
        "new_tab_trigger": "ECE",
        "new_tab_url": "https://site.test/ece",
    })
    ws = StatefulMockWS(
        _start_msg(
            "Open https://site.test/ and open the department page from the menu, "
            "then report the overview paragraph."
        ),
        state,
    )
    llm_mock, prompts = _make_llm_sequence([
        json.dumps([{"action": "click", "target": {"by": "text", "text": "Departments", "exact": False}}]),
        json.dumps([{"action": "click", "target": {"by": "text", "text": "ECE", "exact": False}}]),
        json.dumps([{"action": "done", "summary": "The overview paragraph introduces the department."}]),
    ])

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "6", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=llm_mock):
        await handle_client(ws)

    completes = _complete_msgs(ws)
    assert len(completes) == 1
    assert completes[0]["success"] is True
    assert "overview paragraph" in str(completes[0].get("result", ""))

    assert "tabList" in ws.command_names
    assert len(prompts) == 3
    assert "ACTIVE TABS: 1" in prompts[0]
    assert "New tab opened" in prompts[2]
    assert "https://site.test/ece" in prompts[2]
    assert "ACTIVE TABS: 2" in prompts[2]


@pytest.mark.asyncio
async def test_freeform_third_goto_same_url_blocked_with_advisory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """3rd goto to the same URL is blocked; 2nd still uses the classic GotoGuard observation."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    state = _default_state()
    ws = StatefulMockWS(
        _start_msg("Open https://site.test/ and browse the departments."),
        state,
    )
    goto_plan = json.dumps([{"action": "goto", "url": "https://site.test/departments"}])
    llm_mock, prompts = _make_llm_sequence([
        goto_plan,
        goto_plan,
        goto_plan,
        json.dumps([{"action": "done", "summary": "Departments page reached."}]),
    ])

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "8", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=llm_mock):
        await handle_client(ws)

    completes = _complete_msgs(ws)
    assert len(completes) == 1
    assert completes[0]["success"] is True

    navigate_cmds = [n for n in ws.command_names if n == "navigate"]
    assert len(navigate_cmds) == 1
    assert "Already on" in prompts[2]
    assert "Already on" in prompts[3]


@pytest.mark.asyncio
async def test_freeform_alternating_goto_loop_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Alternating A->B->A gotos (GotoGuard-invisible) are blocked by the loop breaker."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    state = _default_state()
    ws = StatefulMockWS(
        _start_msg("Open https://site.test/ and browse the departments."),
        state,
    )
    goto_a = json.dumps([{"action": "goto", "url": "https://site.test/departments"}])
    goto_b = json.dumps([{"action": "goto", "url": "https://site.test/faculty"}])
    llm_mock, prompts = _make_llm_sequence([
        goto_a,
        goto_b,
        goto_a,
        goto_b,
        goto_a,
        json.dumps([{"action": "done", "summary": "Departments page reached."}]),
    ])

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "10", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=llm_mock):
        await handle_client(ws)

    completes = _complete_msgs(ws)
    assert len(completes) == 1
    assert completes[0]["success"] is True

    navigate_cmds = [n for n in ws.command_names if n == "navigate"]
    assert len(navigate_cmds) <= 4
    assert "Already navigated to" in prompts[5]
    assert "Do NOT goto again" in prompts[5]


@pytest.mark.asyncio
async def test_guided_mode_invariant_no_tab_queries_and_zero_llm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guided mode never queries tabList, never triggers guards, and bypasses the LLM."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    state = _default_state()
    recorded_steps = [
        {"action": "open", "url": "https://site.test/", "name": None, "value": None, "key": None, "locators": None},
        {
            "action": "click",
            "url": "https://site.test/",
            "name": "Departments",
            "value": None,
            "key": None,
            "locators": [
                {"type": "text", "value": "Departments"},
                {"type": "role", "role": "link", "name": "Departments"},
            ],
        },
    ]
    start_msg = _start_msg("Open https://site.test/ and open the department page.")
    start_msg["options"] = {"recorded_steps": recorded_steps}
    ws = StatefulMockWS(start_msg, state)
    llm_mock, prompts = _make_llm_sequence([])

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "6", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=llm_mock):
        await handle_client(ws)

    completes = _complete_msgs(ws)
    assert len(completes) == 1
    assert completes[0]["success"] is True
    assert "tabList" not in ws.command_names
    assert prompts == []
    assert len([n for n in ws.command_names if n == "navigate"]) == 1


@pytest.mark.asyncio
async def test_freeform_completes_when_tablist_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When tabList is unsupported, detection degrades gracefully and the task still completes."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    state = _default_state()
    state.update({
        "open_new_tab": True,
        "new_tab_trigger": "ECE",
        "new_tab_url": "https://site.test/ece",
        "tab_list_error": True,
    })
    ws = StatefulMockWS(
        _start_msg(
            "Open https://site.test/ and open the department page from the menu, "
            "then report the overview paragraph."
        ),
        state,
    )
    llm_mock, prompts = _make_llm_sequence([
        json.dumps([{"action": "click", "target": {"by": "text", "text": "Departments", "exact": False}}]),
        json.dumps([{"action": "click", "target": {"by": "text", "text": "ECE", "exact": False}}]),
        json.dumps([{"action": "done", "summary": "The overview paragraph introduces the department."}]),
    ])

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "6", "max_actions_per_round": "5", "hitl_threshold": "3"},
    ), patch.object(srv, "llm_plan_chat", side_effect=llm_mock):
        await handle_client(ws)

    completes = _complete_msgs(ws)
    assert len(completes) == 1
    assert completes[0]["success"] is True
    assert len(prompts) == 3
    for prompt in prompts:
        assert "New tab opened" not in prompt
        assert "ACTIVE TABS" not in prompt
