"""
Multi-language Playwright Codegen Exporter for WebAI Automation.

Isolated Rule 9 module that converts recorded browser step lists
(``recorded_steps.json``) or synthesized skill recipes (``skills/*.json``) into
clean, runnable Playwright test code for Python (``pytest-playwright``),
TypeScript (``@playwright/test``), Java (Playwright Java / JUnit 5), and
C# (``Microsoft.Playwright`` / NUnit), while strictly honoring the 13-tier
``LOCATOR_PRIORITY`` cascade from ``webai_playwright.fallback_helpers``.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union
from urllib.parse import urljoin

try:
    from .fallback_helpers import LOCATOR_PRIORITY
except ImportError:
    from webai_playwright.fallback_helpers import LOCATOR_PRIORITY

__all__ = [
    "SUPPORTED_LANGUAGES",
    "export_codegen",
    "main",
]

SUPPORTED_LANGUAGES: Dict[str, str] = {
    "python": "python",
    "py": "python",
    "typescript": "typescript",
    "ts": "typescript",
    "java": "java",
    "csharp": "csharp",
    "cs": "csharp",
    "c#": "csharp",
}

_STRATEGY_ALIASES: Dict[str, str] = {
    "testid": "test-id",
    "test_id": "test-id",
    "data-testid": "test-id",
    "data-test-id": "test-id",
    "data-test": "test-id",
    "aria_label": "aria-label",
    "selector": "css",
}

_TARGET_FIELD_MAP: Dict[str, Tuple[str, ...]] = {
    "test-id": ("value", "test_id", "testId", "test-id"),
    "id": ("id", "value"),
    "name": ("name", "value"),
    "href": ("href", "value"),
    "placeholder": ("placeholder", "value"),
    "alt": ("alt", "value"),
    "aria-label": ("aria_label", "aria-label", "value"),
    "title": ("title", "value"),
    "label": ("label", "value"),
    "css": ("css", "selector", "value"),
    "role": ("role", "value"),
    "text": ("text", "value"),
    "xpath": ("xpath", "value"),
}

_STANDARD_ARIA_ROLES: Tuple[str, ...] = (
    "alert",
    "alertdialog",
    "application",
    "article",
    "banner",
    "blockquote",
    "button",
    "caption",
    "cell",
    "checkbox",
    "code",
    "columnheader",
    "combobox",
    "complementary",
    "contentinfo",
    "definition",
    "deletion",
    "dialog",
    "directory",
    "document",
    "emphasis",
    "feed",
    "figure",
    "form",
    "generic",
    "grid",
    "gridcell",
    "group",
    "heading",
    "img",
    "insertion",
    "link",
    "list",
    "listbox",
    "listitem",
    "log",
    "main",
    "marquee",
    "math",
    "meter",
    "menu",
    "menubar",
    "menuitem",
    "menuitemcheckbox",
    "menuitemradio",
    "navigation",
    "none",
    "note",
    "option",
    "paragraph",
    "presentation",
    "progressbar",
    "radio",
    "radiogroup",
    "region",
    "row",
    "rowgroup",
    "rowheader",
    "scrollbar",
    "search",
    "searchbox",
    "separator",
    "slider",
    "spinbutton",
    "status",
    "strong",
    "subscript",
    "superscript",
    "switch",
    "tab",
    "table",
    "tablist",
    "tabpanel",
    "term",
    "textbox",
    "time",
    "timer",
    "toolbar",
    "tooltip",
    "tree",
    "treegrid",
    "treeitem",
)

_JAVA_ARIA_ROLES: Dict[str, str] = {role: role.upper() for role in _STANDARD_ARIA_ROLES}
_CSHARP_ARIA_ROLES: Dict[str, str] = {
    role: role[0].upper() + role[1:] for role in _STANDARD_ARIA_ROLES
}

_RESERVED_IDENTIFIERS: Set[str] = {
    "async",
    "await",
    "class",
    "def",
    "false",
    "for",
    "from",
    "if",
    "import",
    "in",
    "namespace",
    "none",
    "null",
    "private",
    "public",
    "return",
    "static",
    "true",
    "try",
    "using",
    "var",
    "void",
    "while",
}

_STEP_RECIPE_KEYS: Tuple[str, ...] = ("parameterized_steps", "recorded_steps", "steps")
_JS_REGEX_META_RE = re.compile(r"([.*+?^${}()|\[\]\\])")
_SIMPLE_CSS_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_URL_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")


@dataclass(frozen=True)
class _LocatorSpec:
    """Normalized Playwright locator specification ranked by ``LOCATOR_PRIORITY``."""

    strategy: str
    value: str
    name: Optional[str] = None
    exact: bool = False
    nth: Optional[int] = None
    priority: int = 99


def _normalize_lang(lang: Any) -> Optional[str]:
    """Normalize a requested target language or alias to canonical form."""
    if not isinstance(lang, str):
        return None
    return SUPPORTED_LANGUAGES.get(lang.strip().lower())


def _normalize_strategy(raw: Any) -> str:
    """Normalize a locator strategy name or alias to a ``LOCATOR_PRIORITY`` key."""
    if not isinstance(raw, str):
        return ""
    cleaned = raw.strip().lower()
    return _STRATEGY_ALIASES.get(cleaned, cleaned)


def _escape_string(value: Any, lang: str) -> str:
    """Escape a value as a safe double-quoted string literal for ``lang``."""
    text = "" if value is None else str(value)
    out: List[str] = ['"']
    for ch in text:
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\b":
            out.append("\\b")
        elif ch == "\f":
            out.append("\\f")
        elif code < 0x20 or code == 0x7F:
            out.append(f"\\u{code:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _escape_css_attr_value(value: str) -> str:
    """Escape a value for use inside a double-quoted CSS attribute selector."""
    escaped_chars: List[str] = []
    for ch in value:
        if ch == "\\":
            escaped_chars.append("\\\\")
        elif ch == '"':
            escaped_chars.append('\\"')
        elif ch == "\n":
            escaped_chars.append("\\a ")
        elif ch == "\r":
            escaped_chars.append("\\d ")
        elif ch == "\t":
            escaped_chars.append("\\9 ")
        else:
            escaped_chars.append(ch)
    return "".join(escaped_chars)


def _escape_js_regex_pattern(value: str) -> str:
    """Escape regex metacharacters for a TypeScript ``new RegExp(...)`` call."""
    return _JS_REGEX_META_RE.sub(r"\\\1", value)


def _sanitize_identifier(raw: Any, default: str = "test_webai_flow") -> str:
    """Convert an arbitrary label into a safe identifier across all 4 languages."""
    text = str(raw).strip() if isinstance(raw, str) else ""
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", text).strip("_")
    if not cleaned:
        cleaned = default
    if cleaned[0].isdigit():
        cleaned = f"test_{cleaned}"
    if cleaned.lower() in _RESERVED_IDENTIFIERS:
        cleaned = f"{cleaned}_flow"
    return cleaned


def _to_pascal_case(identifier: str) -> str:
    """Convert a sanitized identifier into a PascalCase class name."""
    parts = [part for part in identifier.split("_") if part]
    if not parts:
        return "WebaiGeneratedTest"
    joined = "".join(part[0].upper() + part[1:] for part in parts)
    if joined[0].isdigit():
        return f"Test{joined}"
    return joined


def _parse_nth(raw_nth: Any) -> Optional[int]:
    """Parse an optional non-negative integer ``nth`` index."""
    if raw_nth is None or isinstance(raw_nth, bool):
        return None
    if isinstance(raw_nth, int) and raw_nth >= 0:
        return raw_nth
    if isinstance(raw_nth, str) and raw_nth.strip().isdigit():
        return int(raw_nth.strip())
    return None


def _parse_locator_dict(entry: Dict[str, Any]) -> Optional[_LocatorSpec]:
    """Parse a recorder-style or semantic-target dictionary into a ``_LocatorSpec``."""
    raw_strategy = entry.get("type") if "type" in entry else entry.get("by")
    strategy = _normalize_strategy(raw_strategy)
    nth = _parse_nth(entry.get("nth"))
    exact = bool(entry.get("exact", False))

    if strategy and strategy in LOCATOR_PRIORITY:
        candidate_fields = _TARGET_FIELD_MAP.get(strategy, ("value",))
        raw_val: Optional[str] = None
        if "type" in entry and isinstance(entry.get("value"), str) and entry["value"].strip():
            raw_val = entry["value"].strip()
        else:
            for field in candidate_fields:
                cand = entry.get(field)
                if isinstance(cand, str) and cand.strip():
                    raw_val = cand.strip()
                    break
        if not raw_val:
            return None

        role_name: Optional[str] = None
        if strategy == "role":
            raw_name = entry.get("name")
            if isinstance(raw_name, str) and raw_name.strip():
                role_name = raw_name.strip()

        return _LocatorSpec(
            strategy=strategy,
            value=raw_val,
            name=role_name,
            exact=exact,
            nth=nth,
            priority=LOCATOR_PRIORITY[strategy],
        )

    for fallback_key, fallback_strategy in (
        ("test_id", "test-id"),
        ("testId", "test-id"),
        ("id", "id"),
        ("css", "css"),
        ("selector", "css"),
        ("xpath", "xpath"),
    ):
        cand = entry.get(fallback_key)
        if isinstance(cand, str) and cand.strip():
            return _LocatorSpec(
                strategy=fallback_strategy,
                value=cand.strip(),
                exact=exact,
                nth=nth,
                priority=LOCATOR_PRIORITY[fallback_strategy],
            )
    return None


def _select_best_locator(step: Dict[str, Any], *, action: str = "") -> Optional[_LocatorSpec]:
    """Select the highest-priority locator from ``step`` using ``LOCATOR_PRIORITY``."""
    candidates: List[_LocatorSpec] = []

    raw_locators = step.get("locators")
    if isinstance(raw_locators, (list, tuple)):
        for item in raw_locators:
            if isinstance(item, dict):
                parsed = _parse_locator_dict(item)
                if parsed is not None:
                    candidates.append(parsed)

    if candidates:
        candidates.sort(key=lambda spec: spec.priority)
        return candidates[0]

    raw_target = step.get("target")
    if isinstance(raw_target, str) and raw_target.strip():
        cleaned_target = raw_target.strip()
        strategy = "xpath" if cleaned_target.startswith("xpath=") else "css"
        return _LocatorSpec(
            strategy=strategy,
            value=cleaned_target,
            priority=LOCATOR_PRIORITY[strategy],
        )
    if isinstance(raw_target, dict):
        parsed_target = _parse_locator_dict(raw_target)
        if parsed_target is not None:
            return parsed_target
    if isinstance(raw_target, (list, tuple)):
        for item in raw_target:
            if isinstance(item, dict):
                parsed = _parse_locator_dict(item)
                if parsed is not None:
                    candidates.append(parsed)
        if candidates:
            candidates.sort(key=lambda spec: spec.priority)
            return candidates[0]

    direct_parsed = _parse_locator_dict(step)
    if direct_parsed is not None:
        return direct_parsed

    step_name = step.get("name")
    if isinstance(step_name, str) and step_name.strip():
        cleaned_name = step_name.strip()
        if action in ("type", "typewithfallback", "select", "select_search"):
            return _LocatorSpec(
                strategy="label",
                value=cleaned_name,
                priority=LOCATOR_PRIORITY["label"],
            )
        if action in ("click", "clickwithfallback", "extract", "extract_text"):
            return _LocatorSpec(
                strategy="text",
                value=cleaned_name,
                priority=LOCATOR_PRIORITY["text"],
            )

    return None


def _page_ref(lang: str) -> str:
    """Return the Playwright page variable identifier for ``lang``."""
    return "Page" if lang == "csharp" else "page"


def _format_locator(spec: _LocatorSpec, lang: str) -> str:
    """Render a ``_LocatorSpec`` into an idiomatic Playwright locator expression."""
    page = _page_ref(lang)
    strategy = spec.strategy
    val = spec.value

    if strategy == "test-id":
        expr = {
            "python": f"{page}.get_by_test_id({_escape_string(val, lang)})",
            "typescript": f"{page}.getByTestId({_escape_string(val, lang)})",
            "java": f"{page}.getByTestId({_escape_string(val, lang)})",
            "csharp": f"{page}.GetByTestId({_escape_string(val, lang)})",
        }[lang]
    elif strategy == "id":
        css_id = f"#{val}" if _SIMPLE_CSS_ID_RE.match(val) else f'[id="{_escape_css_attr_value(val)}"]'
        expr = _locator_css(css_id, lang)
    elif strategy == "name":
        expr = _locator_css(f'[name="{_escape_css_attr_value(val)}"]', lang)
    elif strategy == "href":
        expr = _locator_css(f'[href="{_escape_css_attr_value(val)}"]', lang)
    elif strategy == "aria-label":
        expr = _locator_css(f'[aria-label="{_escape_css_attr_value(val)}"]', lang)
    elif strategy == "css":
        expr = _locator_css(val, lang)
    elif strategy == "xpath":
        xp = val if val.startswith("xpath=") else f"xpath={val}"
        expr = _locator_css(xp, lang)
    elif strategy == "placeholder":
        expr = _format_get_by("placeholder", val, spec.exact, lang)
    elif strategy == "alt":
        expr = _format_get_by("alt", val, spec.exact, lang)
    elif strategy == "title":
        expr = _format_get_by("title", val, spec.exact, lang)
    elif strategy == "label":
        expr = _format_get_by("label", val, spec.exact, lang)
    elif strategy == "text":
        expr = _format_get_by("text", val, spec.exact, lang)
    elif strategy == "role":
        expr = _format_role_locator(val, spec.name, spec.exact, lang)
    else:
        expr = _locator_css(val, lang)

    if spec.nth is not None:
        expr = f"{expr}.Nth({spec.nth})" if lang == "csharp" else f"{expr}.nth({spec.nth})"
    return expr


def _locator_css(selector: str, lang: str) -> str:
    """Format ``page.locator(...)`` / ``Page.Locator(...)`` for ``lang``."""
    page = _page_ref(lang)
    escaped = _escape_string(selector, lang)
    return f"{page}.Locator({escaped})" if lang == "csharp" else f"{page}.locator({escaped})"


def _format_get_by(kind: str, value: str, exact: bool, lang: str) -> str:
    """Format ``get_by_{placeholder,alt_text,title,label,text}`` across all 4 languages."""
    page = _page_ref(lang)
    escaped = _escape_string(value, lang)
    method_map: Dict[str, Tuple[str, str, str]] = {
        "placeholder": ("get_by_placeholder", "getByPlaceholder", "GetByPlaceholder"),
        "alt": ("get_by_alt_text", "getByAltText", "GetByAltText"),
        "title": ("get_by_title", "getByTitle", "GetByTitle"),
        "label": ("get_by_label", "getByLabel", "GetByLabel"),
        "text": ("get_by_text", "getByText", "GetByText"),
    }
    py_name, camel_name, pascal_name = method_map[kind]

    if lang == "python":
        suffix = ", exact=True" if exact else ""
        return f"{page}.{py_name}({escaped}{suffix})"
    if lang == "typescript":
        suffix = ", { exact: true }" if exact else ""
        return f"{page}.{camel_name}({escaped}{suffix})"
    if lang == "java":
        if exact:
            opt_cls = camel_name[0].upper() + camel_name[1:] + "Options"
            return f"{page}.{camel_name}({escaped}, new Page.{opt_cls}().setExact(true))"
        return f"{page}.{camel_name}({escaped})"
    # csharp
    suffix = ", new() { Exact = true }" if exact else ""
    return f"{page}.{pascal_name}({escaped}{suffix})"


def _format_role_locator(
    role: str,
    name: Optional[str],
    exact: bool,
    lang: str,
) -> str:
    """Format ``get_by_role`` across all 4 languages with safe enum fallback."""
    page = _page_ref(lang)
    role_clean = role.strip().lower()

    if lang == "python":
        args = [_escape_string(role_clean, lang)]
        if name:
            args.append(f"name={_escape_string(name, lang)}")
        if exact:
            args.append("exact=True")
        return f"{page}.get_by_role({', '.join(args)})"

    if lang == "typescript":
        opts: List[str] = []
        if name:
            opts.append(f"name: {_escape_string(name, lang)}")
        if exact:
            opts.append("exact: true")
        if opts:
            return f"{page}.getByRole({_escape_string(role_clean, lang)}, {{ {', '.join(opts)} }})"
        return f"{page}.getByRole({_escape_string(role_clean, lang)})"

    if lang == "java":
        java_enum = _JAVA_ARIA_ROLES.get(role_clean)
        if java_enum is None:
            return _locator_css(f'[role="{_escape_css_attr_value(role_clean)}"]', lang)
        opt_calls: List[str] = []
        if name:
            opt_calls.append(f".setName({_escape_string(name, lang)})")
        if exact:
            opt_calls.append(".setExact(true)")
        if opt_calls:
            return f"{page}.getByRole(AriaRole.{java_enum}, new Page.GetByRoleOptions(){''.join(opt_calls)})"
        return f"{page}.getByRole(AriaRole.{java_enum})"

    # csharp
    cs_enum = _CSHARP_ARIA_ROLES.get(role_clean)
    if cs_enum is None:
        return _locator_css(f'[role="{_escape_css_attr_value(role_clean)}"]', lang)
    cs_opts: List[str] = []
    if name:
        cs_opts.append(f"Name = {_escape_string(name, lang)}")
    if exact:
        cs_opts.append("Exact = true")
    if cs_opts:
        return f"{page}.GetByRole(AriaRole.{cs_enum}, new() {{ {', '.join(cs_opts)} }})"
    return f"{page}.GetByRole(AriaRole.{cs_enum})"


def _resolve_url(raw_url: str, base_url: Optional[str]) -> str:
    """Resolve a step URL against ``base_url`` when relative."""
    cleaned = raw_url.strip()
    if not base_url or not base_url.strip():
        return cleaned
    base = base_url.strip()
    if not cleaned:
        return base
    if _URL_SCHEME_RE.match(cleaned) or cleaned.startswith(("about:", "data:", "blob:")):
        return cleaned
    return urljoin(base.rstrip("/") + "/", cleaned)


def _extract_steps(steps_or_skill: Any) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    """Extract and validate a non-empty list of step dicts from list or skill recipe input."""
    raw_steps: Any = None
    if isinstance(steps_or_skill, dict):
        matched_key: Optional[str] = None
        for key in _STEP_RECIPE_KEYS:
            if key in steps_or_skill and steps_or_skill[key] is not None:
                matched_key = key
                raw_steps = steps_or_skill[key]
                break
        if matched_key is None:
            return (
                None,
                "Input skill dict must contain 'parameterized_steps', 'recorded_steps', or 'steps'.",
            )
    elif isinstance(steps_or_skill, (list, tuple)):
        raw_steps = list(steps_or_skill)
    else:
        return (
            None,
            f"Expected list of steps or skill dict, got {type(steps_or_skill).__name__}.",
        )

    if isinstance(raw_steps, (str, bytes, bytearray)) or not isinstance(raw_steps, (list, tuple)):
        return None, "Extracted steps collection must be a list of step dictionaries."

    if len(raw_steps) == 0:
        return None, "Steps list is empty; at least one step is required."

    validated: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_steps):
        if not isinstance(item, dict):
            return None, f"Step at index {idx} must be a dict, got {type(item).__name__}."
        raw_action = item.get("action")
        if not isinstance(raw_action, str) or not raw_action.strip():
            return None, f"Step at index {idx} is missing a non-empty 'action' field."
        validated.append(item)

    return validated, None


def _resolve_export_roots(
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> List[Path]:
    """Resolve permitted output root directories from args, ``WEBAI_EXPORT_ROOT``, or CWD."""
    if allowed_roots is not None:
        if isinstance(allowed_roots, (str, bytes)) or not isinstance(allowed_roots, Sequence):
            raise ValueError("allowed_roots must be a non-empty sequence of paths.")
        roots: List[Path] = []
        for entry in allowed_roots:
            if not isinstance(entry, (str, Path)) or not str(entry).strip():
                raise ValueError("Each allowed_roots entry must be a non-empty str or Path.")
            roots.append(Path(entry).expanduser().resolve(strict=False))
        if not roots:
            raise ValueError("allowed_roots must not be empty.")
        return roots

    env_root = (os.getenv("WEBAI_EXPORT_ROOT") or "").strip()
    if env_root:
        parts = [part.strip() for part in env_root.split(os.pathsep) if part.strip()]
        if parts:
            return [Path(part).expanduser().resolve(strict=False) for part in parts]

    return [Path.cwd().resolve(strict=False)]


def _validate_export_path(
    output_path: Union[str, Path],
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> Path:
    """Validate an export path against null bytes, ``..`` segments, directories, and roots."""
    if not isinstance(output_path, (str, Path)):
        raise ValueError(f"output_path must be str or Path, got {type(output_path).__name__}.")

    raw = str(output_path)
    if "\x00" in raw or not raw.strip():
        raise ValueError(f"Invalid output_path: {output_path!r}")

    cleaned = raw.strip()
    if cleaned in (".", ".."):
        raise ValueError(f"output_path must reference a file, got {output_path!r}")

    raw_parts = Path(cleaned).parts
    if ".." in raw_parts:
        raise PermissionError(f"Path traversal ('..') is not permitted in output_path: {output_path!r}")

    roots = _resolve_export_roots(allowed_roots=allowed_roots)
    candidate = Path(cleaned).expanduser()
    if candidate.is_absolute():
        resolved = candidate.resolve(strict=False)
    else:
        resolved = (roots[0] / candidate).resolve(strict=False)

    if not any(resolved.is_relative_to(root) for root in roots):
        raise PermissionError(
            f"output_path '{resolved}' escapes allowed export directories."
        )

    if resolved in roots or (resolved.exists() and resolved.is_dir()):
        raise ValueError(f"output_path must be a file path, not a directory: '{resolved}'")

    return resolved


def _comment_line(text: str, lang: str) -> str:
    """Format a single-line comment safely for ``lang``."""
    safe_text = text.replace("\r", " ").replace("\n", " ")
    return f"# {safe_text}" if lang == "python" else f"// {safe_text}"


def _emit_goto(url: str, lang: str) -> str:
    """Emit a page navigation statement in ``lang``."""
    lit = _escape_string(url, lang)
    if lang == "python":
        return f"await page.goto({lit})"
    if lang == "typescript":
        return f"await page.goto({lit});"
    if lang == "java":
        return f"page.navigate({lit});"
    return f"await Page.GotoAsync({lit});"


def _emit_click(loc_expr: str, lang: str) -> str:
    """Emit a click statement for ``loc_expr`` in ``lang``."""
    if lang == "python":
        return f"await {loc_expr}.click()"
    if lang == "typescript":
        return f"await {loc_expr}.click();"
    if lang == "java":
        return f"{loc_expr}.click();"
    return f"await {loc_expr}.ClickAsync();"


def _emit_fill(loc_expr: str, text: str, lang: str) -> str:
    """Emit a fill/type statement for ``loc_expr`` in ``lang``."""
    lit = _escape_string(text, lang)
    if lang == "python":
        return f"await {loc_expr}.fill({lit})"
    if lang == "typescript":
        return f"await {loc_expr}.fill({lit});"
    if lang == "java":
        return f"{loc_expr}.fill({lit});"
    return f"await {loc_expr}.FillAsync({lit});"


def _emit_select(loc_expr: str, option_text: str, lang: str) -> str:
    """Emit a dropdown selectOption statement in ``lang``."""
    lit = _escape_string(option_text, lang)
    if lang == "python":
        return f"await {loc_expr}.select_option({lit})"
    if lang == "typescript":
        return f"await {loc_expr}.selectOption({lit});"
    if lang == "java":
        return f"{loc_expr}.selectOption({lit});"
    return f"await {loc_expr}.SelectOptionAsync({lit});"


def _emit_select_search(
    loc_expr: str,
    query: str,
    option_text: str,
    lang: str,
) -> List[str]:
    """Emit searchable dropdown interaction lines in ``lang``."""
    lines: List[str] = [_emit_click(loc_expr, lang)]
    if query:
        q_lit = _escape_string(query, lang)
        if lang == "python":
            lines.append(f"await page.keyboard.type({q_lit})")
        elif lang == "typescript":
            lines.append(f"await page.keyboard.type({q_lit});")
        elif lang == "java":
            lines.append(f"page.keyboard().type({q_lit});")
        else:
            lines.append(f"await Page.Keyboard.TypeAsync({q_lit});")

    if option_text:
        opt_loc = _format_role_locator("option", option_text, False, lang)
        first_expr = f"{opt_loc}.First" if lang == "csharp" else (
            f"{opt_loc}.first" if lang == "python" else f"{opt_loc}.first()"
        )
        lines.append(_emit_click(first_expr, lang))
    return lines


def _emit_press_key(key: str, loc_expr: Optional[str], lang: str) -> str:
    """Emit a key press statement on either a locator or ``page.keyboard``."""
    lit = _escape_string(key, lang)
    if loc_expr:
        if lang == "python":
            return f"await {loc_expr}.press({lit})"
        if lang == "typescript":
            return f"await {loc_expr}.press({lit});"
        if lang == "java":
            return f"{loc_expr}.press({lit});"
        return f"await {loc_expr}.PressAsync({lit});"

    if lang == "python":
        return f"await page.keyboard.press({lit})"
    if lang == "typescript":
        return f"await page.keyboard.press({lit});"
    if lang == "java":
        return f"page.keyboard().press({lit});"
    return f"await Page.Keyboard.PressAsync({lit});"


def _parse_wait_ms(step: Dict[str, Any]) -> int:
    """Parse wait duration in non-negative milliseconds from ``step``."""
    for ms_key in ("timeout_ms", "timeoutMs", "ms", "duration_ms"):
        raw_ms = step.get(ms_key)
        if raw_ms is not None and not isinstance(raw_ms, bool):
            try:
                return max(0, int(round(float(raw_ms))))
            except (ValueError, TypeError):
                pass

    raw_sec = step.get("seconds") if step.get("seconds") is not None else step.get("value")
    if raw_sec is not None and not isinstance(raw_sec, bool):
        try:
            return max(0, int(round(float(raw_sec) * 1000.0)))
        except (ValueError, TypeError):
            pass
    return 1000


def _emit_wait_ms(ms: int, lang: str) -> str:
    """Emit a timeout wait statement in ``lang``."""
    if lang == "python":
        return f"await page.wait_for_timeout({ms})"
    if lang == "typescript":
        return f"await page.waitForTimeout({ms});"
    if lang == "java":
        return f"page.waitForTimeout({ms});"
    return f"await Page.WaitForTimeoutAsync({ms});"


def _emit_regex_expr(text: str, lang: str) -> str:
    """Emit a substring-matching regex literal/object in ``lang``."""
    if lang == "python":
        return f"re.compile(re.escape({_escape_string(text, lang)}))"
    if lang == "typescript":
        pattern_lit = _escape_string(_escape_js_regex_pattern(text), lang)
        return f"new RegExp({pattern_lit})"
    if lang == "java":
        return f"Pattern.compile(Pattern.quote({_escape_string(text, lang)}))"
    return f"new Regex(Regex.Escape({_escape_string(text, lang)}))"


def _emit_assert_url(expected: str, *, exact: bool, lang: str) -> str:
    """Emit a URL expectation assertion in ``lang``."""
    arg = _escape_string(expected, lang) if exact else _emit_regex_expr(expected, lang)
    if lang == "python":
        return f"await expect(page).to_have_url({arg})"
    if lang == "typescript":
        return f"await expect(page).toHaveURL({arg});"
    if lang == "java":
        return f"assertThat(page).hasURL({arg});"
    return f"await Expect(Page).ToHaveURLAsync({arg});"


def _emit_assert_title_contains(expected: str, lang: str) -> str:
    """Emit a page title substring expectation assertion in ``lang``."""
    arg = _emit_regex_expr(expected, lang)
    if lang == "python":
        return f"await expect(page).to_have_title({arg})"
    if lang == "typescript":
        return f"await expect(page).toHaveTitle({arg});"
    if lang == "java":
        return f"assertThat(page).hasTitle({arg});"
    return f"await Expect(Page).ToHaveTitleAsync({arg});"


def _emit_assert_visibility(loc_expr: str, *, visible: bool, lang: str) -> str:
    """Emit a visibility or hiddenness assertion on ``loc_expr`` in ``lang``."""
    if lang == "python":
        method = "to_be_visible" if visible else "to_be_hidden"
        return f"await expect({loc_expr}).{method}()"
    if lang == "typescript":
        method = "toBeVisible" if visible else "toBeHidden"
        return f"await expect({loc_expr}).{method}();"
    if lang == "java":
        method = "isVisible" if visible else "isHidden"
        return f"assertThat({loc_expr}).{method}();"
    method = "ToBeVisibleAsync" if visible else "ToBeHiddenAsync"
    return f"await Expect({loc_expr}).{method}();"


def _emit_assert_value(loc_expr: str, expected: str, *, exact: bool, lang: str) -> str:
    """Emit an input value expectation assertion on ``loc_expr`` in ``lang``."""
    arg = _escape_string(expected, lang) if exact else _emit_regex_expr(expected, lang)
    if lang == "python":
        return f"await expect({loc_expr}).to_have_value({arg})"
    if lang == "typescript":
        return f"await expect({loc_expr}).toHaveValue({arg});"
    if lang == "java":
        return f"assertThat({loc_expr}).hasValue({arg});"
    return f"await Expect({loc_expr}).ToHaveValueAsync({arg});"


def _emit_assert_list_visible(loc_expr: str, min_items: int, lang: str) -> List[str]:
    """Emit assertions verifying at least ``min_items`` matching items exist and are visible."""
    count_min = max(1, min_items)
    if lang == "python":
        return [
            f"assert await {loc_expr}.count() >= {count_min}",
            f"await expect({loc_expr}.first).to_be_visible()",
        ]
    if lang == "typescript":
        return [
            f"expect(await {loc_expr}.count()).toBeGreaterThanOrEqual({count_min});",
            f"await expect({loc_expr}.first()).toBeVisible();",
        ]
    if lang == "java":
        return [
            f"Assertions.assertTrue({loc_expr}.count() >= {count_min});",
            f"assertThat({loc_expr}.first()).isVisible();",
        ]
    return [
        f"Assert.That(await {loc_expr}.CountAsync(), Is.GreaterThanOrEqualTo({count_min}));",
        f"await Expect({loc_expr}.First).ToBeVisibleAsync();",
    ]


def _emit_extract(
    var_name: str,
    loc_expr: str,
    *,
    extract_type: str,
    attribute_name: Optional[str],
    declared_vars: Set[str],
    lang: str,
) -> str:
    """Emit text or attribute extraction assigned to ``var_name`` in ``lang``."""
    already_declared = var_name in declared_vars
    declared_vars.add(var_name)

    if extract_type == "attribute" and attribute_name:
        attr_lit = _escape_string(attribute_name, lang)
        if lang == "python":
            return f"{var_name} = await {loc_expr}.get_attribute({attr_lit})"
        if lang == "typescript":
            prefix = "" if already_declared else "const "
            return f"{prefix}{var_name} = await {loc_expr}.getAttribute({attr_lit});"
        if lang == "java":
            prefix = "" if already_declared else "String "
            return f"{prefix}{var_name} = {loc_expr}.getAttribute({attr_lit});"
        prefix = "" if already_declared else "var "
        return f"{prefix}{var_name} = await {loc_expr}.GetAttributeAsync({attr_lit});"

    if lang == "python":
        return f"{var_name} = await {loc_expr}.inner_text()"
    if lang == "typescript":
        prefix = "" if already_declared else "const "
        return f"{prefix}{var_name} = await {loc_expr}.innerText();"
    if lang == "java":
        prefix = "" if already_declared else "String "
        return f"{prefix}{var_name} = {loc_expr}.innerText();"
    prefix = "" if already_declared else "var "
    return f"{prefix}{var_name} = await {loc_expr}.InnerTextAsync();"


def _with_first_locator(expr: str, lang: str) -> str:
    """Append ``.first`` / ``.first()`` / ``.First`` to avoid strict-mode collisions."""
    if lang == "python":
        return f"{expr}.first"
    if lang == "typescript":
        return f"{expr}.first()"
    if lang == "java":
        return f"{expr}.first()"
    return f"{expr}.First"


def _step_to_lines(
    step: Dict[str, Any],
    *,
    lang: str,
    base_url: Optional[str],
    declared_vars: Set[str],
    needs_regex: List[bool],
) -> List[str]:
    """Translate a single WebAI step dictionary into target-language code lines."""
    action = str(step.get("action", "")).strip().lower()

    if action in ("open", "goto", "navigate"):
        raw_url = str(step.get("url") or step.get("value") or "")
        resolved = _resolve_url(raw_url, base_url)
        if not resolved:
            return [_comment_line(f"Skipped {action}: missing url", lang)]
        return [_emit_goto(resolved, lang)]

    if action in ("click", "clickwithfallback"):
        spec = _select_best_locator(step, action=action)
        if spec is None:
            return [_comment_line(f"Skipped {action}: no locator available", lang)]
        return [_emit_click(_format_locator(spec, lang), lang)]

    if action in ("type", "typewithfallback"):
        spec = _select_best_locator(step, action=action)
        if spec is None:
            return [_comment_line(f"Skipped {action}: no locator available", lang)]
        text_val = step.get("value")
        if text_val is None:
            text_val = step.get("text", "")
        return [_emit_fill(_format_locator(spec, lang), str(text_val or ""), lang)]

    if action in ("select", "selectsmart", "select_smart"):
        spec = _select_best_locator(step, action="select")
        if spec is None:
            return [_comment_line(f"Skipped {action}: no locator available", lang)]
        option = (
            step.get("option_text")
            if step.get("option_text") is not None
            else (
                step.get("optionText")
                if step.get("optionText") is not None
                else step.get("value", "")
            )
        )
        return [_emit_select(_format_locator(spec, lang), str(option or ""), lang)]

    if action in ("select_search", "selectsearchsmart", "select_search_smart"):
        spec = _select_best_locator(step, action="select_search")
        if spec is None:
            return [_comment_line(f"Skipped {action}: no locator available", lang)]
        query = str(step.get("query") or step.get("search") or "")
        option = (
            step.get("option_text")
            if step.get("option_text") is not None
            else (
                step.get("optionText")
                if step.get("optionText") is not None
                else step.get("value", "")
            )
        )
        return _emit_select_search(_format_locator(spec, lang), query, str(option or ""), lang)

    if action in ("press_key", "presskey"):
        key = str(step.get("key") or step.get("value") or "Enter")
        spec = _select_best_locator(step, action="press_key")
        loc_expr = _format_locator(spec, lang) if spec is not None else None
        return [_emit_press_key(key, loc_expr, lang)]

    if action == "wait":
        return [_emit_wait_ms(_parse_wait_ms(step), lang)]

    if action == "assert":
        condition = str(
            step.get("condition")
            or (step.get("target") if isinstance(step.get("target"), str) else "")
            or "url_contains"
        ).strip().lower()
        expected = str(
            step.get("value")
            if step.get("value") is not None
            else (
                step.get("expected")
                if step.get("expected") is not None
                else (step.get("text") or step.get("contains") or "")
            )
        )

        if condition == "url_contains":
            needs_regex[0] = True
            return [_emit_assert_url(expected, exact=False, lang=lang)]
        if condition == "url_equals":
            return [_emit_assert_url(expected, exact=True, lang=lang)]
        if condition == "title_contains":
            needs_regex[0] = True
            return [_emit_assert_title_contains(expected, lang)]
        if condition in ("visible", "element_visible", "text_visible"):
            spec = _select_best_locator(step, action=action)
            if spec is None and expected:
                spec = _LocatorSpec(strategy="text", value=expected, priority=LOCATOR_PRIORITY["text"])
            if spec is None:
                return [_comment_line("Skipped assert visible: missing locator/text", lang)]
            return [_emit_assert_visibility(_format_locator(spec, lang), visible=True, lang=lang)]
        if condition in ("not_visible", "hidden"):
            spec = _select_best_locator(step, action=action)
            if spec is None and expected:
                spec = _LocatorSpec(strategy="text", value=expected, priority=LOCATOR_PRIORITY["text"])
            if spec is None:
                return [_comment_line("Skipped assert hidden: missing locator/text", lang)]
            return [_emit_assert_visibility(_format_locator(spec, lang), visible=False, lang=lang)]
        return [_comment_line(f"Unsupported assert condition: {condition}", lang)]

    if action in ("verify_url", "verifyurl"):
        expected = str(
            step.get("contains")
            if step.get("contains") is not None
            else (
                step.get("url")
                if step.get("url") is not None
                else (step.get("value") or step.get("expected") or "")
            )
        )
        exact = bool(step.get("exact", False))
        if not exact:
            needs_regex[0] = True
        return [_emit_assert_url(expected, exact=exact, lang=lang)]

    if action in (
        "verify_element",
        "verifyelement",
        "verify_visible",
        "verifyvisible",
        "verify_element_visible",
        "verifyelementvisible",
    ):
        spec = _select_best_locator(step, action=action)
        if spec is None:
            fallback_txt = step.get("text") if step.get("text") is not None else (step.get("value") or step.get("name"))
            if isinstance(fallback_txt, str) and fallback_txt.strip():
                spec = _LocatorSpec(
                    strategy="text",
                    value=fallback_txt.strip(),
                    exact=bool(step.get("exact", False)),
                    priority=LOCATOR_PRIORITY["text"],
                )
        if spec is None:
            return [_comment_line(f"Skipped {action}: missing locator or text", lang)]
        return [_emit_assert_visibility(_format_locator(spec, lang), visible=True, lang=lang)]

    if action in (
        "verify_text",
        "verifytext",
        "verify_text_visible",
        "verifytextvisible",
    ):
        text_val = step.get("text") if step.get("text") is not None else (step.get("value") or step.get("expected") or "")
        exact = bool(step.get("exact", False))
        spec = _select_best_locator(step, action=action)
        if spec is not None:
            loc_expr = _format_locator(spec, lang)
            lit = _escape_string(str(text_val or ""), lang)
            if lang == "python":
                method = "to_have_text" if exact else "to_contain_text"
                return [f"await expect({loc_expr}).{method}({lit})"]
            if lang == "typescript":
                method = "toHaveText" if exact else "toContainText"
                return [f"await expect({loc_expr}).{method}({lit});"]
            if lang == "java":
                method = "hasText" if exact else "containsText"
                return [f"assertThat({loc_expr}).{method}({lit});"]
            method = "ToHaveTextAsync" if exact else "ToContainTextAsync"
            return [f"await Expect({loc_expr}).{method}({lit});"]

        text_spec = _LocatorSpec(
            strategy="text",
            value=str(text_val or ""),
            exact=exact,
            priority=LOCATOR_PRIORITY["text"],
        )
        loc_expr = _with_first_locator(_format_locator(text_spec, lang), lang)
        return [_emit_assert_visibility(loc_expr, visible=True, lang=lang)]

    if action in ("verify_list_visible", "verifylistvisible"):
        spec = _select_best_locator(step, action=action)
        if spec is None:
            return [_comment_line(f"Skipped {action}: missing target locator", lang)]
        raw_min = step.get("min_items") if step.get("min_items") is not None else step.get("minItems", 1)
        try:
            min_items = max(1, int(raw_min))
        except (ValueError, TypeError):
            min_items = 1
        return _emit_assert_list_visible(_format_locator(spec, lang), min_items, lang)

    if action in ("verify_value", "verifyvalue"):
        spec = _select_best_locator(step, action=action)
        if spec is None:
            return [_comment_line(f"Skipped {action}: missing target locator", lang)]
        expected = str(
            step.get("expected")
            if step.get("expected") is not None
            else (step.get("value") or "")
        )
        exact = bool(step.get("exact", True))
        if not exact:
            needs_regex[0] = True
        return [_emit_assert_value(_format_locator(spec, lang), expected, exact=exact, lang=lang)]

    if action in ("extract", "extract_text", "extracttext"):
        spec = _select_best_locator(step, action=action)
        if spec is None:
            return [_comment_line(f"Skipped {action}: missing locator", lang)]
        raw_var = step.get("name") or step.get("key") or "extracted_value"
        var_name = _sanitize_identifier(raw_var, default="extracted_value")
        extract_type = str(step.get("extract_type") or step.get("extractType") or "text").strip().lower()
        attr_name = step.get("attribute_name") or step.get("attributeName")
        return [
            _emit_extract(
                var_name,
                _format_locator(spec, lang),
                extract_type=extract_type,
                attribute_name=str(attr_name) if attr_name else None,
                declared_vars=declared_vars,
                lang=lang,
            )
        ]

    if action == "done":
        summary = str(step.get("summary") or "Flow completed").strip()
        return [_comment_line(f"done: {summary}", lang)]

    return [_comment_line(f"Unsupported action: {action}", lang)]


def _render_document(
    body_lines: List[str],
    *,
    lang: str,
    test_name: str,
    needs_regex: bool,
) -> str:
    """Wrap generated step lines in the complete test file boilerplate for ``lang``."""
    safe_ident = _sanitize_identifier(test_name, default="test_webai_flow")

    if lang == "python":
        header: List[str] = []
        if needs_regex:
            header.append("import re")
        header.extend(
            [
                "import pytest",
                "from playwright.async_api import Page, expect",
                "",
                "",
                "@pytest.mark.asyncio",
                f"async def {safe_ident}(page: Page) -> None:",
            ]
        )
        indented = [f"    {line}" for line in body_lines] or ["    pass"]
        return "\n".join(header + indented) + "\n"

    if lang == "typescript":
        header = [
            "import { test, expect } from '@playwright/test';",
            "",
            f"test({_escape_string(safe_ident, 'typescript')}, async ({{ page }}) => {{",
        ]
        indented = [f"  {line}" for line in body_lines]
        return "\n".join(header + indented + ["});"]) + "\n"

    if lang == "java":
        class_name = _to_pascal_case(safe_ident)
        header = [
            "import com.microsoft.playwright.*;",
            "import com.microsoft.playwright.options.*;",
            "import static com.microsoft.playwright.assertions.PlaywrightAssertions.assertThat;",
            "import org.junit.jupiter.api.*;",
        ]
        if needs_regex:
            header.append("import java.util.regex.Pattern;")
        header.extend(
            [
                "",
                f"public class {class_name} {{",
                "    @Test",
                f"    void {safe_ident}() {{",
                "        try (Playwright playwright = Playwright.create()) {",
                "            Browser browser = playwright.chromium().launch();",
                "            Page page = browser.newPage();",
            ]
        )
        indented = [f"            {line}" for line in body_lines]
        footer = [
            "        }",
            "    }",
            "}",
        ]
        return "\n".join(header + indented + footer) + "\n"

    # csharp
    class_name = _to_pascal_case(safe_ident)
    header = [
        "using Microsoft.Playwright;",
        "using Microsoft.Playwright.NUnit;",
        "using NUnit.Framework;",
    ]
    if needs_regex:
        header.append("using System.Text.RegularExpressions;")
    header.extend(
        [
            "using System.Threading.Tasks;",
            "",
            "namespace WebaiGeneratedTests",
            "{",
            "    [TestFixture]",
            f"    public class {class_name} : PageTest",
            "    {",
            "        [Test]",
            f"        public async Task {safe_ident}()",
            "        {",
        ]
    )
    indented = [f"            {line}" for line in body_lines]
    footer = [
        "        }",
        "    }",
        "}",
    ]
    return "\n".join(header + indented + footer) + "\n"


def export_codegen(
    steps_or_skill: Union[Sequence[Dict[str, Any]], Dict[str, Any]],
    *,
    lang: str = "python",
    test_name: str = "test_webai_flow",
    base_url: Optional[str] = None,
    output_path: Optional[Union[str, Path]] = None,
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
) -> Dict[str, Any]:
    """Export recorded steps or a skill recipe into runnable Playwright test code.

    Args:
        steps_or_skill: Either a sequence of recorded step dictionaries or a skill
            recipe dictionary containing ``parameterized_steps``, ``recorded_steps``,
            or ``steps``.
        lang: Target test language (``python``/``py``, ``typescript``/``ts``,
            ``java``, ``csharp``/``cs``/``c#``), case-insensitive.
        test_name: Generated test function or method name.
        base_url: Optional base URL used to resolve relative navigation URLs.
        output_path: Optional file path to write the generated code into.
        allowed_roots: Optional explicit permitted export root directories; falls back
            to ``WEBAI_EXPORT_ROOT`` env var or ``Path.cwd()``.

    Returns:
        Dictionary with ``{"ok": True, "lang": ..., "code": ..., "steps_count": ...,
        "output_path": ...}`` on success, or ``{"ok": False, "error": ...}`` on
        invalid inputs or unsafe ``output_path``.
    """
    canonical_lang = _normalize_lang(lang)
    if canonical_lang is None:
        return {
            "ok": False,
            "error": (
                f"Unsupported language {lang!r}. Expected one of: "
                "python (py), typescript (ts), java, csharp (cs, c#)."
            ),
        }

    steps, step_err = _extract_steps(steps_or_skill)
    if step_err is not None or steps is None:
        return {"ok": False, "error": step_err or "Invalid steps input."}

    body_lines: List[str] = []
    declared_vars: Set[str] = set()
    needs_regex: List[bool] = [False]

    has_nav_step = any(
        str(step.get("action", "")).strip().lower() in ("open", "goto", "navigate")
        for step in steps
    )
    if base_url and base_url.strip() and not has_nav_step:
        body_lines.append(_emit_goto(base_url.strip(), canonical_lang))

    for step in steps:
        body_lines.extend(
            _step_to_lines(
                step,
                lang=canonical_lang,
                base_url=base_url,
                declared_vars=declared_vars,
                needs_regex=needs_regex,
            )
        )

    code = _render_document(
        body_lines,
        lang=canonical_lang,
        test_name=test_name,
        needs_regex=needs_regex[0],
    )

    written_path: Optional[str] = None
    if output_path is not None:
        try:
            validated_path = _validate_export_path(output_path, allowed_roots=allowed_roots)
            validated_path.parent.mkdir(parents=True, exist_ok=True)
            validated_path.write_text(code, encoding="utf-8")
            written_path = str(validated_path)
        except (ValueError, PermissionError, OSError) as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    return {
        "ok": True,
        "lang": canonical_lang,
        "code": code,
        "steps_count": len(steps),
        "output_path": written_path,
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for ``codegen_exporter``."""
    parser = argparse.ArgumentParser(
        prog="codegen_exporter",
        description="Export WebAI recorded steps or skill JSON into Playwright tests.",
    )
    parser.add_argument(
        "--input",
        "-i",
        required=True,
        help="Path to recorded_steps.json or skill recipe JSON file.",
    )
    parser.add_argument(
        "--lang",
        "-l",
        default="python",
        help="Target language: python (py), typescript (ts), java, csharp (cs, c#).",
    )
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="Optional output file path (prints code to stdout when omitted).",
    )
    parser.add_argument(
        "--test-name",
        default="test_webai_flow",
        help="Generated test function/method name.",
    )
    parser.add_argument(
        "--base-url",
        default=None,
        help="Optional base URL for resolving relative navigation URLs.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint for exporting WebAI steps/skills to Playwright test code."""
    parser = _build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    input_path = Path(args.input)
    try:
        raw_text = input_path.read_text(encoding="utf-8")
        payload = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"Error reading input '{input_path}': {exc}", file=sys.stderr)
        return 1

    result = export_codegen(
        payload,
        lang=args.lang,
        test_name=args.test_name,
        base_url=args.base_url,
        output_path=args.output,
    )
    if not result.get("ok"):
        print(f"Export failed: {result.get('error', 'Unknown error')}", file=sys.stderr)
        return 1

    if result.get("output_path"):
        print(
            f"Exported {result['steps_count']} steps ({result['lang']}) to {result['output_path']}"
        )
    else:
        print(result["code"], end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
