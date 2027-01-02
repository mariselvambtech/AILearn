"""
TDVC Unit & Live-Chromium Tests for ``webai_playwright.visual_debug``:
- Low-level mouse primitives (mouse_down, mouse_up, mouse_move_xy, mouse_drag_xy)
  with strict validation (bool, non-numeric, NaN, Inf, < 0, > 16384, invalid button,
  steps/click_count bounds).
- Visual debug annotations (highlight_element, annotate_page, clear_annotations)
  with non-destructive pointer-events: none fixed overlays tagged
  data-webai-debug-overlay="1" and zero mutation to target DOM elements.
"""
from __future__ import annotations

import asyncio
import importlib
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from playwright.async_api import async_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

visual_debug = importlib.import_module("webai_playwright.visual_debug")


class FakeMouse:
    """Mock Playwright Mouse recording every low-level call in exact order."""

    def __init__(self) -> None:
        self.calls: List[Tuple[str, Tuple[Any, ...], Dict[str, Any]]] = []

    async def move(self, x: float, y: float, *, steps: Optional[int] = None) -> None:
        kwargs: Dict[str, Any] = {}
        if steps is not None:
            kwargs["steps"] = steps
        self.calls.append(("move", (x, y), kwargs))

    async def down(
        self,
        *,
        button: Optional[str] = None,
        click_count: Optional[int] = None,
    ) -> None:
        kwargs: Dict[str, Any] = {}
        if button is not None:
            kwargs["button"] = button
        if click_count is not None:
            kwargs["click_count"] = click_count
        self.calls.append(("down", (), kwargs))

    async def up(
        self,
        *,
        button: Optional[str] = None,
        click_count: Optional[int] = None,
    ) -> None:
        kwargs: Dict[str, Any] = {}
        if button is not None:
            kwargs["button"] = button
        if click_count is not None:
            kwargs["click_count"] = click_count
        self.calls.append(("up", (), kwargs))


class FakeLocator:
    """Mock Playwright Locator supporting .first and .bounding_box(timeout=...)."""

    def __init__(
        self,
        bbox: Optional[Dict[str, float]] = None,
        *,
        error: Optional[Exception] = None,
    ) -> None:
        self._bbox = bbox
        self._error = error
        self.bounding_box_calls: List[Optional[int]] = []

    @property
    def first(self) -> "FakeLocator":
        return self

    async def bounding_box(self, *, timeout: Optional[int] = None) -> Optional[Dict[str, float]]:
        self.bounding_box_calls.append(timeout)
        if self._error is not None:
            raise self._error
        return dict(self._bbox) if self._bbox is not None else None


class FakePage:
    """Mock Playwright Page for mouse primitive and visual overlay unit tests."""

    def __init__(self) -> None:
        self.mouse = FakeMouse()
        self.locators: Dict[str, FakeLocator] = {}
        self.evaluate_calls: List[Tuple[str, Any]] = []
        self.overlays_in_store: List[Dict[str, Any]] = []

    def locator(self, selector: str) -> FakeLocator:
        return self.locators.get(selector, FakeLocator(error=PlaywrightTimeoutError("not found")))

    def get_by_role(self, role: str, name: Optional[str] = None, exact: bool = False) -> FakeLocator:
        key = f"role:{role}:{name}:{exact}"
        return self.locators.get(key, FakeLocator(error=PlaywrightTimeoutError("not found")))

    def get_by_text(self, text: str, exact: bool = False) -> FakeLocator:
        key = f"text:{text}:{exact}"
        return self.locators.get(key, FakeLocator(error=PlaywrightTimeoutError("not found")))

    async def evaluate(self, expression: str, arg: Any = None) -> Any:
        self.evaluate_calls.append((expression, arg))
        if isinstance(arg, str) and arg == visual_debug.DEBUG_OVERLAY_ATTR:
            removed = len(self.overlays_in_store)
            self.overlays_in_store.clear()
            return removed
        if isinstance(arg, dict) and "overlays" in arg:
            items = list(arg.get("overlays") or [])
            self.overlays_in_store.extend(items)
            return len(items)
        return 0


def test_debug_overlay_attr_constant() -> None:
    """DEBUG_OVERLAY_ATTR matches the exact contract attribute name."""
    assert visual_debug.DEBUG_OVERLAY_ATTR == "data-webai-debug-overlay"


def test_mouse_primitives_happy_paths() -> None:
    """mouse_down, mouse_up, mouse_move_xy, and mouse_drag_xy invoke expected mouse calls."""
    page = FakePage()

    res_down = asyncio.run(visual_debug.mouse_down(page, button="right", click_count=2))
    assert res_down["ok"] is True
    assert res_down["button"] == "right"
    assert res_down["click_count"] == 2

    res_up = asyncio.run(visual_debug.mouse_up(page, button="middle", click_count=5))
    assert res_up["ok"] is True
    assert res_up["button"] == "middle"
    assert res_up["click_count"] == 5

    res_move = asyncio.run(visual_debug.mouse_move_xy(page, 120.5, 340.25, steps=15))
    assert res_move["ok"] is True
    assert res_move["x"] == 120.5
    assert res_move["y"] == 340.25
    assert res_move["steps"] == 15

    # Boundary coordinates (0, 0) and (16384, 16384) with steps=1 and steps=200
    res_min = asyncio.run(visual_debug.mouse_move_xy(page, 0, 0, steps=1))
    assert res_min["ok"] is True
    res_max = asyncio.run(visual_debug.mouse_move_xy(page, 16384, 16384, steps=200))
    assert res_max["ok"] is True

    page.mouse.calls.clear()
    res_drag = asyncio.run(
        visual_debug.mouse_drag_xy(page, 10, 20, 300, 400, steps=12, button="left")
    )
    assert res_drag["ok"] is True
    assert page.mouse.calls == [
        ("move", (10.0, 20.0), {}),
        ("down", (), {"button": "left"}),
        ("move", (300.0, 400.0), {"steps": 12}),
        ("up", (), {"button": "left"}),
    ]


@pytest.mark.parametrize(
    "bad_coord",
    [
        True,
        False,
        "100",
        None,
        [10],
        float("nan"),
        float("inf"),
        float("-inf"),
        -0.01,
        -100,
        16384.01,
        20000,
    ],
)
def test_mouse_move_and_drag_reject_invalid_coordinates(bad_coord: Any) -> None:
    """Reject bool, non-int/float, NaN, Inf, < 0, and > 16384 with ValueError."""
    page = FakePage()

    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_move_xy(page, bad_coord, 50))
    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_move_xy(page, 50, bad_coord))
    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_drag_xy(page, bad_coord, 10, 20, 30))
    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_drag_xy(page, 10, bad_coord, 20, 30))
    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_drag_xy(page, 10, 20, bad_coord, 30))
    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_drag_xy(page, 10, 20, 30, bad_coord))

    assert page.mouse.calls == []


@pytest.mark.parametrize("bad_button", ["", "LEFT", "side", "extra", None, 123, True])
def test_mouse_rejects_invalid_button(bad_button: Any) -> None:
    """Reject buttons outside {'left', 'right', 'middle'} with ValueError."""
    page = FakePage()

    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_down(page, button=bad_button))
    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_up(page, button=bad_button))
    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_drag_xy(page, 0, 0, 10, 10, button=bad_button))

    assert page.mouse.calls == []


@pytest.mark.parametrize("bad_steps", [0, -1, 201, True, False, 1.5, "10", None])
def test_mouse_rejects_invalid_steps(bad_steps: Any) -> None:
    """Reject steps outside integer range [1, 200] or bool/float with ValueError."""
    page = FakePage()

    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_move_xy(page, 10, 20, steps=bad_steps))
    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_drag_xy(page, 10, 20, 30, 40, steps=bad_steps))

    assert page.mouse.calls == []


@pytest.mark.parametrize("bad_click_count", [0, -1, 6, True, False, 2.5, "2", None])
def test_mouse_rejects_invalid_click_count(bad_click_count: Any) -> None:
    """Reject click_count outside integer range [1, 5] or bool/float with ValueError."""
    page = FakePage()

    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_down(page, click_count=bad_click_count))
    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_up(page, click_count=bad_click_count))

    assert page.mouse.calls == []


def test_highlight_element_resolves_targets_and_handles_failures() -> None:
    """highlight_element resolves selector/dict/list targets via _iter_target_locators and handles misses cleanly."""
    page = FakePage()
    bbox = {"x": 25.0, "y": 40.0, "width": 120.0, "height": 36.0}
    loc = FakeLocator(bbox=bbox)
    page.locators["#save-btn"] = loc
    page.locators["role:button:Save:False"] = loc

    # CSS selector target
    res1 = asyncio.run(visual_debug.highlight_element(page, "#save-btn", label="Save", timeout_ms=2500))
    assert res1 == {"ok": True, "bbox": bbox, "label": "Save"}
    assert loc.bounding_box_calls == [2500]
    assert len(page.overlays_in_store) == 1
    assert page.evaluate_calls[-1][1]["attr"] == "data-webai-debug-overlay"

    # Semantic dict target
    res2 = asyncio.run(
        visual_debug.highlight_element(page, {"by": "role", "role": "button", "name": "Save"})
    )
    assert res2 == {"ok": True, "bbox": bbox, "label": None}

    # Prioritized fallback list target (first missing, second succeeds)
    res3 = asyncio.run(
        visual_debug.highlight_element(
            page,
            [
                {"type": "id", "value": "missing-id"},
                {"type": "css", "value": "#save-btn"},
            ],
            label="Fallback Hit",
        )
    )
    assert res3 == {"ok": True, "bbox": bbox, "label": "Fallback Hit"}

    # Missing element timeout -> clean {"ok": False, "error": ...}
    miss_res = asyncio.run(visual_debug.highlight_element(page, "#nonexistent", timeout_ms=100))
    assert miss_res["ok"] is False
    assert "error" in miss_res and miss_res["error"]

    # Hidden element (bounding_box returns None) -> clean {"ok": False, "error": ...}
    page.locators["#hidden"] = FakeLocator(bbox=None)
    hidden_res = asyncio.run(visual_debug.highlight_element(page, "#hidden"))
    assert hidden_res["ok"] is False
    assert "error" in hidden_res and hidden_res["error"]

    # Empty target -> clean {"ok": False, "error": ...}
    empty_res = asyncio.run(visual_debug.highlight_element(page, ""))
    assert empty_res["ok"] is False
    assert "error" in empty_res and empty_res["error"]


def test_annotate_page_and_clear_annotations_mock() -> None:
    """annotate_page supports target + explicit coords, clear_existing flag, and clear_annotations."""
    page = FakePage()
    page.locators["#cta"] = FakeLocator({"x": 10.0, "y": 20.0, "width": 80.0, "height": 30.0})

    # Seed one prior overlay
    asyncio.run(visual_debug.highlight_element(page, "#cta", label="Initial"))
    assert len(page.overlays_in_store) == 1

    # clear_existing=True clears old overlay and draws 2 valid ones (skipping 1 invalid)
    res = asyncio.run(
        visual_debug.annotate_page(
            page,
            [
                {"target": "#cta", "label": "CTA", "color": "#00bcd4"},
                {"x": 150, "y": 200, "width": 90, "height": 45, "label": "Manual"},
                {"x": -5, "y": 10, "width": 50, "height": 20, "label": "Invalid Negative"},
                {"target": "#missing-item", "label": "Missing Target"},
            ],
            clear_existing=True,
        )
    )
    assert res["ok"] is True
    assert res["count"] == 2
    assert len(res["annotations"]) == 2
    assert len(page.overlays_in_store) == 2

    # clear_existing=False keeps existing 2 overlays and adds 1 more
    res2 = asyncio.run(
        visual_debug.annotate_page(
            page,
            [{"x": 300, "y": 100, "width": 60, "height": 25, "label": "Extra"}],
            clear_existing=False,
        )
    )
    assert res2["ok"] is True
    assert res2["count"] == 1
    assert len(page.overlays_in_store) == 3

    cleared = asyncio.run(visual_debug.clear_annotations(page))
    assert cleared == {"ok": True, "removed": 3}
    assert page.overlays_in_store == []


def test_live_chromium_visual_overlays_and_mouse_non_destructive() -> None:
    """Live headless Chromium test verifying DOM overlays, non-mutation, pointer-events: none, and mouse events."""

    async def _run() -> None:
        html = """<!doctype html>
        <html>
          <body style="margin:0;padding:0;height:800px;">
            <button id="target-btn" class="cta primary" data-role="save"
                    style="position:fixed;left:40px;top:50px;width:140px;height:40px;">
              Save Item
            </button>
            <div id="target-card" data-card="main"
                 style="position:fixed;left:240px;top:50px;width:160px;height:80px;">
              Summary Card
            </div>
            <div id="hidden-box" style="display:none;">Hidden</div>
            <div id="click-log">0</div>
            <script>
              window.__mouseLog = [];
              document.addEventListener("mousedown", (e) => {
                window.__mouseLog.push({ type: "down", x: e.clientX, y: e.clientY, button: e.button });
              });
              document.addEventListener("mouseup", (e) => {
                window.__mouseLog.push({ type: "up", x: e.clientX, y: e.clientY, button: e.button });
              });
              document.addEventListener("mousemove", (e) => {
                window.__mouseLog.push({ type: "move", x: e.clientX, y: e.clientY });
              });
              document.getElementById("target-btn").addEventListener("click", () => {
                const el = document.getElementById("click-log");
                el.textContent = String(Number(el.textContent) + 1);
              });
            </script>
          </body>
        </html>"""

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            try:
                page = await browser.new_page(viewport={"width": 800, "height": 600})
                await page.set_content(html)

                btn_before = await page.eval_on_selector("#target-btn", "el => el.outerHTML")
                card_before = await page.eval_on_selector("#target-card", "el => el.outerHTML")

                # 1. Highlight single element
                hi = await visual_debug.highlight_element(
                    page,
                    "#target-btn",
                    label="Save CTA",
                    color="#e91e63",
                    timeout_ms=2000,
                )
                assert hi["ok"] is True
                assert hi["label"] == "Save CTA"
                assert math.isclose(hi["bbox"]["x"], 40.0, abs_tol=1.0)
                assert math.isclose(hi["bbox"]["y"], 50.0, abs_tol=1.0)
                assert math.isclose(hi["bbox"]["width"], 140.0, abs_tol=1.0)
                assert math.isclose(hi["bbox"]["height"], 40.0, abs_tol=1.0)

                overlay_info = await page.evaluate(
                    """(attr) => {
                        const nodes = Array.from(document.querySelectorAll(`[${attr}="1"]`));
                        return nodes.map((n) => {
                            const cs = getComputedStyle(n);
                            return {
                                attr: n.getAttribute(attr),
                                position: cs.position,
                                pointerEvents: cs.pointerEvents,
                                text: n.textContent || "",
                            };
                        });
                    }""",
                    visual_debug.DEBUG_OVERLAY_ATTR,
                )
                assert len(overlay_info) == 1
                assert overlay_info[0]["attr"] == "1"
                assert overlay_info[0]["position"] == "fixed"
                assert overlay_info[0]["pointerEvents"] == "none"
                assert "Save CTA" in overlay_info[0]["text"]

                # Target DOM element must remain completely unmutated
                btn_after_hi = await page.eval_on_selector("#target-btn", "el => el.outerHTML")
                assert btn_after_hi == btn_before

                # pointer-events: none must allow clicking the underlying button directly
                await page.mouse.click(110, 70)
                assert await page.text_content("#click-log") == "1"

                # Hidden and missing targets return ok=False cleanly
                hidden_res = await visual_debug.highlight_element(page, "#hidden-box", timeout_ms=200)
                assert hidden_res["ok"] is False and "error" in hidden_res
                missing_res = await visual_debug.highlight_element(page, "#does-not-exist", timeout_ms=200)
                assert missing_res["ok"] is False and "error" in missing_res

                # 2. Annotate page with mixed target + manual box (clear_existing=True)
                ann = await visual_debug.annotate_page(
                    page,
                    [
                        {"target": "#target-card", "label": "Card", "color": "#4caf50"},
                        {"x": 20, "y": 200, "width": 100, "height": 50, "label": "Region", "color": "#2196f3"},
                    ],
                    clear_existing=True,
                )
                assert ann["ok"] is True
                assert ann["count"] == 2
                assert len(ann["annotations"]) == 2
                assert await page.locator(f'[{visual_debug.DEBUG_OVERLAY_ATTR}="1"]').count() == 2

                # Add a 3rd annotation without clearing existing
                ann2 = await visual_debug.annotate_page(
                    page,
                    [{"x": 15, "y": 300, "width": 80, "height": 30, "label": "Extra"}],
                    clear_existing=False,
                )
                assert ann2["ok"] is True
                assert ann2["count"] == 1
                assert await page.locator(f'[{visual_debug.DEBUG_OVERLAY_ATTR}="1"]').count() == 3

                # 3. Clear all annotations
                cleared = await visual_debug.clear_annotations(page)
                assert cleared == {"ok": True, "removed": 3}
                assert await page.locator(f'[{visual_debug.DEBUG_OVERLAY_ATTR}="1"]').count() == 0

                # Target DOM elements remain completely untouched after entire lifecycle
                assert await page.eval_on_selector("#target-btn", "el => el.outerHTML") == btn_before
                assert await page.eval_on_selector("#target-card", "el => el.outerHTML") == card_before

                # 4. Live low-level mouse primitives exercise real browser pointer events
                await visual_debug.mouse_move_xy(page, 250, 260, steps=4)
                await visual_debug.mouse_down(page, button="left", click_count=1)
                await visual_debug.mouse_up(page, button="left", click_count=1)
                await visual_debug.mouse_drag_xy(page, 260, 270, 420, 320, steps=6, button="left")

                events = await page.evaluate("() => window.__mouseLog")
                assert any(e["type"] == "move" and e["x"] == 250 and e["y"] == 260 for e in events)
                assert any(e["type"] == "down" and e["x"] == 260 and e["y"] == 270 for e in events)
                assert any(e["type"] == "up" and e["x"] == 420 and e["y"] == 320 for e in events)
            finally:
                await browser.close()

    asyncio.run(_run())


def test_mouse_drag_releases_button_on_mid_drag_playwright_error() -> None:
    """If the drag move raises PlaywrightError after mouse.down, mouse.up is called to avoid stuck button."""

    class FailingMidDragMouse(FakeMouse):
        async def move(self, x: float, y: float, *, steps: Optional[int] = None) -> None:
            await super().move(x, y, steps=steps)
            if steps is not None:
                raise PlaywrightError("target crashed mid-drag")

    page = FakePage()
    page.mouse = FailingMidDragMouse()
    res = asyncio.run(visual_debug.mouse_drag_xy(page, 10, 10, 100, 100, steps=5, button="right"))
    assert res["ok"] is False
    assert "target crashed mid-drag" in res["error"]
    assert page.mouse.calls == [
        ("move", (10.0, 10.0), {}),
        ("down", (), {"button": "right"}),
        ("move", (100.0, 100.0), {"steps": 5}),
        ("up", (), {"button": "right"}),
    ]


def test_annotate_page_empty_list_and_none_page_guards() -> None:
    """annotate_page([]) with clear_existing=True clears old overlays; None page fails cleanly."""
    page = FakePage()
    page.overlays_in_store.append({"x": 1, "y": 1, "width": 10, "height": 10})
    res = asyncio.run(visual_debug.annotate_page(page, [], clear_existing=True))
    assert res == {"ok": True, "count": 0, "annotations": []}
    assert page.overlays_in_store == []

    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_down(None))
    with pytest.raises(ValueError):
        asyncio.run(visual_debug.mouse_move_xy(None, 10, 10))
    assert asyncio.run(visual_debug.highlight_element(None, "#btn"))["ok"] is False
    assert asyncio.run(visual_debug.clear_annotations(None))["ok"] is False

