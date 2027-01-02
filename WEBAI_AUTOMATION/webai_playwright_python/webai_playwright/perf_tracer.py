"""
Isolated Chrome DevTools Protocol (CDP) performance tracing & Web Vitals
insights module (Rule 9).

Provides:
1. ``start_perf_trace``: attaches a CDP session (or degrades gracefully on
   non-Chromium engines/mocks), sends ``Performance.enable``, and records
   trace metadata on ``page._webai_perf_trace``.
2. ``stop_perf_trace``: validates optional ``output_path`` containment BEFORE
   teardown, collects CDP ``Performance.getMetrics`` plus browser DOM timing
   entries, safely sends ``Performance.disable`` in cleanup, clears
   ``page._webai_perf_trace``, and optionally writes a JSON artifact.
3. ``analyze_perf_insights``: extracts Web Vitals (``ttfb_ms``, ``fcp_ms``,
   ``lcp_ms``, ``cls``, ``dom_content_loaded_ms``, ``load_event_ms``) plus
   optional CDP metrics and generates threshold-based ``insights``.

All public functions enforce the Decision 45 privacy fail-closed gate via
``_is_private_target``.
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
import inspect
import json
import logging
import math
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple, Union

from playwright.async_api import (
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
)

_LOGGER = logging.getLogger(__name__)

DEFAULT_EXPORT_DIR: Path = (
    Path(__file__).resolve().parent.parent / "recordings"
).resolve(strict=False)

_PRIVACY_BLOCKED_MSG: str = (
    "Performance tracing is disabled during private/auth-marked tasks (Decision 45)."
)

_RUNTIME_ERRORS: Tuple[type[BaseException], ...] = (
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
    json.JSONDecodeError,
)

_COLLECT_PERF_ENTRIES_JS: str = """
() => new Promise((resolve) => {
    if (typeof performance === "undefined" || typeof performance.getEntriesByType !== "function") {
        resolve({
            supported: false,
            navigation: [],
            paint: [],
            largest_contentful_paint: [],
            layout_shift: [],
            resource_count: 0,
        });
        return;
    }
    const safeGet = (type) => {
        try {
            return Array.from(performance.getEntriesByType(type) || []).map((entry) => {
                if (!entry || typeof entry !== "object") return {};
                if (typeof entry.toJSON === "function") {
                    try { return entry.toJSON(); } catch (_) {}
                }
                return Object.assign({}, entry);
            });
        } catch (_) {
            return [];
        }
    };
    const navigation = safeGet("navigation");
    const paint = safeGet("paint");
    const lcp = safeGet("largest-contentful-paint");
    const layoutShift = safeGet("layout-shift");
    const resources = safeGet("resource");

    if (typeof PerformanceObserver !== "function" || (lcp.length > 0 && layoutShift.length > 0)) {
        resolve({
            supported: true,
            navigation,
            paint,
            largest_contentful_paint: lcp,
            layout_shift: layoutShift,
            resource_count: resources.length,
        });
        return;
    }

    const observers = [];
    const observeBuffered = (type, target) => {
        if (target.length > 0) return;
        try {
            const po = new PerformanceObserver((list) => {
                for (const entry of list.getEntries()) {
                    if (!entry || typeof entry !== "object") continue;
                    if (typeof entry.toJSON === "function") {
                        try { target.push(entry.toJSON()); continue; } catch (_) {}
                    }
                    target.push({
                        startTime: entry.startTime,
                        renderTime: entry.renderTime,
                        loadTime: entry.loadTime,
                        size: entry.size,
                        value: entry.value,
                        hadRecentInput: entry.hadRecentInput,
                    });
                }
            });
            po.observe({ type, buffered: true });
            observers.push(po);
        } catch (_) {}
    };

    observeBuffered("largest-contentful-paint", lcp);
    observeBuffered("layout-shift", layoutShift);

    if (observers.length === 0) {
        resolve({
            supported: true,
            navigation,
            paint,
            largest_contentful_paint: lcp,
            layout_shift: layoutShift,
            resource_count: resources.length,
        });
        return;
    }

    setTimeout(() => {
        for (const po of observers) {
            try { po.disconnect(); } catch (_) {}
        }
        resolve({
            supported: true,
            navigation,
            paint,
            largest_contentful_paint: lcp,
            layout_shift: layoutShift,
            resource_count: resources.length,
        });
    }, 15);
})
""".strip()

_VITAL_SPECS: Tuple[Dict[str, Any], ...] = (
    {
        "metric": "ttfb_ms",
        "label": "Time to First Byte (TTFB)",
        "unit": "ms",
        "good_max": 800.0,
        "needs_improvement_max": 1800.0,
        "advice_improve": "Reduce server response latency, enable edge/CDN caching, or optimize backend queries.",
        "advice_poor": "TTFB exceeds 1800ms; investigate slow backend endpoints, cold starts, DNS/TLS, and missing caching.",
    },
    {
        "metric": "fcp_ms",
        "label": "First Contentful Paint (FCP)",
        "unit": "ms",
        "good_max": 1800.0,
        "needs_improvement_max": 3000.0,
        "advice_improve": "Eliminate render-blocking stylesheets/scripts and inline critical CSS.",
        "advice_poor": "FCP exceeds 3000ms; defer non-critical JS, trim blocking CSS, and preconnect critical origins.",
    },
    {
        "metric": "lcp_ms",
        "label": "Largest Contentful Paint (LCP)",
        "unit": "ms",
        "good_max": 2500.0,
        "needs_improvement_max": 4000.0,
        "advice_improve": "Preload the LCP image/font asset and reduce main-thread work before initial render.",
        "advice_poor": "LCP exceeds 4000ms; prioritize hero resource loading, compress media, and remove render blockers.",
    },
    {
        "metric": "cls",
        "label": "Cumulative Layout Shift (CLS)",
        "unit": "score",
        "good_max": 0.1,
        "needs_improvement_max": 0.25,
        "advice_improve": "Set explicit width/height or aspect-ratio on media and reserve space for async widgets.",
        "advice_poor": "CLS exceeds 0.25; reserve layout dimensions for images/ads/embeds and avoid inserting DOM above content.",
    },
)


def _error(message: str, **extra: Any) -> Dict[str, Any]:
    """Build a structured failure response dictionary."""
    payload: Dict[str, Any] = {"ok": False, "error": message}
    payload.update(extra)
    return payload


def _privacy_blocked() -> Dict[str, Any]:
    """Return the Decision 45 fail-closed payload for privacy-marked tasks."""
    return {
        "ok": False,
        "privacy_blocked": True,
        "error": _PRIVACY_BLOCKED_MSG,
    }


def _has_private_flag(obj: Any) -> bool:
    """Return True when ``obj`` or its telemetry explicitly sets ``private_task is True``."""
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
    Evaluate Decision 45 privacy status for ``target`` and explicit ``private_task``.

    Returns True when ``private_task`` is truthy, or when ``target`` or
    ``target.context`` has ``_webai_private_task is True`` or
    ``_webai_telemetry.private_task is True``. Safe against unconfigured
    ``MagicMock`` objects.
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


async def _maybe_await(result: Any) -> Any:
    """Await ``result`` if awaitable, otherwise return it directly (MagicMock-safe)."""
    if inspect.isawaitable(result):
        return await result
    return result


def _is_finite_number(value: Any) -> bool:
    """Return True when ``value`` is a finite int or float (excluding bool)."""
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def _as_round_float(value: Any, digits: int = 3) -> Optional[float]:
    """Convert ``value`` to a rounded finite float, or return ``None``."""
    if not _is_finite_number(value):
        return None
    return round(float(value), digits)


def _resolve_export_roots(
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> List[Path]:
    """Resolve allowed artifact export roots from explicit args, env, or default."""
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


def _validate_output_path(
    output_path: Union[str, Path],
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> Path:
    """Validate an artifact path against null bytes, directory targets, and root containment."""
    if not isinstance(output_path, (str, Path)):
        raise ValueError(
            f"output_path must be a str or Path, got {type(output_path).__name__}."
        )

    raw = str(output_path)
    if "\x00" in raw or not raw.strip():
        raise ValueError(f"Invalid output path: {output_path!r}.")

    cleaned = raw.strip()
    if cleaned in (".", "..") or cleaned.endswith(("/", "\\")):
        raise ValueError(f"Output path must reference a file, got {output_path!r}.")

    roots = _resolve_export_roots(allowed_roots=allowed_roots)
    candidate = Path(cleaned).expanduser()
    if candidate.is_absolute():
        resolved = candidate.resolve(strict=False)
    else:
        resolved = (roots[0] / candidate).resolve(strict=False)

    if not any(resolved.is_relative_to(root) for root in roots):
        raise PermissionError(
            f"Output path '{resolved}' is outside allowed export directories."
        )

    if resolved in roots or (resolved.exists() and resolved.is_dir()):
        raise ValueError(f"Output path must be a file path, not a directory: '{resolved}'.")

    return resolved


async def _open_cdp_session(
    page: Any,
    cdp_session_factory: Optional[Any] = None,
) -> Tuple[Optional[Any], Optional[str]]:
    """Open a CDP session via ``cdp_session_factory`` or ``page.context.new_cdp_session``."""
    if cdp_session_factory is not None:
        if not callable(cdp_session_factory):
            return None, "cdp_session_factory is not callable; continuing without CDP metrics."
        try:
            call_with_page = True
            try:
                sig = inspect.signature(cdp_session_factory)
                has_var_pos = any(
                    param.kind == inspect.Parameter.VAR_POSITIONAL
                    for param in sig.parameters.values()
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
            return None, f"CDP session factory failed ({exc}); continuing without CDP metrics."

    ctx = getattr(page, "context", None)
    new_cdp_fn = getattr(ctx, "new_cdp_session", None)
    if not callable(new_cdp_fn):
        return None, "page.context.new_cdp_session is unavailable; continuing without CDP metrics."
    try:
        session = await _maybe_await(new_cdp_fn(page))
        return session, None
    except _RUNTIME_ERRORS as exc:
        return None, f"CDP session unavailable ({exc}); continuing without CDP metrics."


async def _send_cdp(
    cdp_session: Any,
    method: str,
    params: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[Any], Optional[str]]:
    """Send a CDP command, returning ``(response, warning)``."""
    send_fn = getattr(cdp_session, "send", None)
    if not callable(send_fn):
        return None, f"CDP session does not expose .send(...); skipped {method}."
    try:
        if params is None:
            response = await _maybe_await(send_fn(method))
        else:
            response = await _maybe_await(send_fn(method, params))
        return response, None
    except _RUNTIME_ERRORS as exc:
        return None, f"CDP command '{method}' failed ({exc}); continuing without it."


async def _cleanup_cdp_session(
    cdp_session: Any,
    warnings: List[str],
    *,
    detach: bool = True,
) -> None:
    """Safely send ``Performance.disable`` and optionally detach a CDP session."""
    if cdp_session is None:
        return
    _, disable_warn = await _send_cdp(cdp_session, "Performance.disable")
    if disable_warn:
        warnings.append(disable_warn)
    if detach:
        detach_fn = getattr(cdp_session, "detach", None)
        if callable(detach_fn):
            try:
                await _maybe_await(detach_fn())
            except _RUNTIME_ERRORS as exc:
                warnings.append(f"CDP session detach failed ({exc}).")


def _parse_cdp_metrics(raw_res: Any) -> Dict[str, float]:
    """Normalize a CDP ``Performance.getMetrics`` payload into ``{name: value}``."""
    if not isinstance(raw_res, Mapping):
        return {}
    raw_metrics = raw_res.get("metrics")
    parsed: Dict[str, float] = {}
    if isinstance(raw_metrics, Sequence) and not isinstance(raw_metrics, (str, bytes)):
        for item in raw_metrics:
            if isinstance(item, Mapping) and "name" in item and _is_finite_number(item.get("value")):
                parsed[str(item["name"])] = float(item["value"])
        return parsed
    if isinstance(raw_metrics, Mapping):
        for key, value in raw_metrics.items():
            if _is_finite_number(value):
                parsed[str(key)] = float(value)
    return parsed


def _normalize_entries_payload(raw_entries: Any) -> Tuple[Dict[str, Any], bool]:
    """Normalize DOM performance entries returned by ``page.evaluate``."""
    empty: Dict[str, Any] = {
        "navigation": [],
        "paint": [],
        "largest_contentful_paint": [],
        "layout_shift": [],
        "resource_count": 0,
    }
    if not isinstance(raw_entries, Mapping):
        return empty, False

    supported = raw_entries.get("supported") is not False

    def _entry_list(*keys: str) -> List[Dict[str, Any]]:
        for key in keys:
            val = raw_entries.get(key)
            if isinstance(val, Sequence) and not isinstance(val, (str, bytes)):
                return [dict(item) for item in val if isinstance(item, Mapping)]
        return []

    raw_res_count = raw_entries.get("resource_count", 0)
    res_count = int(raw_res_count) if _is_finite_number(raw_res_count) else 0

    normalized = {
        "navigation": _entry_list("navigation"),
        "paint": _entry_list("paint"),
        "largest_contentful_paint": _entry_list(
            "largest_contentful_paint", "largest-contentful-paint", "lcp"
        ),
        "layout_shift": _entry_list("layout_shift", "layout-shift", "cls"),
        "resource_count": res_count,
    }
    return normalized, supported


async def _collect_dom_entries(
    page: Any,
    warnings: List[str],
) -> Tuple[Dict[str, Any], bool]:
    """Evaluate browser Performance APIs via ``page.evaluate`` with graceful fallback."""
    evaluate_fn = getattr(page, "evaluate", None)
    if not callable(evaluate_fn):
        warnings.append("page.evaluate is unavailable; skipping DOM performance entries.")
        return _normalize_entries_payload(None)

    try:
        raw = await _maybe_await(evaluate_fn(_COLLECT_PERF_ENTRIES_JS))
    except _RUNTIME_ERRORS as exc:
        warnings.append(f"page.evaluate failed collecting performance entries ({exc}).")
        return _normalize_entries_payload(None)

    if not isinstance(raw, Mapping):
        warnings.append("page.evaluate did not return a performance entries mapping.")
        return _normalize_entries_payload(None)

    entries, supported = _normalize_entries_payload(raw)
    if not supported:
        warnings.append("Browser Performance API is unavailable in this environment.")
    return entries, supported


def _clear_trace_state(page: Any) -> None:
    """Clear ``page._webai_perf_trace`` safely after trace stop."""
    existing = getattr(page, "_webai_perf_trace", None)
    if not isinstance(existing, dict):
        return
    try:
        delattr(page, "_webai_perf_trace")
    except AttributeError:
        try:
            setattr(page, "_webai_perf_trace", None)
        except AttributeError as exc:
            _LOGGER.debug("Could not clear _webai_perf_trace on page: %s", exc)


def _extract_vitals(entries: Mapping[str, Any], supported: bool) -> Dict[str, Optional[float]]:
    """Compute Web Vitals and navigation timings from normalized DOM performance entries."""
    nav_list = entries.get("navigation") or []
    nav: Mapping[str, Any] = nav_list[0] if nav_list and isinstance(nav_list[0], Mapping) else {}
    nav_start = float(nav["startTime"]) if _is_finite_number(nav.get("startTime")) else 0.0

    def _nav_elapsed(primary_key: str, fallback_key: Optional[str] = None) -> Optional[float]:
        raw_val = nav.get(primary_key)
        if not _is_finite_number(raw_val) and fallback_key is not None:
            raw_val = nav.get(fallback_key)
        if not _is_finite_number(raw_val):
            return None
        return _as_round_float(max(0.0, float(raw_val) - nav_start))

    ttfb_ms = _nav_elapsed("responseStart")
    dom_content_loaded_ms = _nav_elapsed("domContentLoadedEventEnd", "domContentLoadedEventStart")
    load_event_ms = _nav_elapsed("loadEventEnd", "loadEventStart")

    fcp_ms: Optional[float] = None
    for paint_item in entries.get("paint") or []:
        if (
            isinstance(paint_item, Mapping)
            and paint_item.get("name") == "first-contentful-paint"
            and _is_finite_number(paint_item.get("startTime"))
        ):
            fcp_ms = _as_round_float(paint_item.get("startTime"))
            break

    lcp_ms: Optional[float] = None
    lcp_entries = entries.get("largest_contentful_paint") or []
    if lcp_entries:
        last_lcp = lcp_entries[-1]
        if isinstance(last_lcp, Mapping):
            for key in ("startTime", "renderTime", "loadTime"):
                if _is_finite_number(last_lcp.get(key)):
                    lcp_ms = _as_round_float(last_lcp.get(key))
                    break

    cls: Optional[float] = None
    if supported:
        cls_total = 0.0
        for shift in entries.get("layout_shift") or []:
            if not isinstance(shift, Mapping):
                continue
            if shift.get("hadRecentInput") is True:
                continue
            val = shift.get("value")
            if _is_finite_number(val) and float(val) >= 0.0:
                cls_total += float(val)
        cls = round(cls_total, 4)

    return {
        "ttfb_ms": ttfb_ms,
        "fcp_ms": fcp_ms,
        "lcp_ms": lcp_ms,
        "cls": cls,
        "dom_content_loaded_ms": dom_content_loaded_ms,
        "load_event_ms": load_event_ms,
    }


def _build_insights(vitals: Mapping[str, Optional[float]]) -> List[Dict[str, Any]]:
    """Generate structured Web Vitals insights and actionable recommendations."""
    insights: List[Dict[str, Any]] = []
    for spec in _VITAL_SPECS:
        metric = spec["metric"]
        value = vitals.get(metric)
        if value is None:
            status = "unavailable"
            recommendation = (
                "Metric unavailable on current page or mock environment; ensure page "
                "navigated and the browser Performance API is supported."
            )
        elif value <= spec["good_max"]:
            status = "good"
            recommendation = "Within recommended Web Vitals budget."
        elif value <= spec["needs_improvement_max"]:
            status = "needs_improvement"
            recommendation = spec["advice_improve"]
        else:
            status = "poor"
            recommendation = spec["advice_poor"]

        insights.append(
            {
                "metric": metric,
                "label": spec["label"],
                "value": value,
                "unit": spec["unit"],
                "status": status,
                "thresholds": {
                    "good_max": spec["good_max"],
                    "needs_improvement_max": spec["needs_improvement_max"],
                },
                "recommendation": recommendation,
            }
        )
    return insights


async def start_perf_trace(
    page: Any,
    *,
    private_task: bool = False,
    cdp_session_factory: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Start a performance trace on ``page`` using CDP ``Performance.enable``.

    Enforces Decision 45 privacy gate first. Degrades gracefully on non-Chromium
    engines or mocks lacking CDP by recording warnings while still storing trace
    state on ``page._webai_perf_trace``.
    """
    if _is_private_target(page, private_task=private_task):
        return _privacy_blocked()

    if page is None:
        return _error("page must not be None.")

    warnings: List[str] = []

    prior_state = getattr(page, "_webai_perf_trace", None)
    if isinstance(prior_state, dict) and prior_state.get("cdp_session") is not None:
        await _cleanup_cdp_session(prior_state.get("cdp_session"), warnings, detach=True)
        _clear_trace_state(page)

    cdp_session, cdp_warning = await _open_cdp_session(page, cdp_session_factory)
    if cdp_warning:
        warnings.append(cdp_warning)

    cdp_enabled = False
    if cdp_session is not None:
        _, enable_warn = await _send_cdp(cdp_session, "Performance.enable")
        if enable_warn:
            warnings.append(enable_warn)
            cdp_session = None
        else:
            cdp_enabled = True

    trace_state: Dict[str, Any] = {
        "started_at_monotonic": time.monotonic(),
        "started_at_epoch": time.time(),
        "cdp_session": cdp_session if cdp_enabled else None,
        "cdp_enabled": cdp_enabled,
        "warnings": list(warnings),
    }
    try:
        setattr(page, "_webai_perf_trace", trace_state)
    except AttributeError:
        warnings.append("Could not attach _webai_perf_trace state to page.")

    return {
        "ok": True,
        "started": True,
        "cdp_enabled": cdp_enabled,
        "warnings": warnings,
    }


async def stop_perf_trace(
    page: Any,
    *,
    output_path: Optional[Union[str, Path]] = None,
    private_task: bool = False,
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> Dict[str, Any]:
    """
    Stop an active performance trace, collect CDP/DOM metrics, and optionally write JSON.

    Enforces Decision 45 privacy gate first, then validates ``output_path`` (null bytes,
    directory targets, and root containment under ``allowed_roots`` / ``WEBAI_EXPORT_ROOT``
    / ``<CLIENT_DIR>/recordings``) BEFORE running any CDP teardown or state cleanup.
    """
    if _is_private_target(page, private_task=private_task):
        return _privacy_blocked()

    if page is None:
        return _error("page must not be None.")

    validated_path: Optional[Path] = None
    if output_path is not None:
        try:
            validated_path = _validate_output_path(output_path, allowed_roots=allowed_roots)
        except (ValueError, PermissionError) as exc:
            return _error(f"{type(exc).__name__}: {exc}")

    warnings: List[str] = []
    raw_state = getattr(page, "_webai_perf_trace", None)
    trace_state: Optional[Dict[str, Any]] = (
        raw_state if isinstance(raw_state, dict) else None
    )

    duration_ms: Optional[float] = None
    cdp_session: Optional[Any] = None
    if trace_state is not None:
        started_mono = trace_state.get("started_at_monotonic")
        if _is_finite_number(started_mono):
            duration_ms = round(max(0.0, (time.monotonic() - float(started_mono)) * 1000.0), 3)
        cdp_session = trace_state.get("cdp_session")
        if cdp_session is None:
            warnings.append("Trace had no active CDP session; returning DOM performance entries only.")
    else:
        warnings.append("No active perf trace session found on page; returning current DOM entries.")

    metrics: Dict[str, float] = {}
    try:
        if cdp_session is not None:
            raw_metrics, metrics_warn = await _send_cdp(cdp_session, "Performance.getMetrics")
            if metrics_warn:
                warnings.append(metrics_warn)
            else:
                metrics = _parse_cdp_metrics(raw_metrics)

        entries, _ = await _collect_dom_entries(page, warnings)
    finally:
        if cdp_session is not None:
            await _cleanup_cdp_session(cdp_session, warnings, detach=True)
        _clear_trace_state(page)

    path_str: Optional[str] = None
    if validated_path is not None:
        raw_url = getattr(page, "url", None)
        artifact_payload: Dict[str, Any] = {
            "ok": True,
            "url": raw_url if isinstance(raw_url, str) else None,
            "duration_ms": duration_ms,
            "metrics": metrics,
            "entries": entries,
            "warnings": warnings,
        }
        try:
            validated_path.parent.mkdir(parents=True, exist_ok=True)
            validated_path.write_text(
                json.dumps(artifact_payload, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
            path_str = str(validated_path)
        except OSError as exc:
            return _error(
                f"Failed to write performance trace artifact '{validated_path}': {exc}",
                metrics=metrics,
                entries=entries,
                duration_ms=duration_ms,
                path=str(validated_path),
                warnings=warnings,
            )

    return {
        "ok": True,
        "metrics": metrics,
        "entries": entries,
        "duration_ms": duration_ms,
        "path": path_str,
        "warnings": warnings,
    }


async def analyze_perf_insights(
    page: Any,
    *,
    private_task: bool = False,
    cdp_session_factory: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Collect Web Vitals (TTFB, FCP, LCP, CLS, DCL, Load) and structured insights on ``page``.

    Enforces Decision 45 privacy gate first. Queries ``performance.getEntriesByType`` via
    ``page.evaluate`` and optionally gathers CDP ``Performance.getMetrics`` without
    tearing down an already-active trace session.
    """
    if _is_private_target(page, private_task=private_task):
        return _privacy_blocked()

    if page is None:
        return _error("page must not be None.")

    warnings: List[str] = []
    entries, supported = await _collect_dom_entries(page, warnings)
    vitals = _extract_vitals(entries, supported=supported)
    insights = _build_insights(vitals)

    cdp_metrics: Dict[str, float] = {}
    raw_state = getattr(page, "_webai_perf_trace", None)
    active_cdp = (
        raw_state.get("cdp_session")
        if isinstance(raw_state, dict) and raw_state.get("cdp_session") is not None
        else None
    )

    if active_cdp is not None:
        raw_metrics, metrics_warn = await _send_cdp(active_cdp, "Performance.getMetrics")
        if metrics_warn:
            warnings.append(metrics_warn)
        else:
            cdp_metrics = _parse_cdp_metrics(raw_metrics)
    else:
        temp_cdp, cdp_warning = await _open_cdp_session(page, cdp_session_factory)
        if cdp_warning:
            warnings.append(cdp_warning)
        if temp_cdp is not None:
            cdp_enabled = False
            try:
                _, enable_warn = await _send_cdp(temp_cdp, "Performance.enable")
                if enable_warn:
                    warnings.append(enable_warn)
                else:
                    cdp_enabled = True
                    raw_metrics, metrics_warn = await _send_cdp(
                        temp_cdp, "Performance.getMetrics"
                    )
                    if metrics_warn:
                        warnings.append(metrics_warn)
                    else:
                        cdp_metrics = _parse_cdp_metrics(raw_metrics)
            finally:
                if cdp_enabled:
                    await _cleanup_cdp_session(temp_cdp, warnings, detach=True)

    return {
        "ok": True,
        "vitals": vitals,
        "cdp_metrics": cdp_metrics,
        "insights": insights,
        "warnings": warnings,
    }
