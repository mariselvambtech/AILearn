def _auto_export_summary(task_text: str, summary_text: str, log_prefix: str = "") -> list:
    """
    Automatically export extracted informational summary text to Word (.docx), Excel (.xlsx),
    and Text (.txt) files. Dynamically extracts target directories (e.g. D:\\output) from task_text
    and strips browser-automation disclaimers.
    """
    import re
    from pathlib import Path
    if not summary_text:
        return []
    cleaned_lines = [
        line for line in summary_text.splitlines()
        if not line.strip().lower().startswith("note: i cannot directly")
        and not line.strip().lower().startswith("note: i am a browser automation agent")
        and not line.strip().lower().startswith("note: the visible element list")
        and not line.strip().lower().startswith("note: the course list has been extracted")
        and "outside the scope of browser automation" not in line.lower()
        and "requires local file-system access" not in line.lower()
    ]
    t_low = (task_text or "").lower()
    want_word = any(k in t_low for k in ("word", ".docx", "doc"))
    want_excel = any(k in t_low for k in ("excel", ".xlsx", "spreadsheet", "sheet", "csv"))
    want_text = any(k in t_low for k in ("text", ".txt", "file", "extract", "store", "save"))
    if not (want_word or want_excel or want_text):
        return []

    # Check for explicitly requested directory (e.g. D:\\output or C:\path)
    out_dir = None
    path_match = re.search(r"(?<![A-Za-z0-9])([A-Za-z]:[\\/][^ \t\r\n,\"'<>]*)", task_text or "")
    if path_match:
        cand_str = path_match.group(1).rstrip("\\/.")
        try:
            cand = Path(cand_str)
            cand.mkdir(parents=True, exist_ok=True)
            out_dir = cand
        except Exception as dir_err:
            print(f"{log_prefix} ⚠️ Could not create requested directory '{cand_str}': {dir_err}")

    if not out_dir:
        out_dir = Path(__file__).resolve().parents[2] / "webai_playwright_python"
    if not out_dir.exists():
        out_dir = Path.cwd()

    saved = []
    if want_word:
        try:
            from docx import Document
            doc = Document()
            doc.add_heading("Extracted Course / Data Report", level=1)
            for line in cleaned_lines:
                s = line.strip()
                if not s:
                    continue
                if s.endswith(":") and not s[0].isdigit():
                    doc.add_heading(s.rstrip(":"), level=2)
                else:
                    doc.add_paragraph(s)
            docx_path = out_dir / "extracted_data.docx"
            doc.save(str(docx_path))
            saved.append(str(docx_path))
        except Exception as exc:
            print(f"{log_prefix} ⚠️ Word export error: {exc}")

    if want_excel:
        try:
            import pandas as pd
            rows = []
            cat = "General"
            for line in cleaned_lines:
                s = line.strip()
                if not s:
                    continue
                if s.endswith(":") and not s[0].isdigit():
                    cat = s.rstrip(":")
                elif re.match(r"^(\d+[\.\)]|\-|\?)\s+", s):
                    item = re.sub(r"^(\d+[\.\)]|\-|\?)\s+", "", s).strip()
                    rows.append({"Category": cat, "Programme": item})
            if not rows:
                rows = [{"Category": "Extracted Data", "Programme": l.strip()} for l in cleaned_lines if l.strip()]
            xlsx_path = out_dir / "extracted_data.xlsx"
            pd.DataFrame(rows).to_excel(str(xlsx_path), index=False)
            saved.append(str(xlsx_path))
        except Exception as exc:
            print(f"{log_prefix} ⚠️ Excel export error: {exc}")

    if want_text:
        try:
            txt_path = out_dir / "extracted_data.txt"
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write("\n".join(cleaned_lines) + "\n")
            saved.append(str(txt_path))
        except Exception as exc:
            print(f"{log_prefix} ⚠️ Text export error: {exc}")

    for f in saved:
        try:
            print(f"{log_prefix} 💾 Saved extracted data to: {f}")
        except UnicodeEncodeError:
            print(f"{log_prefix} [Saved] Saved extracted data to: {f}")
    return saved

import asyncio
import base64
import copy
import hashlib
import http
import json
import logging
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Tuple
from datetime import datetime
import time

# Ensure sibling webai_playwright_python directory is in sys.path for cross-venv portability
_pw_root = str(Path(__file__).resolve().parent.parent.parent / "webai_playwright_python")
if _pw_root not in sys.path:
    sys.path.insert(0, _pw_root)

import websockets

try:
    from .snapshot_search import find_in_snapshot, resolve_aria_snapshot_mode
    from .task_progress import TaskProgressLedger
    from .experience_validator import ADVICE, RecoveryCandidate, eligible_lesson
    from .form_batch_helper import execute_fill_form_batch, validate_page_post_navigate
    from .hitl_pause_phrases import matches_pause_phrase, parse_pause_phrases
    from .tab_context_tracker import detect_tab_change, should_block_repeat_goto
    from .experience_store import (
        SessionVars,
        extract_lesson_from_rescue,
        load_domain_lessons,
        normalize_domain,
        record_domain_lesson,
    )
    from .prompt_guardrails import (
        NETWORK_CONTROL_DISABLED_OBSERVATION,
        is_destructive_action,
        is_network_control_action,
        network_actions_enabled,
        wrap_untrusted_page_data,
    )
except ImportError:  # pragma: no cover - direct script execution fallback
    from snapshot_search import find_in_snapshot, resolve_aria_snapshot_mode  # type: ignore[no-redef]
    from task_progress import TaskProgressLedger
    from experience_validator import ADVICE, RecoveryCandidate, eligible_lesson
    from form_batch_helper import execute_fill_form_batch, validate_page_post_navigate  # type: ignore[no-redef]
    from hitl_pause_phrases import matches_pause_phrase, parse_pause_phrases  # type: ignore[no-redef]
    from tab_context_tracker import detect_tab_change, should_block_repeat_goto  # type: ignore[no-redef]
    from experience_store import (  # type: ignore[no-redef]
        SessionVars,
        extract_lesson_from_rescue,
        load_domain_lessons,
        normalize_domain,
        record_domain_lesson,
    )
    from prompt_guardrails import (  # type: ignore[no-redef]
        NETWORK_CONTROL_DISABLED_OBSERVATION,
        is_destructive_action,
        is_network_control_action,
        network_actions_enabled,
        wrap_untrusted_page_data,
    )

try:
    from dotenv import load_dotenv
    # Load .env from local directory or root workspace
    local_env = Path(__file__).resolve().parent.parent / ".env"
    root_env = Path(__file__).resolve().parent.parent.parent / ".env"
    if local_env.exists():
        load_dotenv(local_env, override=False)
    if root_env.exists():
        load_dotenv(root_env, override=False)
    load_dotenv(override=False)
except ImportError:
    pass



# ============================================================================
# PHASE 8.2: SAVE EXTRACTED DATA - Helpers
# ============================================================================

def _resolve_extraction_filepath(filepath: str) -> str:
    """Resolve bare relative export filenames inside webai_playwright_python/."""
    if filepath and not os.path.isabs(filepath) and not os.path.dirname(filepath):
        pw_dir = Path(__file__).resolve().parents[2] / "webai_playwright_python"
        if pw_dir.exists():
            return str(pw_dir / filepath)
    return filepath


_MAX_PROPAGATED_FILE_BYTES = 10 * 1024 * 1024


def _record_extracted_file(session_extracted_files: List[str], filepath: str) -> None:
    """Record a resolved, existing extracted file path once per session."""
    if not filepath:
        return
    resolved = _resolve_extraction_filepath(filepath)
    if os.path.exists(resolved):
        abs_path = str(Path(resolved).resolve())
        if abs_path not in session_extracted_files:
            session_extracted_files.append(abs_path)


def _attach_extracted_artifacts(
    result_payload: Dict[str, Any],
    session_extracted_files: List[str],
    session_extracted_data: Dict[str, Any],
) -> None:
    """Encode session extracted files (<= 10 MB) and attach extracted_data onto task-complete."""
    extracted_files: List[Dict[str, str]] = []
    for p in session_extracted_files:
        path_obj = Path(p)
        try:
            if not path_obj.is_file():
                continue
            size = path_obj.stat().st_size
            if size > _MAX_PROPAGATED_FILE_BYTES:
                print(f"⚠️ Skipping oversized extracted file (>10 MB): {p} ({size} bytes)")
                continue
            extracted_files.append({
                "filename": os.path.basename(p),
                "content_b64": base64.b64encode(path_obj.read_bytes()).decode("ascii"),
            })
        except OSError as exc:
            print(f"⚠️ Failed reading extracted file {p}: {exc}")
    result_payload["extracted_files"] = extracted_files
    result_payload["extracted_data"] = dict(session_extracted_data)


def _ensure_parent_dir(filepath: str) -> None:
    """Ensure parent directory of filepath exists."""
    if not filepath:
        return
    parent = os.path.dirname(filepath)
    if parent:
        os.makedirs(parent, exist_ok=True)


def _save_txt_extraction(filepath: str, mode: str, data: Dict[str, Any]) -> None:
    """
    Save the extracted data to a simple text file.
    
    This fulfills the extraction saving requirement where scraped data 
    (e.g., prices, text) is written persistently for the user.
    """
    import os
    from datetime import datetime

    filepath = _resolve_extraction_filepath(filepath)
    _ensure_parent_dir(filepath)
    write_mode = 'w' if mode == 'new' and os.path.exists(filepath) else 'a'
    
    with open(filepath, write_mode, encoding='utf-8') as f:
        if write_mode == 'w' or not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            f.write(f"=== Extracted Data Log ===\n")
            f.write(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        
        f.write(f"{'─' * 60}\n")
        f.write(f"Variable: {data.get('name', '')}\n")
        f.write(f"Value: {data.get('value', '(empty)')}\n")
        f.write(f"Type: {data.get('extract_type', 'text')}\n")
        
        if data.get('attribute_name'):
            f.write(f"Attribute: {data['attribute_name']}\n")
        
        f.write(f"URL: {data.get('url', '')}\n")
        f.write(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")


def _save_excel_extraction(filepath: str, mode: str, data: Dict[str, Any]) -> None:
    """
    Save the extracted data to an Excel file using openpyxl.
    
    Creates a new workbook or appends to an existing one, formatting the 
    data into a structured table (Variable, Value, Type, Attribute, URL, Timestamp).
    """
    try:
        import openpyxl
        from openpyxl.styles import Font
    except ImportError:
        print("⚠️ openpyxl not installed. Run: pip install openpyxl")
        return
    
    import os
    from datetime import datetime

    filepath = _resolve_extraction_filepath(filepath)
    _ensure_parent_dir(filepath)
    if mode == 'new' or not os.path.exists(filepath):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Extracted Data"
        
        headers = ['Variable', 'Value', 'Type', 'Attribute', 'URL', 'Timestamp']
        ws.append(headers)
        
        for cell in ws[1]:
            cell.font = Font(bold=True)
    else:
        wb = openpyxl.load_workbook(filepath)
        ws = wb.active
    
    ws.append([
        data.get('name', ''),
        data.get('value', ''),
        data.get('extract_type', 'text'),
        data.get('attribute_name', ''),
        data.get('url', ''),
        datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    ])
    
    for column in ws.columns:
        max_length = 0
        column = [cell for cell in column]
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(cell.value)
            except:
                pass
        adjusted_width = min(max_length + 2, 50)
        ws.column_dimensions[column[0].column_letter].width = adjusted_width
    
    wb.save(filepath)


def _save_csv_extraction(filepath: str, mode: str, data: Dict[str, Any]) -> None:
    """
    Save extracted data to a CSV file.
    """
    import os
    import csv
    from datetime import datetime

    filepath = _resolve_extraction_filepath(filepath)
    _ensure_parent_dir(filepath)
    file_exists = os.path.exists(filepath) and os.path.getsize(filepath) > 0
    write_mode = 'w' if mode == 'new' else 'a'
    
    with open(filepath, write_mode, newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        if not file_exists or mode == 'new':
            writer.writerow(['Variable', 'Value', 'Type', 'Attribute', 'URL', 'Timestamp'])
        writer.writerow([
            data.get('name', ''),
            data.get('value', ''),
            data.get('extract_type', 'text'),
            data.get('attribute_name', ''),
            data.get('url', ''),
            datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        ])


def _save_word_extraction(filepath: str, mode: str, data: Dict[str, Any]) -> None:
    """
    Save the extracted data to a Microsoft Word document using python-docx.
    
    Creates a new document or appends to an existing one, organizing the 
    data sequentially with headings and paragraphs.
    """
    try:
        from docx import Document
    except ImportError:
        print("⚠️ python-docx not installed. Run: pip install python-docx")
        return
    
    import os
    from datetime import datetime

    filepath = _resolve_extraction_filepath(filepath)
    _ensure_parent_dir(filepath)
    if mode == 'new' or not os.path.exists(filepath):
        doc = Document()
        doc.add_heading('Extracted Data', 0)
    else:
        doc = Document(filepath)
    
    doc.add_paragraph('━' * 60)
    doc.add_heading(f"Variable: {data.get('name', '')}", level=2)
    doc.add_paragraph(f"Value: {data.get('value', '(empty)')}")
    doc.add_paragraph(f"Type: {data.get('extract_type', 'text')}")
    
    if data.get('attribute_name'):
        doc.add_paragraph(f"Attribute: {data['attribute_name']}")
    
    doc.add_paragraph(f"URL: {data.get('url', '')}")
    doc.add_paragraph(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    doc.save(filepath)




def _task_hash(task_text: str) -> str:
    """
    Generate a short SHA-256 hash for a given natural language task.
    
    This hash is used as a cache key so that previously resolved task plans 
    can be reused without calling the LLM again.
    """
    task_text = (task_text or "").strip().encode("utf-8", errors="replace")
    return hashlib.sha256(task_text).hexdigest()[:12]


def _tid(task_id: str) -> str:
    """
    Shorten a task ID for logging purposes (first 8 characters).
    """
    return (task_id or "unknown")[:8]


def _fmt_target(target: dict) -> str:
    """
    Format a target dictionary (locator strategy) into a readable string.
    
    Converts a JSON-based locator object (e.g., `{"by": "label", "label": "Email"}`)
    into a human-readable format for logs and the LLM context.
    """
    if not isinstance(target, dict):
        return str(target)
    by = (target.get("by") or "").strip().lower()
    if by == "label":
        return f"label='{target.get('label','')}'"
    if by == "role":
        return f"role='{target.get('role','')}' name='{target.get('name','')}'"
    if by == "placeholder":
        return f"placeholder='{target.get('placeholder','')}'"
    if by == "text":
        return f"text='{target.get('text','')}'"
    return str(target)


class TaskDone(Exception):
    """
    Exception raised internally when the LLM outputs `action=done`.
    
    This signals the control loop that the current natural language task 
    has been fully completed and verified by the LLM.
    """
    pass


def _build_spatial_prompt(task_text: str, url: str, title: str, elements: List[Dict[str, Any]]) -> str:
    """
    Builds a spatial graph context prompt embedding element bounding boxes, centers, and interactive roles.
    """
    lines = [
        "=== SPATIAL DOM GRAPH CONTEXT ===",
        f"URL: {url}",
        f"Title: {title}",
        "Interactive Elements (with Bounding Boxes [x, y, w, h] / Center [x, y]):"
    ]

    for idx, el in enumerate(elements, 1):
        tag = el.get("tagName", "ELEMENT")
        role = el.get("role") or tag.lower()
        text = (el.get("text") or el.get("name") or el.get("value") or "").strip()
        bbox = el.get("bbox") or []
        center = el.get("center") or []
        
        if not center and len(bbox) == 4:
            center = [(bbox[0] + bbox[2]) // 2, (bbox[1] + bbox[3]) // 2]

        el_str = f"  [{idx}] <{tag}> role='{role}' text='{text}'"
        if bbox:
            el_str += f" bbox={bbox}"
        if center:
            el_str += f" center={center}"
        lines.append(el_str)

    lines.append("\nTASK GOAL:")
    lines.append(task_text)
    lines.append("\nINSTRUCTIONS:")
    lines.append("Analyze the spatial elements above and return a JSON action array.")
    lines.append("To click an element by coordinates, return: [{\"action\": \"clickLocation\", \"x\": <x>, \"y\": <y>}]")

    return "\n".join(lines)


def _extract_coords(llm_out: str) -> Optional[Dict[str, int]]:
    """
    Extracts {x, y} coordinate dict from raw JSON or markdown text returned by LLM.
    """
    if not llm_out or not isinstance(llm_out, str):
        return None

    content = llm_out.strip()
    if "```" in content:
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
        if match:
            content = match.group(1)
        else:
            content = re.sub(r"```(?:json)?|```", "", content).strip()

    # Try parsing direct JSON or array JSON
    try:
        parsed = json.loads(content)
        if isinstance(parsed, list) and len(parsed) > 0:
            parsed = parsed[0]
        if isinstance(parsed, dict):
            if "x" in parsed and "y" in parsed:
                return {"x": int(parsed["x"]), "y": int(parsed["y"])}
    except Exception:
        pass

    # Fallback regex search for {"x": 123, "y": 456} or {x: 123, y: 456}
    match = re.search(r'\{\s*"?x"?\s*:\s*(\d+)\s*,\s*"?y"?\s*:\s*(\d+)\s*\}', content)
    if match:
        return {"x": int(match.group(1)), "y": int(match.group(2))}

    return None


def _make_action_sig(act: Dict[str, Any]) -> str:
    """Generate a stable signature for an action to detect repetitive loops."""
    if not isinstance(act, dict):
        return ""
    kind = (act.get("action") or "").strip().lower()
    target = act.get("target") or {}
    if not isinstance(target, dict):
        target = {"raw": str(target)}
    key_fields = {
        "by": target.get("by"),
        "text": target.get("text") or act.get("text"),
        "label": target.get("label"),
        "role": target.get("role"),
        "name": target.get("name"),
        "nth": target.get("nth"),
        "ref": act.get("ref") if not target else None,
        "placeholder": target.get("placeholder"),
        "x": act.get("x"),
        "y": act.get("y"),
        "url": act.get("url"),
    }
    clean = {k: v for k, v in key_fields.items() if v is not None and v != ""}
    return f"{kind}:{json.dumps(clean, sort_keys=True)}"


def _normalize_url_for_guard(raw_url: str) -> str:
    """Normalize a URL for duplicate-action guard checks (case-insensitive, trailing '/' stripped)."""
    if not isinstance(raw_url, str):
        return ""
    return raw_url.strip().lower().rstrip("/")


def _format_completed_interventions(interventions: List[Dict[str, Any]]) -> str:
    """Format resolved HITL interventions into a checkpoint block for Freeform LLM prompts."""
    if not interventions:
        return ""
    lines: List[str] = [
        "COMPLETED INTERVENTIONS: (already resolved by human — do NOT repeat these or call request_help again on the same page without trying direct actions first)"
    ]
    for idx, item in enumerate(interventions, 1):
        if not isinstance(item, dict):
            continue
        i_url = str(item.get("url") or "").strip() or "(unknown url)"
        reason = str(item.get("reason") or "").strip() or "human_intervention"
        guidance = str(item.get("guidance") or "").strip()
        resolved_actions = item.get("resolved_actions")
        parts = [f"{idx}. url={i_url}", f"reason={reason}"]
        if guidance and guidance.lower() != "none":
            parts.append(f"guidance={guidance}")
        if isinstance(resolved_actions, list) and resolved_actions:
            summary_items: List[str] = []
            for act_item in resolved_actions[:5]:
                if isinstance(act_item, dict):
                    act_name = str(act_item.get("action") or act_item.get("type") or "step").strip()
                    act_label = str(act_item.get("name") or act_item.get("text") or "").strip()
                    summary_items.append(f"{act_name}({act_label})" if act_label else act_name)
                else:
                    summary_items.append(str(act_item).strip())
            if len(resolved_actions) > 5:
                summary_items.append(f"+{len(resolved_actions) - 5} more")
            parts.append(f"resolved_actions=[{', '.join(summary_items)}]")
        elif isinstance(resolved_actions, int) and resolved_actions > 0:
            parts.append(f"resolved_actions={resolved_actions}")
        lines.append("- " + " | ".join(parts))
    if len(lines) == 1:
        return ""
    return "\n".join(lines)


def _normalize_history_step(act: Dict[str, Any], url: Optional[str] = None) -> Dict[str, Any]:
    """
    Normalizes an action dictionary executed during an autonomous or HITL session
    into a replay-compatible recorded step structure for Skill Synthesis and memory storage.
    """
    kind = (act.get("action") or "").strip().lower()
    ts = act.get("timestamp") or act.get("ts") or time.time()
    target = act.get("target")

    norm: Dict[str, Any] = {
        "timestamp": ts,
        "ts": ts,
        "url": act.get("url") or url or "",
    }

    if kind in ("goto", "open", "navigate"):
        norm["action"] = "open"
        norm["url"] = act.get("url") or url or ""
        return norm
    elif "click" in kind:
        norm["action"] = "click"
    elif "type" in kind:
        norm["action"] = "type"
    elif "drag" in kind:
        norm["action"] = "drag_and_drop"
    elif "scroll" in kind:
        norm["action"] = "scroll_page"
    elif "hover" in kind:
        norm["action"] = "hover"
    else:
        norm["action"] = kind

    name = act.get("name")
    locs = act.get("locators")

    if isinstance(target, dict):
        by = target.get("by")
        if not name:
            name = target.get("name") or target.get("text") or target.get("label") or target.get("placeholder") or target.get("value") or ""
        if not locs and by:
            if by == "text":
                locs = [{"type": "text", "value": target.get("text", "")}]
            elif by == "label":
                locs = [{"type": "label", "value": target.get("label", "")}]
            elif by == "role":
                locs = [{"type": "role", "value": target.get("role", ""), "name": target.get("name", "")}]
            elif by == "placeholder":
                locs = [{"type": "placeholder", "value": target.get("placeholder", "")}]
            else:
                val = target.get("text") or target.get("label") or target.get("name") or target.get("value") or target.get("placeholder") or ""
                locs = [{"type": by, "value": val}]
    elif isinstance(target, str):
        if not name:
            name = target
        if not locs:
            if kind == "scroll_page":
                norm["target"] = target
            else:
                locs = [{"type": "css", "value": target}]

    norm["name"] = name
    norm["locators"] = locs

    value = act.get("value") or act.get("text")
    if value is not None:
        norm["value"] = value

    if act.get("key"):
        norm["key"] = act.get("key")

    if "x" in act and "y" in act:
        norm["x"] = act["x"]
        norm["y"] = act["y"]

    if "source_locators" in act:
        norm["source_locators"] = act["source_locators"]
    if "target_locators" in act:
        norm["target_locators"] = act["target_locators"]
    if "source_coords" in act:
        norm["source_coords"] = act["source_coords"]
    if "target_coords" in act:
        norm["target_coords"] = act["target_coords"]
    if "delta_x" in act:
        norm["delta_x"] = act["delta_x"]
    if "delta_y" in act:
        norm["delta_y"] = act["delta_y"]
    if "target" in act and not norm.get("target"):
        norm["target"] = act["target"]

    if act.get("voice_context"):
        norm["voice_context"] = act["voice_context"]
    if act.get("full_voice_context"):
        norm["full_voice_context"] = act["full_voice_context"]
    if act.get("timestamp_ms"):
        norm["timestamp_ms"] = act["timestamp_ms"]

    return norm


BASE_PROMPT = (
    "You are a careful browser automation planner.\n"
    "You MUST follow the allowed action schema exactly.\n"
    "Use the provided page context only (visible interactive elements list).\n"
    "Target preference order (MUST FOLLOW):\n"
    "  1) by='label' (most stable)\n"
    "  2) by='role' with role+name\n"
    "  3) by='placeholder'\n"
    "  4) by='text'\n"
    "If an element isn't visible, use scroll_page down and try again.\n"
    "Do NOT guess selectors. Do NOT invent elements.\n"
    "Do NOT output done until you have taken actions and verified success, UNLESS the user request is an informational query ('check', 'find out', 'what is') and the requested answer is already visible in the page context.\n"
    "Never use wait_text for URL verification. Use verify_url for URL checks.\n"
    "STRICT RULE: NEVER click 'Sign in', 'Login', or attempt account authorization unless the user prompt explicitly contains the word 'login'. If product choices or variants exist, use the 'request_help' action to ask the user which one they prefer.\n"
    "STRICT ARIA RULE: In clickByRole, 'role' MUST be a standard role like 'button' or 'link'. NEVER output 'role': 'element'.\n"
    "READ-FIRST RULE: For informational queries ('check', 'find out', 'what is', 'read'), inspect visible text and page elements first. If the requested information is already visible, output {\"action\": \"done\", \"summary\": \"<found info>\"} immediately without clicking.\n"
    "DROPDOWN MENU RULE: Recognize dropdown menu toggles (e.g. navigation menu bars, header expanders, hamburger toggles). Target specific child links directly instead of clicking toggles repeatedly.\n"
    "ANTI-LOOP RULE: Never emit the exact same action and target if the previous step did not result in a URL or DOM change. If an action fails or causes no state transition, try an alternative action, scroll, or request_help.\n"

    "LOCAL FILE EXPORT RULE: If the user request asks to save or store extracted data into Excel, Word, or a local folder (e.g. D:\\output), do NOT decline or output disclaimers about browser filesystem access. Simply extract the complete data into the 'summary' field of the 'done' action. The server automatically exports your summary to the requested files and folder.\n"
    "UNIVERSAL WEB SEMANTICS:\n"
    "1. VERBS VS. NOUNS: Navigation links in headers/nav (e.g., 'Cart', 'Menu', 'Login') are NOUNS used for viewing pages. Call-to-action buttons (e.g., 'Add to Cart', 'Buy Now', 'Submit') are VERBS used to execute actions.\n"
    "2. CONTEXT AWARENESS: If the user's intent is to perform an action on a specific item (e.g., purchasing, submitting), prioritize elements located in the 'main' or 'form' containers over elements in 'header' or 'nav'.\n"
    "3. EXACT MATCHING: Do not click a header link just because it shares a word with your goal. If your goal is to add an item to a cart, look for the exact verb phrase 'Add to Cart' in the main content area.\n"
    'HUMAN PAUSE RULE: Whenever the user asks to pause, wait, hold on, or log in/enter OTP manually, immediately emit {"action": "request_help", "message": "..."}.\n'
    "If you cannot decide which item to pick, or if you encounter a login, CAPTCHA, or verification screen, output the request_help action with a clear, conversational message asking the human for help.\n"
)

SUBGOALS = ("navigate", "act", "verify")


def build_subgoal_prompt(subgoal: str, base_prompt: str) -> str:
    """
    Construct a prompt tailored to a specific phase (subgoal) of task execution.
    
    The AI Brain executes tasks in three distinct phases to reduce hallucination:
    1. 'navigate' -> Focuses strictly on `goto` and `scroll_page`.
    2. 'act' -> Focuses strictly on interacting with the page (`click`, `type`, etc.).
    3. 'verify' -> Focuses strictly on verifying state (`wait_text`, `verify_url`).
    """
    if subgoal == "navigate":
        return (
            base_prompt
            + "\nSUBGOAL: NAVIGATION\n"
            + "Only plan actions to reach the correct page.\n"
            + "Allowed actions: goto, scroll_page.\n"
            + "Do NOT click or type unless required for navigation.\n"
            + "Use EXACT fields: goto uses 'url'. scroll_page uses 'target'. Do NOT use 'target' for goto and do NOT use 'direction' for scroll_page.\n"
        )

    if subgoal == "act":
        return (
            base_prompt
            + "\nSUBGOAL: ACTION\n"
            + "Only plan user interactions (click, type, select).\n"
            + "Do NOT verify success here.\n"
            + "If element not visible, scroll_page.\n"
            + "For scroll_page you MUST set target to one of: up/down/top/bottom. Never output null."
        )

    if subgoal == "verify":
        return (
            base_prompt
            + "\nSUBGOAL: VERIFICATION\n"
            + "Only verify success criteria.\n"
            + "Use wait_text for visible content.\n"
            + "Use verify_url for URL checks.\n"
            + "Do NOT navigate or click.\n"
        )

    raise ValueError(f"Unknown subgoal: {subgoal}")


def jdump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def get_request_path(ws: Any) -> str:
    # websockets API differs by version
    if hasattr(ws, "path"):
        return ws.path
    req = getattr(ws, "request", None)
    if req and hasattr(req, "path"):
        return req.path
    return "/api"


def get_query_param(path: str, key: str) -> Optional[str]:
    parsed = urllib.parse.urlparse(path)
    qs = urllib.parse.parse_qs(parsed.query)
    vals = qs.get(key)
    return vals[0] if vals else None


LOCATOR_PRIORITY: Dict[str, int] = {
    "test-id": 0, "id": 1, "name": 2, "href": 3,
    "placeholder": 4, "alt": 5, "aria-label": 6, "title": 7,
    "label": 8, "css": 9, "role": 10, "text": 11, "xpath": 12
}


def _env(name: str, default: str = "") -> str:
    val = os.getenv(name)
    return default if val is None or val == "" else val


async def ollama_chat(system: str, user: str) -> str:
    """
    Calls local Ollama chat API.
    Default endpoint: http://localhost:11434/api/chat
    Returns assistant message content.
    """
    url = _env("OLLAMA_URL", "http://localhost:11434/api/chat")
    model = _env("OLLAMA_MODEL", "hermes3")

    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "options": {
            "temperature": float(_env("OLLAMA_TEMPERATURE", "0.2")),
        },
    }

    data = jdump(payload).encode("utf-8")

    def _do_request() -> str:
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        obj = json.loads(raw)
        return obj.get("message", {}).get("content", "")

    return await asyncio.to_thread(_do_request)


try:
    from .vision_llm_router import fetch_runtime_settings, vision_plan_chat
except ImportError:
    from vision_llm_router import fetch_runtime_settings, vision_plan_chat  # type: ignore


async def llm_plan_chat(
    system: str,
    user: str,
    screenshot_base64: Optional[str] = None,
    settings: Optional[Dict[str, str]] = None,
) -> str:
    """
    Route planning chat requests through VisionLLMRouter using live runtime settings.

    Supports ``kimi_k3``, ``gemini``, ``openai``, and ``ollama`` providers
    configured via ``GET /settings`` (with ``.env`` fallback when offline).
    """
    return await vision_plan_chat(
        system,
        user,
        screenshot_b64=screenshot_base64,
        settings=settings,
    )


ALLOWED_ACTIONS = """
Return ONLY a JSON array of actions. No markdown, no explanations.

CRITICAL: The 'by' field in targets MUST be one of: 'label', 'role', 'text', 'placeholder'
❌ NEVER use by='name' - it is NOT supported!

For visible text (like button labels, link text), use by='text'
For ARIA accessible names with roles, use by='role' with the 'name' parameter

Allowed actions (use targets; do NOT use CSS selectors):
1) {"action":"goto","url":"https://..."}
2) {"action":"click","target":{"by":"label","label":"Sign in","exact":false}}
3) {"action":"click","target":{"by":"role","role":"button","name":"Search","exact":false}}
4) {"action":"click","target":{"by":"text","text":"Sign in","exact":false}}
5) {"action":"type","target":{"by":"label","label":"Email","exact":false},"text":"..."}
6) {"action":"type","target":{"by":"placeholder","placeholder":"Search","exact":false},"text":"..."}
7) {"action":"type","target":{"by":"role","role":"textbox","name":"Search","exact":false},"text":"..."}
8) {"action":"select","target":{"by":"label","label":"Country","exact":false},"option_text":"India"}
9) {"action":"select_search","target":{"by":"label","label":"City","exact":false},"query":"che","option_text":"Chennai"}
10) {"action":"scroll_page","target":"down"}   // up/down/top/bottom
11) {"action":"press_key","key":"Enter"}       // any Playwright key, e.g. Enter, Tab, Control+A
12) {"action":"wait_text","text":"Welcome","timeout_ms":10000}
13) {"action":"wait_role","role":"button","name":"Submit","exact":false,"timeout_ms":10000}
14) {"action":"done","summary":"..."}
15) {"action":"verify_url","contains":"contact-us"}
16) {"action":"verify_element","target":{"by":"text","text":"Get in touch","exact":false},"timeout_ms":10000}
17) {"action":"request_help","message":"Conversational question asking the human for assistance"}
18) {"action":"extract_text","target":{"by":"text","text":"..."},"format":"txt","filepath":"D:\\path\\file.txt"}   // format: "txt" | "word" (filepath is optional)
19) {"action":"extract_table","target":{"by":"text","text":"..."},"format":"excel","filepath":"D:\\path\\file.xlsx"} // format: "excel" | "csv" (filepath is optional)
20) {"action":"findInSnapshot","query":"keyword or regex","context_lines":2}
21) {"action":"fill_form","fields":[{"ref":"e1","value":"..."},{"target":{"by":"label","label":"Email"},"value":"..."}]}
22) {"action":"set_var","key":"order_id","value":"12345"}
23) {"action":"mockNetworkRequest","pattern":"**/api/quotes","body":"{\"price\": 10}","status":200,"contentType":"application/json"}   // network mock; ONLY available when the task explicitly enables it (options allow_network_mock)
24) {"action":"setNetworkState","state":"offline"}   // simulate offline; requires allow_network_mock
25) {"action":"clearNetworkRoutes"}   // remove all registered mocks; requires allow_network_mock
26) {"action":"mockWebSocketRoute","pattern":"**/ws","mock_responses":["{\"ok\":true}"]}   // WebSocket mock/abort; requires allow_network_mock
27) {"action":"getCookies"}   // also setCookie, deleteCookie, clearCookies (reads blocked in private_task)
28) {"action":"getLocalStorage","key":"theme"}   // also setLocalStorage, listLocalStorage, removeLocalStorage, clearLocalStorage
29) {"action":"getSessionStorage","key":"step"}   // also setSessionStorage, listSessionStorage, removeSessionStorage, clearSessionStorage
30) {"action":"generateLocator","target":{"by":"role","role":"button","name":"Submit"}}   // also verifyElementVisible
31) {"action":"verifyListVisible","target":".item","min_items":2}   // also verifyTextVisible, verifyValue
32) {"action":"emulateEnvironment","device":"iPhone 13","color_scheme":"dark"}   // also resolveDevicePreset
33) {"action":"mouseDown","button":"left","click_count":1}   // also mouseUp
34) {"action":"mouseMoveXy","x":100,"y":200}   // also mouseDragXy (start_x, start_y, end_x, end_y)
35) {"action":"highlightElement","target":{"by":"text","text":"Submit"},"label":"Click here"}   // also annotatePage, clearAnnotations
36) {"action":"exportCodegen","lang":"python","steps":[...]}   // emit Playwright code (python|typescript|java|csharp)
37) {"action":"startPerfTrace"}   // also stopPerfTrace, analyzePerfInsights (blocked in private_task)
38) {"action":"getHeapUsage"}   // also takeHeapSnapshot; requires options allow_memory_debug (default OFF, blocked in private_task)
39) {"action":"recordVideoChapter","title":"Checkout step"}   // also inspectTraceZip(trace_path, filter) (inspectTraceZip blocked in private_task)
40) {"action":"summarizeHeapSnapshot","path":"heap.heapsnapshot"}   // also diffHeapSnapshots(before, after) (blocked in private_task)
41) {"action":"runLighthouseAudit","url":"https://example.com"}   // optional Lighthouse CLI audit (blocked in private_task)

""".strip()


def _compact_context(url: str, title: str, elements: List[Dict[str, Any]]) -> str:
    """Compact “UI inventory” to reduce hallucinations."""
    lines = [f"URL: {url}", f"TITLE: {title}", "VISIBLE INTERACTIVE ELEMENTS (partial):"]
    for i, el in enumerate((elements or [])[:60]):
        container = (el.get("container") or "body").upper()
        desc = {
            "container": container,
            "tag": el.get("tag", ""),
            "role": el.get("role", ""),
            "type": el.get("type", ""),
            "name": el.get("name", ""),
            "placeholder": el.get("placeholder", ""),
            "ariaLabel": el.get("ariaLabel", ""),
            "text": el.get("text", ""),
        }
        lines.append(f"{i+1}. [{container}] {jdump(desc)}")
    return "\n".join(lines)


ARIA_SNAPSHOT_DEFAULT_MAX_CHARS: int = 12000

ARIA_INTERACTIVE_ROLES: FrozenSet[str] = frozenset({
    "button",
    "link",
    "textbox",
    "searchbox",
    "combobox",
    "listbox",
    "option",
    "checkbox",
    "radio",
    "switch",
    "slider",
    "spinbutton",
    "tab",
    "menuitem",
    "menuitemcheckbox",
    "menuitemradio",
    "treeitem",
})

_ARIA_YAML_LINE_RE = re.compile(r"^(\s*-\s+)([A-Za-z][A-Za-z0-9_-]*)(.*)$")
_ARIA_QUOTED_NAME_RE = re.compile(r'^\s*"((?:[^"\\]|\\.)*)"(.*)$')
_ARIA_EXISTING_REF_RE = re.compile(r"\[ref=e\d+\]")


def _unescape_aria_name(raw_name: str) -> str:
    """Unescape backslash-escaped quotes and backslashes inside an ARIA quoted name."""
    return raw_name.replace('\\"', '"').replace("\\\\", "\\")


def _extract_aria_line_name(rest: str) -> str:
    """Extract accessible name from the remainder of an ARIA snapshot YAML line."""
    trimmed = rest.rstrip()
    if trimmed.endswith(":"):
        trimmed = trimmed[:-1].rstrip()
    if not trimmed:
        return ""
    quoted_match = _ARIA_QUOTED_NAME_RE.match(trimmed)
    if quoted_match:
        return _unescape_aria_name(quoted_match.group(1))
    # Strip trailing bracketed attributes like [checked] or [disabled]
    before_attrs = re.sub(r"\s+\[[^\]]*\]", "", trimmed).strip()
    if before_attrs.startswith(":"):
        return ""
    return before_attrs


def _apply_duplicate_ref_disambiguation(
    ref_map: Dict[str, Dict[str, Any]],
    dup_groups: Dict[Tuple[str, ...], List[str]],
) -> None:
    """Annotate duplicate targets with deterministic 0-based ``nth`` and ``occurrences``."""
    for ref_ids in dup_groups.values():
        total = len(ref_ids)
        if total > 1:
            for nth_idx, ref_id in enumerate(ref_ids):
                ref_map[ref_id]["nth"] = nth_idx
                ref_map[ref_id]["occurrences"] = total


def annotate_aria_snapshot_refs(
    aria_snapshot: Any,
) -> Tuple[Any, Dict[str, Dict[str, Any]]]:
    """
    Parse a Playwright/JS ARIA snapshot (YAML string or JSON dict/list) and inject
    deterministic sequential ``[ref=eN]`` markers onto interactive elements.

    Also builds a per-round ``ref_map`` mapping each ``eN`` to a structured
    ``by='role'`` (with ``role``, ``name``, ``exact``) or ``by='label'`` target,
    disambiguating duplicate role+name occurrences via ``nth`` and ``occurrences``.

    Args:
        aria_snapshot: Raw ARIA snapshot string, dict, or list.

    Returns:
        Tuple of ``(annotated_snapshot, ref_map)``. Returns ``(aria_snapshot, {})``
        for empty or unsupported payloads without raising.
    """
    ref_map: Dict[str, Dict[str, Any]] = {}
    dup_groups: Dict[Tuple[str, ...], List[str]] = {}
    counter = 0

    if isinstance(aria_snapshot, str):
        out_lines: List[str] = []
        for line in aria_snapshot.splitlines():
            match = _ARIA_YAML_LINE_RE.match(line)
            if not match:
                out_lines.append(line)
                continue
            role = match.group(2).strip().lower()
            rest = match.group(3)
            if role not in ARIA_INTERACTIVE_ROLES or _ARIA_EXISTING_REF_RE.search(rest):
                out_lines.append(line)
                continue

            counter += 1
            ref_id = f"e{counter}"
            name = _extract_aria_line_name(rest)
            ref_map[ref_id] = {
                "by": "role",
                "role": role,
                "name": name,
                "exact": 0 < len(name) < 100,
            }
            dup_key = ("role", role, name)
            dup_groups.setdefault(dup_key, []).append(ref_id)

            if line.rstrip().endswith(":"):
                stripped_line = line.rstrip()
                out_lines.append(f"{stripped_line[:-1]} [ref={ref_id}]:")
            else:
                out_lines.append(f"{line} [ref={ref_id}]")

        _apply_duplicate_ref_disambiguation(ref_map, dup_groups)
        return "\n".join(out_lines), ref_map

    if isinstance(aria_snapshot, (dict, list)):
        cloned = copy.deepcopy(aria_snapshot)

        def _walk_json(node: Any) -> None:
            nonlocal counter
            if isinstance(node, list):
                for item in node:
                    _walk_json(item)
                return
            if not isinstance(node, dict):
                return

            role = str(node.get("role") or "").strip().lower()
            if role in ARIA_INTERACTIVE_ROLES and not node.get("ref"):
                counter += 1
                ref_id = f"e{counter}"
                node["ref"] = ref_id
                name_val = node.get("name")
                label_val = node.get("label")
                if (
                    label_val is not None
                    and str(label_val) != ""
                    and (name_val is None or str(name_val) == "")
                ):
                    label_str = str(label_val)
                    ref_map[ref_id] = {
                        "by": "label",
                        "label": label_str,
                        "exact": 0 < len(label_str) < 100,
                    }
                    dup_key: Tuple[str, ...] = ("label", label_str)
                else:
                    name_str = "" if name_val is None else str(name_val)
                    ref_map[ref_id] = {
                        "by": "role",
                        "role": role,
                        "name": name_str,
                        "exact": 0 < len(name_str) < 100,
                    }
                    dup_key = ("role", role, name_str)
                dup_groups.setdefault(dup_key, []).append(ref_id)

            children = node.get("children")
            if isinstance(children, (list, dict)):
                _walk_json(children)
            for key, val in node.items():
                if key != "children" and isinstance(val, (list, dict)):
                    _walk_json(val)

        _walk_json(cloned)
        _apply_duplicate_ref_disambiguation(ref_map, dup_groups)
        return cloned, ref_map

    return aria_snapshot, ref_map


def resolve_action_ref(
    act: Dict[str, Any],
    ref_map: Optional[Dict[str, Dict[str, Any]]],
) -> Dict[str, Any]:
    """
    Resolve an element ``ref`` (e.g. ``"e1"``) in an action dictionary against the
    current round's ``ref_map`` before action normalization and dispatch.

    Supports top-level ``{"action": "click", "ref": "e1"}`` as well as
    ``{"target": {"ref": "e1"}}`` or ``{"target": {"by": "ref", "ref": "e1"}}``.
    When a ref is stale or missing, preserves any explicit fallback target/selector/element
    or records ``_stale_ref`` on the action without raising.

    Args:
        act: Planner action dictionary.
        ref_map: Current round's ``ref -> target`` dictionary.

    Returns:
        Updated action dictionary.
    """
    if not isinstance(act, dict):
        return act

    existing_target = act.get("target")
    raw_ref: Any = act.get("ref")
    if not raw_ref and isinstance(existing_target, dict):
        raw_ref = existing_target.get("ref")
        if not raw_ref and (existing_target.get("by") or "").strip().lower() == "ref":
            raw_ref = existing_target.get("value") or existing_target.get("id")

    if not raw_ref or not isinstance(raw_ref, str):
        return act

    ref_key = raw_ref.strip()
    if not ref_key:
        return act

    act.pop("_stale_ref", None)

    if isinstance(ref_map, dict) and ref_key in ref_map:
        resolved = dict(ref_map[ref_key])
        resolved.pop("occurrences", None)
        if isinstance(existing_target, dict) and "exact" in existing_target:
            resolved["exact"] = bool(existing_target["exact"])
        act["target"] = resolved
        act["_resolved_from_ref"] = ref_key
        return act

    has_fallback_target = (
        isinstance(existing_target, dict)
        and bool((existing_target.get("by") or "").strip())
        and (existing_target.get("by") or "").strip().lower() != "ref"
    )
    has_fallback_alt = bool(act.get("selector") or act.get("element"))
    if has_fallback_target or has_fallback_alt:
        return act

    act["_stale_ref"] = ref_key
    return act

_TRUTHY_FLAGS = {"1", "true", "yes", "on"}
_FALSY_FLAGS = {"0", "false", "no", "off"}

_JS_ARIA_SNAPSHOT_SCRIPT: str = r"""
return (() => {
  try {
    const root = document.body || document.documentElement;
    if (!root) return "";
    const skipTags = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "SVG", "TEMPLATE"]);
    const roleMap = {
      A: "link", BUTTON: "button", INPUT: "textbox", TEXTAREA: "textbox",
      SELECT: "combobox", H1: "heading", H2: "heading", H3: "heading",
      H4: "heading", H5: "heading", H6: "heading", NAV: "navigation",
      MAIN: "main", HEADER: "banner", FOOTER: "contentinfo", FORM: "form",
      UL: "list", OL: "list", LI: "listitem", TABLE: "table", IMG: "img"
    };
    const lines = [];
    const walk = (el, depth) => {
      if (!el || el.nodeType !== 1 || lines.length >= 250 || depth > 8) return;
      if (skipTags.has(el.tagName) || el.id === "webai-hitl-observer-panel") return;
      const st = window.getComputedStyle(el);
      if (st && (st.display === "none" || st.visibility === "hidden")) return;
      let role = el.getAttribute("role") || roleMap[el.tagName] || "";
      if (el.tagName === "INPUT") {
        const t = (el.getAttribute("type") || "text").toLowerCase();
        if (t === "checkbox") role = "checkbox";
        else if (t === "radio") role = "radio";
        else if (t === "submit" || t === "button" || t === "reset") role = "button";
        else if (t === "search") role = "searchbox";
      }
      const name = (
        el.getAttribute("aria-label") ||
        el.getAttribute("placeholder") ||
        el.getAttribute("alt") ||
        el.getAttribute("title") ||
        (role ? (el.innerText || el.textContent || "") : "")
      ).replace(/\s+/g, " ").trim().slice(0, 100);
      let nextDepth = depth;
      if (role && (name || ["main", "navigation", "form", "list", "table"].includes(role))) {
        const indent = "  ".repeat(depth);
        lines.push(name ? `${indent}- ${role} "${name.replace(/"/g, '\\"')}"` : `${indent}- ${role}:`);
        nextDepth = depth + 1;
      }
      for (const child of el.children) {
        if (lines.length >= 250) break;
        walk(child, nextDepth);
      }
    };
    walk(root, 0);
    return lines.join("\n");
  } catch (e) {
    return "";
  }
})();
""".strip()


def is_aria_snapshot_mode(
    options: Optional[Dict[str, Any]] = None,
    env_val: Optional[str] = None,
) -> bool:
    """
    Determine whether ``aria_snapshot`` freeform planning mode is enabled.

    Default is ``True`` (ON) so freeform planning receives ref-annotated ARIA
    snapshots with automatic fallback to DOM/Vision when empty. Request
    ``options`` (``{"aria_snapshot_mode": False}``) or
    ``WEBAI_ARIA_SNAPSHOT_MODE=false`` opt out to legacy mode.

    Args:
        options: Optional task-start ``options`` dictionary.
        env_val: Optional override string for testing env behavior directly.

    Returns:
        ``True`` unless explicitly opted out via ``options`` or environment.
    """
    effective_env = env_val if env_val is not None else os.getenv("WEBAI_ARIA_SNAPSHOT_MODE")
    return resolve_aria_snapshot_mode(options=options, env_val=effective_env, default=True)


def _resolve_aria_snapshot_max_chars(options: Optional[Dict[str, Any]] = None) -> int:
    """
    Resolve the maximum character budget for formatted ``aria_snapshot`` context.

    Args:
        options: Optional task-start ``options`` dictionary.

    Returns:
        Positive integer character limit (defaults to ``ARIA_SNAPSHOT_DEFAULT_MAX_CHARS``).
    """
    raw_val: Any = None
    if isinstance(options, dict) and options.get("aria_snapshot_max_chars") is not None:
        raw_val = options.get("aria_snapshot_max_chars")
    else:
        raw_val = _env("WEBAI_ARIA_SNAPSHOT_MAX_CHARS", str(ARIA_SNAPSHOT_DEFAULT_MAX_CHARS))

    try:
        parsed = int(raw_val)
        return parsed if parsed > 0 else ARIA_SNAPSHOT_DEFAULT_MAX_CHARS
    except (TypeError, ValueError):
        return ARIA_SNAPSHOT_DEFAULT_MAX_CHARS


def _format_aria_snapshot_context(
    aria_snapshot: Any,
    url: str,
    title: str,
    max_chars: int = ARIA_SNAPSHOT_DEFAULT_MAX_CHARS,
    ref_map_out: Optional[Dict[str, Dict[str, Any]]] = None,
) -> str:
    """
    Normalize, inject deterministic element refs, and bound an ARIA snapshot payload
    for freeform LLM prompt injection.

    Supports YAML/text snapshots (e.g. Playwright ``locator.aria_snapshot()``) as well
    as JSON-serializable ``dict``/``list`` trees. Returns ``""`` on missing, empty, or
    malformed payloads so callers can safely fall back to ``_compact_context``.

    Args:
        aria_snapshot: Raw ARIA snapshot string, dict, or list.
        url: Current page URL.
        title: Current page title.
        max_chars: Maximum character budget for the snapshot body.
        ref_map_out: Optional dictionary populated with surviving ``ref -> target`` mappings.

    Returns:
        Formatted context string, or ``""`` when ``aria_snapshot`` is empty/invalid.
    """
    if ref_map_out is not None:
        ref_map_out.clear()

    if aria_snapshot is None:
        return ""

    is_json_tree = isinstance(aria_snapshot, (dict, list))
    raw_text = ""
    parsed_refs: Dict[str, Dict[str, Any]] = {}

    if isinstance(aria_snapshot, str):
        if not aria_snapshot.strip():
            return ""
        annotated_str, parsed_refs = annotate_aria_snapshot_refs(aria_snapshot)
        raw_text = str(annotated_str).strip()
    elif is_json_tree:
        if not aria_snapshot:
            return ""
        try:
            annotated_tree, parsed_refs = annotate_aria_snapshot_refs(aria_snapshot)
            raw_text = json.dumps(annotated_tree, ensure_ascii=False, indent=2).strip()
        except (TypeError, ValueError) as exc:
            print(f"⚠️ [aria_snapshot] Failed to serialize snapshot payload: {exc}")
            return ""
    else:
        print(f"⚠️ [aria_snapshot] Unsupported snapshot payload type: {type(aria_snapshot).__name__}")
        return ""

    if not raw_text:
        return ""

    was_truncated = False
    if max_chars > 0 and len(raw_text) > max_chars:
        was_truncated = True
        suffix = "\n... [truncated]"
        if max_chars > len(suffix):
            raw_text = raw_text[: max_chars - len(suffix)] + suffix
        else:
            raw_text = raw_text[:max_chars]

    if ref_map_out is not None and parsed_refs:
        if was_truncated:
            for ref_id, target_meta in parsed_refs.items():
                marker = f'"ref": "{ref_id}"' if is_json_tree else f"[ref={ref_id}]"
                if marker in raw_text:
                    ref_map_out[ref_id] = target_meta
        else:
            ref_map_out.update(parsed_refs)

    return (
        f"URL: {url}\n"
        f"TITLE: {title}\n"
        f"ARIA SNAPSHOT (accessibility tree):\n"
        f"{raw_text}"
    )


def build_aria_freeform_context(
    url: str,
    title: str,
    elements: List[Dict[str, Any]],
    aria_snapshot: Any,
    max_chars: int = ARIA_SNAPSHOT_DEFAULT_MAX_CHARS,
    ref_map_out: Optional[Dict[str, Dict[str, Any]]] = None,
) -> str:
    """
    Build freeform planning context using a bounded, ref-annotated ARIA snapshot when valid,
    falling back gracefully to ``_compact_context`` when missing or malformed.

    Args:
        url: Current page URL.
        title: Current page title.
        elements: Interactive DOM element metadata list for fallback.
        aria_snapshot: Optional ARIA snapshot string/dict/list.
        max_chars: Maximum character budget for the ARIA snapshot body.
        ref_map_out: Optional dictionary populated with surviving ``ref -> target`` mappings.

    Returns:
        Context string ready for freeform LLM planning.
    """
    formatted = _format_aria_snapshot_context(
        aria_snapshot,
        url=url,
        title=title,
        max_chars=max_chars,
        ref_map_out=ref_map_out,
    )
    if formatted:
        return formatted
    if ref_map_out is not None:
        ref_map_out.clear()
    return _compact_context(url, title, elements)


def _unwrap_aria_command_result(res: Any) -> Any:
    """
    Normalize a raw ``getAriaSnapshot`` or ``executeScript`` command response into
    a candidate ARIA snapshot payload, or ``None`` when empty or errored.

    Args:
        res: Deserialized JSON response returned by ``send_command(...)``.

    Returns:
        Normalized ARIA snapshot string/dict/list, or ``None`` on error/empty output.
    """
    if isinstance(res, dict):
        if res.get("error") or res.get("success") is False:
            return None
        if "result" in res or "value" in res:
            res = res.get("result") if res.get("result") is not None else res.get("value")
    if isinstance(res, str):
        return res if res.strip() else None
    return res


def _extract_json_array(text: str) -> List[Dict[str, Any]]:
    """Strict parser: expects a JSON array; extracts first [...] if extra text exists."""
    text = (text or "").strip()

    # Strip markdown code blocks if present (e.g. ```json ... ```)
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()

    try:
        obj = json.loads(text)
        if isinstance(obj, list):
            return obj
    except Exception:
        pass

    s = text.find("[")
    e = text.rfind("]")
    if s != -1 and e != -1 and e > s:
        obj = json.loads(text[s : e + 1])
        if isinstance(obj, list):
            return obj

    raise RuntimeError(f"LLM returned non-JSON plan: {text[:300]}")


def _prune_dom_snapshot(html: str, max_chars: int = 12000) -> str:
    """
    Prunes a raw DOM/HTML snapshot using Crawl4AI LLM Markdown strategy to retain
    interactive elements and key semantic tags, significantly reducing token context size
    for Hermes 3 inference. Strips header, nav, footer, aside, and script tags to focus on body content.

    Args:
        html: Raw HTML/DOM snapshot string.
        max_chars: Maximum characters to retain in the pruned output (default 12000).

    Returns:
        Pruned string containing essential interactive DOM elements and text in Markdown format.
    """
    if not html:
        return ""
    # Strip noisy mega-menu headers, nav, footers, asides, scripts, styles, and svg tags completely
    cleaned = re.sub(r"<(header|nav|footer|aside|script|style|svg|noscript|iframe)[^>]*?>.*?</\1>", "", html, flags=re.IGNORECASE | re.DOTALL)
    
    # Try Crawl4AI LLM Markdown conversion strategy first
    md = ""
    try:
        import html2text
        h = html2text.HTML2Text()
        h.ignore_links = False
        h.ignore_images = True
        h.body_width = 0
        md = h.handle(cleaned).strip()
    except Exception:
        pass

    # Extract interactive tags block
    pattern = re.compile(
        r"<(?:button|input|a|select|textarea|option|form)[^>]*?>.*?</(?:button|input|a|select|textarea|option|form)>|<(?:button|input|a|select|textarea)[^>]*?/?>",
        re.IGNORECASE | re.DOTALL,
    )
    matches = pattern.findall(cleaned)
    interactive_block = "\n".join(matches[:120]) if matches else ""

    # Strip HTML tags and collapse whitespace to preserve static text in tables, lists, and paragraphs
    text_only = md if (md and len(md) > 20) else re.sub(r"<[^>]+>", " ", cleaned)
    text_only = re.sub(r"[ \t]+", " ", text_only)
    text_only = re.sub(r"\n\s*\n+", "\n\n", text_only).strip()

    if interactive_block and text_only:
        return (text_only + "\n\n" + interactive_block)[:max_chars]
    elif text_only:
        return text_only[:max_chars]
    elif interactive_block:
        return interactive_block[:max_chars]
    return cleaned[:max_chars]


def _writeback_healed_step(automation_id: Optional[int], step_index: int, new_locators: List[Dict[str, Any]]) -> bool:
    """
    Sends an HTTP request to webai_api_server to persist a newly self-healed
    step locator back to MSSQL database for future deterministic runs.

    Args:
        automation_id: The ID of the automation being executed (if available).
        step_index: The index of the healed step in the automation.
        new_locators: List of newly generated locator dictionaries.

    Returns:
        True if write-back succeeded, False otherwise.
    """
    if not automation_id or step_index < 0 or not new_locators:
        return False
    try:
        api_url = os.getenv("API_SERVER_URL", "http://localhost:8000")
        url = f"{api_url}/automations/{automation_id}"
        req = urllib.request.Request(url, headers={"User-Agent": "WebAI-Local-Server/1.0"})
        with urllib.request.urlopen(req, timeout=5) as response:
            if response.status != 200:
                return False
            data = json.loads(response.read().decode("utf-8"))
            steps = data.get("steps", [])
            if 0 <= step_index < len(steps):
                steps[step_index]["locators"] = new_locators
                payload = json.dumps({"steps": steps}).encode("utf-8")
                put_req = urllib.request.Request(
                    url,
                    data=payload,
                    headers={"Content-Type": "application/json", "User-Agent": "WebAI-Local-Server/1.0"},
                    method="PUT",
                )
                with urllib.request.urlopen(put_req, timeout=5) as put_res:
                    if put_res.status == 200:
                        print(f"✅ Self-healed locator for step {step_index+1} persisted back to MSSQL!")
                        return True
    except Exception as err:
        print(f"⚠️ Self-healing write-back skipped/failed: {err}")
    return False



# -----------------------------
# Selector string -> target normalization (prevents Unsupported type target: {})
# -----------------------------
_SELECTOR_RE = re.compile(
    r"by='(?P<by>\w+)'(?:\s+with\s+(?P<extra>[^:]+))?:\s*'(?P<value>[^']*)'",
    re.IGNORECASE,
)

def selector_to_target(selector: str) -> Dict[str, Any]:
    """
    Parse legacy selector strings like:
      by='text': 'OK (Enter)'
      by='role' with role+name: 'Search'
    into a structured target dict used by click/type actions.
    """
    s = (selector or "").strip()
    m = _SELECTOR_RE.search(s)
    if not m:
        return {}

    by = (m.group("by") or "").strip().lower()
    extra = (m.group("extra") or "").strip().lower()
    value = (m.group("value") or "").strip()

    if by == "text":
        return {"by": "text", "text": value, "exact": False}
    if by == "label":
        return {"by": "label", "label": value, "exact": False}
    if by == "placeholder":
        return {"by": "placeholder", "placeholder": value, "exact": False}
    if by == "role":
        # If role isn't specified, default to textbox (safe for typing)
        role = "textbox"
        if "button" in extra:
            role = "button"
        return {"by": "role", "role": role, "name": value, "exact": False}

    return {}


# -----------------------------
# Task normalization
# -----------------------------
URL_RE = re.compile(r"https?://[^\s)>\"']+")


def _is_already_structured(task: str) -> bool:
    t = (task or "").lower()
    return ("goal:" in t) or ("requirements:" in t) or ("success criteria:" in t)


def _extract_urls(task: str) -> List[str]:
    return URL_RE.findall(task or "")


def normalize_task(task: str) -> str:
    """Convert a short task into Goal/Requirements/Success Criteria form."""
    task = (task or "").strip()
    if not task or _is_already_structured(task):
        return task

    urls = _extract_urls(task)
    primary_url = urls[0] if urls else ""

    lower = task.lower()
    wants_search = any(k in lower for k in ["search", "google", "type", "enter", "query"])
    wants_click = any(k in lower for k in ["click", "tap"])
    wants_nav = bool(primary_url) or any(k in lower for k in ["go to", "open", "launch"])
    wants_info = any(k in lower for k in ["check", "find out", "what is", "lookup", "read", "verify text", "get info"])

    lines: List[str] = []
    if primary_url:
        lines.append(f"Open: {primary_url}")
        if len(urls) > 1:
            lines.append(f"Other URLs mentioned: {', '.join(urls[1:])}")
        lines.append("")

    lines.append("Goal:")
    if wants_info:
        lines.append("- Inspect visible page text/context first to find the requested information, or navigate to it.")
    elif wants_search:
        lines.append("- Complete the requested search/action described below.")
    elif wants_click:
        lines.append("- Navigate and perform the requested click/navigation action.")
    elif wants_nav:
        lines.append("- Open the site and complete the requested action.")
    else:
        lines.append("- Complete the task described below.")

    lines.append("")
    lines.append("Requirements:")
    lines.append("- Wait until the page is fully loaded before interacting.")
    lines.append("- For informational queries ('check', 'find out'), inspect visible text first and output {\"action\": \"done\", \"summary\": \"<found info>\"} immediately if found.")
    lines.append("- Recognize dropdown menu toggles and target specific child links directly.")
    lines.append("- Never emit the exact same action and target if the previous step did not result in a URL or DOM change.")
    lines.append("- Prefer stable targeting: label first, then role+name, then placeholder, then visible text.")
    lines.append("- If an element is not visible, scroll down and try again.")
    lines.append("- Avoid guessing; use visible interactive elements in context.")
    lines.append("")
    lines.append("Task details (user request):")
    lines.append(f"- {task}")
    lines.append("")
    lines.append("Success criteria:")
    lines.append("- The requested action is completed and observable (URL/title/content changes appropriately).")
    lines.append("- If navigation is expected, confirm using URL change and/or visible page content.")
    lines.append("")
    lines.append("Finish with done only after all success criteria are met.")
    return "\n".join(lines)


# -----------------------------
# Success rules extraction
# -----------------------------
QUOTED_RE = re.compile(r"""["']([^"']{2,})["']""")
URL_CONTAINS_RE = re.compile(r"""url\s+contains\s+["']([^"']+)["']""", re.IGNORECASE)


def _infer_task_type(task: str) -> str:
    t = (task or "").lower()
    if any(k in t for k in ["extract", "scrape", "save to excel", "save to word", "save table", "export", "save text"]):
        return "extraction"
    if any(k in t for k in ["check", "find out", "what is", "lookup", "read", "get info"]):
        return "informational"
    if any(k in t for k in ["select", "dropdown", "autocomplete", "choose", "pick an option"]):
        return "dropdown"
    if any(k in t for k in ["fill", "form", "submit", "enter details", "sign up", "register"]):
        return "form"
    if any(k in t for k in ["search", "query", "type", "press enter", "google"]):
        return "search"
    if any(k in t for k in ["navigate", "go to", "open", "launch", "click", "contact us", "login"]):
        return "navigation"
    return "generic"

import re

_VERIFY_PAGE_TEXT_RE = re.compile(r'^\s*Verify\s+the\s+page\s+contains\s+text\s+"(.+?)"\s*$', re.IGNORECASE)
_VERIFY_ELEMENT_RE = re.compile(r'^\s*Verify\s+element\s+"(.+?)"\s+is\s+visible\s*$', re.IGNORECASE)
_VERIFY_URL_CONTAINS_RE = re.compile(r'^\s*Verify\s+URL\s+contains\s+"(.+?)"\s*$', re.IGNORECASE)

def extract_success_expectations(task: str) -> Dict[str, Any]:
    """
    IMPORTANT CHANGE:
    - Only treat explicit VERIFY lines as success expectations.
    - Do NOT treat all quoted strings (like input values) as expected texts.
    """
    task = task or ""
    expected_texts: List[str] = []
    expected_url_substrings: List[str] = []

    for line in task.splitlines():
        line = line.strip()
        if not line:
            continue

        m = _VERIFY_PAGE_TEXT_RE.match(line)
        if m:
            expected_texts.append(m.group(1).strip())
            continue

        m = _VERIFY_ELEMENT_RE.match(line)
        if m:
            expected_texts.append(m.group(1).strip())
            continue

        m = _VERIFY_URL_CONTAINS_RE.match(line)
        if m:
            expected_url_substrings.append(m.group(1).strip())
            continue

        # Backward compatibility for "URL contains '...'" and "look for the words '...'"
        m_url = URL_CONTAINS_RE.search(line)
        if m_url:
            expected_url_substrings.append(m_url.group(1).strip())

        if "look for the words" in line.lower():
            m_words = QUOTED_RE.search(line)
            if m_words:
                expected_texts.append(m_words.group(1).strip())

    # Dedup (case-insensitive)
    def _dedup(seq):
        seen = set()
        out = []
        for s in seq:
            k = s.lower()
            if k not in seen:
                seen.add(k)
                out.append(s)
        return out

    return {
        "task_type": _infer_task_type(task),
        "expected_url_substrings": _dedup([s for s in expected_url_substrings if s]),
        "expected_texts": _dedup([s for s in expected_texts if s]),
    }


def url_meets_expectations(url: str, expected_substrings: List[str]) -> bool:
    if not expected_substrings:
        return False
    u = (url or "").lower()
    return any(sub.lower() in u for sub in expected_substrings)


def plan_requires_strict_success(task: str) -> bool:
    t = (task or "").lower()
    return ("success criteria:" in t) or ("url contains" in t) or ("look for the words" in t)


def _shorten(s: str, n: int = 120) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[:n] + "..."


# -----------------------------
# Retry helpers
# -----------------------------
def _looks_like_not_found(err: str) -> bool:
    e = (err or "").lower()
    return any(k in e for k in [
        "not found",
        "no node found",
        "could not find",
        "timeout",
        "strict mode violation",
        "element is not",
        "has been detached",
        "intercepted",
        "another element",
    ])


def _looks_like_navigation_issue(err: str) -> bool:
    e = (err or "").lower()
    return any(k in e for k in ["navigation", "net::", "frame was detached", "target closed"])


def _format_last_errors(errors: List[str], limit: int = 3) -> str:
    if not errors:
        return ""
    recent = errors[-limit:]
    lines = ["LAST ERRORS (most recent last):"]
    for i, e in enumerate(recent, 1):
        lines.append(f"{i}. {e}")
    return "\n".join(lines)


# -----------------------------
# Confidence + verification
# -----------------------------
def compute_confidence(progress_ok: bool, strict: bool, url_ok: bool, text_ok: bool, failures: int) -> int:
    score = 40
    if progress_ok:
        score += 25
    if strict:
        if url_ok:
            score += 20
        if text_ok:
            score += 20
        if not url_ok and not text_ok:
            score -= 25
    else:
        score += 10
    score -= min(30, failures * 8)
    return max(0, min(100, score))


async def verify_texts(send_command, expected_texts: List[str]) -> bool:
    if not expected_texts:
        return False
    for txt in expected_texts[:3]:
        try:
            await send_command("waitForText", {"text": txt, "timeoutMs": 2500})
            return True
        except Exception:
            continue
    return False


# -----------------------------
# Plan cache (record/replay)
# -----------------------------
CACHE_PATH = Path(_env("PLAN_CACHE_FILE", "plan_cache.json"))


def _cache_key(url: str, task_text: str) -> str:
    url = (url or "").strip()
    task_text = (task_text or "").strip().lower()
    raw = f"{url}||{task_text}"  # include full task, not only first line
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]



def _load_cache() -> Dict[str, Any]:
    if not CACHE_PATH.exists():
        return {}
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_cache(cache: Dict[str, Any]) -> None:
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def cache_get_plan(url: str, task_text: str) -> Optional[List[Dict[str, Any]]]:
    cache = _load_cache()
    key = _cache_key(url, task_text)
    entry = cache.get(key)
    if not entry:
        return None
    plan = entry.get("plan")
    return plan if isinstance(plan, list) else None


def cache_put_plan(url: str, task_text: str, plan: List[Dict[str, Any]]) -> None:
    cache = _load_cache()
    key = _cache_key(url, task_text)
    cache[key] = {
        "url": url,
        "task": task_text.splitlines()[0][:200],
        "plan": plan,
        "updated_at": int(asyncio.get_event_loop().time()),
    }
    _save_cache(cache)


# -----------------------------
# Templates / Skill registry
# -----------------------------
ARIA_SNAPSHOT_SYSTEM_GUIDANCE: str = (
    "\n\nARIA SNAPSHOT MODE:\n"
    "- The page context provides an ARIA SNAPSHOT accessibility tree with deterministic element refs like [ref=e1], [ref=e2].\n"
    "- Prefer targeting interactive elements by their ref (e.g. {\"action\": \"click\", \"ref\": \"e1\"} or {\"action\": \"type\", \"ref\": \"e1\", \"text\": \"...\"}), or fallback to by='role' (with exact accessible role and name from the tree) or by='label'.\n"
    "- Do NOT invent refs, roles, names, or selectors that do not appear in the ARIA SNAPSHOT."
)


def build_system_prompt(
    task_text: str,
    expect: Dict[str, Any],
    aria_snapshot_mode: bool = False,
) -> str:
    """
    Build the system prompt for browser automation planning.

    Args:
        task_text: Normalized task description.
        expect: Extracted task expectations dictionary.
        aria_snapshot_mode: When True, appends ARIA snapshot targeting guidance for freeform mode.

    Returns:
        Complete system prompt string.
    """
    task_type = (expect.get("task_type") or _infer_task_type(task_text) or "generic").strip().lower()

    INFORMATIONAL_TEMPLATE = (
        "INFORMATIONAL QUERY TEMPLATE:\n"
        "- Inspect the visible page context (text, headings, elements) before taking any action.\n"
        "- If the requested information or answer is already visible, output {\"action\": \"done\", \"summary\": \"<found info>\"} immediately without clicking.\n"
        "- If not visible, scroll down or navigate directly to the relevant section.\n"
        "- Recognize dropdown menu toggles and target specific child links directly instead of toggling menus repeatedly.\n"
        "- Never emit the exact same action and target if the previous step did not result in a URL or DOM change.\n"
    )

    NAV_TEMPLATE = (
        "NAVIGATION TEMPLATE:\n"
        "- Click the relevant link/button and confirm navigation.\n"
        "- After clicking, verify navigation by URL/title/content change.\n"
        "- For hyperlinks/menu items, prefer role='link' with name, then by='text'.\n"
        "- Recognize dropdown menu toggles and target specific child links directly.\n"
        "- Never emit the exact same action and target if the previous step did not result in a URL or DOM change.\n"
    )

    SEARCH_TEMPLATE = (
        "SEARCH TEMPLATE:\n"
        "- Click textbox -> type query -> press_key Enter.\n"
        "- Verify success by URL/content change.\n"
    )

    FORM_TEMPLATE = (
        "FORM TEMPLATE:\n"
        "- Fill fields then submit.\n"
        "- Prefer label targeting for inputs.\n"
        "- Verify success by confirmation text or navigation.\n"
    )

    DROPDOWN_TEMPLATE = (
        "DROPDOWN TEMPLATE:\n"
        "- Use selectSmart or selectSearchSmart for form select elements.\n"
        "- For menu navigation dropdowns, click the target child link directly.\n"
        "- Do not repeatedly toggle menus if no navigation occurs.\n"
        "- Verify selected value using wait_text.\n"
        "- Never emit the exact same action and target if the previous step did not result in a URL or DOM change.\n"
    )

    EXTRACTION_TEMPLATE = (
        "DATA EXTRACTION TEMPLATE:\n"
        "- Locate the target text, table, or list container on the page.\n"
        "- If extracting visible text, emit: {\"action\": \"extract_text\", \"target\": {\"by\": \"text\" | \"role\" | \"css\", ...}, \"format\": \"txt\" | \"word\", \"filepath\": \"optional/custom/path.ext\"}.\n"
        "- If extracting tabular data, emit: {\"action\": \"extract_table\", \"target\": {\"by\": \"css\" | \"text\", ...}, \"format\": \"excel\" | \"csv\", \"filepath\": \"optional/custom/path.ext\"}.\n"
        "- If the user specifies a custom folder or filename to save, you MUST specify it in the \"filepath\" property.\n"
        "- After extracting the data, output {\"action\": \"done\", \"summary\": \"Data extracted and saved successfully.\"}.\n"
    )

    template = NAV_TEMPLATE
    if task_type == "extraction":
        template = EXTRACTION_TEMPLATE
    elif task_type == "informational":
        template = INFORMATIONAL_TEMPLATE
    elif task_type == "search":
        template = SEARCH_TEMPLATE
    elif task_type == "form":
        template = FORM_TEMPLATE
    elif task_type == "dropdown":
        template = DROPDOWN_TEMPLATE

    expected_urls = expect.get("expected_url_substrings", [])
    expected_texts = expect.get("expected_texts", [])

    hints = "EXPECTATION HINTS:\n"
    if expected_urls:
        hints += f"- Expected URL contains: {expected_urls}\n"
    if expected_texts:
        hints += f"- Expected text (use wait_text): {expected_texts[:3]}\n"

    prompt = BASE_PROMPT + "\n" + template + "\n" + hints + "\n\n" + ALLOWED_ACTIONS
    if aria_snapshot_mode:
        prompt += ARIA_SNAPSHOT_SYSTEM_GUIDANCE
    return prompt

OPEN_LINE_RE = re.compile(r"^\s*Open:\s*(https?://\S+)\s*$", re.IGNORECASE | re.MULTILINE)

def extract_primary_open_url(task_text: str) -> Optional[str]:
    """
    Pulls the first Open: URL from the normalized task text.
    Example: "Open: https://sujaypublicschool.com/"
    """
    if not task_text:
        return None
    m = OPEN_LINE_RE.search(task_text)
    return m.group(1).strip() if m else None

# -----------------------------
# Observable progress heuristic
# -----------------------------
def _has_progress(prev_url: Optional[str], prev_title: Optional[str], url: str, title: str) -> bool:
    if not prev_url and not prev_title:
        return False
    if prev_url and url != prev_url:
        return True
    if prev_title and title != prev_title:
        return True
    return False

async def handle_client(ws: Any):
    """
    Handle clients, validating Freeform price progress and advisory recovery evidence per task.
    
    This function implements the "AI Brain" component of the 3-tier architecture. 
    It receives raw DOM snapshots from the Playwright browser robot, constructs 
    contextual prompts based on the current step, queries the local Ollama LLM, 
    and sends structured execution commands back to the browser.
    
    It manages the lifecycle of a task execution, including subgoal transitions 
    (navigate -> act -> verify), DB-backed upfront private HITL pause phrases 
    via ``runtime_settings`` (once a non-blank page URL is loaded), API server
    logging, fallback recovery, and propagating extracted data/files back in
    task-complete payloads.
    """
    did_any_action = False
    latest_transcription: str = ""
    session_action_history: List[Dict[str, Any]] = []
    session_extracted_files: List[str] = []
    session_extracted_data: Dict[str, Any] = {}
    current_aria_ref_map: Dict[str, Dict[str, Any]] = {}
    current_full_aria_snapshot: str = ""
    candidate: Optional[RecoveryCandidate] = None
    current_page_url: str = ""
    completed_interventions: List[Dict[str, Any]] = []
    actions_since_last_hitl: int = 0
    guided_mode: bool = False
    aria_mode: bool = False
    try:
        session_vars = SessionVars.load()
    except Exception as var_err:
        print(f"⚠️ [SessionVars] Failed to load persistent vars cleanly: {var_err}")
        session_vars = SessionVars()

    path = get_request_path(ws)
    print(f"✅ Client connected: {path.split('?')[0]}")

    task_id: Optional[str] = None
    command_index = 0

    actions_attempted = 0
    failures = 0
    last_errors: List[str] = []

    async def recv_json() -> Dict[str, Any]:
        raw = await ws.recv()
        if isinstance(raw, (bytes, bytearray)):
            raw = raw.decode("utf-8", errors="replace")
        return json.loads(raw)

    async def send_json(obj: Dict[str, Any]) -> None:
        try:
            await ws.send(json.dumps(obj))
        except (websockets.exceptions.ConnectionClosed, websockets.exceptions.ConnectionClosedError, websockets.exceptions.ConnectionClosedOK):
            pass

    async def send_command(name: str, arguments: Dict[str, Any]) -> Any:
        """Dispatch commands, requesting private mode for initial authentication pauses."""
        nonlocal command_index, task_id
        if name in ('request_help', 'request_human_intervention') and not guided_mode:
            if private_task and not completed_interventions:
                arguments = {**arguments, 'private': True}

        await send_json({
            "type": "command-request",
            "taskId": task_id,
            "index": command_index,
            "name": name,
            "arguments": arguments or {},
        })
        command_index += 1

        while True:
            resp = await recv_json()
            if resp.get("type") == "command-response" and resp.get("taskId") == task_id:
                result = resp.get("result")
                if result and result != "null":
                    try:
                        parsed = json.loads(result)
                    except Exception:
                        parsed = result

                    if isinstance(parsed, dict):
                        if parsed.get("error"):
                            err_msg = parsed.get("error")
                            print(f"{log_prefix} ❌ Action failed: {err_msg}")
                            raise RuntimeError(f"Command '{name}' failed: {err_msg}")
                        if parsed.get("success") is False:
                            err_msg = parsed.get("error") or f"Command '{name}' returned success=False"
                            print(f"{log_prefix} ❌ Action failed: {err_msg}")
                            raise RuntimeError(f"Command '{name}' failed: {err_msg}")
                    return parsed
                if resp.get("error"):
                    err_msg = resp.get("error")
                    print(f"{log_prefix} ❌ Action failed: {err_msg}")
                    raise RuntimeError(f"Command '{name}' failed: {err_msg}")
                return None


    def normalize_action(act: Dict[str, Any]) -> Dict[str, Any]:
        """
        Make LLM output tolerant to common field-name variations and resolve ARIA element refs.
        Converts:
        ref -> structured target from current_aria_ref_map
        goto: target -> url
        scroll_page: direction -> target
        press_key: key variants
        Also converts:
        selector/element -> structured target (prevents Unsupported type target: {})
        """
        if not isinstance(act, dict):
            return act

        act = resolve_action_ref(act, current_aria_ref_map)
        kind = (act.get("action") or "").strip().lower()

        # Legacy/alternate schema support:
        # Some plans return a string selector instead of a structured target.
        if not act.get("target"):
            if act.get("selector"):
                act["target"] = selector_to_target(act.get("selector", ""))
            elif act.get("element"):
                # best-effort: treat element as visible text
                act["target"] = {"by": "text", "text": str(act.get("element", "")), "exact": False}

        # SAFETY: Convert invalid by='name' to by='text'
        # This is a fallback if the LLM ignores our prompt instructions
        if kind in ("click", "type") and isinstance(act.get("target"), dict):
            t = act["target"]
            by_value = (t.get("by") or "").strip().lower()
            if by_value == "name":
                # Convert by='name' to by='text'
                print(f"[WARN] LLM used invalid by='name', auto-converting to by='text': {t}")
                act["target"] = {
                    "by": "text",
                    "text": t.get("name", ""),
                    "exact": bool(t.get("exact", False))
                }

        # If role target is missing role, default to textbox for typing
        if kind == "type" and isinstance(act.get("target"), dict):
            t = act["target"]
            if (t.get("by") or "").strip().lower() == "role" and not t.get("role"):
                t["role"] = "textbox"

        # goto: allow {target:"https://..."} in addition to {url:"https://..."}
        if kind == "goto":
            if not act.get("url") and act.get("target"):
                # allow old field usage
                if isinstance(act.get("target"), str):
                    act["url"] = act.get("target")
            # also allow accidental key name "href"
            if not act.get("url") and act.get("href"):
                act["url"] = act.get("href")

        # scroll_page: allow {direction:"down"} in addition to {target:"down"}
        if kind == "scroll_page":
            if not act.get("target") and act.get("direction"):
                act["target"] = act["direction"]
            if act.get("target") in (None, "", "null"):
                act["target"] = "down"

        # press_key: allow common variants
        if kind == "press_key":
            if not act.get("key") and act.get("button"):
                act["key"] = act.get("button")

        # extract_text / extract_table: normalize format
        if kind in ("extract_text", "extract_table"):
            fmt = act.get("format") or act.get("fmt") or ("excel" if kind == "extract_table" else "txt")
            act["format"] = str(fmt).strip().lower()

        return act

    async def exec_action(act: Dict[str, Any]) -> Any:
        """
        Execute an action dictionary produced by the planner or guided step sequence.

        Handles structured ``extractData`` responses while guarding
        ``session_extracted_data`` against legacy boolean acknowledgements, and
        dispatches gated Wave 1 MCP-parity actions (storage CRUD, assertions,
        device/environment emulation, WebSocket mocking, mouse primitives, and
        visual debug overlays) while preserving Decision 45/46 safeguards.

        Raises:
            TaskDone: When the action is 'done' and the task has successfully completed.
            RuntimeError: For unsupported actions or missing required arguments.
        """
        nonlocal did_any_action, session_action_history, current_page_url, actions_since_last_hitl, post_hitl_active, goto_visit_counts
        url = primary_url or ""

        def _mark_mutating_action() -> None:
            nonlocal did_any_action, actions_since_last_hitl, post_hitl_active
            did_any_action = True
            if not guided_mode:
                actions_since_last_hitl += 1
                post_hitl_active = False

        kind = (act.get("action") or "").strip().lower()
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        print(f"\n{log_prefix} [{timestamp}] ▶ ACTION: {kind.upper()}")

        stale_ref = act.get("_stale_ref")
        if stale_ref:
            raise RuntimeError(
                f"Stale or unknown element ref '{stale_ref}' not found in current ARIA snapshot"
            )

        if kind == "goto":
            url = (act.get("url") or "").strip()
            if not url:
                raise RuntimeError(f"goto missing url: {act}")
            if (
                not guided_mode
                and current_page_url
                and _normalize_url_for_guard(url) == _normalize_url_for_guard(current_page_url)
            ):
                print(f"{log_prefix} ⏭️ [GotoGuard] Skipping redundant goto to current URL: {url}")
                return {
                    "observation": (
                        f"Already on {current_page_url}. Do NOT call goto again for this URL; "
                        f"inspect the current page and interact with elements directly."
                    )
                }
            repeat_block = should_block_repeat_goto(url, goto_visit_counts)
            if repeat_block:
                print(f"{log_prefix} 🛑 [GotoLoopGuard] {repeat_block}")
                return {"observation": repeat_block}
            print(f"{log_prefix} 🌐 Navigating to: {url}")
            await send_command("navigate", {"url": url})
            current_page_url = url
            try:
                await validate_page_post_navigate(send_command, url, retry_delay_s=0.05)
            except Exception as val_err:
                print(f"{log_prefix} ⚠️ Post-navigate validatePage warning: {val_err}")
            print(f"{log_prefix} ✅ Navigation complete")
            _mark_mutating_action()
            session_action_history.append(_normalize_history_step(act, url=url))
            return

        if kind in ("clicklocation", "click_location"):
            x = int(act.get("x", 0))
            y = int(act.get("y", 0))
            print(f"{log_prefix} 🎯 Clicking at coordinates: ({x}, {y})")
            await send_command("clickLocation", {"x": x, "y": y})
            print(f"{log_prefix} ✅ Click successful")
            _mark_mutating_action()
            session_action_history.append(_normalize_history_step(act))
            return

        if kind == "scroll_page":
            direction = act.get("target", "down")
            print(f"{log_prefix} ⇅ Scrolling page: {direction}")
            delta_x = act.get("delta_x")
            delta_y = act.get("delta_y")
            if delta_x is not None or delta_y is not None:
                await send_command("scrollWheel", {"delta_x": int(delta_x or 0), "delta_y": int(delta_y or 0)})
            else:
                await send_command("scrollPage", {"target": direction})
            print(f"{log_prefix} ✅ Scroll successful")
            _mark_mutating_action()
            session_action_history.append(_normalize_history_step(act))
            return

        if kind in ("drag_and_drop", "draganddrop", "drag"):
            name = act.get("name", "drag")
            print(f"{log_prefix} ↔️ Drag and drop: {name}")
            await send_command("dragAndDrop", {
                "source_locators": act.get("source_locators") or act.get("locators") or [],
                "target_locators": act.get("target_locators") or [],
                "source_coords": act.get("source_coords"),
                "target_coords": act.get("target_coords"),
            })
            print(f"{log_prefix} ✅ Drag and drop successful")
            _mark_mutating_action()
            session_action_history.append(_normalize_history_step(act))
            return

        if kind == "press_key":
            key = act.get("key", "Enter")
            print(f"{log_prefix} ⏎ Pressing key: {key}")
            await send_command("pressKey", {"key": key})
            print(f"{log_prefix} ✅ Key press successful")
            _mark_mutating_action()
            session_action_history.append(_normalize_history_step(act))
            return

        if kind in ("hoverlocation", "hover_location"):
            x = int(act.get("x", 0))
            y = int(act.get("y", 0))
            print(f"{log_prefix} 🎯 Hovering at coordinates: ({x}, {y})")
            await send_command("hoverLocation", {"x": x, "y": y})
            print(f"{log_prefix} ✅ Hover successful")
            _mark_mutating_action()
            session_action_history.append(_normalize_history_step(act))
            return

        if kind == "hover":
            target = act.get("target") or {}
            by = (target.get("by") or "").strip().lower()
            if by == "text":
                text = target.get("text", "")
                await send_command("hoverByText", {"text": text, "exact": bool(target.get("exact", False))})
            elif by in ("role", "label"):
                hover_text = target.get("name") or target.get("label") or target.get("text") or ""
                if not hover_text:
                    raise RuntimeError(f"Unsupported hover target (empty name/label): {target}")
                await send_command("hoverByText", {"text": hover_text, "exact": bool(target.get("exact", False))})
            elif "x" in act and "y" in act:
                await send_command("hoverLocation", {"x": int(act["x"]), "y": int(act["y"])})
            _mark_mutating_action()
            session_action_history.append(_normalize_history_step(act))
            return

        if kind == "wait_text":
            await send_command("waitForText", {"text": act.get("text", ""), "timeoutMs": int(act.get("timeout_ms", action_timeout_ms))})
            return

        if kind == "wait_role":
            wait_payload: Dict[str, Any] = {
                "role": act.get("role", ""),
                "name": act.get("name", ""),
                "exact": bool(act.get("exact", False)),
                "timeoutMs": int(act.get("timeout_ms", action_timeout_ms)),
            }
            if act.get("nth") is not None:
                wait_payload["nth"] = int(act["nth"])
            await send_command("waitForRole", wait_payload)
            return

        if kind == "click":
            target = act.get("target") or {}
            by = (target.get("by") or "").strip().lower()

            if by == "label":
                label = target.get("label", "")
                print(f"{log_prefix} 🖱️ Clicking element by label: '{label}'")
                await send_command("clickByLabel", {"label": label, "exact": bool(target.get("exact", False))})
                print(f"{log_prefix} ✅ Click successful")
                _mark_mutating_action()
                session_action_history.append(_normalize_history_step(act))
                return
            if by == "role":
                role = target.get("role", "")
                name = target.get("name", "")
                print(f"{log_prefix} 🖱️ Clicking {role} with name: '{name}'")
                click_payload: Dict[str, Any] = {
                    "role": role,
                    "name": name,
                    "exact": bool(target.get("exact", False)),
                }
                if target.get("nth") is not None:
                    click_payload["nth"] = int(target["nth"])
                await send_command("clickByRole", click_payload)
                print(f"{log_prefix} ✅ Click successful")
                _mark_mutating_action()
                session_action_history.append(_normalize_history_step(act))
                return
            if by == "text":
                text = target.get("text", "")
                print(f"{log_prefix} 🖱️ Clicking element with text: '{text}'")
                await send_command("clickByText", {"text": text, "exact": bool(target.get("exact", False))})
                print(f"{log_prefix} ✅ Click successful")
                _mark_mutating_action()
                session_action_history.append(_normalize_history_step(act))
                return
            
            # Helpful error message
            if by == "name":
                raise RuntimeError(
                    f"Invalid click target: by='name' is NOT supported. "
                    f"Use by='text' for visible text or by='role' with name parameter. "
                    f"Target: {target}"
                )
            
            raise RuntimeError(
                f"Unsupported click target (by='{by}'). "
                f"Supported values: 'label', 'role', 'text', 'placeholder'. "
                f"Target: {target}"
            )

        if kind == "type":
            target = act.get("target") or {}
            text = act.get("text", "")
            by = (target.get("by") or "").strip().lower()

            if by == "id":
                element_id = target.get("value", "")
                print(f"{log_prefix} ⌨️  Typing into element with id '{element_id}': '{text}'")
                await send_command("typeById", {"id": element_id, "text": text})
                print(f"{log_prefix} ✅ Type successful")
                _mark_mutating_action()
                session_action_history.append(_normalize_history_step(act))
                return
            if by == "name":
                name_attr = target.get("value", "")
                print(f"{log_prefix} ⌨️  Typing into element with name '{name_attr}': '{text}'")
                await send_command("typeByName", {"name": name_attr, "text": text})
                print(f"{log_prefix} ✅ Type successful")
                _mark_mutating_action()
                session_action_history.append(_normalize_history_step(act))
                return
            if by == "css":
                css = target.get("value", "")
                print(f"{log_prefix} ⌨️  Typing into element with CSS '{css[:50]}': '{text}'")
                await send_command("typeByCSS", {"css": css, "text": text})
                print(f"{log_prefix} ✅ Type successful")
                _mark_mutating_action()
                session_action_history.append(_normalize_history_step(act))
                return
            if by == "xpath":
                xpath = target.get("value", "")
                print(f"{log_prefix} ⌨️  Typing into element with XPath: '{text}'")
                await send_command("typeByXPath", {"xpath": xpath, "text": text})
                print(f"{log_prefix} ✅ Type successful")
                _mark_mutating_action()
                session_action_history.append(_normalize_history_step(act))
                return
            if by == "aria-label":
                aria_label = target.get("value", "")
                print(f"{log_prefix} ⌨️  Typing into element with aria-label '{aria_label}': '{text}'")
                await send_command("typeByAriaLabel", {"aria_label": aria_label, "text": text})
                print(f"{log_prefix} ✅ Type successful")
                _mark_mutating_action()
                session_action_history.append(_normalize_history_step(act))
                return
            if by == "label":
                label = target.get("value", "") or target.get("label", "")
                print(f"{log_prefix} ⌨️  Typing into field '{label}': '{text}'")
                await send_command("typeByLabel", {"label": label, "text": text, "exact": bool(target.get("exact", False))})
                print(f"{log_prefix} ✅ Type successful")
                _mark_mutating_action()
                session_action_history.append(_normalize_history_step(act))
                return
            if by == "placeholder":
                placeholder = target.get("value", "") or target.get("placeholder", "")
                print(f"{log_prefix} ⌨️  Typing into field with placeholder '{placeholder}': '{text}'")
                await send_command("typeByPlaceholder", {"placeholder": placeholder, "text": text, "exact": bool(target.get("exact", False))})
                print(f"{log_prefix} ✅ Type successful")
                _mark_mutating_action()
                session_action_history.append(_normalize_history_step(act))
                return
            if by == "role":
                role = target.get("role", "") or "textbox"
                name = target.get("name", "")
                print(f"{log_prefix} ⌨️  Typing into {role} '{name}': '{text}'")
                type_payload: Dict[str, Any] = {
                    "role": role,
                    "name": name,
                    "text": text,
                    "exact": bool(target.get("exact", False)),
                }
                if target.get("nth") is not None:
                    type_payload["nth"] = int(target["nth"])
                await send_command("typeByRole", type_payload)
                print(f"{log_prefix} ✅ Type successful")
                _mark_mutating_action()
                session_action_history.append(_normalize_history_step(act))
                return
            raise RuntimeError(f"Unsupported type target: {target}")

        if kind == "select":
            target = act.get("target") or {}
            option_text = act.get("option_text", "")
            await send_command("selectSmart", {"target": target, "optionText": option_text})
            _mark_mutating_action()
            return

        if kind == "select_search":
            target = act.get("target") or {}
            query = act.get("query", "")
            option_text = act.get("option_text", "")
            await send_command("selectSearchSmart", {"target": target, "query": query, "optionText": option_text})
            _mark_mutating_action()
            return

        if kind == "verify_url":
            await send_command("verifyUrl", {"contains": act.get("contains", "")})
            return

        if kind == "verify_element":
            # Option 1: Verify by TEXT only (waitForText)
            target = act.get("target") or {}
            timeout_ms = int(act.get("timeout_ms", action_timeout_ms))
            by = (target.get("by") or "").strip().lower()
            if by == "text":
                await send_command("waitForText", {"text": target.get("text", ""), "timeoutMs": timeout_ms})
                return
            # fallback: role
            if by == "role":
                verify_payload: Dict[str, Any] = {
                    "role": target.get("role", "") or "textbox",
                    "name": target.get("name", ""),
                    "exact": bool(target.get("exact", False)),
                    "timeoutMs": timeout_ms,
                }
                if target.get("nth") is not None:
                    verify_payload["nth"] = int(target["nth"])
                await send_command("waitForRole", verify_payload)
                return
            raise RuntimeError(f"Unsupported verify_element target: {target}")

        # NEW: Fallback strategy actions
        if kind == "typewithfallback":
            locators = act.get("locators", [])
            text = act.get("text", "")
            print(f"{log_prefix} 🔄 Typing with fallback: '{text}' ({len(locators)} locators)")
            await send_command("typeWithFallback", {"locators": locators, "text": text})
            print(f"{log_prefix} ✅ Type successful")
            _mark_mutating_action()
            session_action_history.append(_normalize_history_step(act))
            return

        if kind == "clickwithfallback":
            locators = act.get("locators", [])
            print(f"{log_prefix} 🔄 Clicking with fallback ({len(locators)} locators)")
            await send_command("clickWithFallback", {"locators": locators})
            print(f"{log_prefix} ✅ Click successful")
            _mark_mutating_action()
            session_action_history.append(_normalize_history_step(act))
            return

        if kind == "extract":
            key = act.get("name", "extracted_value")  # FIXED: Use 'name' field (variable name in Step)
            locators = act.get("locators", [])
            extract_type = act.get("extract_type", "text")
            attribute_name = act.get("attribute_name")
            
            print(f"\n{log_prefix} 🔍 EXTRACTING data:")
            print(f"{log_prefix}    Variable: '{key}'")
            print(f"{log_prefix}    Type: {extract_type}")
            if attribute_name:
                print(f"{log_prefix}    Attribute: {attribute_name}")
            print(f"{log_prefix}    Trying {len(locators)} locators...")
            
            extract_res = await send_command("extractData", {
                "key": key,
                "locators": locators,
                "extractType": extract_type,
                "attributeName": attribute_name
            })
            if isinstance(extract_res, dict):
                extracted_val = extract_res.get("value", act.get("value", ""))
            elif extract_res is not None and not isinstance(extract_res, bool):
                extracted_val = extract_res
            else:
                extracted_val = act.get("value", "")

            if not isinstance(extracted_val, bool) and (
                not isinstance(extract_res, bool)
                or ("value" in act and act.get("value") is not None)
            ):
                session_extracted_data[key] = extracted_val
            
            print(f"{log_prefix} ✅ Extraction complete: '{key}'")
            
            # NEW: Phase 8.2 - Handle save during playback if configured
            save_options = act.get("save_options")
            if save_options:
                formats = save_options.get('formats', {})
                folder = save_options.get('folder', '.')
                filename = save_options.get('filename', 'extracted_data')
                mode = save_options.get('mode', 'append')
                
                # Auto-create folder if needed
                if not os.path.exists(folder):
                    try:
                        os.makedirs(folder, exist_ok=True)
                        print(f"✅ Created folder: {folder}")
                    except Exception as e:
                        print(f"⚠️ Cannot create folder ({e}), using current directory")
                        folder = '.'
                
                # Prepare data for saving
                save_data = {
                    'name': key,
                    'value': extracted_val,
                    'extract_type': extract_type,
                    'attribute_name': attribute_name,
                    'url': act.get("url", "")
                }
                
                saved_files = []
                
                try:
                    if formats.get('txt'):
                        filepath = os.path.join(folder, f"{filename}.txt")
                        _save_txt_extraction(filepath, mode, save_data)
                        _record_extracted_file(session_extracted_files, filepath)
                        saved_files.append(os.path.basename(filepath))
                except Exception as e:
                    print(f"⚠️ Text save failed: {e}")
                
                try:
                    if formats.get('excel'):
                        filepath = os.path.join(folder, f"{filename}.xlsx")
                        _save_excel_extraction(filepath, mode, save_data)
                        _record_extracted_file(session_extracted_files, filepath)
                        saved_files.append(os.path.basename(filepath))
                except Exception as e:
                    print(f"⚠️ Excel save failed: {e}")
                
                try:
                    if formats.get('word'):
                        filepath = os.path.join(folder, f"{filename}.docx")
                        _save_word_extraction(filepath, mode, save_data)
                        _record_extracted_file(session_extracted_files, filepath)
                        saved_files.append(os.path.basename(filepath))
                except Exception as e:
                    print(f"⚠️ Word save failed: {e}")
                
                if saved_files:
                    print(f"💾 Saved to: {', '.join(saved_files)}")
            
            did_any_action = True
            return

        if kind == "extract_text":
            target = act.get("target") or {}
            fmt = str(act.get("format") or "txt").strip().lower()
            name = act.get("name") or "extracted_text"
            custom_filepath = act.get("filepath")

            print(f"\n{log_prefix} 📝 AGENTIC EXTRACTING TEXT: target={target}, format={fmt}, filepath={custom_filepath}")
            res = await send_command("extract_text", {"command": "extract_text", "target": target})
            extracted_text = res if isinstance(res, str) else (res.get("value") or res.get("text") or str(res or "") if isinstance(res, dict) else str(res or ""))
            print(f"{log_prefix} ✅ Extracted text: {extracted_text[:100]}...")
            session_extracted_data[name] = extracted_text

            save_data = {
                "name": name,
                "value": extracted_text,
                "extract_type": "text",
                "attribute_name": "",
                "url": act.get("url") or ""
            }

            saved_file = ""
            if fmt in ("word", "docx"):
                filepath = custom_filepath or "extracted_data.docx"
                _save_word_extraction(filepath, "append", save_data)
                saved_file = filepath
            else:
                filepath = custom_filepath or "extracted_data.txt"
                _save_txt_extraction(filepath, "append", save_data)
                saved_file = filepath

            _record_extracted_file(session_extracted_files, saved_file)
            print(f"{log_prefix} 💾 Saved text extraction to {saved_file}")
            did_any_action = True
            session_action_history.append(_normalize_history_step(act))
            obs = f"Action successful. Data extracted and saved to {filepath} on disk."
            return {"observation": obs, "status": "success"}

        if kind == "extract_table":
            if not act.get("table_config") and not act.get("save_options"):
                # Autonomous AI Tool Use
                target = act.get("target") or {}
                fmt = str(act.get("format") or "excel").strip().lower()
                name = act.get("name") or "table_data"
                custom_filepath = act.get("filepath")

                print(f"\n{log_prefix} 📊 AGENTIC EXTRACTING TABLE: target={target}, format={fmt}, filepath={custom_filepath}")
                res = await send_command("extract_table", {"command": "extract_table", "target": target})
                table_rows = res.get("data", []) if isinstance(res, dict) else (res if isinstance(res, list) else [])
                row_count = len(table_rows) if isinstance(table_rows, list) else 0
                print(f"{log_prefix} ✅ Extracted {row_count} table rows")
                session_extracted_data[name] = table_rows

                saved_file = ""
                if fmt in ("csv",):
                    filepath = _resolve_extraction_filepath(custom_filepath or "extracted_table.csv")
                    _ensure_parent_dir(filepath)
                    try:
                        import pandas as pd
                        df = pd.DataFrame(table_rows)
                        if os.path.exists(filepath):
                            df.to_csv(filepath, mode="a", header=False, index=False)
                        else:
                            df.to_csv(filepath, index=False)
                    except Exception:
                        with open(filepath, "a", encoding="utf-8") as f:
                            for row in table_rows:
                                f.write(str(row) + "\n")
                    saved_file = filepath
                else: # excel / xlsx
                    filepath = _resolve_extraction_filepath(custom_filepath or "extracted_table.xlsx")
                    _ensure_parent_dir(filepath)
                    try:
                        import pandas as pd
                        df = pd.DataFrame(table_rows)
                        if os.path.exists(filepath):
                            existing_df = pd.read_excel(filepath)
                            df = pd.concat([existing_df, df], ignore_index=True)
                        df.to_excel(filepath, index=False)
                    except Exception as e:
                        _save_excel_extraction(filepath, "append", {
                            "name": name,
                            "value": str(table_rows),
                            "extract_type": "table",
                            "attribute_name": "",
                            "url": act.get("url") or ""
                        })
                    saved_file = filepath

                _record_extracted_file(session_extracted_files, saved_file)
                print(f"{log_prefix} 💾 Saved table extraction to {saved_file}")
                did_any_action = True
                session_action_history.append(_normalize_history_step(act))
                obs = f"Action successful. Data extracted and saved to {filepath} on disk."
                return {"observation": obs, "status": "success"}


            # NEW: Phase 8.3 - Table extraction
            key = act.get("name", "table_data")
            table_config = act.get("table_config", {})
            locators = act.get("locators", [])
            save_options = act.get("save_options")
            
            print(f"\n{log_prefix} 📊 EXTRACTING TABLE:")
            print(f"{log_prefix}    Variable: '{key}'")
            print(f"{log_prefix}    Columns: {table_config.get('columns', [])}")
            
            pagination_config = table_config.get('pagination', {})
            if pagination_config.get('enabled'):
                print(f"{log_prefix}    Pagination: Enabled (max {pagination_config.get('max_pages', 10)} pages)")
                print(f"{log_prefix}    Wait: {pagination_config.get('wait_per_page', 2.0)}s, Timeout: {pagination_config.get('page_timeout', 10.0)}s, Retries: {pagination_config.get('retry_attempts', 3)}")
            
            # Extract table data using JavaScript evaluation via WebSocket
            table_selector = table_config.get('table_selector', '')
            columns = table_config.get('columns', [])
            column_indices = table_config.get('column_indices', [])
            max_pages = pagination_config.get('max_pages', 10) if pagination_config.get('enabled') else 1
            wait_per_page = pagination_config.get('wait_per_page', 2.0)
            page_timeout = pagination_config.get('page_timeout', 10.0)
            retry_attempts = pagination_config.get('retry_attempts', 3)
            
            # Send table extraction command to client
            result = await send_command("extractTableData", {
                "tableSelector": table_selector,
                "columns": columns,
                "columnIndices": column_indices,
                "maxPages": max_pages,
                "waitPerPage": wait_per_page,
                "pageTimeout": page_timeout,
                "retryAttempts": retry_attempts
            })
            
            print(f"{log_prefix} ✅ Extracted {result.get('row_count', 0)} rows")
            
            # Save table data if save options configured
            if save_options:
                formats = save_options.get('formats', {})
                folder = save_options.get('folder', '.')
                filename = save_options.get('filename', 'table_data')
                mode = save_options.get('mode', 'append')
                
                # Auto-create folder if needed
                if not os.path.exists(folder):
                    try:
                        os.makedirs(folder, exist_ok=True)
                        print(f"✅ Created folder: {folder}")
                    except Exception as e:
                        print(f"⚠️ Cannot create folder ({e}), using current directory")
                        folder = '.'
                
                # Get extracted table data from result
                table_data = result.get('data', [])
                session_extracted_data[key] = table_data
                
                if table_data:
                    saved_files = []
                    
                    try:
                        if formats.get('excel'):
                            import pandas as pd
                            filepath = os.path.join(folder, f"{filename}.xlsx")
                            df = pd.DataFrame(table_data)
                            
                            if mode == 'append' and os.path.exists(filepath):
                                # Append to existing file
                                existing_df = pd.read_excel(filepath)
                                df = pd.concat([existing_df, df], ignore_index=True)
                            
                            df.to_excel(filepath, index=False)
                            _record_extracted_file(session_extracted_files, filepath)
                            saved_files.append(os.path.basename(filepath))
                    except Exception as e:
                        print(f"⚠️ Excel save failed: {e}")
                    
                    try:
                        if formats.get('csv'):
                            import pandas as pd
                            filepath = os.path.join(folder, f"{filename}.csv")
                            df = pd.DataFrame(table_data)
                            
                            if mode == 'append' and os.path.exists(filepath):
                                df.to_csv(filepath, mode='a', header=False, index=False)
                            else:
                                df.to_csv(filepath, index=False)
                            
                            _record_extracted_file(session_extracted_files, filepath)
                            saved_files.append(os.path.basename(filepath))
                    except Exception as e:
                        print(f"⚠️ CSV save failed: {e}")
                    
                    try:
                        if formats.get('txt'):
                            filepath = os.path.join(folder, f"{filename}.txt")
                            with open(filepath, 'a' if mode == 'append' else 'w') as f:
                                for row in table_data:
                                    f.write(str(row) + '\n')
                            _record_extracted_file(session_extracted_files, filepath)
                            saved_files.append(os.path.basename(filepath))
                    except Exception as e:
                        print(f"⚠️ Text save failed: {e}")
                    
                    if saved_files:
                        print(f"💾 Saved table to: {', '.join(saved_files)}")
            
            did_any_action = True
            return

        if kind == "wait":
            # NEW: Handle explicit wait/delay (Phase 9.1)
            seconds = act.get("value")
            reason = act.get("name")
            
            try:
                wait_time = float(seconds)
                if wait_time < 1 or wait_time > 60:
                    print(f"{log_prefix} ⚠️ Invalid wait time: {wait_time}s (skipping)")
                    return
                
                start_time = datetime.now()
                timestamp = start_time.strftime("%Y-%m-%d %H:%M:%S")
                
                if reason:
                    print(f"\n[{timestamp}] {log_prefix} ⏱️ Waiting {wait_time} seconds ({reason})...")
                else:
                    print(f"\n[{timestamp}] {log_prefix} ⏱️ Waiting {wait_time} seconds...")
                
                await asyncio.sleep(wait_time)
                
                end_time = datetime.now()
                end_timestamp = end_time.strftime("%Y-%m-%d %H:%M:%S")
                elapsed = (end_time - start_time).total_seconds()
                
                print(f"[{end_timestamp}] {log_prefix} ✅ Wait complete (actual: {elapsed:.1f}s)")
                did_any_action = True
                return
            except (ValueError, TypeError) as e:
                print(f"{log_prefix} ⚠️ Invalid wait value: {seconds}")
                return

        if kind in ("findinsnapshot", "find_in_snapshot"):
            query = str(act.get("query") or "")
            ctx_lines = int(act.get("context_lines", 2))
            max_matches = int(act.get("max_matches", 20))
            matches = find_in_snapshot(
                current_full_aria_snapshot,
                query,
                context_lines=ctx_lines,
                max_matches=max_matches,
            )
            print(f"{log_prefix} 🔎 findInSnapshot('{query}') -> {len(matches)} chars")
            did_any_action = True
            return {"observation": f"findInSnapshot('{query}'):\n{matches}"}

        if kind in ("fill_form", "fillform"):
            raw_fields = act.get("fields") or []
            sub_fields: List[Dict[str, Any]] = []
            for f_item in raw_fields if isinstance(raw_fields, list) else []:
                if isinstance(f_item, dict):
                    copied = dict(f_item)
                    if isinstance(copied.get("value"), str):
                        copied["value"] = session_vars.substitute_template(copied["value"])
                    sub_fields.append(copied)
                else:
                    sub_fields.append(f_item)

            async def _exec_single_fill(field_item: Dict[str, Any]) -> Dict[str, Any]:
                single_act: Dict[str, Any] = {
                    "action": "type",
                    "text": str(field_item.get("value", "")),
                }
                if field_item.get("ref"):
                    single_act["ref"] = field_item["ref"]
                if field_item.get("target") is not None:
                    single_act["target"] = field_item["target"]
                resolved_single = normalize_action(single_act)
                await exec_action(resolved_single)
                return {"ok": True}

            batch_res = await execute_fill_form_batch(sub_fields, _exec_single_fill)
            if not batch_res.get("ok"):
                raise RuntimeError(
                    f"fill_form failed at field {batch_res.get('failed_index')}: "
                    f"{batch_res.get('error')}"
                )
            did_any_action = True
            return batch_res

        if kind in ("set_var", "setvar"):
            var_key = str(act.get("key") or act.get("name") or "").strip()
            var_val = act.get("value", "")
            if var_key:
                session_vars.set(var_key, var_val)
                try:
                    session_vars.save()
                except Exception as var_save_err:
                    print(f"{log_prefix} ⚠️ SessionVars save warning: {var_save_err}")
                did_any_action = True
                return {"observation": f"Stored session variable '{var_key}'."}
            raise RuntimeError(f"set_var missing key: {act}")

        # --- Playwright MCP parity: network control actions (Decision 46, gated default OFF) ---
        if is_network_control_action(act):
            if not network_actions_enabled(options):
                print(f"{log_prefix} 🛡️ [NetworkGate] Blocking '{kind}' (allow_network_mock not enabled).")
                return {"observation": NETWORK_CONTROL_DISABLED_OBSERVATION}
            if kind in ("mocknetworkrequest", "mock_network_request"):
                mock_payload: Dict[str, Any] = {"pattern": act.get("pattern") or ""}
                for src_field, dst_field in (
                    ("resource_type", "resourceType"),
                    ("abort", "abort"),
                    ("status", "status"),
                    ("body", "body"),
                    ("body_file", "bodyFile"),
                    ("content_type", "contentType"),
                    ("headers", "headers"),
                    ("remove_headers", "removeHeaders"),
                    ("allow_origin", "allowOrigin"),
                    ("upstream", "upstream"),
                ):
                    field_value = act.get(src_field)
                    if field_value is not None:
                        mock_payload[dst_field] = field_value
                mock_res = await send_command("mockNetworkRequest", mock_payload)
                _mark_mutating_action()
                return (
                    mock_res
                    if isinstance(mock_res, dict)
                    else {"observation": "mockNetworkRequest registered."}
                )
            if kind in ("mockwebsocketroute", "mock_websocket_route"):
                if private_task:
                    print(f"{log_prefix} 🛡️ [PrivacyGate] Blocking '{kind}' (Decision 45 private_task).")
                    return {
                        "observation": (
                            "WebSocket interception is blocked during private/auth-marked tasks (Decision 45)."
                        )
                    }
                ws_payload: Dict[str, Any] = {
                    "pattern": act.get("pattern") or "",
                    "allowNetworkMock": True,
                }
                mock_responses = (
                    act.get("mock_responses")
                    if act.get("mock_responses") is not None
                    else act.get("mockResponses")
                )
                if mock_responses is not None:
                    ws_payload["mock_responses"] = mock_responses
                if act.get("abort") is not None:
                    ws_payload["abort"] = bool(act.get("abort"))
                close_code = (
                    act.get("close_code")
                    if act.get("close_code") is not None
                    else act.get("closeCode")
                )
                if close_code is not None:
                    ws_payload["close_code"] = close_code
                ws_res = await send_command("mockWebSocketRoute", ws_payload)
                _mark_mutating_action()
                if isinstance(ws_res, dict):
                    if "observation" not in ws_res:
                        ws_res = {**ws_res, "observation": f"mockWebSocketRoute: {jdump(ws_res)}"}
                    return ws_res
                return {"observation": "mockWebSocketRoute registered."}
            if kind in ("setnetworkstate", "set_network_state"):
                requested_state = str(act.get("state") or "online").strip().lower() or "online"
                state_res = await send_command("setNetworkState", {"state": requested_state})
                _mark_mutating_action()
                return (
                    state_res
                    if isinstance(state_res, dict)
                    else {"observation": f"Network state set to {requested_state}."}
                )
            # remaining network control kind: clearNetworkRoutes
            route_id_value = act.get("route_id") or act.get("routeId")
            clear_payload: Dict[str, Any] = (
                {"routeId": route_id_value} if route_id_value is not None else {}
            )
            clear_res = await send_command("clearNetworkRoutes", clear_payload)
            return (
                clear_res
                if isinstance(clear_res, dict)
                else {"observation": "Network routes cleared."}
            )

        # --- Wave 1 Freeform: Storage CRUD (Decision 45 privacy-gated reads) ---
        _STORAGE_READ_CMDS: Dict[str, Tuple[str, Tuple[str, ...]]] = {
            "getcookies": ("getCookies", ("urls", "url", "name")),
            "get_cookies": ("getCookies", ("urls", "url", "name")),
            "getlocalstorage": ("getLocalStorage", ("key",)),
            "get_local_storage": ("getLocalStorage", ("key",)),
            "listlocalstorage": ("listLocalStorage", ()),
            "list_local_storage": ("listLocalStorage", ()),
            "getsessionstorage": ("getSessionStorage", ("key",)),
            "get_session_storage": ("getSessionStorage", ("key",)),
            "listsessionstorage": ("listSessionStorage", ()),
            "list_session_storage": ("listSessionStorage", ()),
        }
        if kind in _STORAGE_READ_CMDS:
            if private_task:
                print(f"{log_prefix} 🛡️ [PrivacyGate] Blocking '{kind}' (Decision 45 private_task).")
                return {
                    "observation": (
                        "Storage reads are disabled during private/auth-marked tasks (Decision 45)."
                    )
                }
            cmd_name, forward_keys = _STORAGE_READ_CMDS[kind]
            read_payload = {k: act[k] for k in forward_keys if act.get(k) is not None}
            storage_res = await send_command(cmd_name, read_payload)
            did_any_action = True
            return {"observation": f"{cmd_name}: {jdump(storage_res)}"}

        if kind in ("setcookie", "set_cookie"):
            cookie_payload: Dict[str, Any] = {
                "name": act.get("name") or "",
                "value": "" if act.get("value") is None else str(act.get("value")),
            }
            for src_key, dst_key in (
                ("url", "url"),
                ("domain", "domain"),
                ("path", "path"),
                ("expires", "expires"),
                ("http_only", "httpOnly"),
                ("httpOnly", "httpOnly"),
                ("secure", "secure"),
                ("same_site", "sameSite"),
                ("sameSite", "sameSite"),
            ):
                if act.get(src_key) is not None and dst_key not in cookie_payload:
                    cookie_payload[dst_key] = act[src_key]
            res_cookie = await send_command("setCookie", cookie_payload)
            _mark_mutating_action()
            return {"observation": f"setCookie: {jdump(res_cookie)}"}

        if kind in ("deletecookie", "delete_cookie"):
            del_payload: Dict[str, Any] = {"name": act.get("name") or ""}
            for field in ("domain", "path", "url"):
                if act.get(field) is not None:
                    del_payload[field] = act[field]
            res_del = await send_command("deleteCookie", del_payload)
            _mark_mutating_action()
            return {"observation": f"deleteCookie: {jdump(res_del)}"}

        _SIMPLE_STORAGE_MUTATIONS: Dict[str, Tuple[str, bool]] = {
            "clearcookies": ("clearCookies", False),
            "clear_cookies": ("clearCookies", False),
            "setlocalstorage": ("setLocalStorage", True),
            "set_local_storage": ("setLocalStorage", True),
            "removelocalstorage": ("removeLocalStorage", True),
            "remove_local_storage": ("removeLocalStorage", True),
            "clearlocalstorage": ("clearLocalStorage", False),
            "clear_local_storage": ("clearLocalStorage", False),
            "setsessionstorage": ("setSessionStorage", True),
            "set_session_storage": ("setSessionStorage", True),
            "removesessionstorage": ("removeSessionStorage", True),
            "remove_session_storage": ("removeSessionStorage", True),
            "clearsessionstorage": ("clearSessionStorage", False),
            "clear_session_storage": ("clearSessionStorage", False),
        }
        if kind in _SIMPLE_STORAGE_MUTATIONS:
            cmd_name, needs_key = _SIMPLE_STORAGE_MUTATIONS[kind]
            mut_payload: Dict[str, Any] = {}
            if needs_key:
                mut_payload["key"] = act.get("key") or ""
                if cmd_name in ("setLocalStorage", "setSessionStorage"):
                    mut_payload["value"] = "" if act.get("value") is None else str(act.get("value"))
            mut_res = await send_command(cmd_name, mut_payload)
            _mark_mutating_action()
            return {"observation": f"{cmd_name}: {jdump(mut_res)}"}

        def _resolve_act_target() -> Any:
            if act.get("target") is not None:
                return act.get("target")
            return act.get("locators") or act.get("selector")

        # --- Wave 1 Freeform: Test Assertions & Locator Generation ---
        if kind in ("generatelocator", "generate_locator"):
            loc_res = await send_command("generateLocator", {"target": _resolve_act_target()})
            did_any_action = True
            return {"observation": f"generateLocator: {jdump(loc_res)}"}

        if kind in ("verifyelementvisible", "verify_element_visible"):
            raw_timeout = act.get("timeout_ms", act.get("timeoutMs", action_timeout_ms))
            vis_res = await send_command(
                "verifyElementVisible",
                {"target": _resolve_act_target(), "timeoutMs": int(raw_timeout)},
            )
            did_any_action = True
            return {"observation": f"verifyElementVisible: {jdump(vis_res)}"}

        if kind in ("verifylistvisible", "verify_list_visible"):
            raw_min = act.get("min_items", act.get("minItems", 1))
            raw_timeout = act.get("timeout_ms", act.get("timeoutMs", action_timeout_ms))
            list_res = await send_command(
                "verifyListVisible",
                {
                    "target": _resolve_act_target(),
                    "minItems": int(raw_min),
                    "timeoutMs": int(raw_timeout),
                },
            )
            did_any_action = True
            return {"observation": f"verifyListVisible: {jdump(list_res)}"}

        if kind in ("verifytextvisible", "verify_text_visible"):
            raw_timeout = act.get("timeout_ms", act.get("timeoutMs", action_timeout_ms))
            txt_res = await send_command(
                "verifyTextVisible",
                {
                    "text": act.get("text") or "",
                    "timeoutMs": int(raw_timeout),
                    "exact": bool(act.get("exact", False)),
                },
            )
            did_any_action = True
            return {"observation": f"verifyTextVisible: {jdump(txt_res)}"}

        if kind in ("verifyvalue", "verify_value"):
            raw_timeout = act.get("timeout_ms", act.get("timeoutMs", action_timeout_ms))
            expected_val = act.get("expected") if act.get("expected") is not None else (act.get("value") or "")
            val_res = await send_command(
                "verifyValue",
                {
                    "target": _resolve_act_target(),
                    "expected": str(expected_val),
                    "timeoutMs": int(raw_timeout),
                    "exact": bool(act.get("exact", True)),
                },
            )
            did_any_action = True
            return {"observation": f"verifyValue: {jdump(val_res)}"}

        # --- Wave 1 Freeform: Device & Environment Emulation ---
        if kind in ("resolvedevicepreset", "resolve_device_preset"):
            preset_name = act.get("name") or act.get("device") or ""
            preset_res = await send_command("resolveDevicePreset", {"name": preset_name})
            did_any_action = True
            return {"observation": f"resolveDevicePreset: {jdump(preset_res)}"}

        if kind in ("emulateenvironment", "emulate_environment"):
            emu_payload: Dict[str, Any] = {}
            for src_key, dst_key in (
                ("cpu_rate", "cpuRate"),
                ("cpuRate", "cpuRate"),
                ("network_preset", "networkPreset"),
                ("networkPreset", "networkPreset"),
                ("color_scheme", "colorScheme"),
                ("colorScheme", "colorScheme"),
                ("geolocation", "geolocation"),
                ("user_agent", "userAgent"),
                ("userAgent", "userAgent"),
                ("viewport", "viewport"),
                ("device", "device"),
            ):
                if act.get(src_key) is not None and dst_key not in emu_payload:
                    emu_payload[dst_key] = act[src_key]
            emu_res = await send_command("emulateEnvironment", emu_payload)
            _mark_mutating_action()
            return {"observation": f"emulateEnvironment: {jdump(emu_res)}"}

        # --- Wave 1 Freeform: Low-level Mouse Primitives & Visual Overlays ---
        if kind in ("mousedown", "mouse_down", "mouseup", "mouse_up"):
            cmd_name = "mouseDown" if kind in ("mousedown", "mouse_down") else "mouseUp"
            raw_count = act.get("click_count", act.get("clickCount", 1))
            mouse_payload = {
                "button": str(act.get("button") or "left"),
                "clickCount": int(1 if raw_count is None else raw_count),
            }
            m_res = await send_command(cmd_name, mouse_payload)
            _mark_mutating_action()
            return {"observation": f"{cmd_name}: {jdump(m_res)}"}

        if kind in ("mousemovexy", "mouse_move_xy"):
            raw_steps = act.get("steps", 1)
            move_payload = {
                "x": act.get("x"),
                "y": act.get("y"),
                "steps": int(1 if raw_steps is None else raw_steps),
            }
            mm_res = await send_command("mouseMoveXy", move_payload)
            _mark_mutating_action()
            return {"observation": f"mouseMoveXy: {jdump(mm_res)}"}

        if kind in ("mousedragxy", "mouse_drag_xy"):
            raw_steps = act.get("steps", 10)
            drag_payload = {
                "startX": act.get("start_x", act.get("startX")),
                "startY": act.get("start_y", act.get("startY")),
                "endX": act.get("end_x", act.get("endX")),
                "endY": act.get("end_y", act.get("endY")),
                "steps": int(10 if raw_steps is None else raw_steps),
                "button": str(act.get("button") or "left"),
            }
            md_res = await send_command("mouseDragXy", drag_payload)
            _mark_mutating_action()
            return {"observation": f"mouseDragXy: {jdump(md_res)}"}

        if kind in ("highlightelement", "highlight_element"):
            hl_payload: Dict[str, Any] = {"target": _resolve_act_target()}
            if act.get("label") is not None:
                hl_payload["label"] = act.get("label")
            if act.get("color") is not None:
                hl_payload["color"] = act.get("color")
            raw_timeout = act.get("timeout_ms", act.get("timeoutMs", action_timeout_ms))
            hl_payload["timeoutMs"] = int(raw_timeout)
            hl_res = await send_command("highlightElement", hl_payload)
            did_any_action = True
            return {"observation": f"highlightElement: {jdump(hl_res)}"}

        if kind in ("annotatepage", "annotate_page"):
            ann_payload = {
                "annotations": act.get("annotations") or [],
                "clearExisting": bool(act.get("clear_existing", act.get("clearExisting", True))),
            }
            ann_res = await send_command("annotatePage", ann_payload)
            did_any_action = True
            return {"observation": f"annotatePage: {jdump(ann_res)}"}

        if kind in ("clearannotations", "clear_annotations"):
            clr_res = await send_command("clearAnnotations", {})
            did_any_action = True
            return {"observation": f"clearAnnotations: {jdump(clr_res)}"}

        # --- Wave 2 Freeform: Codegen Export, Perf Tracer & Gated Memory Debugger ---
        if kind in ("exportcodegen", "export_codegen"):
            cg_payload: Dict[str, Any] = {
                "stepsOrSkill": act.get("steps_or_skill", act.get("stepsOrSkill"))
                or act.get("skill")
                or act.get("steps")
                or session_action_history,
                "lang": str(act.get("lang") or "python"),
                "testName": str(act.get("test_name") or act.get("testName") or "test_webai_flow"),
            }
            if act.get("base_url") or act.get("baseUrl"):
                cg_payload["baseUrl"] = act.get("base_url") or act.get("baseUrl")
            if act.get("output_path") or act.get("outputPath"):
                cg_payload["outputPath"] = act.get("output_path") or act.get("outputPath")
            cg_res = await send_command("exportCodegen", cg_payload)
            did_any_action = True
            return {"observation": f"exportCodegen: {jdump(cg_res)}"}

        if kind in (
            "startperftrace",
            "start_perf_trace",
            "stopperftrace",
            "stop_perf_trace",
            "analyzeperfinsights",
            "analyze_perf_insights",
        ):
            if private_task:
                print(f"{log_prefix} 🛡️ [PrivacyGate] Blocking '{kind}' (Decision 45 private_task).")
                return {
                    "observation": (
                        "Performance tracing is disabled during private/auth-marked tasks (Decision 45)."
                    )
                }
            if kind in ("startperftrace", "start_perf_trace"):
                perf_cmd, perf_payload = "startPerfTrace", {}
            elif kind in ("stopperftrace", "stop_perf_trace"):
                perf_cmd = "stopPerfTrace"
                perf_payload = {}
                if act.get("output_path") or act.get("outputPath"):
                    perf_payload["outputPath"] = act.get("output_path") or act.get("outputPath")
            else:
                perf_cmd, perf_payload = "analyzePerfInsights", {}
            perf_res = await send_command(perf_cmd, perf_payload)
            did_any_action = True
            return {"observation": f"{perf_cmd}: {jdump(perf_res)}"}

        if kind in ("getheapusage", "get_heap_usage", "takeheapsnapshot", "take_heap_snapshot"):
            if private_task:
                print(f"{log_prefix} 🛡️ [PrivacyGate] Blocking '{kind}' (Decision 45 private_task).")
                return {
                    "observation": (
                        "Memory debugging is disabled during private/auth-marked tasks (Decision 45)."
                    )
                }
            opt_allow = options.get("allow_memory_debug") if isinstance(options, dict) else None
            mem_allowed = (
                False
                if opt_allow is False
                else (True if opt_allow is True else _env("WEBAI_ALLOW_MEMORY_DEBUG", "").strip().lower() in _TRUTHY_FLAGS)
            )
            if not mem_allowed:
                print(f"{log_prefix} 🛡️ [MemoryGate] Blocking '{kind}' (allow_memory_debug not enabled).")
                return {
                    "observation": (
                        "Memory debugging (getHeapUsage/takeHeapSnapshot) is NOT enabled for this task "
                        "(allow_memory_debug=False). Continue the task without heap inspection."
                    )
                }
            mem_cmd = "getHeapUsage" if kind in ("getheapusage", "get_heap_usage") else "takeHeapSnapshot"
            mem_payload: Dict[str, Any] = {"allowMemoryDebug": True}
            if mem_cmd == "takeHeapSnapshot":
                if act.get("output_path") or act.get("outputPath"):
                    mem_payload["outputPath"] = act.get("output_path") or act.get("outputPath")
                if act.get("max_bytes") is not None or act.get("maxBytes") is not None:
                    mem_payload["maxBytes"] = act.get("max_bytes", act.get("maxBytes"))
            mem_res = await send_command(mem_cmd, mem_payload)
            did_any_action = True
            return {"observation": f"{mem_cmd}: {jdump(mem_res)}"}

        if kind in ("recordvideochapter", "record_video_chapter"):
            ch_payload: Dict[str, Any] = {
                "title": act.get("title") if act.get("title") is not None else act.get("name", ""),
            }
            if act.get("timestamp_ms") is not None or act.get("timestampMs") is not None:
                ch_payload["timestampMs"] = act.get("timestampMs", act.get("timestamp_ms"))
            if act.get("category") is not None:
                ch_payload["category"] = act.get("category")
            if act.get("metadata") is not None:
                ch_payload["metadata"] = act.get("metadata")
            ch_res = await send_command("recordVideoChapter", ch_payload)
            did_any_action = True
            return {"observation": f"recordVideoChapter: {jdump(ch_res)}"}

        if kind in ("inspecttracezip", "inspect_trace_zip"):
            if private_task:
                print(f"{log_prefix} 🛡️ [PrivacyGate] Blocking '{kind}' (Decision 45 private_task).")
                return {
                    "observation": (
                        "Trace inspection is disabled during private/auth-marked tasks (Decision 45)."
                    )
                }
            tr_payload: Dict[str, Any] = {
                "tracePath": (
                    act.get("trace_path")
                    or act.get("tracePath")
                    or act.get("path")
                    or ""
                ),
            }
            flt = act.get("filter_type") or act.get("filterType") or act.get("filter")
            if flt is not None:
                tr_payload["filterType"] = flt
            if act.get("limit") is not None:
                tr_payload["limit"] = act.get("limit")
            tr_res = await send_command("inspectTraceZip", tr_payload)
            did_any_action = True
            return {"observation": f"inspectTraceZip: {jdump(tr_res)}"}

        if kind in (
            "summarizeheapsnapshot",
            "summarize_heap_snapshot",
            "diffheapsnapshots",
            "diff_heap_snapshots",
        ):
            if private_task:
                print(f"{log_prefix} 🛡️ [PrivacyGate] Blocking '{kind}' (Decision 45 private_task).")
                return {
                    "observation": (
                        "Heap analysis is disabled during private/auth-marked tasks (Decision 45)."
                    )
                }
            is_sum = kind in ("summarizeheapsnapshot", "summarize_heap_snapshot")
            heap_cmd = "summarizeHeapSnapshot" if is_sum else "diffHeapSnapshots"
            heap_payload: Dict[str, Any] = {}
            if is_sum:
                if act.get("snapshot") is not None:
                    heap_payload["snapshot"] = act.get("snapshot")
                else:
                    heap_payload["path"] = (
                        act.get("path")
                        or act.get("snapshot_path")
                        or act.get("snapshotPath")
                        or ""
                    )
            else:
                heap_payload["before"] = act.get("before") or act.get("before_path") or act.get("beforePath") or ""
                heap_payload["after"] = act.get("after") or act.get("after_path") or act.get("afterPath") or ""
            if act.get("top_n") is not None or act.get("topN") is not None:
                heap_payload["topN"] = act.get("topN", act.get("top_n"))
            heap_res = await send_command(heap_cmd, heap_payload)
            did_any_action = True
            return {"observation": f"{heap_cmd}: {jdump(heap_res)}"}

        if kind in ("runlighthouseaudit", "run_lighthouse_audit"):
            if private_task:
                print(f"{log_prefix} 🛡️ [PrivacyGate] Blocking '{kind}' (Decision 45 private_task).")
                return {
                    "observation": (
                        "Lighthouse audits are disabled during private/auth-marked tasks (Decision 45)."
                    )
                }
            lh_payload: Dict[str, Any] = {}
            if act.get("url") or act.get("target_url"):
                lh_payload["url"] = act.get("url") or act.get("target_url")
            if act.get("categories") is not None:
                lh_payload["categories"] = act.get("categories")
            if act.get("timeout_sec") is not None or act.get("timeoutSec") is not None:
                lh_payload["timeoutSec"] = act.get("timeoutSec", act.get("timeout_sec"))
            lh_res = await send_command("runLighthouseAudit", lh_payload)
            did_any_action = True
            return {"observation": f"runLighthouseAudit: {jdump(lh_res)}"}

        if kind == "request_help":
            msg = act.get("message") or act.get("reason") or "Human assistance requested"
            if not guided_mode:
                target_url = current_page_url or url
                norm_target_url = _normalize_url_for_guard(target_url)
                if (
                    norm_target_url
                    and actions_since_last_hitl == 0
                    and any(
                        _normalize_url_for_guard(str(item.get("url") or "")) == norm_target_url
                        for item in completed_interventions
                        if isinstance(item, dict)
                    )
                ):
                    print(
                        f"{log_prefix} 🛡️ [RequestHelpGuard] Blocking duplicate request_help "
                        f"on already-resolved URL: {target_url}"
                    )
                    return {
                        "observation": (
                            "Human intervention on this page is already resolved. "
                            "Do NOT call request_help again; inspect the current page and execute the next action or finish."
                        )
                    }

            print(f"\n{log_prefix} 🆘 [request_help] Requesting human assistance: '{msg}'")
            hitl_res = await send_command("request_help", {"message": msg, "reason": msg})
            print(f"{log_prefix} [HITL] Intervention response received")
            did_any_action = True
            if not guided_mode:
                is_observer_resolved = isinstance(hitl_res, dict) and (
                    hitl_res.get("action") == "observer_mode_complete"
                    or hitl_res.get("status") == "resolved"
                    or (
                        isinstance(hitl_res.get("click"), dict)
                        and hitl_res["click"].get("action") == "observer_mode_complete"
                    )
                )
                is_cancelled = isinstance(hitl_res, dict) and (
                    hitl_res.get("status") in ("cancelled", "aborted", "rejected")
                    or hitl_res.get("cancelled") is True
                )
                if not is_observer_resolved and not is_cancelled:
                    guidance_txt = ""
                    if isinstance(hitl_res, dict):
                        guidance_txt = str(
                            hitl_res.get("audio_transcription")
                            or hitl_res.get("observation")
                            or ""
                        ).strip()
                    completed_interventions.append({
                        "url": current_page_url or url,
                        "reason": str(msg),
                        "guidance": guidance_txt,
                        "resolved_actions": [],
                    })
                    actions_since_last_hitl = 0
            return hitl_res

        if kind == "done":
            summary = act.get("summary")
            # Only accept done without summary if we actually executed something.
            # If summary is provided (e.g. informational query), accept immediately.
            if not did_any_action and not summary:
                # Ignore premature done and let the loop continue.
                return
            result_payload: Dict[str, Any] = {
                "type": "task-complete",
                "taskId": task_id,
                "success": True,
                "action_history": session_action_history,
            }
            if summary:
                result_payload["result"] = summary
                session_extracted_data.setdefault("summary", summary)
                print(f"{log_prefix} 🎉 Informational query completed with summary: {summary}")
                # Auto-save extraction if requested in task_text or latest_transcription
                check_str = (task_text + " " + latest_transcription).lower()
                if any(w in check_str for w in ["excel", "word", "file", "extract"]):
                    save_payload = {
                        "name": "Extracted Summary",
                        "value": summary,
                        "extract_type": "text",
                        "url": url,
                    }
                    txt_path = "extracted_output.txt"
                    xlsx_path = "extracted_output.xlsx"
                    docx_path = "extracted_output.docx"
                    try:
                        _save_txt_extraction(txt_path, "new", save_payload)
                        _record_extracted_file(session_extracted_files, txt_path)
                        print(f"{log_prefix} 💾 Saved text summary to: {os.path.abspath(_resolve_extraction_filepath(txt_path))}")
                    except Exception as e_txt:
                        print(f"{log_prefix} ⚠️ Text save warning: {e_txt}")
                    try:
                        _save_excel_extraction(xlsx_path, "new", save_payload)
                        _record_extracted_file(session_extracted_files, xlsx_path)
                        print(f"{log_prefix} 💾 Saved Excel summary to: {os.path.abspath(_resolve_extraction_filepath(xlsx_path))}")
                    except Exception as e_xl:
                        print(f"{log_prefix} ⚠️ Excel save warning: {e_xl}")
                    try:
                        _save_word_extraction(docx_path, "new", save_payload)
                        _record_extracted_file(session_extracted_files, docx_path)
                        print(f"{log_prefix} 💾 Saved Word summary to: {os.path.abspath(_resolve_extraction_filepath(docx_path))}")
                    except Exception as e_doc:
                        print(f"{log_prefix} ⚠️ Word save warning: {e_doc}")
            _attach_extracted_artifacts(result_payload, session_extracted_files, session_extracted_data)
            try:
                vars_dict = session_vars.to_dict()
                if vars_dict:
                    session_vars.save()
                    result_payload["session_vars"] = vars_dict
            except Exception as var_done_err:
                print(f"{log_prefix} ⚠️ SessionVars done save warning: {var_done_err}")
            await send_json(result_payload)
            raise TaskDone()

        raise RuntimeError(f"Unsupported action: {act}")

    tried_recovery_urls = set()

    async def _try_learned_recovery(current_url: str) -> bool:
        """Preserve guided recovery; Freeform uses verified advice, not raw recorded actions."""
        if not guided_mode:
            return False
        if not current_url or current_url in tried_recovery_urls:
            return False
        tried_recovery_urls.add(current_url)
        try:
            from webai_playwright.hitl_memory_store import lookup_hitl_memory
            memories = lookup_hitl_memory(current_url, automation_id=options.get("automation_id"))
            if not memories:
                return False

            print(f"{log_prefix} 🧠 [HITL Learned Memory] Found {len(memories)} recovery memories for '{current_url}'. Applying Voice+DOM Self-Healing...")
            mem = memories[0]
            steps = mem.get("learned_steps_json") or []
            v_ctx = mem.get("voice_context") or ""
            if not steps:
                return False

            print(f"{log_prefix} 🗣️ User's taught instruction: '{v_ctx}'")
            for st in steps:
                norm_st = _normalize_history_step(st, url=current_url)
                await exec_action(norm_st)
            print(f"{log_prefix} ✅ Self-healed {len(steps)} steps from learned memory.")
            return True
        except TaskDone:
            raise
        except Exception as rec_err:
            print(f"{log_prefix} ⚠️ [HITL Memory Recovery Error]: {rec_err}")
            return False

    def _apply_freeform_hitl_resolution(
        hitl_payload: Dict[str, Any],
        active_url: str,
        reason: str,
        dom_context: str = "",
    ) -> None:
        """Checkpoint a pause without treating Resume as evidence of a successful recovery."""
        nonlocal candidate
        nonlocal latest_transcription, actions_since_last_hitl, system
        nonlocal failures, last_errors, repeat_action_count, last_action_sig, last_seen_url, post_hitl_active

        from webai_playwright.plugins.intervention_privacy import is_private
        private = hitl_payload.get('private') or is_private(reason)
        transcription = (hitl_payload.get("audio_transcription") or "").strip()
        if hitl_payload.get('private') or (private and any(c.isdigit() for c in transcription)):
            transcription = ''
        if not transcription or transcription.startswith("User completed actions"):
            transcription = "None"
        latest_transcription = transcription

        click_payload = hitl_payload.get("click")
        click_telemetry = click_payload.get("telemetry") if isinstance(click_payload, dict) else None
        raw_steps = hitl_payload.get("telemetry") or click_telemetry or []
        telemetry_steps = [] if private else [
            {'action': 'click', 'name': str(step.get('name', ''))[:80]}
            for step in raw_steps if isinstance(step, dict) and step.get('action') == 'click'
        ]
        candidate = None
        if not private and telemetry_steps and len(raw_steps) == len(telemetry_steps) and not is_private(str(raw_steps)):
            candidate = RecoveryCandidate.capture(active_url, current_full_aria_snapshot, ledger.goal, telemetry_steps, transcription)
            if (not candidate and not private_task and not is_private(transcription)
                    and re.fullmatch(r'(?i)(?:click|select|dismiss|close) [a-z ]{2,100}[.]?', transcription)):
                try:
                    record_domain_lesson(domain=normalize_domain(active_url), lesson=transcription, source='candidate')
                except (ValueError, OSError) as err:
                    print(f'{log_prefix} Candidate save skipped: {err}')

        checkpoint_url = current_page_url or active_url or ""
        guidance = "" if transcription == "None" else transcription
        completed_interventions.append({
            "url": checkpoint_url,
            "reason": reason,
            "guidance": guidance,
            "resolved_actions": list(telemetry_steps) if isinstance(telemetry_steps, list) else [],
        })
        actions_since_last_hitl = 0
        print(
            f"\n{log_prefix} ✅ [Post-HITL Checkpoint] Recorded intervention #{len(completed_interventions)} "
            f"at '{checkpoint_url}' (preserving task_text observations)."
        )
        system = build_system_prompt(task_text, expect, aria_snapshot_mode=aria_mode)
        failures = 0
        last_errors = []
        repeat_action_count = 0
        last_action_sig = None
        last_seen_url = None
        post_hitl_active = True

    try:
        start_msg = await recv_json()
        if start_msg.get("type") != "task-start":
            await send_json({
                "type": "task-complete",
                "taskId": start_msg.get("taskId", "unknown"),
                "success": False,
                "error": "Expected task-start first",
            })
            return

        task_id = start_msg.get("taskId") or start_msg.get("task_id") or "handoff_session"
        raw_task_text = start_msg.get("task", "")
        from webai_playwright.plugins.intervention_privacy import is_private
        ledger = TaskProgressLedger(raw_task_text or '')
        private_task = is_private(raw_task_text) or bool((start_msg.get('options') or {}).get('private_task'))
        if _env("TASK_NORMALIZATION", "1") == "1":
            task_text = normalize_task(raw_task_text)
            print("🧩 Normalized task:\n" + task_text)
        else:
            task_text = raw_task_text
        options = start_msg.get("options") or {}
        if isinstance(options, dict) and isinstance(options.get("session_vars"), dict):
            for sv_k, sv_v in options["session_vars"].items():
                if isinstance(sv_k, str) and sv_k.strip():
                    session_vars.set(sv_k.strip(), sv_v)
        task_hash = _task_hash(task_text)
        log_prefix = f"[task={_tid(task_id)} hash={task_hash}]"
        print(f"{log_prefix} ✅ task-start received")
        if options.get("recorded_steps"):
            try:
                rs_len = len(options.get("recorded_steps") or [])
            except Exception:
                rs_len = -1
            print(f"{log_prefix} 🎬 guided-mode recorded_steps_len={rs_len}")
        else:
            print(f"{log_prefix} 📝 freeform-mode (no recorded_steps in options)")

        if options.get("keep_alive") or options.get("from_skill"):
            print(f"{log_prefix} 🤝 [Handoff Engine] Autonomous continuation active for task: '{raw_task_text}'")


        expect = extract_success_expectations(task_text)
        if raw_task_text:
            expect["task_type"] = _infer_task_type(raw_task_text)
        print("🎯 Success expectations:", expect)
        primary_url = extract_primary_open_url(task_text)
        did_force_open = False

        runtime_settings = await asyncio.to_thread(fetch_runtime_settings)
        max_rounds = int(runtime_settings.get("max_llm_rounds") or _env("MAX_ROUNDS", "12"))
        max_actions_per_round = int(runtime_settings.get("max_actions_per_round") or _env("MAX_ACTIONS_PER_ROUND", "6"))
        max_failures = int(_env("MAX_FAILURES", "10"))
        MAX_CONSECUTIVE_FAILURES = int(runtime_settings.get("hitl_threshold") or _env("MAX_CONSECUTIVE_FAILURES", "2"))
        action_timeout_ms = int(runtime_settings.get("action_timeout_ms") or _env("ACTION_TIMEOUT_MS", "10000"))
        page_load_timeout_ms = int(runtime_settings.get("page_load_timeout_ms") or _env("PAGE_LOAD_TIMEOUT_MS", "30000"))
        pause_phrases = parse_pause_phrases(runtime_settings.get("hitl_pause_phrases"))
        consecutive_action_failures = 0

        replay_enabled = False  # cache/replay disabled by design
        record_enabled = False  # cache/record disabled by design
        replayed_this_task = False
        recorded_plan: List[Dict[str, Any]] = []

        system = build_system_prompt(task_text, expect)

        prev_url: Optional[str] = None
        prev_title: Optional[str] = None
        last_action_sig: Optional[str] = None
        repeat_action_count: int = 0
        last_seen_url: Optional[str] = None
        post_hitl_active: bool = False
        goto_visit_counts: Dict[str, int] = {}
        prev_tab_count: Optional[int] = None
        prev_tab_url: str = ""

        
        # -----------------------------
        # Guided mode (recommended): execute recorded_steps sequentially,
        # but allow the LLM to choose the best TARGET strategy (label/role/placeholder/text)
        # for each click/type step.
        # -----------------------------
        recorded_steps = options.get("recorded_steps") or []
        guided_mode = isinstance(recorded_steps, list) and len(recorded_steps) > 0

        if guided_mode:
            print(f"{log_prefix} ▶ Starting guided execution (no cache/replay).")

            # Build a stable system prompt once
            system = build_system_prompt(task_text, expect)

            async def plan_for_step(step: Dict[str, Any], url: str, title: str, elements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
                action = (step.get("action") or "").strip().lower()

                ctx = _compact_context(url, title, elements)

                if action == "click":
                    label = (step.get("name") or "").strip()
                    locators = step.get("locators") or []  # Get locators
                    
                    # NEW: Use fallback strategy if locators available
                    if locators:
                        # Sort locators by priority (same as type)
                        LOCATOR_PRIORITY = {
                            "test-id": 0, "id": 1, "name": 2, "href": 3,
                            "placeholder": 4, "alt": 5, "aria-label": 6, "title": 7,
                            "label": 8, "css": 9, "role": 10, "text": 11, "xpath": 12
                        }
                        sorted_locators = sorted(locators, key=lambda x: LOCATOR_PRIORITY.get(x.get("type"), 99))
                        
                        print(f"\n{log_prefix} 🔄 CLICK with fallback strategy:")
                        print(f"{log_prefix}    Target: '{label}'")
                        print(f"{log_prefix}    Trying {len(sorted_locators)} locators in priority order...")
                        
                        # Skip LLM entirely - send all locators to client for fallback
                        plan = [{
                            "action": "clickWithFallback",
                            "locators": sorted_locators
                        }]
                        return plan
                    
                    # OLD: No locators - use LLM (backward compatibility)
                    instruction = (
                        "You MUST execute the next recorded step EXACTLY.\n"
                        f"RECORDED STEP: click the element with VISIBLE TEXT '{label}'.\n"
                        "Return a JSON array with exactly ONE action: click.\n"
                        "Constraints:\n"
                        "- You MUST return exactly ONE click action targeting the intended element.\n"
                        "- For button/link text like '{label}', use by='text' (Example: {\"by\":\"text\",\"text\":\""+label+"\",\"exact\":false})\n"
                        "- Alternatively, use by='role' with name parameter (Example: {\"by\":\"role\",\"role\":\"button\",\"name\":\""+label+"\",\"exact\":false})\n"
                        "- ❌ NEVER use by='name' - it is NOT valid!\n"
                        "- DO NOT add scroll_page - Playwright auto-scrolls elements into view.\n"
                        "- DO NOT click any other element.\n"
                    )
                    sub_system = BASE_PROMPT + "\n\n" + ALLOWED_ACTIONS
                    user = instruction + "\n\n" + ctx
                    
                    # VERBOSE LOGGING
                    print(f"\n{log_prefix} 🤖 LLM PROMPT (CLICK):")
                    print(f"{log_prefix}    Target: '{label}'")
                    
                    out = await llm_plan_chat(sub_system, user, settings=runtime_settings)
                    
                    print(f"\n{log_prefix} 🤖 LLM RESPONSE:")
                    print(f"{log_prefix}    {out[:200]}...")
                    
                    plan = _extract_json_array(out)
                    print(f"{log_prefix} 📋 EXTRACTED PLAN: {plan}")
                    # filter out any non click/scroll
                    plan = [a for a in plan if (a.get("action") in ("scroll_page", "click"))]
                    return plan

                if action == "type":
                    field = (step.get("name") or "").strip()
                    value = (step.get("value") or "")
                    locators = step.get("locators") or []  # Get locators
                    
                    # NEW: Use fallback strategy if locators available
                    if locators:
                        # Sort locators by priority
                        LOCATOR_PRIORITY = {
                            "test-id": 0, "id": 1, "name": 2, "href": 3,
                            "placeholder": 4, "alt": 5, "aria-label": 6, "title": 7,
                            "label": 8, "css": 9, "role": 10, "text": 11, "xpath": 12
                        }
                        sorted_locators = sorted(locators, key=lambda x: LOCATOR_PRIORITY.get(x.get("type"), 99))
                        
                        print(f"\n{log_prefix} 🔄 TYPE with fallback strategy:")
                        print(f"{log_prefix}    Field: '{field}'")
                        print(f"{log_prefix}    Value: '{value}'")
                        print(f"{log_prefix}    Trying {len(sorted_locators)} locators in priority order...")
                        
                        # Skip LLM entirely - send all locators to client for fallback
                        plan = [{
                            "action": "typeWithFallback",
                            "locators": sorted_locators,
                            "text": value
                        }]
                        return plan
                    
                    # OLD: No locators - use LLM (backward compatibility)
                    instruction = (
                        "You MUST execute the next recorded step EXACTLY.\\n"
                        f"RECORDED STEP: type value '{value}' into the field labeled/name '{field}'.\\n"
                        "Return a JSON array of actions. Allowed: click, type.\\n"
                        "Constraints:\\n"
                        "- You MUST end with exactly ONE type action into the intended field.\\n"
                        "- Prefer by='placeholder' first (most forms use placeholder text).\\n"
                        "- If no placeholder, try by='label' or by='role' with name='textbox'.\\n"
                        "- You may add ONE click before type only if needed to focus the field.\\n"
                        "- DO NOT add scroll_page - Playwright auto-scrolls elements into view.\\n"
                        "- DO NOT type into the wrong field.\\n"
                    )
                    sub_system = BASE_PROMPT + "\n\n" + ALLOWED_ACTIONS
                    user = instruction + "\n\n" + ctx
                    
                    # VERBOSE LOGGING
                    print(f"\n{log_prefix} 🤖 LLM PROMPT (TYPE - no locators):")
                    print(f"{log_prefix}    Field: '{field}'")
                    print(f"{log_prefix}    Value: '{value}'")
                    print(f"{log_prefix}    Instruction: {instruction[:150]}...")
                    
                    out = await llm_plan_chat(sub_system, user, settings=runtime_settings)
                    
                    print(f"\n{log_prefix} 🤖 LLM RESPONSE:")
                    print(f"{log_prefix}    {out[:200]}...")
                    
                    plan = _extract_json_array(out)
                    print(f"{log_prefix} 📋 EXTRACTED PLAN: {plan}")
                    # filter out any non click/type/scroll
                    plan = [a for a in plan if (a.get("action") in ("scroll_page", "click", "type"))]
                    return plan

                return []

            # Execute each recorded step deterministically, using LLM only for click/type targeting
            for i, step in enumerate(recorded_steps, 1):
                st_action = (step.get("action") or "").strip().lower()
                print(f"{log_prefix} 🔹 Step {i}/{len(recorded_steps)}: {st_action} {step}")

                if st_action in ("open", "navigate"):
                    url_to = (step.get("url") or "").strip()
                    if not url_to:
                        raise RuntimeError(f"Recorded step missing url: {step}")
                    did_any_action = True
                    print(f"{log_prefix} 🌐 GOTO -> {url_to}")
                    await send_command("navigate", {"url": url_to})
                    try:
                        cur = await send_command("getCurrentUrl", {})
                        print(f"{log_prefix} ✅ LOADED -> {cur}")
                    except Exception:
                        pass
                    continue

                # Gather context for LLM targeting decisions
                url = await send_command("getCurrentUrl", {})
                title = await send_command("getTitle", {})
                elements = await send_command("getInteractiveElements", {}) or []

                if st_action in ("click", "type"):
                    planned = await plan_for_step(step, url, title, elements)
                    if not planned:
                        raise RuntimeError(f"LLM returned empty plan for step: {step}")

                    # Execute planned actions
                    for a in planned:
                        a = normalize_action(a)
                        try:
                            await exec_action(a)
                            consecutive_action_failures = 0
                        except TaskDone:
                            raise
                        except Exception as e:
                            consecutive_action_failures += 1
                            failures += 1
                            last_errors.append(str(e))

                            if consecutive_action_failures >= 1:
                                if await _try_learned_recovery(url):
                                    consecutive_action_failures = 0
                                    failures = 0
                                    break

                            if consecutive_action_failures >= MAX_CONSECUTIVE_FAILURES:
                                print(f"{log_prefix} 🚨 [HITL] Consecutive action failures ({consecutive_action_failures}) threshold reached in guided mode. Requesting human intervention...")
                                try:
                                    hitl_res = await send_command("request_human_intervention", {
                                        "reason": "consecutive_action_failures",
                                        "last_error": str(e)
                                    })
                                    print(f"{log_prefix} [HITL] Intervention response received")
                                    consecutive_action_failures = 0
                                   
                                    if isinstance(hitl_res, dict):
                                        click_info = hitl_res.get("click", {})
                                        voice_info = hitl_res.get("audio_transcription", "")
                                        latest_transcription = voice_info
                                        telemetry_steps = hitl_res.get("telemetry") or click_info.get("telemetry") or []

                                        for t_step in telemetry_steps:
                                            norm_step = _normalize_history_step(t_step, url=url)
                                            session_action_history.append(norm_step)
                                            if options.get("automation_id") and norm_step.get("locators"):
                                                try:
                                                    _writeback_healed_step(options.get("automation_id"), step_idx, norm_step["locators"])
                                                except Exception as wb_err:
                                                    print(f"{log_prefix} [HITL Writeback Warning]: {wb_err}")

                                        try:
                                            from webai_playwright.hitl_memory_store import save_hitl_memory
                                            save_hitl_memory(
                                                url=url,
                                                voice_context=voice_info,
                                                learned_steps=telemetry_steps,
                                                dom_excerpt=context[:2000] if 'context' in locals() else "",
                                                blocker_context=str(last_errors[-1:]) if last_errors else "",
                                                automation_id=options.get("automation_id")
                                            )
                                        except Exception as mem_err:
                                            print(f"{log_prefix} [HITL Memory Save Warning]: {mem_err}")
                                        try:
                                            lesson_summary = extract_lesson_from_rescue(
                                                blocker_context=str(last_errors[-1:]) if last_errors else "",
                                                voice_context=voice_info,
                                                learned_steps=telemetry_steps,
                                            )
                                            record_domain_lesson(
                                                domain=normalize_domain(url),
                                                lesson=lesson_summary,
                                                evidence=str(click_info.get("targetTag") or url),
                                                source="hitl",
                                            )
                                        except Exception as exp_err:
                                            print(f"{log_prefix} [Experience Store Warning]: {exp_err}")
                                        
                                        # --- START HITL STATE & PROMPT RESET FIX ---
                                        task_text += (
                                            f"\n\n[HUMAN INTERVENTION COMPLETE]: The user successfully resolved the blocker by acting on '{click_info.get('targetTag')}'. "
                                            f"(Voice instruction: '{voice_info}'). "
                                            f"\nCRITICAL RESTRICTION: The page state has changed. DO NOT repeat the user's action or coordinates. "
                                            f"You must evaluate the new visible DOM elements below and plan the NEXT logical step."
                                        )
                                        system = build_system_prompt(task_text, expect)
                                        repeat_action_count = 0
                                        last_action_sig = None
                                        last_seen_url = None
                                        post_hitl_active = True
                                        break # This break safely flushes the remaining stale actions in the current plan queue
                                        # --- END HITL FIX ---

                                except Exception as hitl_err:
                                    print(f"{log_prefix} ⚠️ [HITL] Human intervention handler error: {hitl_err}")

                    continue

                if st_action == "verify_text":
                    txt = (step.get("value") or "").strip()
                    if not txt:
                        raise RuntimeError(f"verify_text missing value: {step}")
                    print(f"{log_prefix} ✅ VERIFY_TEXT -> '{txt}'")
                    await send_command("waitForText", {"text": txt, "timeoutMs": 10000})
                    continue

                if st_action == "verify_visible":
                    txt = (step.get("value") or "").strip()
                    if not txt:
                        raise RuntimeError(f"verify_visible missing value: {step}")
                    print(f"{log_prefix} ✅ VERIFY_ELEMENT(text) -> '{txt}'")
                    await send_command("waitForText", {"text": txt, "timeoutMs": 10000})
                    continue

                if st_action == "extract":
                    # NEW: Handle extract actions during playback
                    await exec_action(step)
                    continue

                if st_action == "extract_table":
                    # NEW: Phase 8.3 - Handle table extraction during playback
                    await exec_action(step)
                    continue

                if st_action == "wait":
                    # NEW: Handle wait actions during playback
                    await exec_action(step)
                    continue

                print(f"{log_prefix} ⚠️ Skipping unknown recorded step: {step}")

            # After all recorded steps, complete task
            print(f"{log_prefix} 🎉 TASK COMPLETE (guided) success=True did_any_action={did_any_action}")
            guided_complete: Dict[str, Any] = {
                "type": "task-complete",
                "taskId": task_id,
                "success": True,
                "action_history": session_action_history,
            }
            _attach_extracted_artifacts(guided_complete, session_extracted_files, session_extracted_data)
            await send_json(guided_complete)
            return
        aria_mode = is_aria_snapshot_mode(options)
        aria_max_chars = _resolve_aria_snapshot_max_chars(options)
        used_start_aria_snapshot = False
        if aria_mode:
            system = build_system_prompt(task_text, expect, aria_snapshot_mode=True)
            print(f"{log_prefix} 🌳 [aria_snapshot] Freeform aria_snapshot mode enabled (max_chars={aria_max_chars})")

        force_fresh_snapshot = False
        for round_idx in range(max_rounds):
            current_aria_ref_map.clear()
            if force_fresh_snapshot:
                print(f"{log_prefix} 🔄 [force_fresh_snapshot] Bypassing cached DOM; forcing fresh getDOMSnapshot...")
                try:
                    await send_command("getDOMSnapshot", {})
                except Exception as snap_err:
                    print(f"{log_prefix} ⚠️ getDOMSnapshot refresh warning: {snap_err}")
                force_fresh_snapshot = False

            url = await send_command("getCurrentUrl", {})
            if isinstance(url, str) and url.strip():
                current_page_url = url.strip()
            # ✅ Safety-net: ensure we are on the main URL before asking the model to "act"
            if primary_url and not did_force_open and round_idx == 0:
                if (not url) or (url == "about:blank") or (not url.startswith(primary_url)):
                    print(f"🧭 Forcing initial navigation to primary URL: {primary_url} (current: {url})")
                    await send_command("navigate", {"url": primary_url})
                    current_page_url = primary_url
                    session_action_history.append(_normalize_history_step({"action": "goto", "url": primary_url}))
                    did_force_open = True
                    continue

            if (private_task and not completed_interventions and
                    url and url != "about:blank" and
                    matches_pause_phrase(raw_task_text, pause_phrases)):
                pause = await send_command('request_help', {'private': True, 'message': 'Complete manual sign-in, then Resume AI.'})
                if not isinstance(pause, dict) or pause.get('status') != 'resolved' or pause.get('cancelled'):
                    await send_json({'type': 'task-complete', 'taskId': task_id, 'success': False,
                                     'error': 'Manual sign-in was not confirmed.'})
                    return
                _apply_freeform_hitl_resolution({'private': True}, active_url=url, reason='Manual login pause completed')
                did_any_action = True
                continue

            title = await send_command("getTitle", {})
            elements = await send_command("getInteractiveElements", {}) or []
            active_tabs_line = ""
            if not guided_mode:
                try:
                    tab_info = await send_command("tabList", {})
                    if isinstance(tab_info, dict) and isinstance(tab_info.get("count"), int):
                        curr_tab_count = int(tab_info["count"])
                        active_tabs_line = f"ACTIVE TABS: {curr_tab_count} | CURRENT URL: {url}"
                        tab_change = detect_tab_change(prev_tab_count, prev_tab_url, curr_tab_count, url)
                        if tab_change and did_any_action:
                            task_text += f"\n\nObservation: {tab_change}"
                            print(f"{log_prefix} 📌 Tab observation: {tab_change}")
                        prev_tab_count = curr_tab_count
                        prev_tab_url = url
                except Exception as tab_err:
                    print(f"{log_prefix} ⚠️ [TabContext] tabList unavailable: {tab_err}")
                    prev_tab_count = None
            if aria_mode:
                raw_aria_snapshot: Any = None
                if isinstance(options, dict) and options.get("aria_snapshot") is not None:
                    raw_aria_snapshot = options.get("aria_snapshot")
                elif (
                    not used_start_aria_snapshot
                    and not did_force_open
                    and not did_any_action
                    and isinstance(start_msg.get("snapshot"), dict)
                ):
                    snap_obj = start_msg["snapshot"]
                    if "aria_snapshot" in snap_obj:
                        raw_aria_snapshot = snap_obj.get("aria_snapshot")
                    elif "ariaSnapshot" in snap_obj:
                        raw_aria_snapshot = snap_obj.get("ariaSnapshot")
                    used_start_aria_snapshot = True

                if raw_aria_snapshot is None or (isinstance(raw_aria_snapshot, str) and not raw_aria_snapshot.strip()):
                    raw_aria_snapshot = None
                    try:
                        native_aria_res = await send_command("getAriaSnapshot", {"timeoutMs": 5000})
                        raw_aria_snapshot = _unwrap_aria_command_result(native_aria_res)
                    except Exception as aria_rpc_err:
                        print(f"{log_prefix} ⚠️ [aria_snapshot] Native getAriaSnapshot warning, falling back to executeScript: {aria_rpc_err}")
                        raw_aria_snapshot = None

                if raw_aria_snapshot is None:
                    try:
                        aria_res = await send_command("executeScript", {"script": _JS_ARIA_SNAPSHOT_SCRIPT})
                        raw_aria_snapshot = _unwrap_aria_command_result(aria_res)
                    except Exception as aria_err:
                        print(f"{log_prefix} ⚠️ [aria_snapshot] Live capture warning, falling back to interactive elements: {aria_err}")
                        raw_aria_snapshot = None

                if raw_aria_snapshot is not None:
                    try:
                        annotated_full, _ = annotate_aria_snapshot_refs(raw_aria_snapshot)
                        current_full_aria_snapshot = (
                            annotated_full
                            if isinstance(annotated_full, str)
                            else json.dumps(annotated_full, ensure_ascii=False, indent=2)
                        )
                    except Exception:
                        current_full_aria_snapshot = str(raw_aria_snapshot)
                else:
                    current_full_aria_snapshot = ""

                context = build_aria_freeform_context(
                    url,
                    title,
                    elements,
                    raw_aria_snapshot,
                    max_chars=aria_max_chars,
                    ref_map_out=current_aria_ref_map,
                )
            else:
                current_full_aria_snapshot = ""
                context = _compact_context(url, title, elements)

            ledger.observe(url or '', current_full_aria_snapshot or context, title)
            if candidate is not None:
                if candidate.verify(url, current_full_aria_snapshot, ledger.goal):
                    try:
                        record_domain_lesson(domain=normalize_domain(url), lesson=ADVICE,
                                             evidence='overlay removed; result links remain', source='verified_search_dismissal')
                    except (ValueError, OSError) as err:
                        print(f'{log_prefix} Advisory save skipped: {err}')
                candidate = None
            strict = plan_requires_strict_success(task_text)
            url_ok = url_meets_expectations(url, expect.get("expected_url_substrings", []))
            text_ok = await verify_texts(send_command, expect.get("expected_texts", []))

            progress_ok = _has_progress(prev_url, prev_title, url, title)
            prev_url, prev_title = url, title


            explicit_verify = bool(expect.get("expected_url_substrings") or expect.get("expected_texts"))
            
            # Only allow early success if:
            # - user explicitly asked verification (Verify ... lines present)
            # - and we actually executed actions
            if not ledger.query and strict and explicit_verify and did_any_action and (url_ok or text_ok):
                early_complete: Dict[str, Any] = {
                    "type": "task-complete",
                    "taskId": task_id,
                    "success": True,
                    "action_history": session_action_history,
                }
                _attach_extracted_artifacts(early_complete, session_extracted_files, session_extracted_data)
                await send_json(early_complete)
                return


            # ---- LLM planning (single round for simplicity) ----
            is_informational = (expect.get("task_type") == "informational")
            voice_indicates_reading = any(
                k in (latest_transcription or "").lower()
                for k in ["listed", "read", "extract", "page itself", "courses", "here"]
            )
            should_include_dom_text = (
                is_informational
                or (post_hitl_active and voice_indicates_reading)
                or (repeat_action_count >= 1)
            )

            pruned_dom = ""
            if should_include_dom_text:
                try:
                    js_clean_text = """
                    (() => {
                        try {
                            const clone = (document.body || document.documentElement).cloneNode(true);
                            clone.querySelectorAll('header, nav, footer, aside, script, style, noscript, svg, iframe, #webai-hitl-observer-panel').forEach(el => el.remove());
                            return (clone.innerText || clone.textContent || '').replace(/\\r?\\n[ \\t]*/g, '\\n').replace(/\\n{3,}/g, '\\n\\n').trim();
                        } catch (e) {
                            return '';
                        }
                    })()
                    """
                    clean_res = await send_command("executeScript", {"script": js_clean_text})
                    if isinstance(clean_res, dict):
                        pruned_dom = clean_res.get("result") or clean_res.get("value") or ""
                    elif isinstance(clean_res, str):
                        pruned_dom = clean_res
                    if pruned_dom and len(pruned_dom) > 12000:
                        pruned_dom = pruned_dom[:12000] + "\n... [truncated]"
                except Exception as clean_err:
                    print(f"{log_prefix} ⚠️ executeScript clean text extraction warning: {clean_err}")

                if not pruned_dom:
                    try:
                        raw_dom = await send_command("getDOMSnapshot", {})
                        html_str = (
                            raw_dom.get("dom") or raw_dom.get("html") or str(raw_dom)
                            if isinstance(raw_dom, dict)
                            else str(raw_dom or "")
                        )
                        pruned_dom = _prune_dom_snapshot(html_str, max_chars=12000)
                    except Exception as snap_text_err:
                        print(f"{log_prefix} ⚠️ getDOMSnapshot text extraction warning: {snap_text_err}")

            domain_lessons_block = ""
            try:
                domain_lessons = [row for row in load_domain_lessons(url, max_lessons=100)
                                  if eligible_lesson(row, ledger.goal, current_full_aria_snapshot)][:5]
                if domain_lessons:
                    formatted_lessons = []
                    for dl in domain_lessons:
                        if isinstance(dl, dict):
                            l_txt = str(dl.get("lesson") or "").strip()
                        else:
                            l_txt = str(dl).strip()
                        if l_txt:
                            formatted_lessons.append(f"- {l_txt}")
                    if formatted_lessons:
                        domain_lessons_block = (
                            f"\n\nDOMAIN LESSONS ({normalize_domain(url)}):\n"
                            + "\n".join(formatted_lessons)
                        )
            except Exception as dl_err:
                print(f"{log_prefix} ⚠️ [Experience Store] Lesson lookup warning: {dl_err}")

            wrapped_context = wrap_untrusted_page_data(
                context,
                label="aria_snapshot" if aria_mode else "dom_context",
            )
            wrapped_pruned_dom = (
                wrap_untrusted_page_data(pruned_dom, label="visible_page_text")
                if pruned_dom
                else ""
            )

            completed_interventions_block = _format_completed_interventions(completed_interventions)

            if options.get("keep_alive") or options.get("from_skill"):
                user_prompt = _build_spatial_prompt(task_text, url, title, elements)
                if active_tabs_line:
                    user_prompt += f"\n\n{active_tabs_line}"
                user_prompt += f"\n\n{wrapped_context}"
                if domain_lessons_block:
                    user_prompt += domain_lessons_block
                if completed_interventions_block:
                    user_prompt += f"\n\n{completed_interventions_block}"
                if wrapped_pruned_dom:
                    user_prompt += (
                        f"\n\nCRITICAL: The readable body text of the page is provided below in VISIBLE PAGE TEXT / CONTENT. "
                        f"If the requested information (e.g. course list, schedule, details) is visible in the page text, "
                        f"do NOT output scroll_page! Immediately return [\"action\": \"done\", \"summary\": \"<extracted information or answer>\"].\n\n"
                        f"VISIBLE PAGE TEXT / CONTENT:\n{wrapped_pruned_dom}"
                    )
            else:
                if ledger.query:
                    prompt_header = system + '\nUse the CURRENT SUBGOAL below, not completed steps in the original task.'
                elif is_informational or (post_hitl_active and voice_indicates_reading):
                    prompt_header = (
                        system
                        + "\n\nSUBGOAL: INFORMATIONAL / POST-HITL EXECUTION\n"
                        + "CRITICAL: The readable body text of the page is already provided below in VISIBLE PAGE TEXT / CONTENT. "
                        + "Do NOT output scroll_page! Read the text below, extract the requested list/information, "
                        + "and immediately return [{\"action\": \"done\", \"summary\": \"<extracted information or answer>\"}]. "
                        + "If the user requested saving to Excel, Word, or a local folder, do NOT output disclaimers about file access—the system automatically converts and saves your summary to Excel and Word in the user's requested folder. "

                        + "You do NOT need to click or scroll if the answer is already visible."
                    )
                else:
                    prompt_header = build_subgoal_prompt("act", system)

                user_prompt = prompt_header + "\n\n" + wrapped_context
                if active_tabs_line:
                    user_prompt += f"\n\n{active_tabs_line}"
                if domain_lessons_block:
                    user_prompt += domain_lessons_block
                if completed_interventions_block:
                    user_prompt += f"\n\n{completed_interventions_block}"
                if wrapped_pruned_dom:
                    user_prompt += f"\n\nVISIBLE PAGE TEXT / CONTENT:\n{wrapped_pruned_dom}"
                user_prompt += "\n\nTASK:\n" + task_text

            user_prompt += ledger.prompt()
            snap_b64 = None
            if not private_task and isinstance(start_msg.get("snapshot"), dict):
                if round_idx == 0:
                    snap_b64 = start_msg["snapshot"].get("screenshot")
                elif start_msg['snapshot'].get('screenshot'):
                    try:
                        current_image = await send_command('takePageScreenshot', {'fullPage': False})
                        if isinstance(current_image, dict):
                            snap_b64 = current_image.get('base64')
                    except RuntimeError:
                        print(f'{log_prefix} Current screenshot unavailable; using page context only')

            llm_out = await llm_plan_chat(system, user_prompt, screenshot_base64=snap_b64, settings=runtime_settings)
            print(f"{log_prefix} 🤖 Raw LLM Output: {llm_out}")

            plan = []
            try:
                parsed = json.loads(llm_out.strip().replace("```json", "").replace("```", ""))
                if isinstance(parsed, list):
                    plan = parsed
                elif isinstance(parsed, dict):
                    if "plan" in parsed and isinstance(parsed["plan"], list):
                        plan = parsed["plan"]
                    elif "action" in parsed:
                        plan = [parsed]
                    elif "x" in parsed and "y" in parsed:
                        plan = [{"action": "clickLocation", "x": parsed["x"], "y": parsed["y"]}]
            except Exception:
                coords = _extract_coords(llm_out)
                if coords:
                    plan = [{"action": "clickLocation", "x": coords["x"], "y": coords["y"]}]
                else:
                    try:
                        plan = _extract_json_array(llm_out)
                    except Exception:
                        plan = []

            if record_enabled:
                recorded_plan.extend(plan)

            print("📋 plan:", plan)

            # Anti-scroll interceptor: If user intervened or task is informational and transcription indicates reading/extraction,
            # intercept pointless scroll_page if body text was already provided in pruned_dom
            if not ledger.query and (post_hitl_active or is_informational) and voice_indicates_reading and pruned_dom:
                if plan and any(p.get("action") == "scroll_page" or p.get("kind") == "scroll_page" for p in plan):
                    print(f"{log_prefix} 🛑 Intercepted redundant scroll_page after HITL handoff. Re-prompting LLM to extract directly from VISIBLE PAGE TEXT...")
                    extract_prompt = (
                        f"You previously output a scroll_page action, but the entire page text is ALREADY provided below. "
                        f"Do NOT scroll. Extract the complete requested details (e.g., courses / information) from the text below "
                        f"and output JSON: [{{\"action\": \"done\", \"summary\": \"<extracted details>\"}}]\n\n"
                        f"PAGE TEXT:\n{pruned_dom}"
                    )
                    extract_out = await llm_plan_chat(system, extract_prompt, settings=runtime_settings)
                    try:
                        parsed_extract = json.loads(extract_out.strip().replace("```json", "").replace("```", ""))
                        if isinstance(parsed_extract, list) and parsed_extract:
                            plan = parsed_extract
                        elif isinstance(parsed_extract, dict):
                            plan = [parsed_extract]
                    except Exception:
                        plan = [{"action": "done", "summary": pruned_dom[:4000]}]

            # Do not let repeated completed searches enter generic recovery or replay.
            if ledger.query and plan and ledger.reject(normalize_action(plan[0])):
                print(f'{log_prefix} [Progress] {ledger.goal}: {ledger.feedback}')
                if ledger.repeats >= 3:
                    await send_json({'type': 'task-complete', 'taskId': task_id, 'success': False,
                                     'error': f'No progress at {ledger.goal}: {ledger.feedback}'})
                    return
                continue
            # Circuit Breaker: Detect repetitive non-navigating actions and trigger proactive HITL
            if plan:
                first_act = plan[0]
                current_sig = _make_action_sig(first_act)
                current_url = url

                if current_sig and current_sig == last_action_sig and current_url == last_seen_url:
                    repeat_action_count += 1
                    print(f"{log_prefix} ⚠️ [CircuitBreaker] Duplicate action detected: {current_sig} at {current_url} (repeat_action_count={repeat_action_count})")
                else:
                    repeat_action_count = 0
                    last_action_sig = current_sig
                    last_seen_url = current_url

                if repeat_action_count >= 1:
                    if await _try_learned_recovery(url):
                        repeat_action_count = 0
                        last_action_sig = None
                        continue

                if repeat_action_count >= 2:
                    print(f"{log_prefix} 🚨 [CircuitBreaker] Stuck action loop detected ({repeat_action_count} identical non-navigating actions). Overwriting plan with proactive HITL request_help...")
                    plan = [{
                        "action": "request_help",
                        "message": "I clicked this multiple times without navigation. Please click the desired option directly on screen, then click Resume AI."
                    }]

            actions_attempted += len(plan)

            for a in plan[:max_actions_per_round]:
                a = normalize_action(a)
                if isinstance(a, dict) and session_vars.to_dict():
                    for sv_field in ("text", "value", "url"):
                        if isinstance(a.get(sv_field), str) and "{{" in a[sv_field]:
                            a[sv_field] = session_vars.substitute_template(a[sv_field])
                if ledger.reject(a):
                    break
                if not (isinstance(options, dict) and options.get("allow_destructive") is True):
                    destructive, d_reason = is_destructive_action(a)
                    explicit_block = isinstance(options, dict) and options.get("allow_destructive") is False
                    kw_match = re.search(r"'([^']+)'", d_reason or "")
                    kw_authorized = bool(
                        kw_match
                        and re.search(
                            rf"(?<![a-z0-9]){re.escape(kw_match.group(1))}(?![a-z0-9])",
                            raw_task_text or "",
                            re.IGNORECASE,
                        )
                    )
                    if destructive and (explicit_block or not kw_authorized):
                        confirm_msg = (
                            f"Destructive action detected ({d_reason}). "
                            f"Confirm executing {a.get('action', 'action')} or take over manually."
                        )
                        print(f"{log_prefix} 🛡️ [Guardrail] {confirm_msg}")
                        a = {"action": "request_help", "message": confirm_msg, "reason": d_reason}
                try:
                    res = await exec_action(a)
                    consecutive_action_failures = 0
                    if ledger.query and a.get('action') in ('extract', 'extract_text'):
                        default_name = 'extracted_value' if a['action'] == 'extract' else 'extracted_text'
                        ledger.extracted(str(session_extracted_data.get(a.get('name') or default_name, '')))
                    if ledger.query and a.get('action') in ('click', 'clickLocation', 'goto', 'press_key'):
                        # The next action must be grounded in the new page, not stale refs.
                        break
                    if isinstance(res, dict) and "observation" in res:
                        obs_msg = res["observation"]
                        print(f"{log_prefix} 📌 Context observation: {obs_msg}")
                        task_text += f"\n\nObservation: {obs_msg}"

                    if isinstance(res, dict) and (
                        res.get("action") == "observer_mode_complete"
                        or res.get("status") == "resolved"
                        or (isinstance(res.get("click"), dict) and res["click"].get("action") == "observer_mode_complete")
                    ):
                        help_reason = str(a.get("reason") or a.get("message") or "request_help").strip()
                        _apply_freeform_hitl_resolution(
                            res,
                            active_url=url,
                            reason=help_reason,
                            dom_context=context if "context" in locals() else "",
                        )
                        break
                except TaskDone:
                    raise
                except Exception as e:
                    consecutive_action_failures += 1
                    failures += 1
                    last_errors.append(str(e))
                    force_fresh_snapshot = True
                    print(f"{log_prefix} ⚠️ Action execution failed: {e}. Set force_fresh_snapshot=True (consecutive_failures={consecutive_action_failures})")

                    if consecutive_action_failures >= 1:
                        if await _try_learned_recovery(url):
                            consecutive_action_failures = 0
                            failures = 0
                            break

                    if consecutive_action_failures >= MAX_CONSECUTIVE_FAILURES:
                        print(f"{log_prefix} 🚨 [HITL] Consecutive action failures ({consecutive_action_failures}) threshold reached. Requesting human intervention...")
                        try:
                            hitl_message = f"I am stuck. My last action failed multiple times with error: {str(e)}. Please click the correct element on the screen or provide guidance, then click Resume AI."
                            hitl_res = await send_command("request_human_intervention", {
                                "reason": "consecutive_action_failures",
                                "message": hitl_message,
                                "last_error": str(e)
                            })
                            print(f"{log_prefix} [HITL] Intervention response received")
                            consecutive_action_failures = 0

                            if isinstance(hitl_res, dict):
                                _apply_freeform_hitl_resolution(
                                    hitl_res,
                                    active_url=url,
                                    reason="consecutive_action_failures",
                                    dom_context=context if "context" in locals() else "",
                                )
                                break # Safely flushes remaining stale actions in current plan
                            elif hitl_res:
                                _apply_freeform_hitl_resolution(
                                    {},
                                    active_url=url,
                                    reason="consecutive_action_failures",
                                    dom_context=context if "context" in locals() else "",
                                )
                                break
                        except Exception as hitl_err:
                            print(f"{log_prefix} ⚠️ [HITL] Human intervention handler error: {hitl_err}")

                    if failures >= max_failures:
                        await send_json({
                            "type": "task-complete",
                            "taskId": task_id,
                            "success": False,
                            "error": f"Too many failures. Last error: {e}",
                        })
                        return
                    print(f"{log_prefix} 🛑 [Short-Circuit] Action failed in batched plan. Discarding remaining {len(plan) - (plan.index(a) + 1 if a in plan else 0)} plan action(s).")
                    break

            if record_enabled and plan:
                cache_put_plan(url, task_text, recorded_plan)

        await send_json({
            "type": "task-complete",
            "taskId": task_id,
            "success": False,
            "error": f"Max rounds reached.\n{_format_last_errors(last_errors)}",
        })
    
    except TaskDone:
        return

    except (websockets.exceptions.ConnectionClosed, websockets.exceptions.ConnectionClosedError, websockets.exceptions.ConnectionClosedOK):
        print(f"{log_prefix} ℹ️ Client disconnected.")
        return

    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        print(f"{log_prefix} ❌ [handle_client EXCEPTION] {e}\n{tb}", flush=True)
        await send_json({
            "type": "task-complete",
            "taskId": task_id or "unknown",
            "success": False,
            "error": str(e),
            "traceback": tb,
        })
        raise


class _EmptyProbeNoiseFilter(logging.Filter):
    """
    Downgrade 'opening handshake failed' tracebacks caused by bare TCP probes.

    Health checks and port monitors (e.g. a raw ``socket.create_connection``
    probe) open a TCP connection to the WebSocket server and close it without
    sending any bytes. The websockets library has no hook for connections that
    die before the HTTP request is parsed, so it logs an ERROR with a full
    traceback (EOFError: stream ends after 0 bytes -> InvalidMessage), flooding
    the terminal. These records are downgraded to DEBUG so they stay available
    when debugging but no longer spam the console. Genuine handshake failures
    (malformed requests, invalid headers) still surface at ERROR level.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.getMessage() != "opening handshake failed":
            return True
        exc: Optional[BaseException] = record.exc_info[1] if record.exc_info else None
        while exc is not None:
            if isinstance(exc, EOFError) and "0 bytes" in str(exc):
                # Empty probe: connection closed before any data was sent.
                record.levelno = logging.DEBUG
                record.levelname = logging.getLevelName(logging.DEBUG)
                return True
            exc = exc.__cause__
        return True


def _http_health_response(connection: Any, request: Any) -> Any:
    """
    Answer plain HTTP requests cleanly instead of failing the WS handshake.

    Registered as ``process_request`` for ``websockets.serve``. Health checks
    (dashboard ``_probe_ws``, browser visits, curl) send a normal HTTP GET
    without WebSocket upgrade headers; by default the library rejects these
    with ``InvalidUpgrade`` and logs an ERROR traceback. Returning an HTTP
    response here makes the exchange clean and log-free. Genuine WebSocket
    upgrade requests return ``None`` so the normal handshake proceeds.
    """
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return None  # genuine WebSocket client: continue the handshake
    return connection.protocol.reject(
        http.HTTPStatus.OK,
        "WebAI AI server is running. Connect with a WebSocket client at /api.\n",
    )


async def main():
    """
    Entrypoint for the Local WebAI Server.
    
    Starts a WebSocket server that listens for connections from the 
    Playwright Browser Client. Initializes server configuration from 
    environment variables and sets up the event loop.
    """
    host = _env("HOST", "localhost")
    port = int(_env("PORT", "8765"))
    path = _env("WS_PATH", "/api")

    print("✅ Local AI WebSocket server (LLM): ws://localhost:8765/api")
    ollama_url = _env('OLLAMA_URL', 'http://localhost:11434/api/chat')
    print(f"   Using Ollama: {ollama_url} | model: {_env('OLLAMA_MODEL', 'hermes3')}")
    print(f"   Replay: {_env('REPLAY_ENABLED', '1')} Record: {_env('RECORD_ENABLED', '1')} Cache: plan_cache.json")
    print("   🔄 FALLBACK STRATEGY ENABLED (v2.0)  ← CODE UPDATED!")  # NEW: Verify code loaded

    async def handler(ws):
        req_path = get_request_path(ws)
        if not req_path.startswith(path):
            await ws.close()
            return
        await handle_client(ws)

    # Silence bare TCP probe noise (health checks that connect and close
    # without sending data) while keeping genuine handshake errors visible.
    logging.getLogger("websockets.server").addFilter(_EmptyProbeNoiseFilter())

    # IMPORTANT: max_size=None removes the 1MB limit that caused 1009 errors.
    async with websockets.serve(
        handler,
        host,
        port,
        max_size=None,      # <-- FIX
        max_queue=32,
        ping_interval=20,
        ping_timeout=60,
        process_request=_http_health_response,  # clean 200 for HTTP health checks
    ):
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
