"""
TDVC Unit Tests for Native Playwright Action Handlers:
- handle_dialog (accept, dismiss, prompt_text, safe one-shot listener / timeout cleanup)
- file_upload (path validation, locator.set_input_files, expect_file_chooser fallback)
- hover (hover, hover_by_text, hover_target)
- ai._dispatch_command & ai._execute_command wiring
"""
from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pytest

# Ensure webai_playwright_python is importable when running from webai_local_server/tests
REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

ai_mod = importlib.import_module("webai_playwright.ai")
pw = importlib.import_module("webai_playwright.playwright_actions")


class FakeLocator:
    """Mock Playwright Locator supporting hover, click, and set_input_files."""

    def __init__(
        self,
        description: str,
        *,
        set_input_files_error: Optional[Exception] = None,
        hover_error: Optional[Exception] = None,
    ) -> None:
        self.description = description
        self.set_input_files_error = set_input_files_error
        self.hover_error = hover_error
        self.hovered: List[Dict[str, Any]] = []
        self.clicked: List[Dict[str, Any]] = []
        self.uploaded_files: List[Any] = []

    @property
    def first(self) -> "FakeLocator":
        return self

    async def hover(self, **kwargs: Any) -> None:
        if self.hover_error is not None:
            raise self.hover_error
        self.hovered.append(kwargs)

    async def click(self, **kwargs: Any) -> None:
        self.clicked.append(kwargs)

    async def set_input_files(self, files: Any, **kwargs: Any) -> None:
        if self.set_input_files_error is not None:
            raise self.set_input_files_error
        self.uploaded_files.append((files, kwargs))


class FakeDialog:
    """Mock Playwright Dialog supporting accept(prompt_text) and dismiss()."""

    def __init__(self, dialog_type: str = "confirm", message: str = "Proceed?") -> None:
        self.type = dialog_type
        self.message = message
        self.accepted_with: List[Optional[str]] = []
        self.dismissed: int = 0

    async def accept(self, prompt_text: Optional[str] = None) -> None:
        self.accepted_with.append(prompt_text)

    async def dismiss(self) -> None:
        self.dismissed += 1


class FakeFileChooser:
    """Mock Playwright FileChooser."""

    def __init__(self) -> None:
        self.files_set: List[Any] = []

    async def set_files(self, files: Any) -> None:
        self.files_set.append(files)


class FakeFileChooserContext:
    """Async context manager mimicking page.expect_file_chooser(timeout=...)."""

    def __init__(self, chooser: FakeFileChooser) -> None:
        self._chooser = chooser
        self.value: asyncio.Future[FakeFileChooser] = asyncio.get_running_loop().create_future()

    async def __aenter__(self) -> "FakeFileChooserContext":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if exc is None and not self.value.done():
            self.value.set_result(self._chooser)


class FakePage:
    """Mock Playwright Page for dialog, file upload, and hover tests."""

    def __init__(self, url: str = "https://example.test/") -> None:
        self.url = url
        self.context = None
        self.listeners: Dict[str, List[Callable[..., Any]]] = {}
        self.removed_listeners: List[tuple[str, Callable[..., Any]]] = []
        self.locators: Dict[str, FakeLocator] = {}
        self.chooser = FakeFileChooser()
        self.expect_file_chooser_calls: List[Optional[int]] = []

    def on(self, event: str, handler: Callable[..., Any]) -> None:
        self.listeners.setdefault(event, []).append(handler)

    def remove_listener(self, event: str, handler: Callable[..., Any]) -> None:
        self.removed_listeners.append((event, handler))
        handlers = self.listeners.get(event, [])
        if handler in handlers:
            handlers.remove(handler)

    async def emit_dialog(self, dialog: FakeDialog) -> None:
        for handler in list(self.listeners.get("dialog", [])):
            res = handler(dialog)
            if asyncio.iscoroutine(res):
                await res

    def register_locator(self, key: str, locator: FakeLocator) -> FakeLocator:
        self.locators[key] = locator
        return locator

    def _get_or_create(self, key: str) -> FakeLocator:
        if key not in self.locators:
            self.locators[key] = FakeLocator(key)
        return self.locators[key]

    def locator(self, selector: str) -> FakeLocator:
        return self._get_or_create(f"locator:{selector}")

    def get_by_text(self, text: str, exact: bool = False) -> FakeLocator:
        return self._get_or_create(f"text:{text}:{exact}")

    def get_by_label(self, label: str, exact: bool = False) -> FakeLocator:
        return self._get_or_create(f"label:{label}:{exact}")

    def get_by_placeholder(self, placeholder: str, exact: bool = False) -> FakeLocator:
        return self._get_or_create(f"placeholder:{placeholder}:{exact}")

    def get_by_role(self, role: str, name: Optional[str] = None, exact: bool = False) -> FakeLocator:
        return self._get_or_create(f"role:{role}:{name}:{exact}")

    def get_by_test_id(self, test_id: str) -> FakeLocator:
        return self._get_or_create(f"test-id:{test_id}")

    def expect_file_chooser(self, timeout: Optional[int] = None) -> FakeFileChooserContext:
        self.expect_file_chooser_calls.append(timeout)
        return FakeFileChooserContext(self.chooser)

    async def wait_for_load_state(self, state: str, timeout: int = 0) -> None:
        return None


# =============================================================================
# handle_dialog tests
# =============================================================================

@pytest.mark.asyncio
async def test_handle_dialog_prearm_accept_and_auto_detach() -> None:
    page = FakePage()
    res = await pw.handle_dialog(page, action="accept")
    assert res["armed"] is True
    assert res["action"] == "accept"
    assert len(page.listeners.get("dialog", [])) == 1

    dialog = FakeDialog(dialog_type="alert", message="Saved!")
    await page.emit_dialog(dialog)

    assert dialog.accepted_with == [None]
    assert dialog.dismissed == 0
    assert page.listeners.get("dialog", []) == []


@pytest.mark.asyncio
async def test_handle_dialog_dismiss_and_prompt_text_and_no_leak() -> None:
    page = FakePage()

    # Arm once, then re-arm with prompt text: old handler must be removed cleanly
    await pw.handle_dialog(page, action="dismiss")
    assert len(page.listeners.get("dialog", [])) == 1

    res = await pw.handle_dialog(page, action="accept", prompt_text="Alice")
    assert res["armed"] is True
    assert res["prompt_text"] == "Alice"
    assert len(page.listeners.get("dialog", [])) == 1
    assert len(page.removed_listeners) == 1

    prompt_dialog = FakeDialog(dialog_type="prompt", message="Enter name")
    await page.emit_dialog(prompt_dialog)
    assert prompt_dialog.accepted_with == ["Alice"]
    assert page.listeners.get("dialog", []) == []

    # Now test dismiss
    await pw.handle_dialog(page, action="dismiss")
    confirm_dialog = FakeDialog(dialog_type="confirm", message="Delete?")
    await page.emit_dialog(confirm_dialog)
    assert confirm_dialog.dismissed == 1
    assert confirm_dialog.accepted_with == []


@pytest.mark.asyncio
async def test_handle_dialog_wait_for_dialog_success_and_timeout_cleanup() -> None:
    page = FakePage()

    async def trigger_soon() -> None:
        await asyncio.sleep(0.02)
        await page.emit_dialog(FakeDialog(dialog_type="confirm", message="Confirm order?"))

    task = asyncio.create_task(trigger_soon())
    res = await pw.handle_dialog(page, action="accept", timeout_ms=1000, wait_for_dialog=True)
    await task

    assert res["handled"] is True
    assert res["action"] == "accept"
    assert res["dialog_type"] == "confirm"
    assert res["message"] == "Confirm order?"
    assert page.listeners.get("dialog", []) == []

    # Timeout case must raise TimeoutError and still remove listener
    with pytest.raises((TimeoutError, asyncio.TimeoutError)):
        await pw.handle_dialog(page, action="dismiss", timeout_ms=30, wait_for_dialog=True)
    assert page.listeners.get("dialog", []) == []


@pytest.mark.asyncio
async def test_handle_dialog_invalid_action_raises_value_error() -> None:
    page = FakePage()
    with pytest.raises(ValueError, match="Invalid dialog action"):
        await pw.handle_dialog(page, action="ignore")


# =============================================================================
# file_upload tests
# =============================================================================

@pytest.mark.asyncio
async def test_file_upload_direct_set_input_files_single_and_multiple(tmp_path: Path) -> None:
    file_a = tmp_path / "resume.pdf"
    file_b = tmp_path / "cover.txt"
    file_a.write_text("pdf-bytes", encoding="utf-8")
    file_b.write_text("cover-bytes", encoding="utf-8")

    page = FakePage()
    res = await pw.file_upload(
        page,
        target={"by": "label", "label": "Upload Resume"},
        file_paths=[str(file_a), str(file_b)],
        allowed_roots=[tmp_path],
    )

    assert res["success"] is True
    assert res["method"] == "set_input_files"
    assert res["files"] == [str(file_a.resolve()), str(file_b.resolve())]

    loc = page.locators["label:Upload Resume:False"]
    assert len(loc.uploaded_files) == 1
    assert loc.uploaded_files[0][0] == [str(file_a.resolve()), str(file_b.resolve())]


@pytest.mark.asyncio
async def test_file_upload_fallback_to_file_chooser(tmp_path: Path) -> None:
    file_a = tmp_path / "avatar.png"
    file_a.write_bytes(b"pngdata")

    page = FakePage()
    trigger_loc = FakeLocator(
        "locator:#upload-btn",
        set_input_files_error=RuntimeError("Error: Node is not an HTMLInputElement"),
    )
    page.register_locator("locator:#upload-btn", trigger_loc)

    res = await pw.file_upload(
        page,
        target="#upload-btn",
        file_paths=str(file_a),
        timeout_ms=2500,
    )

    assert res["success"] is True
    assert res["method"] == "file_chooser"
    assert res["files"] == [str(file_a.resolve())]
    assert len(trigger_loc.clicked) == 1
    assert page.expect_file_chooser_calls == [2500]
    assert page.chooser.files_set == [[str(file_a.resolve())]]


@pytest.mark.asyncio
async def test_file_upload_path_validation_errors(tmp_path: Path) -> None:
    page = FakePage()

    # Empty path / list
    with pytest.raises(ValueError):
        await pw.file_upload(page, target="#upload", file_paths=[])

    with pytest.raises(ValueError):
        await pw.file_upload(page, target="#upload", file_paths="   ")

    # Missing file
    with pytest.raises(FileNotFoundError):
        await pw.file_upload(page, target="#upload", file_paths=str(tmp_path / "missing.txt"))

    # Directory instead of file
    subdir = tmp_path / "nested"
    subdir.mkdir()
    with pytest.raises(ValueError):
        await pw.file_upload(page, target="#upload", file_paths=str(subdir))

    # Traversal outside allowed_roots
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    secret = outside_dir / "secret.txt"
    secret.write_text("nope", encoding="utf-8")
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    with pytest.raises(PermissionError):
        await pw.file_upload(
            page,
            target="#upload",
            file_paths=str(sandbox / ".." / "outside" / "secret.txt"),
            allowed_roots=[sandbox],
        )


# =============================================================================
# hover tests
# =============================================================================

@pytest.mark.asyncio
async def test_hover_variants() -> None:
    page = FakePage()

    assert await pw.hover(page, "#nav-menu") is True
    assert len(page.locators["locator:#nav-menu"].hovered) == 1

    assert await pw.hover_by_text(page, "Account", exact=True) is True
    assert len(page.locators["text:Account:True"].hovered) == 1

    assert await pw.hover_target(
        page,
        {"by": "role", "role": "menuitem", "name": "Settings", "exact": True},
        timeout_ms=3200,
    ) is True
    assert page.locators["role:menuitem:Settings:True"].hovered == [{"timeout": 3200}]

    assert await pw.hover_target(
        page,
        [{"type": "text", "value": "Fallback"}, {"type": "test-id", "value": "menu-id"}],
    ) is True
    assert len(page.locators["test-id:menu-id"].hovered) == 1

    with pytest.raises(ValueError):
        await pw.hover_by_text(page, "   ")


# =============================================================================
# ai._dispatch_command & ai._execute_command wiring tests
# =============================================================================

@pytest.mark.asyncio
async def test_ai_dispatch_wires_native_actions(tmp_path: Path) -> None:
    upload_file = tmp_path / "doc.txt"
    upload_file.write_text("hello", encoding="utf-8")

    page1 = FakePage("https://example.test/one")
    page2 = FakePage("https://example.test/two")

    class FakeContext:
        pages = [page1, page2]

    page1.context = FakeContext()
    page2.context = FakeContext()

    # hoverByText (emitted by local_webai_server_guided.py)
    res_hover_text = await ai_mod._dispatch_command(
        page1,
        {"name": "hoverByText", "arguments": {"text": "Products", "exact": False}},
    )
    assert res_hover_text is True
    assert len(page2.locators["text:Products:False"].hovered) == 1

    # hover
    res_hover = await ai_mod._dispatch_command(
        page1,
        {"name": "hover", "arguments": {"target": {"by": "label", "label": "Profile"}}},
    )
    assert res_hover is True
    assert len(page2.locators["label:Profile:False"].hovered) == 1

    # handleDialog
    res_dialog = await ai_mod._dispatch_command(
        page1,
        {"name": "handleDialog", "arguments": {"action": "accept", "promptText": "yes"}},
    )
    assert res_dialog["armed"] is True
    assert res_dialog["prompt_text"] == "yes"
    assert len(page2.listeners.get("dialog", [])) == 1

    # fileUpload
    res_upload = await ai_mod._dispatch_command(
        page1,
        {
            "name": "fileUpload",
            "arguments": {
                "target": {"by": "test-id", "value": "avatar-input"},
                "filePaths": str(upload_file),
            },
        },
    )
    assert res_upload["success"] is True
    assert res_upload["method"] == "set_input_files"
    assert len(page2.locators["test-id:avatar-input"].uploaded_files) == 1

    # _execute_command wraps TimeoutError from handle_dialog(wait_for_dialog=True)
    timeout_res = await ai_mod._execute_command(
        page1,
        {"name": "handle_dialog", "arguments": {"action": "accept", "wait_for_dialog": True, "timeout_ms": 25}},
    )
    assert timeout_res["success"] is False
    assert "Timeout" in timeout_res["error"]
