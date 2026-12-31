from typing import Any, Dict, List
from unittest.mock import patch

import pytest

from webai_local_server import local_webai_server_guided as srv
from webai_local_server.local_webai_server_guided import (
    annotate_aria_snapshot_refs,
    build_aria_freeform_context,
)
from webai_local_server.snapshot_search import (
    find_in_snapshot,
    resolve_aria_snapshot_mode,
)


SAMPLE_SNAPSHOT = (
    "- document:\n"
    '  - banner:\n'
    '    - link "Home" [ref=e1]\n'
    '    - link "Pricing" [ref=e2]\n'
    '    - link "Docs" [ref=e3]\n'
    '  - navigation:\n'
    '    - textbox "Search docs" [ref=e4]\n'
    '    - button "Go" [ref=e5]\n'
    '  - main:\n'
    '    - heading "Dashboard" [level=1]\n'
    '    - paragraph: "Welcome back"\n'
    '    - region "Cart Summary":\n'
    '      - text: "Subtotal: $42.00"\n'
    '      - button "Checkout" [ref=e6]\n'
    '      - button "Clear Cart" [ref=e7]\n'
    '  - contentinfo:\n'
    '    - link "Privacy Policy" [ref=e8]\n'
)


def test_find_in_snapshot_hit_preserves_refs_and_context_window() -> None:
    """find_in_snapshot returns matching line with surrounding context and preserved [ref=eN] IDs."""
    result = find_in_snapshot(SAMPLE_SNAPSHOT, "Checkout", context_lines=1, max_matches=10)

    assert 'button "Checkout" [ref=e6]' in result
    assert 'Subtotal: $42.00' in result
    assert 'button "Clear Cart" [ref=e7]' in result
    assert 'link "Home" [ref=e1]' not in result
    assert "---" not in result


def test_find_in_snapshot_merges_overlapping_and_separates_gapped_ranges() -> None:
    """Overlapping/adjacent match windows merge cleanly; gapped ranges use '---' separator."""
    # Match 1: "Pricing" (line index 3), Match 2: "Docs" (line index 4) -> adjacent/overlapping
    # Match 3: "Privacy Policy" (last line, index 16) -> separated by a gap
    result = find_in_snapshot(
        SAMPLE_SNAPSHOT,
        r"Pricing|Docs|Privacy Policy",
        context_lines=1,
        max_matches=10,
    )

    sections = result.split("\n---\n")
    assert len(sections) == 2

    first_section = sections[0]
    assert 'link "Home" [ref=e1]' in first_section
    assert 'link "Pricing" [ref=e2]' in first_section
    assert 'link "Docs" [ref=e3]' in first_section
    assert 'textbox "Search docs" [ref=e4]' in first_section

    second_section = sections[1]
    assert "- contentinfo:" in second_section
    assert 'link "Privacy Policy" [ref=e8]' in second_section


def test_find_in_snapshot_miss_returns_helpful_message() -> None:
    """Misses return a clean, helpful message without raising."""
    result = find_in_snapshot(SAMPLE_SNAPSHOT, "NonExistentWidget", context_lines=2, max_matches=20)

    assert isinstance(result, str)
    assert result.strip() != ""
    assert "no matches" in result.lower()
    assert "NonExistentWidget" in result


def test_find_in_snapshot_case_insensitive_and_annotated_integration() -> None:
    """Case-insensitive search works across annotated snapshots and preserves [ref=eN]."""
    raw_tree = (
        "- main:\n"
        '  - textbox "Email Address"\n'
        '  - button "Submit Order"\n'
        '  - link "Cancel"\n'
    )
    annotated, ref_map = annotate_aria_snapshot_refs(raw_tree)
    result = find_in_snapshot(annotated, "submit order", context_lines=0, max_matches=5)

    assert 'button "Submit Order" [ref=e2]' in result
    assert ref_map["e2"] == {"by": "role", "role": "button", "name": "Submit Order", "exact": True}


def test_find_in_snapshot_max_matches_capping() -> None:
    """Results are capped at max_matches and indicate truncation cleanly."""
    lines = [f'  - button "Item {i}" [ref=e{i}]' for i in range(1, 15)]
    snapshot = "- list:\n" + "\n".join(lines)

    result = find_in_snapshot(snapshot, r"Item \d+", context_lines=0, max_matches=3)

    assert 'button "Item 1" [ref=e1]' in result
    assert 'button "Item 2" [ref=e2]' in result
    assert 'button "Item 3" [ref=e3]' in result
    assert 'button "Item 4" [ref=e4]' not in result
    assert "capped" in result.lower() or "3" in result


def test_find_in_snapshot_empty_snapshot_and_empty_query() -> None:
    """Empty or whitespace-only snapshot or query returns a clean helpful message."""
    empty_snap_msg = find_in_snapshot("", "Submit")
    ws_snap_msg = find_in_snapshot("   \n  ", "Submit")
    empty_query_msg = find_in_snapshot(SAMPLE_SNAPSHOT, "")
    ws_query_msg = find_in_snapshot(SAMPLE_SNAPSHOT, "   ")

    for msg in (empty_snap_msg, ws_snap_msg):
        assert isinstance(msg, str) and "empty" in msg.lower()
    for msg in (empty_query_msg, ws_query_msg):
        assert isinstance(msg, str) and "empty" in msg.lower()


def test_find_in_snapshot_invalid_regex_falls_back_to_literal_substring() -> None:
    """Malformed regex queries fall back to escaped literal substring matching."""
    snapshot = (
        "- main:\n"
        '  - link "Home" [ref=e1]\n'
        '  - text: "Price (USD): $19.99"\n'
        '  - button "Save *Draft" [ref=e2]\n'
    )

    ref_literal = find_in_snapshot(snapshot, "[ref=e1", context_lines=0)
    assert 'link "Home" [ref=e1]' in ref_literal

    paren_literal = find_in_snapshot(snapshot, "Price (USD", context_lines=0)
    assert "Price (USD): $19.99" in paren_literal

    star_literal = find_in_snapshot(snapshot, "*Draft", context_lines=0)
    assert 'button "Save *Draft" [ref=e2]' in star_literal


def test_find_in_snapshot_invalid_bounds_raise_value_error() -> None:
    """Negative context_lines or non-positive max_matches raise ValueError."""
    with pytest.raises(ValueError):
        find_in_snapshot(SAMPLE_SNAPSHOT, "Home", context_lines=-1)
    with pytest.raises(ValueError):
        find_in_snapshot(SAMPLE_SNAPSHOT, "Home", max_matches=0)


def test_resolve_aria_snapshot_mode_default_on_and_opt_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default-ON semantics: True by default, opt-out via WEBAI_ARIA_SNAPSHOT_MODE='false' or options."""
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)

    # Default is ON
    assert resolve_aria_snapshot_mode() is True
    assert resolve_aria_snapshot_mode(options={}) is True

    # Opt-out via environment variable
    monkeypatch.setenv("WEBAI_ARIA_SNAPSHOT_MODE", "false")
    assert resolve_aria_snapshot_mode() is False
    assert resolve_aria_snapshot_mode(env_val="0") is False
    assert resolve_aria_snapshot_mode(env_val="off") is False

    # Request options override environment variable
    assert resolve_aria_snapshot_mode(options={"aria_snapshot_mode": True}) is True

    monkeypatch.setenv("WEBAI_ARIA_SNAPSHOT_MODE", "true")
    assert resolve_aria_snapshot_mode(options={"aria_snapshot_mode": False}) is False
    assert resolve_aria_snapshot_mode(options={"aria_snapshot_mode": "false"}) is False


def test_vision_dom_fallback_when_aria_snapshot_empty_or_fails() -> None:
    """Empty, None, or invalid ARIA snapshots fall back to DOM/Vision compact context and clear refs."""
    elements: List[Dict[str, Any]] = [
        {"container": "main", "tag": "button", "role": "button", "text": "Continue", "ariaLabel": "Continue"}
    ]

    for bad_snapshot in (None, "", "   ", {}, [], 12345):
        ref_map: Dict[str, Dict[str, Any]] = {"stale": {"by": "role", "role": "button", "name": "Old"}}
        ctx = build_aria_freeform_context(
            url="https://example.com/checkout",
            title="Checkout",
            elements=elements,
            aria_snapshot=bad_snapshot,
            ref_map_out=ref_map,
        )
        assert "VISIBLE INTERACTIVE ELEMENTS (partial):" in ctx
        assert "Continue" in ctx
        assert ref_map == {}

    # Also verify fallback via mocked _compact_context when snapshot retrieval fails
    with patch.object(srv, "_compact_context", return_value="DOM_VISION_FALLBACK") as mock_compact:
        ctx = build_aria_freeform_context(
            url="https://example.com",
            title="Fallback",
            elements=elements,
            aria_snapshot=None,
        )
        assert ctx == "DOM_VISION_FALLBACK"
        mock_compact.assert_called_once_with("https://example.com", "Fallback", elements)

    # Empty snapshot passed to find_in_snapshot also handles gracefully
    assert "empty" in find_in_snapshot("", "Continue").lower()
