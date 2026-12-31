"""Domain experience lesson extractor/store (EXPERIENCE.md) and persistent SessionVars."""

from __future__ import annotations

import copy
import difflib
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Type, Union
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

# Repo root: <repo>/webai_local_server/webai_local_server/experience_store.py -> <repo>
REPO_ROOT: Path = Path(__file__).resolve().parent.parent.parent
DEFAULT_SKILLS_DIR: Path = REPO_ROOT / "skills"
DEFAULT_STORE_PATH: Path = DEFAULT_SKILLS_DIR / "experience_lessons.json"
DEFAULT_MARKDOWN_PATH: Path = DEFAULT_SKILLS_DIR / "EXPERIENCE.md"
DEFAULT_SESSION_VARS_PATH: Path = DEFAULT_SKILLS_DIR / "session_vars.json"

ENV_STORE_PATH: str = "WEBAI_EXPERIENCE_STORE_PATH"
ENV_MARKDOWN_PATH: str = "WEBAI_EXPERIENCE_MD_PATH"
ENV_SESSION_VARS_PATH: str = "WEBAI_SESSION_VARS_PATH"

_TEMPLATE_VAR_RE: re.Pattern[str] = re.compile(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}")
_NON_ALNUM_RE: re.Pattern[str] = re.compile(r"[^a-z0-9\s]+")
_DIGITS_RE: re.Pattern[str] = re.compile(r"\d+")
_WHITESPACE_RE: re.Pattern[str] = re.compile(r"\s+")

_OTP_LABEL_BEFORE_RE: re.Pattern[str] = re.compile(
    r"\b(otp|one[- ]time[- ]pass(?:word|code)?|pin(?:\s+code)?|passcode|"
    r"verification\s+code|security\s+code|auth(?:entication)?\s+code|"
    r"2fa\s+code|mfa\s+code)\b(\s*(?::|=|is|was|of|-)?\s*)(\d{4,8})\b(?!ms\b|px\b)",
    re.IGNORECASE,
)
_OTP_LABEL_AFTER_RE: re.Pattern[str] = re.compile(
    r"\b(\d{4,8})\b(\s+(?:is\s+(?:the\s+)?|as\s+(?:the\s+)?|for\s+(?:the\s+)?)"
    r"(?:otp|pin(?:\s+code)?|passcode|verification\s+code|security\s+code|"
    r"2fa\s+code|mfa\s+code))\b",
    re.IGNORECASE,
)
_OTP_FIELD_RE: re.Pattern[str] = re.compile(
    r"\b(?:otp|one[- ]time[- ]pass(?:word|code)?|pin|passcode|"
    r"verification[\s_-]*code|security[\s_-]*code|auth[\s_-]*code|2fa|mfa)\b",
    re.IGNORECASE,
)
_PHONE_FIELD_RE: re.Pattern[str] = re.compile(
    r"\b(?:phone|mobile|telephone|tel|cell|whatsapp|contact[\s_-]*number)\b",
    re.IGNORECASE,
)
_PHONE_RE: re.Pattern[str] = re.compile(
    r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?"
    r"(?:\(\d{2,4}\)[\s.-]?\d{3,4}[\s.-]?\d{4}|\d{5}[\s.-]\d{5}|"
    r"\d{3}[\s.-]\d{3}[\s.-]\d{4}|\d{4}[\s.-]\d{6}|\d{10})"
    r"(?![\d]|ms\b|px\b|s\b|%)",
    re.IGNORECASE,
)
_RAW_WAIT_TIMEOUT_RE: re.Pattern[str] = re.compile(
    r"\b(?:waitForText|waitForRole|wait_for_text|wait_for_role)\b.*\b(?:timed?\s*out|timeout|exceeded)\b"
    r"|\b(?:timed?\s*out|timeout|exceeded)\b.*\b(?:waitForText|waitForRole|wait_for_text|wait_for_role)\b",
    re.IGNORECASE,
)
_GUIDANCE_SEGMENT_RE: re.Pattern[str] = re.compile(
    r"\bguidance\s*:\s*([^;]+)",
    re.IGNORECASE,
)
_STEPS_SEGMENT_RE: re.Pattern[str] = re.compile(
    r"\bsteps\s*:\s*(.+)$",
    re.IGNORECASE,
)
_ACTIONABLE_STEP_RE: re.Pattern[str] = re.compile(
    r"\b(?:click|dblclick|double_click|type|fill|input|select|select_option|"
    r"check|uncheck|press|key|submit|hover|scroll|scroll_page|navigate|goto|"
    r"drag|upload|focus|clear)\b",
    re.IGNORECASE,
)
_PLACEHOLDER_GUIDANCE: frozenset[str] = frozenset(
    {"none", "null", "n/a", "na", "no guidance", "no", "-"}
)
_NON_ACTIONABLE_ACTIONS: frozenset[str] = frozenset(
    {
        "",
        "wait",
        "waitfor",
        "wait_for",
        "waitfortext",
        "wait_for_text",
        "waitforrole",
        "wait_for_role",
        "waitforselector",
        "wait_for_selector",
        "sleep",
        "pause",
        "screenshot",
        "snapshot",
        "getariasnapshot",
        "geturl",
        "getcurrenturl",
        "gettitle",
        "noop",
        "none",
    }
)

_SIMILARITY_SEQUENCE_THRESHOLD: float = 0.82
_SIMILARITY_JACCARD_THRESHOLD: float = 0.78


def _utc_now_iso() -> str:
    """Return the current UTC timestamp formatted as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


def _resolve_store_path(store_path: Optional[Union[str, Path]] = None) -> Path:
    """Resolve the JSON lesson store path from explicit arg, env var, or repo default."""
    if store_path is not None:
        return Path(store_path)
    env_val = os.environ.get(ENV_STORE_PATH, "").strip()
    if env_val:
        return Path(env_val)
    return DEFAULT_STORE_PATH


def _resolve_markdown_path(markdown_path: Optional[Union[str, Path]] = None) -> Path:
    """Resolve the EXPERIENCE.md export path from explicit arg, env var, or repo default."""
    if markdown_path is not None:
        return Path(markdown_path)
    env_val = os.environ.get(ENV_MARKDOWN_PATH, "").strip()
    if env_val:
        return Path(env_val)
    return DEFAULT_MARKDOWN_PATH


def _resolve_session_vars_path(path: Optional[Union[str, Path]] = None) -> Path:
    """Resolve the SessionVars JSON path from explicit arg, env var, or repo default."""
    if path is not None:
        return Path(path)
    env_val = os.environ.get(ENV_SESSION_VARS_PATH, "").strip()
    if env_val:
        return Path(env_val)
    return DEFAULT_SESSION_VARS_PATH


def normalize_domain(url_or_domain: str) -> str:
    """Normalize a URL or hostname into a lowercase domain without scheme, port, or leading 'www.'."""
    if not isinstance(url_or_domain, str):
        return ""
    raw = url_or_domain.strip().lower()
    if not raw:
        return ""

    candidate = raw if "://" in raw else f"https://{raw}"
    try:
        parsed = urlparse(candidate)
    except ValueError as exc:
        logger.warning("Failed to parse domain from %r: %s", url_or_domain, exc)
        return ""

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if host.startswith("www.") and len(host) > 4:
        host = host[4:]
    return host


def _read_lessons_from_disk(path: Path) -> List[Dict[str, Any]]:
    """Read lesson records from disk, returning an empty list on missing or corrupt files."""
    if not path.exists():
        return []

    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning("Unable to read experience store %s: %s", path, exc)
        return []

    if not raw_text.strip():
        return []

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        logger.warning("Corrupt JSON in experience store %s: %s", path, exc)
        return []

    if isinstance(payload, dict):
        items = payload.get("lessons", [])
    elif isinstance(payload, list):
        items = payload
    else:
        logger.warning("Unexpected JSON root type %s in experience store %s", type(payload).__name__, path)
        return []

    if not isinstance(items, list):
        logger.warning("Unexpected 'lessons' field type %s in %s", type(items).__name__, path)
        return []

    return [dict(item) for item in items if isinstance(item, dict) and item.get("lesson")]


def _normalize_lesson_text(text: str) -> str:
    """Normalize lesson text for near-duplicate comparison."""
    cleaned = _NON_ALNUM_RE.sub(" ", text.lower())
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def _lessons_are_similar(lesson_a: str, lesson_b: str) -> bool:
    """Return True when two lesson strings are identical or near-duplicates."""
    norm_a = _normalize_lesson_text(lesson_a)
    norm_b = _normalize_lesson_text(lesson_b)
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True

    # Lessons referencing different numeric constants/steps should remain distinct.
    nums_a = _DIGITS_RE.findall(norm_a)
    nums_b = _DIGITS_RE.findall(norm_b)
    if (nums_a or nums_b) and nums_a != nums_b:
        return False

    seq_ratio = difflib.SequenceMatcher(None, norm_a, norm_b).ratio()
    if seq_ratio >= _SIMILARITY_SEQUENCE_THRESHOLD:
        return True

    tokens_a = set(norm_a.split())
    tokens_b = set(norm_b.split())
    union_len = len(tokens_a | tokens_b)
    if union_len == 0:
        return False
    jaccard = len(tokens_a & tokens_b) / union_len
    return jaccard >= _SIMILARITY_JACCARD_THRESHOLD


def _redact_sensitive_text(text: str) -> str:
    """Redact phone numbers and OTP/PIN/passcode digits without corrupting timestamps."""
    if not text:
        return ""
    redacted = _OTP_LABEL_BEFORE_RE.sub(r"\1\2[REDACTED_OTP]", str(text))
    redacted = _OTP_LABEL_AFTER_RE.sub(r"[REDACTED_OTP]\2", redacted)
    redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)
    return redacted


def _normalize_guidance_text(voice_context: Optional[Union[str, List[str]]]) -> str:
    """Normalize voice/guidance text, dropping empty/placeholder phrases and redacting PII."""
    if voice_context is None:
        return ""
    if isinstance(voice_context, str):
        collapsed = _WHITESPACE_RE.sub(" ", voice_context).strip()
    elif isinstance(voice_context, list):
        collapsed = "; ".join(
            _WHITESPACE_RE.sub(" ", str(item)).strip()
            for item in voice_context
            if str(item).strip()
        ).strip()
    else:
        collapsed = _WHITESPACE_RE.sub(" ", str(voice_context)).strip()

    if not collapsed:
        return ""

    lowered = collapsed.rstrip(".!,;: ").lower()
    if re.fullmatch(r"(?:guidance:\s*)?(?:thank you|thanks|i don['’]?t know|please)(?:[.,! ]+please)?", lowered):
        return ""
    if not lowered or lowered in _PLACEHOLDER_GUIDANCE or lowered.startswith("user completed actions"):
        return ""
    return _redact_sensitive_text(collapsed)


def _has_actionable_steps(learned_steps: Optional[List[Dict[str, Any]]]) -> bool:
    """Return True if learned_steps contains at least one actionable interaction step."""
    if not learned_steps:
        return False
    for step in learned_steps:
        if not isinstance(step, dict):
            continue
        action = str(step.get("action") or "").strip().lower()
        if action not in _NON_ACTIONABLE_ACTIONS:
            return True
    return False


def _is_raw_wait_timeout(text: str) -> bool:
    """Return True when text represents a raw waitForText or waitForRole timeout error."""
    if not text:
        return False
    return bool(_RAW_WAIT_TIMEOUT_RE.search(text))


def _lesson_noise_reason(
    lesson_text: str,
    *,
    blocker_text: str = "",
    guidance_text: str = "",
    has_actionable_steps: Optional[bool] = None,
) -> Optional[str]:
    """Return a non-empty noise reason when a lesson should be skipped, else None."""
    if has_actionable_steps is not None:
        norm_guidance = _normalize_guidance_text(guidance_text)
        norm_blocker = _normalize_guidance_text(blocker_text)
        if not norm_guidance and not has_actionable_steps:
            if not norm_blocker:
                return "empty_or_placeholder"
            if _is_raw_wait_timeout(norm_blocker):
                return "raw_wait_timeout_without_actions"
        return None

    collapsed = _WHITESPACE_RE.sub(" ", str(lesson_text)).strip()
    if not collapsed or not _normalize_guidance_text(collapsed):
        return "empty_or_placeholder"

    if _is_raw_wait_timeout(collapsed):
        guidance_match = _GUIDANCE_SEGMENT_RE.search(collapsed)
        has_guidance = bool(guidance_match and _normalize_guidance_text(guidance_match.group(1)))
        steps_match = _STEPS_SEGMENT_RE.search(collapsed)
        has_steps = bool(steps_match and _ACTIONABLE_STEP_RE.search(steps_match.group(1)))
        if not has_guidance and not has_steps:
            return "raw_wait_timeout_without_actions"

    return None


def _format_evidence(evidence: Optional[Union[str, Dict[str, Any], List[Any]]]) -> str:
    """Convert optional evidence payload into a clean, redacted single-line summary string."""
    if evidence is None:
        return ""
    if isinstance(evidence, str):
        raw = _WHITESPACE_RE.sub(" ", evidence).strip()
        return _redact_sensitive_text(raw)
    try:
        raw = json.dumps(evidence, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        raw = str(evidence).strip()
    return _redact_sensitive_text(raw)


def _export_markdown(lessons: List[Dict[str, Any]], markdown_path: Path) -> None:
    """Render all domain lessons into EXPERIENCE.md grouped alphabetically by domain."""
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for entry in lessons:
        dom = normalize_domain(str(entry.get("domain", ""))) or "unknown"
        grouped.setdefault(dom, []).append(entry)

    lines: List[str] = [
        "# Domain Experience Lessons",
        "",
        "Auto-generated from `experience_lessons.json`.",
        "",
    ]

    for dom in sorted(grouped.keys()):
        lines.append(f"## {dom}")
        lines.append("")
        dom_entries = sorted(
            grouped[dom],
            key=lambda item: str(item.get("updated_at") or item.get("created_at") or ""),
            reverse=True,
        )
        for entry in dom_entries:
            src = str(entry.get("source") or "hitl")
            lesson_text = str(entry.get("lesson") or "").strip()
            evidence_text = str(entry.get("evidence") or "").strip()
            occurrences = int(entry.get("occurrences") or 1)
            updated_at = str(entry.get("updated_at") or entry.get("created_at") or "")
            lines.append(f"- **[{src}]** {lesson_text}")
            if evidence_text:
                lines.append(f"  - Evidence: {evidence_text}")
            lines.append(f"  - Occurrences: {occurrences} | Updated: {updated_at}")
        lines.append("")

    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text("\n".join(lines), encoding="utf-8")


def load_domain_lessons(
    url_or_domain: str,
    max_lessons: int = 5,
    store_path: Optional[Union[str, Path]] = None,
) -> List[Dict[str, Any]]:
    """
    Load recorded lessons matching the given URL or domain.

    Args:
        url_or_domain: Target page URL or domain name.
        max_lessons: Maximum number of matching lessons to return (most recently updated first).
        store_path: Optional override path for the JSON experience store.

    Returns:
        List of matching lesson dictionaries, or an empty list if none match or the store is missing/corrupt.
    """
    if max_lessons <= 0:
        return []

    target_domain = normalize_domain(url_or_domain)
    if not target_domain:
        return []

    resolved_store = _resolve_store_path(store_path)
    lessons = _read_lessons_from_disk(resolved_store)
    if not lessons:
        return []

    matched = [
        entry
        for entry in lessons
        if normalize_domain(str(entry.get("domain", ""))) == target_domain
    ]
    matched.sort(
        key=lambda item: (
            str(item.get("updated_at") or item.get("created_at") or ""),
            int(item.get("occurrences") or 1),
        ),
        reverse=True,
    )
    return matched[:max_lessons]


def record_domain_lesson(
    domain: str,
    lesson: str,
    evidence: Optional[Union[str, Dict[str, Any], List[Any]]] = None,
    source: str = "hitl",
    store_path: Optional[Union[str, Path]] = None,
    markdown_path: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    """
    Record a domain lesson into the JSON experience store and export EXPERIENCE.md.

    Near-duplicate lessons in the same trust class are merged into the existing entry,
    incrementing its occurrence count and refreshing timestamps.

    Args:
        domain: Target domain or URL associated with the lesson.
        lesson: Concise actionable lesson text.
        evidence: Optional diagnostic evidence string or structured context.
        source: Origin tag (e.g. ``'hitl'``, ``'auto'``).
        store_path: Optional override path for the JSON experience store.
        markdown_path: Optional override path for the exported Markdown file.

    Returns:
        The created or updated lesson record dictionary, or ``{"skipped": True, ...}``
        when the lesson is filtered out as empty/placeholder/timeout noise.

    Raises:
        ValueError: If ``domain`` is empty after normalization.
    """
    norm_domain = normalize_domain(domain)
    if not norm_domain:
        raise ValueError(f"Invalid or empty domain: {domain!r}")

    collapsed_lesson = _WHITESPACE_RE.sub(" ", str(lesson)).strip()
    noise_reason = _lesson_noise_reason(collapsed_lesson)
    if noise_reason is not None:
        logger.debug("Skipping noisy lesson for %s (%s)", norm_domain, noise_reason)
        return {
            "skipped": True,
            "reason": noise_reason,
            "domain": norm_domain,
        }

    clean_lesson = _redact_sensitive_text(collapsed_lesson)
    if not clean_lesson:
        return {
            "skipped": True,
            "reason": "empty_or_placeholder",
            "domain": norm_domain,
        }

    clean_evidence = _format_evidence(evidence)
    clean_source = str(source or "hitl").strip() or "hitl"
    now_iso = _utc_now_iso()

    resolved_store = _resolve_store_path(store_path)
    resolved_md = _resolve_markdown_path(markdown_path)

    lessons = _read_lessons_from_disk(resolved_store)

    matched_entry: Optional[Dict[str, Any]] = None
    for entry in lessons:
        if normalize_domain(str(entry.get("domain", ""))) != norm_domain:
            continue
        if (entry.get('source') in ('candidate', 'verified_search_dismissal') or clean_source in ('candidate', 'verified_search_dismissal')) and entry.get('source') != clean_source:
            continue
        if _lessons_are_similar(str(entry.get("lesson", "")), clean_lesson):
            matched_entry = entry
            break

    if matched_entry is not None:
        matched_entry["occurrences"] = int(matched_entry.get("occurrences") or 1) + 1
        matched_entry["updated_at"] = now_iso
        if len(clean_lesson) > len(str(matched_entry.get("lesson") or "")):
            matched_entry["lesson"] = clean_lesson
        if clean_evidence:
            matched_entry["evidence"] = clean_evidence
        matched_entry["source"] = clean_source
        result_entry = dict(matched_entry)
    else:
        result_entry = {
            "id": uuid.uuid4().hex[:12],
            "domain": norm_domain,
            "lesson": clean_lesson,
            "evidence": clean_evidence,
            "source": clean_source,
            "occurrences": 1,
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        lessons.append(result_entry)

    resolved_store.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "updated_at": now_iso,
        "lessons": lessons,
    }
    resolved_store.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    _export_markdown(lessons, resolved_md)
    return dict(result_entry)


def _summarize_blocker(blocker_context: Union[str, Dict[str, Any]]) -> str:
    """Extract a concise, redacted blocker phrase from string or dict context."""
    if isinstance(blocker_context, str):
        return _redact_sensitive_text(_WHITESPACE_RE.sub(" ", blocker_context).strip())
    if isinstance(blocker_context, dict):
        parts: List[str] = []
        for key in ("reason", "error", "message", "blocker", "detail"):
            val = blocker_context.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(_WHITESPACE_RE.sub(" ", val).strip())
                break
        step = blocker_context.get("step")
        if isinstance(step, dict):
            act = str(step.get("action") or "").strip()
            name = str(step.get("name") or "").strip()
            if act and name:
                parts.append(f"at {act} '{name}'")
            elif act:
                parts.append(f"at {act}")
        return _redact_sensitive_text(" ".join(parts).strip())
    return ""


def _summarize_voice(voice_context: Optional[Union[str, List[str]]]) -> str:
    """Normalize optional voice transcript context into a concise, redacted string."""
    return _normalize_guidance_text(voice_context)


def _summarize_steps(learned_steps: Optional[List[Dict[str, Any]]], max_steps: int = 5) -> str:
    """Format learned rescue steps into a compact, PII-redacted 'action -> action' sequence."""
    if not learned_steps:
        return ""
    formatted: List[str] = []
    for step in learned_steps[:max_steps]:
        if not isinstance(step, dict):
            continue
        action = str(step.get("action") or "step").strip()
        raw_label = str(
            step.get("name")
            or step.get("label")
            or step.get("target")
            or step.get("url")
            or ""
        ).strip()
        clean_label = _redact_sensitive_text(raw_label) if raw_label else ""

        raw_value_obj = step.get("value") if step.get("value") is not None else step.get("text")
        raw_value = _WHITESPACE_RE.sub(" ", str(raw_value_obj)).strip() if raw_value_obj is not None else ""
        clean_value = ""
        if raw_value:
            if raw_label and _OTP_FIELD_RE.search(raw_label):
                clean_value = "[REDACTED_OTP]"
            elif raw_label and _PHONE_FIELD_RE.search(raw_label):
                clean_value = "[REDACTED_PHONE]"
            else:
                clean_value = _redact_sensitive_text(raw_value)

        if clean_label and clean_value:
            formatted.append(f'{action} "{clean_label}" = "{clean_value}"')
        elif clean_label:
            formatted.append(f'{action} "{clean_label}"')
        elif clean_value:
            formatted.append(f'{action} "{clean_value}"')
        else:
            formatted.append(action)
    if len(learned_steps) > max_steps:
        formatted.append(f"... (+{len(learned_steps) - max_steps} more)")
    return " -> ".join(formatted)


def extract_lesson_from_rescue(
    blocker_context: Union[str, Dict[str, Any]],
    voice_context: Optional[Union[str, List[str]]] = None,
    learned_steps: Optional[List[Dict[str, Any]]] = None,
    llm_fn: Optional[Callable[[str], str]] = None,
) -> str:
    """
    Extract a concise, redacted reusable lesson from a HITL or self-healing rescue event.

    Filters out empty/placeholder guidance and raw ``waitForText``/``waitForRole``
    timeouts when no actionable steps exist (returning ``""`` without calling
    ``llm_fn``). Otherwise builds a deterministic summary and, when ``llm_fn``
    is provided, attempts to refine it via the LLM hook—falling back cleanly to
    the deterministic summary on errors or empty/noisy output.

    Args:
        blocker_context: Error message or structured context describing the blocker.
        voice_context: Optional user voice transcript or list of utterances during rescue.
        learned_steps: Optional list of recorded action dicts that resolved the blocker.
        llm_fn: Optional callable accepting a prompt string and returning a summary string.

    Returns:
        A concise lesson string suitable for ``record_domain_lesson``, or ``""``
        when the event is filtered as noise.
    """
    blocker_summary = _summarize_blocker(blocker_context)
    voice_summary = _summarize_voice(voice_context)
    steps_summary = _summarize_steps(learned_steps)
    has_actions = _has_actionable_steps(learned_steps)

    if (
        _lesson_noise_reason(
            "",
            blocker_text=blocker_summary,
            guidance_text=voice_summary,
            has_actionable_steps=has_actions,
        )
        is not None
    ):
        return ""

    segments: List[str] = []
    if blocker_summary:
        segments.append(f"When encountering '{blocker_summary}'")
    if voice_summary:
        segments.append(f"guidance: {voice_summary}")
    if steps_summary:
        segments.append(f"steps: {steps_summary}")

    deterministic = _redact_sensitive_text("; ".join(segments).strip())
    if deterministic and not deterministic.endswith("."):
        deterministic += "."
    if not deterministic:
        return ""

    if llm_fn is not None:
        prompt = (
            "Summarize this browser automation rescue into one concise actionable rule "
            "(max 2 sentences, no markdown):\n"
            f"Blocker: {blocker_summary or 'N/A'}\n"
            f"Voice guidance: {voice_summary or 'N/A'}\n"
            f"Steps taken: {steps_summary or 'N/A'}\n"
        )
        try:
            raw_reply = llm_fn(prompt)
            if isinstance(raw_reply, str):
                cleaned = _redact_sensitive_text(_WHITESPACE_RE.sub(" ", raw_reply.strip().strip('"').strip("'")))
                if cleaned and _lesson_noise_reason(cleaned) is None:
                    return cleaned
                logger.warning("LLM lesson extractor returned empty or noisy string; using deterministic summary.")
            else:
                logger.warning(
                    "LLM lesson extractor returned non-string (%s); using deterministic summary.",
                    type(raw_reply).__name__,
                )
        except Exception as exc:
            logger.warning("LLM lesson extractor failed (%s); falling back to deterministic summary.", exc)

    return deterministic


class _SessionVarsLoadDescriptor:
    """Descriptor allowing ``SessionVars.load(path)`` and ``instance.load(path)``."""

    def __get__(
        self,
        instance: Optional["SessionVars"],
        owner: Type["SessionVars"],
    ) -> Callable[..., "SessionVars"]:
        if instance is None:
            def _class_load(path: Optional[Union[str, Path]] = None) -> "SessionVars":
                obj = owner(storage_path=path)
                return obj.reload(path)

            return _class_load

        def _instance_load(path: Optional[Union[str, Path]] = None) -> "SessionVars":
            return instance.reload(path)

        return _instance_load


class SessionVars:
    """Persistent key-value variable store with ``{{var}}`` template substitution across reloads/tabs."""

    load = _SessionVarsLoadDescriptor()

    def __init__(
        self,
        initial: Optional[Dict[str, Any]] = None,
        storage_path: Optional[Union[str, Path]] = None,
        auto_save: bool = False,
    ) -> None:
        """
        Initialize a SessionVars instance.

        Args:
            initial: Optional initial mapping of variable names to values.
            storage_path: Optional path used by ``save()`` and ``load()`` when no explicit path is passed.
            auto_save: When True and ``storage_path`` is set, persist automatically on ``set()``/``delete()``/``clear()``.
        """
        self._vars: Dict[str, Any] = dict(initial) if initial else {}
        self._storage_path: Optional[Path] = Path(storage_path) if storage_path is not None else None
        self._auto_save: bool = bool(auto_save)

    def _effective_path(self, path: Optional[Union[str, Path]] = None) -> Path:
        """Resolve persistence path from argument, instance setting, env var, or default."""
        if path is not None:
            return Path(path)
        if self._storage_path is not None:
            return self._storage_path
        return _resolve_session_vars_path(None)

    def set(self, key: str, value: Any) -> None:
        """Set a session variable value for ``key``."""
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Session variable key must be a non-empty string.")
        self._vars[key.strip()] = value
        if self._auto_save and self._storage_path is not None:
            self.save()

    def get(self, key: str, default: Any = None) -> Any:
        """Retrieve a session variable value or return ``default`` if absent."""
        return self._vars.get(key, default)

    def delete(self, key: str) -> bool:
        """Remove a variable if present, returning True if removed."""
        existed = key in self._vars
        if existed:
            del self._vars[key]
            if self._auto_save and self._storage_path is not None:
                self.save()
        return existed

    def clear(self) -> None:
        """Clear all stored session variables."""
        self._vars.clear()
        if self._auto_save and self._storage_path is not None:
            self.save()

    def to_dict(self) -> Dict[str, Any]:
        """Return a deep copy of the stored session variables dictionary."""
        return copy.deepcopy(self._vars)

    def substitute_template(self, template: str, missing_policy: str = "keep") -> str:
        """
        Substitute ``{{var}}`` placeholders in ``template`` using stored session variables.

        Args:
            template: Input string containing ``{{var}}`` placeholders.
            missing_policy: How to handle undefined variables:
                ``'keep'`` (leave ``{{var}}`` intact), ``'empty'`` (replace with ``''``),
                or ``'error'`` (raise ``KeyError``).

        Returns:
            The rendered string.
        """
        if not isinstance(template, str):
            raise TypeError(f"template must be str, got {type(template).__name__}")
        if missing_policy not in {"keep", "empty", "error"}:
            raise ValueError(f"Unsupported missing_policy: {missing_policy!r}")

        def _replace(match: re.Match[str]) -> str:
            var_name = match.group(1)
            if var_name not in self._vars:
                if missing_policy == "keep":
                    return match.group(0)
                if missing_policy == "empty":
                    return ""
                raise KeyError(f"Missing session variable: {var_name}")

            val = self._vars[var_name]
            if isinstance(val, (dict, list)):
                return json.dumps(val, ensure_ascii=False)
            return str(val)

        return _TEMPLATE_VAR_RE.sub(_replace, template)

    def save(self, path: Optional[Union[str, Path]] = None) -> Path:
        """
        Persist session variables to disk as JSON.

        Args:
            path: Optional file path override.

        Returns:
            The Path where session variables were written.
        """
        target = self._effective_path(path)
        if self._storage_path is None and path is not None:
            self._storage_path = target
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "updated_at": _utc_now_iso(),
            "vars": self._vars,
        }
        target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return target

    def reload(self, path: Optional[Union[str, Path]] = None) -> "SessionVars":
        """
        Load session variables from disk into this instance, handling missing or corrupt files gracefully.

        Args:
            path: Optional file path override.

        Returns:
            Self, for convenient chaining.
        """
        target = self._effective_path(path)
        if path is not None:
            self._storage_path = target

        if not target.exists():
            self._vars = {}
            return self

        try:
            raw = target.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            logger.warning("Unable to read session vars file %s: %s", target, exc)
            self._vars = {}
            return self

        if not raw.strip():
            self._vars = {}
            return self

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            logger.warning("Corrupt JSON in session vars file %s: %s", target, exc)
            self._vars = {}
            return self

        if isinstance(data, dict) and isinstance(data.get("vars"), dict):
            self._vars = dict(data["vars"])
        elif isinstance(data, dict):
            self._vars = dict(data)
        else:
            logger.warning("Unexpected JSON structure in session vars file %s", target)
            self._vars = {}
        return self
