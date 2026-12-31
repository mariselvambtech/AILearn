"""Restrict learned advice to verified state transitions, never executable telemetry."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional

_OVERLAY = re.compile(r'(?im)^\s*-\s+(?:listbox|dialog)\b')
ADVICE = 'Dismiss the search overlay without resubmitting the completed search; verify results remain accessible.'


@dataclass(frozen=True)
class RecoveryCandidate:
    """Single-round evidence for a possible dismissal on a search results page."""
    url: str

    @classmethod
    def capture(cls, url: str, before: str, goal: str, steps: list[dict[str, Any]], voice: str) -> Optional[RecoveryCandidate]:
        """Recognize only explicit dismissals, never learning by speech alone."""
        if goal != 'SELECT_PRODUCT' or not _OVERLAY.search(before) or len(steps) != 1:
            return None
        step = steps[0]
        if step.get('action') == 'click' and re.fullmatch(r'(?:close(?: dialog)?(?: \(x\))?|dismiss|×)', str(step.get('name')), re.I):
            return cls(url)
        return None

    def verify(self, url: str, after: str, goal: str) -> bool:
        """Require the same results page, remaining links and disappearance of the overlay."""
        return bool(url == self.url and goal == 'SELECT_PRODUCT' and not _OVERLAY.search(after)
                    and re.search(r'(?im)^\s*-\s+link\b', after))


def eligible_lesson(row: dict[str, Any], goal: str, snapshot: str) -> bool:
    """Only inject a known advisory template when its actual precondition recurs."""
    return bool(isinstance(row, dict) and row.get('source') == 'verified_search_dismissal'
                and row.get('lesson') == ADVICE and goal == 'SELECT_PRODUCT' and _OVERLAY.search(snapshot))