import json
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, patch

import pytest

from webai_local_server import local_webai_server_guided as srv
from webai_local_server.local_webai_server_guided import (
    LOCATOR_PRIORITY,
    _format_aria_snapshot_context,
    _make_action_sig,
    annotate_aria_snapshot_refs,
    build_aria_freeform_context,
    build_system_prompt,
    handle_client,
    resolve_action_ref,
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


def test_annotate_aria_snapshot_refs_yaml_and_json_formats() -> None:
    """Interactive YAML and JSON nodes get deterministic [ref=eN] IDs; structural nodes are skipped."""
    yaml_tree = (
        "- document:\n"
        '  - heading "Welcome" [level=1]\n'
        "  - navigation:\n"
        '    - link "Home":\n'
        "  - main:\n"
        '    - textbox "Email"\n'
        '    - checkbox "Remember me" [checked]\n'
        '    - button "Say \\"Hi\\""\n'
        '    - img "Hero Banner"\n'
    )
    annotated, ref_map = annotate_aria_snapshot_refs(yaml_tree)

    assert isinstance(annotated, str)
    lines = annotated.splitlines()
    assert lines[0] == "- document:"
    assert lines[1] == '  - heading "Welcome" [level=1]'
    assert lines[2] == "  - navigation:"
    assert lines[3] == '    - link "Home" [ref=e1]:'
    assert lines[4] == "  - main:"
    assert lines[5] == '    - textbox "Email" [ref=e2]'
    assert lines[6] == '    - checkbox "Remember me" [checked] [ref=e3]'
    assert lines[7] == '    - button "Say \\"Hi\\"" [ref=e4]'
    assert lines[8] == '    - img "Hero Banner"'

    assert list(ref_map.keys()) == ["e1", "e2", "e3", "e4"]
    assert ref_map["e1"] == {"by": "role", "role": "link", "name": "Home", "exact": True}
    assert ref_map["e2"] == {"by": "role", "role": "textbox", "name": "Email", "exact": True}
    assert ref_map["e3"] == {"by": "role", "role": "checkbox", "name": "Remember me", "exact": True}
    assert ref_map["e4"] == {"by": "role", "role": "button", "name": 'Say "Hi"', "exact": True}

    # JSON tree support (non-mutating copy + by='label' when label is supplied without name)
    json_tree = {
        "role": "WebArea",
        "children": [
            {"role": "heading", "name": "Title"},
            {"role": "textbox", "label": "Username"},
            {"role": "button", "name": "Continue"},
        ],
    }
    annotated_json, json_refs = annotate_aria_snapshot_refs(json_tree)
    assert "ref" not in json_tree["children"][1]
    assert annotated_json["children"][0].get("ref") is None
    assert annotated_json["children"][1]["ref"] == "e1"
    assert annotated_json["children"][2]["ref"] == "e2"
    assert json_refs["e1"] == {"by": "label", "label": "Username", "exact": True}
    assert json_refs["e2"] == {"by": "role", "role": "button", "name": "Continue", "exact": True}


def test_annotate_aria_snapshot_refs_duplicate_disambiguation() -> None:
    """Duplicate role+name elements receive deterministic sequential refs with nth/occurrences."""
    yaml_tree = (
        "- table:\n"
        '  - row "Item 1":\n'
        '    - button "Delete"\n'
        '  - row "Item 2":\n'
        '    - button "Delete"\n'
        '  - row "Item 3":\n'
        '    - link "View"\n'
        '    - button "Delete"\n'
    )
    annotated, ref_map = annotate_aria_snapshot_refs(yaml_tree)

    assert 'button "Delete" [ref=e1]' in annotated
    assert 'button "Delete" [ref=e2]' in annotated
    assert 'link "View" [ref=e3]' in annotated
    assert 'button "Delete" [ref=e4]' in annotated

    assert ref_map["e1"] == {
        "by": "role",
        "role": "button",
        "name": "Delete",
        "exact": True,
        "nth": 0,
        "occurrences": 3,
    }
    assert ref_map["e2"] == {
        "by": "role",
        "role": "button",
        "name": "Delete",
        "exact": True,
        "nth": 1,
        "occurrences": 3,
    }
    assert ref_map["e3"] == {"by": "role", "role": "link", "name": "View", "exact": True}
    assert ref_map["e4"] == {
        "by": "role",
        "role": "button",
        "name": "Delete",
        "exact": True,
        "nth": 2,
        "occurrences": 3,
    }


def test_format_aria_snapshot_context_max_chars_prunes_truncated_refs() -> None:
    """max_chars bounding preserves truncation suffix and prunes truncated-off refs from ref_map_out."""
    yaml_lines = "\n".join(f'  - button "Action Button Number {i}"' for i in range(1, 30))
    yaml_tree = f"- main:\n{yaml_lines}"

    ref_map: Dict[str, Dict[str, Any]] = {}
    formatted = _format_aria_snapshot_context(
        yaml_tree,
        url="https://example.com",
        title="Many Buttons",
        max_chars=180,
        ref_map_out=ref_map,
    )
    assert "ARIA SNAPSHOT (accessibility tree):" in formatted
    body = formatted.split("ARIA SNAPSHOT (accessibility tree):\n", 1)[1]
    assert len(body) <= 180
    assert body.endswith("... [truncated]")
    assert "e1" in ref_map
    assert "e29" not in ref_map
    for ref_id in ref_map:
        assert f"[ref={ref_id}]" in body

    # Fallback clears ref_map_out
    elements = [{"container": "main", "tag": "button", "role": "button", "text": "Go", "ariaLabel": "Go"}]
    fallback_ctx = build_aria_freeform_context(
        "https://example.com",
        "Empty",
        elements,
        None,
        ref_map_out=ref_map,
    )
    assert "VISIBLE INTERACTIVE ELEMENTS (partial):" in fallback_ctx
    assert ref_map == {}


def test_resolve_action_ref_variants_and_stale_fallback() -> None:
    """resolve_action_ref handles click/type/hover/target-ref variants and stale/missing fallback."""
    ref_map = {
        "e1": {"by": "role", "role": "button", "name": "Submit", "exact": True},
        "e2": {"by": "role", "role": "textbox", "name": "Email", "exact": True},
        "e3": {"by": "role", "role": "button", "name": "Delete", "exact": True, "nth": 1, "occurrences": 2},
    }

    click_act = resolve_action_ref({"action": "click", "ref": "e1"}, ref_map)
    assert click_act["target"] == {"by": "role", "role": "button", "name": "Submit", "exact": True}
    assert click_act["_resolved_from_ref"] == "e1"

    type_act = resolve_action_ref({"action": "type", "ref": "e2", "text": "a@b.com"}, ref_map)
    assert type_act["target"] == {"by": "role", "role": "textbox", "name": "Email", "exact": True}
    assert type_act["text"] == "a@b.com"

    hover_act = resolve_action_ref({"action": "hover", "target": {"ref": "e1"}}, ref_map)
    assert hover_act["target"] == {"by": "role", "role": "button", "name": "Submit", "exact": True}

    by_ref_act = resolve_action_ref({"action": "click", "target": {"by": "ref", "ref": "e3"}}, ref_map)
    assert by_ref_act["target"] == {
        "by": "role",
        "role": "button",
        "name": "Delete",
        "exact": True,
        "nth": 1,
    }

    # Stale ref WITH fallback target preserves fallback cleanly
    stale_with_fallback = resolve_action_ref(
        {"action": "click", "ref": "e99", "target": {"by": "text", "text": "Submit"}},
        ref_map,
    )
    assert stale_with_fallback["target"] == {"by": "text", "text": "Submit"}
    assert "_stale_ref" not in stale_with_fallback

    # Stale ref WITHOUT fallback marks _stale_ref without crashing
    stale_only = resolve_action_ref({"action": "click", "ref": "e99"}, ref_map)
    assert stale_only.get("_stale_ref") == "e99"

    # Distinct nth values yield distinct action signatures for Circuit Breaker
    sig0 = _make_action_sig({"action": "click", "target": {"by": "role", "role": "button", "name": "Delete", "nth": 0}})
    sig1 = _make_action_sig({"action": "click", "target": {"by": "role", "role": "button", "name": "Delete", "nth": 1}})
    assert sig0 != sig1


@pytest.mark.asyncio
async def test_handle_client_freeform_aria_ref_resolution_and_stale_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """handle_client resolves valid refs to commands and recovers gracefully on stale refs."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)
    elements = [
        {"container": "main", "tag": "input", "role": "textbox", "text": "", "ariaLabel": "Email"},
        {"container": "main", "tag": "button", "role": "button", "text": "Delete", "ariaLabel": "Delete"},
    ]

    snapshots = [
        '- main:\n  - textbox "Email"\n  - button "Delete"\n  - button "Delete"',
        '- main:\n  - textbox "Email"\n  - button "Delete"\n  - button "Delete"',
        '- main:\n  - button "Confirm"',
    ]
    captured_prompts: List[Dict[str, str]] = []
    round_num = {"idx": 0}

    async def _mock_llm(
        system: str,
        user: str,
        screenshot_base64: Optional[str] = None,
        settings: Optional[Dict[str, str]] = None,
    ) -> str:
        captured_prompts.append({"system": system, "user": user})
        idx = round_num["idx"]
        round_num["idx"] += 1
        if idx == 0:
            # Valid type, duplicate click (nth=1), and hover by ref
            return json.dumps([
                {"action": "type", "ref": "e1", "text": "user@example.com"},
                {"action": "click", "ref": "e3"},
                {"action": "hover", "ref": "e2"},
            ])
        if idx == 1:
            # Stale ref triggers graceful error recovery + fresh snapshot on next round
            return json.dumps([{"action": "click", "ref": "e99"}])
        return json.dumps([
            {"action": "click", "ref": "e1"},
            {"action": "done", "summary": "Confirmed"},
        ])

    ws = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-refs-e2e",
            "task": "Fill email, delete second item, and confirm",
            "snapshot": {"screenshot": None},
            "options": {"aria_snapshot_mode": True},
        },
        {
            "getCurrentUrl": "https://example.com/items",
            "getTitle": "Items",
            "getInteractiveElements": elements,
            "getAriaSnapshot": lambda _args: snapshots.pop(0) if snapshots else '- main:\n  - button "Confirm"',
            "getDOMSnapshot": {"html": "<html><body>Items</body></html>"},
            "typeByRole": True,
            "clickByRole": True,
            "hoverByText": True,
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "4", "max_actions_per_round": "5", "hitl_threshold": "5", "max_failures": "5"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm):
        await handle_client(ws)

    assert len(captured_prompts) == 3
    assert "ARIA SNAPSHOT MODE:" in captured_prompts[0]["system"]
    assert "[ref=e1]" in captured_prompts[0]["user"]
    assert '[ref=e1]' in captured_prompts[0]["user"] and '[ref=e3]' in captured_prompts[0]["user"]

    type_cmds = [m for m in ws.sent_messages if m.get("name") == "typeByRole"]
    click_cmds = [m for m in ws.sent_messages if m.get("name") == "clickByRole"]
    hover_cmds = [m for m in ws.sent_messages if m.get("name") == "hoverByText"]

    assert len(type_cmds) == 1
    assert type_cmds[0]["arguments"] == {"role": "textbox", "name": "Email", "text": "user@example.com", "exact": True}

    assert len(click_cmds) == 2
    assert click_cmds[0]["arguments"] == {"role": "button", "name": "Delete", "exact": True, "nth": 1}
    assert click_cmds[1]["arguments"] == {"role": "button", "name": "Confirm", "exact": True}

    assert len(hover_cmds) == 1
    assert hover_cmds[0]["arguments"] == {"text": "Delete", "exact": True}

    complete_msgs = [m for m in ws.sent_messages if m.get("type") == "task-complete"]
    assert len(complete_msgs) == 1
    assert complete_msgs[0]["success"] is True


@pytest.mark.asyncio
async def test_guided_mode_and_13_tier_locator_priority_untouched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """All 13 tiers of LOCATOR_PRIORITY and guided_mode playback remain untouched."""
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
    assert "ref=" not in build_system_prompt("Search", {"task_type": "search"}, aria_snapshot_mode=False)

    llm_mock = AsyncMock()
    ws_guided = _MockWebSocket(
        {
            "type": "task-start",
            "taskId": "t-guided-refs",
            "task": "Click Submit",
            "snapshot": {"screenshot": None, "aria_snapshot": '- button "Submit"'},
            "options": {
                "aria_snapshot_mode": True,
                "recorded_steps": [
                    {
                        "action": "click",
                        "name": "Submit",
                        "locators": [
                            {"type": "xpath", "value": "//button"},
                            {"type": "role", "value": "button"},
                            {"type": "test-id", "value": "submit-btn"},
                        ],
                    }
                ],
            },
        },
        {
            "getCurrentUrl": "https://example.com",
            "getTitle": "Example",
            "getInteractiveElements": [],
            "clickWithFallback": True,
        },
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "2", "max_actions_per_round": "2", "hitl_threshold": "2"},
    ), patch.object(srv, "llm_plan_chat", llm_mock):
        await handle_client(ws_guided)

    llm_mock.assert_not_awaited()
    click_cmds = [m for m in ws_guided.sent_messages if m.get("name") == "clickWithFallback"]
    assert len(click_cmds) == 1
    assert [loc["type"] for loc in click_cmds[0]["arguments"]["locators"]] == ["test-id", "role", "xpath"]
