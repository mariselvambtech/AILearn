"""
Device/environment emulation, browser-engine resolution, and gated WebSocket
route mocking helpers (Rule 9 isolated module).

Provides:
1. ``resolve_browser_engine``: canonicalizes ``chromium``/``firefox``/``webkit``/
   ``msedge`` browser launch configurations.
2. ``resolve_device_preset``: resolves Playwright device descriptors from a
   caller-supplied ``playwright_obj.devices`` mapping or Playwright's built-in
   ``deviceDescriptorsSource.json`` with case-insensitive matching.
3. ``emulate_environment``: validates and applies viewport, color scheme,
   geolocation, CPU throttling, network presets, and User-Agent overrides with
   graceful degradation (warnings) on non-Chromium browsers or mocks lacking CDP.
4. ``mock_websocket_route``: registers ``page.route_web_socket`` handlers behind
   Decision 46 (``allow_network_mock`` default OFF) and Decision 45
   (``private_task`` fail-closed privacy gate).
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

_LOGGER = logging.getLogger(__name__)

_ENGINE_SPECS: Dict[str, Dict[str, Any]] = {
    "chromium": {"playwright_attr": "chromium", "launch_kwargs": {}},
    "firefox": {"playwright_attr": "firefox", "launch_kwargs": {}},
    "webkit": {"playwright_attr": "webkit", "launch_kwargs": {}},
    "msedge": {"playwright_attr": "chromium", "launch_kwargs": {"channel": "msedge"}},
}

_NETWORK_PRESETS: Dict[str, Dict[str, Any]] = {
    "slow_3g": {
        "offline": False,
        "latency": 400,
        "downloadThroughput": 62500,
        "uploadThroughput": 62500,
    },
    "fast_3g": {
        "offline": False,
        "latency": 150,
        "downloadThroughput": 187500,
        "uploadThroughput": 93750,
    },
    "slow_4g": {
        "offline": False,
        "latency": 70,
        "downloadThroughput": 512000,
        "uploadThroughput": 384000,
    },
    "offline": {
        "offline": True,
        "latency": 0,
        "downloadThroughput": 0,
        "uploadThroughput": 0,
    },
    "online": {
        "offline": False,
        "latency": 0,
        "downloadThroughput": -1,
        "uploadThroughput": -1,
    },
}

_COLOR_SCHEMES: Tuple[str, ...] = ("light", "dark", "no-preference")

_RUNTIME_ERRORS = (
    PlaywrightError,
    PlaywrightTimeoutError,
    asyncio.TimeoutError,
    TimeoutError,
    NotImplementedError,
    AttributeError,
    TypeError,
    ValueError,
    RuntimeError,
    OSError,
)


async def _maybe_await(result: Any) -> Any:
    """Await ``result`` if it is awaitable, otherwise return it synchronously."""
    if hasattr(result, "__await__"):
        return await result
    return result


def _error(message: str, **extra: Any) -> Dict[str, Any]:
    """Build a structured failure response dictionary."""
    payload: Dict[str, Any] = {"ok": False, "error": message}
    payload.update(extra)
    return payload


def _is_true_flag(value: Any) -> bool:
    """Return True only for explicit boolean/int truthy flags (MagicMock-safe)."""
    return isinstance(value, (bool, int)) and bool(value)


def _is_finite_number(value: Any) -> bool:
    """Return True when ``value`` is an int/float (excluding bool) and finite."""
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def _pick_key(
    mapping: Mapping[str, Any],
    camel: str,
    snake: str,
    default: Any = None,
) -> Any:
    """Read either camelCase or snake_case key from a device descriptor mapping."""
    if camel in mapping:
        return mapping[camel]
    if snake in mapping:
        return mapping[snake]
    return default


def _load_builtin_device_descriptors() -> Dict[str, Any]:
    """Load Playwright's built-in ``deviceDescriptorsSource.json`` descriptor map."""
    import playwright  # Lazy import keeps module import lightweight

    source_path = (
        Path(playwright.__file__).parent
        / "driver"
        / "package"
        / "lib"
        / "server"
        / "deviceDescriptorsSource.json"
    )
    raw_text = source_path.read_text(encoding="utf-8")
    parsed = json.loads(raw_text)
    if not isinstance(parsed, dict):
        raise ValueError("deviceDescriptorsSource.json did not contain a JSON object.")
    return parsed


def _normalize_device_descriptor(matched_name: str, raw: Mapping[str, Any]) -> Dict[str, Any]:
    """Normalize a Playwright device descriptor into a consistent camelCase payload."""
    raw_vp = raw.get("viewport")
    viewport: Dict[str, int] = {}
    if isinstance(raw_vp, Mapping) and "width" in raw_vp and "height" in raw_vp:
        viewport = {
            "width": int(raw_vp["width"]),
            "height": int(raw_vp["height"]),
        }
    return {
        "ok": True,
        "device": matched_name,
        "viewport": viewport,
        "userAgent": _pick_key(raw, "userAgent", "user_agent", ""),
        "deviceScaleFactor": _pick_key(raw, "deviceScaleFactor", "device_scale_factor", 1),
        "isMobile": bool(_pick_key(raw, "isMobile", "is_mobile", False)),
        "hasTouch": bool(_pick_key(raw, "hasTouch", "has_touch", False)),
    }


def resolve_browser_engine(name: Optional[str] = "chromium") -> Dict[str, Any]:
    """
    Resolve a browser engine name to its Playwright launcher attribute and kwargs.

    Accepts ``"chromium"``, ``"firefox"``, ``"webkit"``, and ``"msedge"``
    (case-insensitive; ``None`` or blank string defaults to ``"chromium"``).
    Raises ``ValueError`` for non-string inputs or unsupported engine names.
    """
    if name is None:
        canonical = "chromium"
    elif not isinstance(name, str):
        raise ValueError(f"Browser engine name must be a string or None, got {type(name).__name__}.")
    else:
        cleaned = name.strip().lower()
        canonical = cleaned if cleaned else "chromium"

    spec = _ENGINE_SPECS.get(canonical)
    if spec is None:
        supported = ", ".join(_ENGINE_SPECS.keys())
        raise ValueError(f"Unsupported browser engine '{name}'. Expected one of: {supported}.")

    return {
        "ok": True,
        "engine": canonical,
        "playwright_attr": spec["playwright_attr"],
        "launch_kwargs": dict(spec["launch_kwargs"]),
    }


def resolve_device_preset(name: str, playwright_obj: Any = None) -> Dict[str, Any]:
    """
    Resolve a Playwright device preset by exact or case-insensitive name.

    Uses ``playwright_obj.devices`` when provided as a mapping; otherwise loads
    Playwright's built-in ``deviceDescriptorsSource.json``. Returns normalized
    device fields or ``{"ok": False, "error": ...}`` for invalid/unknown devices.
    """
    if not isinstance(name, str) or not name.strip():
        return _error("Device preset name must be a non-empty string.")
    target = name.strip()

    descriptors: Optional[Mapping[str, Any]] = None
    if playwright_obj is not None:
        candidate = getattr(playwright_obj, "devices", None)
        if isinstance(candidate, Mapping):
            descriptors = candidate

    if descriptors is None:
        try:
            descriptors = _load_builtin_device_descriptors()
        except (ImportError, OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            return _error(f"Failed to load Playwright device descriptors: {exc}")

    matched_name: Optional[str] = None
    matched_desc: Optional[Mapping[str, Any]] = None

    if target in descriptors and isinstance(descriptors[target], Mapping):
        matched_name = target
        matched_desc = descriptors[target]
    else:
        target_lower = target.lower()
        for key, val in descriptors.items():
            if isinstance(key, str) and key.strip().lower() == target_lower and isinstance(val, Mapping):
                matched_name = key
                matched_desc = val
                break

    if matched_name is None or matched_desc is None:
        return _error(f"Unknown device preset: '{target}'.")

    return _normalize_device_descriptor(matched_name, matched_desc)


def _validate_cpu_rate(cpu_rate: Any) -> Optional[float]:
    """Validate optional ``cpu_rate`` (non-bool numeric >= 1.0)."""
    if cpu_rate is None:
        return None
    if not _is_finite_number(cpu_rate) or float(cpu_rate) < 1.0:
        raise ValueError("cpu_rate must be a finite number >= 1.0 (booleans rejected).")
    return float(cpu_rate)


def _validate_network_preset(network_preset: Any) -> Optional[str]:
    """Validate and normalize ``network_preset`` (e.g. ``"Slow 4G"`` -> ``"slow_4g"``)."""
    if network_preset is None:
        return None
    if not isinstance(network_preset, str) or not network_preset.strip():
        raise ValueError("network_preset must be a non-empty string.")
    normalized = re.sub(r"[\s-]+", "_", network_preset.strip().lower())
    if normalized not in _NETWORK_PRESETS:
        supported = ", ".join(_NETWORK_PRESETS.keys())
        raise ValueError(f"Unsupported network_preset '{network_preset}'. Expected one of: {supported}.")
    return normalized


def _validate_color_scheme(color_scheme: Any) -> Optional[str]:
    """Validate ``color_scheme`` against Playwright's supported media schemes."""
    if color_scheme is None:
        return None
    if not isinstance(color_scheme, str) or not color_scheme.strip():
        raise ValueError("color_scheme must be a non-empty string.")
    normalized = color_scheme.strip().lower()
    if normalized not in _COLOR_SCHEMES:
        supported = ", ".join(_COLOR_SCHEMES)
        raise ValueError(f"Unsupported color_scheme '{color_scheme}'. Expected one of: {supported}.")
    return normalized


def _validate_geolocation(geolocation: Any) -> Optional[Dict[str, float]]:
    """Validate ``geolocation`` dictionary containing finite non-bool latitude/longitude."""
    if geolocation is None:
        return None
    if not isinstance(geolocation, Mapping):
        raise ValueError("geolocation must be a dict with 'latitude' and 'longitude'.")
    if "latitude" not in geolocation or "longitude" not in geolocation:
        raise ValueError("geolocation must include both 'latitude' and 'longitude'.")
    lat = geolocation["latitude"]
    lon = geolocation["longitude"]
    if not _is_finite_number(lat) or not _is_finite_number(lon):
        raise ValueError("geolocation latitude and longitude must be finite numbers (booleans rejected).")
    lat_f = float(lat)
    lon_f = float(lon)
    if not (-90.0 <= lat_f <= 90.0):
        raise ValueError("geolocation latitude must be between -90 and 90.")
    if not (-180.0 <= lon_f <= 180.0):
        raise ValueError("geolocation longitude must be between -180 and 180.")
    cleaned: Dict[str, float] = {"latitude": lat_f, "longitude": lon_f}
    if geolocation.get("accuracy") is not None:
        acc = geolocation["accuracy"]
        if not _is_finite_number(acc) or float(acc) < 0.0:
            raise ValueError("geolocation accuracy must be a non-negative finite number.")
        cleaned["accuracy"] = float(acc)
    return cleaned


def _validate_viewport(viewport: Any) -> Optional[Dict[str, int]]:
    """Validate ``viewport`` dictionary with positive integer width and height."""
    if viewport is None:
        return None
    if not isinstance(viewport, Mapping):
        raise ValueError("viewport must be a dict with integer 'width' and 'height'.")
    if "width" not in viewport or "height" not in viewport:
        raise ValueError("viewport must include both 'width' and 'height'.")
    width = viewport["width"]
    height = viewport["height"]
    if (
        isinstance(width, bool)
        or isinstance(height, bool)
        or not isinstance(width, int)
        or not isinstance(height, int)
        or width <= 0
        or height <= 0
    ):
        raise ValueError("viewport width and height must be positive integers (booleans rejected).")
    return {"width": width, "height": height}


def _validate_user_agent(user_agent: Any) -> Optional[str]:
    """Validate optional explicit ``user_agent`` override string."""
    if user_agent is None:
        return None
    if not isinstance(user_agent, str) or not user_agent.strip():
        raise ValueError("user_agent must be a non-empty string when provided.")
    return user_agent.strip()


async def _open_cdp_session(
    page: Any,
    cdp_session_factory: Optional[Any],
) -> Tuple[Optional[Any], Optional[str]]:
    """Acquire a CDP session via ``cdp_session_factory`` or ``page.context.new_cdp_session``."""
    if cdp_session_factory is not None:
        if not callable(cdp_session_factory):
            return None, "cdp_session_factory is not callable; skipping CDP emulation."
        try:
            call_with_page = True
            try:
                sig = inspect.signature(cdp_session_factory)
                has_var_pos = any(
                    p.kind == inspect.Parameter.VAR_POSITIONAL
                    for p in sig.parameters.values()
                )
                if len(sig.parameters) == 0 and not has_var_pos:
                    call_with_page = False
            except (ValueError, TypeError):
                call_with_page = True
            session = await _maybe_await(
                cdp_session_factory(page) if call_with_page else cdp_session_factory()
            )
            return session, None
        except _RUNTIME_ERRORS as exc:
            return None, f"CDP session factory failed ({exc}); skipping Chromium-only CDP emulation."

    ctx = getattr(page, "context", None)
    new_cdp_fn = getattr(ctx, "new_cdp_session", None)
    if not callable(new_cdp_fn):
        return None, "page.context.new_cdp_session is unavailable; skipping Chromium-only CDP emulation."
    try:
        session = await _maybe_await(new_cdp_fn(page))
        return session, None
    except _RUNTIME_ERRORS as exc:
        return None, f"CDP session unavailable ({exc}); skipping Chromium-only CDP emulation."


async def _send_cdp(
    cdp_session: Any,
    method: str,
    params: Dict[str, Any],
) -> Optional[str]:
    """Send a single CDP command, returning ``None`` on success or a warning string on failure."""
    send_fn = getattr(cdp_session, "send", None)
    if not callable(send_fn):
        return f"CDP session does not expose .send(...); skipped {method}."
    try:
        await _maybe_await(send_fn(method, params))
        return None
    except _RUNTIME_ERRORS as exc:
        return f"CDP command '{method}' failed ({exc}); continuing without it."


async def _apply_offline_fallback(
    page: Any,
    network_preset: str,
    warnings: List[str],
) -> bool:
    """Fallback to ``context.set_offline`` for ``offline``/``online`` when CDP is unavailable."""
    ctx = getattr(page, "context", None)
    set_offline_fn = getattr(ctx, "set_offline", None)
    if not callable(set_offline_fn):
        warnings.append(
            f"CDP unavailable and context.set_offline is missing; network_preset '{network_preset}' not applied."
        )
        return False
    try:
        await _maybe_await(set_offline_fn(network_preset == "offline"))
        return True
    except _RUNTIME_ERRORS as exc:
        warnings.append(f"context.set_offline fallback failed ({exc}).")
        return False


async def emulate_environment(
    page: Any,
    *,
    cpu_rate: Optional[float] = None,
    network_preset: Optional[str] = None,
    color_scheme: Optional[str] = None,
    geolocation: Optional[Dict[str, float]] = None,
    user_agent: Optional[str] = None,
    viewport: Optional[Dict[str, int]] = None,
    device: Optional[str] = None,
    cdp_session_factory: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Validate and apply browser environment emulation on ``page`` and its context.

    Supports ``device`` preset defaults (``viewport`` and ``user_agent`` unless
    explicitly overridden), Playwright ``set_viewport_size`` / ``emulate_media`` /
    ``context.set_geolocation``, and Chromium CDP overrides for CPU throttling,
    network presets, and User-Agent. Degrades gracefully with ``warnings`` on
    non-Chromium engines or mocks lacking CDP support.
    """
    if page is None:
        return _error("page must not be None.", warnings=[])

    try:
        valid_cpu = _validate_cpu_rate(cpu_rate)
        valid_network = _validate_network_preset(network_preset)
        valid_color = _validate_color_scheme(color_scheme)
        valid_geo = _validate_geolocation(geolocation)
        valid_viewport = _validate_viewport(viewport)
        valid_ua = _validate_user_agent(user_agent)
    except ValueError as exc:
        return _error(str(exc), warnings=[])

    matched_device: Optional[str] = None
    if device is not None:
        preset = resolve_device_preset(device)
        if not preset.get("ok"):
            return _error(str(preset.get("error") or f"Unknown device preset: {device}"), warnings=[])
        matched_device = str(preset["device"])
        if valid_viewport is None and isinstance(preset.get("viewport"), dict) and preset["viewport"]:
            try:
                valid_viewport = _validate_viewport(preset["viewport"])
            except ValueError as exc:
                return _error(str(exc), warnings=[])
        if valid_ua is None and isinstance(preset.get("userAgent"), str) and preset["userAgent"].strip():
            valid_ua = preset["userAgent"].strip()

    applied: Dict[str, Any] = {}
    warnings: List[str] = []
    if matched_device is not None:
        applied["device"] = matched_device

    if valid_viewport is not None:
        set_vp = getattr(page, "set_viewport_size", None)
        if callable(set_vp):
            try:
                await _maybe_await(set_vp(valid_viewport))
                applied["viewport"] = dict(valid_viewport)
            except _RUNTIME_ERRORS as exc:
                warnings.append(f"set_viewport_size failed ({exc}).")
        else:
            warnings.append("page.set_viewport_size is unavailable; viewport not applied.")

    if valid_color is not None:
        emulate_media = getattr(page, "emulate_media", None)
        if callable(emulate_media):
            try:
                await _maybe_await(emulate_media(color_scheme=valid_color))
                applied["color_scheme"] = valid_color
            except _RUNTIME_ERRORS as exc:
                warnings.append(f"emulate_media failed ({exc}).")
        else:
            warnings.append("page.emulate_media is unavailable; color_scheme not applied.")

    if valid_geo is not None:
        ctx = getattr(page, "context", None)
        set_geo = getattr(ctx, "set_geolocation", None)
        if callable(set_geo):
            try:
                await _maybe_await(set_geo(valid_geo))
                applied["geolocation"] = dict(valid_geo)
            except _RUNTIME_ERRORS as exc:
                warnings.append(f"context.set_geolocation failed ({exc}).")
        else:
            warnings.append("page.context.set_geolocation is unavailable; geolocation not applied.")

    needs_cdp = any(item is not None for item in (valid_cpu, valid_network, valid_ua))
    if needs_cdp:
        cdp_session, cdp_warning = await _open_cdp_session(page, cdp_session_factory)
        if cdp_warning:
            warnings.append(cdp_warning)

        if cdp_session is not None:
            # Keep a reference without detaching: detaching clears CDP emulation state in Chromium.
            try:
                setattr(page, "_webai_emulation_cdp_session", cdp_session)
            except AttributeError:
                _LOGGER.debug("Page instance does not allow attribute caching for CDP session.")

            if valid_cpu is not None:
                warn = await _send_cdp(cdp_session, "Emulation.setCPUThrottlingRate", {"rate": valid_cpu})
                if warn:
                    warnings.append(warn)
                else:
                    applied["cpu_rate"] = valid_cpu

            if valid_ua is not None:
                warn = await _send_cdp(cdp_session, "Emulation.setUserAgentOverride", {"userAgent": valid_ua})
                if warn:
                    warnings.append(warn)
                else:
                    applied["user_agent"] = valid_ua

            if valid_network is not None:
                warn = await _send_cdp(
                    cdp_session,
                    "Network.emulateNetworkConditions",
                    dict(_NETWORK_PRESETS[valid_network]),
                )
                if warn:
                    warnings.append(warn)
                    if valid_network in ("offline", "online"):
                        if await _apply_offline_fallback(page, valid_network, warnings):
                            applied["network_preset"] = valid_network
                else:
                    applied["network_preset"] = valid_network
        else:
            if valid_cpu is not None:
                warnings.append("CPU throttling requires a Chromium CDP session; cpu_rate not applied.")
            if valid_ua is not None:
                warnings.append("User-Agent override requires a Chromium CDP session; user_agent not applied.")
            if valid_network is not None:
                if valid_network in ("offline", "online"):
                    if await _apply_offline_fallback(page, valid_network, warnings):
                        applied["network_preset"] = valid_network
                else:
                    warnings.append(
                        f"Network preset '{valid_network}' requires a Chromium CDP session; not applied."
                    )

    return {
        "ok": True,
        "applied": applied,
        "warnings": warnings,
    }


def _validate_close_code(close_code: Any) -> Optional[int]:
    """Validate optional WebSocket close code (integer 1000..4999, rejecting bool)."""
    if close_code is None:
        return None
    if isinstance(close_code, bool) or not isinstance(close_code, int) or not (1000 <= close_code <= 4999):
        raise ValueError("close_code must be an integer between 1000 and 4999.")
    return close_code


def _serialize_ws_message(item: Any) -> Union[str, bytes]:
    """Normalize a mock WebSocket response item into ``str`` or ``bytes``."""
    if isinstance(item, bytes):
        return item
    if isinstance(item, bytearray):
        return bytes(item)
    if isinstance(item, str):
        return item
    if isinstance(item, (dict, list)):
        return json.dumps(item)
    return str(item)


async def mock_websocket_route(
    page: Any,
    pattern: str,
    *,
    mock_responses: Optional[Sequence[Any]] = None,
    abort: bool = False,
    close_code: Optional[int] = None,
    allow_network_mock: bool = False,
    private_task: bool = False,
) -> Dict[str, Any]:
    """
    Register a gated ``page.route_web_socket`` mock, abort, or close handler.

    Enforces Decision 46 (``allow_network_mock`` must be explicitly truthy) and
    Decision 45 (fails closed with ``privacy_blocked=True`` whenever
    ``private_task``, ``page._webai_private_task``, or
    ``page._webai_telemetry.private_task`` is set).
    """
    if not allow_network_mock:
        return _error("WebSocket mocking is disabled (allow_network_mock=False).")

    is_private = (
        _is_true_flag(private_task)
        or _is_true_flag(getattr(page, "_webai_private_task", False))
        or _is_true_flag(getattr(getattr(page, "_webai_telemetry", None), "private_task", False))
    )
    if is_private:
        return _error(
            "WebSocket interception is blocked during private/auth-marked tasks (Decision 45).",
            privacy_blocked=True,
        )

    if page is None:
        return _error("page must not be None.")
    if not isinstance(pattern, str) or not pattern.strip():
        return _error("pattern must be a non-empty WebSocket URL pattern string.")

    try:
        valid_close_code = _validate_close_code(close_code)
    except ValueError as exc:
        return _error(str(exc))

    serialized_responses: List[Union[str, bytes]] = []
    if mock_responses is not None:
        if isinstance(mock_responses, (str, bytes, bytearray)) or not isinstance(mock_responses, Sequence):
            return _error("mock_responses must be a sequence of messages when provided.")
        serialized_responses = [_serialize_ws_message(item) for item in mock_responses]

    route_ws = getattr(page, "route_web_socket", None)
    if not callable(route_ws):
        return _error("page does not expose route_web_socket(...).")

    if abort:
        mode = "abort"
    elif mock_responses is not None:
        mode = "mock"
    elif valid_close_code is not None:
        mode = "close"
    else:
        mode = "passthrough"

    async def _ws_handler(ws: Any) -> None:
        """Playwright WebSocketRoute handler executing the configured mock/abort/close mode."""
        try:
            if mode == "abort":
                close_fn = getattr(ws, "close", None)
                if callable(close_fn):
                    await _maybe_await(close_fn(code=valid_close_code if valid_close_code is not None else 1000))
                return

            if mode == "mock":
                send_fn = getattr(ws, "send", None)
                if callable(send_fn):
                    for payload in serialized_responses:
                        await _maybe_await(send_fn(payload))
                if valid_close_code is not None:
                    close_fn = getattr(ws, "close", None)
                    if callable(close_fn):
                        await _maybe_await(close_fn(code=valid_close_code))
                return

            if mode == "close":
                close_fn = getattr(ws, "close", None)
                if callable(close_fn):
                    await _maybe_await(close_fn(code=valid_close_code))
                return

            connect_fn = getattr(ws, "connect_to_server", None)
            if callable(connect_fn):
                await _maybe_await(connect_fn())
        except _RUNTIME_ERRORS as exc:
            _LOGGER.warning("WebSocket route handler failed for pattern '%s': %s", pattern, exc)

    try:
        await _maybe_await(route_ws(pattern, _ws_handler))
    except _RUNTIME_ERRORS as exc:
        return _error(f"Failed to register WebSocket route '{pattern}': {exc}")

    return {
        "ok": True,
        "pattern": pattern,
        "mode": mode,
    }
