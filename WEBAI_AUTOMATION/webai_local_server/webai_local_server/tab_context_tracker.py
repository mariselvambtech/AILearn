"""New-tab context awareness & navigation loop guards for Freeform planning.

Isolated helper module (AI_RULES.md Rule 9): pure functions with no imports from
the core server module, so the execution loop stays untouched apart from three
guarded call sites in ``local_webai_server_guided.py``.

All URL keys are normalized with the same rules as
``local_webai_server_guided._normalize_url_for_guard`` (lowercase, trimmed,
trailing ``/`` stripped) so guard decisions stay consistent across modules.
"""
from __future__ import annotations

from typing import Dict, Optional

MAX_GOTO_VISITS: int = 2

NEW_TAB_OBSERVATION_TEMPLATE: str = (
    "New tab opened and is now active (URL: {url}). "
    "Do NOT re-click elements from the previous page; continue on this tab."
)

REPEAT_GOTO_OBSERVATION_TEMPLATE: str = (
    "Already navigated to {url} {visits} times. "
    "Do NOT goto again; inspect the current page, use scroll_page down, or finish with done."
)


def normalize_url_key(raw_url: str) -> str:
    """Normalize a URL for loop-guard bookkeeping.

    Mirrors ``local_webai_server_guided._normalize_url_for_guard``:
    case-insensitive, whitespace-trimmed, trailing ``/`` stripped.

    Args:
        raw_url: Raw URL string (may be empty or non-string-like).

    Returns:
        Normalized URL key, or ``""`` for empty input.
    """
    if not isinstance(raw_url, str):
        return ""
    return raw_url.strip().lower().rstrip("/")


def detect_tab_change(
    prev_tab_count: Optional[int],
    prev_url: str,
    curr_tab_count: Optional[int],
    curr_url: str,
) -> Optional[str]:
    """Build an observation when a click opened a new browser tab.

    Args:
        prev_tab_count: Tab count observed before the action (``None`` = no baseline).
        prev_url: Active URL observed before the action.
        curr_tab_count: Tab count observed after the action.
        curr_url: Active URL observed after the action.

    Returns:
        Advisory observation string when a new tab opened, else ``None``.
    """
    if not isinstance(prev_tab_count, int) or not isinstance(curr_tab_count, int):
        return None
    if curr_tab_count <= prev_tab_count:
        return None
    url_display = (curr_url or "").strip() or "(unknown url)"
    return NEW_TAB_OBSERVATION_TEMPLATE.format(url=url_display)


def should_block_repeat_goto(
    url: str,
    visit_counts: Dict[str, int],
    max_visits: int = MAX_GOTO_VISITS,
) -> Optional[str]:
    """Decide whether a ``goto`` to ``url`` should be blocked as a navigation loop.

    Counts every call (including blocked ones) so repeated attempts keep
    escalating instead of resetting. URLs are compared via
    :func:`normalize_url_key`; empty URLs are ignored entirely.

    Args:
        url: Target URL of the planned ``goto``.
        visit_counts: Mutable per-run mapping of normalized URL -> visit count.
        max_visits: Number of allowed visits before blocking (default 2).

    Returns:
        Blocking observation string on the ``(max_visits + 1)``-th and later
        visits, else ``None``.
    """
    key = normalize_url_key(url)
    if not key:
        return None
    visits = int(visit_counts.get(key, 0)) + 1
    visit_counts[key] = visits
    if visits <= max_visits:
        return None
    return REPEAT_GOTO_OBSERVATION_TEMPLATE.format(url=key, visits=visits)
