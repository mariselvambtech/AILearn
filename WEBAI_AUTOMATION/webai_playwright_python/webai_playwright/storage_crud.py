"""
Isolated browser storage CRUD utilities (Rule 9) for Playwright ``cookies``,
``localStorage``, and ``sessionStorage``.

All read/list operations enforce the Decision 45 privacy fail-closed gate via
``_is_private_target`` before touching the browser context or page DOM.
"""
from __future__ import annotations

import asyncio
from collections.abc import Sequence
import inspect
import math
from typing import Any, Dict, List, Optional, Tuple, Type, Union
from urllib.parse import urlparse

_PLAYWRIGHT_ERRORS: Tuple[Type[BaseException], ...]
try:
    from playwright.async_api import Error as _PlaywrightError

    _PLAYWRIGHT_ERRORS = (_PlaywrightError,)
except ImportError:
    _PLAYWRIGHT_ERRORS = ()

_HANDLED_ERRORS: Tuple[Type[BaseException], ...] = (
    AttributeError,
    TypeError,
    ValueError,
    RuntimeError,
    OSError,
    TimeoutError,
    asyncio.TimeoutError,
) + _PLAYWRIGHT_ERRORS

_SAME_SITE_VALUES = frozenset({"Strict", "Lax", "None"})
_WEB_STORAGE_NAMES = frozenset({"localStorage", "sessionStorage"})
_PRIVACY_BLOCKED_MSG = (
    "Storage reads are disabled during private/auth-marked tasks (Decision 45)."
)


def _error(message: str) -> Dict[str, Any]:
    """Return a structured failure payload."""
    return {"ok": False, "error": message}


def _privacy_blocked() -> Dict[str, Any]:
    """Return the Decision 45 fail-closed payload for privacy-gated reads."""
    return {
        "ok": False,
        "privacy_blocked": True,
        "error": _PRIVACY_BLOCKED_MSG,
    }


async def _maybe_await(result: Any) -> Any:
    """Await ``result`` when awaitable, otherwise return it directly (sync/mock-safe)."""
    if inspect.isawaitable(result):
        return await result
    return result


def _has_private_flag(obj: Any) -> bool:
    """Return True when ``obj`` or its attached telemetry explicitly marks ``private_task``."""
    if obj is None:
        return False
    if getattr(obj, "_webai_private_task", False) is True:
        return True
    telemetry = getattr(obj, "_webai_telemetry", None)
    if getattr(telemetry, "private_task", False) is True:
        return True
    return False


def _is_private_target(target: Any, private_task: bool = False) -> bool:
    """
    Determine whether ``target`` or explicit ``private_task`` requires Decision 45 blocking.

    Returns True when ``private_task`` is truthy, or when ``target`` or
    ``target.context`` has ``_webai_private_task is True`` or
    ``_webai_telemetry.private_task is True``.
    """
    if private_task:
        return True
    if target is None:
        return False
    if _has_private_flag(target):
        return True
    ctx = getattr(target, "context", None)
    if ctx is not None and ctx is not target and _has_private_flag(ctx):
        return True
    return False


def _resolve_cookie_context(target: Any) -> Optional[Any]:
    """
    Resolve a Playwright BrowserContext from a Page or BrowserContext ``target``.

    Unwraps ``target.context`` when ``target`` is a Page, or returns ``target``
    directly when it exposes a callable ``.cookies`` method.
    """
    if target is None:
        return None
    ctx = getattr(target, "context", None)
    if ctx is not None and ctx is not target and callable(getattr(ctx, "cookies", None)):
        return ctx
    if callable(getattr(target, "cookies", None)):
        return target
    return None


def _resolve_eval_page(page: Any) -> Optional[Any]:
    """Return ``page`` when it exposes a callable ``.evaluate`` method, else ``None``."""
    if page is not None and callable(getattr(page, "evaluate", None)):
        return page
    return None


def _contains_forbidden_control_chars(text: str) -> bool:
    """Return True if ``text`` contains CR, LF, or null bytes."""
    return "\r" in text or "\n" in text or "\x00" in text


def _validate_cookie_name(name: Any) -> Optional[str]:
    """Validate cookie name; return an error string if invalid, else ``None``."""
    if not isinstance(name, str) or not name.strip() or _contains_forbidden_control_chars(name):
        return "Cookie name must be a non-empty string without CR, LF, or null bytes."
    return None


def _validate_cookie_value(value: Any) -> Optional[str]:
    """Validate cookie value; return an error string if invalid, else ``None``."""
    if not isinstance(value, str) or _contains_forbidden_control_chars(value):
        return "Cookie value must be a string without CR, LF, or null bytes."
    return None


def _validate_storage_key(key: Any) -> Optional[str]:
    """Validate Web Storage key; return an error string if invalid, else ``None``."""
    if not isinstance(key, str) or not key.strip() or "\x00" in key:
        return "Storage key must be a non-empty string without null bytes."
    return None


def _is_valid_http_url(value: Any) -> bool:
    """Return True when ``value`` is a non-empty http(s) URL without control characters."""
    if not isinstance(value, str) or not value.strip() or _contains_forbidden_control_chars(value):
        return False
    parsed = urlparse(value.strip())
    return parsed.scheme.lower() in {"http", "https"} and bool(parsed.netloc)


def _cookie_matches_delete(
    cookie: Any,
    *,
    name: str,
    domain: Optional[str],
    path: Optional[str],
    url: Optional[str],
) -> bool:
    """Return True when ``cookie`` matches the requested deletion filters."""
    if isinstance(cookie, dict):
        c_name = cookie.get("name")
        c_domain = cookie.get("domain")
        c_path = cookie.get("path")
        c_url = cookie.get("url")
    else:
        c_name = getattr(cookie, "name", None)
        c_domain = getattr(cookie, "domain", None)
        c_path = getattr(cookie, "path", None)
        c_url = getattr(cookie, "url", None)

    if c_name != name:
        return False

    if c_domain is None and isinstance(c_url, str) and c_url.strip():
        parsed_c = urlparse(c_url.strip())
        c_domain = parsed_c.hostname
        if c_path is None:
            c_path = parsed_c.path or "/"

    if domain is not None and c_domain != domain.strip():
        return False

    if path is not None and (c_path or "/") != path:
        return False

    if url is not None:
        parsed_u = urlparse(url.strip())
        u_host = (parsed_u.hostname or "").lower()
        u_path = parsed_u.path or "/"
        if not c_domain:
            return False
        cd = str(c_domain).lower().lstrip(".")
        if u_host != cd and not u_host.endswith("." + cd):
            return False
        cp = str(c_path or "/")
        if cp != "/":
            if cp.endswith("/"):
                if not u_path.startswith(cp):
                    return False
            elif u_path != cp and not u_path.startswith(cp + "/"):
                return False

    return True


# ---------------------------------------------------------------------------
# Cookie CRUD
# ---------------------------------------------------------------------------


async def get_cookies(
    target: Any,
    urls: Optional[Union[str, Sequence[str]]] = None,
    *,
    name: Optional[str] = None,
    private_task: bool = False,
) -> Dict[str, Any]:
    """
    Read cookies from a Playwright Page or BrowserContext.

    Fails closed under Decision 45 when ``_is_private_target`` is True.
    Optionally filters by ``urls`` (forwarded to ``context.cookies``) and ``name``.
    """
    if _is_private_target(target, private_task=private_task):
        return _privacy_blocked()

    ctx = _resolve_cookie_context(target)
    if ctx is None:
        return _error("target must be a Playwright Page or BrowserContext exposing .cookies(...).")

    if name is not None:
        name_err = _validate_cookie_name(name)
        if name_err is not None:
            return _error(name_err)

    try:
        if urls is None:
            raw_cookies = await _maybe_await(ctx.cookies())
        elif isinstance(urls, str):
            if not urls.strip() or _contains_forbidden_control_chars(urls):
                return _error("urls must be a non-empty string without CR, LF, or null bytes.")
            raw_cookies = await _maybe_await(ctx.cookies(urls))
        elif isinstance(urls, Sequence) and not isinstance(urls, (bytes, bytearray)):
            url_list = list(urls)
            for item in url_list:
                if not isinstance(item, str) or not item.strip() or _contains_forbidden_control_chars(item):
                    return _error("Each url entry must be a non-empty string without CR, LF, or null bytes.")
            raw_cookies = await _maybe_await(ctx.cookies(url_list))
        else:
            return _error("urls must be a URL string or sequence of URL strings.")
    except _HANDLED_ERRORS as exc:
        return _error(f"Failed to read cookies: {exc}")

    cookies: List[Any] = [
        dict(c) if isinstance(c, dict) else c for c in (raw_cookies or [])
    ]
    if name is not None:
        cookies = [
            c
            for c in cookies
            if (c.get("name") == name if isinstance(c, dict) else getattr(c, "name", None) == name)
        ]

    return {"ok": True, "cookies": cookies, "count": len(cookies)}


async def set_cookie(
    target: Any,
    name: str,
    value: str,
    *,
    url: Optional[str] = None,
    domain: Optional[str] = None,
    path: str = "/",
    expires: Optional[float] = None,
    http_only: bool = False,
    secure: bool = False,
    same_site: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create or update a cookie via ``context.add_cookies``.

    When neither ``url`` nor ``domain`` is specified, infers ``url`` from
    ``target.url`` if it is an http(s) URL.
    """
    ctx = _resolve_cookie_context(target)
    if ctx is None or not callable(getattr(ctx, "add_cookies", None)):
        return _error("target must be a Playwright Page or BrowserContext exposing .add_cookies(...).")

    name_err = _validate_cookie_name(name)
    if name_err is not None:
        return _error(name_err)

    value_err = _validate_cookie_value(value)
    if value_err is not None:
        return _error(value_err)

    if same_site is not None:
        if not isinstance(same_site, str) or same_site not in _SAME_SITE_VALUES:
            return _error("same_site must be one of 'Strict', 'Lax', or 'None'.")

    if expires is not None:
        if (
            isinstance(expires, bool)
            or not isinstance(expires, (int, float))
            or not math.isfinite(expires)
            or (expires < 0 and expires != -1)
        ):
            return _error("expires must be -1 or a non-negative finite Unix timestamp.")

    if url is not None and domain is not None:
        return _error("Specify either 'url' or 'domain', not both.")

    cookie: Dict[str, Any] = {
        "name": name,
        "value": value,
        "httpOnly": bool(http_only),
        "secure": bool(secure),
    }

    if url is not None:
        if not _is_valid_http_url(url):
            return _error("url must be a valid http:// or https:// URL.")
        cookie["url"] = url.strip()
    elif domain is not None:
        if (
            not isinstance(domain, str)
            or not domain.strip()
            or _contains_forbidden_control_chars(domain)
            or any(ch.isspace() for ch in domain.strip())
        ):
            return _error("domain must be a non-empty hostname without whitespace or control characters.")
        if not isinstance(path, str) or not path.strip() or _contains_forbidden_control_chars(path):
            return _error("path must be a non-empty string without CR, LF, or null bytes.")
        cookie["domain"] = domain.strip()
        cookie["path"] = path
    else:
        inferred_url = getattr(target, "url", None)
        if not _is_valid_http_url(inferred_url):
            return _error("Cannot infer http(s) url from target.url; provide 'url' or 'domain'.")
        cookie["url"] = inferred_url.strip()

    if expires is not None:
        cookie["expires"] = expires
    if same_site is not None:
        cookie["sameSite"] = same_site

    try:
        await _maybe_await(ctx.add_cookies([cookie]))
    except _HANDLED_ERRORS as exc:
        return _error(f"Failed to set cookie '{name}': {exc}")

    return {"ok": True, "cookie": cookie}


async def delete_cookie(
    target: Any,
    name: str,
    *,
    domain: Optional[str] = None,
    path: Optional[str] = None,
    url: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Delete matching cookie(s) by ``name`` (and optional ``domain``/``path``/``url``).

    Prefers Playwright's ``clear_cookies(name=..., ...)`` when supported and falls
    back to filtering ``cookies()`` -> ``clear_cookies()`` -> ``add_cookies(remaining)``
    for older/mock contexts or ``url``-scoped deletions.
    """
    ctx = _resolve_cookie_context(target)
    if ctx is None or not callable(getattr(ctx, "clear_cookies", None)):
        return _error("target must be a Playwright Page or BrowserContext exposing .clear_cookies(...).")

    name_err = _validate_cookie_name(name)
    if name_err is not None:
        return _error(name_err)

    if domain is not None:
        if (
            not isinstance(domain, str)
            or not domain.strip()
            or _contains_forbidden_control_chars(domain)
            or any(ch.isspace() for ch in domain.strip())
        ):
            return _error("domain must be a non-empty hostname without whitespace or control characters.")

    if path is not None:
        if not isinstance(path, str) or not path.strip() or _contains_forbidden_control_chars(path):
            return _error("path must be a non-empty string without CR, LF, or null bytes.")

    if url is not None and not _is_valid_http_url(url):
        return _error("url must be a valid http:// or https:// URL.")

    if url is None:
        clear_kwargs: Dict[str, Any] = {"name": name}
        if domain is not None:
            clear_kwargs["domain"] = domain.strip()
        if path is not None:
            clear_kwargs["path"] = path
        try:
            await _maybe_await(ctx.clear_cookies(**clear_kwargs))
            return {"ok": True, "deleted": name}
        except TypeError:
            # Older or minimal mock BrowserContext lacks keyword arguments on clear_cookies().
            pass
        except _HANDLED_ERRORS as exc:
            return _error(f"Failed to delete cookie '{name}': {exc}")

    if not callable(getattr(ctx, "add_cookies", None)):
        return _error("target browser context must expose .add_cookies(...) for fallback cookie deletion.")

    try:
        existing = await _maybe_await(ctx.cookies())
        remaining = [
            dict(c) if isinstance(c, dict) else c
            for c in (existing or [])
            if not _cookie_matches_delete(c, name=name, domain=domain, path=path, url=url)
        ]
        await _maybe_await(ctx.clear_cookies())
        if remaining:
            await _maybe_await(ctx.add_cookies(remaining))
    except _HANDLED_ERRORS as exc:
        return _error(f"Failed to delete cookie '{name}': {exc}")

    return {"ok": True, "deleted": name}


async def clear_cookies(target: Any) -> Dict[str, Any]:
    """Clear all cookies in the resolved BrowserContext."""
    ctx = _resolve_cookie_context(target)
    if ctx is None or not callable(getattr(ctx, "clear_cookies", None)):
        return _error("target must be a Playwright Page or BrowserContext exposing .clear_cookies(...).")

    try:
        await _maybe_await(ctx.clear_cookies())
    except _HANDLED_ERRORS as exc:
        return _error(f"Failed to clear cookies: {exc}")

    return {"ok": True, "cleared": True}


# ---------------------------------------------------------------------------
# Shared Web Storage helpers (localStorage / sessionStorage)
# ---------------------------------------------------------------------------


async def _get_web_storage(
    page: Any,
    storage_name: str,
    key: str,
    *,
    private_task: bool = False,
) -> Dict[str, Any]:
    """Shared implementation for ``get_local_storage`` and ``get_session_storage``."""
    if storage_name not in _WEB_STORAGE_NAMES:
        return _error(f"Unsupported web storage target '{storage_name}'.")
    if _is_private_target(page, private_task=private_task):
        return _privacy_blocked()

    eval_page = _resolve_eval_page(page)
    if eval_page is None:
        return _error("page must be a Playwright Page exposing .evaluate(...).")

    key_err = _validate_storage_key(key)
    if key_err is not None:
        return _error(key_err)

    script = f"(key) => window.{storage_name}.getItem(key)"
    try:
        val = await _maybe_await(eval_page.evaluate(script, key))
    except _HANDLED_ERRORS as exc:
        return _error(f"Failed to read {storage_name} key '{key}': {exc}")

    if val is not None and not isinstance(val, str):
        val = str(val)
    return {"ok": True, "key": key, "value": val, "exists": val is not None}


async def _set_web_storage(
    page: Any,
    storage_name: str,
    key: str,
    value: Any,
) -> Dict[str, Any]:
    """Shared implementation for ``set_local_storage`` and ``set_session_storage``."""
    if storage_name not in _WEB_STORAGE_NAMES:
        return _error(f"Unsupported web storage target '{storage_name}'.")

    eval_page = _resolve_eval_page(page)
    if eval_page is None:
        return _error("page must be a Playwright Page exposing .evaluate(...).")

    key_err = _validate_storage_key(key)
    if key_err is not None:
        return _error(key_err)

    value_str = str(value)
    script = (
        f"([key, value]) => {{ window.{storage_name}.setItem(key, value); return true; }}"
    )
    try:
        await _maybe_await(eval_page.evaluate(script, [key, value_str]))
    except _HANDLED_ERRORS as exc:
        return _error(f"Failed to write {storage_name} key '{key}': {exc}")

    return {"ok": True, "key": key, "value": value_str}


async def _list_web_storage(
    page: Any,
    storage_name: str,
    *,
    private_task: bool = False,
) -> Dict[str, Any]:
    """Shared implementation for ``list_local_storage`` and ``list_session_storage``."""
    if storage_name not in _WEB_STORAGE_NAMES:
        return _error(f"Unsupported web storage target '{storage_name}'.")
    if _is_private_target(page, private_task=private_task):
        return _privacy_blocked()

    eval_page = _resolve_eval_page(page)
    if eval_page is None:
        return _error("page must be a Playwright Page exposing .evaluate(...).")

    script = (
        f"() => {{ const out = {{}}; "
        f"for (let i = 0; i < window.{storage_name}.length; i++) {{ "
        f"const k = window.{storage_name}.key(i); "
        f"if (k !== null) out[k] = window.{storage_name}.getItem(k); "
        f"}} return out; }}"
    )
    try:
        raw = await _maybe_await(eval_page.evaluate(script))
    except _HANDLED_ERRORS as exc:
        return _error(f"Failed to list {storage_name}: {exc}")

    if raw is None:
        items: Dict[str, str] = {}
    elif isinstance(raw, dict):
        items = {str(k): ("" if v is None else str(v)) for k, v in raw.items()}
    else:
        return _error(f"Unexpected {storage_name} payload type: {type(raw).__name__}.")

    return {"ok": True, "items": items, "count": len(items)}


async def _remove_web_storage(
    page: Any,
    storage_name: str,
    key: str,
) -> Dict[str, Any]:
    """Shared implementation for ``remove_local_storage`` and ``remove_session_storage``."""
    if storage_name not in _WEB_STORAGE_NAMES:
        return _error(f"Unsupported web storage target '{storage_name}'.")

    eval_page = _resolve_eval_page(page)
    if eval_page is None:
        return _error("page must be a Playwright Page exposing .evaluate(...).")

    key_err = _validate_storage_key(key)
    if key_err is not None:
        return _error(key_err)

    script = (
        f"(key) => {{ const existed = window.{storage_name}.getItem(key) !== null; "
        f"window.{storage_name}.removeItem(key); return existed; }}"
    )
    try:
        result = await _maybe_await(eval_page.evaluate(script, key))
    except _HANDLED_ERRORS as exc:
        return _error(f"Failed to remove {storage_name} key '{key}': {exc}")

    removed = True if result is None else bool(result)
    return {"ok": True, "key": key, "removed": removed}


async def _clear_web_storage(page: Any, storage_name: str) -> Dict[str, Any]:
    """Shared implementation for ``clear_local_storage`` and ``clear_session_storage``."""
    if storage_name not in _WEB_STORAGE_NAMES:
        return _error(f"Unsupported web storage target '{storage_name}'.")

    eval_page = _resolve_eval_page(page)
    if eval_page is None:
        return _error("page must be a Playwright Page exposing .evaluate(...).")

    script = (
        f"() => {{ const count = window.{storage_name}.length; "
        f"window.{storage_name}.clear(); return count; }}"
    )
    try:
        await _maybe_await(eval_page.evaluate(script))
    except _HANDLED_ERRORS as exc:
        return _error(f"Failed to clear {storage_name}: {exc}")

    return {"ok": True, "cleared": True}


# ---------------------------------------------------------------------------
# localStorage CRUD
# ---------------------------------------------------------------------------


async def get_local_storage(
    page: Any,
    key: str,
    *,
    private_task: bool = False,
) -> Dict[str, Any]:
    """Read a key from ``window.localStorage``; fails closed under Decision 45."""
    return await _get_web_storage(page, "localStorage", key, private_task=private_task)


async def set_local_storage(page: Any, key: str, value: Any) -> Dict[str, Any]:
    """Set ``key`` in ``window.localStorage``, coercing ``value`` to ``str``."""
    return await _set_web_storage(page, "localStorage", key, value)


async def list_local_storage(
    page: Any,
    *,
    private_task: bool = False,
) -> Dict[str, Any]:
    """List all entries in ``window.localStorage``; fails closed under Decision 45."""
    return await _list_web_storage(page, "localStorage", private_task=private_task)


async def remove_local_storage(page: Any, key: str) -> Dict[str, Any]:
    """Remove ``key`` from ``window.localStorage``."""
    return await _remove_web_storage(page, "localStorage", key)


async def clear_local_storage(page: Any) -> Dict[str, Any]:
    """Clear all entries from ``window.localStorage``."""
    return await _clear_web_storage(page, "localStorage")


# ---------------------------------------------------------------------------
# sessionStorage CRUD
# ---------------------------------------------------------------------------


async def get_session_storage(
    page: Any,
    key: str,
    *,
    private_task: bool = False,
) -> Dict[str, Any]:
    """Read a key from ``window.sessionStorage``; fails closed under Decision 45."""
    return await _get_web_storage(page, "sessionStorage", key, private_task=private_task)


async def set_session_storage(page: Any, key: str, value: Any) -> Dict[str, Any]:
    """Set ``key`` in ``window.sessionStorage``, coercing ``value`` to ``str``."""
    return await _set_web_storage(page, "sessionStorage", key, value)


async def list_session_storage(
    page: Any,
    *,
    private_task: bool = False,
) -> Dict[str, Any]:
    """List all entries in ``window.sessionStorage``; fails closed under Decision 45."""
    return await _list_web_storage(page, "sessionStorage", private_task=private_task)


async def remove_session_storage(page: Any, key: str) -> Dict[str, Any]:
    """Remove ``key`` from ``window.sessionStorage``."""
    return await _remove_web_storage(page, "sessionStorage", key)


async def clear_session_storage(page: Any) -> Dict[str, Any]:
    """Clear all entries from ``window.sessionStorage``."""
    return await _clear_web_storage(page, "sessionStorage")
