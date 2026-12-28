"""Offline harness2-style evaluator and baseline comparator for WebAI harnesses.

Provisions an ephemeral ``git worktree`` (with temporary workspace copy fallback),
applies a candidate patch strictly inside the isolated sandbox without ever
creating git commits or contacting external networks, evaluates the candidate
against the offline ``golden_site/`` baseline suite, guarantees worktree cleanup
in a ``finally:`` block, and decides adoption via :func:`compare_with_baseline`.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

logger = logging.getLogger("webai_dashboard.harness_optimizer")

_PASSED_RE = re.compile(r"(\d+)\s+passed\b")
_FAILED_RE = re.compile(r"(\d+)\s+failed\b")
_ARIA_HASH_RE = re.compile(r"ARIA_SNAPSHOT_HASH=([0-9a-f]{64})")
_METRICS_JSON_RE = re.compile(r"HARNESS_METRICS_JSON=(\{.*\})")

_COPY_IGNORE_NAMES = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
}

_METADATA_KEYS = frozenset({"name", "id", "patch_id", "description", "test_targets"})

CmdRunner = Callable[..., subprocess.CompletedProcess[str]]
EvalRunner = Callable[[Path, Dict[str, Any]], Dict[str, Any]]


class HarnessEvaluatorError(RuntimeError):
    """Raised when candidate evaluation input or patch paths are invalid."""


def _default_repo_root() -> Path:
    """Resolve the repository root relative to this module."""
    return Path(__file__).resolve().parents[2]


def _default_cmd_runner(
    cmd: List[str],
    *,
    cwd: Optional[Path] = None,
    timeout: int = 120,
    env: Optional[Dict[str, str]] = None,
) -> subprocess.CompletedProcess[str]:
    """Execute a subprocess command with captured text output."""
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd is not None else None,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


def _invoke_cmd(
    cmd_runner: Optional[CmdRunner],
    cmd: List[str],
    *,
    cwd: Optional[Path] = None,
    timeout: int = 120,
    env: Optional[Dict[str, str]] = None,
) -> subprocess.CompletedProcess[str]:
    """Invoke a custom or default subprocess command runner."""
    runner = cmd_runner or _default_cmd_runner
    return runner(cmd, cwd=cwd, timeout=timeout, env=env)


def _copy_workspace_fallback(src_root: Path, dst_root: Path) -> None:
    """Copy a workspace snapshot into ``dst_root`` when git worktree is unavailable."""
    if not src_root.is_dir():
        return
    for entry in src_root.iterdir():
        if entry.name in _COPY_IGNORE_NAMES:
            continue
        target = dst_root / entry.name
        if entry.is_dir():
            shutil.copytree(
                entry,
                target,
                ignore=shutil.ignore_patterns(*_COPY_IGNORE_NAMES),
                dirs_exist_ok=True,
            )
        elif entry.is_file():
            shutil.copy2(entry, target)


def _extract_patch_files(candidate_patch: Dict[str, Any]) -> Dict[str, str]:
    """Extract normalized ``{relative_path: content}`` mappings from ``candidate_patch``."""
    if not isinstance(candidate_patch, dict):
        raise HarnessEvaluatorError("candidate_patch must be a dictionary")

    raw_mapping: Any = None
    for container_key in ("files", "edits"):
        if container_key in candidate_patch:
            raw_mapping = candidate_patch[container_key]
            if not isinstance(raw_mapping, dict):
                raise HarnessEvaluatorError(
                    f"candidate_patch['{container_key}'] must be a dictionary"
                )
            break

    if raw_mapping is None:
        raw_mapping = {
            key: val
            for key, val in candidate_patch.items()
            if key not in _METADATA_KEYS and isinstance(val, str)
        }

    validated: Dict[str, str] = {}
    for rel_path, content in raw_mapping.items():
        if not isinstance(rel_path, str) or not rel_path.strip():
            raise HarnessEvaluatorError("Patch file path must be a non-empty string")
        if not isinstance(content, str):
            raise HarnessEvaluatorError(
                f"Patch content for '{rel_path}' must be a string"
            )
        validated[rel_path] = content
    return validated


def _apply_candidate_patch(sandbox_root: Path, candidate_patch: Dict[str, Any]) -> List[str]:
    """Write candidate patch edits strictly inside ``sandbox_root``."""
    patch_files = _extract_patch_files(candidate_patch)
    resolved_sandbox = sandbox_root.resolve()
    applied: List[str] = []

    for rel_path, content in patch_files.items():
        rel_obj = Path(rel_path)
        if rel_obj.is_absolute() or ".." in rel_obj.parts:
            raise HarnessEvaluatorError(
                f"Unsafe patch path outside sandbox worktree: '{rel_path}'"
            )
        dest = (resolved_sandbox / rel_obj).resolve()
        if resolved_sandbox not in dest.parents and dest != resolved_sandbox:
            raise HarnessEvaluatorError(
                f"Patch path escapes sandbox worktree: '{rel_path}'"
            )
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        applied.append(rel_path)

    return applied


def _run_offline_golden_pytest(
    sandbox_root: Path,
    baseline_metrics: Dict[str, Any],
    *,
    cmd_runner: Optional[CmdRunner],
    python_executable: Optional[str],
    warnings: List[str],
) -> Dict[str, Any]:
    """Run the offline golden site pytest check inside ``sandbox_root``."""
    golden_test = (
        sandbox_root
        / "webai_playwright_python"
        / "tests"
        / "test_golden_baseline.py"
    )
    if not golden_test.is_file():
        warnings.append(f"Golden baseline test missing in sandbox: {golden_test}")
        return {
            "passed": 0,
            "failed": 1,
            "rounds": int(baseline_metrics.get("rounds", 0)),
            "retries": int(baseline_metrics.get("retries", 0)),
            "hitl_triggers": int(baseline_metrics.get("hitl_triggers", 0)),
            "golden_ok": False,
        }

    runner_python = python_executable or sys.executable
    offline_env = dict(os.environ)
    offline_env["WEBAI_OFFLINE"] = "1"
    offline_env["WEBAI_ALLOW_NETWORK"] = "0"

    res = _invoke_cmd(
        cmd_runner,
        [runner_python, "-m", "pytest", str(golden_test), "-q", "--tb=short"],
        cwd=sandbox_root,
        timeout=300,
        env=offline_env,
    )
    combined = "\n".join(part for part in (res.stdout, res.stderr) if part)

    passed_match = _PASSED_RE.search(combined)
    failed_match = _FAILED_RE.search(combined)
    passed_count = int(passed_match.group(1)) if passed_match else (1 if res.returncode == 0 else 0)
    failed_count = int(failed_match.group(1)) if failed_match else (0 if res.returncode == 0 else 1)

    metrics_payload: Dict[str, Any] = {}
    metrics_match = _METRICS_JSON_RE.search(combined)
    if metrics_match:
        try:
            parsed = json.loads(metrics_match.group(1))
            if isinstance(parsed, dict):
                metrics_payload = parsed
        except json.JSONDecodeError as exc:
            warnings.append(f"Failed to parse HARNESS_METRICS_JSON: {exc}")

    baseline_hash = baseline_metrics.get("aria_snapshot_hash")
    hash_match = _ARIA_HASH_RE.search(combined)
    current_hash = hash_match.group(1) if hash_match else baseline_hash
    drift_detected = bool(
        isinstance(baseline_hash, str)
        and isinstance(current_hash, str)
        and current_hash != baseline_hash
    )
    if drift_detected:
        warnings.append(
            f"ARIA snapshot hash drift detected: expected {baseline_hash}, got {current_hash}"
        )

    if res.returncode != 0:
        warnings.append(f"Offline golden pytest exited with code {res.returncode}")

    golden_ok = res.returncode == 0 and failed_count == 0 and not drift_detected
    return {
        "passed": int(metrics_payload.get("passed", passed_count)),
        "failed": int(metrics_payload.get("failed", failed_count)),
        "rounds": int(metrics_payload.get("rounds", baseline_metrics.get("rounds", 1))),
        "retries": int(metrics_payload.get("retries", baseline_metrics.get("retries", 0))),
        "hitl_triggers": int(
            metrics_payload.get("hitl_triggers", baseline_metrics.get("hitl_triggers", 0))
        ),
        "golden_ok": golden_ok,
    }


def _metric_int(value: Any, *, default: int = 0) -> int:
    """Safely convert numeric or boolean metric values to ``int``."""
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return int(value)
    return default


def _metric_pass_rate(metrics: Dict[str, Any], passed: int, failed: int) -> float:
    """Compute a normalized pass rate from explicit ``pass_rate``, ``total``, or counts."""
    if isinstance(metrics.get("pass_rate"), (int, float)):
        return float(metrics["pass_rate"])
    total = metrics.get("total")
    if isinstance(total, (int, float)) and total > 0:
        return float(passed) / float(total)
    denom = passed + max(0, failed)
    if denom > 0:
        return float(passed) / float(denom)
    return 0.0


def evaluate_harness_candidate(
    candidate_patch: Dict[str, Any],
    baseline_metrics: Dict[str, Any],
    *,
    repo_root: Optional[Path] = None,
    runner: Optional[EvalRunner] = None,
    cmd_runner: Optional[CmdRunner] = None,
    python_executable: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Evaluate a candidate harness patch inside an ephemeral isolated worktree.

    Always removes the temporary ``git worktree`` (via ``git worktree remove --force``)
    and deletes the sandbox directory via ``shutil.rmtree`` inside ``finally:``,
    even if patch application or candidate evaluation raises an exception.

    Args:
        candidate_patch: Patch dictionary (``{"files": {...}}``, ``{"edits": {...}}``,
            or flat ``{relative_path: content}``) to apply strictly inside the sandbox.
        baseline_metrics: Baseline metric dictionary used for defaults and optional
            ``aria_snapshot_hash`` verification.
        repo_root: Repository root containing ``.git`` and ``webai_playwright_python``.
        runner: Optional offline evaluation callback ``(sandbox_root, candidate_patch) -> dict``.
        cmd_runner: Optional subprocess runner for deterministic unit tests.
        python_executable: Optional Python interpreter path for running offline pytest.
        dry_run: When ``True``, skips worktree/subprocess execution and returns simulated metrics.

    Returns:
        Dictionary containing ``passed``, ``failed``, ``rounds``, ``retries``,
        ``hitl_triggers``, ``golden_ok``, ``warnings``, and ``worktree_cleaned``.

    Raises:
        HarnessEvaluatorError: If ``candidate_patch`` or ``baseline_metrics`` is invalid
            or contains unsafe file paths outside the sandbox worktree.
    """
    if not isinstance(baseline_metrics, dict):
        raise HarnessEvaluatorError("baseline_metrics must be a dictionary")

    resolved_root = Path(repo_root).resolve() if repo_root is not None else _default_repo_root()
    run_id = uuid.uuid4().hex[:12]
    warnings: List[str] = []
    git_bin = shutil.which("git")

    temp_base = Path(tempfile.mkdtemp(prefix=f"webai_harness_eval_{run_id}_"))
    worktree_dir = temp_base / "worktree"
    worktree_created = False
    worktree_cleaned = False

    try:
        is_git_repo = (resolved_root / ".git").exists()
        if not dry_run and git_bin and is_git_repo:
            wt_res = _invoke_cmd(
                cmd_runner,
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

        _apply_candidate_patch(sandbox_root, candidate_patch)

        if dry_run:
            warnings.append("dry_run=True; candidate evaluation simulated.")
            raw_metrics: Dict[str, Any] = {
                "passed": _metric_int(baseline_metrics.get("passed"), default=1),
                "failed": _metric_int(baseline_metrics.get("failed"), default=0),
                "rounds": _metric_int(baseline_metrics.get("rounds"), default=1),
                "retries": _metric_int(baseline_metrics.get("retries"), default=0),
                "hitl_triggers": _metric_int(baseline_metrics.get("hitl_triggers"), default=0),
                "golden_ok": bool(baseline_metrics.get("golden_ok", True)),
            }
        elif runner is not None:
            raw_metrics = dict(runner(sandbox_root, candidate_patch))
        else:
            raw_metrics = _run_offline_golden_pytest(
                sandbox_root,
                baseline_metrics,
                cmd_runner=cmd_runner,
                python_executable=python_executable,
                warnings=warnings,
            )

        extra_warnings = raw_metrics.get("warnings")
        if isinstance(extra_warnings, list):
            warnings.extend(str(item) for item in extra_warnings)
    finally:
        if worktree_created and git_bin:
            try:
                remove_res = _invoke_cmd(
                    cmd_runner,
                    [git_bin, "worktree", "remove", "--force", str(worktree_dir)],
                    cwd=resolved_root,
                    timeout=30,
                )
                if remove_res.returncode != 0:
                    warnings.append(
                        f"git worktree remove returned rc={remove_res.returncode}"
                    )
            except (OSError, subprocess.SubprocessError) as exc:
                logger.warning("Failed to remove git worktree %s: %s", worktree_dir, exc)
                warnings.append(f"Failed to remove git worktree: {exc}")

        try:
            shutil.rmtree(temp_base, ignore_errors=False)
        except OSError as exc:
            logger.warning("Failed to remove temp sandbox %s cleanly: %s", temp_base, exc)
            shutil.rmtree(temp_base, ignore_errors=True)
        worktree_cleaned = not temp_base.exists()

    return {
        "passed": _metric_int(raw_metrics.get("passed"), default=0),
        "failed": _metric_int(raw_metrics.get("failed"), default=0),
        "rounds": _metric_int(raw_metrics.get("rounds"), default=0),
        "retries": _metric_int(raw_metrics.get("retries"), default=0),
        "hitl_triggers": _metric_int(raw_metrics.get("hitl_triggers"), default=0),
        "golden_ok": bool(raw_metrics.get("golden_ok", False)),
        "warnings": warnings,
        "worktree_cleaned": worktree_cleaned,
    }


def compare_with_baseline(
    baseline: Dict[str, Any],
    candidate: Dict[str, Any],
) -> Dict[str, Any]:
    """Compare candidate evaluation metrics against baseline and decide adoption.

    Adopts only when ``candidate['golden_ok']`` is ``True``, zero regressions occur
    across ``passed``, ``pass_rate``, ``failed``, ``rounds``, ``retries``, and
    ``hitl_triggers``, and at least one metric shows measurable improvement.

    Args:
        baseline: Baseline evaluation metrics dictionary.
        candidate: Candidate evaluation metrics dictionary.

    Returns:
        Dictionary ``{"adopt": bool, "reason": str, "delta": dict}``.
    """
    baseline_passed = _metric_int(baseline.get("passed"), default=0)
    candidate_passed = _metric_int(candidate.get("passed"), default=0)
    baseline_failed = _metric_int(baseline.get("failed"), default=0)
    candidate_failed = _metric_int(candidate.get("failed"), default=0)
    baseline_rounds = _metric_int(baseline.get("rounds"), default=0)
    candidate_rounds = _metric_int(candidate.get("rounds"), default=0)
    baseline_retries = _metric_int(baseline.get("retries"), default=0)
    candidate_retries = _metric_int(candidate.get("retries"), default=0)
    baseline_hitl = _metric_int(baseline.get("hitl_triggers"), default=0)
    candidate_hitl = _metric_int(candidate.get("hitl_triggers"), default=0)

    baseline_rate = _metric_pass_rate(baseline, baseline_passed, baseline_failed)
    candidate_rate = _metric_pass_rate(candidate, candidate_passed, candidate_failed)

    delta: Dict[str, Any] = {
        "passed_delta": candidate_passed - baseline_passed,
        "pass_rate_delta": round(candidate_rate - baseline_rate, 6),
        "failed_delta": candidate_failed - baseline_failed,
        "rounds_delta": candidate_rounds - baseline_rounds,
        "retries_delta": candidate_retries - baseline_retries,
        "hitl_triggers_delta": candidate_hitl - baseline_hitl,
    }

    if candidate.get("golden_ok") is not True:
        return {
            "adopt": False,
            "reason": "Rejected: golden_ok is False or missing.",
            "delta": delta,
        }

    regressions: List[str] = []
    if delta["passed_delta"] < 0:
        regressions.append(f"passed dropped ({delta['passed_delta']})")
    if delta["pass_rate_delta"] < 0:
        regressions.append(f"pass_rate dropped ({delta['pass_rate_delta']:+.4f})")
    if delta["failed_delta"] > 0:
        regressions.append(f"failures increased (+{delta['failed_delta']})")
    if delta["rounds_delta"] > 0:
        regressions.append(f"rounds increased (+{delta['rounds_delta']})")
    if delta["retries_delta"] > 0:
        regressions.append(f"retries increased (+{delta['retries_delta']})")
    if delta["hitl_triggers_delta"] > 0:
        regressions.append(f"hitl_triggers increased (+{delta['hitl_triggers_delta']})")

    if regressions:
        return {
            "adopt": False,
            "reason": "Rejected due to regressions: " + "; ".join(regressions) + ".",
            "delta": delta,
        }

    improvements: List[str] = []
    if delta["passed_delta"] > 0:
        improvements.append(f"passed (+{delta['passed_delta']})")
    if delta["pass_rate_delta"] > 0:
        improvements.append(f"pass_rate (+{delta['pass_rate_delta']:.4f})")
    if delta["failed_delta"] < 0:
        improvements.append(f"failures ({delta['failed_delta']})")
    if delta["rounds_delta"] < 0:
        improvements.append(f"rounds ({delta['rounds_delta']})")
    if delta["retries_delta"] < 0:
        improvements.append(f"retries ({delta['retries_delta']})")
    if delta["hitl_triggers_delta"] < 0:
        improvements.append(f"hitl_triggers ({delta['hitl_triggers_delta']})")

    if not improvements:
        return {
            "adopt": False,
            "reason": "Rejected: no measurable improvement over baseline.",
            "delta": delta,
        }

    return {
        "adopt": True,
        "reason": (
            "Adopted: improved "
            + ", ".join(improvements)
            + " with golden_ok=True and zero regressions."
        ),
        "delta": delta,
    }


def evaluate_and_compare(
    candidate_patch: Dict[str, Any],
    baseline_metrics: Dict[str, Any],
    *,
    repo_root: Optional[Path] = None,
    runner: Optional[EvalRunner] = None,
    cmd_runner: Optional[CmdRunner] = None,
    python_executable: Optional[str] = None,
    dry_run: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Run :func:`evaluate_harness_candidate` and :func:`compare_with_baseline` together."""
    evaluation = evaluate_harness_candidate(
        candidate_patch=candidate_patch,
        baseline_metrics=baseline_metrics,
        repo_root=repo_root,
        runner=runner,
        cmd_runner=cmd_runner,
        python_executable=python_executable,
        dry_run=dry_run,
    )
    comparison = compare_with_baseline(baseline_metrics, evaluation)
    return evaluation, comparison
