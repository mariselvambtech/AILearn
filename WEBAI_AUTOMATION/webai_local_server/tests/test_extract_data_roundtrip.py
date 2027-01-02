"""
TDVC regression tests for Bug 2: extractData value round-trip from client
`_dispatch_command` -> server `session_extracted_data` -> client
`_materialize_task_complete_artifacts`, plus truthiness and legacy bool guards.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
SERVER_ROOT = REPO_ROOT / "webai_local_server"
for path_entry in (str(CLIENT_ROOT), str(SERVER_ROOT)):
    if path_entry not in sys.path:
        sys.path.insert(0, path_entry)

from webai_local_server import local_webai_server_guided as srv  # noqa: E402
from webai_playwright import fallback_helpers  # noqa: E402

ai_mod = importlib.import_module("webai_playwright.ai")


class FakeExtractPage:
    """Minimal page stub compatible with get_active_page and artifact materialization."""

    def __init__(self, initial_extracted: Any = None) -> None:
        self.context = None
        if initial_extracted is not None:
            self.__extracted_data__ = initial_extracted


def _make_server_ws(
    recorded_steps: List[Dict[str, Any]],
    command_handler: Any,
    task_id: str = "task-extract-roundtrip",
) -> Any:
    """Build an in-memory WebSocket fake driving `srv.handle_client` through guided steps."""

    class FakeServerWS:
        def __init__(self) -> None:
            self.path = "/api?key=test"
            self.sent: List[Dict[str, Any]] = []
            self._incoming: asyncio.Queue[str] = asyncio.Queue()
            self._incoming.put_nowait(
                json.dumps(
                    {
                        "type": "task-start",
                        "taskId": task_id,
                        "task": "Extract structured values",
                        "options": {"recorded_steps": recorded_steps},
                    }
                )
            )

        async def recv(self) -> str:
            return await self._incoming.get()

        async def send(self, raw: str) -> None:
            msg = json.loads(raw)
            self.sent.append(msg)
            if msg.get("type") == "command-request":
                cmd = msg.get("name")
                idx = msg.get("index")
                if cmd == "getCurrentUrl":
                    res: Any = "https://shop.example.com/item"
                elif cmd == "getTitle":
                    res = "Item Page"
                elif cmd == "getInteractiveElements":
                    res = []
                else:
                    res = await command_handler(msg)
                res_str = "null" if res is None else json.dumps(res)
                await self._incoming.put(
                    json.dumps(
                        {
                            "type": "command-response",
                            "taskId": msg.get("taskId"),
                            "index": idx,
                            "result": res_str,
                        }
                    )
                )

    return FakeServerWS()


def test_extract_data_roundtrip_preserves_value_and_truthiness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Full round-trip preserves '$42.00' on both server session_extracted_data and page.__extracted_data__."""
    fake_page = FakeExtractPage()
    dispatch_results: List[Any] = []

    async def fake_extract_with_fallback(
        _page: Any,
        _locators: List[Dict[str, Any]],
        _extract_type: str,
        _attribute_name: Any = None,
    ) -> str:
        return "$42.00"

    monkeypatch.setattr(fallback_helpers, "extract_with_fallback", fake_extract_with_fallback)
    monkeypatch.setattr(srv, "fetch_runtime_settings", lambda: {})

    async def handle_cmd(msg: Dict[str, Any]) -> Any:
        res = await ai_mod._dispatch_command(fake_page, msg)
        dispatch_results.append(res)
        return res

    steps = [
        {
            "action": "extract",
            "name": "price",
            "extract_type": "text",
            "locators": [{"type": "test-id", "value": "price-label"}],
        }
    ]
    ws = _make_server_ws(steps, handle_cmd)
    asyncio.run(srv.handle_client(ws))

    assert len(dispatch_results) == 1
    assert bool(dispatch_results[0]) is True

    completes = [m for m in ws.sent if m.get("type") == "task-complete"]
    assert len(completes) == 1
    completion = completes[0]
    assert completion["success"] is True
    assert completion.get("extracted_data", {}).get("price") == "$42.00"

    ai_mod._materialize_task_complete_artifacts(fake_page, completion)
    assert fake_page.__extracted_data__["price"] == "$42.00"


def test_extract_data_dispatch_truthiness_and_none_safety(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """extractData dispatch keeps bool(result) is True and safely handles None values."""
    fake_page = FakeExtractPage()
    fake_page.__extracted_data__ = None

    async def fake_extract_none(
        _page: Any,
        _locators: List[Dict[str, Any]],
        _extract_type: str,
        _attribute_name: Any = None,
    ) -> Any:
        return None

    monkeypatch.setattr(fallback_helpers, "extract_with_fallback", fake_extract_none)
    res = asyncio.run(
        ai_mod._dispatch_command(
            fake_page,
            {
                "name": "extractData",
                "arguments": {
                    "key": "missing_attr",
                    "locators": [{"type": "test-id", "value": "x"}],
                    "extractType": "attribute",
                    "attributeName": "data-missing",
                },
            },
        )
    )
    assert bool(res) is True
    assert isinstance(res, dict)
    assert res["success"] is True
    assert res["key"] == "missing_attr"
    assert res["value"] is None
    assert fake_page.__extracted_data__["missing_attr"] is None


def test_legacy_client_bool_does_not_overwrite_or_pollute_session_extracted_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Legacy bare bool responses from extractData never overwrite or pollute session_extracted_data."""
    monkeypatch.setattr(srv, "fetch_runtime_settings", lambda: {})
    responses = iter(
        [
            {"success": True, "key": "price", "value": "$42.00"},
            True,
            True,
            True,
            {"success": True, "key": "bool_in_dict", "value": True},
        ]
    )

    async def handle_cmd(_msg: Dict[str, Any]) -> Any:
        return next(responses)

    steps = [
        {
            "action": "extract",
            "name": "price",
            "extract_type": "text",
            "locators": [{"type": "test-id", "value": "price-1"}],
        },
        {
            "action": "extract",
            "name": "price",
            "extract_type": "text",
            "locators": [{"type": "test-id", "value": "price-2"}],
        },
        {
            "action": "extract",
            "name": "legacy_no_value",
            "extract_type": "text",
            "locators": [{"type": "test-id", "value": "legacy-no-val"}],
        },
        {
            "action": "extract",
            "name": "legacy_with_value",
            "value": "$19.99",
            "extract_type": "text",
            "locators": [{"type": "test-id", "value": "legacy-with-val"}],
        },
        {
            "action": "extract",
            "name": "bool_in_dict",
            "extract_type": "text",
            "locators": [{"type": "test-id", "value": "bool-in-dict"}],
        },
    ]
    ws = _make_server_ws(steps, handle_cmd, task_id="task-legacy-client-bool")
    asyncio.run(srv.handle_client(ws))

    completes = [m for m in ws.sent if m.get("type") == "task-complete"]
    assert len(completes) == 1
    extracted = completes[0].get("extracted_data") or {}
    assert extracted.get("price") == "$42.00"
    assert "legacy_no_value" not in extracted
    assert extracted.get("legacy_with_value") == "$19.99"
    assert "bool_in_dict" not in extracted


def test_legacy_server_bool_completion_does_not_overwrite_page_extracted_data() -> None:
    """Boolean values in task-complete.extracted_data never overwrite or pollute page.__extracted_data__."""
    fake_page = FakeExtractPage(initial_extracted={"price": "$42.00"})
    ai_mod._materialize_task_complete_artifacts(
        fake_page,
        {
            "type": "task-complete",
            "extracted_data": {
                "price": True,
                "legacy_flag": False,
                "currency": "USD",
            },
        },
    )
    assert fake_page.__extracted_data__["price"] == "$42.00"
    assert "legacy_flag" not in fake_page.__extracted_data__
    assert fake_page.__extracted_data__["currency"] == "USD"
