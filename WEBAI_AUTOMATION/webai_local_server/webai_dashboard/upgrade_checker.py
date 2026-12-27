"""
5-Gate Upgrade Checker & Ephemeral Sandbox Plugin for the WebAI Control Plane.

Provides version discovery (`scan_available_upgrades`), AST + Graphify impact
mapping (`build_impact_map`), an isolated 5-gate upgrade sandbox
(`run_upgrade_sandbox`), and gated approval/rejection workflows
(`approve_upgrade`, `reject_upgrade`) using only the Python standard library
and the local `security_scanner` plugin.
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import urllib.error
import urllib.request
import uuid

try:
    from . import security_scanner
except ImportError:  # pragma: no cover
    import security_scanner  # type: ignore[no-redef]

logger = logging.getLogger(__name__)

SKIP_SCAN_DIRS: Set[str] = {
    ".venv",
    "venv",
    ".git",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
}

PACKAGE_IMPORT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "python-multipart": ("multipart", "python_multipart"),
    "pyyaml": ("yaml",),
    "beautifulsoup4": ("bs4",),
    "google-cloud-storage": ("google", "google.cloud", "google.cloud.storage"),
    "scikit-learn": ("sklearn",),
    "pillow": ("PIL",),
    "python-jose": ("jose",),
    "python-dotenv": ("dotenv",),
    "psycopg2-binary": ("psycopg2",),
}

_REQUIREMENT_LINE_RE = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[([^\]]+)\])?\s*(.*)$"
)
_PYTEST_FAILED_LINE_RE = re.compile(r"^FAILED\s+(\S+)", re.MULTILINE)
_PYTEST_COUNTS_RE = re.compile(r"(\d+)\s+failed")
_ARIA_HASH_RE = re.compile(r"[0-9a-f]{64}")

_RUN_LOCK = threading.RLock()
_UPGRADE_RUNS: Dict[str, Dict[str, Any]] = {}


class UpgradeCheckerError(Exception):
    """Base exception for upgrade checker and 5-gate sandbox errors."""


class UpgradeNotFoundError(UpgradeCheckerError):
    """Raised when a requested upgrade run ID does not exist in the registry."""


class UpgradeGateBlockedError(UpgradeCheckerError):
    """Raised when attempting to approve an upgrade whose gates are not all green."""


def _default_repo_root() -> Path:
    """Return the repository root inferred from this module's path."""
    return Path(__file__).resolve().parents[2]


def _utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def _normalize_pkg_name(name: str) -> str:
    """Normalize a PyPI package name per PEP 503 for reliable comparison."""
    return re.sub(r"[-_.]+", "-", name.strip()).lower()


def _strip_version_specifier(raw_target: str) -> str:
    """Extract the bare package name from a requirement or version string."""
    cleaned = raw_target.strip().split(";")[0].strip()
    match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", cleaned)
    return match.group(1) if match else cleaned


def _parse_version_tuple(version_str: Optional[str]) -> Tuple[Tuple[int, Any], ...]:
    """Convert a version string into a comparable tuple without external deps."""
    if not version_str:
        return ()
    cleaned = version_str.strip().lstrip("vV")
    parts = re.split(r"[.\-+_]", cleaned)
    parsed: List[Tuple[int, Any]] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            parsed.append((1, int(part)))
        else:
            subparts = re.findall(r"\d+|[A-Za-z]+", part)
            for sub in subparts:
                if sub.isdigit():
                    parsed.append((1, int(sub)))
                else:
                    parsed.append((0, sub.lower()))
    return tuple(parsed)


def _is_update_available(
    current_version: Optional[str],
    latest_version: Optional[str],
) -> bool:
    """Return True when both versions are known and latest > current."""
    if not current_version or not latest_version:
        return False
    try:
        from packaging.version import InvalidVersion, Version

        try:
            return Version(latest_version) > Version(current_version)
        except InvalidVersion:
            pass
    except ImportError:
        pass
    return _parse_version_tuple(latest_version) > _parse_version_tuple(current_version)


def _collect_pip_installed_versions(python_exe: Optional[str] = None) -> Dict[str, str]:
    """Collect installed package versions via `pip list --format=json` safely."""
    exe = python_exe or sys.executable
    try:
        completed = subprocess.run(
            [exe, "-m", "pip", "list", "--format=json"],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        if completed.returncode != 0 or not (completed.stdout or "").strip():
            return {}
        payload = json.loads(completed.stdout)
        if not isinstance(payload, list):
            return {}
        versions: Dict[str, str] = {}
        for item in payload:
            if isinstance(item, dict) and item.get("name") and item.get("version"):
                versions[_normalize_pkg_name(str(item["name"]))] = str(item["version"])
        return versions
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        logger.debug("pip list fallback failed: %s", exc)
        return {}


def _resolve_installed_version(
    pkg_name: str,
    pip_cache: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """Resolve an installed package's version via `importlib.metadata` or `pip list`."""
    candidates = (pkg_name, pkg_name.replace("-", "_"), _normalize_pkg_name(pkg_name))
    for candidate in candidates:
        try:
            return importlib.metadata.version(candidate)
        except importlib.metadata.PackageNotFoundError:
            continue
        except (ValueError, OSError) as exc:
            logger.debug("importlib.metadata lookup error for %s: %s", candidate, exc)

    if pip_cache:
        return pip_cache.get(_normalize_pkg_name(pkg_name))
    return None


def _fetch_pypi_latest_version(pkg_name: str, timeout: float = 3.0) -> Optional[str]:
    """Fetch the latest package version from PyPI JSON API with offline fallback."""
    normalized = _normalize_pkg_name(pkg_name)
    url = f"https://pypi.org/pypi/{normalized}/json"
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "webai-upgrade-checker/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
        payload = json.loads(raw)
        if isinstance(payload, dict):
            info = payload.get("info")
            if isinstance(info, dict):
                version = info.get("version")
                if isinstance(version, str) and version.strip():
                    return version.strip()
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        logger.debug("PyPI lookup failed for %s: %s", pkg_name, exc)
    return None


def _parse_requirements_file(req_path: Path) -> List[Dict[str, str]]:
    """Parse package names and specifiers from a pip `requirements.txt` file."""
    if not req_path.is_file():
        return []
    entries: List[Dict[str, str]] = []
    try:
        lines = req_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning("Failed to read requirements file %s: %s", req_path, exc)
        return []

    for raw_line in lines:
        no_comment = raw_line.split("#", 1)[0].strip()
        if not no_comment or no_comment.startswith("-"):
            continue
        no_marker = no_comment.split(";", 1)[0].strip()
        match = _REQUIREMENT_LINE_RE.match(no_marker)
        if not match:
            continue
        pkg_name = match.group(1)
        extras = match.group(2) or ""
        specifier = match.group(3).strip()
        entries.append(
            {
                "name": pkg_name,
                "extras": extras,
                "specifier": specifier,
            }
        )
    return entries


def _detect_node_version() -> Tuple[Optional[str], Optional[str]]:
    """Detect installed Node.js version using `shutil.which('node')`."""
    node_bin = shutil.which("node")
    if not node_bin:
        return None, None
    try:
        completed = subprocess.run(
            [node_bin, "--version"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if completed.returncode == 0:
            raw_ver = (completed.stdout or "").strip()
            if raw_ver:
                return raw_ver.lstrip("vV"), node_bin
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("Node version check failed: %s", exc)
    return None, node_bin


def _collect_tool_status() -> Dict[str, Dict[str, Any]]:
    """Collect availability badges for security tools and upgrade sandbox CLIs."""
    status = security_scanner.check_tool_availability()
    for tool in ("git", "uv", "node"):
        resolved = shutil.which(tool)
        status[tool] = {
            "command": tool,
            "status": "available" if resolved else "missing",
            "available": bool(resolved),
            "path": resolved,
        }
    status["python"] = {
        "command": sys.executable,
        "status": "available",
        "available": True,
        "path": sys.executable,
    }
    return status


def scan_available_upgrades(
    repo_root: Optional[Path] = None,
    check_pypi: bool = True,
) -> Dict[str, Any]:
    """
    Scan current vs. available versions across runtimes and tier requirements.

    Inspects Python, Node.js, Playwright, and all repository requirement tiers
    (`api_server`, `dashboard`, `playwright_client`, and `worker` when present).
    Degrades gracefully when offline or when optional CLIs (`node`, `uv`) are absent.
    """
    resolved_root = Path(repo_root).resolve() if repo_root is not None else _default_repo_root()
    tier_paths = security_scanner.resolve_tier_requirements(repo_root=resolved_root)
    tool_status = _collect_tool_status()
    warnings: List[str] = []

    pip_cache = _collect_pip_installed_versions()
    pypi_cache: Dict[str, Optional[str]] = {}
    offline_warned = False

    def _get_latest(pkg_name: str) -> Optional[str]:
        nonlocal offline_warned
        if not check_pypi:
            return None
        key = _normalize_pkg_name(pkg_name)
        if key not in pypi_cache:
            pypi_cache[key] = _fetch_pypi_latest_version(pkg_name)
            if pypi_cache[key] is None and not offline_warned:
                warnings.append("PyPI metadata unavailable for one or more packages (offline or rate-limited).")
                offline_warned = True
        return pypi_cache[key]

    # Runtimes
    python_version = sys.version.split()[0]
    node_version, _ = _detect_node_version()
    if node_version is None:
        warnings.append("Node.js runtime not found on PATH; JS syntax check will be skipped.")

    playwright_spec: Optional[str] = None
    pw_req_path = tier_paths.get("playwright_client")
    if pw_req_path is not None:
        for entry in _parse_requirements_file(pw_req_path):
            if _normalize_pkg_name(entry["name"]) == "playwright":
                playwright_spec = entry["specifier"] or None
                break

    pw_current = _resolve_installed_version("playwright", pip_cache)
    pw_latest = _get_latest("playwright")
    runtimes: List[Dict[str, Any]] = [
        {
            "name": "python",
            "tier": "system",
            "current_version": python_version,
            "latest_version": None,
            "specifier": None,
            "update_available": False,
            "kind": "runtime",
        },
        {
            "name": "node",
            "tier": "dashboard",
            "current_version": node_version,
            "latest_version": None,
            "specifier": None,
            "update_available": False,
            "kind": "runtime",
        },
        {
            "name": "playwright",
            "tier": "playwright_client",
            "current_version": pw_current,
            "latest_version": pw_latest,
            "specifier": playwright_spec,
            "update_available": _is_update_available(pw_current, pw_latest),
            "kind": "runtime",
        },
    ]

    # Tier requirement packages
    packages: List[Dict[str, Any]] = []
    for tier_name, req_path in tier_paths.items():
        if not req_path.is_file():
            warnings.append(f"Requirements file missing for tier '{tier_name}': {req_path}")
            continue
        for entry in _parse_requirements_file(req_path):
            pkg_name = entry["name"]
            current_ver = _resolve_installed_version(pkg_name, pip_cache)
            latest_ver = _get_latest(pkg_name)
            packages.append(
                {
                    "name": pkg_name,
                    "tier": tier_name,
                    "current_version": current_ver,
                    "latest_version": latest_ver,
                    "specifier": entry["specifier"] or None,
                    "update_available": _is_update_available(current_ver, latest_ver),
                    "kind": "package",
                }
            )

    return {
        "runtimes": runtimes,
        "packages": packages,
        "tool_status": tool_status,
        "scanned_at": _utc_now_iso(),
        "warnings": warnings,
    }


def _candidate_module_names(target_name: str) -> List[str]:
    """Derive Python import module names from a distribution package name."""
    bare = _strip_version_specifier(target_name)
    normalized = _normalize_pkg_name(bare)
    candidates: List[str] = []

    def _add(mod: str) -> None:
        cleaned = mod.strip()
        if cleaned and cleaned not in candidates:
            candidates.append(cleaned)

    for alias in PACKAGE_IMPORT_ALIASES.get(normalized, ()):
        _add(alias)

    _add(bare.replace("-", "_"))
    _add(bare.lower().replace("-", "_"))
    _add(bare)
    return candidates


def _matches_module_name(imported_module: str, target_modules: Sequence[str]) -> bool:
    """Return True if an imported module path belongs to any candidate module."""
    if not imported_module:
        return False
    for mod in target_modules:
        if imported_module == mod or imported_module.startswith(f"{mod}."):
            return True
    return False


def _is_test_file(rel_path: Path) -> bool:
    """Determine whether a repository-relative Python file is a test module."""
    parts_lower = {part.lower() for part in rel_path.parts}
    name_lower = rel_path.name.lower()
    return (
        "tests" in parts_lower
        or "test" in parts_lower
        or name_lower.startswith("test_")
        or name_lower.endswith("_test.py")
    )


def _extract_file_imports(
    py_file: Path,
    target_modules: Sequence[str],
) -> Tuple[List[int], List[str]]:
    """Parse a Python file's AST and return matching import lines and statements."""
    try:
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_file))
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        logger.debug("Skipping unparseable Python file %s: %s", py_file, exc)
        return [], []

    matched_lines: List[int] = []
    matched_stmts: List[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _matches_module_name(alias.name, target_modules):
                    matched_lines.append(node.lineno)
                    stmt = f"import {alias.name}" + (f" as {alias.asname}" if alias.asname else "")
                    matched_stmts.append(stmt)
        elif isinstance(node, ast.ImportFrom):
            mod_name = node.module or ""
            if _matches_module_name(mod_name, target_modules):
                matched_lines.append(node.lineno)
                imported = ", ".join(alias.name for alias in node.names)
                matched_stmts.append(f"from {mod_name} import {imported}")

    unique_lines = sorted(set(matched_lines))
    return unique_lines, matched_stmts


def _enrich_from_graphify(
    graph_path: Optional[Path],
    affected_paths: Set[str],
    module_names: Sequence[str],
    target_name: str,
    max_nodes: int = 50,
) -> List[Dict[str, Any]]:
    """Load matching nodes and edge counts from `graphify-out/graph.json` safely."""
    if graph_path is None or not graph_path.is_file():
        return []
    try:
        raw_text = graph_path.read_text(encoding="utf-8")
        graph_data = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("Failed to read graphify graph at %s: %s", graph_path, exc)
        return []

    if not isinstance(graph_data, dict):
        return []

    nodes = graph_data.get("nodes", [])
    links = graph_data.get("links") or graph_data.get("edges") or []
    if not isinstance(nodes, list):
        return []

    lowered_tokens = {token.lower() for token in module_names}
    lowered_tokens.add(_strip_version_specifier(target_name).lower())
    lowered_tokens.add(_normalize_pkg_name(target_name))

    matched_nodes: List[Dict[str, Any]] = []
    matched_ids: Set[str] = set()

    for node in nodes:
        if not isinstance(node, dict):
            continue
        node_id = str(node.get("id") or "")
        source_file = str(node.get("source_file") or "").replace("\\", "/").lstrip("./")
        label = str(node.get("norm_label") or node.get("label") or "").strip()
        label_lower = label.lower()

        is_file_match = bool(source_file and source_file in affected_paths)
        is_symbol_match = label_lower in lowered_tokens

        if is_file_match or is_symbol_match:
            if node_id:
                matched_ids.add(node_id)
            matched_nodes.append(
                {
                    "id": node_id,
                    "label": str(node.get("label") or label),
                    "source_file": source_file or None,
                    "source_location": node.get("source_location"),
                    "community_name": node.get("community_name"),
                    "match_reason": "affected_file" if is_file_match else "symbol_match",
                    "related_edges": 0,
                }
            )
            if len(matched_nodes) >= max_nodes:
                break

    if isinstance(links, list) and matched_ids:
        edge_counts: Dict[str, int] = {}
        for link in links:
            if not isinstance(link, dict):
                continue
            src = str(link.get("source") or "")
            dst = str(link.get("target") or "")
            if src in matched_ids:
                edge_counts[src] = edge_counts.get(src, 0) + 1
            if dst in matched_ids:
                edge_counts[dst] = edge_counts.get(dst, 0) + 1
        for item in matched_nodes:
            item["related_edges"] = edge_counts.get(item["id"], 0)

    return matched_nodes


def build_impact_map(
    repo_root: Path,
    target_name: str,
    graph_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Build an AST-based import impact map (plus optional Graphify enrichment).

    Walks all `.py` files under `repo_root` (skipping virtual environments,
    `.git`, `node_modules`, and `__pycache__`) to identify affected source and
    test files importing `target_name` or its known Python import aliases.
    """
    resolved_root = Path(repo_root).resolve()
    module_names = _candidate_module_names(target_name)
    affected_files: List[Dict[str, Any]] = []
    affected_tests: List[Dict[str, Any]] = []
    affected_paths: Set[str] = set()

    if resolved_root.is_dir():
        py_files: List[Path] = []
        for dirpath, dirnames, filenames in os.walk(resolved_root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_SCAN_DIRS)
            for fname in sorted(filenames):
                if fname.endswith(".py"):
                    py_files.append(Path(dirpath) / fname)

        for py_file in py_files:
            rel_path = py_file.relative_to(resolved_root)
            lines, stmts = _extract_file_imports(py_file, module_names)
            if not lines:
                continue
            posix_rel = rel_path.as_posix()
            affected_paths.add(posix_rel)
            entry = {
                "path": posix_rel,
                "lines": lines,
                "imports": stmts,
            }
            if _is_test_file(rel_path):
                affected_tests.append(entry)
            else:
                affected_files.append(entry)

    resolved_graph = (
        Path(graph_path)
        if graph_path is not None
        else resolved_root / "graphify-out" / "graph.json"
    )
    graph_nodes = _enrich_from_graphify(
        graph_path=resolved_graph,
        affected_paths=affected_paths,
        module_names=module_names,
        target_name=target_name,
    )

    return {
        "target": _strip_version_specifier(target_name),
        "module_names": module_names,
        "affected_files": affected_files,
        "affected_tests": affected_tests,
        "graph_nodes": graph_nodes,
        "total_impacts": len(affected_files) + len(affected_tests),
    }


def _run_cmd(
    cmd: List[str],
    cwd: Optional[Path] = None,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    """Execute a subprocess safely with captured UTF-8 text output."""
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd is not None else None,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


def _update_requirement_text(
    original_text: str,
    target: str,
    target_version: str,
) -> Tuple[str, bool]:
    """Update or append a pinned `<target>==<target_version>` line in requirements text."""
    normalized_target = _normalize_pkg_name(target)
    lines = original_text.splitlines()
    updated_lines: List[str] = []
    replaced = False

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("-"):
            updated_lines.append(line)
            continue

        code_part, *comment_parts = line.split("#", 1)
        marker_part = ""
        if ";" in code_part:
            code_part, marker_part = code_part.split(";", 1)
            marker_part = f";{marker_part}"

        match = _REQUIREMENT_LINE_RE.match(code_part.strip())
        if match and _normalize_pkg_name(match.group(1)) == normalized_target:
            extras = f"[{match.group(2)}]" if match.group(2) else ""
            new_line = f"{match.group(1)}{extras}=={target_version}{marker_part}"
            if comment_parts:
                new_line = f"{new_line}  # {comment_parts[0].strip()}"
            updated_lines.append(new_line)
            replaced = True
        else:
            updated_lines.append(line)

    if not replaced:
        updated_lines.append(f"{target}=={target_version}")

    suffix = "\n" if original_text.endswith("\n") or not original_text else "\n"
    return "\n".join(updated_lines) + suffix, True


def _write_sandbox_requirement(
    sandbox_root: Path,
    tier: str,
    target: str,
    target_version: str,
) -> Optional[Path]:
    """Update the target requirement inside the ephemeral sandbox copy."""
    rel_path = security_scanner.TIER_REQUIREMENTS_RELATIVE.get(tier)
    if not rel_path:
        return None
    req_path = sandbox_root / rel_path
    req_path.parent.mkdir(parents=True, exist_ok=True)
    existing = req_path.read_text(encoding="utf-8") if req_path.is_file() else ""
    new_text, _ = _update_requirement_text(existing, target, target_version)
    req_path.write_text(new_text, encoding="utf-8")
    return req_path


def _venv_python_path(venv_dir: Path) -> Path:
    """Return the platform-specific Python executable path inside a venv."""
    win_py = venv_dir / "Scripts" / "python.exe"
    if win_py.exists():
        return win_py
    posix_py = venv_dir / "bin" / "python"
    if posix_py.exists():
        return posix_py
    return win_py if sys.platform.startswith("win") else posix_py


def _ensure_sandbox_test_runner(
    *,
    sandbox_root: Path,
    sandbox_python: str,
    tier: str,
    uv_bin: Optional[str],
    warnings: List[str],
) -> Dict[str, Any]:
    """Ensure `pytest` (and `httpx` for API tests) is available inside the sandbox venv."""
    test_packages = ["pytest", "httpx"] if tier == "api_server" else ["pytest"]
    if uv_bin:
        res = _run_cmd(
            [uv_bin, "pip", "install", "--python", sandbox_python, *test_packages],
            cwd=sandbox_root,
            timeout=120,
        )
        if res.returncode != 0:
            msg = (res.stderr or res.stdout or "uv pip install pytest failed").strip()
            warnings.append(f"Failed to install test runner packages in sandbox venv: {msg}")
        return {"tool": "uv", "packages": test_packages, "returncode": res.returncode}

    if sandbox_python != sys.executable:
        res = _run_cmd(
            [sandbox_python, "-m", "pip", "install", *test_packages],
            cwd=sandbox_root,
            timeout=120,
        )
        if res.returncode != 0:
            msg = (res.stderr or res.stdout or "pip install pytest failed").strip()
            warnings.append(f"Failed to install test runner packages in sandbox venv: {msg}")
        return {"tool": "pip", "packages": test_packages, "returncode": res.returncode}

    return {"skipped": True, "reason": "using current Python test runner"}


def _resolve_pytest_python(
    sandbox_python: str,
    sandbox_root: Path,
    warnings: Optional[List[str]] = None,
) -> str:
    """Return `sandbox_python` when `pytest` is importable, otherwise `sys.executable`."""
    if sandbox_python == sys.executable:
        return sandbox_python
    probe = _run_cmd(
        [sandbox_python, "-c", "import pytest"],
        cwd=sandbox_root,
        timeout=20,
    )
    if probe.returncode == 0:
        return sandbox_python
    if warnings is not None:
        warnings.append(
            "pytest unavailable in sandbox venv; running test gate with host test runner."
        )
    return sys.executable


def _gate1_static_import(
    *,
    sandbox_root: Path,
    sandbox_python: str,
    sandbox_req_path: Optional[Path],
    tier: str = "dashboard",
    target: str,
    target_version: str,
    module_names: Sequence[str],
    uv_bin: Optional[str],
    node_bin: Optional[str],
    dry_run: bool,
    warnings: List[str],
) -> Dict[str, Any]:
    """Execute Gate 1: `uv` install (plus `pytest`), `compileall`, `node --check`, and import smoke."""
    if dry_run:
        return {
            "name": "gate1_static_import",
            "status": "passed",
            "passed": True,
            "details": {"simulated": True, "target": f"{target}=={target_version}"},
            "errors": [],
            "traceback": None,
        }

    errors: List[str] = []
    tracebacks: List[str] = []
    details: Dict[str, Any] = {}

    # 1a. uv resolution / install + sandbox pytest runner
    if uv_bin and sandbox_req_path and sandbox_req_path.is_file():
        res = _run_cmd(
            [uv_bin, "pip", "install", "--python", sandbox_python, "-r", str(sandbox_req_path)],
            cwd=sandbox_root,
            timeout=180,
        )
        details["uv_install"] = {"returncode": res.returncode}
        if res.returncode != 0:
            msg = (res.stderr or res.stdout or "uv pip install failed").strip()
            errors.append(f"uv pip install failed (rc={res.returncode})")
            tracebacks.append(msg)
        else:
            details["pytest_install"] = _ensure_sandbox_test_runner(
                sandbox_root=sandbox_root,
                sandbox_python=sandbox_python,
                tier=tier,
                uv_bin=uv_bin,
                warnings=warnings,
            )
    elif uv_bin:
        res = _run_cmd(
            [uv_bin, "pip", "install", "--python", sandbox_python, f"{target}=={target_version}"],
            cwd=sandbox_root,
            timeout=180,
        )
        details["uv_install"] = {"returncode": res.returncode}
        if res.returncode != 0:
            msg = (res.stderr or res.stdout or "uv pip install failed").strip()
            errors.append(f"uv pip install failed (rc={res.returncode})")
            tracebacks.append(msg)
        else:
            details["pytest_install"] = _ensure_sandbox_test_runner(
                sandbox_root=sandbox_root,
                sandbox_python=sandbox_python,
                tier=tier,
                uv_bin=uv_bin,
                warnings=warnings,
            )
    else:
        warnings.append("uv executable not found; sandbox package installation skipped.")
        details["uv_install"] = {"skipped": True}

    # 1b. Python compileall syntax verification
    compile_targets = [
        str(p)
        for p in (
            sandbox_root / "webai_local_server",
            sandbox_root / "webai_playwright_python",
        )
        if p.exists()
    ]
    if not compile_targets:
        compile_targets = [str(sandbox_root)]
    compile_res = _run_cmd(
        [sandbox_python, "-m", "compileall", "-q", *compile_targets],
        cwd=sandbox_root,
        timeout=60,
    )
    details["compileall"] = {"returncode": compile_res.returncode}
    if compile_res.returncode != 0:
        msg = (compile_res.stderr or compile_res.stdout or "compileall failed").strip()
        errors.append(f"python -m compileall failed (rc={compile_res.returncode})")
        tracebacks.append(msg)

    # 1c. Node syntax check on dashboard app.js
    app_js = sandbox_root / "webai_local_server" / "webai_dashboard" / "static" / "app.js"
    if app_js.is_file():
        if node_bin:
            node_res = _run_cmd([node_bin, "--check", str(app_js)], cwd=sandbox_root, timeout=30)
            details["node_check"] = {"returncode": node_res.returncode, "file": str(app_js)}
            if node_res.returncode != 0:
                msg = (node_res.stderr or node_res.stdout or "node --check failed").strip()
                errors.append(f"node --check app.js failed (rc={node_res.returncode})")
                tracebacks.append(msg)
        else:
            warnings.append("node executable not found; app.js syntax check skipped.")
            details["node_check"] = {"skipped": True}
    else:
        details["node_check"] = {"skipped": True, "reason": "app.js not present"}

    # 1d. Import smoke check
    if module_names:
        primary_mod = module_names[0].split(".")[0]
        smoke_res = _run_cmd(
            [sandbox_python, "-c", f"import {primary_mod}"],
            cwd=sandbox_root,
            timeout=30,
        )
        details["import_smoke"] = {"module": primary_mod, "returncode": smoke_res.returncode}
        if smoke_res.returncode != 0:
            msg = (smoke_res.stderr or smoke_res.stdout or f"import {primary_mod} failed").strip()
            errors.append(f"Import smoke check failed for '{primary_mod}'")
            tracebacks.append(msg)

    passed = len(errors) == 0
    return {
        "name": "gate1_static_import",
        "status": "passed" if passed else "failed",
        "passed": passed,
        "details": details,
        "errors": errors,
        "traceback": "\n---\n".join(tracebacks) if tracebacks else None,
    }


def _baseline_cve_keys(baseline: Optional[Dict[str, Any]]) -> Tuple[Set[str], bool]:
    """Extract known baseline CVE issue IDs and whether a security baseline existed."""
    if not isinstance(baseline, dict):
        return set(), False

    raw_findings: Any = None
    for key in ("gate2_security", "security"):
        section = baseline.get(key)
        if isinstance(section, dict) and isinstance(section.get("findings"), list):
            raw_findings = section["findings"]
            break
    if raw_findings is None and isinstance(baseline.get("findings"), list):
        raw_findings = baseline["findings"]
    if raw_findings is None and isinstance(baseline.get("cves"), list):
        raw_findings = baseline["cves"]

    if raw_findings is None:
        return set(), False

    ids: Set[str] = set()
    for item in raw_findings:
        if isinstance(item, str) and item.strip():
            ids.add(item.strip())
        elif isinstance(item, dict) and item.get("issue_id"):
            ids.add(str(item["issue_id"]).strip())
    return ids, True


def _is_cve_or_dep_finding(finding: Dict[str, Any]) -> bool:
    """Return True when a normalized finding represents a dependency or CVE alert."""
    issue_id = str(finding.get("issue_id") or "").strip().upper()
    return (
        finding.get("source") in {"pip-audit", "trivy"}
        or finding.get("action_type") == "upgrade_package"
        or issue_id.startswith(("CVE-", "GHSA-", "PYSEC-"))
    )


def _gate2_security_scan(
    *,
    sandbox_root: Path,
    tier: str,
    baseline: Optional[Dict[str, Any]],
    warnings: List[str],
    repo_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Execute Gate 2: Diff sandbox CVEs against baseline and block only on new CVEs.

    When `baseline` omits explicit security findings, runs a pre-upgrade scan on
    `repo_root` so pre-existing tier CVEs are excluded (`sandbox_cves - baseline_cves`).
    """
    scan_result = security_scanner.run_security_scan(
        repo_root=sandbox_root,
        tiers=[tier],
        target_dir=sandbox_root,
    )
    for w in scan_result.get("warnings", []):
        if w not in warnings:
            warnings.append(str(w))

    findings = scan_result.get("findings", [])
    baseline_ids, has_security_baseline = _baseline_cve_keys(baseline)
    if not has_security_baseline and repo_root is not None:
        baseline_scan = security_scanner.run_security_scan(
            repo_root=repo_root,
            tiers=[tier],
            target_dir=repo_root,
        )
        baseline_ids = {
            str(item.get("issue_id") or "").strip()
            for item in baseline_scan.get("findings", [])
            if isinstance(item, dict)
            and not item.get("suppressed")
            and _is_cve_or_dep_finding(item)
            and str(item.get("issue_id") or "").strip()
        }
        has_security_baseline = True

    new_cves: List[Dict[str, Any]] = []
    existing_cves: List[Dict[str, Any]] = []
    sandbox_cve_ids: Set[str] = set()
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        if finding.get("suppressed"):
            continue
        if not _is_cve_or_dep_finding(finding):
            continue
        issue_id = str(finding.get("issue_id") or "").strip()
        if issue_id:
            sandbox_cve_ids.add(issue_id)
        if has_security_baseline and issue_id in baseline_ids:
            existing_cves.append(finding)
            continue
        new_cves.append(finding)

    fix_suggestions = [
        {
            "issue_id": item.get("issue_id"),
            "target": item.get("target"),
            "severity": item.get("severity"),
            "fix_available": item.get("fix_available"),
            "summary": item.get("summary"),
        }
        for item in new_cves
        if item.get("fix_available") is not None or item.get("issue_id")
    ]

    passed = len(new_cves) == 0
    errors: List[str] = []
    if not passed:
        errors.append(f"{len(new_cves)} new CVE/vulnerability finding(s) detected in upgraded sandbox")

    return {
        "name": "gate2_security_scan",
        "status": "passed" if passed else "failed",
        "passed": passed,
        "details": {
            "total_findings": len(findings),
            "baseline_cve_count": len(baseline_ids),
            "sandbox_cve_count": len(sandbox_cve_ids),
            "existing_cve_count": len(existing_cves),
            "new_cve_count": len(new_cves),
            "new_cves": new_cves,
            "fix_suggestions": fix_suggestions,
            "summary": scan_result.get("summary", {}),
            "has_blocking_cves": scan_result.get("has_blocking_cves", False),
        },
        "errors": errors,
        "traceback": (
            json.dumps(new_cves, indent=2) if new_cves else None
        ),
    }


def _resolve_gate3_test_target(sandbox_root: Path, tier: str) -> Optional[Path]:
    """Select the tier-appropriate pytest target directory or file inside `sandbox_root`."""
    if tier == "api_server":
        api_test = sandbox_root / "webai_api_server" / "test_phase1_config_and_postgres.py"
        if api_test.is_file():
            return api_test
    if tier == "playwright_client":
        client_tests = sandbox_root / "webai_playwright_python" / "tests"
        if client_tests.is_dir():
            return client_tests
    dashboard_tests = sandbox_root / "webai_local_server" / "tests"
    return dashboard_tests if dashboard_tests.is_dir() else None


def _gate3_pytest_diff(
    *,
    sandbox_root: Path,
    sandbox_python: str,
    tier: str = "dashboard",
    baseline: Optional[Dict[str, Any]],
    dry_run: bool,
    warnings: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Execute Gate 3: Compare baseline vs. upgraded pytest failure results."""
    baseline_section = (
        baseline.get("gate3_pytest", {})
        if isinstance(baseline, dict) and isinstance(baseline.get("gate3_pytest"), dict)
        else {}
    )
    baseline_failed_tests = {
        str(item) for item in baseline_section.get("failed_tests", [])
    }
    baseline_failed_count = int(baseline_section.get("failed", 0) or 0)

    if dry_run:
        return {
            "name": "gate3_pytest_diff",
            "status": "passed",
            "passed": True,
            "details": {
                "simulated": True,
                "returncode": 0,
                "failed_tests": [],
                "new_failures": [],
            },
            "errors": [],
            "traceback": None,
        }

    runner_python = _resolve_pytest_python(sandbox_python, sandbox_root, warnings=warnings)
    test_target = _resolve_gate3_test_target(sandbox_root, tier)
    cmd = [runner_python, "-m", "pytest"]
    if test_target is not None:
        cmd.append(str(test_target))
    cmd.extend(["-q", "--tb=short"])

    res = _run_cmd(cmd, cwd=sandbox_root, timeout=300)
    combined = "\n".join(part for part in (res.stdout, res.stderr) if part).strip()
    failed_tests = _PYTEST_FAILED_LINE_RE.findall(res.stdout or "")

    count_match = _PYTEST_COUNTS_RE.search(combined)
    failed_count = int(count_match.group(1)) if count_match else len(failed_tests)

    new_failures = [t for t in failed_tests if t not in baseline_failed_tests]
    if res.returncode != 0 and not new_failures and failed_count >= baseline_failed_count:
        if failed_count > baseline_failed_count or not failed_tests:
            new_failures = ["pytest_nonzero_exit"]

    passed = len(new_failures) == 0 and (res.returncode == 0 or failed_count <= baseline_failed_count)
    errors: List[str] = []
    if not passed:
        errors.append(f"Gate 3 pytest detected {len(new_failures)} new failure(s)")

    return {
        "name": "gate3_pytest_diff",
        "status": "passed" if passed else "failed",
        "passed": passed,
        "details": {
            "returncode": res.returncode,
            "failed_tests": failed_tests,
            "new_failures": new_failures,
            "baseline_failed_count": baseline_failed_count,
            "current_failed_count": failed_count,
        },
        "errors": errors,
        "traceback": combined[-4000:] if not passed and combined else None,
    }


def _gate4_golden_e2e(
    *,
    sandbox_root: Path,
    sandbox_python: str,
    baseline: Optional[Dict[str, Any]],
    dry_run: bool,
    warnings: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Execute Gate 4: Run golden E2E suite and verify zero ARIA snapshot hash drift."""
    baseline_hash = (
        baseline.get("aria_snapshot_hash")
        if isinstance(baseline, dict) and isinstance(baseline.get("aria_snapshot_hash"), str)
        else None
    )

    if dry_run:
        return {
            "name": "gate4_golden_e2e",
            "status": "passed",
            "passed": True,
            "details": {
                "simulated": True,
                "baseline_hash": baseline_hash,
                "current_hash": baseline_hash,
                "drift_detected": False,
            },
            "errors": [],
            "traceback": None,
        }

    golden_test = (
        sandbox_root
        / "webai_playwright_python"
        / "tests"
        / "test_golden_baseline.py"
    )
    if not golden_test.is_file():
        return {
            "name": "gate4_golden_e2e",
            "status": "failed",
            "passed": False,
            "details": {"error": f"Golden test file missing: {golden_test}"},
            "errors": [f"Golden E2E test file missing: {golden_test}"],
            "traceback": None,
        }

    runner_python = _resolve_pytest_python(sandbox_python, sandbox_root, warnings=warnings)
    res = _run_cmd(
        [runner_python, "-m", "pytest", str(golden_test), "-q", "--tb=short"],
        cwd=sandbox_root,
        timeout=300,
    )
    combined = "\n".join(part for part in (res.stdout, res.stderr) if part).strip()

    hash_match = _ARIA_HASH_RE.search(res.stdout or "")
    current_hash = hash_match.group(0) if hash_match else baseline_hash
    drift_detected = bool(
        baseline_hash is not None
        and current_hash is not None
        and current_hash != baseline_hash
    )

    passed = res.returncode == 0 and not drift_detected
    errors: List[str] = []
    if res.returncode != 0:
        errors.append(f"Golden E2E test suite failed (rc={res.returncode})")
    if drift_detected:
        errors.append(
            f"ARIA snapshot hash drift detected: expected {baseline_hash}, got {current_hash}"
        )

    return {
        "name": "gate4_golden_e2e",
        "status": "passed" if passed else "failed",
        "passed": passed,
        "details": {
            "returncode": res.returncode,
            "baseline_hash": baseline_hash,
            "current_hash": current_hash,
            "drift_detected": drift_detected,
        },
        "errors": errors,
        "traceback": combined[-4000:] if not passed and combined else None,
    }


def _collect_bounded_ast_snippets(
    repo_root: Path,
    impact_map: Dict[str, Any],
    max_files: int = 5,
    context_lines: int = 3,
    max_chars_per_snippet: int = 1500,
) -> List[Dict[str, Any]]:
    """Extract bounded source code snippets around affected AST import lines."""
    snippets: List[Dict[str, Any]] = []
    candidates = list(impact_map.get("affected_files", [])) + list(
        impact_map.get("affected_tests", [])
    )

    for entry in candidates[:max_files]:
        rel_path = entry.get("path")
        if not isinstance(rel_path, str):
            continue
        full_path = repo_root / rel_path
        if not full_path.is_file():
            continue
        try:
            file_lines = full_path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue

        target_lines = entry.get("lines") or [1]
        first_line = max(1, int(target_lines[0]))
        start_idx = max(0, first_line - 1 - context_lines)
        end_idx = min(len(file_lines), first_line + context_lines)
        excerpt = "\n".join(
            f"{idx + 1}: {file_lines[idx]}" for idx in range(start_idx, end_idx)
        )
        if len(excerpt) > max_chars_per_snippet:
            excerpt = excerpt[:max_chars_per_snippet] + "\n... [truncated]"
        snippets.append(
            {
                "path": rel_path,
                "lines": target_lines,
                "snippet": excerpt,
            }
        )
    return snippets


def _gate5_ai_triage(
    *,
    repo_root: Path,
    target: str,
    current_version: Optional[str],
    target_version: str,
    tier: str,
    gates_1_to_4: Dict[str, Dict[str, Any]],
    impact_map: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Execute Gate 5: Skip when Gates 1-4 are green; otherwise package AI triage context.
    """
    failing_gates = [
        name for name, gate in gates_1_to_4.items() if not gate.get("passed", False)
    ]
    if not failing_gates:
        return {
            "name": "gate5_ai_triage",
            "status": "skipped",
            "passed": True,
            "needed": False,
            "prompt_payload": None,
        }

    tracebacks: Dict[str, str] = {}
    diffs: Dict[str, Any] = {}
    for name in failing_gates:
        gate = gates_1_to_4[name]
        tb = gate.get("traceback")
        if tb:
            tracebacks[name] = str(tb)[:4000]
        elif gate.get("errors"):
            tracebacks[name] = "\n".join(str(err) for err in gate["errors"])

        details = gate.get("details") or {}
        if name == "gate2_security_scan":
            diffs[name] = {
                "new_cves": details.get("new_cves", []),
                "fix_suggestions": details.get("fix_suggestions", []),
            }
        elif name == "gate3_pytest_diff":
            diffs[name] = {
                "new_failures": details.get("new_failures", []),
                "failed_tests": details.get("failed_tests", []),
            }
        elif name == "gate4_golden_e2e":
            diffs[name] = {
                "baseline_hash": details.get("baseline_hash"),
                "current_hash": details.get("current_hash"),
                "drift_detected": details.get("drift_detected", False),
            }
        else:
            diffs[name] = details

    snippets = _collect_bounded_ast_snippets(repo_root, impact_map)
    prompt_payload: Dict[str, Any] = {
        "target": target,
        "current_version": current_version,
        "target_version": target_version,
        "tier": tier,
        "failing_gates": failing_gates,
        "tracebacks": tracebacks,
        "diffs": diffs,
        "affected_snippets": snippets,
        "suggested_prompt": (
            f"Analyze upgrade of {target} ({current_version or 'unknown'} -> {target_version}) "
            f"in tier '{tier}'. Failing gates: {', '.join(failing_gates)}. "
            "Review tracebacks, diffs, and affected AST snippets to propose a minimal remediation."
        ),
    }

    return {
        "name": "gate5_ai_triage",
        "status": "ready",
        "passed": False,
        "needed": True,
        "prompt_payload": prompt_payload,
    }


def _store_upgrade_run(record: Dict[str, Any]) -> None:
    """Persist an upgrade run record in the thread-safe in-memory registry."""
    with _RUN_LOCK:
        _UPGRADE_RUNS[record["run_id"]] = dict(record)


def get_upgrade_run(run_id: str) -> Dict[str, Any]:
    """Retrieve a stored upgrade run record by ID or raise `UpgradeNotFoundError`."""
    with _RUN_LOCK:
        record = _UPGRADE_RUNS.get(run_id)
        if record is None:
            raise UpgradeNotFoundError(f"Upgrade run '{run_id}' not found")
        return dict(record)


def list_upgrade_runs() -> List[Dict[str, Any]]:
    """Return all stored upgrade run records ordered newest-first."""
    with _RUN_LOCK:
        runs = [dict(item) for item in _UPGRADE_RUNS.values()]
    runs.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    return runs


def _copy_workspace_fallback(src_root: Path, dst_root: Path) -> None:
    """Populate a lightweight sandbox workspace when git worktree is unavailable."""
    for rel_dir in ("webai_api_server", "webai_local_server", "webai_playwright_python", "worker"):
        src_dir = src_root / rel_dir
        if src_dir.is_dir():
            shutil.copytree(
                src_dir,
                dst_root / rel_dir,
                ignore=shutil.ignore_patterns(".venv", "venv", "__pycache__", ".pytest_cache", "node_modules"),
                dirs_exist_ok=True,
            )


def run_upgrade_sandbox(
    target: str,
    target_version: str,
    tier: str = "dashboard",
    repo_root: Optional[Path] = None,
    baseline: Optional[Dict[str, Any]] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Provision an ephemeral `git worktree` + `uv` venv and run the 5-Gate Sandbox.

    Always cleans up the worktree and temporary sandbox directory in a
    `finally:` block even if a gate raises an unexpected exception.
    """
    if tier not in security_scanner.TIER_REQUIREMENTS_RELATIVE:
        raise UpgradeCheckerError(f"Unknown dependency tier: '{tier}'")

    resolved_root = Path(repo_root).resolve() if repo_root is not None else _default_repo_root()
    bare_target = _strip_version_specifier(target)
    current_version = _resolve_installed_version(bare_target)
    impact_map = build_impact_map(resolved_root, bare_target)

    run_id = uuid.uuid4().hex[:12]
    warnings: List[str] = []
    git_bin = shutil.which("git")
    uv_bin = shutil.which("uv")
    node_bin = shutil.which("node")

    temp_base = Path(tempfile.mkdtemp(prefix=f"webai_upgrade_{run_id}_"))
    worktree_dir = temp_base / "worktree"
    venv_dir = temp_base / "venv"
    worktree_created = False

    try:
        is_git_repo = (resolved_root / ".git").exists()
        if not dry_run and git_bin and is_git_repo:
            wt_res = _run_cmd(
                [git_bin, "worktree", "add", "--detach", str(worktree_dir), "HEAD"],
                cwd=resolved_root,
                timeout=60,
            )
            if wt_res.returncode == 0:
                worktree_created = True
                sandbox_root = worktree_dir
            else:
                warnings.append(
                    f"git worktree add failed (rc={wt_res.returncode}); falling back to temp workspace copy."
                )
                worktree_dir.mkdir(parents=True, exist_ok=True)
                _copy_workspace_fallback(resolved_root, worktree_dir)
                sandbox_root = worktree_dir
        else:
            worktree_dir.mkdir(parents=True, exist_ok=True)
            _copy_workspace_fallback(resolved_root, worktree_dir)
            sandbox_root = worktree_dir

        sandbox_req_path = _write_sandbox_requirement(
            sandbox_root, tier, bare_target, target_version
        )

        sandbox_python = sys.executable
        if not dry_run and uv_bin:
            venv_res = _run_cmd(
                [uv_bin, "venv", str(venv_dir)],
                cwd=sandbox_root,
                timeout=60,
            )
            if venv_res.returncode == 0:
                candidate_py = _venv_python_path(venv_dir)
                if candidate_py.exists():
                    sandbox_python = str(candidate_py)
            else:
                warnings.append(
                    f"uv venv creation failed (rc={venv_res.returncode}); using current Python."
                )

        gate1 = _gate1_static_import(
            sandbox_root=sandbox_root,
            sandbox_python=sandbox_python,
            sandbox_req_path=sandbox_req_path,
            tier=tier,
            target=bare_target,
            target_version=target_version,
            module_names=impact_map["module_names"],
            uv_bin=uv_bin,
            node_bin=node_bin,
            dry_run=dry_run,
            warnings=warnings,
        )
        gate2 = _gate2_security_scan(
            sandbox_root=sandbox_root,
            tier=tier,
            baseline=baseline,
            warnings=warnings,
            repo_root=resolved_root,
        )
        gate3 = _gate3_pytest_diff(
            sandbox_root=sandbox_root,
            sandbox_python=sandbox_python,
            tier=tier,
            baseline=baseline,
            dry_run=dry_run,
            warnings=warnings,
        )
        gate4 = _gate4_golden_e2e(
            sandbox_root=sandbox_root,
            sandbox_python=sandbox_python,
            baseline=baseline,
            dry_run=dry_run,
            warnings=warnings,
        )

        gates_1_to_4: Dict[str, Dict[str, Any]] = {
            "gate1_static_import": gate1,
            "gate2_security_scan": gate2,
            "gate3_pytest_diff": gate3,
            "gate4_golden_e2e": gate4,
        }
        gate5 = _gate5_ai_triage(
            repo_root=resolved_root,
            target=bare_target,
            current_version=current_version,
            target_version=target_version,
            tier=tier,
            gates_1_to_4=gates_1_to_4,
            impact_map=impact_map,
        )
    finally:
        if worktree_created and git_bin:
            try:
                _run_cmd(
                    [git_bin, "worktree", "remove", "--force", str(worktree_dir)],
                    cwd=resolved_root,
                    timeout=30,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                logger.warning("Failed to remove git worktree %s: %s", worktree_dir, exc)
        shutil.rmtree(temp_base, ignore_errors=True)

    gates: Dict[str, Dict[str, Any]] = {
        **gates_1_to_4,
        "gate5_ai_triage": gate5,
    }
    all_gates_green = all(
        gates_1_to_4[name]["passed"] is True for name in gates_1_to_4
    ) and gate5["status"] == "skipped"

    record: Dict[str, Any] = {
        "run_id": run_id,
        "target": bare_target,
        "current_version": current_version,
        "target_version": target_version,
        "tier": tier,
        "repo_root": str(resolved_root),
        "status": "passed" if all_gates_green else "blocked",
        "impact_map": impact_map,
        "gates": gates,
        "all_gates_green": all_gates_green,
        "can_approve": all_gates_green,
        "triage_payload": gate5.get("prompt_payload"),
        "warnings": warnings,
        "created_at": _utc_now_iso(),
    }
    _store_upgrade_run(record)
    return dict(record)


def approve_upgrade(
    run_id: str,
    repo_root: Optional[Path] = None,
    branch_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Approve a 5/5 green upgrade run, create/checkout a branch, and update requirements.

    Enforces `all_gates_green is True`, raising `UpgradeGateBlockedError` (for
    HTTP 409 Conflict) otherwise. Never runs `git commit`.
    """
    with _RUN_LOCK:
        record = _UPGRADE_RUNS.get(run_id)
        if record is None:
            raise UpgradeNotFoundError(f"Upgrade run '{run_id}' not found")

        if record.get("status") == "rejected":
            raise UpgradeGateBlockedError(
                f"Upgrade run '{run_id}' was rejected and cannot be approved"
            )
        if not record.get("all_gates_green"):
            failing = [
                name
                for name, gate in (record.get("gates") or {}).items()
                if not gate.get("passed", False)
            ]
            raise UpgradeGateBlockedError(
                f"Upgrade run '{run_id}' blocked; failing gates: {', '.join(failing)}"
            )

        resolved_root = (
            Path(repo_root).resolve()
            if repo_root is not None
            else Path(str(record.get("repo_root") or _default_repo_root())).resolve()
        )
        target = str(record["target"])
        target_version = str(record["target_version"])
        tier = str(record["tier"])

        safe_target = re.sub(r"[^A-Za-z0-9._-]+", "-", target).strip("-")
        safe_version = re.sub(r"[^A-Za-z0-9._-]+", "-", target_version).strip("-")
        resolved_branch = branch_name or f"upgrade/{safe_target}-{safe_version}"

        git_bin = shutil.which("git")
        if git_bin and (resolved_root / ".git").exists():
            branch_res = _run_cmd(
                [git_bin, "checkout", "-B", resolved_branch],
                cwd=resolved_root,
                timeout=30,
            )
            if branch_res.returncode != 0:
                msg = (branch_res.stderr or branch_res.stdout or "git checkout -B failed").strip()
                raise UpgradeCheckerError(f"Failed to create branch '{resolved_branch}': {msg}")

        rel_req = security_scanner.TIER_REQUIREMENTS_RELATIVE.get(tier)
        if not rel_req:
            raise UpgradeCheckerError(f"Unknown dependency tier: '{tier}'")

        req_path = resolved_root / rel_req
        req_path.parent.mkdir(parents=True, exist_ok=True)
        original_text = req_path.read_text(encoding="utf-8") if req_path.is_file() else ""
        updated_text, _ = _update_requirement_text(original_text, target, target_version)
        req_path.write_text(updated_text, encoding="utf-8")

        updated_files = [rel_req]
        record["status"] = "approved"
        record["approved_at"] = _utc_now_iso()
        record["branch_name"] = resolved_branch
        record["updated_files"] = updated_files

    return {
        "run_id": run_id,
        "approved": True,
        "branch_name": resolved_branch,
        "updated_files": updated_files,
        "message": (
            f"Prepared upgrade {target}=={target_version} on branch '{resolved_branch}' "
            "(changes unstaged/uncommitted for manual review)."
        ),
    }


def reject_upgrade(
    run_id: str,
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Mark a stored upgrade run as rejected and prevent subsequent approval."""
    with _RUN_LOCK:
        record = _UPGRADE_RUNS.get(run_id)
        if record is None:
            raise UpgradeNotFoundError(f"Upgrade run '{run_id}' not found")

        rejected_at = _utc_now_iso()
        record["status"] = "rejected"
        record["can_approve"] = False
        record["rejection_reason"] = reason
        record["rejected_at"] = rejected_at

    return {
        "run_id": run_id,
        "rejected": True,
        "status": "rejected",
        "reason": reason,
        "rejected_at": rejected_at,
    }
