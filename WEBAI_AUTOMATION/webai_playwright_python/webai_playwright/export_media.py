"""
On-demand PDF and screenshot capture helpers for Playwright pages.

Isolated helper module (Rule 9) providing path-validated ``save_page_pdf`` and
``take_page_screenshot`` primitives without mutating core execution loops.
"""
from __future__ import annotations

import asyncio
import base64
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

from playwright.async_api import (
    Error as PlaywrightError,
    Page,
    TimeoutError as PlaywrightTimeoutError,
)

from .config import LOGS_ENABLED

DEFAULT_EXPORT_DIR: Path = (Path(__file__).resolve().parent.parent / "recordings").resolve(strict=False)

SUPPORTED_PDF_FORMATS: Dict[str, str] = {
    "letter": "Letter",
    "legal": "Legal",
    "tabloid": "Tabloid",
    "ledger": "Ledger",
    "a0": "A0",
    "a1": "A1",
    "a2": "A2",
    "a3": "A3",
    "a4": "A4",
    "a5": "A5",
    "a6": "A6",
}

MAX_INLINE_BASE64_BYTES: int = 10 * 1024 * 1024

_EXPORT_RUNTIME_ERRORS = (
    PlaywrightTimeoutError,
    PlaywrightError,
    asyncio.TimeoutError,
    TimeoutError,
    NotImplementedError,
    AttributeError,
    OSError,
    RuntimeError,
)


def _resolve_export_roots(
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> List[Path]:
    """Resolve permitted export root directories from explicit args, env, or default."""
    if allowed_roots is not None:
        if isinstance(allowed_roots, (str, bytes)) or not isinstance(allowed_roots, Sequence):
            raise ValueError("allowed_roots must be a non-empty sequence of paths.")
        roots = [Path(r).expanduser().resolve(strict=False) for r in allowed_roots]
        if not roots:
            raise ValueError("allowed_roots must not be empty.")
        return roots

    env_root = (os.getenv("WEBAI_EXPORT_ROOT") or "").strip()
    if env_root:
        parts = [part.strip() for part in env_root.split(os.pathsep) if part.strip()]
        if parts:
            return [Path(part).expanduser().resolve(strict=False) for part in parts]

    return [DEFAULT_EXPORT_DIR.resolve(strict=False)]


def _validate_export_path(
    output_path: Union[str, Path],
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> Path:
    """Validate an export file path against null bytes, directory targets, and root containment."""
    if not isinstance(output_path, (str, Path)):
        raise ValueError(
            f"output_path must be a str or Path, got {type(output_path).__name__}"
        )

    raw = str(output_path)
    if "\x00" in raw or not raw.strip():
        raise ValueError(f"Invalid export path: {output_path!r}")

    cleaned = raw.strip()
    if cleaned in (".", ".."):
        raise ValueError(f"Export path must reference a file, got {output_path!r}")

    roots = _resolve_export_roots(allowed_roots=allowed_roots)
    candidate = Path(cleaned).expanduser()
    if candidate.is_absolute():
        resolved = candidate.resolve(strict=False)
    else:
        resolved = (roots[0] / candidate).resolve(strict=False)

    if not any(resolved.is_relative_to(root) for root in roots):
        raise PermissionError(
            f"Export path '{resolved}' is outside allowed export directories."
        )

    if resolved in roots or (resolved.exists() and resolved.is_dir()):
        raise ValueError(f"Export path must be a file path, not a directory: '{resolved}'")

    return resolved


def _normalize_pdf_format(pdf_format: str) -> str:
    """Normalize and validate a Chromium PDF paper format name."""
    if not isinstance(pdf_format, str) or not pdf_format.strip():
        raise ValueError(f"Invalid PDF format: {pdf_format!r}")
    key = pdf_format.strip().lower()
    canonical = SUPPORTED_PDF_FORMATS.get(key)
    if canonical is None:
        supported = ", ".join(SUPPORTED_PDF_FORMATS.values())
        raise ValueError(f"Unsupported PDF format {pdf_format!r}; expected one of: {supported}")
    return canonical


async def save_page_pdf(
    page: Page,
    output_path: Union[str, Path],
    format: str = "A4",
    print_background: bool = True,
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> Dict[str, Any]:
    """Render the current Playwright page as a PDF file inside an allowed export root.

    Playwright ``page.pdf()`` is supported only in headless Chromium; runtime and
    driver errors are caught specifically and returned as structured failure payloads.
    """
    if page is None:
        raise ValueError("Missing required 'page' argument.")

    canonical_format = _normalize_pdf_format(format)
    validated_path = _validate_export_path(output_path, allowed_roots=allowed_roots)

    try:
        validated_path.parent.mkdir(parents=True, exist_ok=True)
        raw_bytes = await page.pdf(
            path=str(validated_path),
            format=canonical_format,
            print_background=bool(print_background),
        )
        if isinstance(raw_bytes, (bytes, bytearray)):
            size_bytes = len(raw_bytes)
        elif validated_path.exists():
            size_bytes = validated_path.stat().st_size
        else:
            size_bytes = 0
        return {
            "success": True,
            "path": str(validated_path),
            "bytes": size_bytes,
            "format": canonical_format,
            "print_background": bool(print_background),
        }
    except _EXPORT_RUNTIME_ERRORS as exc:
        if LOGS_ENABLED:
            print(f"[export_media] save_page_pdf failed for '{validated_path}': {exc}")
        return {
            "success": False,
            "path": str(validated_path),
            "error": f"{type(exc).__name__}: {exc}",
        }


async def take_page_screenshot(
    page: Page,
    output_path: Optional[Union[str, Path]] = None,
    full_page: bool = True,
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> Dict[str, Any]:
    """Capture a Playwright page screenshot in memory or to a validated export path.

    Returns image metadata (``path``, ``bytes``, ``mime_type``, ``full_page``, and
    ``base64`` when payload size does not exceed ``MAX_INLINE_BASE64_BYTES``).
    """
    if page is None:
        raise ValueError("Missing required 'page' argument.")

    validated_path: Optional[Path] = None
    if output_path is not None:
        validated_path = _validate_export_path(output_path, allowed_roots=allowed_roots)

    try:
        if validated_path is not None:
            validated_path.parent.mkdir(parents=True, exist_ok=True)
            raw_bytes = await page.screenshot(
                path=str(validated_path),
                full_page=bool(full_page),
            )
        else:
            raw_bytes = await page.screenshot(full_page=bool(full_page))

        if isinstance(raw_bytes, (bytes, bytearray)):
            data_bytes = bytes(raw_bytes)
        elif validated_path is not None and validated_path.exists():
            data_bytes = validated_path.read_bytes()
        else:
            data_bytes = b""

        size_bytes = len(data_bytes)
        result: Dict[str, Any] = {
            "success": True,
            "path": str(validated_path) if validated_path is not None else None,
            "bytes": size_bytes,
            "mime_type": "image/png",
            "full_page": bool(full_page),
        }
        if size_bytes > MAX_INLINE_BASE64_BYTES:
            result["base64"] = None
            result["base64_omitted_reason"] = "exceeds_max_bytes"
        else:
            result["base64"] = base64.b64encode(data_bytes).decode("ascii") if data_bytes else ""
        return result
    except _EXPORT_RUNTIME_ERRORS as exc:
        if LOGS_ENABLED:
            print(f"[export_media] take_page_screenshot failed: {exc}")
        return {
            "success": False,
            "path": str(validated_path) if validated_path is not None else None,
            "error": f"{type(exc).__name__}: {exc}",
        }
