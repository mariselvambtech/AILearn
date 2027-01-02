"""
Execute an automation via the Guided Local AI Server.

This script represents the Playwright "Client" in the WebAI 3-tier architecture. 
It connects via WebSocket to the "Brain" (`local_webai_server_guided.py`), 
sends it full DOM accessibility trees, and blindly executes the commands 
(clicks, typing, navigation) that the Brain dictates in response to the 
user's natural language goal.
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from playwright.async_api import async_playwright

# ensure local project root used
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from webai_playwright import ai
from webai_playwright.job_recorder import (
    attach_page_telemetry,
    collect_and_persist_exports,
    create_recorded_context,
    finalize_job_recording,
    resolve_recording_config,
    save_job_output,
)
from webai_playwright.skill_executor import resolve_headless_mode
from webai_playwright.plugins.intervention_privacy import is_private
from webai_playwright.browser_attach import connect_attached_browser, resolve_attach_config
from webai_playwright.device_emulation import resolve_browser_engine
from webai_playwright.storage_adapter import get_storage_adapter


def _resolve_engine_with_cdp_guard(
    browser_name: Optional[str] = None,
    cdp_endpoint: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve the configured browser engine and reject non-Chromium CDP attach."""
    raw_browser = browser_name if browser_name is not None else os.getenv("WEBAI_BROWSER", "chromium")
    engine_spec = resolve_browser_engine(raw_browser)
    cleaned_cdp = cdp_endpoint.strip() if isinstance(cdp_endpoint, str) else ""
    if cleaned_cdp and engine_spec["playwright_attr"] != "chromium":
        raise RuntimeError(
            "Live CDP attach (WEBAI_CDP_ENDPOINT) is only supported for Chromium/Edge engines."
        )
    return engine_spec


async def launch_configured_browser(
    pw: Any,
    browser_name: Optional[str] = None,
    *,
    headless: Optional[bool] = None,
    cdp_endpoint: Optional[str] = None,
) -> Tuple[Any, Dict[str, Any]]:
    """
    Resolve the configured browser engine and launch (or attach over CDP).

    Uses ``browser_name`` when provided, otherwise ``WEBAI_BROWSER`` (default
    ``"chromium"``). Enforces the Chromium/Edge CDP attach guard before
    attempting ``connect_over_cdp``, and delegates headless resolution to
    ``resolve_headless_mode()`` when ``headless`` is ``None``.
    """
    engine_spec = _resolve_engine_with_cdp_guard(
        browser_name=browser_name,
        cdp_endpoint=cdp_endpoint,
    )
    cleaned_cdp = cdp_endpoint.strip() if isinstance(cdp_endpoint, str) else ""
    if cleaned_cdp:
        browser, _context, _page = await connect_attached_browser(pw, cleaned_cdp)
        return browser, engine_spec

    resolved_headless = resolve_headless_mode() if headless is None else bool(headless)
    launcher = getattr(pw, engine_spec["playwright_attr"])
    browser = await launcher.launch(headless=resolved_headless, **engine_spec["launch_kwargs"])
    return browser, engine_spec


def _load_recorded_steps() -> list:
    p = Path("recorded_steps.json")
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))


async def main() -> None:
    """Execute the guided task on the configured browser engine (or attached Chromium CDP)."""
    task_text = Path("generated_task.txt").read_text(encoding="utf-8").strip()
    recorded_steps = _load_recorded_steps()
    # Decision 45: private/auth-marked tasks skip telemetry attachment entirely so raw
    # request details are never retained (mirrors run_autonomous.py's privacy wall).
    private_task = is_private(task_text)

    # Preload first URL from the task, if present
    first_url = None
    for line in task_text.splitlines():
        line = line.strip()
        if line.lower().startswith("open "):
            first_url = line[5:].strip()
            break

    rec_cfg = resolve_recording_config()
    storage = get_storage_adapter(local_base_dir=PROJECT_ROOT)
    run_start_ts = time.time()

    async with async_playwright() as p:
        cdp_endpoint = resolve_attach_config()
        attached = cdp_endpoint is not None
        _resolve_engine_with_cdp_guard(cdp_endpoint=cdp_endpoint)
        if attached:
            # Live CDP attach (Playwright MCP extension-mode parity): reuse the user's
            # real browser. Recording stays off and teardown never closes the attach.
            print(f"[run_from_task] Attaching to live browser over CDP: {cdp_endpoint}")
            rec_cfg["recording_mode"] = "off"
            browser, context, page = await connect_attached_browser(p, cdp_endpoint)
        else:
            browser, _engine_spec = await launch_configured_browser(p)
            context = await create_recorded_context(
                browser,
                recording_mode=rec_cfg["recording_mode"],
                client_dir=PROJECT_ROOT,
            )
            page = await context.new_page()
        if not private_task:
            attach_page_telemetry(page, run_start_ts=run_start_ts)
        run_success = False
        result = None

        try:
            if first_url:
                print(f"[run_from_task_txt] Preloading: {first_url}")
                await page.goto(first_url)

            options = {"recorded_steps": recorded_steps, "mode": "guided"}
            result = await ai(task_text, page=page, options=options)
            run_success = bool(result and result.get("success", True)) if isinstance(result, dict) else True
            print(result)
            export_meta = collect_and_persist_exports(
                client_dir=PROJECT_ROOT,
                run_id=rec_cfg["run_id"],
                run_start_ts=run_start_ts,
                storage_adapter=storage,
            )
            save_job_output(
                client_dir=PROJECT_ROOT,
                run_id=rec_cfg["run_id"],
                result=result,
                extracted_data=getattr(page, "__extracted_data__", None),
                storage_adapter=storage,
                export_file=export_meta,
                page=page,
                success=run_success,
            )
        except Exception as exc:
            export_meta = collect_and_persist_exports(PROJECT_ROOT, rec_cfg["run_id"], run_start_ts, storage_adapter=storage)
            save_job_output(
                client_dir=PROJECT_ROOT,
                run_id=rec_cfg["run_id"],
                result={"success": False, "error": str(exc)},
                extracted_data=getattr(page, "__extracted_data__", None),
                storage_adapter=storage,
                export_file=export_meta,
                page=page,
                success=False,
            )
            raise
        finally:
            await finalize_job_recording(
                context=context,
                page=page,
                recording_mode=rec_cfg["recording_mode"],
                run_id=rec_cfg["run_id"],
                execution_id=rec_cfg["execution_id"],
                success=run_success,
                storage_adapter=storage,
                client_dir=PROJECT_ROOT,
                retention_days=rec_cfg["retention_days"],
                attached_browser=attached,
            )
            if not attached:
                await browser.close()
            else:
                print("[run_from_task] Live CDP-attached browser left running.")


if __name__ == "__main__":
    asyncio.run(main())
