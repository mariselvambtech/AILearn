"""
TDVC suite for ``webai_playwright.agent_roles``:
- Slim 3-tool MCP manifest (``navigate``, ``act``, ``snapshot``) with strict JSON schemas
- ``build_planner_prompt`` (deterministic steps, assertions, input validation)
- ``build_generator_prompt`` (4 target languages, ``LOCATOR_PRIORITY`` tiers, ``test_assertions`` contracts)
- ``build_healer_prompt`` (stale locator/assertion healing without weakening test intent)
- Rule 9/12 static invariants (no ``browser_run_code_unsafe`` / ``runCode``, no bare ``except:``,
  type hints + docstrings, no hardcoded test-bench literals)
"""
from __future__ import annotations

import ast
import inspect
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

from webai_playwright import agent_roles  # noqa: E402
from webai_playwright import fallback_helpers  # noqa: E402

EXPECTED_ASSERTION_CONTRACTS = (
    "generate_locator",
    "verify_element_visible",
    "verify_list_visible",
    "verify_text_visible",
    "verify_value",
)


def _assert_no_unsafe_run_code(text: str) -> None:
    """Assert that unsafe code-execution identifiers are absent from ``text``."""
    lowered = text.lower()
    assert "browser_run_code_unsafe" not in lowered
    assert "runcode" not in lowered


def test_slim_tool_names_and_locator_priority_reuse() -> None:
    """``SLIM_TOOL_NAMES`` exposes the exact 3 slim tools and reuses ``LOCATOR_PRIORITY`` read-only."""
    assert agent_roles.SLIM_TOOL_NAMES == ("navigate", "act", "snapshot")
    assert isinstance(agent_roles.SLIM_TOOL_NAMES, tuple)
    assert len(agent_roles.SLIM_TOOL_NAMES) == 3

    assert agent_roles.LOCATOR_PRIORITY is fallback_helpers.LOCATOR_PRIORITY
    assert list(agent_roles.LOCATOR_PRIORITY.keys()) == [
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


def test_get_slim_tool_manifest_structure_and_strict_schemas() -> None:
    """``get_slim_tool_manifest`` returns 3 MCP tools with strict JSON schemas."""
    manifest = agent_roles.get_slim_tool_manifest()

    assert isinstance(manifest, list)
    assert len(manifest) == 3
    assert [tool["name"] for tool in manifest] == ["navigate", "act", "snapshot"]

    for tool in manifest:
        assert set(tool.keys()) == {"name", "description", "inputSchema"}
        assert isinstance(tool["name"], str) and tool["name"]
        assert isinstance(tool["description"], str) and len(tool["description"].strip()) >= 15

        schema = tool["inputSchema"]
        assert isinstance(schema, dict)
        assert schema["type"] == "object"
        assert isinstance(schema["properties"], dict)
        assert len(schema["properties"]) >= 1
        assert isinstance(schema["required"], list)
        assert all(isinstance(item, str) for item in schema["required"])
        assert set(schema["required"]).issubset(set(schema["properties"].keys()))
        assert schema.get("additionalProperties") is False

        for prop_name, prop_schema in schema["properties"].items():
            assert isinstance(prop_schema, dict), f"{tool['name']}.{prop_name} must be a dict"
            assert "type" in prop_schema, f"{tool['name']}.{prop_name} missing type"
            assert isinstance(prop_schema.get("description"), str)
            assert prop_schema["description"].strip()

    # Verify JSON-serializable and check per-tool contracts
    serialized = json.dumps(manifest)
    _assert_no_unsafe_run_code(serialized)
    assert "test_bench_site" not in serialized
    assert ":5050" not in serialized

    by_name: Dict[str, Dict[str, Any]] = {entry["name"]: entry for entry in manifest}
    assert "url" in by_name["navigate"]["inputSchema"]["required"]
    assert "action" in by_name["act"]["inputSchema"]["required"]
    assert "target" in by_name["act"]["inputSchema"]["properties"]
    assert "value" in by_name["act"]["inputSchema"]["properties"]

    act_actions = by_name["act"]["inputSchema"]["properties"]["action"].get("enum", [])
    for required_action in ("click", "type", "select", "hover", "press", *EXPECTED_ASSERTION_CONTRACTS):
        assert required_action in act_actions

    assert by_name["snapshot"]["inputSchema"]["required"] == []


def test_get_slim_tool_manifest_returns_defensive_copy() -> None:
    """Mutating a returned manifest must not corrupt subsequent calls."""
    first = agent_roles.get_slim_tool_manifest()
    first[0]["name"] = "mutated"
    first[1]["inputSchema"]["properties"]["injected"] = {"type": "string"}
    first.clear()

    second = agent_roles.get_slim_tool_manifest()
    assert [tool["name"] for tool in second] == ["navigate", "act", "snapshot"]
    assert "injected" not in second[1]["inputSchema"]["properties"]


def test_build_planner_prompt_happy_path_and_contracts() -> None:
    """Planner prompt guides deterministic step + assertion planning without unsafe code-exec tools."""
    res_min = agent_roles.build_planner_prompt("Verify checkout summary updates after quantity change")
    assert set(res_min.keys()) == {"role", "system", "user"}
    assert res_min["role"] == "planner"
    assert isinstance(res_min["system"], str) and res_min["system"].strip()
    assert isinstance(res_min["user"], str) and res_min["user"].strip()
    assert "Verify checkout summary updates after quantity change" in res_min["user"]

    res_full = agent_roles.build_planner_prompt(
        "Filter catalog items and assert count",
        context="User starts on catalog landing view",
        url="https://example.com/catalog",
    )
    assert res_full["role"] == "planner"
    assert "Filter catalog items and assert count" in res_full["user"]
    assert "User starts on catalog landing view" in res_full["user"]
    assert "https://example.com/catalog" in res_full["user"]

    sys_text = res_full["system"]
    for tool_name in agent_roles.SLIM_TOOL_NAMES:
        assert tool_name in sys_text
    for fn_name in EXPECTED_ASSERTION_CONTRACTS:
        assert fn_name in sys_text
    assert "test-id" in sys_text
    assert "xpath" in sys_text
    assert sys_text.index("test-id") < sys_text.index("xpath")

    _assert_no_unsafe_run_code(res_full["system"])
    _assert_no_unsafe_run_code(res_full["user"])


@pytest.mark.parametrize(
    "bad_goal",
    ["", "   ", "\n\t ", None, 123, True, ["goal"], {"goal": "x"}, "open\x00page"],
)
def test_build_planner_prompt_rejects_invalid_goal(bad_goal: Any) -> None:
    """Empty, whitespace-only, null-byte, or non-string goals raise ``ValueError``."""
    with pytest.raises(ValueError):
        agent_roles.build_planner_prompt(bad_goal)


def test_build_planner_prompt_rejects_non_str_optional_args() -> None:
    """Non-string ``context`` or ``url`` arguments raise ``ValueError``."""
    with pytest.raises(ValueError):
        agent_roles.build_planner_prompt("Valid goal", context=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        agent_roles.build_planner_prompt("Valid goal", url=["https://example.com"])  # type: ignore[arg-type]


@pytest.mark.parametrize("lang", ["python", "typescript", "java", "csharp", "Python"])
def test_build_generator_prompt_all_languages_and_contracts(lang: str) -> None:
    """Generator prompt supports all 4 target languages and embeds LOCATOR_PRIORITY + test_assertions."""
    plan = [
        "Navigate to login page",
        "Fill username and password fields",
        "Submit form and verify confirmation banner",
    ]
    result = agent_roles.build_generator_prompt(plan, lang=lang, test_name="test_login_flow")

    assert set(result.keys()) == {"role", "system", "user"}
    assert result["role"] == "generator"
    assert "test_login_flow" in result["user"]
    assert lang.strip().lower() in result["system"].lower() or lang.strip().lower() in result["user"].lower()
    assert "Navigate to login page" in result["user"]

    sys_text = result["system"]
    for tier in fallback_helpers.LOCATOR_PRIORITY.keys():
        assert tier in sys_text, f"Missing LOCATOR_PRIORITY tier {tier!r}"
    assert sys_text.index("test-id") < sys_text.index("xpath")

    for fn_name in EXPECTED_ASSERTION_CONTRACTS:
        assert fn_name in sys_text, f"Missing test_assertions contract {fn_name!r}"

    _assert_no_unsafe_run_code(result["system"])
    _assert_no_unsafe_run_code(result["user"])


def test_build_generator_prompt_accepts_str_dict_and_tuple_plans() -> None:
    """``build_generator_prompt`` accepts ``str``, ``dict``, and sequence plans."""
    str_res = agent_roles.build_generator_prompt("1. Open settings\n2. Toggle dark mode")
    assert "Toggle dark mode" in str_res["user"]

    dict_res = agent_roles.build_generator_prompt(
        {"goal": "Search docs", "steps": [{"action": "type", "target": "Search"}]}
    )
    assert "Search docs" in dict_res["user"]

    tuple_res = agent_roles.build_generator_prompt(
        ({"action": "navigate", "url": "https://example.com"}, {"action": "snapshot"})
    )
    assert "https://example.com" in tuple_res["user"]


@pytest.mark.parametrize(
    "bad_plan",
    ["", "   \n", {}, [], (), ["", "  "], None, 42, False, b"bytes-plan", {"set-item"}],
)
def test_build_generator_prompt_rejects_invalid_plan(bad_plan: Any) -> None:
    """Empty or unsupported ``plan`` inputs raise ``ValueError``."""
    with pytest.raises(ValueError):
        agent_roles.build_generator_prompt(bad_plan)


@pytest.mark.parametrize("bad_lang", ["ruby", "go", "javascript", "rust", "", "   ", None, 123])
def test_build_generator_prompt_rejects_unsupported_language(bad_lang: Any) -> None:
    """Unsupported target languages raise ``ValueError``."""
    with pytest.raises(ValueError):
        agent_roles.build_generator_prompt("1. Open page", lang=bad_lang)


@pytest.mark.parametrize("bad_test_name", ["", "   ", None, 123, "bad\x00name"])
def test_build_generator_prompt_rejects_invalid_test_name(bad_test_name: Any) -> None:
    """Empty or invalid ``test_name`` raises ``ValueError``."""
    with pytest.raises(ValueError):
        agent_roles.build_generator_prompt("1. Open page", test_name=bad_test_name)


def test_build_healer_prompt_happy_path_and_intent_preservation() -> None:
    """Healer prompt embeds failing test, error, snapshot, fallback tiers, and intent preservation."""
    failing_test = "await page.locator('.btn-old').click()\nassert await verify_text_visible(page, 'Saved')"
    error = "TimeoutError: locator('.btn-old') resolved to 0 elements"
    snapshot = '- button "Save Changes" [ref=e4]'

    res_min = agent_roles.build_healer_prompt(failing_test)
    assert set(res_min.keys()) == {"role", "system", "user"}
    assert res_min["role"] == "healer"
    assert failing_test in res_min["user"]

    res_full = agent_roles.build_healer_prompt(failing_test, error=error, snapshot=snapshot)
    assert res_full["role"] == "healer"
    assert failing_test in res_full["user"]
    assert error in res_full["user"]
    assert snapshot in res_full["user"]

    sys_text = res_full["system"]
    for tier in fallback_helpers.LOCATOR_PRIORITY.keys():
        assert tier in sys_text
    assert sys_text.index("test-id") < sys_text.index("xpath")

    for fn_name in EXPECTED_ASSERTION_CONTRACTS:
        assert fn_name in sys_text

    lowered_sys = sys_text.lower()
    assert "intent" in lowered_sys
    assert "weaken" in lowered_sys or "never weaken" in lowered_sys or "preserve" in lowered_sys

    _assert_no_unsafe_run_code(res_full["system"])
    _assert_no_unsafe_run_code(res_full["user"])


@pytest.mark.parametrize("bad_test", ["", "  \t\n", None, 123, ["code"], {"code": "x"}, "a\x00b"])
def test_build_healer_prompt_rejects_invalid_failing_test(bad_test: Any) -> None:
    """Empty, null-byte, or non-string ``failing_test`` raises ``ValueError``."""
    with pytest.raises(ValueError):
        agent_roles.build_healer_prompt(bad_test)


def test_build_healer_prompt_rejects_non_str_optional_args() -> None:
    """Non-string ``error`` or ``snapshot`` raises ``ValueError``."""
    with pytest.raises(ValueError):
        agent_roles.build_healer_prompt("test code", error=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        agent_roles.build_healer_prompt("test code", snapshot=None)  # type: ignore[arg-type]


def test_agent_roles_module_static_quality_and_rule12_invariants() -> None:
    """Module has no bare excepts, has strict type hints/docstrings, and avoids hardcoded site/unsafe literals."""
    module_path = CLIENT_ROOT / "webai_playwright" / "agent_roles.py"
    source = module_path.read_text(encoding="utf-8")

    _assert_no_unsafe_run_code(source)
    assert "test_bench_site" not in source
    assert "5050" not in source

    tree = ast.parse(source)
    bare_excepts: List[int] = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.ExceptHandler) and node.type is None
    ]
    assert bare_excepts == [], f"Found bare except handlers at lines {bare_excepts}"

    public_fns = (
        agent_roles.get_slim_tool_manifest,
        agent_roles.build_planner_prompt,
        agent_roles.build_generator_prompt,
        agent_roles.build_healer_prompt,
    )
    for fn in public_fns:
        assert inspect.getdoc(fn), f"{fn.__name__} must have a docstring"
        sig = inspect.signature(fn)
        assert sig.return_annotation is not inspect.Signature.empty, f"{fn.__name__} missing return type"
        for param in sig.parameters.values():
            assert param.annotation is not inspect.Signature.empty, (
                f"{fn.__name__} parameter {param.name} missing type hint"
            )
