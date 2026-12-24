"""
Live CDP Screencast streaming helper for Playwright runs.

Streams JPEG frames over Chrome DevTools Protocol (`Page.startScreencast`)
to ``recordings/run_{run_id}_live.jpg`` while a job is running so the WebAI
Dashboard can display a live browser viewport via ``/api/runs/{run_id}/stream.mjpg``.
"""
from __future__ import annotations

import asyncio
import base64
from pathlib import Path
from typing import Any, Dict, Optional


class LiveScreencast:
    """Manages an active CDP `Page.startScreencast` session for one page."""

    def __init__(
        self,
        page: Any,
        run_id: Any,
        client_dir: Optional[Path] = None,
    ) -> None:
        self.page = page
        self.run_id = run_id
        base_dir = Path(client_dir) if client_dir else Path.cwd()
        self.recordings_dir = base_dir / "recordings"
        self.frame_path = self.recordings_dir / f"run_{run_id}_live.jpg"
        self._tmp_path = self.recordings_dir / f"run_{run_id}_live.jpg.tmp"
        self._cdp: Optional[Any] = None
        self._active = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def _on_frame(self, params: Dict[str, Any]) -> None:
        """Write latest screencast JPEG atomically and acknowledge CDP frame."""
        try:
            b64_data = params.get("data")
            if b64_data:
                raw = base64.b64decode(b64_data)
                self.recordings_dir.mkdir(parents=True, exist_ok=True)
                self._tmp_path.write_bytes(raw)
                self._tmp_path.replace(self.frame_path)
        except Exception:
            pass

        session_id = params.get("sessionId")
        if session_id is not None and self._cdp is not None:
            try:
                coro = self._cdp.send("Page.screencastFrameAck", {"sessionId": session_id})
                if self._loop and self._loop.is_running():
                    self._loop.create_task(coro)
                else:
                    asyncio.ensure_future(coro)
            except Exception:
                pass

    async def start(self) -> bool:
        """Attach CDP session and start JPEG screencasting (best-effort)."""
        try:
            self.recordings_dir.mkdir(parents=True, exist_ok=True)
            self._loop = asyncio.get_running_loop()
            context = getattr(self.page, "context", None)
            if context is None or not hasattr(context, "new_cdp_session"):
                return False
            self._cdp = await context.new_cdp_session(self.page)
            self._cdp.on("Page.screencastFrame", self._on_frame)
            await self._cdp.send(
                "Page.startScreencast",
                {
                    "format": "jpeg",
                    "quality": 60,
                    "maxWidth": 1280,
                    "maxHeight": 720,
                    "everyNthFrame": 1,
                },
            )
            self._active = True
            return True
        except Exception:
            return False

    async def stop(self) -> None:
        """Stop CDP screencasting and remove temporary live JPEG artifacts."""
        try:
            if self._active and self._cdp is not None:
                await self._cdp.send("Page.stopScreencast")
        except Exception:
            pass
        self._active = False
        for path in (self.frame_path, self._tmp_path):
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass


async def start_live_screencast(
    page: Any,
    run_id: Any,
    client_dir: Optional[Path] = None,
) -> LiveScreencast:
    """Create and start a LiveScreencast controller (never raises on failure)."""
    sc = LiveScreencast(page=page, run_id=run_id, client_dir=client_dir)
    await sc.start()
    return sc
