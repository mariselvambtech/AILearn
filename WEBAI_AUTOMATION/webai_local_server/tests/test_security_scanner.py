"""Unit tests for the Unified Vulnerability Scanner plugin (`security_scanner.py`)."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from typing import Any, Dict, List
from unittest.mock import MagicMock

import pytest

from webai_dashboard import security_scanner

UNIFIED_KEYS = {
    "source",
    "severity",
    "target",
    "issue_id",
    "fix_available",
    "summary",
    "action_type",
    "tier",
}


def _assert_unified_schema(finding: Dict[str, Any]) -> None:
    """Assert that a finding adheres strictly to the 8-key unified schema."""
    assert set(finding.keys()) == UNIFIED_KEYS
    assert finding["severity"] in {"CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"}
    assert finding["action_type"] in {"upgrade_package", "patch_code", "rotate_secret"}


def _create_mock_repo(tmp_path: Path, include_worker: bool = True) -> Path:
    """Create minimal tier requirements files inside a temporary repo root."""
    rel_paths = [
        "webai_api_server/requirements.txt",
        "webai_local_server/webai_dashboard/requirements.txt",
        "webai_playwright_python/requirements.txt",
    ]
    if include_worker:
        rel_paths.append("worker/requirements.txt")

    for rel in rel_paths:
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("requests==2.31.0\n", encoding="utf-8")
    return tmp_path


def test_check_tool_availability_reports_available_and_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tool discovery should return structured status badges without raising."""
    fake_bins = {
        "pip-audit": "C:/venv/Scripts/pip-audit.exe",
        "trivy": "/usr/local/bin/trivy",
    }
    monkeypatch.setattr(
        security_scanner.shutil,
        "which",
        lambda tool: fake_bins.get(tool),
    )

    status = security_scanner.check_tool_availability()
    assert set(status.keys()) == {"pip-audit", "bandit", "trivy", "gitleaks"}
    assert status["pip-audit"]["status"] == "available"
    assert status["pip-audit"]["available"] is True
    assert status["pip-audit"]["path"] == fake_bins["pip-audit"]
    assert status["trivy"]["status"] == "available"
    assert status["bandit"]["status"] == "missing"
    assert status["bandit"]["available"] is False
    assert status["bandit"]["path"] is None
    assert status["gitleaks"]["status"] == "missing"


def test_resolve_tier_requirements_handles_optional_worker(tmp_path: Path) -> None:
    """Tier mapping includes worker only when present unless explicitly requested."""
    repo_no_worker = _create_mock_repo(tmp_path / "no_worker", include_worker=False)
    resolved_no_worker = security_scanner.resolve_tier_requirements(repo_root=repo_no_worker)
    assert set(resolved_no_worker.keys()) == {"api_server", "dashboard", "playwright_client"}
    assert resolved_no_worker["api_server"] == (
        repo_no_worker.resolve() / "webai_api_server/requirements.txt"
    )

    repo_with_worker = _create_mock_repo(tmp_path / "with_worker", include_worker=True)
    resolved_with_worker = security_scanner.resolve_tier_requirements(repo_root=repo_with_worker)
    assert set(resolved_with_worker.keys()) == {
        "api_server",
        "dashboard",
        "playwright_client",
        "worker",
    }


def test_normalize_pip_audit_findings_unified_schema() -> None:
    """pip-audit JSON output normalizes cleanly into the 8-key unified schema."""
    raw_payload = {
        "dependencies": [
            {
                "name": "requests",
                "version": "2.25.0",
                "vulns": [
                    {
                        "id": "GHSA-j8r2-6x86-q33q",
                        "fix_versions": ["2.31.0", "2.32.0"],
                        "aliases": ["CVE-2023-32681"],
                        "description": "Unintended leak of Proxy-Authorization header",
                        "severity": "moderate",
                    },
                    {
                        "id": "GHSA-no-fix",
                        "fix_versions": [],
                        "description": "No fix yet",
                    },
                ],
            },
            {"name": "pytest", "version": "8.0.0", "vulns": []},
        ]
    }

    findings = security_scanner.normalize_pip_audit_findings(raw_payload, tier="dashboard")
    assert len(findings) == 2
    for item in findings:
        _assert_unified_schema(item)

    first, second = findings
    assert first == {
        "source": "pip-audit",
        "severity": "MEDIUM",
        "target": "requests==2.25.0",
        "issue_id": "GHSA-j8r2-6x86-q33q",
        "fix_available": "2.31.0",
        "summary": "Unintended leak of Proxy-Authorization header",
        "action_type": "upgrade_package",
        "tier": "dashboard",
    }
    assert second["severity"] == "UNKNOWN"
    assert second["fix_available"] is None
    assert second["tier"] == "dashboard"


def test_normalize_bandit_findings_unified_schema() -> None:
    """Bandit JSON output normalizes into patch_code findings with inferred tier."""
    raw_payload = {
        "errors": [],
        "results": [
            {
                "filename": "webai_api_server/routes.py",
                "line_number": 42,
                "issue_severity": "HIGH",
                "issue_text": "subprocess call with shell=True identified.",
                "test_id": "B602",
                "test_name": "subprocess_popen_with_shell_equals_true",
            },
            {
                "filename": "scripts/helper.py",
                "line_number": 10,
                "issue_severity": "UNDEFINED",
                "issue_text": "Possible issue",
                "test_id": "B101",
            },
        ],
    }

    findings = security_scanner.normalize_bandit_findings(raw_payload)
    assert len(findings) == 2
    for item in findings:
        _assert_unified_schema(item)

    assert findings[0] == {
        "source": "bandit",
        "severity": "HIGH",
        "target": "webai_api_server/routes.py:42",
        "issue_id": "B602",
        "fix_available": None,
        "summary": "subprocess call with shell=True identified.",
        "action_type": "patch_code",
        "tier": "api_server",
    }
    assert findings[1]["severity"] == "UNKNOWN"
    assert findings[1]["tier"] == "codebase"


def test_normalize_trivy_findings_all_action_types() -> None:
    """Trivy Vulnerabilities, Misconfigurations, and Secrets normalize properly."""
    raw_payload = {
        "Results": [
            {
                "Target": "webai_playwright_python/requirements.txt",
                "Vulnerabilities": [
                    {
                        "VulnerabilityID": "CVE-2024-0001",
                        "PkgName": "urllib3",
                        "InstalledVersion": "1.26.5",
                        "FixedVersion": "1.26.18, 2.0.7",
                        "Severity": "CRITICAL",
                        "Title": "Cookie leak across redirects",
                    }
                ],
                "Misconfigurations": [
                    {
                        "ID": "DS002",
                        "Severity": "MEDIUM",
                        "Title": "Container runs as root",
                    }
                ],
                "Secrets": [
                    {
                        "RuleID": "generic-api-key",
                        "Severity": "HIGH",
                        "Title": "Hardcoded API key",
                        "StartLine": 19,
                    }
                ],
            }
        ]
    }

    findings = security_scanner.normalize_trivy_findings(raw_payload)
    assert len(findings) == 3
    for item in findings:
        _assert_unified_schema(item)

    vuln, misconf, secret = findings
    assert vuln == {
        "source": "trivy",
        "severity": "CRITICAL",
        "target": "urllib3==1.26.5",
        "issue_id": "CVE-2024-0001",
        "fix_available": "1.26.18",
        "summary": "Cookie leak across redirects",
        "action_type": "upgrade_package",
        "tier": "playwright_client",
    }
    assert misconf["action_type"] == "patch_code"
    assert misconf["fix_available"] is None
    assert misconf["target"] == "webai_playwright_python/requirements.txt"
    assert secret["action_type"] == "rotate_secret"
    assert secret["target"] == "webai_playwright_python/requirements.txt:19"


def test_sort_findings_by_severity_deterministic() -> None:
    """Findings sort CRITICAL > HIGH > MEDIUM > LOW > UNKNOWN and tie-break deterministically."""
    unsorted: List[Dict[str, Any]] = [
        {"source": "trivy", "severity": "LOW", "tier": "dashboard", "target": "b", "issue_id": "2"},
        {"source": "bandit", "severity": "UNKNOWN", "tier": "codebase", "target": "a", "issue_id": "1"},
        {"source": "trivy", "severity": "HIGH", "tier": "worker", "target": "z", "issue_id": "9"},
        {"source": "pip-audit", "severity": "HIGH", "tier": "api_server", "target": "a", "issue_id": "1"},
        {"source": "trivy", "severity": "CRITICAL", "tier": "dashboard", "target": "pkg", "issue_id": "CVE-1"},
        {"source": "bandit", "severity": "MEDIUM", "tier": "dashboard", "target": "c", "issue_id": "B105"},
    ]
    original_copy = list(unsorted)

    sorted_items = security_scanner.sort_findings_by_severity(unsorted)
    assert unsorted == original_copy  # Must not mutate input
    assert [item["severity"] for item in sorted_items] == [
        "CRITICAL",
        "HIGH",
        "HIGH",
        "MEDIUM",
        "LOW",
        "UNKNOWN",
    ]
    # Deterministic tie-break: pip-audit < trivy for HIGH
    assert sorted_items[1]["source"] == "pip-audit"
    assert sorted_items[2]["source"] == "trivy"


def test_get_trivy_db_metadata_fresh_stale_missing_and_corrupt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Trivy metadata inspection handles fresh, available, missing, and corrupt states."""
    fresh_dir = tmp_path / "fresh_cache"
    (fresh_dir / "db").mkdir(parents=True)
    fresh_ts = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat().replace("+00:00", "Z")
    (fresh_dir / "db" / "metadata.json").write_text(
        json.dumps({"Version": 2, "DownloadedAt": fresh_ts}),
        encoding="utf-8",
    )
    fresh_meta = security_scanner.get_trivy_db_metadata(cache_dir=fresh_dir)
    assert fresh_meta["available"] is True
    assert fresh_meta["status"] == "fresh"
    assert fresh_meta["db_updated_at"] == fresh_ts

    stale_dir = tmp_path / "stale_cache"
    (stale_dir / "db").mkdir(parents=True)
    stale_ts = "2024-01-15T10:20:30.123456789Z"
    (stale_dir / "db" / "metadata.json").write_text(
        json.dumps({"Version": 2, "DownloadedAt": stale_ts}),
        encoding="utf-8",
    )
    monkeypatch.setenv("TRIVY_CACHE_DIR", str(stale_dir))
    stale_meta = security_scanner.get_trivy_db_metadata()
    assert stale_meta["available"] is True
    assert stale_meta["status"] == "available"
    assert stale_meta["db_updated_at"] == stale_ts

    corrupt_dir = tmp_path / "corrupt_cache"
    (corrupt_dir / "db").mkdir(parents=True)
    (corrupt_dir / "db" / "metadata.json").write_text("{not-valid-json", encoding="utf-8")
    corrupt_meta = security_scanner.get_trivy_db_metadata(cache_dir=corrupt_dir)
    assert corrupt_meta["available"] is False
    assert corrupt_meta["status"] == "unavailable"
    assert corrupt_meta["db_updated_at"] is None

    missing_meta = security_scanner.get_trivy_db_metadata(cache_dir=tmp_path / "does_not_exist")
    assert missing_meta["available"] is False
    assert missing_meta["status"] == "unavailable"
    assert missing_meta["db_updated_at"] is None


def test_subprocess_runners_commands_corrupt_json_and_timeout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Subprocess runners invoke expected flags and degrade cleanly on errors/timeouts."""
    req_file = tmp_path / "requirements.txt"
    req_file.write_text("requests==2.25.0\n", encoding="utf-8")

    # 1. pip-audit fallback to python_exe -m pip_audit when binary missing
    monkeypatch.setattr(security_scanner.shutil, "which", lambda tool: None)
    mock_run = MagicMock(
        return_value=SimpleNamespace(
            returncode=1,
            stdout=json.dumps(
                {
                    "dependencies": [
                        {
                            "name": "requests",
                            "version": "2.25.0",
                            "vulns": [{"id": "CVE-2023-32681", "fix_versions": ["2.31.0"]}],
                        }
                    ]
                }
            ),
            stderr="",
        )
    )
    monkeypatch.setattr(security_scanner.subprocess, "run", mock_run)

    findings, meta = security_scanner.run_pip_audit("api_server", req_file, python_exe="python3")
    assert len(findings) == 1
    assert meta["status"] == "ok"
    called_cmd = mock_run.call_args.args[0]
    assert called_cmd == ["python3", "-m", "pip_audit", "--format=json", "-r", str(req_file)]

    # 2. Corrupt JSON stdout from bandit (also verify -ll, -q, and os.walk dir pruning)
    monkeypatch.setattr(security_scanner.shutil, "which", lambda tool: f"/bin/{tool}")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    for pruned_rel in (
        ".venv/lib/site.py",
        "webai_api_server/venv/lib/site.py",
        "webai_local_server/.venv/lib/site.py",
        "webai_playwright_python/.venv/lib/site.py",
        ".git/hooks/pre.py",
        "node_modules/pkg/index.py",
        "src/__pycache__/app.cpython-312.py",
    ):
        pruned_file = tmp_path / pruned_rel
        pruned_file.parent.mkdir(parents=True, exist_ok=True)
        pruned_file.write_text("print('ignored')\n", encoding="utf-8")

    bandit_mock_run = MagicMock(
        return_value=SimpleNamespace(returncode=0, stdout="NOT JSON {{{", stderr="")
    )
    monkeypatch.setattr(
        security_scanner.subprocess,
        "run",
        bandit_mock_run,
    )
    bandit_findings, bandit_meta = security_scanner.run_bandit(tmp_path)
    assert bandit_findings == []
    assert bandit_meta["status"] == "error"
    assert bandit_meta["files_scanned"] == 1
    assert "invalid JSON" in str(bandit_meta["error"])
    bandit_cmd = bandit_mock_run.call_args.args[0]
    assert bandit_cmd[:5] == ["/bin/bandit", "-f", "json", "-ll", "-q"]
    assert bandit_cmd[5:] == [str(Path("src") / "app.py")]
    assert bandit_mock_run.call_args.kwargs.get("cwd") == str(tmp_path)

    # 3. Subprocess timeout from trivy
    def _raise_timeout(*args: Any, **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd="trivy", timeout=5)

    monkeypatch.setattr(security_scanner.subprocess, "run", _raise_timeout)
    trivy_findings, trivy_meta = security_scanner.run_trivy_fs(tmp_path, timeout=5)
    assert trivy_findings == []
    assert trivy_meta["status"] == "timeout"
    assert "timed out" in str(trivy_meta["error"])


def test_run_security_scan_orchestration_and_graceful_degradation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Orchestrator aggregates findings, summarizes severities, and degrades cleanly."""
    repo_root = _create_mock_repo(tmp_path / "repo", include_worker=False)
    cache_dir = tmp_path / "trivy_cache"
    (cache_dir / "db").mkdir(parents=True)
    ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    (cache_dir / "db" / "metadata.json").write_text(
        json.dumps({"DownloadedAt": ts}),
        encoding="utf-8",
    )
    monkeypatch.setenv("TRIVY_CACHE_DIR", str(cache_dir))

    # Case A: All tools missing -> graceful degradation with warnings
    monkeypatch.setattr(security_scanner.shutil, "which", lambda tool: None)
    degraded = security_scanner.run_security_scan(repo_root=repo_root)
    assert degraded["total_findings"] == 0
    assert degraded["has_blocking_cves"] is False
    assert degraded["db_updated_at"] == ts
    assert degraded["trivy_db"]["status"] == "fresh"
    assert len(degraded["warnings"]) == 3
    assert degraded["summary"] == {
        "CRITICAL": 0,
        "HIGH": 0,
        "MEDIUM": 0,
        "LOW": 0,
        "UNKNOWN": 0,
    }

    # Case B: Tools available; pip-audit returns finding, bandit returns finding, trivy emits corrupt JSON
    monkeypatch.setattr(security_scanner.shutil, "which", lambda tool: f"/usr/bin/{tool}")

    def _fake_run(cmd: List[str], **kwargs: Any) -> SimpleNamespace:
        exe = Path(cmd[0]).name
        if exe == "pip-audit":
            return SimpleNamespace(
                returncode=1,
                stdout=json.dumps(
                    {
                        "dependencies": [
                            {
                                "name": "fastapi",
                                "version": "0.100.0",
                                "vulns": [
                                    {
                                        "id": "CVE-2024-9999",
                                        "severity": "HIGH",
                                        "fix_versions": ["0.115.0"],
                                        "description": "ReDoS in form parser",
                                    }
                                ],
                            }
                        ]
                    }
                ),
                stderr="",
            )
        if exe == "bandit":
            return SimpleNamespace(
                returncode=1,
                stdout=json.dumps(
                    {
                        "results": [
                            {
                                "filename": "webai_local_server/webai_dashboard/app.py",
                                "line_number": 12,
                                "issue_severity": "LOW",
                                "issue_text": "Use of assert detected.",
                                "test_id": "B101",
                            }
                        ]
                    }
                ),
                stderr="",
            )
        return SimpleNamespace(returncode=2, stdout="corrupt-trivy-stdout", stderr="db error")

    monkeypatch.setattr(security_scanner.subprocess, "run", _fake_run)

    report = security_scanner.run_security_scan(repo_root=repo_root, tiers=["dashboard"])
    assert report["tiers_scanned"] == ["dashboard"]
    assert report["total_findings"] == 2
    assert report["has_blocking_cves"] is True
    assert report["summary"]["HIGH"] == 1
    assert report["summary"]["LOW"] == 1
    assert report["findings"][0]["severity"] == "HIGH"
    assert report["findings"][1]["severity"] == "LOW"
    assert "trivy" in report["errors"]
    assert any("trivy" in w for w in report["warnings"])
    assert report["scanned_at"]


def test_suppression_store_reason_validation_and_crud(tmp_path: Path) -> None:
    """Validate load/save/remove suppressions, GitHub reason sets, and comment rules."""
    store_path = tmp_path / "security_suppressions.json"

    # Missing file degrades cleanly to []
    assert security_scanner.load_suppressions(suppressions_path=store_path) == []

    # Invalid reason for bandit rejected
    with pytest.raises(security_scanner.SuppressionValidationError):
        security_scanner.save_suppression(
            source="bandit",
            issue_id="B104",
            target="webai_local_server/webai_dashboard/dashboard_server.py:618",
            reason="tolerable_risk",
            suppressions_path=store_path,
        )

    # mitigated & tolerable_risk require non-empty comment
    with pytest.raises(security_scanner.SuppressionValidationError):
        security_scanner.save_suppression(
            source="bandit",
            issue_id="B104",
            target="webai_local_server/webai_dashboard/dashboard_server.py:618",
            reason="mitigated",
            comment="   ",
            suppressions_path=store_path,
        )
    with pytest.raises(security_scanner.SuppressionValidationError):
        security_scanner.save_suppression(
            source="pip-audit",
            issue_id="CVE-2024-9999",
            target="fastapi==0.100.0",
            reason="tolerable_risk",
            comment="",
            suppressions_path=store_path,
        )

    # Valid saves (Bandit + CVE)
    bandit_entry = security_scanner.save_suppression(
        source="bandit",
        issue_id="B104",
        target="./webai_local_server\\webai_dashboard\\dashboard_server.py:618",
        tier="dashboard",
        reason="false_positive",
        comment="Host string normalization.",
        dismissed_by="ADMIN",
        suppressions_path=store_path,
    )
    assert bandit_entry["target"] == "webai_local_server/webai_dashboard/dashboard_server.py:618"
    assert bandit_entry["id"].startswith("sup-")

    cve_entry = security_scanner.save_suppression(
        source="pip-audit",
        issue_id="CVE-2024-9999",
        target="fastapi==0.100.0",
        tier="dashboard",
        reason="tolerable_risk",
        comment="Internal-only endpoint.",
        dismissed_by="ADMIN",
        suppressions_path=store_path,
    )
    assert len(security_scanner.load_suppressions(suppressions_path=store_path)) == 2

    # Updating same (source, issue_id, target) updates in place instead of duplicating
    updated = security_scanner.save_suppression(
        source="bandit",
        issue_id="B104",
        target="webai_local_server/webai_dashboard/dashboard_server.py:618",
        reason="mitigated",
        comment="Normalized locally to 127.0.0.1.",
        suppressions_path=store_path,
    )
    assert updated["id"] == bandit_entry["id"]
    assert updated["reason"] == "mitigated"
    assert len(security_scanner.load_suppressions(suppressions_path=store_path)) == 2

    # Remove & missing-ID error
    removed = security_scanner.remove_suppression(cve_entry["id"], suppressions_path=store_path)
    assert removed["issue_id"] == "CVE-2024-9999"
    assert len(security_scanner.load_suppressions(suppressions_path=store_path)) == 1
    with pytest.raises(security_scanner.SuppressionNotFoundError):
        security_scanner.remove_suppression("sup-does-not-exist", suppressions_path=store_path)


def test_run_security_scan_excludes_suppressed_from_blocking_and_counts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Suppressed findings are annotated and excluded from has_blocking_cves and active summary."""
    repo_root = _create_mock_repo(tmp_path / "repo", include_worker=False)
    sup_path = repo_root / "webai_local_server" / "webai_dashboard" / "security_suppressions.json"
    sup_path.parent.mkdir(parents=True, exist_ok=True)
    security_scanner.save_suppression(
        source="pip-audit",
        issue_id="CVE-2024-9999",
        target="fastapi==0.100.0",
        tier="dashboard",
        reason="not_used",
        comment="Affected code path unused.",
        suppressions_path=sup_path,
        repo_root=repo_root,
    )
    security_scanner.save_suppression(
        source="bandit",
        issue_id="B310",
        target="webai_local_server/webai_dashboard/upgrade_checker.py:199",
        tier="dashboard",
        reason="false_positive",
        suppressions_path=sup_path,
        repo_root=repo_root,
    )

    monkeypatch.setattr(security_scanner.shutil, "which", lambda tool: f"/usr/bin/{tool}" if tool in {"pip-audit", "bandit"} else None)

    abs_bandit_file = str(repo_root / "webai_local_server" / "webai_dashboard" / "upgrade_checker.py")

    def _fake_run(cmd: List[str], **kwargs: Any) -> SimpleNamespace:
        exe = Path(cmd[0]).name
        if exe == "pip-audit":
            return SimpleNamespace(
                returncode=1,
                stdout=json.dumps(
                    {
                        "dependencies": [
                            {
                                "name": "fastapi",
                                "version": "0.100.0",
                                "vulns": [{"id": "CVE-2024-9999", "severity": "CRITICAL", "fix_versions": ["0.115.0"]}],
                            }
                        ]
                    }
                ),
                stderr="",
            )
        return SimpleNamespace(
            returncode=1,
            stdout=json.dumps(
                {
                    "results": [
                        {
                            "filename": abs_bandit_file,
                            "line_number": 199,
                            "issue_severity": "MEDIUM",
                            "issue_text": "Audit url open.",
                            "test_id": "B310",
                        },
                        {
                            "filename": "webai_local_server/webai_dashboard/other.py",
                            "line_number": 10,
                            "issue_severity": "LOW",
                            "issue_text": "Assert used.",
                            "test_id": "B101",
                        },
                    ]
                }
            ),
            stderr="",
        )

    monkeypatch.setattr(security_scanner.subprocess, "run", _fake_run)
    report = security_scanner.run_security_scan(repo_root=repo_root, tiers=["dashboard"])

    assert report["total_findings"] == 1
    assert report["suppressed_count"] == 2
    assert len(report["suppressed_findings"]) == 2
    assert report["has_blocking_cves"] is False
    assert report["summary"] == {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 1, "UNKNOWN": 0}
    sup_ids = {f["issue_id"] for f in report["suppressed_findings"]}
    assert sup_ids == {"CVE-2024-9999", "B310"}
    assert all(f["suppressed"] is True and f["suppression"] is not None for f in report["suppressed_findings"])


def test_check_bandit_with_suppressions_wrapper_filters_ci_and_precommit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Suppression-aware Bandit wrapper exits 0 when all findings are suppressed and 1 otherwise."""
    import sys

    scripts_dir = Path(__file__).resolve().parents[2] / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import check_bandit_with_suppressions as wrapper  # noqa: E402

    sup_path = tmp_path / "suppressions.json"
    security_scanner.save_suppression(
        source="bandit",
        issue_id="B104",
        target="webai_local_server/webai_dashboard/dashboard_server.py:618",
        reason="false_positive",
        suppressions_path=sup_path,
        repo_root=tmp_path,
    )

    monkeypatch.setattr(wrapper.shutil, "which", lambda _tool: "/usr/bin/bandit")

    # Case 1: Only suppressed finding -> exit 0
    monkeypatch.setattr(
        wrapper.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=1,
            stdout=json.dumps(
                {
                    "results": [
                        {
                            "filename": "./webai_local_server/webai_dashboard/dashboard_server.py",
                            "line_number": 618,
                            "issue_severity": "MEDIUM",
                            "issue_text": "Possible binding to all interfaces.",
                            "test_id": "B104",
                        }
                    ]
                }
            ),
            stderr="",
        ),
    )
    rc_clean = wrapper.run_bandit_with_suppressions(
        [],
        recursive=True,
        repo_root=tmp_path,
        suppressions_path=sup_path,
    )
    assert rc_clean == 0

    # Case 2: Unsuppressed finding remains -> exit 1
    monkeypatch.setattr(
        wrapper.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=1,
            stdout=json.dumps(
                {
                    "results": [
                        {
                            "filename": "webai_local_server/webai_dashboard/new_file.py",
                            "line_number": 42,
                            "issue_severity": "HIGH",
                            "issue_text": "Use of shell=True.",
                            "test_id": "B602",
                        }
                    ]
                }
            ),
            stderr="",
        ),
    )
    rc_blocked = wrapper.run_bandit_with_suppressions(
        ["webai_local_server/webai_dashboard/new_file.py"],
        recursive=False,
        repo_root=tmp_path,
        suppressions_path=sup_path,
    )
    assert rc_blocked == 1

    # Verify default repo suppressions store loads the 6 pre-seeded Bandit entries cleanly
    seeded = security_scanner.load_suppressions()
    assert len(seeded) >= 6
    assert any(item["issue_id"] == "B104" and item["target"].endswith("dashboard_server.py:618") for item in seeded)
    assert any(item["issue_id"] == "B310" and item["target"].endswith("test_golden_baseline.py:230") for item in seeded)
