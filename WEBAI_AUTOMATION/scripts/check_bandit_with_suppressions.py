"""
Suppression-aware Bandit SAST runner for pre-commit and GitHub Actions CI.

Executes ``bandit -f json -ll -q`` against either staged files or the full
repository (``--recursive``), filters out alerts matched in
``webai_local_server/webai_dashboard/security_suppressions.json``, and exits
non-zero only when unsuppressed Medium/High findings remain.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCAL_SERVER_DIR = REPO_ROOT / "webai_local_server"
if str(LOCAL_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(LOCAL_SERVER_DIR))

from webai_dashboard import security_scanner  # noqa: E402

DEFAULT_EXCLUDES: str = "./.venv,./webai_playwright_python/.venv,./.git,./node_modules"


def filter_bandit_payload(
    raw_payload: Any,
    suppressions_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Normalize raw Bandit JSON output and partition active vs. suppressed alerts."""
    resolved_root = Path(repo_root).resolve() if repo_root is not None else REPO_ROOT
    findings = security_scanner.normalize_bandit_findings(raw_payload)
    suppressions = security_scanner.load_suppressions(
        suppressions_path=suppressions_path,
        repo_root=resolved_root if suppressions_path is None else None,
    )
    annotated, active, suppressed = security_scanner.apply_suppressions(
        findings,
        suppressions,
        repo_root=resolved_root,
    )
    return {
        "findings": annotated,
        "active": active,
        "suppressed": suppressed,
    }


def run_bandit_with_suppressions(
    files: Sequence[str],
    *,
    recursive: bool = False,
    repo_root: Optional[Path] = None,
    suppressions_path: Optional[Path] = None,
    excludes: str = DEFAULT_EXCLUDES,
) -> int:
    """
    Run Bandit in JSON mode, apply shared suppressions, and return exit code.

    Returns ``0`` when zero unsuppressed Medium/High findings exist, or ``1``
    when unsuppressed findings remain or Bandit cannot execute cleanly.
    """
    resolved_root = Path(repo_root).resolve() if repo_root is not None else REPO_ROOT
    if not recursive and not files:
        print("[bandit] No Python files supplied; skipping.")
        return 0

    bandit_bin = shutil.which("bandit")
    if bandit_bin:
        cmd: List[str] = [bandit_bin, "-f", "json", "-ll", "-q"]
    else:
        cmd = [sys.executable, "-m", "bandit", "-f", "json", "-ll", "-q"]

    if recursive:
        cmd.extend(["-r", ".", "-x", excludes])
    else:
        cmd.extend(files)

    try:
        completed = subprocess.run(
            cmd,
            cwd=str(resolved_root),
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        print(f"[bandit] Failed to invoke bandit: {exc}", file=sys.stderr)
        return 1

    stdout_text = (completed.stdout or "").strip()
    stderr_text = (completed.stderr or "").strip()
    if not stdout_text:
        if completed.returncode == 0:
            print("[bandit] 0 unsuppressed Medium/High findings.")
            return 0
        print(
            f"[bandit] Bandit failed without JSON output (rc={completed.returncode}): {stderr_text}",
            file=sys.stderr,
        )
        return 1

    try:
        parsed = json.loads(stdout_text)
    except json.JSONDecodeError as exc:
        print(f"[bandit] Invalid JSON from bandit: {exc}", file=sys.stderr)
        if stderr_text:
            print(stderr_text, file=sys.stderr)
        return 1

    filtered = filter_bandit_payload(
        parsed,
        suppressions_path=suppressions_path,
        repo_root=resolved_root,
    )
    active = filtered["active"]
    suppressed = filtered["suppressed"]

    if suppressed:
        print(
            f"[bandit] Suppressed {len(suppressed)} dismissed alert(s) "
            "from security_suppressions.json."
        )

    if active:
        print(
            f"[bandit] Found {len(active)} unsuppressed Medium/High finding(s):",
            file=sys.stderr,
        )
        for item in active:
            print(
                f"  - [{item.get('severity')}] {item.get('issue_id')} "
                f"{item.get('target')}: {item.get('summary')}",
                file=sys.stderr,
            )
        return 1

    print("[bandit] 0 unsuppressed Medium/High findings.")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point for pre-commit and GitHub Actions security gate."""
    parser = argparse.ArgumentParser(
        description="Run Bandit SAST and filter shared dashboard suppressions."
    )
    parser.add_argument(
        "files",
        nargs="*",
        help="Optional Python file paths (used by pre-commit on staged files).",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="Scan the full repository recursively (used by CI).",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root directory.",
    )
    parser.add_argument(
        "--suppressions-file",
        type=Path,
        default=None,
        help="Override path to security_suppressions.json.",
    )
    parser.add_argument(
        "--excludes",
        default=DEFAULT_EXCLUDES,
        help="Comma-separated paths excluded during recursive scans.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    return run_bandit_with_suppressions(
        args.files,
        recursive=args.recursive,
        repo_root=args.repo_root,
        suppressions_path=args.suppressions_file,
        excludes=args.excludes,
    )


if __name__ == "__main__":
    raise SystemExit(main())
