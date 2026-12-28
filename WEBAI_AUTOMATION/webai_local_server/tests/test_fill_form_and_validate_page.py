"""
TDVC Unit Tests for fill_form Batch Action Helper & Post-Navigate validatePage Contract.

Covers:
1. validate_fill_form_fields validation & normalization
2. execute_fill_form_batch full success, mid-batch failure short-circuit, and pre-execution validation
3. validate_page_post_navigate best-effort post-navigate check (success, retry, non-crashing warning)
"""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List

import pytest

from webai_local_server.form_batch_helper import (
    execute_fill_form_batch,
    validate_fill_form_fields,
    validate_page_post_navigate,
)


# ---------------------------------------------------------------------------
# 1. validate_fill_form_fields
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_payload",
    [
        None,
        "not-a-list",
        123,
        {"ref": "e1", "value": "Alice"},
        ("e1",),
        [],
    ],
)
def test_validate_fill_form_fields_rejects_non_list_and_empty_list(bad_payload: Any) -> None:
    with pytest.raises(ValueError):
        validate_fill_form_fields(bad_payload)


@pytest.mark.parametrize(
    "bad_items",
    [
        ["not-a-dict"],
        [123],
        [{"ref": "e1", "value": "ok"}, "bad-second-item"],
        [None],
    ],
)
def test_validate_fill_form_fields_rejects_non_dict_items(bad_items: List[Any]) -> None:
    with pytest.raises(ValueError):
        validate_fill_form_fields(bad_items)


@pytest.mark.parametrize(
    "missing_locator_item",
    [
        {"value": "Alice"},
        {"ref": "", "value": "Alice"},
        {"ref": "   ", "value": "Alice"},
        {"ref": None, "target": None, "value": "Alice"},
        {"target": "", "value": "Alice"},
        {"target": {}, "value": "Alice"},
    ],
)
def test_validate_fill_form_fields_rejects_missing_ref_and_target(
    missing_locator_item: Dict[str, Any],
) -> None:
    with pytest.raises(ValueError):
        validate_fill_form_fields([missing_locator_item])


@pytest.mark.parametrize(
    "missing_value_item",
    [
        {"ref": "e1"},
        {"target": {"by": "label", "text": "Email"}},
        {"ref": "e1", "value": None},
        {"target": "#name", "value": None},
        {"ref": "e1", "value": {"nested": "bad"}},
        {"ref": "e1", "value": ["bad"]},
    ],
)
def test_validate_fill_form_fields_rejects_missing_or_invalid_value(
    missing_value_item: Dict[str, Any],
) -> None:
    with pytest.raises(ValueError):
        validate_fill_form_fields([missing_value_item])


def test_validate_fill_form_fields_normalizes_valid_items() -> None:
    raw = [
        {"ref": " e1 ", "value": "Alice"},
        {"target": {"by": "label", "text": "Email"}, "value": "alice@example.com"},
        {"ref": "e3", "value": 42},
        {"target": " #notes ", "value": ""},
    ]
    normalized = validate_fill_form_fields(raw)
    assert normalized == [
        {"ref": "e1", "value": "Alice"},
        {"target": {"by": "label", "text": "Email"}, "value": "alice@example.com"},
        {"ref": "e3", "value": "42"},
        {"target": "#notes", "value": ""},
    ]


# ---------------------------------------------------------------------------
# 2. execute_fill_form_batch
# ---------------------------------------------------------------------------


def test_execute_fill_form_batch_full_success() -> None:
    calls: List[Dict[str, Any]] = []

    async def fake_exec_single(field: Dict[str, Any]) -> Dict[str, Any]:
        calls.append(field)
        return {"filled": field.get("ref") or field.get("target"), "value": field["value"]}

    fields = [
        {"ref": "e1", "value": "Alice"},
        {"target": {"by": "label", "text": "Email"}, "value": "alice@example.com"},
        {"ref": "e3", "value": "555-0100"},
    ]

    result = asyncio.run(execute_fill_form_batch(fields, fake_exec_single))

    assert len(calls) == 3
    assert result == {
        "ok": True,
        "completed": 3,
        "failed_index": None,
        "error": None,
        "results": [
            {"filled": "e1", "value": "Alice"},
            {"filled": {"by": "label", "text": "Email"}, "value": "alice@example.com"},
            {"filled": "e3", "value": "555-0100"},
        ],
    }


def test_execute_fill_form_batch_stops_immediately_on_mid_batch_failure() -> None:
    calls: List[Dict[str, Any]] = []

    async def fake_exec_single(field: Dict[str, Any]) -> Dict[str, Any]:
        calls.append(field)
        if len(calls) == 2:
            raise RuntimeError("Stale ref e2: element detached")
        return {"filled": field.get("ref"), "value": field["value"]}

    fields = [
        {"ref": "e1", "value": "Alice"},
        {"ref": "e2", "value": "Bob"},
        {"ref": "e3", "value": "Charlie"},
        {"ref": "e4", "value": "Dana"},
    ]

    result = asyncio.run(execute_fill_form_batch(fields, fake_exec_single))

    assert len(calls) == 2, "Must stop immediately on index 1 failure and not invoke index 2+"
    assert [c["ref"] for c in calls] == ["e1", "e2"]
    assert result["ok"] is False
    assert result["completed"] == 1
    assert result["failed_index"] == 1
    assert "Stale ref e2" in str(result["error"])
    assert result["should_refresh_snapshot"] is True
    assert result["results"] == [{"filled": "e1", "value": "Alice"}]


def test_execute_fill_form_batch_invalid_payload_raises_before_exec() -> None:
    calls: List[Dict[str, Any]] = []

    async def fake_exec_single(field: Dict[str, Any]) -> Any:
        calls.append(field)
        return True

    with pytest.raises(ValueError):
        asyncio.run(
            execute_fill_form_batch(
                [
                    {"ref": "e1", "value": "Alice"},
                    {"ref": "e2"},  # missing value
                ],
                fake_exec_single,
            )
        )

    assert calls == [], "Invalid payload must raise ValueError before calling exec_single_fn"


# ---------------------------------------------------------------------------
# 3. Post-navigate validatePage contract (mocked send_command)
# ---------------------------------------------------------------------------


def test_validate_page_post_navigate_success_after_goto() -> None:
    commands: List[Dict[str, Any]] = []

    async def fake_send_command(name: str, args: Dict[str, Any]) -> Any:
        commands.append({"name": name, "args": args})
        if name == "navigate":
            return {"url": args["url"]}
        if name == "validatePage":
            return True
        raise AssertionError(f"Unexpected command: {name}")

    async def run_flow() -> Dict[str, Any]:
        await fake_send_command("navigate", {"url": "https://example.com/checkout"})
        return await validate_page_post_navigate(
            fake_send_command,
            expected_url="example.com/checkout",
            timeout_ms=3000,
        )

    outcome = asyncio.run(run_flow())
    assert [c["name"] for c in commands] == ["navigate", "validatePage"]
    assert outcome["ok"] is True
    assert outcome["validated"] is True
    assert outcome["attempts"] == 1
    assert outcome["warning"] is None


def test_validate_page_post_navigate_retries_and_recovers() -> None:
    validate_calls = 0

    async def fake_send_command(name: str, args: Dict[str, Any]) -> Any:
        nonlocal validate_calls
        if name == "validatePage":
            validate_calls += 1
            if validate_calls == 1:
                raise Exception("Page validation failed: expected 'dashboard' in URL, got 'about:blank'")
            return True
        return None

    outcome = asyncio.run(
        validate_page_post_navigate(
            fake_send_command,
            expected_url="dashboard",
            timeout_ms=2000,
            max_attempts=2,
            retry_delay_s=0.0,
        )
    )

    assert validate_calls == 2
    assert outcome["ok"] is True
    assert outcome["validated"] is True
    assert outcome["attempts"] == 2
    assert outcome["warning"] is None


def test_validate_page_post_navigate_best_effort_does_not_crash_on_warning() -> None:
    validate_calls = 0

    async def fake_send_command(name: str, args: Dict[str, Any]) -> Any:
        nonlocal validate_calls
        if name == "validatePage":
            validate_calls += 1
            raise Exception("Page validation failed: expected 'example.com' in URL, got 'https://sso.other.com'")
        return None

    outcome = asyncio.run(
        validate_page_post_navigate(
            fake_send_command,
            expected_url="example.com",
            timeout_ms=1000,
            max_attempts=2,
            retry_delay_s=0.0,
        )
    )

    assert validate_calls == 2
    assert outcome["ok"] is False
    assert outcome["validated"] is False
    assert outcome["attempts"] == 2
    assert "sso.other.com" in str(outcome["warning"])
