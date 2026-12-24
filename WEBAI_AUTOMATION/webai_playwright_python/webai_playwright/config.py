"""
Configuration Manager for the Playwright Client.

This module handles parsing settings from `webai.config.json` and environment 
variables, establishing the base configuration for API URLs, debugging flags, 
and local server endpoints used throughout the client execution.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

_CONFIG_CACHE: Optional[Dict[str, Any]] = None


def _load_config_file() -> Dict[str, Any]:
    global _CONFIG_CACHE
    if _CONFIG_CACHE is not None:
        return _CONFIG_CACHE
    cfg: Dict[str, Any] = {}
    path = Path.cwd() / "webai.config.json"
    if path.exists():
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
    _CONFIG_CACHE = cfg
    return cfg


def get_config_value(key: str, default: Optional[str] = None) -> Optional[str]:
    cfg = _load_config_file()
    # Upstream commonly uses AI_TOKEN; support both.
    if key == "TOKEN" and os.environ.get("AI_TOKEN"):
        return os.environ.get("AI_TOKEN")
    if key in os.environ and os.environ[key] != "":
        return os.environ[key]
    if key in cfg and cfg[key] not in (None, ""):
        return str(cfg[key])
    return default


def resolve_token() -> Optional[str]:
    """Resolve TOKEN / AI_TOKEN dynamically from env or webai.config.json."""
    return get_config_value("TOKEN")


def _default_ai_host_port() -> str:
    raw_host = (get_config_value("AI_SERVER_HOST", "127.0.0.1") or "127.0.0.1").strip()
    if raw_host in ("", "0.0.0.0"):
        raw_host = "127.0.0.1"
    raw_port = (get_config_value("AI_SERVER_PORT", "8765") or "8765").strip()
    return f"{raw_host}:{raw_port}" if ":" not in raw_host else raw_host


TOKEN = resolve_token()
WEBSOCKET_PROTOCOL = get_config_value("WEBSOCKET_PROTOCOL", "ws")
WEBSOCKET_HOST = get_config_value("WEBSOCKET_HOST") or _default_ai_host_port()
PACKAGE_NAME = get_config_value("PACKAGE_NAME", "webai")
LOGS_ENABLED = (get_config_value("LOGS_ENABLED", "false") or "false").lower() == "true"
MAX_TASK_CHARS = int(get_config_value("MAX_TASK_CHARS", "2000") or "2000")

WEBDRIVER_ELEMENT_KEY = "element-6066-11e4-a52e-4f735466cecf"


def sanitize_ws_url(url: str) -> str:
    """Redact authentication key query parameters before logging a WebSocket URL."""
    try:
        parsed = urlparse(url)
        if not parsed.query:
            return url
        params = [(k, "***" if k.lower() in {"key", "token", "api_key"} else v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)]
        return urlunparse(parsed._replace(query=urlencode(params)))
    except Exception:
        return url


def websocket_url() -> str:
    """Build WebSocket URL from WEBAI_WS_URL, WEBSOCKET_HOST, or AI_SERVER_HOST/PORT."""
    key = resolve_token() or ""
    explicit_ws = get_config_value("WEBAI_WS_URL")
    if explicit_ws:
        parsed = urlparse(explicit_ws.strip())
        scheme = parsed.scheme or "ws"
        if scheme == "http":
            scheme = "ws"
        elif scheme == "https":
            scheme = "wss"
        host_part = parsed.netloc or _default_ai_host_port()
        path = parsed.path or "/api"
        params = dict(parse_qsl(parsed.query, keep_blank_values=True))
        if "key" not in params:
            params["key"] = key
        return urlunparse((scheme, host_part, path, "", urlencode(params), ""))

    proto = (get_config_value("WEBSOCKET_PROTOCOL") or WEBSOCKET_PROTOCOL or "ws").strip().lower()
    if proto in ("https", "wss"):
        ws_proto = "wss"
    else:
        ws_proto = "ws"

    host = (get_config_value("WEBSOCKET_HOST") or _default_ai_host_port()).strip()
    if not host:
        host = _default_ai_host_port()

    return f"{ws_proto}://{host}/api?key={key}"
