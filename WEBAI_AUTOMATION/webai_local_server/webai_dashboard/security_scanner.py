"""
Unified Vulnerability Scanner Plugin for the WebAI Control Plane.

Discovers and orchestrates local security tooling (`pip-audit`, `bandit`,
`trivy`, and `gitleaks`) using only the Python standard library, normalizes all
findings into a unified 8-key schema, inspects local Trivy vulnerability DB
freshness, and degrades gracefully when tools or metadata are unavailable.
"""

from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
from typing import Any, Dict, List, Optional, Tuple
import uuid

logger = logging.getLogger(__name__)

SUPPORTED_TOOLS: Tuple[str, ...] = ("pip-audit", "bandit", "trivy", "gitleaks")

TIER_REQUIREMENTS_RELATIVE: Dict[str, str] = {
    "api_server": "webai_api_server/requirements.txt",
    "dashboard": "webai_local_server/webai_dashboard/requirements.txt",
    "playwright_client": "webai_playwright_python/requirements.txt",
    "worker": "worker/requirements.txt",
}

SEVERITY_LEVELS: Tuple[str, ...] = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")
SEVERITY_ORDER: Dict[str, int] = {
    level: idx for idx, level in enumerate(SEVERITY_LEVELS)
}
SEVERITY_ALIASES: Dict[str, str] = {
    "CRITICAL": "CRITICAL",
    "HIGH": "HIGH",
    "MEDIUM": "MEDIUM",
    "MODERATE": "MEDIUM",
    "LOW": "LOW",
    "UNKNOWN": "UNKNOWN",
    "UNDEFINED": "UNKNOWN",
    "NONE": "UNKNOWN",
    "INFO": "LOW",
}

ACTION_TYPES: Tuple[str, ...] = ("upgrade_package", "patch_code", "rotate_secret")
DEFAULT_TIMEOUT_SEC: int = 120
TRIVY_DB_FRESHNESS_HOURS: int = 24
BANDIT_PRUNE_DIRS: Tuple[str, ...] = (
    ".venv",
    "venv",
    ".git",
    "node_modules",
    "__pycache__",
)
DEFAULT_SUPPRESSIONS_PATH: Path = Path(__file__).resolve().parent / "security_suppressions.json"

BANDIT_DISMISSAL_REASONS: Dict[str, str] = {
    "false_positive": "False positive",
    "used_in_tests": "Used in tests",
    "wont_fix": "Won't fix",
    "mitigated": "Mitigated",
}

CVE_DISMISSAL_REASONS: Dict[str, str] = {
    "fix_started": "A fix has already been started",
    "inaccurate": "This alert is inaccurate or incorrect",
    "not_used": "Vulnerable code is not actually used",
    "no_bandwidth": "No bandwidth to fix this",
    "tolerable_risk": "Risk is tolerable to this project",
}

DISMISSAL_REASONS_BY_SOURCE: Dict[str, Dict[str, str]] = {
    "bandit": BANDIT_DISMISSAL_REASONS,
    "pip-audit": CVE_DISMISSAL_REASONS,
    "trivy": CVE_DISMISSAL_REASONS,
    "gitleaks": BANDIT_DISMISSAL_REASONS,
}

COMMENT_REQUIRED_REASONS: Tuple[str, ...] = ("mitigated", "tolerable_risk")
_SUPPRESSION_LOCK = threading.RLock()


class SuppressionValidationError(ValueError):
    """Raised when a security suppression payload fails reason/comment validation."""


class SuppressionNotFoundError(KeyError):
    """Raised when attempting to remove a suppression ID that does not exist."""


def _default_repo_root() -> Path:
    """Return the repository root inferred from this module's path."""
    return Path(__file__).resolve().parents[2]


def check_tool_availability() -> Dict[str, Dict[str, Any]]:
    """
    Discover supported security CLI tools via `shutil.which`.

    Never raises if a tool is missing; returns structured status badges
    (`"available"` or `"missing"`) for each supported tool.
    """
    availability: Dict[str, Dict[str, Any]] = {}
    for tool in SUPPORTED_TOOLS:
        resolved_path = shutil.which(tool)
        is_available = bool(resolved_path)
        availability[tool] = {
            "command": tool,
            "status": "available" if is_available else "missing",
            "available": is_available,
            "path": resolved_path,
        }
    return availability


def resolve_tier_requirements(
    repo_root: Optional[Path] = None,
    tiers: Optional[List[str]] = None,
) -> Dict[str, Path]:
    """
    Resolve requirement file paths for the requested repository tiers.

    When `tiers` is omitted, `api_server`, `dashboard`, and `playwright_client`
    are always included and `worker` is included when `worker/requirements.txt`
    exists under `repo_root`.
    """
    root = Path(repo_root).resolve() if repo_root is not None else _default_repo_root()
    selected = list(tiers) if tiers is not None else list(TIER_REQUIREMENTS_RELATIVE.keys())
    resolved: Dict[str, Path] = {}

    for tier in selected:
        rel_path = TIER_REQUIREMENTS_RELATIVE.get(tier)
        if rel_path is None:
            logger.warning("Ignoring unknown dependency tier: %s", tier)
            continue
        candidate = root / rel_path
        if tier == "worker" and tiers is None and not candidate.is_file():
            continue
        resolved[tier] = candidate

    return resolved


def _trivy_metadata_candidates(cache_dir: Optional[Path] = None) -> List[Path]:
    """Build ordered candidate paths for Trivy's `metadata.json`."""
    candidates: List[Path] = []
    if cache_dir is not None:
        base = Path(cache_dir)
        candidates.append(base / "db" / "metadata.json")
        candidates.append(base / "metadata.json")
        return candidates

    env_cache = os.environ.get("TRIVY_CACHE_DIR", "").strip()
    if env_cache:
        env_path = Path(env_cache)
        candidates.append(env_path / "db" / "metadata.json")
        candidates.append(env_path / "metadata.json")

    candidates.append(Path.home() / ".cache" / "trivy" / "db" / "metadata.json")

    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    if local_appdata:
        candidates.append(Path(local_appdata) / "trivy" / "db" / "metadata.json")

    return candidates


def _parse_iso_timestamp(value: str) -> Optional[datetime]:
    """Parse an ISO-8601 / RFC3339 timestamp string into a UTC-aware datetime."""
    try:
        parsed = datetime.fromisoformat(value.strip())
    except (ValueError, TypeError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def get_trivy_db_metadata(cache_dir: Optional[Path] = None) -> Dict[str, Any]:
    """
    Inspect Trivy's local vulnerability DB `metadata.json` if present.

    Checks `cache_dir` (when provided) or `TRIVY_CACHE_DIR`,
    `~/.cache/trivy/db/metadata.json`, and `%LOCALAPPDATA%/trivy/db/metadata.json`.
    Reports `db_updated_at`, `available`, and `status` (`"fresh" | "available" | "unavailable"`).
    """
    for candidate in _trivy_metadata_candidates(cache_dir=cache_dir):
        if not candidate.is_file():
            continue
        try:
            raw_text = candidate.read_text(encoding="utf-8")
            payload = json.loads(raw_text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.warning("Failed to read Trivy DB metadata at %s: %s", candidate, exc)
            return {
                "available": False,
                "status": "unavailable",
                "db_updated_at": None,
                "path": str(candidate),
                "error": f"Corrupt or unreadable Trivy metadata.json: {exc}",
            }

        if not isinstance(payload, dict):
            return {
                "available": False,
                "status": "unavailable",
                "db_updated_at": None,
                "path": str(candidate),
                "error": "Trivy metadata.json must contain a JSON object",
            }

        downloaded_at = payload.get("DownloadedAt")
        if not isinstance(downloaded_at, str) or not downloaded_at.strip():
            return {
                "available": True,
                "status": "available",
                "db_updated_at": None,
                "path": str(candidate),
                "error": "DownloadedAt field missing in metadata.json",
            }

        iso_timestamp = downloaded_at.strip()
        parsed_dt = _parse_iso_timestamp(iso_timestamp)
        if parsed_dt is None:
            return {
                "available": True,
                "status": "available",
                "db_updated_at": None,
                "path": str(candidate),
                "error": f"Unparseable DownloadedAt timestamp: {iso_timestamp}",
            }

        age_hours = (datetime.now(timezone.utc) - parsed_dt).total_seconds() / 3600.0
        status = "fresh" if age_hours <= TRIVY_DB_FRESHNESS_HOURS else "available"
        return {
            "available": True,
            "status": status,
            "db_updated_at": iso_timestamp,
            "path": str(candidate),
            "error": None,
        }

    return {
        "available": False,
        "status": "unavailable",
        "db_updated_at": None,
        "path": None,
        "error": "Trivy DB metadata.json not found",
    }


def normalize_severity(severity: Optional[str]) -> str:
    """Normalize arbitrary severity labels into `CRITICAL|HIGH|MEDIUM|LOW|UNKNOWN`."""
    if not isinstance(severity, str):
        return "UNKNOWN"
    cleaned = severity.strip().upper()
    return SEVERITY_ALIASES.get(cleaned, "UNKNOWN")


def _build_finding(
    *,
    source: str,
    severity: Optional[str],
    target: str,
    issue_id: str,
    fix_available: Optional[str],
    summary: str,
    action_type: str,
    tier: str,
) -> Dict[str, Any]:
    """Construct a finding dict adhering strictly to the 8-key unified schema."""
    normalized_action = action_type if action_type in ACTION_TYPES else "patch_code"
    cleaned_fix = fix_available.strip() if isinstance(fix_available, str) and fix_available.strip() else None
    return {
        "source": source,
        "severity": normalize_severity(severity),
        "target": target,
        "issue_id": issue_id,
        "fix_available": cleaned_fix,
        "summary": summary.strip(),
        "action_type": normalized_action,
        "tier": tier,
    }


def _first_fixed_version(raw_fixes: Any) -> Optional[str]:
    """Extract the first non-empty fixed version string from list or CSV input."""
    if isinstance(raw_fixes, list):
        for item in raw_fixes:
            if isinstance(item, str) and item.strip():
                return item.strip()
        return None
    if isinstance(raw_fixes, str) and raw_fixes.strip():
        for part in raw_fixes.split(","):
            stripped = part.strip()
            if stripped:
                return stripped
    return None


def _infer_tier_from_target(target_path: str, fallback: str = "codebase") -> str:
    """Infer repository tier name from a scanned file path when unambiguous."""
    normalized = target_path.replace("\\", "/").lstrip("./")
    if normalized.startswith("webai_api_server/"):
        return "api_server"
    if normalized.startswith("webai_local_server/"):
        return "dashboard"
    if normalized.startswith("webai_playwright_python/"):
        return "playwright_client"
    if normalized.startswith("worker/"):
        return "worker"
    return fallback


def normalize_pip_audit_findings(
    raw_data: Any,
    tier: str = "unknown",
) -> List[Dict[str, Any]]:
    """
    Normalize `pip-audit --format=json` output into unified findings.

    Supports both `{"dependencies": [...]}` payloads and top-level dependency lists.
    """
    if isinstance(raw_data, dict):
        dependencies = raw_data.get("dependencies", [])
    elif isinstance(raw_data, list):
        dependencies = raw_data
    else:
        return []

    if not isinstance(dependencies, list):
        return []

    findings: List[Dict[str, Any]] = []
    for dep in dependencies:
        if not isinstance(dep, dict):
            continue
        pkg_name = str(dep.get("name") or "unknown-package")
        pkg_version = str(dep.get("version") or "").strip()
        target = f"{pkg_name}=={pkg_version}" if pkg_version else pkg_name

        vulns = dep.get("vulns") or []
        if not isinstance(vulns, list):
            continue

        for vuln in vulns:
            if not isinstance(vuln, dict):
                continue
            aliases = vuln.get("aliases")
            fallback_id = (
                str(aliases[0])
                if isinstance(aliases, list) and aliases
                else "PIP-AUDIT-UNKNOWN"
            )
            issue_id = str(vuln.get("id") or fallback_id)
            fix_available = _first_fixed_version(vuln.get("fix_versions"))
            description = str(vuln.get("description") or "").strip()
            summary = description or f"Vulnerability {issue_id} in {target}"
            findings.append(
                _build_finding(
                    source="pip-audit",
                    severity=vuln.get("severity"),
                    target=target,
                    issue_id=issue_id,
                    fix_available=fix_available,
                    summary=summary,
                    action_type="upgrade_package",
                    tier=tier,
                )
            )

    return findings


def normalize_bandit_findings(
    raw_data: Any,
    tier: str = "codebase",
) -> List[Dict[str, Any]]:
    """Normalize `bandit -f json` output into unified findings."""
    if not isinstance(raw_data, dict):
        return []
    results = raw_data.get("results", [])
    if not isinstance(results, list):
        return []

    findings: List[Dict[str, Any]] = []
    for item in results:
        if not isinstance(item, dict):
            continue
        filename = str(item.get("filename") or "unknown")
        line_number = item.get("line_number")
        target = f"{filename}:{line_number}" if line_number is not None else filename
        issue_id = str(item.get("test_id") or item.get("test_name") or "BANDIT-UNKNOWN")
        summary = str(item.get("issue_text") or item.get("test_name") or f"Bandit finding {issue_id}")
        resolved_tier = _infer_tier_from_target(filename, fallback=tier) if tier == "codebase" else tier
        findings.append(
            _build_finding(
                source="bandit",
                severity=item.get("issue_severity"),
                target=target,
                issue_id=issue_id,
                fix_available=None,
                summary=summary,
                action_type="patch_code",
                tier=resolved_tier,
            )
        )

    return findings


def normalize_trivy_findings(
    raw_data: Any,
    tier: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Normalize `trivy fs --format json` output into unified findings.

    Handles `Vulnerabilities` (`upgrade_package`), `Misconfigurations`
    (`patch_code`), and `Secrets` (`rotate_secret`).
    """
    if not isinstance(raw_data, dict):
        return []
    results = raw_data.get("Results", [])
    if not isinstance(results, list):
        return []

    findings: List[Dict[str, Any]] = []
    for result in results:
        if not isinstance(result, dict):
            continue
        result_target = str(result.get("Target") or "unknown")
        resolved_tier = tier if tier is not None else _infer_tier_from_target(result_target, fallback="codebase")

        vulns = result.get("Vulnerabilities") or []
        if isinstance(vulns, list):
            for vuln in vulns:
                if not isinstance(vuln, dict):
                    continue
                pkg_name = str(vuln.get("PkgName") or "").strip()
                installed = str(vuln.get("InstalledVersion") or "").strip()
                if pkg_name and installed:
                    target = f"{pkg_name}=={installed}"
                else:
                    target = pkg_name or result_target
                issue_id = str(vuln.get("VulnerabilityID") or "TRIVY-VULN-UNKNOWN")
                summary = str(vuln.get("Title") or vuln.get("Description") or f"Vulnerability {issue_id} in {target}")
                findings.append(
                    _build_finding(
                        source="trivy",
                        severity=vuln.get("Severity"),
                        target=target,
                        issue_id=issue_id,
                        fix_available=_first_fixed_version(vuln.get("FixedVersion")),
                        summary=summary,
                        action_type="upgrade_package",
                        tier=resolved_tier,
                    )
                )

        misconfigs = result.get("Misconfigurations") or []
        if isinstance(misconfigs, list):
            for misconf in misconfigs:
                if not isinstance(misconf, dict):
                    continue
                issue_id = str(misconf.get("ID") or misconf.get("AVDID") or "TRIVY-MISCONF")
                summary = str(
                    misconf.get("Title")
                    or misconf.get("Description")
                    or misconf.get("Message")
                    or f"Misconfiguration {issue_id}"
                )
                findings.append(
                    _build_finding(
                        source="trivy",
                        severity=misconf.get("Severity"),
                        target=result_target,
                        issue_id=issue_id,
                        fix_available=None,
                        summary=summary,
                        action_type="patch_code",
                        tier=resolved_tier,
                    )
                )

        secrets = result.get("Secrets") or []
        if isinstance(secrets, list):
            for secret in secrets:
                if not isinstance(secret, dict):
                    continue
                start_line = secret.get("StartLine")
                target = f"{result_target}:{start_line}" if start_line is not None else result_target
                issue_id = str(secret.get("RuleID") or secret.get("Category") or "TRIVY-SECRET")
                summary = str(secret.get("Title") or secret.get("Category") or "Exposed secret detected")
                findings.append(
                    _build_finding(
                        source="trivy",
                        severity=secret.get("Severity"),
                        target=target,
                        issue_id=issue_id,
                        fix_available=None,
                        summary=summary,
                        action_type="rotate_secret",
                        tier=resolved_tier,
                    )
                )

    return findings


def sort_findings_by_severity(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Sort findings deterministically from `CRITICAL` down to `UNKNOWN`.

    Tie-breaks deterministically by `(source, tier, target, issue_id)`.
    """
    return sorted(
        findings,
        key=lambda item: (
            SEVERITY_ORDER.get(normalize_severity(item.get("severity")), 4),
            str(item.get("source") or ""),
            str(item.get("tier") or ""),
            str(item.get("target") or ""),
            str(item.get("issue_id") or ""),
        ),
    )


def _execute_json_subprocess(
    tool_name: str,
    cmd: List[str],
    timeout: int,
    extra_meta: Optional[Dict[str, Any]] = None,
    cwd: Optional[Path] = None,
) -> Tuple[Optional[Any], Dict[str, Any]]:
    """Run a CLI scanner subprocess and parse its JSON stdout safely."""
    meta: Dict[str, Any] = {
        "tool": tool_name,
        "command": cmd,
        "status": "ok",
        "returncode": None,
        "error": None,
    }
    if extra_meta:
        meta.update(extra_meta)

    try:
        completed = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        meta["status"] = "timeout"
        meta["error"] = f"{tool_name} timed out after {timeout}s"
        logger.warning("%s", meta["error"])
        return None, meta
    except OSError as exc:
        meta["status"] = "error"
        meta["error"] = f"Failed to execute {tool_name}: {exc}"
        logger.warning("%s", meta["error"])
        return None, meta

    meta["returncode"] = completed.returncode
    stdout_text = (completed.stdout or "").strip()
    stderr_text = (completed.stderr or "").strip()

    if not stdout_text:
        meta["status"] = "error"
        meta["error"] = (
            f"{tool_name} returned empty stdout (rc={completed.returncode})"
            + (f": {stderr_text}" if stderr_text else "")
        )
        logger.warning("%s", meta["error"])
        return None, meta

    try:
        parsed = json.loads(stdout_text)
    except json.JSONDecodeError as exc:
        meta["status"] = "error"
        meta["error"] = f"{tool_name} produced invalid JSON: {exc}"
        logger.warning("%s", meta["error"])
        return None, meta

    return parsed, meta


def run_pip_audit(
    tier: str,
    requirements_path: Path,
    python_exe: Optional[str] = None,
    timeout: int = DEFAULT_TIMEOUT_SEC,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Execute `pip-audit` against a tier's requirements file and normalize findings.

    Uses `pip-audit` on `PATH` when available, or `<python_exe> -m pip_audit`
    if `python_exe` is provided and the binary is absent.
    """
    req_path = Path(requirements_path)
    if not req_path.is_file():
        return [], {
            "tool": "pip-audit",
            "tier": tier,
            "status": "skipped",
            "returncode": None,
            "error": f"Requirements file not found: {req_path}",
        }

    pip_audit_bin = shutil.which("pip-audit")
    if pip_audit_bin:
        cmd = [pip_audit_bin, "--format=json", "-r", str(req_path)]
    elif python_exe:
        cmd = [python_exe, "-m", "pip_audit", "--format=json", "-r", str(req_path)]
    else:
        return [], {
            "tool": "pip-audit",
            "tier": tier,
            "status": "missing",
            "returncode": None,
            "error": "pip-audit executable not found",
        }

    parsed, meta = _execute_json_subprocess(
        "pip-audit",
        cmd,
        timeout=timeout,
        extra_meta={"tier": tier, "requirements_path": str(req_path)},
    )
    if parsed is None:
        return [], meta

    findings = normalize_pip_audit_findings(parsed, tier=tier)
    meta["findings_count"] = len(findings)
    return findings, meta


def _collect_python_files(
    target_dir: Path,
    prune_dirs: Tuple[str, ...] = BANDIT_PRUNE_DIRS,
) -> List[str]:
    """
    Collect `.py` file paths under `target_dir` while pruning excluded directories.

    Uses `os.walk` with in-place `dirs[:] = [...]` filtering so large virtual
    environments and `.git` / `node_modules` trees are never traversed.
    """
    target = Path(target_dir)
    if target.is_file():
        return [str(target)] if target.suffix == ".py" else []

    prune_set = set(prune_dirs)
    collected: List[str] = []
    for root, dirs, files in os.walk(target):
        dirs[:] = sorted(d for d in dirs if d not in prune_set)
        for fname in sorted(files):
            if fname.endswith(".py"):
                rel_path = Path(root, fname).relative_to(target)
                collected.append(str(rel_path))
    return collected


def run_bandit(
    target_dir: Path,
    timeout: int = DEFAULT_TIMEOUT_SEC,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Execute `bandit -f json -ll -q` on pruned Python files under `target_dir`.

    Pre-collects `.py` paths with `os.walk` pruning `.venv`, `venv`, `.git`,
    `node_modules`, and `__pycache__` in place so Bandit avoids slow virtual
    environment directory walks on Windows.
    """
    target = Path(target_dir)
    if not target.exists():
        return [], {
            "tool": "bandit",
            "status": "skipped",
            "returncode": None,
            "error": f"Target directory not found: {target}",
        }

    bandit_bin = shutil.which("bandit")
    if not bandit_bin:
        return [], {
            "tool": "bandit",
            "status": "missing",
            "returncode": None,
            "error": "bandit executable not found",
        }

    py_files = _collect_python_files(target)
    if py_files:
        cmd = [bandit_bin, "-f", "json", "-ll", "-q", *py_files]
        run_cwd: Optional[Path] = target
    else:
        cmd = [bandit_bin, "-f", "json", "-ll", "-q", "-r", str(target)]
        run_cwd = None

    parsed, meta = _execute_json_subprocess(
        "bandit",
        cmd,
        timeout=timeout,
        cwd=run_cwd,
        extra_meta={"target_dir": str(target), "files_scanned": len(py_files)},
    )
    if parsed is None:
        return [], meta

    findings = normalize_bandit_findings(parsed)
    meta["findings_count"] = len(findings)
    return findings, meta


def run_trivy_fs(
    target_dir: Path,
    timeout: int = DEFAULT_TIMEOUT_SEC,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Execute `trivy fs --format json <target_dir>` and normalize findings."""
    target = Path(target_dir)
    if not target.exists():
        return [], {
            "tool": "trivy",
            "status": "skipped",
            "returncode": None,
            "error": f"Target directory not found: {target}",
        }

    trivy_bin = shutil.which("trivy")
    if not trivy_bin:
        return [], {
            "tool": "trivy",
            "status": "missing",
            "returncode": None,
            "error": "trivy executable not found",
        }

    cmd = [trivy_bin, "fs", "--format", "json", str(target)]
    parsed, meta = _execute_json_subprocess(
        "trivy",
        cmd,
        timeout=timeout,
        extra_meta={"target_dir": str(target)},
    )
    if parsed is None:
        return [], meta

    findings = normalize_trivy_findings(parsed)
    meta["findings_count"] = len(findings)
    return findings, meta


def _summarize_findings(findings: List[Dict[str, Any]]) -> Dict[str, int]:
    """Compute counts by normalized severity level."""
    counts: Dict[str, int] = {level: 0 for level in SEVERITY_LEVELS}
    for finding in findings:
        sev = normalize_severity(finding.get("severity"))
        counts[sev] += 1
    return counts


def normalize_suppression_target(
    source: str,
    target: str,
    repo_root: Optional[Path] = None,
) -> str:
    """
    Normalize a finding target deterministically across OSes and scan modes.

    For file-based scanners (`bandit`, `trivy`, `gitleaks`), strips leading `./`,
    converts backslashes to forward slashes, and relativizes absolute paths under
    `repo_root` while preserving any trailing `:<line>` suffix.
    """
    clean_source = (source or "").strip().lower()
    raw_target = (target or "").strip()
    if not raw_target or clean_source == "pip-audit":
        return raw_target

    line_suffix = ""
    path_part = raw_target
    line_match = re.match(r"^(.*):(\d+)$", raw_target)
    if line_match:
        candidate_path = line_match.group(1)
        # Preserve Windows drive prefix like C:\foo without treating C: as a line number
        if candidate_path:
            path_part = candidate_path
            line_suffix = f":{line_match.group(2)}"

    resolved_root = Path(repo_root).resolve() if repo_root is not None else _default_repo_root()
    normalized_slashes = path_part.replace("\\", "/")

    # Strip Windows/POSIX root prefix when path resides inside repo_root
    if re.match(r"^[A-Za-z]:/", normalized_slashes) or normalized_slashes.startswith("/"):
        root_posix = str(resolved_root).replace("\\", "/").rstrip("/")
        if os.name == "nt":
            if normalized_slashes.lower().startswith(root_posix.lower() + "/"):
                normalized_slashes = normalized_slashes[len(root_posix) + 1 :]
        elif normalized_slashes.startswith(root_posix + "/"):
            normalized_slashes = normalized_slashes[len(root_posix) + 1 :]

    while normalized_slashes.startswith("./"):
        normalized_slashes = normalized_slashes[2:]

    return f"{normalized_slashes}{line_suffix}"


def validate_suppression_reason(
    source: str,
    reason: str,
    comment: Optional[str] = "",
) -> str:
    """
    Validate dismissal `reason` against GitHub reason sets and enforce comments.

    Requires a non-empty `comment` when `reason` is `mitigated` or
    `tolerable_risk`.
    """
    clean_source = (source or "").strip().lower()
    allowed = DISMISSAL_REASONS_BY_SOURCE.get(clean_source)
    if allowed is None:
        raise SuppressionValidationError(
            f"Unsupported finding source '{source}'. Expected one of: {sorted(DISMISSAL_REASONS_BY_SOURCE)}"
        )

    clean_reason = (reason or "").strip().lower()
    if clean_reason not in allowed:
        raise SuppressionValidationError(
            f"Invalid dismissal reason '{reason}' for source '{clean_source}'. "
            f"Allowed: {sorted(allowed)}"
        )

    clean_comment = (comment or "").strip()
    if clean_reason in COMMENT_REQUIRED_REASONS and not clean_comment:
        raise SuppressionValidationError(
            f"A non-empty comment is required when dismissing with reason '{clean_reason}'."
        )
    return clean_reason


def _resolve_suppressions_file(
    suppressions_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
) -> Path:
    """Resolve the JSON store path for security suppressions."""
    if suppressions_path is not None:
        return Path(suppressions_path)
    if repo_root is not None:
        return (
            Path(repo_root).resolve()
            / "webai_local_server"
            / "webai_dashboard"
            / "security_suppressions.json"
        )
    return DEFAULT_SUPPRESSIONS_PATH


def load_suppressions(
    suppressions_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """
    Load persisted security suppressions from JSON safely.

    Returns an empty list when the file is missing, empty, or malformed.
    """
    store_path = _resolve_suppressions_file(suppressions_path, repo_root=repo_root)
    with _SUPPRESSION_LOCK:
        if not store_path.is_file():
            return []
        try:
            raw_text = store_path.read_text(encoding="utf-8").strip()
            if not raw_text:
                return []
            parsed = json.loads(raw_text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.warning("Failed to load security suppressions from %s: %s", store_path, exc)
            return []

    if not isinstance(parsed, list):
        logger.warning("Security suppressions store %s must contain a JSON array", store_path)
        return []
    return [dict(item) for item in parsed if isinstance(item, dict)]


def _write_suppressions(store_path: Path, entries: List[Dict[str, Any]]) -> None:
    """Persist suppression entries cleanly to JSON."""
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")


def save_suppression(
    *,
    source: str,
    issue_id: str,
    target: str,
    reason: str,
    comment: Optional[str] = "",
    tier: str = "codebase",
    dismissed_by: str = "ADMIN",
    suppressions_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Validate and persist a security alert dismissal keyed on `(source, issue_id, target)`.

    Updates an existing matching suppression in place or appends a new entry.
    """
    clean_source = (source or "").strip().lower()
    clean_issue_id = (issue_id or "").strip()
    if not clean_issue_id:
        raise SuppressionValidationError("'issue_id' must be a non-empty string.")

    normalized_target = normalize_suppression_target(
        clean_source,
        target,
        repo_root=repo_root,
    )
    if not normalized_target:
        raise SuppressionValidationError("'target' must be a non-empty string.")

    clean_reason = validate_suppression_reason(clean_source, reason, comment)
    clean_comment = (comment or "").strip()
    clean_tier = (tier or "codebase").strip() or "codebase"
    clean_actor = (dismissed_by or "ADMIN").strip() or "ADMIN"

    store_path = _resolve_suppressions_file(suppressions_path, repo_root=repo_root)
    now_iso = datetime.now(timezone.utc).isoformat()

    with _SUPPRESSION_LOCK:
        entries = load_suppressions(suppressions_path=store_path)
        for idx, existing in enumerate(entries):
            existing_target = normalize_suppression_target(
                str(existing.get("source") or ""),
                str(existing.get("target") or ""),
                repo_root=repo_root,
            )
            if (
                str(existing.get("source") or "").strip().lower() == clean_source
                and str(existing.get("issue_id") or "").strip() == clean_issue_id
                and existing_target == normalized_target
            ):
                updated_entry: Dict[str, Any] = {
                    "id": str(existing.get("id") or f"sup-{uuid.uuid4().hex[:12]}"),
                    "source": clean_source,
                    "issue_id": clean_issue_id,
                    "target": normalized_target,
                    "tier": clean_tier,
                    "reason": clean_reason,
                    "comment": clean_comment,
                    "dismissed_by": clean_actor,
                    "dismissed_at": now_iso,
                }
                entries[idx] = updated_entry
                _write_suppressions(store_path, entries)
                return dict(updated_entry)

        new_entry: Dict[str, Any] = {
            "id": f"sup-{uuid.uuid4().hex[:12]}",
            "source": clean_source,
            "issue_id": clean_issue_id,
            "target": normalized_target,
            "tier": clean_tier,
            "reason": clean_reason,
            "comment": clean_comment,
            "dismissed_by": clean_actor,
            "dismissed_at": now_iso,
        }
        entries.append(new_entry)
        _write_suppressions(store_path, entries)
        return dict(new_entry)


def remove_suppression(
    suppression_id: str,
    suppressions_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Remove a persisted security suppression by ID and return the deleted entry."""
    clean_id = (suppression_id or "").strip()
    if not clean_id:
        raise SuppressionNotFoundError("Suppression ID must be non-empty.")

    store_path = _resolve_suppressions_file(suppressions_path, repo_root=repo_root)
    with _SUPPRESSION_LOCK:
        entries = load_suppressions(suppressions_path=store_path)
        for idx, entry in enumerate(entries):
            if str(entry.get("id") or "").strip() == clean_id:
                removed = dict(entries.pop(idx))
                _write_suppressions(store_path, entries)
                return removed

    raise SuppressionNotFoundError(f"Suppression '{clean_id}' not found.")


def apply_suppressions(
    findings: List[Dict[str, Any]],
    suppressions: List[Dict[str, Any]],
    repo_root: Optional[Path] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Annotate normalized findings with suppression metadata using `(source, issue_id, target)`.

    Returns `(annotated_findings, active_findings, suppressed_findings)`.
    """
    lookup: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for entry in suppressions or []:
        if not isinstance(entry, dict):
            continue
        src = str(entry.get("source") or "").strip().lower()
        issue = str(entry.get("issue_id") or "").strip()
        tgt = normalize_suppression_target(src, str(entry.get("target") or ""), repo_root=repo_root)
        if src and issue and tgt:
            lookup[(src, issue, tgt)] = dict(entry)

    annotated: List[Dict[str, Any]] = []
    active: List[Dict[str, Any]] = []
    suppressed: List[Dict[str, Any]] = []

    for finding in findings:
        item = dict(finding)
        src = str(item.get("source") or "").strip().lower()
        issue = str(item.get("issue_id") or "").strip()
        tgt = normalize_suppression_target(src, str(item.get("target") or ""), repo_root=repo_root)
        matched = lookup.get((src, issue, tgt))
        if matched is not None:
            item["suppressed"] = True
            item["suppression"] = matched
            suppressed.append(item)
        else:
            item["suppressed"] = False
            item["suppression"] = None
            active.append(item)
        annotated.append(item)

    return annotated, active, suppressed


def run_security_scan(
    repo_root: Optional[Path] = None,
    tiers: Optional[List[str]] = None,
    target_dir: Optional[Path] = None,
    suppressions_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Orchestrate `pip-audit` (per tier), `bandit`, and `trivy` across the repo.

    Degrades gracefully when any tool is missing, times out, or emits corrupt
    JSON, returning unified sorted findings, severity counts, Trivy DB
    metadata, tool status badges, and collected warnings/errors.
    """
    resolved_root = Path(repo_root).resolve() if repo_root is not None else _default_repo_root()
    resolved_target = Path(target_dir).resolve() if target_dir is not None else resolved_root
    resolved_tiers = resolve_tier_requirements(repo_root=resolved_root, tiers=tiers)

    tool_status = check_tool_availability()
    trivy_db = get_trivy_db_metadata()

    all_findings: List[Dict[str, Any]] = []
    warnings: List[str] = []
    errors: Dict[str, str] = {}
    tool_runs: Dict[str, Any] = {"pip_audit": {}}

    if trivy_db.get("error"):
        warnings.append(str(trivy_db["error"]))

    if tool_status["pip-audit"]["available"]:
        for tier_name, req_path in resolved_tiers.items():
            tier_findings, tier_meta = run_pip_audit(tier_name, req_path)
            tool_runs["pip_audit"][tier_name] = tier_meta
            all_findings.extend(tier_findings)
            if tier_meta.get("error"):
                msg = str(tier_meta["error"])
                warnings.append(f"pip-audit ({tier_name}): {msg}")
                errors[f"pip-audit:{tier_name}"] = msg
    else:
        msg = "pip-audit is not installed; dependency audit skipped"
        warnings.append(msg)
        tool_runs["pip_audit"] = {"status": "missing", "error": msg}

    if tool_status["bandit"]["available"]:
        bandit_findings, bandit_meta = run_bandit(resolved_target)
        tool_runs["bandit"] = bandit_meta
        all_findings.extend(bandit_findings)
        if bandit_meta.get("error"):
            msg = str(bandit_meta["error"])
            warnings.append(f"bandit: {msg}")
            errors["bandit"] = msg
    else:
        msg = "bandit is not installed; Python SAST scan skipped"
        warnings.append(msg)
        tool_runs["bandit"] = {"status": "missing", "error": msg}

    if tool_status["trivy"]["available"]:
        trivy_findings, trivy_meta = run_trivy_fs(resolved_target)
        tool_runs["trivy"] = trivy_meta
        all_findings.extend(trivy_findings)
        if trivy_meta.get("error"):
            msg = str(trivy_meta["error"])
            warnings.append(f"trivy: {msg}")
            errors["trivy"] = msg
    else:
        msg = "trivy is not installed; filesystem vulnerability scan skipped"
        warnings.append(msg)
        tool_runs["trivy"] = {"status": "missing", "error": msg}

    sorted_findings = sort_findings_by_severity(all_findings)
    suppressions = load_suppressions(
        suppressions_path=suppressions_path,
        repo_root=resolved_root if suppressions_path is None else None,
    )
    annotated_findings, active_findings, suppressed_findings = apply_suppressions(
        sorted_findings,
        suppressions,
        repo_root=resolved_root,
    )
    summary = _summarize_findings(active_findings)
    has_blocking_cves = (summary["CRITICAL"] + summary["HIGH"]) > 0

    return {
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "repo_root": str(resolved_root),
        "target_dir": str(resolved_target),
        "tiers_scanned": list(resolved_tiers.keys()),
        "db_updated_at": trivy_db.get("db_updated_at"),
        "trivy_db": trivy_db,
        "tool_status": tool_status,
        "tool_runs": tool_runs,
        "findings": annotated_findings,
        "active_findings": active_findings,
        "suppressed_findings": suppressed_findings,
        "suppressed_count": len(suppressed_findings),
        "suppressions": suppressions,
        "summary": summary,
        "total_findings": len(active_findings),
        "has_blocking_cves": has_blocking_cves,
        "warnings": warnings,
        "errors": errors,
    }
