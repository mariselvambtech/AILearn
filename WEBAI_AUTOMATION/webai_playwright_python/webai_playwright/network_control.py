"""
Playwright MCP-parity network interception and offline-state control.

Isolated helper module (Rule 9) providing ``browser_route``-style mock / abort /
modify primitives plus offline/online emulation (``browser_network_state_set``
parity) without mutating core execution loops. All capabilities remain strictly
opt-in at the caller level; default behavior of the automation loop is unchanged.

Documented safe deviations from Playwright MCP's ``browser_route``:

- ``allowOrigin`` only decorates mocked responses (real-response header rewriting
  is intentionally not performed).
- ``bodyFile`` is validated at registration time and re-validated for size on
  every request; if the file is missing or oversized at request time the route
  aborts deterministically instead of silently hitting the real network.
"""
from __future__ import annotations

import asyncio
import mimetypes
import weakref
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

MAX_REGISTERED_ROUTES: int = 32
MAX_MOCK_BODY_BYTES: int = 256 * 1024

_NETWORK_STATES: Tuple[str, ...] = ("online", "offline")

# Weak-keyed so that stale per-context registries are garbage-collected together
# with the owning Playwright BrowserContext (no stale cap growth across tests/runs).
_registered_routes: "weakref.WeakKeyDictionary[Any, List[Dict[str, Any]]]" = (
    weakref.WeakKeyDictionary()
)
_next_route_id: int = 1


async def _maybe_await(result: Any) -> Any:
    """Await ``result`` when it is awaitable, else return it unchanged (sync/mock-safe)."""
    if hasattr(result, "__await__"):
        return await result
    return result


def _error(message: str) -> Dict[str, Any]:
    """Return the module's standard structured error payload."""
    return {"ok": False, "error": message}


def _resolve_browser_context(target: Any) -> Optional[Any]:
    """
    Resolve a BrowserContext from a Page or BrowserContext ``target`` (None when invalid).

    Unwraps ``target.context`` before treating ``target`` itself as a BrowserContext
    when ``target`` exposes ``.context`` (with ``.route``) and lacks a callable
    ``set_offline`` method (such as a Playwright ``Page``, which also defines
    ``.route`` and ``.unroute``).
    """
    if target is None:
        return None
    ctx = getattr(target, "context", None)
    if (
        ctx is not None
        and ctx is not target
        and hasattr(ctx, "route")
        and not callable(getattr(target, "set_offline", None))
    ):
        return ctx
    if hasattr(target, "route") and hasattr(target, "unroute"):
        return target
    if ctx is not None and ctx is not target and hasattr(ctx, "route"):
        return ctx
    return None


def _parse_headers_field(headers: Any) -> Optional[Dict[str, str]]:
    """Normalize the ``headers`` argument (dict or list of ``Name: Value``) or fail with ``None``."""
    if headers is None:
        return {}
    if isinstance(headers, dict):
        parsed: Dict[str, str] = {}
        for key, value in headers.items():
            if not isinstance(key, str) or not isinstance(value, (str, int, float)):
                return None
            parsed[str(key)] = str(value)
        return parsed
    if isinstance(headers, (list, tuple)):
        parsed = {}
        for item in headers:
            if not isinstance(item, str) or ":" not in item:
                return None
            name, _, value = item.partition(":")
            name = name.strip()
            value = value.strip()
            if not name or not value:
                return None
            parsed[name] = value
        return parsed
    return None


def _resolve_body_file(
    body_file: Any,
    allowed_roots: Optional[List[Any]],
) -> Union[Path, str]:
    """Resolve and containment-validate ``bodyFile``. Returns a ``Path`` or an error message."""
    if not isinstance(body_file, str) or not body_file.strip():
        return "bodyFile must be a non-empty string path."
    raw = body_file.strip()
    if "\x00" in raw:
        return "bodyFile contains a null byte."

    roots: List[Path] = []
    for root in (allowed_roots or [Path.cwd()]):
        if isinstance(root, (str, Path)):
            roots.append(Path(root).resolve())

    candidate = Path(raw)
    base = roots[0] if roots else Path.cwd().resolve()
    resolved = candidate if candidate.is_absolute() else (base / candidate)
    resolved = resolved.resolve()

    if not any(resolved == root or root in resolved.parents for root in roots):
        return f"bodyFile '{raw}' escapes the allowed roots."
    if not resolved.is_file():
        return f"bodyFile '{raw}' does not exist."
    try:
        if resolved.stat().st_size > MAX_MOCK_BODY_BYTES:
            return f"bodyFile '{raw}' exceeds the {MAX_MOCK_BODY_BYTES} byte cap."
    except OSError as exc:
        return f"bodyFile '{raw}' could not be inspected: {exc}"
    return resolved



async def add_network_route(
    target: Any,
    pattern: Any,
    *,
    resource_type: Optional[str] = None,
    abort: Optional[Union[str, bool]] = None,
    status: Optional[int] = None,
    body: Optional[str] = None,
    body_file: Optional[str] = None,
    content_type: Optional[str] = None,
    headers: Optional[Union[Dict[str, str], List[str]]] = None,
    remove_headers: Optional[List[str]] = None,
    allow_origin: Optional[str] = None,
    upstream: Optional[str] = None,
    allowed_roots: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """
    Register a Playwright MCP ``browser_route``-style interception on ``target``'s context.

    Modes (mutually exclusive):
      - ``abort``: drop matching requests with the given error code (``"failed"`` default).
      - ``mock``: fulfill matching requests locally using ``status`` (default 200), ``body``
        and/or ``bodyFile`` (with extension-guessed ``contentType`` unless given).
      - ``modify``: continue matching requests with added ``headers``, removed
        ``removeHeaders``, and/or the request URL rewritten to ``upstream``.
      - ``passthrough``: intercept and continue matching requests without modification.

    ``resourceType`` narrows the route to a single Playwright resource type;
    requests of other types pass through untouched. ``allowOrigin`` decorates
    mocked responses with ``Access-Control-Allow-Origin`` only (documented deviation).

    Returns ``{"ok": True, "route_id", "pattern", "mode", "active_routes"}`` or
    ``{"ok": False, "error"}`` without registering anything on validation failure.
    """
    global _next_route_id

    if not isinstance(pattern, str) or not pattern.strip():
        return _error("pattern must be a non-empty URL pattern string.")
    ctx = _resolve_browser_context(target)
    if ctx is None:
        return _error("target must be a Playwright Page or BrowserContext exposing .route(...).")

    has_abort = bool(abort)
    mock_fields = any(value is not None for value in (status, body, body_file, content_type))
    modify_fields = any(value is not None for value in (headers, remove_headers, upstream))
    if has_abort and (mock_fields or modify_fields):
        return _error(
            "abort is mutually exclusive with mock (status/body/bodyFile/contentType) "
            "and modify (headers/removeHeaders/upstream) fields."
        )
    if status is not None:
        if isinstance(status, bool) or not isinstance(status, int) or not (100 <= status <= 599):
            return _error("status must be an integer HTTP status code between 100 and 599.")
    headers_map = _parse_headers_field(headers)
    if headers_map is None:
        return _error("headers must be a dict or a list of 'Name: Value' strings.")
    if remove_headers is not None:
        if not isinstance(remove_headers, (list, tuple)) or not all(
            isinstance(name, str) and name.strip() for name in remove_headers
        ):
            return _error("removeHeaders must be a list of header name strings.")
        remove_headers = [str(name).strip() for name in remove_headers]
    if resource_type is not None and (not isinstance(resource_type, str) or not resource_type.strip()):
        return _error("resourceType must be a non-empty string when provided.")
    if upstream is not None and (not isinstance(upstream, str) or not upstream.strip()):
        return _error("upstream must be a non-empty absolute URL string.")

    abort_code: Optional[str] = None
    if has_abort:
        abort_code = "failed" if isinstance(abort, bool) else str(abort)

    body_path: Optional[Path] = None
    if body_file is not None:
        resolved_body = _resolve_body_file(body_file, allowed_roots)
        if isinstance(resolved_body, str):
            return _error(resolved_body)
        body_path = resolved_body

    mode = "abort" if has_abort else ("mock" if mock_fields else ("modify" if modify_fields else "passthrough"))

    routes: List[Dict[str, Any]] = list(_registered_routes.get(ctx) or [])
    if len(routes) >= MAX_REGISTERED_ROUTES:
        return _error(
            f"route registration limit of {MAX_REGISTERED_ROUTES} reached for this browser "
            "context; clear existing routes first."
        )

    async def _handler(route: Any) -> None:
        """Playwright route handler applying this registration's interception semantics."""
        try:
            request = getattr(route, "request", None)
            req_resource = getattr(request, "resource_type", None)
            if callable(req_resource):
                req_resource = req_resource()
            if resource_type is not None and str(req_resource or "") != resource_type:
                await _maybe_await(route.continue_())
                return

            if mode == "abort":
                await _maybe_await(route.abort(abort_code or "failed"))
                return

            current_headers: Dict[str, str] = {}
            raw_headers = getattr(request, "headers", None)
            if callable(raw_headers):
                raw_headers = raw_headers()
            if isinstance(raw_headers, dict):
                current_headers = {str(k): str(v) for k, v in raw_headers.items()}
            merged_headers = dict(current_headers)
            for name in (remove_headers or []):
                merged_headers.pop(name, None)
            if headers_map:
                merged_headers.update(headers_map)

            if mode == "mock":
                payload_body: Optional[str] = body
                if body_path is not None:
                    try:
                        raw_bytes = body_path.read_bytes()
                        if len(raw_bytes) > MAX_MOCK_BODY_BYTES:
                            raise ValueError("body file grew beyond the size cap between requests")
                        payload_body = raw_bytes.decode("utf-8", errors="replace")
                    except (OSError, ValueError) as read_exc:
                        print(f"[network_control] WARN: bodyFile read failed, aborting route: {read_exc}")
                        await _maybe_await(route.abort("failed"))
                        return
                resolved_content_type = content_type
                if resolved_content_type is None and body_path is not None:
                    guessed = mimetypes.guess_type(str(body_path))[0]
                    resolved_content_type = guessed or "text/plain"
                if resolved_content_type is None and body is not None:
                    resolved_content_type = "text/plain"
                mock_headers: Optional[Dict[str, str]] = None
                if headers_map or allow_origin:
                    mock_headers = dict(headers_map)
                    if allow_origin:
                        mock_headers["Access-Control-Allow-Origin"] = str(allow_origin)
                await _maybe_await(
                    route.fulfill(
                        status=(status if status is not None else 200),
                        body=(payload_body if payload_body is not None else (body or "")),
                        content_type=resolved_content_type,
                        headers=mock_headers,
                    )
                )
                return

            if mode == "modify":
                await _maybe_await(route.continue_(url=upstream, headers=merged_headers))
                return

            await _maybe_await(route.continue_())
        except (AttributeError, TypeError, ValueError, RuntimeError, OSError, asyncio.TimeoutError, TimeoutError) as exc:
            print(f"[network_control] WARN: route handler failed: {exc}")
            try:
                await _maybe_await(route.abort("failed"))
            except (AttributeError, TypeError, RuntimeError):
                print("[network_control] WARN: fallback abort after handler failure also failed")

    route_id = _next_route_id
    _next_route_id += 1
    record: Dict[str, Any] = {
        "route_id": route_id,
        "pattern": pattern,
        "mode": mode,
        "resource_type": resource_type,
        "handler": _handler,
    }
    try:
        await _maybe_await(ctx.route(pattern, _handler))
    except (AttributeError, TypeError, ValueError, RuntimeError, OSError, asyncio.TimeoutError, TimeoutError) as exc:
        return _error(f"failed to register route pattern '{pattern}' on the browser context: {exc}")
    routes.append(record)
    _registered_routes[ctx] = routes
    return {
        "ok": True,
        "route_id": route_id,
        "pattern": pattern,
        "mode": mode,
        "resource_type": resource_type,
        "active_routes": len(routes),
    }


async def clear_network_routes(target: Any, route_id: Optional[int] = None) -> Dict[str, Any]:
    """
    Remove all (or one, by ``route_id``) previously registered network routes.

    Returns ``{"ok": True, "cleared": <int>, "active_routes": <int>}``, or
    ``{"ok": False, "error"}`` when ``route_id`` is unknown or the target is invalid.
    """
    ctx = _resolve_browser_context(target)
    if ctx is None:
        return _error("target must be a Playwright Page or BrowserContext exposing .route(...).")
    routes: List[Dict[str, Any]] = list(_registered_routes.get(ctx) or [])

    if route_id is not None:
        if isinstance(route_id, bool) or not isinstance(route_id, int):
            return _error("route_id must be an integer.")
        record = next((r for r in routes if r.get("route_id") == route_id), None)
        if record is None:
            return _error(f"route_id {route_id} is not registered on this browser context.")
        try:
            await _maybe_await(ctx.unroute(record.get("pattern"), record.get("handler")))
        except (AttributeError, TypeError, ValueError, RuntimeError, OSError, asyncio.TimeoutError, TimeoutError) as exc:
            return _error(f"failed to unroute route_id {route_id}: {exc}")
        routes.remove(record)
        _registered_routes[ctx] = routes
        return {"ok": True, "cleared": 1, "active_routes": len(routes)}

    cleared = 0
    for record in list(routes):
        try:
            await _maybe_await(ctx.unroute(record.get("pattern"), record.get("handler")))
            routes.remove(record)
            cleared += 1
        except (AttributeError, TypeError, ValueError, RuntimeError, OSError, asyncio.TimeoutError, TimeoutError) as exc:
            print(f"[network_control] WARN: unroute failed for pattern '{record.get('pattern')}': {exc}")
    _registered_routes[ctx] = routes
    return {"ok": True, "cleared": cleared, "active_routes": len(routes)}


async def list_network_routes(target: Any) -> Dict[str, Any]:
    """Return descriptors (``route_id``/``pattern``/``mode``/``resource_type``) of registered routes."""
    ctx = _resolve_browser_context(target)
    if ctx is None:
        return _error("target must be a Playwright Page or BrowserContext exposing .route(...).")
    routes = list(_registered_routes.get(ctx) or [])
    return {
        "ok": True,
        "active_routes": len(routes),
        "routes": [
            {
                "route_id": record.get("route_id"),
                "pattern": record.get("pattern"),
                "mode": record.get("mode"),
                "resource_type": record.get("resource_type"),
            }
            for record in routes
        ],
    }


async def set_network_state(target: Any, state: str = "online") -> Dict[str, Any]:
    """
    Emulate Playwright MCP ``browser_network_state_set`` via ``context.set_offline``.

    Accepts ``"online"`` or ``"offline"`` and returns ``{"ok": True, "state": ...}``, or
    ``{"ok": False, "error"}`` for unknown states or unsupported contexts.
    """
    normalized = str(state or "").strip().lower()
    if normalized not in _NETWORK_STATES:
        return _error(f"state must be one of {list(_NETWORK_STATES)}; got '{state}'.")
    ctx = _resolve_browser_context(target)
    if ctx is None:
        return _error("target must be a Playwright Page or BrowserContext exposing .route(...).")
    set_offline_fn = getattr(ctx, "set_offline", None)
    if not callable(set_offline_fn):
        return _error("browser context does not expose set_offline(...).")
    try:
        await _maybe_await(set_offline_fn(normalized == "offline"))
    except (AttributeError, TypeError, ValueError, RuntimeError, OSError, asyncio.TimeoutError, TimeoutError) as exc:
        return _error(f"failed to set network state '{normalized}': {exc}")
    return {"ok": True, "state": normalized}
