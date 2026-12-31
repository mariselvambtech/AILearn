"""Session-local postconditions for single-query product price lookups."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

_PRICE = re.compile(r'(?:₹|\$|€|£|INR|USD|Rs\.?)\s*\d[\d,]*(?:\.\d{1,2})?', re.I)
_DETAIL = re.compile(r'\b(?:add to (?:cart|basket|bag)|buy now|product details|product specifications)\b', re.I)
_RESULTS = re.compile(r'\b(?:search results|results for|showing .{0,80}results|sort by)\b', re.I)


def _norm(value: Any) -> str:
    """Compare intentions independently of whitespace and case."""
    return ' '.join(str(value or '').casefold().split())


class TaskProgressLedger:
    """Track verified stages, never treating a successful keystroke as search evidence."""

    def __init__(self, task: str) -> None:
        """Opt in only for explicit single quoted searches requiring a product-page price."""
        queries = re.findall(r'''\bsearch\s+(?:for\s+)?["“']([^"”'\n]+)["”']''', task, re.I)
        self.query = _norm(queries[0]) if len(queries) == 1 and re.search(
            r'\b(?:product|item) (?:details? )?page\b', task, re.I
        ) and re.search(r'\bprice\b', task, re.I) else ''
        self.goal = 'SEARCH' if self.query else 'GENERAL'
        self.listing = self.detail = self.price = self.feedback = ''
        self.repeats = 0
        self.evidence = ''

    def observe(self, url: str, snapshot: str, title: str = '') -> None:
        """Re-evaluate stage on each fresh observation, including new tabs and regressions."""
        if not self.query:
            return
        try:
            page = urlsplit(url)
        except ValueError:
            self.goal, self.detail, self.price = 'SEARCH', '', ''
            return
        params = parse_qs(page.query)
        values = [v for k in ('q', 'query', 'search', 'keyword') for v in params.get(k, [])]
        match = self.query in map(_norm, values) if values else self.query in _norm(snapshot)
        previous = self.goal
        self.evidence = snapshot
        headings = ' '.join(re.findall(r'(?im)^\s*-\s+heading\b[^\n]*', snapshot))
        identity = _norm(f'{title or ""} {headings}')
        terms = set(re.findall(r'\w+', self.query)) - {'a', 'the', 'for', 'with', 'and', 'in', 'of'}
        related = any(re.search(rf'\b{re.escape(term)}s?\b', identity) for term in terms)
        if match and _RESULTS.search(snapshot) and re.search(r'\blink\b|\bproduct\b', snapshot, re.I):
            self.listing, self.detail, self.price = url, '', ''
            self.goal = 'SELECT_PRODUCT'
        elif (self.listing and related and url != self.listing and not _RESULTS.search(snapshot)
              and _DETAIL.search(snapshot) and _PRICE.search(snapshot)):
            if self.detail != url or self.price not in _PRICE.findall(snapshot):
                self.price = ''
            self.detail = url
            self.goal = 'SUMMARIZE' if self.price else 'EXTRACT_PRICE'
        else:
            self.goal, self.detail, self.price = 'SEARCH', '', ''
        if previous != self.goal:
            self.feedback, self.repeats = '', 0

    def extracted(self, value: str) -> None:
        """Accept a single visible monetary amount from this detail page only."""
        amounts = _PRICE.findall(value)
        if self.detail and len(amounts) == 1 and amounts[0] in _PRICE.findall(self.evidence):
            self.price, self.goal = amounts[0], 'SUMMARIZE'

    def reject(self, action: dict[str, Any]) -> str:
        """Prevent duplicate search operations and premature price completion."""
        if not self.query or not isinstance(action, dict):
            return ''
        kind = _norm(action.get('action'))
        target = action.get('target') or {}
        repeat = (kind.startswith(('type', 'fill', 'select_search')) and
                  _norm(action.get('text') or action.get('value')) == self.query)
        if kind == 'fill_form':
            repeat = any(isinstance(f, dict) and _norm(f.get('value') or f.get('text')) == self.query
                         for f in (action.get('fields') if isinstance(action.get('fields'), list) else []))
        if kind.startswith('click'):
            repeat = isinstance(target, dict) and any(_norm(target.get(k)).startswith('search')
                for k in ('placeholder', 'name', 'text', 'label'))
        if kind in ('press_key', 'presskey'):
            repeat = _norm(action.get('key') or 'Enter') == 'enter'
        if self.goal != 'SEARCH' and repeat:
            reason = 'Search already completed. Inspect matching product links, not the search field.'
        elif kind == 'done' and (not self.price or self.price not in _PRICE.findall(str(action.get('summary')))):
            reason = 'Need product-page extract_text evidence and the same displayed price in the summary.'
        elif kind in ('extract', 'extract_text') and not self.detail:
            reason = 'Open the matching product first; listing prices are insufficient.'
        else:
            return ''
        self.feedback = reason
        self.repeats += 1
        return reason

    def prompt(self) -> str:
        """Expose current obligations and corrective feedback without copying raw webpage text."""
        if not self.query:
            return ''
        hints = {
            'SEARCH': 'Submit the requested search once; verify results.',
            'SELECT_PRODUCT': 'Search verified. Do not search again. Dismiss suggestions with Escape if present. Inspect product links using findInSnapshot and click the first matching product, not an unrelated listing.',
            'EXTRACT_PRICE': 'Detail page detected. Verify the product matches. Use extract_text on the selling price only.',
            'SUMMARIZE': f'Include the product name, URL and extracted price {self.price} in done.summary.',
        }
        return f'\nCURRENT SUBGOAL: {self.goal}. {hints[self.goal]} {self.feedback}'