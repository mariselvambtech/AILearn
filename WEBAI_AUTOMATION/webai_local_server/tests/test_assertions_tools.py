"""
TDVC Unit and Live-DOM Tests for `webai_playwright.test_assertions`:
- generate_locator (13-tier LOCATOR_PRIORITY ranking, page verification, formatting, invalid targets)
- verify_element_visible (timeout validation, visibility checks, fallback targets, timeout/error safety)
- verify_list_visible (min_items & timeout validation, visible item counting, polling, error safety)
- verify_text_visible (text & timeout validation, exact vs substring, mock & wait_for handling)
- verify_value (timeout & expected validation, input_value, text_content fallback, exact/substring/mismatch)
- Live headless Chromium verification via synthetic `page.set_content(...)`
"""
from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest
from playwright.async_api import (
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

# Ensure webai_playwright_python is importable when running from webai_local_server/tests
REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

fallback_helpers = importlib.import_module("webai_playwright.fallback_helpers")
assertions_mod = importlib.import_module("webai_playwright.test_assertions")


class MockLocator:
    """Flexible mock Playwright Locator for unit-testing assertion helpers."""

    def __init__(
        self,
        key: str,
        *,
        visible: bool = True,
        count_value: Optional[int] = None,
        items_visible: Optional[List[bool]] = None,
        input_val: Optional[str] = None,
        input_val_error: Optional[Exception] = None,
        text_val: Optional[str] = None,
        text_val_error: Optional[Exception] = None,
        wait_error: Optional[Exception] = None,
        count_error: Optional[Exception] = None,
        has_wait_for: bool = True,
        has_input_value: bool = True,
    ) -> None:
        self.key = key
        self.visible = visible
        self.count_value = count_value
        self.items_visible = items_visible
        self.input_val = input_val
        self.input_val_error = input_val_error
        self.text_val = text_val
        self.text_val_error = text_val_error
        self.wait_error = wait_error
        self.count_error = count_error
        self._has_wait_for = has_wait_for
        self._has_input_value = has_input_value
        self.wait_calls: List[Dict[str, Any]] = []
        self.input_value_calls: List[Dict[str, Any]] = []
        self.text_content_calls: List[Dict[str, Any]] = []

    @property
    def first(self) -> "MockLocator":
        return self

    def nth(self, index: int) -> "MockLocator":
        item_vis = (
            self.items_visible[index]
            if self.items_visible is not None and 0 <= index < len(self.items_visible)
            else self.visible
        )
        return MockLocator(
            f"{self.key}[{index}]",
            visible=item_vis,
            input_val=self.input_val,
            text_val=self.text_val,
            has_wait_for=self._has_wait_for,
            has_input_value=self._has_input_value,
        )

    async def count(self) -> int:
        if self.count_error is not None:
            raise self.count_error
        if self.items_visible is not None:
            return len(self.items_visible)
        if self.count_value is not None:
            return self.count_value
        return 1 if self.visible else 0

    async def is_visible(self) -> bool:
        return self.visible

    def __getattr__(self, name: str) -> Any:
        if name == "wait_for" and self._has_wait_for:
            async def _wait_for(**kwargs: Any) -> None:
                self.wait_calls.append(kwargs)
                if self.wait_error is not None:
                    raise self.wait_error
            return _wait_for
        if name == "input_value" and self._has_input_value:
            async def _input_value(**kwargs: Any) -> str:
                self.input_value_calls.append(kwargs)
                if self.input_val_error is not None:
                    raise self.input_val_error
                return "" if self.input_val is None else self.input_val
            return _input_value
        raise AttributeError(f"{type(self).__name__!r} has no attribute {name!r}")

    async def text_content(self, **kwargs: Any) -> Optional[str]:
        self.text_content_calls.append(kwargs)
        if self.text_val_error is not None:
            raise self.text_val_error
        return self.text_val

    def or_(self, other: "MockLocator") -> "MockLocator":
        if (self.count_value is not None and self.count_value > 0) or self.visible:
            return self
        return other


class MockSimpleVisibilityLocator:
    """Minimal mock Locator exposing only `is_visible()` (no `wait_for` or `count`)."""

    def __init__(self, visible: bool) -> None:
        self._visible = visible

    @property
    def first(self) -> "MockSimpleVisibilityLocator":
        return self

    async def is_visible(self) -> bool:
        return self._visible


class MockPage:
    """Mock Playwright Page mapping locator calls to registered mock locators."""

    def __init__(self) -> None:
        self.context = None
        self.registry: Dict[str, Any] = {}
        self.calls: List[Tuple[str, Any]] = []

    def register(self, key: str, locator: Any) -> Any:
        self.registry[key] = locator
        return locator

    def _get(self, key: str) -> Any:
        if key in self.registry:
            return self.registry[key]
        return MockLocator(key, visible=False, count_value=0)

    def locator(self, selector: str) -> Any:
        self.calls.append(("locator", selector))
        return self._get(f"locator:{selector}")

    def get_by_test_id(self, test_id: str) -> Any:
        self.calls.append(("get_by_test_id", test_id))
        return self._get(f"test-id:{test_id}")

    def get_by_placeholder(self, placeholder: str, exact: bool = False) -> Any:
        self.calls.append(("get_by_placeholder", placeholder, exact))
        return self._get(f"placeholder:{placeholder}")

    def get_by_alt_text(self, alt: str, exact: bool = False) -> Any:
        self.calls.append(("get_by_alt_text", alt, exact))
        return self._get(f"alt:{alt}")

    def get_by_label(self, label: str, exact: bool = False) -> Any:
        self.calls.append(("get_by_label", label, exact))
        return self._get(f"label:{label}")

    def get_by_title(self, title: str, exact: bool = False) -> Any:
        self.calls.append(("get_by_title", title, exact))
        return self._get(f"title:{title}")

    def get_by_role(self, role: str, name: Optional[str] = None, exact: bool = False) -> Any:
        self.calls.append(("get_by_role", role, name, exact))
        return self._get(f"role:{role}:{name}")

    def get_by_text(self, text: str, exact: bool = False) -> Any:
        self.calls.append(("get_by_text", text, exact))
        return self._get(f"text:{text}:{exact}")


# =============================================================================
# 1. generate_locator tests
# =============================================================================


@pytest.mark.asyncio
async def test_generate_locator_formats_semantic_and_selector_targets() -> None:
    page = MockPage()

    cases: List[Tuple[Any, str, str]] = [
        ("#submit-btn", "locator('#submit-btn')", "css"),
        ("xpath=//button[@id='go']", "locator(\"xpath=//button[@id='go']\")", "xpath"),
        ({"by": "test-id", "value": "submit"}, "get_by_test_id('submit')", "test-id"),
        ({"by": "role", "role": "button", "name": "Save"}, "get_by_role('button', name='Save')", "role"),
        ({"by": "label", "label": "Email"}, "get_by_label('Email')", "label"),
        ({"by": "id", "id": "id"}, "locator('#id')", "id"),
        ({"by": "name", "name": "user"}, "locator('[name=\"user\"]')", "name"),
        ({"by": "xpath", "xpath": "//form/input"}, "locator('xpath=//form/input')", "xpath"),
        ({"by": "placeholder", "value": "Search..."}, "get_by_placeholder('Search...')", "placeholder"),
        ({"by": "text", "text": "Continue"}, "get_by_text('Continue')", "text"),
        ({"type": "aria-label", "value": "Close"}, "locator('[aria-label=\"Close\"]')", "aria-label"),
    ]

    for target, expected_loc, expected_strategy in cases:
        res = await assertions_mod.generate_locator(page, target)
        assert res["ok"] is True
        assert res["matched"] == expected_loc
        assert res["strategy"] == expected_strategy
        assert isinstance(res["detail"], str) and res["detail"]


@pytest.mark.asyncio
async def test_generate_locator_respects_all_13_locator_priority_tiers() -> None:
    page = MockPage()

    # Verify strict pairwise priority ordering across all 13 tiers from LOCATOR_PRIORITY
    ordered_tiers = sorted(
        fallback_helpers.LOCATOR_PRIORITY.items(),
        key=lambda kv: kv[1],
    )
    assert len(ordered_tiers) == 13

    for idx in range(len(ordered_tiers) - 1):
        higher_type, higher_rank = ordered_tiers[idx]
        lower_type, lower_rank = ordered_tiers[idx + 1]
        assert higher_rank < lower_rank

        # Supply lower-priority entry FIRST to ensure sorting picks higher-priority entry
        candidates = [
            {"type": lower_type, "value": f"val_{lower_type}"},
            {"type": higher_type, "value": f"val_{higher_type}"},
        ]
        res = await assertions_mod.generate_locator(page, candidates)
        assert res["ok"] is True
        assert res["strategy"] == higher_type


@pytest.mark.asyncio
async def test_generate_locator_prefers_highest_priority_valid_on_page() -> None:
    page = MockPage()
    # Highest-priority test-id does NOT match on page (count=0);
    # id and xpath DO match -> id (priority 1) must win over xpath (priority 12).
    page.register("test-id:missing-id", MockLocator("test-id:missing-id", visible=False, count_value=0))
    page.register("locator:#save-btn", MockLocator("locator:#save-btn", visible=True, count_value=1))
    page.register("locator:xpath=//button", MockLocator("locator:xpath=//button", visible=True, count_value=1))

    candidates = [
        {"type": "xpath", "value": "//button"},
        {"type": "test-id", "value": "missing-id"},
        {"type": "id", "value": "save-btn"},
    ]
    res = await assertions_mod.generate_locator(page, candidates)
    assert res["ok"] is True
    assert res["strategy"] == "id"
    assert res["matched"] == "locator('#save-btn')"

    # Visible match is preferred over a higher-priority hidden DOM match
    page.register("test-id:hidden-decoy", MockLocator("test-id:hidden-decoy", visible=False, count_value=1))
    res_vis_pref = await assertions_mod.generate_locator(
        page,
        [
            {"type": "test-id", "value": "hidden-decoy"},
            {"type": "id", "value": "save-btn"},
        ],
    )
    assert res_vis_pref["ok"] is True
    assert res_vis_pref["strategy"] == "id"

    # Works cleanly when page is None (static priority ranking + formatting)
    res_no_page = await assertions_mod.generate_locator(
        None,
        [{"type": "xpath", "value": "//a"}, {"type": "test-id", "value": "home-link"}],
    )
    assert res_no_page["ok"] is True
    assert res_no_page["strategy"] == "test-id"
    assert res_no_page["matched"] == "get_by_test_id('home-link')"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_target",
    [
        "",
        "   ",
        None,
        {},
        [],
        123,
        {"by": "unsupported", "value": "x"},
        {"by": "label", "label": "   "},
        {"type": "unknown", "value": "x"},
        {"type": "test-id", "value": ""},
        [{"type": "unknown", "value": "x"}],
        ["not-a-dict"],
    ],
)
async def test_generate_locator_rejects_empty_and_invalid_targets_gracefully(bad_target: Any) -> None:
    page = MockPage()
    res = await assertions_mod.generate_locator(page, bad_target)
    assert res["ok"] is False
    assert res["matched"] is None
    assert isinstance(res["detail"], str) and res["detail"]


# =============================================================================
# 2. verify_element_visible tests
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_timeout", [False, True, 0, -1, -500, "1000", 1.5, None])
async def test_verify_element_visible_validates_timeout_ms(bad_timeout: Any) -> None:
    page = MockPage()
    with pytest.raises(ValueError):
        await assertions_mod.verify_element_visible(page, "#ok", timeout_ms=bad_timeout)


@pytest.mark.asyncio
async def test_verify_element_visible_visible_hidden_fallback_and_errors() -> None:
    page = MockPage()
    page.register("locator:#banner", MockLocator("#banner", visible=True, count_value=1))
    res_ok = await assertions_mod.verify_element_visible(page, "#banner", timeout_ms=250)
    assert res_ok["ok"] is True
    assert res_ok["matched"] is True
    assert isinstance(res_ok["detail"], str)

    # Hidden element (wait_for succeeds as no-op mock, is_visible returns False)
    page.register("locator:#hidden", MockLocator("#hidden", visible=False, count_value=1))
    res_hidden = await assertions_mod.verify_element_visible(page, "#hidden", timeout_ms=100)
    assert res_hidden["ok"] is False
    assert res_hidden["matched"] is False

    # Fallback list: test-id times out / hidden, css is visible
    page.register(
        "test-id:missing",
        MockLocator("test-id:missing", visible=False, wait_error=PlaywrightTimeoutError("timed out")),
    )
    page.register("locator:.active-cta", MockLocator(".active-cta", visible=True, count_value=1))
    res_fb = await assertions_mod.verify_element_visible(
        page,
        [{"type": "test-id", "value": "missing"}, {"type": "css", "value": ".active-cta"}],
        timeout_ms=200,
    )
    assert res_fb["ok"] is True
    assert res_fb["matched"] is True

    # Timeout / PlaywrightError never crash
    for exc in (PlaywrightTimeoutError("wait timeout"), TimeoutError("std timeout"), PlaywrightError("detached")):
        page.register("locator:#boom", MockLocator("#boom", visible=False, wait_error=exc))
        res_err = await assertions_mod.verify_element_visible(page, "#boom", timeout_ms=100)
        assert res_err["ok"] is False
        assert res_err["matched"] is False
        assert isinstance(res_err["detail"], str) and res_err["detail"]

    # Simple mock without wait_for (only is_visible)
    page.register("label:Username", MockSimpleVisibilityLocator(visible=True))
    res_simple = await assertions_mod.verify_element_visible(
        page, {"by": "label", "label": "Username"}, timeout_ms=100
    )
    assert res_simple["ok"] is True
    assert res_simple["matched"] is True


# =============================================================================
# 3. verify_list_visible tests
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_min_items", [False, True, 0, -1, -3, "2", 2.5, None])
async def test_verify_list_visible_validates_min_items(bad_min_items: Any) -> None:
    page = MockPage()
    with pytest.raises(ValueError):
        await assertions_mod.verify_list_visible(page, "ul > li", min_items=bad_min_items)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_timeout", [False, True, 0, -10, "500", None])
async def test_verify_list_visible_validates_timeout_ms(bad_timeout: Any) -> None:
    page = MockPage()
    with pytest.raises(ValueError):
        await assertions_mod.verify_list_visible(page, "ul > li", min_items=1, timeout_ms=bad_timeout)


@pytest.mark.asyncio
async def test_verify_list_visible_counts_visible_items_polls_and_handles_errors() -> None:
    page = MockPage()

    # 3 items in DOM, all visible, min_items=2 -> ok=True, matched=3
    page.register("locator:.row", MockLocator(".row", items_visible=[True, True, True]))
    res_ok = await assertions_mod.verify_list_visible(page, ".row", min_items=2, timeout_ms=200)
    assert res_ok["ok"] is True
    assert res_ok["matched"] == 3

    # 4 items in DOM, only 1 visible, min_items=2 -> ok=False, matched=1
    page.register("locator:.partial", MockLocator(".partial", items_visible=[True, False, False, False]))
    res_partial = await assertions_mod.verify_list_visible(page, ".partial", min_items=2, timeout_ms=80)
    assert res_partial["ok"] is False
    assert res_partial["matched"] == 1

    # Dynamic async polling: grows from 1 visible item to 3 after 60ms
    dynamic_loc = MockLocator(".async-list", items_visible=[True])
    page.register("locator:.async-list", dynamic_loc)

    async def populate_later() -> None:
        await asyncio.sleep(0.06)
        dynamic_loc.items_visible = [True, True, True]

    task = asyncio.create_task(populate_later())
    res_polled = await assertions_mod.verify_list_visible(page, ".async-list", min_items=3, timeout_ms=800)
    await task
    assert res_polled["ok"] is True
    assert res_polled["matched"] == 3

    # PlaywrightError / TimeoutError caught cleanly
    page.register(
        "locator:.err-list",
        MockLocator(".err-list", count_error=PlaywrightTimeoutError("count timeout")),
    )
    res_err = await assertions_mod.verify_list_visible(page, ".err-list", min_items=1, timeout_ms=100)
    assert res_err["ok"] is False
    assert res_err["matched"] == 0
    assert isinstance(res_err["detail"], str) and res_err["detail"]


# =============================================================================
# 4. verify_text_visible tests
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_text", ["", "   ", None, 123, ["hi"]])
async def test_verify_text_visible_validates_text(bad_text: Any) -> None:
    page = MockPage()
    with pytest.raises(ValueError):
        await assertions_mod.verify_text_visible(page, bad_text)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_timeout", [False, True, 0, -5, "100", None])
async def test_verify_text_visible_validates_timeout_ms(bad_timeout: Any) -> None:
    page = MockPage()
    with pytest.raises(ValueError):
        await assertions_mod.verify_text_visible(page, "Hello", timeout_ms=bad_timeout)


@pytest.mark.asyncio
async def test_verify_text_visible_exact_and_mock_fallbacks() -> None:
    page = MockPage()
    page.register("text:Order Confirmed:False", MockLocator("text:Order Confirmed:False", visible=True))
    res_sub = await assertions_mod.verify_text_visible(page, "Order Confirmed", timeout_ms=200)
    assert res_sub["ok"] is True
    assert res_sub["matched"] == "Order Confirmed"

    # Exact flag forwarded to page.get_by_text
    page.register("text:Saved:True", MockLocator("text:Saved:True", visible=True))
    res_exact = await assertions_mod.verify_text_visible(page, "Saved", timeout_ms=200, exact=True)
    assert res_exact["ok"] is True
    assert res_exact["matched"] == "Saved"
    assert ("get_by_text", "Saved", True) in page.calls

    # Timeout returns ok=False, matched=None
    page.register(
        "text:Missing:False",
        MockLocator("text:Missing:False", visible=False, wait_error=PlaywrightTimeoutError("not found")),
    )
    res_miss = await assertions_mod.verify_text_visible(page, "Missing", timeout_ms=100)
    assert res_miss["ok"] is False
    assert res_miss["matched"] is None

    # Simple mock fallback without wait_for
    page.register("text:Simple:False", MockSimpleVisibilityLocator(visible=True))
    res_simple = await assertions_mod.verify_text_visible(page, "Simple", timeout_ms=100)
    assert res_simple["ok"] is True
    assert res_simple["matched"] == "Simple"


# =============================================================================
# 5. verify_value tests
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_timeout", [False, True, 0, -1, "200", None])
async def test_verify_value_validates_timeout_ms(bad_timeout: Any) -> None:
    page = MockPage()
    with pytest.raises(ValueError):
        await assertions_mod.verify_value(page, "#field", "abc", timeout_ms=bad_timeout)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_expected", [None, 123, ["abc"], {"v": 1}])
async def test_verify_value_validates_expected_type(bad_expected: Any) -> None:
    page = MockPage()
    with pytest.raises(ValueError):
        await assertions_mod.verify_value(page, "#field", bad_expected)


@pytest.mark.asyncio
async def test_verify_value_exact_substring_mismatch_fallback_and_timeout() -> None:
    page = MockPage()

    # Exact match on input_value
    page.register("locator:#email", MockLocator("#email", input_val="alice@example.test"))
    res_exact = await assertions_mod.verify_value(page, "#email", "alice@example.test", timeout_ms=200)
    assert res_exact["ok"] is True
    assert res_exact["matched"] == "alice@example.test"

    # Empty string expected on cleared input
    page.register("locator:#empty", MockLocator("#empty", input_val=""))
    res_empty = await assertions_mod.verify_value(page, "#empty", "", timeout_ms=200)
    assert res_empty["ok"] is True
    assert res_empty["matched"] == ""

    # Substring match (exact=False)
    res_sub = await assertions_mod.verify_value(
        page, "#email", "@example.test", timeout_ms=200, exact=False
    )
    assert res_sub["ok"] is True
    assert res_sub["matched"] == "alice@example.test"

    # Mismatch (exact=True) -> ok=False, matched=actual
    res_mismatch = await assertions_mod.verify_value(page, "#email", "bob@example.test", timeout_ms=200)
    assert res_mismatch["ok"] is False
    assert res_mismatch["matched"] == "alice@example.test"

    # Substring mismatch (exact=False)
    res_sub_miss = await assertions_mod.verify_value(
        page, "#email", "charlie", timeout_ms=200, exact=False
    )
    assert res_sub_miss["ok"] is False
    assert res_sub_miss["matched"] == "alice@example.test"

    # Fallback to text_content when input_value is unavailable on mock
    page.register(
        "locator:#badge-no-input-fn",
        MockLocator("#badge-no-input-fn", has_input_value=False, text_val="Status: Ready"),
    )
    res_tc_no_fn = await assertions_mod.verify_value(
        page, "#badge-no-input-fn", "Ready", timeout_ms=200, exact=False
    )
    assert res_tc_no_fn["ok"] is True
    assert res_tc_no_fn["matched"] == "Status: Ready"

    # Fallback to text_content when input_value raises PlaywrightError (non-input element)
    page.register(
        "locator:#non-input-div",
        MockLocator(
            "#non-input-div",
            input_val_error=PlaywrightError("Node is not an <input>, <textarea> or <select> element"),
            text_val="Total: $42.00",
        ),
    )
    res_tc_non_input = await assertions_mod.verify_value(
        page, "#non-input-div", "Total: $42.00", timeout_ms=200, exact=True
    )
    assert res_tc_non_input["ok"] is True
    assert res_tc_non_input["matched"] == "Total: $42.00"

    # Timeout on input_value never crashes and returns ok=False, matched=None
    page.register(
        "locator:#slow-input",
        MockLocator("#slow-input", input_val_error=PlaywrightTimeoutError("input_value timeout")),
    )
    res_to = await assertions_mod.verify_value(page, "#slow-input", "anything", timeout_ms=100)
    assert res_to["ok"] is False
    assert res_to["matched"] is None
    assert isinstance(res_to["detail"], str) and res_to["detail"]

    # Non-input PlaywrightError followed by text_content PlaywrightError also fails cleanly
    page.register(
        "locator:#broken-el",
        MockLocator(
            "#broken-el",
            input_val_error=PlaywrightError("not an input"),
            text_val_error=PlaywrightError("target closed"),
        ),
    )
    res_broken = await assertions_mod.verify_value(page, "#broken-el", "anything", timeout_ms=100)
    assert res_broken["ok"] is False
    assert res_broken["matched"] is None

    # Fallback list: first locator times out, second matches expected value
    page.register(
        "test-id:old-input",
        MockLocator("test-id:old-input", input_val_error=PlaywrightTimeoutError("missing")),
    )
    page.register("locator:#new-input", MockLocator("#new-input", input_val="Confirmed"))
    res_fb_val = await assertions_mod.verify_value(
        page,
        [{"type": "test-id", "value": "old-input"}, {"type": "id", "value": "new-input"}],
        "Confirmed",
        timeout_ms=200,
    )
    assert res_fb_val["ok"] is True
    assert res_fb_val["matched"] == "Confirmed"


# =============================================================================
# 6. Live Headless Chromium DOM Test (synthetic set_content)
# =============================================================================


@pytest.mark.asyncio
async def test_assertions_live_headless_chromium_dom() -> None:
    """Verify all 5 assertion helpers against a real headless Chromium DOM via set_content."""
    html = """
    <!DOCTYPE html>
    <html>
      <body>
        <main>
          <h1>Inventory Panel</h1>
          <label for="account-input">Account Name</label>
          <input id="account-input" name="account" value="Alpha-01" />
          <input id="blank-input" value="" />
          <button data-testid="save-action" id="save-btn">Save</button>
          <div id="hidden-box" style="display: none;">Secret Banner</div>
          <div id="status-pill">Status: Synced</div>
          <ul id="items-list">
            <li class="item">Item A</li>
            <li class="item">Item B</li>
            <li class="item" style="display: none;">Item Hidden</li>
            <li class="item">Item C</li>
          </ul>
        </main>
        <script>
          setTimeout(() => {
            const delayed = document.createElement('p');
            delayed.id = 'delayed-msg';
            delayed.textContent = 'Async Ready';
            document.body.appendChild(delayed);
          }, 80);
        </script>
      </body>
    </html>
    """
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content(html)

            # 1. generate_locator with live page verification (skips missing test-id, picks id over xpath)
            gen_res = await assertions_mod.generate_locator(
                page,
                [
                    {"type": "xpath", "value": "//input[@id='account-input']"},
                    {"type": "test-id", "value": "does-not-exist"},
                    {"type": "id", "value": "account-input"},
                ],
            )
            assert gen_res["ok"] is True
            assert gen_res["strategy"] == "id"
            assert gen_res["matched"] == "locator('#account-input')"

            # 2. verify_element_visible: visible, hidden, missing timeout, and delayed async reveal
            vis_ok = await assertions_mod.verify_element_visible(
                page, {"by": "role", "role": "button", "name": "Save"}, timeout_ms=1500
            )
            assert vis_ok["ok"] is True and vis_ok["matched"] is True

            vis_hidden = await assertions_mod.verify_element_visible(
                page, "#hidden-box", timeout_ms=150
            )
            assert vis_hidden["ok"] is False and vis_hidden["matched"] is False

            vis_missing = await assertions_mod.verify_element_visible(
                page, "#never-appears", timeout_ms=120
            )
            assert vis_missing["ok"] is False and vis_missing["matched"] is False

            vis_delayed = await assertions_mod.verify_element_visible(
                page, "#delayed-msg", timeout_ms=1500
            )
            assert vis_delayed["ok"] is True and vis_delayed["matched"] is True

            # 3. verify_list_visible: 3 of 4 <li> items are visible (1 is display:none)
            list_ok = await assertions_mod.verify_list_visible(
                page, "#items-list > li.item", min_items=3, timeout_ms=1000
            )
            assert list_ok["ok"] is True
            assert list_ok["matched"] == 3

            list_fail = await assertions_mod.verify_list_visible(
                page, "#items-list > li.item", min_items=4, timeout_ms=150
            )
            assert list_fail["ok"] is False
            assert list_fail["matched"] == 3

            # 4. verify_text_visible: substring vs exact
            txt_ok = await assertions_mod.verify_text_visible(
                page, "Inventory", timeout_ms=1000, exact=False
            )
            assert txt_ok["ok"] is True and txt_ok["matched"] == "Inventory"

            txt_exact_fail = await assertions_mod.verify_text_visible(
                page, "Inventory", timeout_ms=150, exact=True
            )
            assert txt_exact_fail["ok"] is False and txt_exact_fail["matched"] is None

            # 5. verify_value: <input> exact/substring/mismatch, cleared input, and <div> text_content fallback
            val_input = await assertions_mod.verify_value(
                page, {"by": "label", "label": "Account Name"}, "Alpha-01", timeout_ms=1000
            )
            assert val_input["ok"] is True and val_input["matched"] == "Alpha-01"

            val_sub = await assertions_mod.verify_value(
                page, "#account-input", "Alpha", timeout_ms=1000, exact=False
            )
            assert val_sub["ok"] is True and val_sub["matched"] == "Alpha-01"

            val_mismatch = await assertions_mod.verify_value(
                page, "#account-input", "Beta-02", timeout_ms=1000
            )
            assert val_mismatch["ok"] is False and val_mismatch["matched"] == "Alpha-01"

            val_cleared = await assertions_mod.verify_value(
                page, "#blank-input", "", timeout_ms=1000
            )
            assert val_cleared["ok"] is True and val_cleared["matched"] == ""

            val_div = await assertions_mod.verify_value(
                page, "#status-pill", "Synced", timeout_ms=1000, exact=False
            )
            assert val_div["ok"] is True and val_div["matched"] == "Status: Synced"
        finally:
            await browser.close()
