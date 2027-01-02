"""
Purely autonomous, blank-slate AI browser navigation entry point.

This script reads a natural language prompt from `generated_task.txt` and relies
entirely on the local WebAI server for intelligent navigation without using any
pre-recorded JSON files (e.g., `recorded_steps.json`).
"""
import asyncio
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

# Ensure standard output uses UTF-8 to prevent Windows console crashes
if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

# Ensure client directory is in sys.path
CLIENT_DIR = Path(__file__).resolve().parent
if str(CLIENT_DIR) not in sys.path:
    sys.path.insert(0, str(CLIENT_DIR))


class TaskComplete(Exception):
    """Exception or signal representing autonomous task completion."""
    pass


def slugify(name: str) -> str:
    """Converts a human-readable skill name into a safe, alphanumeric filename slug."""
    s = re.sub(r"[^\w\s-]", "", (name or "").lower()).strip()
    return re.sub(r"[-\s]+", "_", s) or "skill"


def _normalize_action_signature(step: Dict[str, Any]) -> str:
    """Build a deterministic signature over ``(action, name, value, locators)`` for deduplication."""
    action = str(step.get("action") or step.get("type") or "").strip().lower()
    name = str(step.get("name") or "").strip()
    value = step.get("value")
    locators = step.get("locators")
    return json.dumps(
        {
            "action": action,
            "name": name,
            "value": value,
            "locators": locators,
        },
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )


def clean_action_history(action_history: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Deduplicate noisy autonomous action histories before skill persistence.

    - Removes redundant ``open`` / ``goto`` / ``navigate`` steps that re-open an exact
      URL already visited earlier in ``action_history``.
    - Collapses duplicate ``click`` / ``type`` actions carrying identical normalized
      ``(action, name, value, locators)`` signatures within the same navigation segment
      (or consecutively when no real navigation occurred in between).
    - Preserves distinct clicks/types, ``extract_text`` / ``extract_table``, and multi-tab steps.
    """
    cleaned: List[Dict[str, Any]] = []
    seen_urls: set[str] = set()
    seen_in_nav_epoch: set[str] = set()
    last_click_or_type_sig: Optional[str] = None

    for raw_step in action_history or []:
        if not isinstance(raw_step, dict):
            continue
        step = dict(raw_step)
        act = str(step.get("action") or step.get("type") or "").strip().lower()

        if act in ("open", "goto", "navigate"):
            raw_url = str(step.get("url") or step.get("value") or step.get("target") or "").strip()
            norm_url = raw_url.rstrip("/") if raw_url.startswith(("http://", "https://")) and raw_url.count("/") <= 3 else raw_url
            if norm_url and norm_url in seen_urls:
                # Skip redundant re-open without resetting nav epoch
                continue
            if norm_url:
                seen_urls.add(norm_url)
            seen_in_nav_epoch.clear()
            last_click_or_type_sig = None
            cleaned.append(step)
            continue

        if act in ("click", "type"):
            sig = _normalize_action_signature(step)
            if sig == last_click_or_type_sig or sig in seen_in_nav_epoch:
                continue
            seen_in_nav_epoch.add(sig)
            last_click_or_type_sig = sig
            cleaned.append(step)
            continue

        last_click_or_type_sig = None
        cleaned.append(step)

    return cleaned


def save_synthesized_skill(
    skill_name: str,
    trigger_desc: str,
    action_history: List[Dict[str, Any]],
    base_skills_dir: Optional[Union[str, Path]] = None,
) -> Dict[str, Path]:
    """
    Saves the cleaned executed action history as a synthesized skill and updates the skill registry.

    Applies ``clean_action_history`` before persisting:
      1. {base_skills_dir}/{slug}/recorded_steps.json
      2. {base_skills_dir}/{slug}.json
      3. {base_skills_dir}/skills_registry.json (updated/appended)
    """
    if base_skills_dir is None:
        base_dir = CLIENT_DIR / "skills"
    else:
        base_dir = Path(base_skills_dir)

    base_dir.mkdir(parents=True, exist_ok=True)
    slug = slugify(skill_name)
    cleaned_history = clean_action_history(action_history)

    # 1. Directory and recorded_steps.json
    slug_dir = base_dir / slug
    slug_dir.mkdir(parents=True, exist_ok=True)
    recorded_steps_file = slug_dir / "recorded_steps.json"
    recorded_steps_file.write_text(json.dumps(cleaned_history, indent=2, ensure_ascii=False), encoding="utf-8")

    # 2. Build parameterized steps and skill schema
    parameterized_steps = []
    for step in cleaned_history:
        st_copy = dict(step)
        parameterized_steps.append(st_copy)

    skill_schema: Dict[str, Any] = {
        "skill_name": skill_name,
        "description": trigger_desc,
        "trigger_phrases": [
            trigger_desc,
            skill_name,
        ],
        "parameters_schema": {},
        "parameterized_steps": parameterized_steps,
        "recorded_steps_path": f"{slug}/recorded_steps.json",
    }
    skill_file = base_dir / f"{slug}.json"
    skill_file.write_text(json.dumps(skill_schema, indent=2, ensure_ascii=False), encoding="utf-8")

    # 3. Update skills_registry.json
    registry_file = base_dir / "skills_registry.json"
    registry_entries: List[Dict[str, Any]] = []
    if registry_file.exists():
        try:
            loaded = json.loads(registry_file.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                registry_entries = loaded
        except Exception:
            registry_entries = []

    # Update existing entry or append
    new_entry = {
        "skill_name": skill_name,
        "slug": slug,
        "description": trigger_desc,
        "skill_file": f"{slug}.json",
        "recorded_steps": f"{slug}/recorded_steps.json",
    }
    updated = False
    for i, entry in enumerate(registry_entries):
        if entry.get("slug") == slug or entry.get("skill_name") == skill_name:
            registry_entries[i] = new_entry
            updated = True
            break
    if not updated:
        registry_entries.append(new_entry)

    registry_file.write_text(json.dumps(registry_entries, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "slug_dir": slug_dir,
        "recorded_steps_path": recorded_steps_file,
        "skill_json_path": skill_file,
        "registry_path": registry_file,
    }


def _resolve_task_file() -> Path:
    """Find the task prompt file, checking local and parent directories."""
    candidates = [
        CLIENT_DIR / "generated_task.txt",
        Path("generated_task.txt"),
        CLIENT_DIR.parent / "generated_task.txt",
    ]
    for p in candidates:
        if p.exists():
            return p
    return CLIENT_DIR / "generated_task.txt"


def _resolve_engine_with_cdp_guard(
    browser_name: Optional[str] = None,
    cdp_endpoint: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve the configured browser engine and reject non-Chromium CDP attach."""
    from webai_playwright.device_emulation import resolve_browser_engine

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
        from webai_playwright.browser_attach import connect_attached_browser

        browser, _context, _page = await connect_attached_browser(pw, cleaned_cdp)
        return browser, engine_spec

    from webai_playwright.skill_executor import resolve_headless_mode

    resolved_headless = resolve_headless_mode() if headless is None else bool(headless)
    launcher = getattr(pw, engine_spec["playwright_attr"])
    browser = await launcher.launch(headless=resolved_headless, **engine_spec["launch_kwargs"])
    return browser, engine_spec


async def main() -> None:
    """Run autonomously on the configured browser engine, disabling media and diagnostics for auth tasks."""
    from webai_playwright.plugins.intervention_privacy import is_private
    from webai_playwright.browser_attach import connect_attached_browser, resolve_attach_config
    from playwright.async_api import async_playwright
    from webai_playwright.ai import ai, ClientError
    from webai_playwright.config import sanitize_ws_url, websocket_url

    task_file = _resolve_task_file()
    if not task_file.exists():
        raise FileNotFoundError(f"Task file not found at: {task_file}")

    task_text = task_file.read_text(encoding="utf-8").strip()
    if not task_text:
        raise ValueError(f"Task file is empty: {task_file}")

    print(f"[run_autonomous] Loaded task from {task_file}:")
    print(f"  '{task_text}'\n")
    print(f"[run_autonomous] WebSocket target: {sanitize_ws_url(websocket_url())}")

    # Check for optional initial URL command (e.g. 'Open https://...')
    first_url = None
    open_re = re.compile(r"^\s*Open\s+(https?://\S+)\s*$", re.IGNORECASE | re.MULTILINE)
    m = open_re.search(task_text)
    if m:
        first_url = m.group(1).strip().rstrip(",; ")

    async with async_playwright() as p:
        from webai_playwright.job_recorder import (
            attach_page_telemetry,
            collect_and_persist_exports,
            create_recorded_context,
            finalize_job_recording,
            resolve_recording_config,
            save_job_output,
        )
        from webai_playwright.storage_adapter import get_storage_adapter

        rec_cfg = resolve_recording_config()
        private_task = is_private(task_text)
        if private_task:
            rec_cfg["recording_mode"] = "off"
        storage = get_storage_adapter(local_base_dir=CLIENT_DIR)
        run_start_ts = time.time()

        cdp_endpoint = resolve_attach_config()
        attached = cdp_endpoint is not None
        _resolve_engine_with_cdp_guard(cdp_endpoint=cdp_endpoint)
        if attached:
            # Live CDP attach (Playwright MCP extension-mode parity): reuse the user's
            # real browser. Recording stays off and teardown never closes the attach.
            print(f"[run_autonomous] Attaching to live browser over CDP: {cdp_endpoint}")
            rec_cfg["recording_mode"] = "off"
            browser, context, page = await connect_attached_browser(p, cdp_endpoint)
        else:
            browser, _engine_spec = await launch_configured_browser(p)
            context = await create_recorded_context(
                browser,
                recording_mode=rec_cfg["recording_mode"],
                client_dir=CLIENT_DIR,
            )
            page = await context.new_page()
        if not private_task:
            attach_page_telemetry(page, run_start_ts=run_start_ts)
        run_success = False
        result: Any = None

        try:
            if first_url:
                print(f"[run_autonomous] Preloading initial URL: {first_url}")
                await page.goto(first_url, wait_until="domcontentloaded")
            else:
                print("[run_autonomous] Starting with blank slate (about:blank)")
                await page.goto("about:blank")

            print("[run_autonomous] Delegating navigation to local AI server...")
            # Pure autonomous execution: No recorded_steps loaded or passed
            result = await ai(task_text, page=page, options={"max_rounds": 25, "private_task": private_task})
            run_success = bool(isinstance(result, dict) and result.get("success", False))

            print("\n=== AI RESULT ===")
            print(result)
            print("=================\n")

            server_tb = result.get("traceback") if isinstance(result, dict) else None
            if server_tb:
                print(f"[run_autonomous] Remote server traceback:\n{server_tb}", flush=True)

            export_meta = collect_and_persist_exports(
                client_dir=CLIENT_DIR,
                run_id=rec_cfg["run_id"],
                run_start_ts=run_start_ts,
                storage_adapter=storage,
            )
            save_job_output(
                client_dir=CLIENT_DIR,
                run_id=rec_cfg["run_id"],
                result=result,
                extracted_data=getattr(page, "__extracted_data__", None),
                storage_adapter=storage,
                error_traceback=server_tb,
                export_file=export_meta,
                page=page,
                success=run_success,
            )

            # Skill Synthesis Prompt (non-interactive when WEBAI_SAVE_SKILL_NAME, WEBAI_NON_INTERACTIVE, or non-TTY stdin)
            non_interactive = (
                os.getenv("WEBAI_NON_INTERACTIVE", "").strip().lower() in ("1", "true", "yes")
                or not sys.stdin
                or not sys.stdin.isatty()
            )
            if run_success and result and result.get("action_history"):
                auto_skill_name = os.getenv("WEBAI_SAVE_SKILL_NAME", "").strip()
                if auto_skill_name:
                    save_synthesized_skill(
                        skill_name=auto_skill_name,
                        trigger_desc=task_text.splitlines()[0] if task_text else auto_skill_name,
                        action_history=result["action_history"],
                    )
                    print(f"\n[run_autonomous] Auto-saved synthesized skill '{auto_skill_name}'!\n")
                elif non_interactive:
                    print("[run_autonomous] Non-interactive mode: skipping skill save prompt.")
                else:
                    try:
                        save_prompt = "✨ Task completed successfully! Would you like to save this workflow as a reusable skill? (y/n): "
                        save_choice = input(save_prompt).strip().lower()
                    except (EOFError, KeyboardInterrupt):
                        save_choice = "n"

                    if save_choice in ("y", "yes"):
                        try:
                            s_name = input("Skill Name: ").strip()
                            t_desc = input("Trigger Description: ").strip()
                        except (EOFError, KeyboardInterrupt):
                            s_name = ""
                            t_desc = ""

                        if s_name:
                            save_synthesized_skill(
                                skill_name=s_name,
                                trigger_desc=t_desc or s_name,
                                action_history=result["action_history"],
                            )
                            print(f"\n[run_autonomous] ✅ Successfully saved synthesized skill '{s_name}'!\n")

        except ClientError as ce:
            run_success = False
            tb = traceback.format_exc()
            print(f"\n[ClientError] WebAI client error occurred: {ce}\n{tb}", flush=True)
            export_meta = collect_and_persist_exports(CLIENT_DIR, rec_cfg["run_id"], run_start_ts, storage_adapter=storage)
            save_job_output(
                client_dir=CLIENT_DIR,
                run_id=rec_cfg["run_id"],
                result={"success": False, "error": str(ce)},
                extracted_data=getattr(page, "__extracted_data__", None),
                storage_adapter=storage,
                error_traceback=tb,
                export_file=export_meta,
                page=page,
                success=False,
            )
        except TaskComplete as tc:
            run_success = True
            print(f"\n[TaskComplete] Task completed successfully: {tc}")
        except Exception as e:
            run_success = False
            tb = traceback.format_exc()
            print(f"\n[Error] Unexpected error during autonomous execution: {e}\n{tb}", flush=True)
            export_meta = collect_and_persist_exports(CLIENT_DIR, rec_cfg["run_id"], run_start_ts, storage_adapter=storage)
            save_job_output(
                client_dir=CLIENT_DIR,
                run_id=rec_cfg["run_id"],
                result={"success": False, "error": str(e)},
                extracted_data=getattr(page, "__extracted_data__", None),
                storage_adapter=storage,
                error_traceback=tb,
                export_file=export_meta,
                page=page,
                success=False,
            )
        finally:
            print("[run_autonomous] Finalizing job recording and cleaning up browser resources...")
            await finalize_job_recording(
                save_storage_state=False if private_task else None,
                context=context,
                page=page,
                recording_mode=rec_cfg["recording_mode"],
                run_id=rec_cfg["run_id"],
                execution_id=rec_cfg["execution_id"],
                success=run_success,
                storage_adapter=storage,
                client_dir=CLIENT_DIR,
                retention_days=rec_cfg["retention_days"],
                attached_browser=attached,
            )
            if not attached:
                await browser.close()
            else:
                print("[run_autonomous] Live CDP-attached browser left running.")

        if not run_success:
            print("[run_autonomous] Exiting with code 1 because task did not succeed.")
            sys.exit(1)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("[run_autonomous] Cancelled by user.")
        sys.exit(130)
