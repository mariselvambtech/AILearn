"""Unit tests for the offline harness2-style evaluator (`harness_optimizer.py`)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
from typing import Any, Dict, List
from unittest.mock import MagicMock

import pytest

from webai_dashboard import harness_optimizer


def _make_mock_repo(tmp_path: Path, *, with_git: bool = True) -> Path:
    """Create a minimal repository tree with a golden baseline test file."""
    repo_root = tmp_path / "repo"
    golden_test = repo_root / "webai_playwright_python" / "tests" / "test_golden_baseline.py"
    golden_test.parent.mkdir(parents=True, exist_ok=True)
    golden_test.write_text("def test_golden_ok():\n    assert True\n", encoding="utf-8")

    harness_file = repo_root / "webai_local_server" / "local_webai_server_guided.py"
    harness_file.parent.mkdir(parents=True, exist_ok=True)
    harness_file.write_text("# original harness\nMAX_RETRIES = 3\n", encoding="utf-8")

    if with_git:
        (repo_root / ".git").mkdir(parents=True, exist_ok=True)

    return repo_root


def test_evaluate_harness_candidate_with_mocked_runner_and_worktree_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify worktree creation, patch isolation, no git commit, and cleanup."""
    repo_root = _make_mock_repo(tmp_path, with_git=True)
    recorded_cmds: List[List[str]] = []

    def fake_cmd_runner(
        cmd: List[str],
        cwd: Path | None = None,
        timeout: int = 60,
        env: Dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        recorded_cmds.append(list(cmd))
        if len(cmd) >= 3 and cmd[1:3] == ["worktree", "add"]:
            worktree_path = Path(cmd[4])
            shutil.copytree(repo_root, worktree_path, ignore=shutil.ignore_patterns(".git"))
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if len(cmd) >= 3 and cmd[1:3] == ["worktree", "remove"]:
            worktree_path = Path(cmd[4])
            shutil.rmtree(worktree_path, ignore_errors=True)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected command invoked: {cmd}")

    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}" if name == "git" else None)

    seen_sandbox_roots: List[Path] = []

    def fake_runner(sandbox_root: Path, patch: Dict[str, Any]) -> Dict[str, Any]:
        seen_sandbox_roots.append(sandbox_root)
        patched_file = sandbox_root / "webai_local_server" / "local_webai_server_guided.py"
        assert patched_file.read_text(encoding="utf-8") == "# optimized harness\nMAX_RETRIES = 1\n"
        # Source repository must remain completely untouched
        orig_file = repo_root / "webai_local_server" / "local_webai_server_guided.py"
        assert orig_file.read_text(encoding="utf-8") == "# original harness\nMAX_RETRIES = 3\n"
        return {
            "passed": 5,
            "failed": 0,
            "rounds": 2,
            "retries": 0,
            "hitl_triggers": 0,
            "golden_ok": True,
            "warnings": [],
        }

    baseline_metrics = {
        "passed": 5,
        "failed": 0,
        "rounds": 4,
        "retries": 2,
        "hitl_triggers": 1,
        "golden_ok": True,
    }
    candidate_patch = {
        "name": "reduce-retry-overhead",
        "files": {
            "webai_local_server/local_webai_server_guided.py": "# optimized harness\nMAX_RETRIES = 1\n"
        },
    }

    result = harness_optimizer.evaluate_harness_candidate(
        candidate_patch=candidate_patch,
        baseline_metrics=baseline_metrics,
        repo_root=repo_root,
        runner=fake_runner,
        cmd_runner=fake_cmd_runner,
    )

    assert {
        "passed",
        "rounds",
        "retries",
        "hitl_triggers",
        "golden_ok",
        "warnings",
        "worktree_cleaned",
    }.issubset(result.keys())
    assert result["passed"] == 5
    assert result["rounds"] == 2
    assert result["retries"] == 0
    assert result["hitl_triggers"] == 0
    assert result["golden_ok"] is True
    assert result["warnings"] == []
    assert result["worktree_cleaned"] is True

    # Ensure worktree was added and removed, and git commit was NEVER called
    assert any(cmd[1:3] == ["worktree", "add"] for cmd in recorded_cmds)
    assert any(cmd[1:4] == ["worktree", "remove", "--force"] for cmd in recorded_cmds)
    assert not any("commit" in cmd for cmd in recorded_cmds)
    assert len(seen_sandbox_roots) == 1
    assert not seen_sandbox_roots[0].parent.exists()


def test_evaluate_harness_candidate_with_mocked_pytest_subprocess(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify default offline pytest runner parses golden test pass and hash drift."""
    repo_root = _make_mock_repo(tmp_path, with_git=True)
    expected_hash = "a" * 64
    recorded_cmds: List[List[str]] = []

    def fake_cmd_runner(
        cmd: List[str],
        cwd: Path | None = None,
        timeout: int = 60,
        env: Dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        recorded_cmds.append(list(cmd))
        if len(cmd) >= 3 and cmd[1:3] == ["worktree", "add"]:
            worktree_path = Path(cmd[4])
            shutil.copytree(repo_root, worktree_path, ignore=shutil.ignore_patterns(".git"))
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if len(cmd) >= 3 and cmd[1:3] == ["worktree", "remove"]:
            worktree_path = Path(cmd[4])
            shutil.rmtree(worktree_path, ignore_errors=True)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if "-m" in cmd and "pytest" in cmd:
            assert env is not None
            assert env.get("WEBAI_OFFLINE") == "1"
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=f"4 passed in 0.42s\nARIA_SNAPSHOT_HASH={expected_hash}\n",
                stderr="",
            )
        raise AssertionError(f"Unexpected command invoked: {cmd}")

    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}" if name == "git" else None)

    result = harness_optimizer.evaluate_harness_candidate(
        candidate_patch={},
        baseline_metrics={
            "passed": 4,
            "rounds": 3,
            "retries": 1,
            "hitl_triggers": 0,
            "golden_ok": True,
            "aria_snapshot_hash": expected_hash,
        },
        repo_root=repo_root,
        cmd_runner=fake_cmd_runner,
    )

    assert result["passed"] == 4
    assert result["golden_ok"] is True
    assert result["worktree_cleaned"] is True
    assert any("-m" in cmd and "pytest" in cmd for cmd in recorded_cmds)

    # Now simulate ARIA snapshot hash drift -> golden_ok must become False
    def drifted_cmd_runner(
        cmd: List[str],
        cwd: Path | None = None,
        timeout: int = 60,
        env: Dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if "-m" in cmd and "pytest" in cmd:
            drifted_hash = "b" * 64
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=f"4 passed in 0.42s\nARIA_SNAPSHOT_HASH={drifted_hash}\n",
                stderr="",
            )
        return fake_cmd_runner(cmd, cwd=cwd, timeout=timeout, env=env)

    drifted_result = harness_optimizer.evaluate_harness_candidate(
        candidate_patch={},
        baseline_metrics={"passed": 4, "aria_snapshot_hash": expected_hash},
        repo_root=repo_root,
        cmd_runner=drifted_cmd_runner,
    )
    assert drifted_result["golden_ok"] is False
    assert drifted_result["worktree_cleaned"] is True
    assert any("drift" in w.lower() for w in drifted_result["warnings"])


def test_worktree_finally_cleanup_guaranteed_on_exception(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify git worktree remove --force and shutil.rmtree run in finally on error."""
    repo_root = _make_mock_repo(tmp_path, with_git=True)
    recorded_cmds: List[List[str]] = []
    created_temp_dirs: List[Path] = []

    def fake_cmd_runner(
        cmd: List[str],
        cwd: Path | None = None,
        timeout: int = 60,
        env: Dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        recorded_cmds.append(list(cmd))
        if len(cmd) >= 3 and cmd[1:3] == ["worktree", "add"]:
            worktree_path = Path(cmd[4])
            created_temp_dirs.append(worktree_path.parent)
            shutil.copytree(repo_root, worktree_path, ignore=shutil.ignore_patterns(".git"))
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if len(cmd) >= 3 and cmd[1:3] == ["worktree", "remove"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}" if name == "git" else None)

    rmtree_spy = MagicMock(wraps=shutil.rmtree)
    monkeypatch.setattr(harness_optimizer.shutil, "rmtree", rmtree_spy)

    def exploding_runner(sandbox_root: Path, patch: Dict[str, Any]) -> Dict[str, Any]:
        raise RuntimeError("Simulated candidate evaluation crash")

    with pytest.raises(RuntimeError, match="Simulated candidate evaluation crash"):
        harness_optimizer.evaluate_harness_candidate(
            candidate_patch={"files": {"webai_local_server/local_webai_server_guided.py": "# x\n"}},
            baseline_metrics={"passed": 4, "rounds": 2, "retries": 0, "hitl_triggers": 0},
            repo_root=repo_root,
            runner=exploding_runner,
            cmd_runner=fake_cmd_runner,
        )

    assert any(cmd[1:4] == ["worktree", "remove", "--force"] for cmd in recorded_cmds)
    assert rmtree_spy.call_count >= 1
    assert len(created_temp_dirs) == 1
    assert not created_temp_dirs[0].exists()


def test_worktree_path_traversal_rejected_and_cleaned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify invalid relative patch paths raise HarnessEvaluatorError and clean up."""
    repo_root = _make_mock_repo(tmp_path, with_git=False)
    rmtree_spy = MagicMock(wraps=shutil.rmtree)
    monkeypatch.setattr(harness_optimizer.shutil, "rmtree", rmtree_spy)

    with pytest.raises(harness_optimizer.HarnessEvaluatorError):
        harness_optimizer.evaluate_harness_candidate(
            candidate_patch={"files": {"../../escape.py": "evil"}},
            baseline_metrics={"passed": 1},
            repo_root=repo_root,
        )

    assert rmtree_spy.call_count >= 1


def test_compare_with_baseline_adopts_valid_improvements() -> None:
    """Verify adoption when candidate improves metrics with golden_ok=True and zero regressions."""
    baseline = {
        "passed": 10,
        "failed": 0,
        "rounds": 5,
        "retries": 3,
        "hitl_triggers": 2,
        "golden_ok": True,
    }
    candidate = {
        "passed": 10,
        "failed": 0,
        "rounds": 3,
        "retries": 1,
        "hitl_triggers": 0,
        "golden_ok": True,
    }

    decision = harness_optimizer.compare_with_baseline(baseline, candidate)
    assert decision["adopt"] is True
    assert isinstance(decision["reason"], str) and len(decision["reason"]) > 0
    assert decision["delta"]["rounds_delta"] == -2
    assert decision["delta"]["retries_delta"] == -2
    assert decision["delta"]["hitl_triggers_delta"] == -2
    assert decision["delta"]["passed_delta"] == 0

    # Also adopts on higher passed count with golden_ok=True and zero regressions
    higher_pass = {
        "passed": 11,
        "failed": 0,
        "rounds": 5,
        "retries": 3,
        "hitl_triggers": 2,
        "golden_ok": True,
    }
    pass_decision = harness_optimizer.compare_with_baseline(baseline, higher_pass)
    assert pass_decision["adopt"] is True
    assert pass_decision["delta"]["passed_delta"] == 1


@pytest.mark.parametrize(
    ("candidate_overrides", "reason_hint"),
    [
        ({"golden_ok": False, "rounds": 1, "retries": 0}, "golden"),
        ({"passed": 9, "rounds": 1, "retries": 0, "golden_ok": True}, "passed"),
        ({"failed": 1, "rounds": 1, "golden_ok": True}, "failure"),
        ({"retries": 4, "rounds": 2, "golden_ok": True}, "retries"),
        ({"hitl_triggers": 3, "rounds": 2, "golden_ok": True}, "hitl"),
        ({"rounds": 6, "retries": 0, "golden_ok": True}, "rounds"),
        ({}, "no"),
    ],
)
def test_compare_with_baseline_strictly_rejects_regressions_and_noops(
    candidate_overrides: Dict[str, Any],
    reason_hint: str,
) -> None:
    """Verify strict rejection on golden_ok=False, dropped passed, any regression, or no-op."""
    baseline = {
        "passed": 10,
        "failed": 0,
        "rounds": 5,
        "retries": 3,
        "hitl_triggers": 2,
        "golden_ok": True,
    }
    candidate = {**baseline, **candidate_overrides}

    decision = harness_optimizer.compare_with_baseline(baseline, candidate)
    assert decision["adopt"] is False
    assert reason_hint in decision["reason"].lower()
    assert isinstance(decision["delta"], dict)


def test_git_worktree_fallback_and_evaluate_and_compare(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify fallback workspace copy on worktree add failure and evaluate_and_compare."""
    repo_root = _make_mock_repo(tmp_path, with_git=True)

    def failing_wt_cmd_runner(
        cmd: List[str],
        cwd: Path | None = None,
        timeout: int = 60,
        env: Dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if len(cmd) >= 3 and cmd[1:3] == ["worktree", "add"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="worktree add blocked")
        if "-m" in cmd and "pytest" in cmd:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout='4 passed in 0.20s\nHARNESS_METRICS_JSON={"rounds": 2, "retries": 0, "hitl_triggers": 0}\n',
                stderr="",
            )
        raise AssertionError(f"Unexpected command invoked: {cmd}")

    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}" if name == "git" else None)

    baseline = {
        "passed": 4,
        "failed": 0,
        "rounds": 4,
        "retries": 2,
        "hitl_triggers": 1,
        "golden_ok": True,
    }
    evaluation, comparison = harness_optimizer.evaluate_and_compare(
        candidate_patch={"webai_local_server/local_webai_server_guided.py": "# faster\n"},
        baseline_metrics=baseline,
        repo_root=repo_root,
        cmd_runner=failing_wt_cmd_runner,
    )

    assert evaluation["golden_ok"] is True
    assert evaluation["rounds"] == 2
    assert evaluation["worktree_cleaned"] is True
    assert any("falling back" in w.lower() for w in evaluation["warnings"])
    assert comparison["adopt"] is True
    assert comparison["delta"]["rounds_delta"] == -2
    assert comparison["delta"]["retries_delta"] == -2
    assert comparison["delta"]["hitl_triggers_delta"] == -1


def test_evaluate_harness_candidate_dry_run(tmp_path: Path) -> None:
    """Verify dry_run simulates evaluation without subprocess calls and cleans up."""
    repo_root = _make_mock_repo(tmp_path, with_git=False)
    result = harness_optimizer.evaluate_harness_candidate(
        candidate_patch={},
        baseline_metrics={"passed": 3, "rounds": 2, "retries": 0, "hitl_triggers": 0, "golden_ok": True},
        repo_root=repo_root,
        dry_run=True,
    )
    assert result["passed"] == 3
    assert result["golden_ok"] is True
    assert result["worktree_cleaned"] is True
    assert any("dry_run=true" in w.lower() for w in result["warnings"])
