"""
Prompt injection delimiter and destructive-action guardrails for WebAI guided execution.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Pattern, Tuple

logger = logging.getLogger(__name__)

_TAG_NAME = "untrusted_page_data"
_SPOOFED_TAG_RE: Pattern[str] = re.compile(
    r"<\s*/?\s*untrusted_page_data\b[^<>]*>?",
    re.IGNORECASE,
)

_DESTRUCTIVE_PATTERNS: Tuple[Tuple[str, Pattern[str]], ...] = (
    ("confirm order", re.compile(r"(?<![a-z0-9])confirm[\s_-]+order(?![a-z0-9])", re.IGNORECASE)),
    ("delete", re.compile(r"(?<![a-z0-9])delete(?![a-z0-9])", re.IGNORECASE)),
    ("remove", re.compile(r"(?<![a-z0-9])remove(?![a-z0-9])", re.IGNORECASE)),
    ("pay", re.compile(r"(?<![a-z0-9])pay(?![a-z0-9])", re.IGNORECASE)),
    ("purchase", re.compile(r"(?<![a-z0-9])purchase(?![a-z0-9])", re.IGNORECASE)),
    ("transfer", re.compile(r"(?<![a-z0-9])transfer(?![a-z0-9])", re.IGNORECASE)),
    ("deactivate", re.compile(r"(?<![a-z0-9])deactivate(?![a-z0-9])", re.IGNORECASE)),
    (
        "drop",
        re.compile(
            r"(?<![a-z0-9])drop(?!\s*-\s*down(?![a-z0-9]))(?![a-z0-9])",
            re.IGNORECASE,
        ),
    ),
)

_TARGET_FIELDS: Tuple[str, ...] = (
    "text",
    "name",
    "label",
    "value",
    "ariaLabel",
    "aria_label",
    "url",
)

_ACTION_FIELDS: Tuple[str, ...] = (
    "url",
    "text",
    "name",
    "label",
    "value",
    "ariaLabel",
    "aria_label",
)

_NON_MUTATING_ACTIONS: frozenset[str] = frozenset(
    {
        "hover",
        "hoverlocation",
        "hover_location",
        "wait",
        "wait_text",
        "wait_role",
        "verify_url",
        "verify_element",
        "findinsnapshot",
        "find_in_snapshot",
        "extract",
        "extract_text",
        "extract_table",
        "scroll_page",
        "done",
        "set_var",
        "setvar",
        "request_help",
    }
)


def _sanitize_label(label: Any) -> str:
    """
    Sanitize the delimiter ``source`` attribute value.

    Escapes quotes and angle brackets and falls back to ``'aria_snapshot'``
    when the label is empty or invalid.
    """
    if label is None:
        return "aria_snapshot"
    try:
        raw = str(label).replace("\r", " ").replace("\n", " ").strip()
    except (TypeError, ValueError) as exc:
        logger.warning("Failed to stringify delimiter label: %s", exc)
        return "aria_snapshot"
    if not raw:
        return "aria_snapshot"
    return (
        raw.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("'", "&#x27;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _escape_spoofed_tag(match: re.Match[str]) -> str:
    """Neutralize a spoofed delimiter tag match inside untrusted page text."""
    return match.group(0).replace("<", "&lt;").replace(">", "&gt;")


def wrap_untrusted_page_data(content: Any, label: str = "aria_snapshot") -> str:
    """
    Wrap untrusted page data in XML-style delimiters to separate data from instructions.

    Neutralizes any spoofed ``<untrusted_page_data>`` or ``</untrusted_page_data>``
    tags (including case and whitespace variants) inside ``content`` and escapes
    quotes/brackets in ``label``.

    Args:
        content: Raw untrusted page text, ARIA snapshot, or serializable value.
        label: Source label placed into the ``source="..."`` attribute.

    Returns:
        Delimited string ``<untrusted_page_data source="...">...</untrusted_page_data>``.
    """
    safe_label = _sanitize_label(label)
    if content is None:
        raw_content = ""
    else:
        try:
            raw_content = content if isinstance(content, str) else str(content)
        except (TypeError, ValueError) as exc:
            logger.warning("Failed to stringify untrusted content: %s", exc)
            raw_content = ""

    safe_content = _SPOOFED_TAG_RE.sub(_escape_spoofed_tag, raw_content)
    return f'<{_TAG_NAME} source="{safe_label}">\n{safe_content}\n</{_TAG_NAME}>'


def _extract_candidate_fields(action: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Collect non-empty string values from target and top-level action fields."""
    candidates: List[Tuple[str, str]] = []
    target = action.get("target")

    if isinstance(target, str):
        stripped = target.strip()
        if stripped:
            candidates.append(("target", stripped))
    elif isinstance(target, dict):
        for key in _TARGET_FIELDS:
            val = target.get(key)
            if isinstance(val, str) and val.strip():
                candidates.append((f"target.{key}", val.strip()))

    for key in _ACTION_FIELDS:
        val = action.get(key)
        if isinstance(val, str) and val.strip():
            candidates.append((f"action.{key}", val.strip()))

    return candidates


def is_destructive_action(action: Any) -> Tuple[bool, str]:
    """
    Inspect a planned browser action for high-risk destructive keywords or phrases.

    Checks ``target`` (``text``, ``name``, ``label``, ``value``, ``ariaLabel``,
    ``aria_label``, ``url``) and top-level action fields using whole-word/phrase
    boundaries so benign labels such as ``Search``, ``Filter``, ``Next Page``,
    ``Payroll``, or ``Dropdown`` are not falsely blocked.

    Args:
        action: Candidate action dictionary produced by the planner.

    Returns:
        Tuple ``(is_destructive, reason)`` where ``reason`` is non-empty when
        ``is_destructive`` is ``True`` and ``""`` otherwise.
    """
    if not isinstance(action, dict):
        return False, ""

    kind = str(action.get("action") or "").strip().lower()
    if kind in _NON_MUTATING_ACTIONS:
        return False, ""

    try:
        candidates = _extract_candidate_fields(action)
        for field_name, field_value in candidates:
            for keyword, pattern in _DESTRUCTIVE_PATTERNS:
                if pattern.search(field_value):
                    return True, f"Matched destructive keyword '{keyword}' in {field_name}"
    except (TypeError, re.error) as exc:
        logger.warning("Destructive-action check failed safely: %s", exc)
        return False, ""

    return False, ""
