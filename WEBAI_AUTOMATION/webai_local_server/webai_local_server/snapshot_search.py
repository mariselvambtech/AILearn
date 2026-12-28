"""Search and mode-resolution helpers for ARIA accessibility snapshots."""

import os
import re
from typing import Any, Dict, FrozenSet, List, Optional, Pattern, Tuple

_TRUTHY_FLAGS: FrozenSet[str] = frozenset({"1", "true", "yes", "on"})
_FALSY_FLAGS: FrozenSet[str] = frozenset({"0", "false", "no", "off"})


def _compile_search_pattern(query: str) -> Pattern[str]:
    """
    Compile ``query`` as a case-insensitive regex, falling back to an escaped
    literal substring pattern if ``query`` is not valid regex syntax.

    Args:
        query: Non-empty search string or regular expression.

    Returns:
        Compiled case-insensitive regex pattern.
    """
    try:
        return re.compile(query, re.IGNORECASE)
    except re.error:
        return re.compile(re.escape(query), re.IGNORECASE)


def _merge_line_ranges(ranges: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    """
    Merge overlapping or directly adjacent inclusive ``(start, end)`` line ranges.

    Args:
        ranges: Sorted list of inclusive ``(start, end)`` line index pairs.

    Returns:
        Merged non-overlapping ranges separated by at least one skipped line.
    """
    if not ranges:
        return []

    merged: List[Tuple[int, int]] = [ranges[0]]
    for start, end in ranges[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + 1:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def find_in_snapshot(
    full_snapshot: str,
    query: str,
    context_lines: int = 2,
    max_matches: int = 20,
) -> str:
    """
    Search an annotated ARIA snapshot for lines matching ``query`` and return
    merged context windows preserving original indentation and ``[ref=eN]`` IDs.

    Matching is case-insensitive and uses regular expressions with graceful
    fallback to escaped literal substring matching when ``query`` is invalid regex.
    Non-overlapping context windows with gaps between them are separated by ``---``.

    Args:
        full_snapshot: Full ARIA snapshot text (optionally annotated with ``[ref=eN]``).
        query: Keyword or regex pattern to locate in the snapshot.
        context_lines: Number of lines to include before and after each match (>= 0).
        max_matches: Maximum number of matching lines to render (>= 1).

    Returns:
        Matching snapshot excerpts separated by ``---``, or a clean message when
        the snapshot/query is empty or no lines match.

    Raises:
        ValueError: If ``context_lines < 0`` or ``max_matches <= 0`` (or non-integer).
    """
    if isinstance(context_lines, bool) or not isinstance(context_lines, int) or context_lines < 0:
        raise ValueError(f"context_lines must be a non-negative integer, got {context_lines!r}")
    if isinstance(max_matches, bool) or not isinstance(max_matches, int) or max_matches <= 0:
        raise ValueError(f"max_matches must be a positive integer, got {max_matches!r}")

    if not isinstance(full_snapshot, str) or not full_snapshot.strip():
        return "Snapshot is empty; no lines available to search."
    if not isinstance(query, str) or not query.strip():
        return "Search query is empty; provide a non-empty keyword or regex pattern."

    lines: List[str] = full_snapshot.splitlines()
    pattern: Pattern[str] = _compile_search_pattern(query)

    match_indices: List[int] = []
    total_matches = 0
    for idx, line in enumerate(lines):
        if pattern.search(line):
            total_matches += 1
            if len(match_indices) < max_matches:
                match_indices.append(idx)

    if not match_indices:
        return (
            f"No matches found for {query!r} in snapshot ({len(lines)} lines). "
            "Try a broader keyword or different term."
        )

    last_idx = len(lines) - 1
    raw_ranges: List[Tuple[int, int]] = [
        (max(0, idx - context_lines), min(last_idx, idx + context_lines))
        for idx in match_indices
    ]
    merged_ranges = _merge_line_ranges(raw_ranges)

    sections: List[str] = [
        "\n".join(lines[start : end + 1]) for start, end in merged_ranges
    ]
    output = "\n---\n".join(sections)

    if total_matches > max_matches:
        output += (
            f"\n... (capped at {max_matches} of {total_matches} matches; "
            "refine your query for narrower results)"
        )

    return output


def resolve_aria_snapshot_mode(
    options: Optional[Dict[str, Any]] = None,
    env_val: Optional[str] = None,
    default: bool = True,
) -> bool:
    """
    Resolve whether ``aria_snapshot`` freeform planning mode is active using
    default-ON semantics with explicit opt-out via ``options`` or environment.

    Precedence order:
    1. ``options["aria_snapshot_mode"]`` (bool, int, or flag string)
    2. ``options["planning_mode"]`` / ``options["mode"]`` when ``"aria_snapshot"``
    3. ``env_val`` (or ``WEBAI_ARIA_SNAPSHOT_MODE`` env var when ``env_val`` is None)
    4. ``default`` (``True`` by default)

    Args:
        options: Optional task-start ``options`` dictionary.
        env_val: Optional string override for ``WEBAI_ARIA_SNAPSHOT_MODE``.
        default: Fallback boolean when neither options nor env specifies a valid flag.

    Returns:
        ``True`` when ARIA snapshot mode should be active, ``False`` when opted out.
    """
    if isinstance(options, dict):
        if "aria_snapshot_mode" in options and options["aria_snapshot_mode"] is not None:
            raw_opt = options["aria_snapshot_mode"]
            if isinstance(raw_opt, bool):
                return raw_opt
            if isinstance(raw_opt, (int, float)):
                return bool(raw_opt)
            if isinstance(raw_opt, str):
                cleaned = raw_opt.strip().lower()
                if cleaned in _TRUTHY_FLAGS:
                    return True
                if cleaned in _FALSY_FLAGS:
                    return False

        for key in ("planning_mode", "mode"):
            mode_val = options.get(key)
            if isinstance(mode_val, str) and mode_val.strip().lower() == "aria_snapshot":
                return True

    raw_env = env_val if env_val is not None else os.environ.get("WEBAI_ARIA_SNAPSHOT_MODE")
    if raw_env is not None:
        cleaned_env = str(raw_env).strip().lower()
        if cleaned_env in _TRUTHY_FLAGS:
            return True
        if cleaned_env in _FALSY_FLAGS:
            return False

    return default
