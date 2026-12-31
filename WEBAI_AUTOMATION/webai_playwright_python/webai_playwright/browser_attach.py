"""
Opt-in live-browser attachment over CDP (Playwright MCP extension/CDP-mode parity).

Isolated helper module (Rule 9). Attaching is strictly opt-in via the
``WEBAI_CDP_ENDPOINT`` environment variable (default OFF); with it unset, all
runners keep launching their own ephemeral browser exactly as before.

Safety contract: callers receive the attached ``browser``/``context``/``page`` and
MUST NOT close them — a live, user-owned Chromium session is being reused.
``job_recorder.finalize_job_recording(..., attached_browser=True)`` enforces this
by skipping context teardown, failure screenshots, and storage-state capture.
"""
from __future__ import annotations

import asyncio
import os
import re
from typing import Any, Optional, Tuple

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

_CDP_ENDPOINT_RE: "re.Pattern[str]" = re.compile(r"^(https?|wss?)://[^\s]+$")


def resolve_attach_config() -> Optional[str]:
    """Return the stripped ``WEBAI_CDP_ENDPOINT`` value, or ``None`` when attaching is OFF."""
    raw = (os.getenv("WEBAI_CDP_ENDPOINT") or "").strip()
    return raw or None


async def _pick_or_create_context(browser: Any) -> Any:
    """Reuse the attached browser's first context or create a new one (never closes anything)."""
    contexts = getattr(browser, "contexts", None) or []
    if contexts:
        return contexts[0]
    new_context_fn = getattr(browser, "new_context", None)
    if not callable(new_context_fn):
        raise RuntimeError("Connected CDP browser has no contexts and cannot create one.")
    return await new_context_fn()


async def _pick_or_create_page(context: Any) -> Any:
    """Reuse the context's first open page or create a new one (MagicMock-safe is_closed check)."""
    pages = getattr(context, "pages", None) or []
    for candidate in pages:
        is_closed_fn = getattr(candidate, "is_closed", None)
        if callable(is_closed_fn):
            try:
                # Strict ``is True`` comparison so MagicMock-based mocks stay "open".
                if is_closed_fn() is True:
                    continue
            except (TypeError, RuntimeError):
                continue
        return candidate
    new_page_fn = getattr(context, "new_page", None)
    if not callable(new_page_fn):
        raise RuntimeError("Attached CDP context cannot create pages.")
    return await new_page_fn()


async def connect_attached_browser(pw: Any, endpoint: str) -> Tuple[Any, Any, Any]:
    """
    Connect to a live Chromium browser over CDP and reuse its default context/page.

    Returns ``(browser, context, page)`` for the caller's run; nothing is closed
    here and callers must not close it either (see module docstring). Raises
    ``ValueError`` for malformed endpoints and ``RuntimeError`` when connecting is
    impossible.
    """
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise ValueError("CDP endpoint must be a non-empty string like 'http://127.0.0.1:9222'.")
    cleaned = endpoint.strip()
    if not _CDP_ENDPOINT_RE.match(cleaned):
        raise ValueError(
            f"Invalid CDP endpoint '{cleaned}'. Expected a URL like 'http://127.0.0.1:9222'."
        )
    chromium = getattr(pw, "chromium", None)
    connect_fn = getattr(chromium, "connect_over_cdp", None)
    if not callable(connect_fn):
        raise RuntimeError("Playwright chromium.connect_over_cdp is unavailable; cannot attach.")
    try:
        browser = await connect_fn(cleaned)
    except (
        PlaywrightError,
        PlaywrightTimeoutError,
        asyncio.TimeoutError,
        TimeoutError,
        RuntimeError,
        OSError,
        TypeError,
        ValueError,
    ) as exc:
        raise RuntimeError(f"Could not attach to the live browser at {cleaned}: {exc}") from exc
    context = await _pick_or_create_context(browser)
    page = await _pick_or_create_page(context)
    return browser, context, page
