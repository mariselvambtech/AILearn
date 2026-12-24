"""
Unified Vision LLM Router & Live Runtime Configuration Client.

Fetches dynamic runtime settings from the WebAI API server (``GET /settings``)
with a 15-second TTL cache and graceful ``.env`` fallback, and routes multimodal
visual-DOM planning requests across ``gemini``, ``kimi_k3``, ``openai``, and ``ollama``.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger("webai_vision_router")

SETTINGS_CACHE_TTL_SEC = 15.0

_settings_cache: Dict[str, Any] = {
    "timestamp": 0.0,
    "api_url": None,
    "data": None,
}


def clear_settings_cache() -> None:
    """Clear the cached runtime settings (primarily for testing or manual reload)."""
    _settings_cache["timestamp"] = 0.0
    _settings_cache["api_url"] = None
    _settings_cache["data"] = None


def _env_fallback_settings() -> Dict[str, str]:
    """Build default runtime settings from environment variables when API server is offline."""
    explicit = (
        os.getenv("VISION_PROVIDER")
        or os.getenv("LLM_PROVIDER")
        or ""
    ).strip().lower()

    if not explicit:
        if os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
            provider = "gemini"
        elif os.getenv("KIMI_API_KEY") or os.getenv("MOONSHOT_API_KEY"):
            provider = "kimi_k3"
        elif os.getenv("OPENAI_API_KEY"):
            provider = "openai"
        else:
            provider = "ollama"
    elif explicit == "kimi":
        provider = "kimi_k3"
    else:
        provider = explicit

    default_models = {
        "kimi_k3": os.getenv("KIMI_MODEL", "kimi-k3"),
        "gemini": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        "openai": os.getenv("OPENAI_MODEL", "gpt-4o"),
        "ollama": os.getenv("OLLAMA_MODEL", "hermes3"),
    }
    model = (os.getenv("VISION_MODEL") or default_models.get(provider, "hermes3")).strip()

    return {
        "vision_provider": provider,
        "vision_model": model,
        "llm_temperature": os.getenv("LLM_TEMPERATURE") or os.getenv("OLLAMA_TEMPERATURE", "0.2"),
        "action_timeout_ms": os.getenv("ACTION_TIMEOUT_MS", "10000"),
        "page_load_timeout_ms": os.getenv("PAGE_LOAD_TIMEOUT_MS", "30000"),
        "subprocess_timeout_sec": os.getenv("SUBPROCESS_TIMEOUT_SEC", "600"),
        "max_llm_rounds": os.getenv("MAX_ROUNDS", "12"),
        "max_actions_per_round": os.getenv("MAX_ACTIONS_PER_ROUND", "6"),
        "hitl_threshold": os.getenv("MAX_CONSECUTIVE_FAILURES", "2"),
        "voice_model": os.getenv("VOICE_MODEL", "whisper"),
        "storage_backend": os.getenv("STORAGE_BACKEND", "local"),
        "gcs_bucket_name": os.getenv("GCS_BUCKET_NAME", "webai-enterprise-artifacts-demo"),
    }


def fetch_runtime_settings(
    api_url: Optional[str] = None,
    force_refresh: bool = False,
) -> Dict[str, str]:
    """
    Fetch dynamic runtime settings from ``GET {api_url}/settings`` with a 15-second TTL cache.

    Falls back gracefully to environment variables when the API server is unreachable
    or returns an unexpected error.

    Args:
        api_url: Base API server URL (defaults to ``WEBAI_API_URL`` or ``http://localhost:8000``).
        force_refresh: Bypass the 15-second TTL cache when True.

    Returns:
        Dictionary mapping setting keys to string values.
    """
    target_api = (api_url or os.getenv("WEBAI_API_URL", "http://localhost:8000")).strip().rstrip("/")
    now = time.monotonic()

    if (
        not force_refresh
        and _settings_cache["data"] is not None
        and _settings_cache["api_url"] == target_api
        and (now - float(_settings_cache["timestamp"])) < SETTINGS_CACHE_TTL_SEC
    ):
        return dict(_settings_cache["data"])

    merged = _env_fallback_settings()
    try:
        resp = httpx.get(f"{target_api}/settings", timeout=3.0)
        resp.raise_for_status()
        payload = resp.json()
        for item in payload.get("settings") or []:
            if isinstance(item, dict) and item.get("key") is not None and item.get("value") is not None:
                merged[str(item["key"])] = str(item["value"])
        _settings_cache["timestamp"] = now
        _settings_cache["api_url"] = target_api
        _settings_cache["data"] = dict(merged)
    except Exception as exc:
        logger.debug("Runtime settings fetch fallback to env (%s): %s", target_api, exc)

    return merged


def _strip_data_uri(image_b64: str) -> str:
    """Return raw base64 payload without any ``data:<mime>;base64,`` prefix."""
    if image_b64.startswith("data:") and "," in image_b64:
        return image_b64.split(",", 1)[1]
    return image_b64


async def _gemini_vision_chat(
    system_prompt: str,
    user_prompt: str,
    screenshot_b64: Optional[str],
    model: str,
    temperature: float,
) -> str:
    """Call Google Gemini REST generateContent API with optional inline JPEG screenshot."""
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
    target_model = model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}:generateContent?key={api_key}"

    parts: List[Dict[str, Any]] = [{"text": user_prompt}]
    if screenshot_b64:
        parts.append({
            "inline_data": {
                "mime_type": "image/jpeg",
                "data": _strip_data_uri(screenshot_b64),
            }
        })

    payload: Dict[str, Any] = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": temperature},
    }
    if system_prompt:
        payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    timeout = float(os.getenv("GEMINI_TIMEOUT", "60.0"))
    safe_endpoint = endpoint.split("?", 1)[0]
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                endpoint,
                headers={"Content-Type": "application/json"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.error("Gemini vision request to %s failed: %s", safe_endpoint, exc)
        raise RuntimeError(f"Gemini vision request to {safe_endpoint} failed: {exc}") from exc

    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    content_parts = (candidates[0].get("content") or {}).get("parts") or []
    return "".join(str(p.get("text") or "") for p in content_parts)


async def _openai_vision_chat(
    system_prompt: str,
    user_prompt: str,
    screenshot_b64: Optional[str],
    model: str,
    temperature: float,
) -> str:
    """Call OpenAI-compatible /v1/chat/completions with optional multimodal image_url."""
    api_key = os.getenv("OPENAI_API_KEY", "")
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    target_model = model or os.getenv("OPENAI_MODEL", "gpt-4o")
    endpoint = f"{base_url}/chat/completions"

    headers: Dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    if screenshot_b64:
        img_url = screenshot_b64 if screenshot_b64.startswith("data:") else f"data:image/jpeg;base64,{screenshot_b64}"
        user_msg: Dict[str, Any] = {
            "role": "user",
            "content": [
                {"type": "text", "text": user_prompt},
                {"type": "image_url", "image_url": {"url": img_url}},
            ],
        }
    else:
        user_msg = {"role": "user", "content": user_prompt}

    messages: List[Dict[str, Any]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append(user_msg)

    payload: Dict[str, Any] = {
        "model": target_model,
        "messages": messages,
        "temperature": temperature,
    }
    timeout = float(os.getenv("OPENAI_TIMEOUT", "60.0"))
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(endpoint, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.error("OpenAI vision request to %s failed: %s", endpoint, exc)
        raise RuntimeError(f"OpenAI vision request to {endpoint} failed: {exc}") from exc

    choices = data.get("choices") or []
    if not choices:
        return ""
    return str((choices[0].get("message") or {}).get("content") or "")


async def _ollama_vision_chat(
    system_prompt: str,
    user_prompt: str,
    screenshot_b64: Optional[str],
    model: str,
    temperature: float,
) -> str:
    """Call local Ollama /api/chat with optional base64 images array."""
    raw_url = (os.getenv("OLLAMA_URL") or os.getenv("WEBAI_OLLAMA_URL") or "http://127.0.0.1:11434/api/chat").strip()
    if "://" not in raw_url or not raw_url.split("://", 1)[1].strip("/"):
        raw_url = "http://127.0.0.1:11434/api/chat"
    endpoint = raw_url if raw_url.rstrip("/").endswith("/api/chat") else f"{raw_url.rstrip('/')}/api/chat"
    target_model = model or os.getenv("OLLAMA_MODEL", "hermes3")

    user_msg: Dict[str, Any] = {"role": "user", "content": user_prompt}
    if screenshot_b64:
        user_msg["images"] = [_strip_data_uri(screenshot_b64)]

    messages: List[Dict[str, Any]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append(user_msg)

    payload: Dict[str, Any] = {
        "model": target_model,
        "stream": False,
        "format": "json",
        "messages": messages,
        "options": {"temperature": temperature},
    }
    timeout = float(os.getenv("OLLAMA_TIMEOUT", "60.0"))
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                endpoint,
                headers={"Content-Type": "application/json"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.error("Ollama vision request to %s failed: %s", endpoint, exc)
        raise RuntimeError(f"Ollama vision request to {endpoint} failed: {exc}") from exc

    return str((data.get("message") or {}).get("content") or "")


async def vision_plan_chat(
    system_prompt: str,
    user_prompt: str,
    screenshot_b64: Optional[str] = None,
    settings: Optional[Dict[str, str]] = None,
) -> str:
    """
    Route multimodal/text planning requests across ``gemini``, ``kimi_k3``, ``openai``, and ``ollama``.

    Args:
        system_prompt: System instructions and allowed action grammar.
        user_prompt: Task context and pruned DOM snapshot.
        screenshot_b64: Optional base64-encoded screenshot for visual planning.
        settings: Optional runtime settings dictionary; fetched via ``fetch_runtime_settings()`` if omitted.

    Returns:
        Assistant response content string.
    """
    cfg = settings if settings is not None else fetch_runtime_settings()
    provider = (cfg.get("vision_provider") or os.getenv("LLM_PROVIDER", "ollama")).strip().lower()
    if provider == "kimi":
        provider = "kimi_k3"
    model = (cfg.get("vision_model") or "").strip()
    temperature = float(cfg.get("llm_temperature") or "0.2")

    if provider == "kimi_k3":
        try:
            from .kimi_client import kimi_chat
        except ImportError:
            from kimi_client import kimi_chat  # type: ignore
        kimi_kwargs: Dict[str, Any] = {"screenshot_base64": screenshot_b64}
        if model and model != "kimi-k3":
            kimi_kwargs["model"] = model
        if "llm_temperature" in cfg and cfg["llm_temperature"] not in (None, ""):
            kimi_kwargs["temperature"] = temperature
        return await kimi_chat(
            system_prompt,
            user_prompt,
            **kimi_kwargs,
        )

    if provider == "gemini":
        return await _gemini_vision_chat(system_prompt, user_prompt, screenshot_b64, model, temperature)

    if provider == "openai":
        return await _openai_vision_chat(system_prompt, user_prompt, screenshot_b64, model, temperature)

    return await _ollama_vision_chat(system_prompt, user_prompt, screenshot_b64, model, temperature)
