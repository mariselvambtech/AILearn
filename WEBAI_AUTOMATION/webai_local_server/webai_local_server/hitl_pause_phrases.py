"""Configurable upfront HITL pause phrase parsing and matching helpers.

Isolated pure helper module (AI_RULES.md Rule 9) with zero imports from
``local_webai_server_guided`` so ``handle_client()`` only needs a minimal call site.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

DEFAULT_HITL_PAUSE_PHRASES: Tuple[str, ...] = (
    "pause the bot",
    "pause for me",
    "wait for me",
    "login manually",
    "manual login",
    "sign in manually",
    "let me login",
    "request_help immediately",
    "request_help action immediately",
)

_WORD_START_RE = re.compile(r"^\w")
_WORD_END_RE = re.compile(r"\w$")


def parse_pause_phrases(raw_value: Optional[Any]) -> List[str]:
    """Parse ``hitl_pause_phrases`` from JSON array, CSV string, or sequence.

    Falls back gracefully to :data:`DEFAULT_HITL_PAUSE_PHRASES` when the setting
    is missing, blank, or malformed (e.g. offline API server). An explicit JSON
    ``"[]"`` or empty sequence is preserved so operators can disable upfront
    matching intentionally.

    Args:
        raw_value: Raw ``hitl_pause_phrases`` value from ``runtime_settings``.

    Returns:
        List of non-empty normalized pause phrase strings.
    """
    if raw_value is None:
        return list(DEFAULT_HITL_PAUSE_PHRASES)

    if isinstance(raw_value, (list, tuple)):
        return [str(item).strip() for item in raw_value if isinstance(item, str) and item.strip()]

    if not isinstance(raw_value, str):
        return list(DEFAULT_HITL_PAUSE_PHRASES)

    stripped = raw_value.strip()
    if not stripped:
        return list(DEFAULT_HITL_PAUSE_PHRASES)

    if stripped.startswith(("[", "{")):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            logger.warning("Invalid JSON in hitl_pause_phrases (%s); using defaults.", exc)
            return list(DEFAULT_HITL_PAUSE_PHRASES)
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if isinstance(item, str) and item.strip()]
        logger.warning("Expected JSON array in hitl_pause_phrases; using defaults.")
        return list(DEFAULT_HITL_PAUSE_PHRASES)

    items = [part.strip() for part in stripped.split(",") if part.strip()]
    return items if items else list(DEFAULT_HITL_PAUSE_PHRASES)


def _build_phrase_pattern(phrase: str) -> Optional[re.Pattern[str]]:
    """Build a case-insensitive, whitespace-flexible, boundary-safe regex."""
    tokens = phrase.strip().split()
    if not tokens:
        return None
    body = r"\s+".join(re.escape(tok) for tok in tokens)
    prefix = r"(?<!\w)" if _WORD_START_RE.search(tokens[0]) else ""
    suffix = r"(?!\w)" if _WORD_END_RE.search(tokens[-1]) else ""
    return re.compile(f"{prefix}{body}{suffix}", re.IGNORECASE)


def matches_pause_phrase(
    task_text: str,
    phrases: Optional[Sequence[str]] = None,
) -> bool:
    """Return True when ``task_text`` matches any configured HITL pause phrase.

    Matching is case-insensitive, collapses internal whitespace runs, and
    enforces ``\\w`` boundaries on word edges so substrings like
    ``"wait for metadata"`` or ``"my_request_help immediately"`` do not match.

    Args:
        task_text: Raw task prompt provided by the user.
        phrases: Optional parsed phrase sequence (defaults to
            :data:`DEFAULT_HITL_PAUSE_PHRASES` when ``None``).

    Returns:
        ``True`` if any phrase matches ``task_text``, else ``False``.
    """
    if not isinstance(task_text, str) or not task_text.strip():
        return False

    active_phrases = DEFAULT_HITL_PAUSE_PHRASES if phrases is None else phrases
    for phrase in active_phrases:
        if not isinstance(phrase, str) or not phrase.strip():
            continue
        pattern = _build_phrase_pattern(phrase)
        if pattern is not None and pattern.search(task_text):
            return True
    return False
