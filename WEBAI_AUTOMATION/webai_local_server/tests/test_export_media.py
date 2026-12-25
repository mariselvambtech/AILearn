"""
TDVC Unit Tests for On-Demand PDF & Screenshot Capture (`webai_playwright.export_media`):
- save_page_pdf (path safety, parent dir creation, format validation, Chromium/Playwright errors)
- take_page_screenshot (in-memory & file-backed capture, base64 metadata, size cap, path safety)
- ai._dispatch_command wiring for savePagePdf / save_page_pdf / takePageScreenshot / take_page_screenshot
"""
from __future__ import annotations

import base64
import importlib
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest
from playwright.async_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError

# Ensure webai_playwright_python is importable when running from webai_local_server/tests
REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

export_media = importlib.import_module("webai_playwright.export_media")
ai_mod = importlib.import_module("webai_playwright.ai")


class FakeExportPage:
    """Mock Playwright Page supporting pdf() and screenshot()."""

    def __init__(
        self,
        url: str = "https://example.test/report",
        *,
        pdf_bytes: bytes = b"%PDF-1.4\n%fake\n",
        screenshot_bytes: bytes = b"\x89PNG\r\n\x1a\nfake-png",
        pdf_error: Optional[Exception] = None,
        screenshot_error: Optional[Exception] = None,
    ) -> None:
        self.url = url
        self.context: Any = None
        self.pdf_bytes = pdf_bytes
        self.screenshot_bytes = screenshot_bytes
        self.pdf_error = pdf_error
        self.screenshot_error = screenshot_error
        self.pdf_calls: List[Dict[str, Any]] = []
        self.screenshot_calls: List[Dict[str, Any]] = []

    def is_closed(self) -> bool:
        return False

    async def pdf(self, **kwargs: Any) -> bytes:
        self.pdf_calls.append(dict(kwargs))
        if self.pdf_error is not None:
            raise self.pdf_error
        out_path = kwargs.get("path")
        if out_path:
            Path(out_path).write_bytes(self.pdf_bytes)
        return self.pdf_bytes

    async def screenshot(self, **kwargs: Any) -> bytes:
        self.screenshot_calls.append(dict(kwargs))
        if self.screenshot_error is not None:
            raise self.screenshot_error
        out_path = kwargs.get("path")
        if out_path:
            Path(out_path).write_bytes(self.screenshot_bytes)
        return self.screenshot_bytes


@pytest.mark.asyncio
async def test_save_page_pdf_success_relative_and_allowed_root(tmp_path: Path) -> None:
    page = FakeExportPage()
    export_root = tmp_path / "exports"

    res = await export_media.save_page_pdf(
        page,
        output_path="nested/dir/summary.pdf",
        format="letter",
        print_background=False,
        allowed_roots=[export_root],
    )

    expected_path = (export_root / "nested" / "dir" / "summary.pdf").resolve()
    assert res["success"] is True
    assert Path(res["path"]) == expected_path
    assert expected_path.is_file()
    assert expected_path.read_bytes() == page.pdf_bytes
    assert res["bytes"] == len(page.pdf_bytes)
    assert res["format"] == "Letter"
    assert res["print_background"] is False
    assert page.pdf_calls == [
        {
            "path": str(expected_path),
            "format": "Letter",
            "print_background": False,
        }
    ]


@pytest.mark.asyncio
async def test_save_page_pdf_uses_default_export_dir_when_unconfigured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    default_dir = (tmp_path / "recordings").resolve()
    monkeypatch.setattr(export_media, "DEFAULT_EXPORT_DIR", default_dir)

    page = FakeExportPage()
    res = await export_media.save_page_pdf(page, output_path="invoice.pdf")

    expected = (default_dir / "invoice.pdf").resolve()
    assert res["success"] is True
    assert Path(res["path"]) == expected
    assert expected.is_file()


@pytest.mark.asyncio
async def test_save_page_pdf_rejects_invalid_paths_and_traversal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    export_root = (tmp_path / "exports").resolve()
    export_root.mkdir(parents=True)
    outside_dir = (tmp_path / "outside").resolve()
    outside_dir.mkdir(parents=True)
    existing_sub = export_root / "existing_dir"
    existing_sub.mkdir()

    page = FakeExportPage()

    for bad_path in ("", "   ", "bad\x00name.pdf", ".", ".."):
        with pytest.raises(ValueError):
            await export_media.save_page_pdf(page, bad_path, allowed_roots=[export_root])

    with pytest.raises(PermissionError):
        await export_media.save_page_pdf(
            page,
            "../outside/escaped.pdf",
            allowed_roots=[export_root],
        )

    with pytest.raises(PermissionError):
        await export_media.save_page_pdf(
            page,
            str(outside_dir / "new_subdir" / "escaped.pdf"),
            allowed_roots=[export_root],
        )
    # Parent directory must NOT be created outside allowed root on rejection
    assert not (outside_dir / "new_subdir").exists()

    with pytest.raises(ValueError):
        await export_media.save_page_pdf(page, existing_sub, allowed_roots=[export_root])

    with pytest.raises(ValueError):
        await export_media.save_page_pdf(page, "ok.pdf", format="PosterSize", allowed_roots=[export_root])

    with pytest.raises(ValueError):
        await export_media.save_page_pdf(None, "ok.pdf", allowed_roots=[export_root])  # type: ignore[arg-type]

    assert page.pdf_calls == []


@pytest.mark.asyncio
async def test_save_page_pdf_env_root_containment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_root = (tmp_path / "env_exports").resolve()
    outside = (tmp_path / "forbidden.pdf").resolve()
    monkeypatch.setenv("WEBAI_EXPORT_ROOT", str(env_root))

    page = FakeExportPage()
    with pytest.raises(PermissionError):
        await export_media.save_page_pdf(page, str(outside))

    ok = await export_media.save_page_pdf(page, "report.pdf")
    assert ok["success"] is True
    assert Path(ok["path"]) == (env_root / "report.pdf").resolve()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc",
    [
        PlaywrightError("PDF generation is only supported for headless Chromium"),
        PlaywrightTimeoutError("Timed out generating PDF"),
        NotImplementedError("Not supported"),
        OSError("Disk full"),
    ],
)
async def test_save_page_pdf_handles_runtime_errors_gracefully(
    tmp_path: Path,
    exc: Exception,
) -> None:
    export_root = (tmp_path / "exports").resolve()
    page = FakeExportPage(pdf_error=exc)

    res = await export_media.save_page_pdf(
        page,
        "fail.pdf",
        allowed_roots=[export_root],
    )
    assert res["success"] is False
    assert Path(res["path"]) == (export_root / "fail.pdf").resolve()
    assert type(exc).__name__ in res["error"]
    assert str(exc) in res["error"]


@pytest.mark.asyncio
async def test_take_page_screenshot_in_memory_and_file_backed(tmp_path: Path) -> None:
    png_data = b"\x89PNG\r\n\x1a\ncapture-payload"
    page = FakeExportPage(screenshot_bytes=png_data)

    mem_res = await export_media.take_page_screenshot(page)
    assert mem_res["success"] is True
    assert mem_res["path"] is None
    assert mem_res["bytes"] == len(png_data)
    assert mem_res["mime_type"] == "image/png"
    assert mem_res["full_page"] is True
    assert mem_res["base64"] == base64.b64encode(png_data).decode("ascii")
    assert page.screenshot_calls[-1] == {"full_page": True}

    export_root = (tmp_path / "shots").resolve()
    file_res = await export_media.take_page_screenshot(
        page,
        output_path="sub/view.png",
        full_page=False,
        allowed_roots=[export_root],
    )
    expected = (export_root / "sub" / "view.png").resolve()
    assert file_res["success"] is True
    assert Path(file_res["path"]) == expected
    assert expected.read_bytes() == png_data
    assert file_res["bytes"] == len(png_data)
    assert file_res["full_page"] is False
    assert file_res["base64"] == base64.b64encode(png_data).decode("ascii")
    assert page.screenshot_calls[-1] == {"path": str(expected), "full_page": False}


@pytest.mark.asyncio
async def test_take_page_screenshot_omits_oversized_base64_and_validates_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(export_media, "MAX_INLINE_BASE64_BYTES", 8)
    page = FakeExportPage(screenshot_bytes=b"0123456789ABCDEF")
    export_root = (tmp_path / "shots").resolve()

    large_res = await export_media.take_page_screenshot(
        page,
        output_path="large.png",
        allowed_roots=[export_root],
    )
    assert large_res["success"] is True
    assert large_res["bytes"] == 16
    assert large_res["base64"] is None
    assert large_res["base64_omitted_reason"] == "exceeds_max_bytes"

    with pytest.raises(PermissionError):
        await export_media.take_page_screenshot(
            page,
            output_path="../escape.png",
            allowed_roots=[export_root],
        )

    with pytest.raises(ValueError):
        await export_media.take_page_screenshot(
            page,
            output_path="bad\x00shot.png",
            allowed_roots=[export_root],
        )

    err_page = FakeExportPage(screenshot_error=PlaywrightTimeoutError("Screenshot timeout"))
    err_res = await export_media.take_page_screenshot(err_page)
    assert err_res["success"] is False
    assert err_res["path"] is None
    assert "Timeout" in err_res["error"]


@pytest.mark.asyncio
async def test_ai_dispatch_wires_export_media_commands(tmp_path: Path) -> None:
    export_root = (tmp_path / "dispatch_exports").resolve()
    page1 = FakeExportPage("https://example.test/tab1")
    page2 = FakeExportPage("https://example.test/tab2")

    class FakeContext:
        pages = [page1, page2]

    page1.context = FakeContext()
    page2.context = FakeContext()

    res_pdf_camel = await ai_mod._dispatch_command(
        page1,
        {
            "name": "savePagePdf",
            "arguments": {
                "outputPath": "camel.pdf",
                "format": "A4",
                "printBackground": True,
                "allowedRoots": [str(export_root)],
            },
        },
    )
    assert res_pdf_camel["success"] is True
    assert Path(res_pdf_camel["path"]) == (export_root / "camel.pdf").resolve()
    assert len(page2.pdf_calls) == 1
    assert len(page1.pdf_calls) == 0

    res_pdf_snake = await ai_mod._dispatch_command(
        page1,
        {
            "name": "save_page_pdf",
            "arguments": {
                "output_path": "snake.pdf",
                "format": "Letter",
                "print_background": False,
                "allowed_roots": [str(export_root)],
            },
        },
    )
    assert res_pdf_snake["success"] is True
    assert res_pdf_snake["format"] == "Letter"
    assert res_pdf_snake["print_background"] is False
    assert len(page2.pdf_calls) == 2

    res_shot_camel = await ai_mod._dispatch_command(
        page1,
        {
            "name": "takePageScreenshot",
            "arguments": {
                "outputPath": "shot.png",
                "fullPage": False,
                "allowedRoots": [str(export_root)],
            },
        },
    )
    assert res_shot_camel["success"] is True
    assert Path(res_shot_camel["path"]) == (export_root / "shot.png").resolve()
    assert res_shot_camel["full_page"] is False
    assert len(page2.screenshot_calls) == 1

    res_shot_snake = await ai_mod._dispatch_command(
        page1,
        {
            "name": "take_page_screenshot",
            "arguments": {"full_page": True},
        },
    )
    assert res_shot_snake["success"] is True
    assert res_shot_snake["path"] is None
    assert res_shot_snake["full_page"] is True
    assert len(page2.screenshot_calls) == 2
