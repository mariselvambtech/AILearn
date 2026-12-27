"""Unit tests for the 5-Gate Upgrade Checker & Sandbox plugin (`upgrade_checker.py`)."""

from __future__ import annotations

import io
import json
from pathlib import Path
import subprocess
from typing import Any, Dict, List
import urllib.error

import pytest

from webai_dashboard import upgrade_checker


def _make_mock_repo(
    tmp_path: Path,
    *,
    include_worker: bool = False,
    with_git_dir: bool = False,
) -> Path:
    """Create a minimal multi-tier repository tree inside `tmp_path`."""
    tiers = {
        "webai_api_server/requirements.txt": "fastapi==0.109.0\n",
        "webai_local_server/webai_dashboard/requirements.txt": (
            "fastapi>=0.100.0\nrequests==2.31.0\nPyYAML==6.0.1\n"
        ),
        "webai_playwright_python/requirements.txt": "playwright==1.42.0\n",
    }
    if include_worker:
        tiers["worker/requirements.txt"] = "httpx==0.27.0\n"

    for rel, content in tiers.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    app_js = tmp_path / "webai_local_server" / "webai_dashboard" / "static" / "app.js"
    app_js.parent.mkdir(parents=True, exist_ok=True)
    app_js.write_text("console.log('ok');\n", encoding="utf-8")

    golden_test = tmp_path / "webai_playwright_python" / "tests" / "test_golden_baseline.py"
    golden_test.parent.mkdir(parents=True, exist_ok=True)
    golden_test.write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    tests_dir = tmp_path / "webai_local_server" / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)

    if with_git_dir:
        (tmp_path / ".git").mkdir(exist_ok=True)

    return tmp_path


class _FakeHTTPResponse:
    """Minimal context-manager HTTP response stub for mocked PyPI lookups."""

    def __init__(self, payload: Dict[str, Any]) -> None:
        self._buf = io.BytesIO(json.dumps(payload).encode("utf-8"))

    def read(self) -> bytes:
        """Return encoded JSON bytes."""
        return self._buf.read()

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None


def test_scan_available_upgrades_mocked_pypi_and_runtimes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify runtime detection, tier requirement scanning, and PyPI comparison."""
    repo = _make_mock_repo(tmp_path, include_worker=True)

    installed_map = {
        "fastapi": "0.109.0",
        "requests": "2.31.0",
        "pyyaml": "6.0.1",
        "playwright": "1.42.0",
        "httpx": "0.27.0",
    }
    pypi_map = {
        "fastapi": "0.115.0",
        "requests": "2.31.0",
        "pyyaml": "6.0.2",
        "playwright": "1.49.0",
        "httpx": "0.27.0",
    }

    def fake_version(pkg: str) -> str:
        key = pkg.lower().replace("_", "-")
        if key in installed_map:
            return installed_map[key]
        raise upgrade_checker.importlib.metadata.PackageNotFoundError(pkg)

    monkeypatch.setattr(upgrade_checker.importlib.metadata, "version", fake_version)
    monkeypatch.setattr(upgrade_checker, "_collect_pip_installed_versions", lambda: {})

    def fake_urlopen(req: Any, timeout: float = 3.0) -> _FakeHTTPResponse:
        url = getattr(req, "full_url", str(req))
        pkg_slug = url.rstrip("/").split("/")[-2]
        return _FakeHTTPResponse({"info": {"version": pypi_map.get(pkg_slug, "1.0.0")}})

    monkeypatch.setattr(upgrade_checker.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        upgrade_checker.shutil,
        "which",
        lambda tool: f"C:/tools/{tool}.exe" if tool in {"node", "git", "uv"} else None,
    )
    monkeypatch.setattr(
        upgrade_checker.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args[0], returncode=0, stdout="v20.11.1\n", stderr=""
        ),
    )

    result = upgrade_checker.scan_available_upgrades(repo_root=repo, check_pypi=True)
    assert set(result.keys()) >= {"runtimes", "packages", "tool_status", "scanned_at"}

    runtimes_by_name = {item["name"]: item for item in result["runtimes"]}
    assert set(runtimes_by_name.keys()) == {"python", "node", "playwright"}
    assert runtimes_by_name["node"]["current_version"] == "20.11.1"
    assert runtimes_by_name["playwright"]["current_version"] == "1.42.0"
    assert runtimes_by_name["playwright"]["latest_version"] == "1.49.0"
    assert runtimes_by_name["playwright"]["update_available"] is True
    assert runtimes_by_name["playwright"]["specifier"] == "==1.42.0"

    pkgs_by_tier_name = {(p["tier"], p["name"]): p for p in result["packages"]}
    assert pkgs_by_tier_name[("dashboard", "requests")]["update_available"] is False
    assert pkgs_by_tier_name[("dashboard", "PyYAML")]["update_available"] is True
    assert pkgs_by_tier_name[("worker", "httpx")]["current_version"] == "0.27.0"
    assert result["tool_status"]["node"]["available"] is True
    assert result["tool_status"]["uv"]["available"] is True


def test_scan_available_upgrades_offline_and_missing_tools_graceful(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify scan degrades gracefully when offline and when node/uv/pip-audit are absent."""
    repo = _make_mock_repo(tmp_path, include_worker=False)

    monkeypatch.setattr(upgrade_checker.shutil, "which", lambda tool: None)
    monkeypatch.setattr(upgrade_checker, "_collect_pip_installed_versions", lambda: {})

    def raise_offline(*args: Any, **kwargs: Any) -> None:
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(upgrade_checker.urllib.request, "urlopen", raise_offline)

    result = upgrade_checker.scan_available_upgrades(repo_root=repo, check_pypi=True)
    assert len(result["runtimes"]) == 3
    node_item = next(r for r in result["runtimes"] if r["name"] == "node")
    assert node_item["current_version"] is None
    assert all(pkg["latest_version"] is None for pkg in result["packages"])
    assert all(pkg["update_available"] is False for pkg in result["packages"])
    assert result["tool_status"]["node"]["available"] is False
    assert result["tool_status"]["uv"]["available"] is False
    assert len(result["warnings"]) >= 1


def test_build_impact_map_ast_aliases_skip_dirs_and_graphify(tmp_path: Path) -> None:
    """Verify AST import scanning, alias mapping, dir exclusions, and graph enrichment."""
    repo = _make_mock_repo(tmp_path)

    src_yaml = repo / "webai_local_server" / "config_loader.py"
    src_yaml.write_text("import yaml\nfrom yaml import safe_load\n", encoding="utf-8")

    test_yaml = repo / "webai_local_server" / "tests" / "test_config_loader.py"
    test_yaml.write_text("import yaml\n", encoding="utf-8")

    src_gcs = repo / "webai_local_server" / "gcs_helper.py"
    src_gcs.write_text("from google.cloud import storage\n", encoding="utf-8")

    src_pillow = repo / "webai_local_server" / "img_helper.py"
    src_pillow.write_text("from PIL import Image\n", encoding="utf-8")

    # Files in skipped directories must never appear in impact map
    ignored_venv = repo / ".venv" / "lib" / "site_yaml.py"
    ignored_venv.parent.mkdir(parents=True, exist_ok=True)
    ignored_venv.write_text("import yaml\n", encoding="utf-8")

    ignored_nm = repo / "node_modules" / "pkg" / "mod.py"
    ignored_nm.parent.mkdir(parents=True, exist_ok=True)
    ignored_nm.write_text("import yaml\n", encoding="utf-8")

    graph_file = repo / "graphify-out" / "graph.json"
    graph_file.parent.mkdir(parents=True, exist_ok=True)
    graph_file.write_text(
        json.dumps(
            {
                "nodes": [
                    {
                        "id": "node_cfg",
                        "label": "load_config",
                        "source_file": "webai_local_server/config_loader.py",
                        "source_location": "L1",
                        "community_name": "config",
                    },
                    {
                        "id": "node_unrelated",
                        "label": "other",
                        "source_file": "webai_local_server/other.py",
                    },
                ],
                "links": [
                    {"source": "node_cfg", "target": "node_unrelated", "relation": "calls"}
                ],
            }
        ),
        encoding="utf-8",
    )

    impact_yaml = upgrade_checker.build_impact_map(repo, "PyYAML")
    assert impact_yaml["target"] == "PyYAML"
    assert "yaml" in impact_yaml["module_names"]
    assert [f["path"] for f in impact_yaml["affected_files"]] == [
        "webai_local_server/config_loader.py"
    ]
    assert [t["path"] for t in impact_yaml["affected_tests"]] == [
        "webai_local_server/tests/test_config_loader.py"
    ]
    assert impact_yaml["total_impacts"] == 2
    assert len(impact_yaml["graph_nodes"]) == 1
    assert impact_yaml["graph_nodes"][0]["id"] == "node_cfg"
    assert impact_yaml["graph_nodes"][0]["related_edges"] == 1

    impact_gcs = upgrade_checker.build_impact_map(repo, "google-cloud-storage")
    assert [f["path"] for f in impact_gcs["affected_files"]] == [
        "webai_local_server/gcs_helper.py"
    ]

    impact_pillow = upgrade_checker.build_impact_map(repo, "pillow")
    assert [f["path"] for f in impact_pillow["affected_files"]] == [
        "webai_local_server/img_helper.py"
    ]


def test_run_upgrade_sandbox_all_5_gates_green_and_approve_without_commit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When Gates 1-4 pass, Gate 5 is skipped and approve_upgrade updates branch without commit."""
    repo = _make_mock_repo(tmp_path, with_git_dir=True)
    src = repo / "webai_local_server" / "helper.py"
    src.write_text("import requests\n", encoding="utf-8")

    git_calls: List[List[str]] = []

    def fake_run_cmd(cmd: List[str], cwd: Any = None, timeout: int = 120) -> subprocess.CompletedProcess[str]:
        if cmd[0].endswith("git") or Path(cmd[0]).name.startswith("git"):
            git_calls.append(cmd)
            if "worktree" in cmd and "add" in cmd:
                wt_dir = Path(cmd[cmd.index("add") + 2])
                upgrade_checker._copy_workspace_fallback(repo, wt_dir)
            return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        if "venv" in cmd:
            return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="10 passed\n", stderr="")

    monkeypatch.setattr(upgrade_checker, "_run_cmd", fake_run_cmd)
    monkeypatch.setattr(
        upgrade_checker.shutil,
        "which",
        lambda tool: f"C:/bin/{tool}.exe" if tool in {"git", "uv", "node"} else None,
    )
    monkeypatch.setattr(
        upgrade_checker.security_scanner,
        "run_security_scan",
        lambda **kwargs: {
            "findings": [],
            "summary": {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0},
            "has_blocking_cves": False,
            "warnings": [],
        },
    )

    baseline = {
        "gate3_pytest": {"failed": 0, "failed_tests": []},
        "aria_snapshot_hash": "a" * 64,
    }
    res = upgrade_checker.run_upgrade_sandbox(
        target="requests",
        target_version="2.32.3",
        tier="dashboard",
        repo_root=repo,
        baseline=baseline,
        dry_run=False,
    )

    assert res["all_gates_green"] is True
    assert res["can_approve"] is True
    assert res["status"] == "passed"
    assert res["triage_payload"] is None
    assert res["gates"]["gate1_static_import"]["passed"] is True
    assert res["gates"]["gate2_security_scan"]["passed"] is True
    assert res["gates"]["gate3_pytest_diff"]["passed"] is True
    assert res["gates"]["gate4_golden_e2e"]["passed"] is True
    assert res["gates"]["gate5_ai_triage"]["status"] == "skipped"
    assert res["gates"]["gate5_ai_triage"]["needed"] is False
    assert res["gates"]["gate5_ai_triage"]["prompt_payload"] is None

    # Approve upgrade -> creates branch & updates requirements.txt, never runs git commit
    approval = upgrade_checker.approve_upgrade(res["run_id"], repo_root=repo)
    assert approval["approved"] is True
    assert approval["branch_name"] == "upgrade/requests-2.32.3"
    assert approval["updated_files"] == ["webai_local_server/webai_dashboard/requirements.txt"]

    updated_req = (
        repo / "webai_local_server" / "webai_dashboard" / "requirements.txt"
    ).read_text(encoding="utf-8")
    assert "requests==2.32.3" in updated_req

    assert any("checkout" in call and "-B" in call for call in git_calls)
    assert not any("commit" in call for call in git_calls)


def test_gate2_cve_blocks_upgrade_and_triggers_gate5_triage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """New CVE in security scan fails Gate 2, surfaces fix_available, and blocks approval."""
    repo = _make_mock_repo(tmp_path)
    src = repo / "webai_local_server" / "client.py"
    src.write_text("import requests\nprint(requests.__name__)\n", encoding="utf-8")

    monkeypatch.setattr(
        upgrade_checker.security_scanner,
        "run_security_scan",
        lambda **kwargs: {
            "findings": [
                {
                    "source": "pip-audit",
                    "severity": "HIGH",
                    "target": "requests==2.31.0",
                    "issue_id": "CVE-2024-99999",
                    "fix_available": "2.32.4",
                    "summary": "Header smuggling vulnerability",
                    "action_type": "upgrade_package",
                    "tier": "dashboard",
                }
            ],
            "summary": {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0},
            "has_blocking_cves": True,
            "warnings": [],
        },
    )

    res = upgrade_checker.run_upgrade_sandbox(
        target="requests",
        target_version="2.31.0",
        tier="dashboard",
        repo_root=repo,
        baseline={"findings": []},
        dry_run=True,
    )

    assert res["all_gates_green"] is False
    assert res["can_approve"] is False
    assert res["status"] == "blocked"

    gate2 = res["gates"]["gate2_security_scan"]
    assert gate2["passed"] is False
    assert gate2["details"]["new_cve_count"] == 1
    assert gate2["details"]["fix_suggestions"][0]["fix_available"] == "2.32.4"

    gate5 = res["gates"]["gate5_ai_triage"]
    assert gate5["status"] == "ready"
    assert gate5["needed"] is True
    assert gate5["passed"] is False
    assert "gate2_security_scan" in gate5["prompt_payload"]["failing_gates"]
    assert len(gate5["prompt_payload"]["affected_snippets"]) == 1

    with pytest.raises(upgrade_checker.UpgradeGateBlockedError):
        upgrade_checker.approve_upgrade(res["run_id"], repo_root=repo)


def test_gate1_gate3_gate4_failures_trigger_gate5_triage_and_lock_approve(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gate 1, Gate 3, and Gate 4 failures each populate Gate 5 triage and block approval."""
    repo = _make_mock_repo(tmp_path)
    src = repo / "webai_local_server" / "worker_mod.py"
    src.write_text("import yaml\n", encoding="utf-8")

    monkeypatch.setattr(upgrade_checker.shutil, "which", lambda tool: None)
    monkeypatch.setattr(
        upgrade_checker.security_scanner,
        "run_security_scan",
        lambda **kwargs: {
            "findings": [],
            "summary": {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0},
            "has_blocking_cves": False,
            "warnings": [],
        },
    )

    def failing_run_cmd(
        cmd: List[str], cwd: Any = None, timeout: int = 120
    ) -> subprocess.CompletedProcess[str]:
        joined = " ".join(cmd)
        if "compileall" in joined:
            return subprocess.CompletedProcess(
                args=cmd, returncode=1, stdout="", stderr="SyntaxError: invalid syntax"
            )
        if "test_golden_baseline.py" in joined:
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=1,
                stdout=f"FAILED test_golden_site_playwright_e2e hash={'b' * 64}\n",
                stderr="AssertionError: ARIA drift",
            )
        if "pytest" in joined:
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=1,
                stdout="FAILED webai_local_server/tests/test_sample.py::test_reg\n1 failed\n",
                stderr="",
            )
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(upgrade_checker, "_run_cmd", failing_run_cmd)

    res = upgrade_checker.run_upgrade_sandbox(
        target="PyYAML",
        target_version="6.0.2",
        tier="dashboard",
        repo_root=repo,
        baseline={
            "gate3_pytest": {"failed": 0, "failed_tests": []},
            "aria_snapshot_hash": "a" * 64,
        },
        dry_run=False,
    )

    assert res["all_gates_green"] is False
    assert res["gates"]["gate1_static_import"]["passed"] is False
    assert res["gates"]["gate3_pytest_diff"]["passed"] is False
    assert res["gates"]["gate4_golden_e2e"]["passed"] is False
    assert res["gates"]["gate4_golden_e2e"]["details"]["drift_detected"] is True

    triage = res["triage_payload"]
    assert triage is not None
    assert set(triage["failing_gates"]) == {
        "gate1_static_import",
        "gate3_pytest_diff",
        "gate4_golden_e2e",
    }
    assert "SyntaxError" in triage["tracebacks"]["gate1_static_import"]
    assert triage["diffs"]["gate3_pytest_diff"]["new_failures"] == [
        "webai_local_server/tests/test_sample.py::test_reg"
    ]
    assert triage["diffs"]["gate4_golden_e2e"]["drift_detected"] is True
    assert triage["affected_snippets"][0]["path"] == "webai_local_server/worker_mod.py"

    with pytest.raises(upgrade_checker.UpgradeGateBlockedError):
        upgrade_checker.approve_upgrade(res["run_id"], repo_root=repo)


def test_ephemeral_worktree_cleanup_on_gate_exception(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify git worktree and temp sandbox dir are always cleaned up if a gate raises."""
    repo = _make_mock_repo(tmp_path, with_git_dir=True)
    sandbox_base = tmp_path / "sandbox_tmp"
    sandbox_base.mkdir()
    monkeypatch.setattr(upgrade_checker.tempfile, "mkdtemp", lambda prefix="": str(sandbox_base))

    git_commands: List[List[str]] = []

    def fake_run_cmd(
        cmd: List[str], cwd: Any = None, timeout: int = 120
    ) -> subprocess.CompletedProcess[str]:
        if Path(cmd[0]).name.startswith("git"):
            git_commands.append(cmd)
            if "worktree" in cmd and "add" in cmd:
                wt_dir = Path(cmd[cmd.index("add") + 2])
                upgrade_checker._copy_workspace_fallback(repo, wt_dir)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(upgrade_checker, "_run_cmd", fake_run_cmd)
    monkeypatch.setattr(
        upgrade_checker.shutil,
        "which",
        lambda tool: f"C:/bin/{tool}.exe" if tool == "git" else None,
    )

    def boom(**kwargs: Any) -> Dict[str, Any]:
        raise RuntimeError("unexpected scanner crash")

    monkeypatch.setattr(upgrade_checker, "_gate2_security_scan", boom)

    with pytest.raises(RuntimeError, match="unexpected scanner crash"):
        upgrade_checker.run_upgrade_sandbox(
            target="requests",
            target_version="2.32.3",
            tier="dashboard",
            repo_root=repo,
            dry_run=False,
        )

    assert any("worktree" in c and "add" in c for c in git_commands)
    assert any("worktree" in c and "remove" in c and "--force" in c for c in git_commands)
    assert not sandbox_base.exists()


def test_reject_upgrade_and_unknown_run_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify reject_upgrade blocks future approval and unknown IDs raise UpgradeNotFoundError."""
    repo = _make_mock_repo(tmp_path)
    monkeypatch.setattr(
        upgrade_checker.security_scanner,
        "run_security_scan",
        lambda **kwargs: {
            "findings": [],
            "summary": {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0},
            "has_blocking_cves": False,
            "warnings": [],
        },
    )

    res = upgrade_checker.run_upgrade_sandbox(
        target="requests",
        target_version="2.32.3",
        tier="dashboard",
        repo_root=repo,
        dry_run=True,
    )
    run_id = res["run_id"]
    fetched = upgrade_checker.get_upgrade_run(run_id)
    assert fetched["run_id"] == run_id
    assert any(item["run_id"] == run_id for item in upgrade_checker.list_upgrade_runs())

    rejected = upgrade_checker.reject_upgrade(run_id, reason="Wait for maintenance window")
    assert rejected["rejected"] is True
    assert rejected["status"] == "rejected"
    assert rejected["reason"] == "Wait for maintenance window"

    with pytest.raises(upgrade_checker.UpgradeGateBlockedError):
        upgrade_checker.approve_upgrade(run_id, repo_root=repo)

    with pytest.raises(upgrade_checker.UpgradeNotFoundError):
        upgrade_checker.get_upgrade_run("nonexistent-id")
    with pytest.raises(upgrade_checker.UpgradeNotFoundError):
        upgrade_checker.approve_upgrade("nonexistent-id")
    with pytest.raises(upgrade_checker.UpgradeNotFoundError):
        upgrade_checker.reject_upgrade("nonexistent-id")


def test_gate2_diffs_against_repo_baseline_when_baseline_omitted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When baseline is None, Gate 2 excludes pre-existing baseline CVEs and flags only new ones."""
    repo = _make_mock_repo(tmp_path)

    existing_cve = {
        "source": "pip-audit",
        "severity": "HIGH",
        "target": "cryptography==42.0.0",
        "issue_id": "PYSEC-2024-225",
        "fix_available": "42.0.4",
        "summary": "Pre-existing cryptography CVE",
        "action_type": "upgrade_package",
        "tier": "api_server",
        "suppressed": False,
    }
    newly_introduced_cve = {
        "source": "pip-audit",
        "severity": "CRITICAL",
        "target": "aiohttp==3.14.4",
        "issue_id": "CVE-2026-NEW-1",
        "fix_available": "3.14.5",
        "summary": "New CVE introduced by target version",
        "action_type": "upgrade_package",
        "tier": "api_server",
        "suppressed": False,
    }

    # Case 1: Sandbox has only the pre-existing baseline CVE -> Gate 2 passes (0 new CVEs)
    monkeypatch.setattr(
        upgrade_checker.security_scanner,
        "run_security_scan",
        lambda **kwargs: {
            "findings": [existing_cve],
            "summary": {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0},
            "has_blocking_cves": True,
            "warnings": [],
        },
    )
    res_clean = upgrade_checker.run_upgrade_sandbox(
        target="fastapi",
        target_version="0.135.0",
        tier="api_server",
        repo_root=repo,
        baseline=None,
        dry_run=True,
    )
    gate2_clean = res_clean["gates"]["gate2_security_scan"]
    assert gate2_clean["passed"] is True
    assert gate2_clean["details"]["baseline_cve_count"] == 1
    assert gate2_clean["details"]["existing_cve_count"] == 1
    assert gate2_clean["details"]["new_cve_count"] == 0

    # Case 2: Sandbox introduces a genuinely new CVE not in repo baseline -> Gate 2 blocks
    def fake_scan_with_new(**kwargs: Any) -> Dict[str, Any]:
        scanned_root = Path(kwargs["repo_root"]).resolve()
        findings = [existing_cve] if scanned_root == repo.resolve() else [existing_cve, newly_introduced_cve]
        return {
            "findings": findings,
            "summary": {"CRITICAL": 1, "HIGH": 1, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0},
            "has_blocking_cves": True,
            "warnings": [],
        }

    monkeypatch.setattr(upgrade_checker.security_scanner, "run_security_scan", fake_scan_with_new)
    res_blocked = upgrade_checker.run_upgrade_sandbox(
        target="aiohttp",
        target_version="3.14.4",
        tier="api_server",
        repo_root=repo,
        baseline=None,
        dry_run=True,
    )
    gate2_blocked = res_blocked["gates"]["gate2_security_scan"]
    assert gate2_blocked["passed"] is False
    assert gate2_blocked["details"]["new_cve_count"] == 1
    assert [c["issue_id"] for c in gate2_blocked["details"]["new_cves"]] == ["CVE-2026-NEW-1"]


def test_gate1_installs_pytest_in_sandbox_venv_and_resolves_runner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gate 1 installs pytest (+ httpx for api_server) into the sandbox venv after tier install."""
    repo = _make_mock_repo(tmp_path)
    recorded_cmds: List[List[str]] = []

    def fake_run_cmd(
        cmd: List[str], cwd: Any = None, timeout: int = 120
    ) -> subprocess.CompletedProcess[str]:
        recorded_cmds.append(cmd)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="1 passed\n", stderr="")

    monkeypatch.setattr(upgrade_checker, "_run_cmd", fake_run_cmd)
    monkeypatch.setattr(
        upgrade_checker.shutil,
        "which",
        lambda tool: f"C:/bin/{tool}.exe" if tool in {"uv", "node"} else None,
    )
    monkeypatch.setattr(
        upgrade_checker.security_scanner,
        "run_security_scan",
        lambda **kwargs: {
            "findings": [],
            "summary": {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0},
            "has_blocking_cves": False,
            "warnings": [],
        },
    )

    res = upgrade_checker.run_upgrade_sandbox(
        target="fastapi",
        target_version="0.128.8",
        tier="api_server",
        repo_root=repo,
        dry_run=False,
    )
    assert res["all_gates_green"] is True
    assert any(
        "pip" in cmd and "install" in cmd and "pytest" in cmd and "httpx" in cmd
        for cmd in recorded_cmds
    )
