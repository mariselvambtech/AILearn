"""
TDVC Unit Tests for `webai_playwright.codegen_exporter`:
- All 4 target languages and aliases (python/py, typescript/ts, java, csharp/cs/c#)
- Strict 13-tier LOCATOR_PRIORITY ranking (`test-id` -> `xpath`)
- Full action coverage across all 4 languages (navigation, click/type/select/press_key/wait/assert/verify_*/extract)
- String escaping safety (quotes, backslashes, newlines, template syntax, test_name injection)
- Input formats (recorded step list vs skill recipe dict with parameterized_steps/recorded_steps/steps)
- Error handling (invalid lang, empty/invalid steps)
- Output path traversal containment (null bytes, '..', allowed_roots, WEBAI_EXPORT_ROOT, Path.cwd)
- CLI `main()` entrypoint
"""
from __future__ import annotations

import ast
import importlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

# Ensure webai_playwright_python is importable when running from webai_local_server/tests
REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

fallback_helpers = importlib.import_module("webai_playwright.fallback_helpers")
codegen_exporter = importlib.import_module("webai_playwright.codegen_exporter")


def _sample_all_actions_steps() -> List[Dict[str, Any]]:
    """Return a rich step list exercising every supported action type."""
    return [
        {"action": "open", "url": "/login"},
        {"action": "goto", "url": "https://app.example.test/start"},
        {"action": "navigate", "url": "/dashboard"},
        {
            "action": "click",
            "locators": [
                {"type": "xpath", "value": "//button[@id='login']"},
                {"type": "test-id", "value": "login-btn"},
            ],
        },
        {
            "action": "clickWithFallback",
            "locators": [
                {"type": "text", "value": "Continue"},
                {"type": "id", "value": "continue-btn"},
            ],
        },
        {
            "action": "type",
            "value": "alice@example.test",
            "locators": [
                {"type": "css", "value": "input.email"},
                {"type": "placeholder", "value": "Email"},
            ],
        },
        {
            "action": "typeWithFallback",
            "text": "s3cr3t!",
            "locators": [
                {"type": "xpath", "value": "//input[@type='password']"},
                {"type": "label", "value": "Password"},
            ],
        },
        {
            "action": "select",
            "target": {"by": "label", "label": "Country"},
            "option_text": "Canada",
        },
        {
            "action": "select_search",
            "target": {"by": "label", "label": "City"},
            "query": "tor",
            "option_text": "Toronto",
        },
        {"action": "press_key", "key": "Enter"},
        {"action": "wait", "value": "0.5"},
        {"action": "assert", "target": "url_contains", "value": "dashboard"},
        {"action": "assert", "target": "url_equals", "value": "https://app.example.test/dashboard"},
        {"action": "assert", "target": "title_contains", "value": "Dashboard"},
        {
            "action": "assert",
            "target": "visible",
            "locators": [{"type": "test-id", "value": "welcome-banner"}],
        },
        {
            "action": "assert",
            "target": "not_visible",
            "locators": [{"type": "test-id", "value": "loading-spinner"}],
        },
        {"action": "verify_url", "contains": "/dashboard"},
        {
            "action": "verify_element",
            "target": {"by": "role", "role": "heading", "name": "Overview"},
        },
        {"action": "verify_text", "value": "Welcome back"},
        {"action": "verify_visible", "value": "Account Active"},
        {
            "action": "verify_element_visible",
            "target": {"by": "css", "css": ".profile-card"},
        },
        {"action": "verify_text_visible", "text": "Recent Activity", "exact": True},
        {
            "action": "verify_list_visible",
            "target": ".order-row",
            "min_items": 2,
        },
        {
            "action": "verify_value",
            "target": {"by": "label", "label": "Username"},
            "expected": "alice",
            "exact": True,
        },
        {
            "action": "extract",
            "name": "order_total",
            "locators": [{"type": "test-id", "value": "order-total"}],
        },
        {
            "action": "extract_text",
            "name": "status_badge",
            "target": {"by": "css", "css": ".status-badge"},
        },
    ]


@pytest.mark.parametrize(
    ("lang_input", "expected_lang", "required_markers"),
    [
        (
            "python",
            "python",
            [
                "import pytest",
                "from playwright.async_api import Page, expect",
                "async def test_webai_flow(page: Page)",
                "await page.goto(",
                "await expect(",
            ],
        ),
        (
            "PY",
            "python",
            [
                "import pytest",
                "from playwright.async_api import Page, expect",
            ],
        ),
        (
            "typescript",
            "typescript",
            [
                "import { test, expect } from '@playwright/test';",
                "test(",
                "async ({ page }) =>",
                "await page.goto(",
                "await expect(",
            ],
        ),
        (
            "ts",
            "typescript",
            [
                "import { test, expect } from '@playwright/test';",
            ],
        ),
        (
            "java",
            "java",
            [
                "import com.microsoft.playwright.*;",
                "@Test",
                "page.navigate(",
                "assertThat(",
            ],
        ),
        (
            "csharp",
            "csharp",
            [
                "using Microsoft.Playwright;",
                "[Test]",
                "public async Task ",
                "GotoAsync(",
                "Expect(",
            ],
        ),
        (
            "CS",
            "csharp",
            [
                "using Microsoft.Playwright;",
                "[Test]",
                "public async Task ",
            ],
        ),
        (
            "c#",
            "csharp",
            [
                "using Microsoft.Playwright;",
                "[Test]",
                "public async Task ",
            ],
        ),
    ],
)
def test_export_codegen_all_languages_and_aliases(
    lang_input: str,
    expected_lang: str,
    required_markers: List[str],
) -> None:
    steps = _sample_all_actions_steps()
    res = codegen_exporter.export_codegen(
        steps,
        lang=lang_input,
        base_url="https://app.example.test",
    )

    assert res["ok"] is True
    assert res["lang"] == expected_lang
    assert res["steps_count"] == len(steps)
    assert res["output_path"] is None

    code = res["code"]
    for marker in required_markers:
        assert marker in code

    # Base URL resolution check for relative '/login' and '/dashboard'
    assert "https://app.example.test/login" in code
    assert "https://app.example.test/dashboard" in code

    # Verify action artifacts across all 4 languages
    assert "login-btn" in code
    assert "continue-btn" in code
    assert "Canada" in code
    assert "Toronto" in code
    assert "Enter" in code
    assert "order_total" in code
    assert "status_badge" in code

    if expected_lang == "python":
        ast.parse(code)


def test_python_output_parses_cleanly_for_all_actions() -> None:
    steps = _sample_all_actions_steps()
    res = codegen_exporter.export_codegen(
        steps,
        lang="python",
        test_name="test_full_e2e_flow",
        base_url="https://app.example.test",
    )
    assert res["ok"] is True
    code = res["code"]
    ast.parse(code)
    assert "async def test_full_e2e_flow(page: Page)" in code
    assert 'get_by_test_id("login-btn").click()' in code
    assert 'locator("#continue-btn").click()' in code
    assert 'get_by_placeholder("Email").fill("alice@example.test")' in code
    assert 'get_by_label("Password").fill("s3cr3t!")' in code
    assert 'get_by_label("Country").select_option("Canada")' in code
    assert 'await page.keyboard.press("Enter")' in code
    assert "await page.wait_for_timeout(500)" in code
    assert 'to_have_url("https://app.example.test/dashboard")' in code
    assert 'get_by_test_id("welcome-banner")).to_be_visible()' in code
    assert 'get_by_test_id("loading-spinner")).to_be_hidden()' in code
    assert "count() >= 2" in code
    assert 'to_have_value("alice")' in code
    assert 'order_total = await page.get_by_test_id("order-total").inner_text()' in code
    assert 'status_badge = await page.locator(".status-badge").inner_text()' in code


def test_locator_priority_13_tiers_respected() -> None:
    """Verify all 13 tiers in LOCATOR_PRIORITY are ordered strictly from test-id -> xpath."""
    ordered_tiers = sorted(
        fallback_helpers.LOCATOR_PRIORITY.items(),
        key=lambda item: item[1],
    )
    tier_names = [name for name, _ in ordered_tiers]
    assert tier_names == [
        "test-id",
        "id",
        "name",
        "href",
        "placeholder",
        "alt",
        "aria-label",
        "title",
        "label",
        "css",
        "role",
        "text",
        "xpath",
    ]

    # For each adjacent pair (higher_tier, lower_tier), put lower_tier FIRST in locators
    # and assert the higher_tier wins.
    sample_values: Dict[str, Dict[str, Any]] = {
        "test-id": {"type": "test-id", "value": "tier-testid"},
        "id": {"type": "id", "value": "tier-id"},
        "name": {"type": "name", "value": "tier-name"},
        "href": {"type": "href", "value": "/tier-href"},
        "placeholder": {"type": "placeholder", "value": "tier-placeholder"},
        "alt": {"type": "alt", "value": "tier-alt"},
        "aria-label": {"type": "aria-label", "value": "tier-aria"},
        "title": {"type": "title", "value": "tier-title"},
        "label": {"type": "label", "value": "tier-label"},
        "css": {"type": "css", "value": ".tier-css"},
        "role": {"type": "role", "value": "button", "name": "tier-role"},
        "text": {"type": "text", "value": "tier-text"},
        "xpath": {"type": "xpath", "value": "//button[@data-x='tier-xpath']"},
    }

    for idx in range(len(tier_names) - 1):
        higher = tier_names[idx]
        lower = tier_names[idx + 1]
        step = {
            "action": "click",
            "locators": [sample_values[lower], sample_values[higher]],
        }
        res = codegen_exporter.export_codegen([step], lang="python")
        assert res["ok"] is True
        code = res["code"]
        expected_val = sample_values[higher].get("name") or sample_values[higher]["value"]
        rejected_val = sample_values[lower].get("name") or sample_values[lower]["value"]
        assert expected_val in code, f"Expected {higher} ({expected_val}) to beat {lower}"
        assert rejected_val not in code, f"Expected {lower} ({rejected_val}) not to be chosen over {higher}"


def test_locator_priority_test_id_beats_xpath_and_css_across_all_languages() -> None:
    step = {
        "action": "click",
        "locators": [
            {"type": "xpath", "value": "//div/button[1]"},
            {"type": "css", "value": "div > button.primary"},
            {"type": "test-id", "value": "checkout-submit"},
        ],
    }

    for lang, expected_expr in [
        ("python", 'page.get_by_test_id("checkout-submit").click()'),
        ("typescript", 'page.getByTestId("checkout-submit").click()'),
        ("java", 'page.getByTestId("checkout-submit").click()'),
        ("csharp", 'Page.GetByTestId("checkout-submit").ClickAsync()'),
    ]:
        res = codegen_exporter.export_codegen([step], lang=lang)
        assert res["ok"] is True
        assert expected_expr in res["code"]
        assert "//div/button[1]" not in res["code"]
        assert "div > button.primary" not in res["code"]


def test_string_escaping_safety_across_all_languages() -> None:
    tricky_text = 'Line1 "double" \'single\'\nLine2\\path\\to\\file\t${not_interpolated}'
    tricky_attr = 'user"name\\1'
    tricky_url = 'https://example.test/search?q="a\\b"&x=1'

    steps = [
        {"action": "open", "url": tricky_url},
        {
            "action": "type",
            "value": tricky_text,
            "locators": [{"type": "name", "value": tricky_attr}],
        },
        {
            "action": "verify_text",
            "value": 'Quote "here"\nNext\\Line',
        },
    ]

    for lang in ("python", "typescript", "java", "csharp"):
        res = codegen_exporter.export_codegen(
            steps,
            lang=lang,
            test_name='test_escape_check"); evil()',
        )
        assert res["ok"] is True
        code = res["code"]
        assert 'test_escape_check");' not in code
        assert re.search(r"(?<![A-Za-z0-9_])evil\(", code) is None
        assert r"\n" in code
        assert r"\\" in code
        assert r'\"' in code

        if lang == "python":
            tree = ast.parse(code)
            str_literals = {
                node.value
                for node in ast.walk(tree)
                if isinstance(node, ast.Constant) and isinstance(node.value, str)
            }
            assert tricky_url in str_literals
            assert tricky_text in str_literals
            assert 'Quote "here"\nNext\\Line' in str_literals


def test_extract_attribute_and_implicit_base_url_navigation() -> None:
    steps = [
        {
            "action": "extract",
            "name": "target_href",
            "extract_type": "attribute",
            "attribute_name": "href",
            "locators": [{"type": "test-id", "value": "docs-link"}],
        },
        {
            "action": "extract_text",
            "name": "target_href",
            "target": {"by": "css", "css": ".summary"},
        },
    ]

    py_res = codegen_exporter.export_codegen(
        steps,
        lang="python",
        base_url="https://docs.example.test",
    )
    assert py_res["ok"] is True
    ast.parse(py_res["code"])
    assert 'await page.goto("https://docs.example.test")' in py_res["code"]
    assert 'target_href = await page.get_by_test_id("docs-link").get_attribute("href")' in py_res["code"]
    assert 'target_href = await page.locator(".summary").inner_text()' in py_res["code"]

    ts_res = codegen_exporter.export_codegen(
        steps,
        lang="typescript",
        base_url="https://docs.example.test",
    )
    assert ts_res["ok"] is True
    assert 'const target_href = await page.getByTestId("docs-link").getAttribute("href");' in ts_res["code"]
    assert 'target_href = await page.locator(".summary").innerText();' in ts_res["code"]
    assert ts_res["code"].count("const target_href") == 1


@pytest.mark.parametrize("recipe_key", ["parameterized_steps", "recorded_steps", "steps"])
def test_skill_dict_and_step_list_inputs(recipe_key: str) -> None:
    inner_steps = [
        {"action": "open", "url": "https://example.test/"},
        {
            "action": "click",
            "locators": [{"type": "id", "value": "start-btn"}],
        },
    ]
    skill_recipe = {
        "skill_name": "Start Flow",
        recipe_key: inner_steps,
    }

    res_skill = codegen_exporter.export_codegen(skill_recipe, lang="python")
    res_list = codegen_exporter.export_codegen(inner_steps, lang="python")

    assert res_skill["ok"] is True
    assert res_list["ok"] is True
    assert res_skill["steps_count"] == 2
    assert res_skill["code"] == res_list["code"]


def test_invalid_lang_and_empty_or_invalid_steps() -> None:
    valid_steps = [{"action": "open", "url": "https://example.test"}]

    bad_lang = codegen_exporter.export_codegen(valid_steps, lang="ruby")
    assert bad_lang["ok"] is False
    assert "error" in bad_lang and bad_lang["error"]

    empty_lang = codegen_exporter.export_codegen(valid_steps, lang="")
    assert empty_lang["ok"] is False

    for bad_input in (
        [],
        {},
        {"skill_name": "Missing steps"},
        {"parameterized_steps": []},
        {"recorded_steps": []},
        {"steps": []},
        "not-a-list",
        [{"url": "https://example.test"}],
        ["not-a-dict"],
    ):
        res = codegen_exporter.export_codegen(bad_input, lang="python")  # type: ignore[arg-type]
        assert res["ok"] is False
        assert "error" in res and res["error"]


def test_output_path_writes_safely_and_blocks_traversal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    steps = [{"action": "open", "url": "https://example.test"}]
    export_root = (tmp_path / "exports").resolve()
    export_root.mkdir()
    outside_file = (tmp_path / "outside.py").resolve()

    # Valid relative path inside allowed_roots
    ok_res = codegen_exporter.export_codegen(
        steps,
        lang="python",
        output_path="nested/test_flow.py",
        allowed_roots=[export_root],
    )
    expected_out = (export_root / "nested" / "test_flow.py").resolve()
    assert ok_res["ok"] is True
    assert Path(ok_res["output_path"]) == expected_out
    assert expected_out.is_file()
    assert expected_out.read_text(encoding="utf-8") == ok_res["code"]

    # Unsafe paths: null byte, '..', outside allowed_roots, directory
    unsafe_paths = [
        "bad\x00.py",
        "../outside.py",
        "nested/../../outside.py",
        "nested/../stay.py",
        str(outside_file),
        str(export_root),
        ".",
        "..",
    ]
    for bad_path in unsafe_paths:
        err_res = codegen_exporter.export_codegen(
            steps,
            lang="python",
            output_path=bad_path,
            allowed_roots=[export_root],
        )
        assert err_res["ok"] is False, f"Expected failure for unsafe path: {bad_path!r}"
        assert "error" in err_res and err_res["error"]

    assert not outside_file.exists()

    # WEBAI_EXPORT_ROOT fallback when allowed_roots is None
    env_root = (tmp_path / "env_exports").resolve()
    env_root.mkdir()
    monkeypatch.setenv("WEBAI_EXPORT_ROOT", str(env_root))

    env_ok = codegen_exporter.export_codegen(
        steps,
        lang="ts",
        output_path="suite/flow.spec.ts",
    )
    assert env_ok["ok"] is True
    assert Path(env_ok["output_path"]) == (env_root / "suite" / "flow.spec.ts").resolve()

    env_escape = codegen_exporter.export_codegen(
        steps,
        lang="ts",
        output_path=str(outside_file),
    )
    assert env_escape["ok"] is False

    # Path.cwd() fallback when neither allowed_roots nor WEBAI_EXPORT_ROOT is set
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    cwd_root = (tmp_path / "cwd_workspace").resolve()
    cwd_root.mkdir()
    monkeypatch.chdir(cwd_root)

    cwd_ok = codegen_exporter.export_codegen(
        steps,
        lang="java",
        output_path="FlowTest.java",
    )
    assert cwd_ok["ok"] is True
    assert Path(cwd_ok["output_path"]) == (cwd_root / "FlowTest.java").resolve()

    cwd_escape = codegen_exporter.export_codegen(
        steps,
        lang="java",
        output_path=str(outside_file),
    )
    assert cwd_escape["ok"] is False


def test_cli_main_entrypoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    monkeypatch.chdir(tmp_path)

    input_file = tmp_path / "skill.json"
    input_file.write_text(
        json.dumps(
            {
                "skill_name": "Checkout",
                "parameterized_steps": [
                    {"action": "open", "url": "/cart"},
                    {
                        "action": "click",
                        "locators": [{"type": "test-id", "value": "pay-now"}],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    # 1. File output with --lang, --output, --test-name, --base-url
    out_file = tmp_path / "generated" / "checkout.spec.ts"
    rc = codegen_exporter.main(
        [
            "--input",
            str(input_file),
            "--lang",
            "ts",
            "--output",
            "generated/checkout.spec.ts",
            "--test-name",
            "checkout_flow",
            "--base-url",
            "https://shop.example.test",
        ]
    )
    assert rc == 0
    assert out_file.is_file()
    written = out_file.read_text(encoding="utf-8")
    assert "import { test, expect } from '@playwright/test';" in written
    assert "https://shop.example.test/cart" in written
    assert 'page.getByTestId("pay-now").click()' in written
    assert "checkout_flow" in written

    # 2. Stdout mode when --output is omitted
    capsys.readouterr()
    rc_stdout = codegen_exporter.main(
        [
            "--input",
            str(input_file),
            "--lang",
            "python",
            "--test-name",
            "test_checkout",
            "--base-url",
            "https://shop.example.test",
        ]
    )
    assert rc_stdout == 0
    captured = capsys.readouterr()
    assert "async def test_checkout(page: Page)" in captured.out
    ast.parse(captured.out)

    # 3. Error cases: missing file, unsupported lang, path traversal
    assert codegen_exporter.main(["--input", str(tmp_path / "missing.json")]) != 0
    assert codegen_exporter.main(["--input", str(input_file), "--lang", "go"]) != 0
    assert (
        codegen_exporter.main(
            [
                "--input",
                str(input_file),
                "--lang",
                "python",
                "--output",
                "../escape.py",
            ]
        )
        != 0
    )
