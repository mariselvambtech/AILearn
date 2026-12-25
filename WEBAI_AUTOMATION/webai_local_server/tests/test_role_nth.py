"""
TDVC suite for client-side ``nth`` disambiguation on ``click_by_role``,
``type_by_role``, and ``wait_for_role`` plus ``ai._dispatch_command`` wiring.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))


class _FakeElementLocator:
    """Minimal mocked single-element Playwright locator returned by .first or .nth(idx)."""

    def __init__(self, label: str, log: List[Tuple[str, Any]]) -> None:
        self._label = label
        self._log = log

    async def click(self, timeout: Optional[int] = None, force: bool = False) -> None:
        self._log.append(("click", self._label, timeout, force))

    async def fill(self, text: str) -> None:
        self._log.append(("fill", self._label, text))

    async def wait_for(self, timeout: Optional[int] = None) -> None:
        self._log.append(("wait_for", self._label, timeout))


class _FakeRoleLocator:
    """Minimal mocked Playwright get_by_role Locator tracking .first vs .nth(index)."""

    def __init__(self) -> None:
        self.calls: List[Tuple[str, Any]] = []

    @property
    def first(self) -> _FakeElementLocator:
        self.calls.append(("selector", "first"))
        return _FakeElementLocator("first", self.calls)

    def nth(self, index: int) -> _FakeElementLocator:
        self.calls.append(("selector", ("nth", index)))
        return _FakeElementLocator(f"nth:{index}", self.calls)


class _FakeRolePage:
    """Minimal mocked Playwright Page exposing get_by_role and wait helpers."""

    def __init__(self) -> None:
        self.context = None
        self.role_requests: List[Dict[str, Any]] = []
        self.locator_obj = _FakeRoleLocator()

    def get_by_role(self, role: str, name: str = "", exact: bool = False) -> _FakeRoleLocator:
        self.role_requests.append({"role": role, "name": name, "exact": exact})
        return self.locator_obj

    async def wait_for_load_state(self, *args: Any, **kwargs: Any) -> None:
        return None


@pytest.mark.asyncio
async def test_role_actions_support_nth_and_preserve_default_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """nth=None uses .first; nth=0 and nth=2 use .nth(0) and .nth(2) across click/type/wait."""
    from webai_playwright import playwright_actions as pw

    async def _noop_wait(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(pw, "_post_action_wait", _noop_wait)

    # 1) nth=None -> preserves .first across all 3 helpers
    page_first = _FakeRolePage()
    assert await pw.click_by_role(page_first, "button", "Delete") is True
    assert await pw.type_by_role(page_first, "textbox", "Email", "a@b.com", nth=None) is True
    assert await pw.wait_for_role(page_first, "button", "Save", timeout_ms=2500, nth=None) is True
    assert [c for c in page_first.locator_obj.calls if c[0] == "selector"] == [
        ("selector", "first"),
        ("selector", "first"),
        ("selector", "first"),
    ]

    # 2) nth=0 -> .nth(0)
    page_nth0 = _FakeRolePage()
    assert await pw.click_by_role(page_nth0, "button", "Delete", exact=True, nth=0) is True
    assert await pw.type_by_role(page_nth0, "textbox", "Email", "first@b.com", nth=0) is True
    assert await pw.wait_for_role(page_nth0, "button", "Save", exact=True, timeout_ms=3000, nth=0) is True
    assert [c for c in page_nth0.locator_obj.calls if c[0] == "selector"] == [
        ("selector", ("nth", 0)),
        ("selector", ("nth", 0)),
        ("selector", ("nth", 0)),
    ]

    # 3) nth=2 -> .nth(2)
    page_nth2 = _FakeRolePage()
    assert await pw.click_by_role(page_nth2, "button", "Delete", nth=2) is True
    assert await pw.type_by_role(page_nth2, "textbox", "Email", "third@b.com", nth=2) is True
    assert await pw.wait_for_role(page_nth2, "button", "Save", timeout_ms=4000, nth=2) is True
    assert [c for c in page_nth2.locator_obj.calls if c[0] == "selector"] == [
        ("selector", ("nth", 2)),
        ("selector", ("nth", 2)),
        ("selector", ("nth", 2)),
    ]
    assert ("fill", "nth:2", "third@b.com") in page_nth2.locator_obj.calls
    assert ("wait_for", "nth:2", 4000) in page_nth2.locator_obj.calls


@pytest.mark.parametrize("bad_nth", [-1, -5, True, False, "0", 1.5])
@pytest.mark.asyncio
async def test_role_actions_reject_invalid_nth(bad_nth: Any) -> None:
    """Negative, boolean, or non-integer nth raises ValueError before clicking/typing/waiting."""
    from webai_playwright import playwright_actions as pw

    page = _FakeRolePage()
    with pytest.raises(ValueError):
        await pw.click_by_role(page, "button", "Delete", nth=bad_nth)
    with pytest.raises(ValueError):
        await pw.type_by_role(page, "textbox", "Email", "hi", nth=bad_nth)
    with pytest.raises(ValueError):
        await pw.wait_for_role(page, "button", "Save", nth=bad_nth)
    assert page.locator_obj.calls == []


@pytest.mark.asyncio
async def test_ai_dispatch_forwards_nth_to_role_actions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ai._dispatch_command forwards args.get('nth') for clickByRole, typeByRole, and waitForRole."""
    from webai_playwright import playwright_actions as pw

    ai_mod = importlib.import_module("webai_playwright.ai")

    async def _noop_wait(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(pw, "_post_action_wait", _noop_wait)

    page = _FakeRolePage()
    assert await ai_mod._dispatch_command(
        page,
        {"name": "clickByRole", "arguments": {"role": "button", "name": "Delete", "nth": 2}},
    ) is True
    assert await ai_mod._dispatch_command(
        page,
        {"name": "typeByRole", "arguments": {"role": "textbox", "name": "Email", "text": "x@y.z", "nth": 0}},
    ) is True
    assert await ai_mod._dispatch_command(
        page,
        {"name": "waitForRole", "arguments": {"role": "button", "name": "Done", "timeoutMs": 1500, "nth": 2}},
    ) is True

    assert [c for c in page.locator_obj.calls if c[0] == "selector"] == [
        ("selector", ("nth", 2)),
        ("selector", ("nth", 0)),
        ("selector", ("nth", 2)),
    ]

    # Omitting nth keeps .first default unchanged
    page_default = _FakeRolePage()
    await ai_mod._dispatch_command(
        page_default,
        {"name": "clickByRole", "arguments": {"role": "button", "name": "Delete"}},
    )
    assert [c for c in page_default.locator_obj.calls if c[0] == "selector"] == [("selector", "first")]
