"""
WebSocket Communication Client for the AI Brain.

This module establishes and manages the persistent two-way WebSocket connection 
between the Playwright Browser Client and the Local AI Server (`local_webai_server_guided.py`). 
It handles transmitting the DOM accessibility tree for analysis and receiving the 
subsequent action commands for execution.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Awaitable, Callable, Dict, Optional

import websockets

from .config import LOGS_ENABLED, sanitize_ws_url, websocket_url

_ws: Optional[Any] = None
_ws_lock = asyncio.Lock()


class WebAIAuthError(RuntimeError):
    """Raised when the WebSocket server rejects authentication."""
    pass


def _is_ws_closed(ws: Any) -> bool:
    """
    websockets API varies by version:
    - older: ws.closed (bool)
    - newer: ws.close_code (None if open) and/or ws.state
    This function normalizes "is closed?" across versions.
    """
    if ws is None:
        return True

    # websockets <= 11
    if hasattr(ws, "closed"):
        try:
            return bool(ws.closed)
        except Exception:
            pass

    # websockets >= 12 typically has close_code
    if hasattr(ws, "close_code"):
        try:
            return ws.close_code is not None
        except Exception:
            pass

    # some versions expose state
    if hasattr(ws, "state"):
        try:
            # state may be an enum with name "OPEN"/"CLOSED"
            name = getattr(ws.state, "name", str(ws.state))
            return str(name).upper() == "CLOSED"
        except Exception:
            pass

    # fallback: assume it's open if we can't prove it's closed
    return False


async def get_ws() -> Any:
    """Return a cached or newly connected WebSocket with generous keepalive timeouts."""
    global _ws
    async with _ws_lock:
        if _ws and not _is_ws_closed(_ws):
            return _ws

        url = websocket_url()
        safe_url = sanitize_ws_url(url)

        try:
            _ws = await websockets.connect(
                url,
                max_size=None,
                ping_interval=20,
                ping_timeout=120,
                close_timeout=10,
            )
        except websockets.exceptions.InvalidStatusCode as e:
            if getattr(e, "status_code", None) == 401:
                raise WebAIAuthError(
                    f"Authentication failed at {safe_url}. Make sure TOKEN / AI_TOKEN is set correctly."
                ) from e
            raise ConnectionError(f"WebSocket handshake error connecting to {safe_url}: {e}") from e
        except (OSError, Exception) as e:
            raise ConnectionError(f"WebSocket connection to {safe_url} failed: {e}") from e

        return _ws


async def close_ws() -> None:
    global _ws
    async with _ws_lock:
        if _ws and not _is_ws_closed(_ws):
            await _ws.close()
        _ws = None


async def send_message(message: Dict[str, Any]) -> None:
    """Serialize and send a JSON message, reconnecting once if the cached socket closed."""
    global _ws
    data = json.dumps(message)
    if LOGS_ENABLED:
        print("> ws send:", data[:250])
    ws = await get_ws()
    try:
        await ws.send(data)
    except websockets.exceptions.ConnectionClosed:
        async with _ws_lock:
            if _ws is ws:
                _ws = None
        ws = await get_ws()
        await ws.send(data)


async def listen(task_id: str, handler: Callable[[Dict[str, Any]], Awaitable[bool]]) -> None:
    """
    Listen for messages, passing each message to handler.
    If handler returns True, stop listening.
    """
    ws = await get_ws()
    async for raw in ws:
        parsed = json.loads(raw)
        if LOGS_ENABLED and parsed.get("taskId") == task_id:
            print("< ws recv:", json.dumps(parsed)[:250])
        stop = await handler(parsed)
        if stop:
            break
