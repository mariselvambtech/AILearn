"""
Phase 3 tests and helpers for the Golden E2E Test Site & Baseline Snapshot.

Provides a deterministic local HTTP server context manager (`serve_golden_site`),
normalized ARIA snapshot hashing (`compute_aria_snapshot_hash`), baseline JSON
schema builder (`build_baseline_schema`), static asset validation, and an
end-to-end Playwright verification suite (`test_golden_site_playwright_e2e`).
"""
from __future__ import annotations

import functools
import hashlib
import http.server
import json
import re
import sys
import threading
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

GOLDEN_SITE_DIR: Path = Path(__file__).resolve().parent / "golden_site"

BASELINE_SCHEMA_KEYS: Tuple[str, ...] = (
    "runtime",
    "gate3_pytest",
    "gate4_golden_e2e",
    "aria_snapshot_hash",
    "warnings",
)

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


class _QuietGoldenHTTPHandler(http.server.SimpleHTTPRequestHandler):
    """Static HTTP handler serving golden_site assets without noisy stderr logs."""

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress default HTTP request logging during pytest runs."""
        return None


@contextmanager
def serve_golden_site(site_dir: Optional[Path] = None) -> Iterator[str]:
    """Serve ``golden_site/`` over HTTP on ``127.0.0.1`` using ephemeral port ``0``.

    Args:
        site_dir: Optional directory containing ``index.html`` and assets.
            Defaults to :data:`GOLDEN_SITE_DIR`.

    Yields:
        The base HTTP URL (e.g. ``http://127.0.0.1:54321``).

    Raises:
        FileNotFoundError: If ``site_dir`` does not exist or is not a directory.
    """
    resolved_dir = (site_dir or GOLDEN_SITE_DIR).resolve()
    if not resolved_dir.is_dir():
        raise FileNotFoundError(f"Golden site directory not found: {resolved_dir}")

    handler_factory = functools.partial(
        _QuietGoldenHTTPHandler,
        directory=str(resolved_dir),
    )
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_factory)
    host, port = server.server_address[:2]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5.0)


@pytest.fixture
def golden_site_url() -> Iterator[str]:
    """Pytest fixture yielding the ephemeral URL of the served golden site."""
    with serve_golden_site() as base_url:
        yield base_url


def compute_aria_snapshot_hash(snapshot_text: str) -> str:
    """Compute a deterministic SHA-256 hex digest for an ARIA snapshot string.

    Normalizes CRLF/CR line endings to LF, drops blank lines, preserves leading
    indentation (converting tabs to two spaces), strips trailing whitespace, and
    collapses internal whitespace runs within each line.

    Args:
        snapshot_text: Raw ARIA snapshot text returned by Playwright.

    Returns:
        Lowercase 64-character SHA-256 hexadecimal digest.

    Raises:
        TypeError: If ``snapshot_text`` is not a string.
    """
    if not isinstance(snapshot_text, str):
        raise TypeError("snapshot_text must be a str")

    normalized_lines: List[str] = []
    unified = snapshot_text.replace("\r\n", "\n").replace("\r", "\n")
    for raw_line in unified.split("\n"):
        stripped_end = raw_line.rstrip()
        if not stripped_end:
            continue
        leading_len = len(stripped_end) - len(stripped_end.lstrip(" \t"))
        leading = stripped_end[:leading_len].replace("\t", "  ")
        body = " ".join(stripped_end[leading_len:].split())
        normalized_lines.append(f"{leading}{body}")

    normalized_payload = "\n".join(normalized_lines)
    return hashlib.sha256(normalized_payload.encode("utf-8")).hexdigest()


def build_baseline_schema(
    runtime: Dict[str, Any],
    gate3_pytest: Dict[str, Any],
    gate4_golden_e2e: Dict[str, Any],
    aria_snapshot_hash: str,
    warnings: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Validate and construct the ``baseline.json`` dictionary structure.

    Args:
        runtime: Runtime environment metadata (e.g., Python and Playwright versions).
        gate3_pytest: Summary dictionary for Gate 3 unit/integration pytest checks.
        gate4_golden_e2e: Summary dictionary for Gate 4 golden site E2E verification.
        aria_snapshot_hash: Lowercase 64-character SHA-256 hex digest from
            :func:`compute_aria_snapshot_hash`.
        warnings: Optional list of warning strings recorded during baseline capture.

    Returns:
        Dictionary whose keys strictly match :data:`BASELINE_SCHEMA_KEYS`.

    Raises:
        TypeError: If section payloads or ``warnings`` have invalid types.
        ValueError: If ``runtime`` is empty or ``aria_snapshot_hash`` is not a
            valid 64-character lowercase SHA-256 hex digest.
    """
    if not isinstance(runtime, dict) or not runtime:
        raise ValueError("runtime must be a non-empty dictionary")
    if not isinstance(gate3_pytest, dict):
        raise TypeError("gate3_pytest must be a dictionary")
    if not isinstance(gate4_golden_e2e, dict):
        raise TypeError("gate4_golden_e2e must be a dictionary")
    if not isinstance(aria_snapshot_hash, str) or not _SHA256_HEX_RE.fullmatch(aria_snapshot_hash):
        raise ValueError("aria_snapshot_hash must be a 64-character lowercase hex SHA-256 string")

    resolved_warnings: List[str] = [] if warnings is None else list(warnings)
    if not isinstance(resolved_warnings, list) or not all(isinstance(item, str) for item in resolved_warnings):
        raise TypeError("warnings must be a list of strings")

    payload: Dict[str, Any] = {
        "runtime": dict(runtime),
        "gate3_pytest": dict(gate3_pytest),
        "gate4_golden_e2e": dict(gate4_golden_e2e),
        "aria_snapshot_hash": aria_snapshot_hash,
        "warnings": resolved_warnings,
    }
    assert tuple(payload.keys()) == BASELINE_SCHEMA_KEYS
    return payload


def test_golden_site_assets_and_13_locators() -> None:
    """Verify golden site files exist, are self-contained, and cover all 13 locators."""
    from webai_playwright.fallback_helpers import LOCATOR_PRIORITY

    index_path = GOLDEN_SITE_DIR / "index.html"
    sample_path = GOLDEN_SITE_DIR / "sample_download.txt"

    assert index_path.is_file(), f"Missing {index_path}"
    assert sample_path.is_file(), f"Missing {sample_path}"

    html = index_path.read_text(encoding="utf-8")
    sample_text = sample_path.read_text(encoding="utf-8")
    assert len(sample_text.strip()) > 0

    # Must be strictly self-contained with zero external network/CDN calls
    lowered = html.lower()
    assert "http://" not in lowered
    assert "https://" not in lowered
    assert "cdn" not in lowered

    expected_markers: Dict[str, str] = {
        "test-id": 'data-testid="operator-input"',
        "id": 'id="operator-input"',
        "name": 'name="operator"',
        "href": 'href="index.html?tab=opened"',
        "placeholder": 'placeholder="Enter operator handle"',
        "alt": 'alt="Golden Verification Badge"',
        "aria-label": 'aria-label="Golden Execution Notes"',
        "title": 'title="Hover hint for execution notes"',
        "label": '<label for="operator-input">Operator Name</label>',
        "css": 'class="golden-css-action"',
        "role": 'role="switch"',
        "text": ">Submit Golden Form</button>",
        "xpath": 'data-xpath-marker="golden-xpath-target"',
    }
    assert set(expected_markers.keys()) == set(LOCATOR_PRIORITY.keys())
    for strategy, marker in expected_markers.items():
        assert marker in html, f"Missing locator strategy '{strategy}' marker: {marker}"

    # Verify target="_blank", multi-row table, and download link markers
    assert 'target="_blank"' in html
    assert '<a' in html and 'href="sample_download.txt"' in html
    assert 'download="sample_download.txt"' in html
    assert 'data-testid="download-sample"' in html
    assert "<thead>" in html
    assert html.count("<tr>") >= 4  # 1 header row + at least 3 data rows


def test_serve_golden_site_http_200(golden_site_url: str) -> None:
    """Verify ``serve_golden_site`` serves ``index.html`` and ``sample_download.txt`` over HTTP 200."""
    with urllib.request.urlopen(f"{golden_site_url}/index.html", timeout=5.0) as resp:
        assert resp.status == 200
        body = resp.read().decode("utf-8")
        assert "WebAI Golden Baseline E2E Site" in body

    with urllib.request.urlopen(f"{golden_site_url}/sample_download.txt", timeout=5.0) as resp:
        assert resp.status == 200
        downloaded = resp.read().decode("utf-8")
        expected = (GOLDEN_SITE_DIR / "sample_download.txt").read_text(encoding="utf-8")
        assert downloaded == expected


def test_compute_aria_snapshot_hash_and_baseline_schema() -> None:
    """Verify normalized SHA-256 ARIA snapshot hashing and baseline schema validation."""
    snapshot_lf = (
        '- heading "WebAI Golden Baseline E2E Site" [level=1]\n'
        '- textbox "Operator Name"\n'
        '- button "Submit Golden Form"\n'
    )
    snapshot_crlf = (
        '- heading "WebAI Golden Baseline E2E Site" [level=1]   \r\n'
        '\r\n'
        '- textbox   "Operator Name"\t\r\n'
        '- button "Submit Golden Form"  \r\n'
    )
    snapshot_changed = (
        '- heading "WebAI Golden Baseline E2E Site" [level=1]\n'
        '- textbox "Operator Name"\n'
        '- button "Submit Changed Form"\n'
    )

    hash_a = compute_aria_snapshot_hash(snapshot_lf)
    hash_b = compute_aria_snapshot_hash(snapshot_crlf)
    hash_c = compute_aria_snapshot_hash(snapshot_changed)

    assert _SHA256_HEX_RE.fullmatch(hash_a) is not None
    assert hash_a == hash_b
    assert hash_a != hash_c

    assert BASELINE_SCHEMA_KEYS == (
        "runtime",
        "gate3_pytest",
        "gate4_golden_e2e",
        "aria_snapshot_hash",
        "warnings",
    )

    baseline = build_baseline_schema(
        runtime={"python": "3.12", "platform": "win32"},
        gate3_pytest={"passed": 10, "failed": 0},
        gate4_golden_e2e={"status": "passed", "locators_verified": 13},
        aria_snapshot_hash=hash_a,
        warnings=[],
    )
    assert tuple(baseline.keys()) == BASELINE_SCHEMA_KEYS
    assert baseline["aria_snapshot_hash"] == hash_a
    serialized = json.dumps(baseline)
    assert json.loads(serialized) == baseline

    with pytest.raises(ValueError):
        build_baseline_schema(
            runtime={},
            gate3_pytest={},
            gate4_golden_e2e={},
            aria_snapshot_hash=hash_a,
        )

    with pytest.raises(ValueError):
        build_baseline_schema(
            runtime={"python": "3.12"},
            gate3_pytest={},
            gate4_golden_e2e={},
            aria_snapshot_hash="not-a-sha256",
        )

    with pytest.raises(TypeError):
        build_baseline_schema(
            runtime={"python": "3.12"},
            gate3_pytest={},
            gate4_golden_e2e={},
            aria_snapshot_hash=hash_a,
            warnings=["ok", 123],  # type: ignore[list-item]
        )


def test_golden_site_playwright_e2e(golden_site_url: str, tmp_path: Path) -> None:
    """Run headless Chromium E2E checks against the local golden site or skip cleanly."""
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        pytest.skip(f"Playwright package unavailable: {exc}")

    index_url = f"{golden_site_url}/index.html"

    try:
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(headless=True)
            except (PlaywrightError, OSError) as exc:
                pytest.skip(f"Playwright Chromium binary unavailable: {exc}")

            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            try:
                page.goto(index_url, wait_until="domcontentloaded")

                # 1. Verify ARIA snapshot determinism across clean loads
                snapshot_first = page.locator("body").aria_snapshot()
                hash_first = compute_aria_snapshot_hash(snapshot_first)
                page.goto(index_url, wait_until="domcontentloaded")
                snapshot_second = page.locator("body").aria_snapshot()
                hash_second = compute_aria_snapshot_hash(snapshot_second)
                assert len(snapshot_first.strip()) > 0
                assert hash_first == hash_second

                # 2. Verify all 13 LOCATOR_PRIORITY strategies resolve to a unique element
                locator_probes = [
                    page.get_by_test_id("operator-input"),
                    page.locator("#operator-input"),
                    page.locator("[name='operator']"),
                    page.locator("[href='index.html?tab=opened']"),
                    page.get_by_placeholder("Enter operator handle"),
                    page.get_by_alt_text("Golden Verification Badge", exact=True),
                    page.get_by_label("Golden Execution Notes", exact=True),
                    page.get_by_title("Hover hint for execution notes", exact=True),
                    page.get_by_label("Operator Name"),
                    page.locator(".golden-css-action"),
                    page.get_by_role("switch", name="Deterministic Mode Switch"),
                    page.get_by_text("Submit Golden Form"),
                    page.locator("xpath=//section[@data-section='golden-form']//button[@data-xpath-marker='golden-xpath-target']"),
                ]
                assert len(locator_probes) == 13
                for probe in locator_probes:
                    assert probe.count() == 1
                    assert probe.is_visible()

                # 3. Verify form fill, switch toggle, and submit status banner
                page.get_by_label("Operator Name").fill("alice")
                page.get_by_test_id("environment-select").select_option("production")
                page.get_by_label("Golden Execution Notes", exact=True).fill("smoke-run")
                page.get_by_role("switch", name="Deterministic Mode Switch").click()
                assert page.get_by_role("switch", name="Deterministic Mode Switch").get_attribute("aria-checked") == "true"

                page.locator(".golden-css-action").click()
                status_text = page.get_by_test_id("form-status").inner_text()
                assert status_text == "Form submitted: alice | production | smoke-run"

                # 4. Verify multi-row table columns and rows
                headers = page.locator("#golden-table thead th").all_inner_texts()
                assert headers == ["ID", "Item", "Status", "Amount"]
                row_count = page.locator("#golden-table tbody tr").count()
                assert row_count >= 3

                # 5. Verify target="_blank" tab-switch flow
                with context.expect_page() as new_page_info:
                    page.get_by_test_id("open-new-tab-link").click()
                opened_tab = new_page_info.value
                opened_tab.wait_for_load_state("domcontentloaded")
                assert "tab=opened" in opened_tab.url
                assert opened_tab.get_by_test_id("tab-feedback").is_visible()
                assert "tab=opened" in opened_tab.get_by_test_id("tab-feedback").inner_text()
                opened_tab.close()

                # 6. Verify sample_download.txt download
                with page.expect_download() as download_info:
                    page.get_by_test_id("download-sample").click()
                download = download_info.value
                downloaded_path = tmp_path / download.suggested_filename
                download.save_as(str(downloaded_path))
                expected_bytes = (GOLDEN_SITE_DIR / "sample_download.txt").read_bytes()
                assert downloaded_path.read_bytes() == expected_bytes

                # 7. Verify baseline schema accepts the live ARIA snapshot hash
                baseline = build_baseline_schema(
                    runtime={"python": sys.version.split()[0], "browser": browser.version},
                    gate3_pytest={"status": "verified"},
                    gate4_golden_e2e={"status": "passed", "table_rows": row_count},
                    aria_snapshot_hash=hash_first,
                    warnings=[],
                )
                assert baseline["aria_snapshot_hash"] == hash_first
            finally:
                context.close()
                browser.close()
    except PlaywrightError as exc:
        pytest.fail(f"Golden site Playwright E2E failed: {exc}")
