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
import time
from pathlib import Path
import sys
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
from webai_playwright.storage_adapter import get_storage_adapter


def _load_recorded_steps() -> list:
    p = Path("recorded_steps.json")
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))


async def main():
    task_text = Path("generated_task.txt").read_text(encoding="utf-8").strip()
    recorded_steps = _load_recorded_steps()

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
        browser = await p.chromium.launch(headless=resolve_headless_mode())
        context = await create_recorded_context(
            browser,
            recording_mode=rec_cfg["recording_mode"],
            client_dir=PROJECT_ROOT,
        )
        page = await context.new_page()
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
            )
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
