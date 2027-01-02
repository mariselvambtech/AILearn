"""
TDVC unit tests for the isolated Lighthouse CLI audit wrapper
(``webai_playwright.lighthouse_audit``).

Covers:
- Module constants and async function signature
- Missing CLI graceful degradation (``shutil.which`` returning ``None``)
- Decision 45 fail-closed privacy gate (``private_task=True`` / truthy)
- Input validation for ``url``, ``categories``, ``timeout_sec``, and
  ``executable_path``
- Mocked ``asyncio.create_subprocess_exec`` JSON parsing (0..100 integer
  category scores + top-15 lowest-scoring failing audits where ``score < 0.9``)
- Non-zero subprocess exit code, malformed/empty JSON, ``OSError``, and
  timeout subprocess kill/reap cleanup.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

from webai_playwright import lighthouse_audit  # noqa: E402


PRIVACY_ERROR_MSG = (
    "Lighthouse audits are disabled during private/auth-marked tasks (Decision 45)."
)
MISSING_CLI_MSG = "Lighthouse CLI ('lighthouse') was not found on PATH."


class FakeSubprocess:
    """Mock async subprocess implementing ``communicate``, ``kill``, and ``wait``."""

    def __init__(
        self,
        *,
        stdout: bytes = b"{}",
        stderr: bytes = b"",
        returncode: Optional[int] = 0,
        delay_sec: float = 0.0,
        hang: bool = False,
    ) -> None:
        self._stdout = stdout
        self._stderr = stderr
        self.returncode: Optional[int] = returncode
        self.delay_sec = delay_sec
        self.hang = hang
        self.killed = False
        self.waited = False
        self.kill_calls = 0
        self.wait_calls = 0
        self.communicate_cancelled = False

    async def communicate(self) -> Tuple[bytes, bytes]:
        """Simulate async subprocess stdio streaming."""
        try:
            if self.hang:
                await asyncio.sleep(30.0)
            elif self.delay_sec > 0:
                await asyncio.sleep(self.delay_sec)
        except asyncio.CancelledError:
            self.communicate_cancelled = True
            raise
        return self._stdout, self._stderr

    def kill(self) -> None:
        """Record subprocess kill."""
        self.killed = True
        self.kill_calls += 1
        self.returncode = -9

    async def wait(self) -> int:
        """Record subprocess reap."""
        self.waited = True
        self.wait_calls += 1
        return self.returncode if self.returncode is not None else -9


def _sample_lighthouse_report() -> Dict[str, Any]:
    """Build a deterministic Lighthouse JSON report fixture."""
    audits: Dict[str, Any] = {
        "passing-perfect": {"id": "passing-perfect", "title": "Perfect", "score": 1},
        "passing-boundary": {
            "id": "passing-boundary",
            "title": "Boundary 0.9",
            "score": 0.9,
        },
        "informative-null": {
            "id": "informative-null",
            "title": "Informative",
            "score": None,
        },
    }
    # Add 18 failing audits with scores from 0.00 up to 0.85 to verify top-15 cap & ordering
    for idx in range(18):
        audit_id = f"fail-audit-{idx:02d}"
        # Reverse order in dict to confirm sorting is by lowest score, not insertion order
        score_val = round((17 - idx) * 0.05, 2)
        audits[audit_id] = {
            "id": audit_id,
            "title": f"Fail Audit {idx:02d}",
            "score": score_val,
            "displayValue": f"{idx + 1} s",
        }

    return {
        "categories": {
            "performance": {"id": "performance", "title": "Performance", "score": 0.924},
            "accessibility": {
                "id": "accessibility",
                "title": "Accessibility",
                "score": 0.876,
            },
            "best-practices": {
                "id": "best-practices",
                "title": "Best Practices",
                "score": 1.0,
            },
            "seo": {"id": "seo", "title": "SEO", "score": 0.0},
            "pwa": {"id": "pwa", "title": "PWA", "score": None},
        },
        "audits": audits,
    }


# ---------------------------------------------------------------------------
# 1. Constants & Contract
# ---------------------------------------------------------------------------


def test_module_constants_and_signature() -> None:
    """VALID_CATEGORIES and run_lighthouse_audit signature match contract."""
    assert lighthouse_audit.VALID_CATEGORIES == (
        "performance",
        "accessibility",
        "best-practices",
        "seo",
        "pwa",
    )
    sig = inspect.signature(lighthouse_audit.run_lighthouse_audit)
    assert inspect.iscoroutinefunction(lighthouse_audit.run_lighthouse_audit)
    assert list(sig.parameters.keys()) == [
        "url",
        "categories",
        "private_task",
        "timeout_sec",
        "executable_path",
    ]
    assert sig.parameters["categories"].default == (
        "performance",
        "accessibility",
        "best-practices",
        "seo",
    )
    assert sig.parameters["private_task"].default is False
    assert sig.parameters["timeout_sec"].default == 60
    assert sig.parameters["executable_path"].default is None


# ---------------------------------------------------------------------------
# 2. Missing CLI Graceful Degradation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_missing_cli_degrades_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    """When lighthouse is not on PATH, return available=False without spawning."""
    monkeypatch.setattr(lighthouse_audit.shutil, "which", lambda _name: None)
    spawn_spy = AsyncMock()
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", spawn_spy)

    result = await lighthouse_audit.run_lighthouse_audit("https://example.com")

    assert result == {
        "ok": False,
        "available": False,
        "error": MISSING_CLI_MSG,
    }
    spawn_spy.assert_not_called()


# ---------------------------------------------------------------------------
# 3. Decision 45 Fail-Closed Privacy Gate
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("which_path", "private_val", "expected_available"),
    [
        ("/usr/local/bin/lighthouse", True, True),
        (None, True, False),
        ("/usr/local/bin/lighthouse", 1, True),
        ("/usr/local/bin/lighthouse", "yes", True),
    ],
)
async def test_privacy_gate_fails_closed_before_subprocess(
    monkeypatch: pytest.MonkeyPatch,
    which_path: Optional[str],
    private_val: Any,
    expected_available: bool,
) -> None:
    """Decision 45 blocks all Lighthouse runs when private_task is truthy."""
    monkeypatch.setattr(lighthouse_audit.shutil, "which", lambda _name: which_path)
    spawn_spy = AsyncMock()
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", spawn_spy)

    result = await lighthouse_audit.run_lighthouse_audit(
        "https://example.com/private",
        private_task=private_val,
    )

    assert result == {
        "ok": False,
        "privacy_blocked": True,
        "available": expected_available,
        "error": PRIVACY_ERROR_MSG,
    }
    spawn_spy.assert_not_called()


# ---------------------------------------------------------------------------
# 4. Input Validation (URL, Categories, Timeout, Executable)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        None,
        123,
        "ftp://example.com",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "example.com",
        "http://",
        "https://:8080",
        "https://example.com:99999",
        "https://example.com\r\n",
        "https://example.com\n--evil",
        "https://example.com\x00",
        "-https://example.com",
        " --output=html",
    ],
)
async def test_invalid_url_rejected_without_spawning(
    monkeypatch: pytest.MonkeyPatch,
    bad_url: Any,
) -> None:
    """Invalid, non-HTTP(S), control-char, or dash-prefixed URLs fail safely."""
    monkeypatch.setattr(
        lighthouse_audit.shutil, "which", lambda _name: "/usr/bin/lighthouse"
    )
    spawn_spy = AsyncMock()
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", spawn_spy)

    result = await lighthouse_audit.run_lighthouse_audit(bad_url)

    assert result["ok"] is False
    assert result["available"] is True
    assert isinstance(result["error"], str) and result["error"]
    spawn_spy.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_categories",
    [
        [],
        (),
        "performance",
        b"performance",
        [""],
        ["unknown-category"],
        ["performance", "invalid"],
        ["PERFORMANCE"],
        [123],
        None,
    ],
)
async def test_invalid_categories_rejected_without_spawning(
    monkeypatch: pytest.MonkeyPatch,
    bad_categories: Any,
) -> None:
    """Empty, string, or unknown category selections are rejected before spawn."""
    monkeypatch.setattr(
        lighthouse_audit.shutil, "which", lambda _name: "/usr/bin/lighthouse"
    )
    spawn_spy = AsyncMock()
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", spawn_spy)

    result = await lighthouse_audit.run_lighthouse_audit(
        "https://example.com",
        categories=bad_categories,
    )

    assert result["ok"] is False
    assert result["available"] is True
    assert isinstance(result["error"], str) and result["error"]
    spawn_spy.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_timeout",
    [
        0,
        -1,
        301,
        True,
        False,
        10.5,
        "60",
        None,
    ],
)
async def test_invalid_timeout_rejected_without_spawning(
    monkeypatch: pytest.MonkeyPatch,
    bad_timeout: Any,
) -> None:
    """Out-of-range, non-int, and boolean timeouts are rejected before spawn."""
    monkeypatch.setattr(
        lighthouse_audit.shutil, "which", lambda _name: "/usr/bin/lighthouse"
    )
    spawn_spy = AsyncMock()
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", spawn_spy)

    result = await lighthouse_audit.run_lighthouse_audit(
        "https://example.com",
        timeout_sec=bad_timeout,
    )

    assert result["ok"] is False
    assert result["available"] is True
    assert isinstance(result["error"], str) and result["error"]
    spawn_spy.assert_not_called()


@pytest.mark.asyncio
async def test_invalid_executable_path_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Executable paths containing CR/LF/NUL are rejected cleanly."""
    monkeypatch.setattr(lighthouse_audit.shutil, "which", lambda _name: None)
    spawn_spy = AsyncMock()
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", spawn_spy)

    result = await lighthouse_audit.run_lighthouse_audit(
        "https://example.com",
        executable_path="/usr/bin/lighthouse\x00--bad",
    )

    assert result["ok"] is False
    assert result["available"] is False
    assert isinstance(result["error"], str) and result["error"]
    spawn_spy.assert_not_called()


# ---------------------------------------------------------------------------
# 5. Mocked Subprocess Happy Path & JSON Parsing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_lighthouse_audit_parses_scores_and_top_failing_audits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Happy path invokes CLI flags cleanly and parses scores + top-15 failing audits."""
    recorded_calls: List[Tuple[Tuple[Any, ...], Dict[str, Any]]] = []
    report_bytes = json.dumps(_sample_lighthouse_report()).encode("utf-8")
    fake_proc = FakeSubprocess(stdout=report_bytes, stderr=b"", returncode=0)

    async def _fake_exec(*args: Any, **kwargs: Any) -> FakeSubprocess:
        recorded_calls.append((args, kwargs))
        return fake_proc

    monkeypatch.setattr(
        lighthouse_audit.shutil, "which", lambda _name: "/usr/bin/lighthouse"
    )
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", _fake_exec)

    result = await lighthouse_audit.run_lighthouse_audit(
        "  https://example.com/landing?ref=1  ",
        categories=["performance", "seo", "performance"],
        timeout_sec=45,
    )

    assert len(recorded_calls) == 1
    cmd_args, cmd_kwargs = recorded_calls[0]
    assert cmd_args == (
        "/usr/bin/lighthouse",
        "https://example.com/landing?ref=1",
        "--output=json",
        "--output-path=stdout",
        "--quiet",
        "--chrome-flags=--headless",
        "--only-categories=performance,seo",
    )
    assert cmd_kwargs["stdout"] == asyncio.subprocess.PIPE
    assert cmd_kwargs["stderr"] == asyncio.subprocess.PIPE

    assert result["ok"] is True
    assert result["available"] is True
    assert result["url"] == "https://example.com/landing?ref=1"
    assert result["scores"] == {
        "performance": 92,
        "accessibility": 88,
        "best-practices": 100,
        "seo": 0,
    }
    failing = result["failing_audits"]
    assert isinstance(failing, list)
    assert len(failing) == 15
    # Verify sorted ascending by score and bounded strictly below 0.9
    scores_seq = [item["score"] for item in failing]
    assert scores_seq == sorted(scores_seq)
    assert all(s < 0.9 for s in scores_seq)
    assert failing[0]["id"] == "fail-audit-17"
    assert failing[0]["score"] == 0.0
    assert failing[0]["title"] == "Fail Audit 17"
    assert failing[0]["display_value"] == "18 s"
    assert failing[-1]["id"] == "fail-audit-03"
    assert failing[-1]["score"] == 0.7


@pytest.mark.asyncio
async def test_custom_executable_path_overrides_which(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Explicit executable_path works even when lighthouse is not on PATH."""
    recorded_args: List[Tuple[Any, ...]] = []
    payload = json.dumps(
        {
            "categories": {"performance": {"id": "performance", "score": 0.75}},
            "audits": {},
        }
    ).encode("utf-8")
    fake_proc = FakeSubprocess(stdout=payload, returncode=0)

    async def _fake_exec(*args: Any, **kwargs: Any) -> FakeSubprocess:
        recorded_args.append(args)
        return fake_proc

    monkeypatch.setattr(lighthouse_audit.shutil, "which", lambda _name: None)
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", _fake_exec)

    result = await lighthouse_audit.run_lighthouse_audit(
        "http://localhost:8000/",
        executable_path="C:/tools/lighthouse.cmd",
        timeout_sec=1,
    )

    assert result["ok"] is True
    assert result["available"] is True
    assert result["scores"] == {"performance": 75}
    assert result["failing_audits"] == []
    assert recorded_args[0][0] == "C:/tools/lighthouse.cmd"
    assert "--only-categories=performance,accessibility,best-practices,seo" in recorded_args[0]


# ---------------------------------------------------------------------------
# 6. Subprocess Error Paths (Non-Zero Exit, Malformed JSON, OSError, Timeout)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_nonzero_returncode_returns_structured_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-zero exit code returns ok=False, available=True, and stderr context."""
    fake_proc = FakeSubprocess(
        stdout=b"",
        stderr=b"Chrome failed to launch in sandbox",
        returncode=2,
    )

    async def _fake_exec(*_args: Any, **_kwargs: Any) -> FakeSubprocess:
        return fake_proc

    monkeypatch.setattr(
        lighthouse_audit.shutil, "which", lambda _name: "/usr/bin/lighthouse"
    )
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", _fake_exec)

    result = await lighthouse_audit.run_lighthouse_audit("https://example.com")

    assert result["ok"] is False
    assert result["available"] is True
    assert "2" in result["error"]
    assert "Chrome failed to launch" in result["error"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_stdout",
    [
        b"",
        b"   \n",
        b"{not valid json",
        b'["array", "not", "object"]',
    ],
)
async def test_malformed_or_empty_json_returns_structured_error(
    monkeypatch: pytest.MonkeyPatch,
    bad_stdout: bytes,
) -> None:
    """Empty, invalid, or non-object JSON stdout returns ok=False, available=True."""
    fake_proc = FakeSubprocess(stdout=bad_stdout, stderr=b"", returncode=0)

    async def _fake_exec(*_args: Any, **_kwargs: Any) -> FakeSubprocess:
        return fake_proc

    monkeypatch.setattr(
        lighthouse_audit.shutil, "which", lambda _name: "/usr/bin/lighthouse"
    )
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", _fake_exec)

    result = await lighthouse_audit.run_lighthouse_audit("https://example.com")

    assert result["ok"] is False
    assert result["available"] is True
    assert isinstance(result["error"], str) and result["error"]


@pytest.mark.asyncio
async def test_oserror_on_spawn_returns_structured_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OSError during subprocess spawn degrades into structured ok=False error."""

    async def _failing_exec(*_args: Any, **_kwargs: Any) -> FakeSubprocess:
        raise OSError("Permission denied")

    monkeypatch.setattr(
        lighthouse_audit.shutil, "which", lambda _name: "/usr/bin/lighthouse"
    )
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", _failing_exec)

    result = await lighthouse_audit.run_lighthouse_audit("https://example.com")

    assert result["ok"] is False
    assert result["available"] is True
    assert "Permission denied" in result["error"]


@pytest.mark.asyncio
async def test_timeout_kills_and_reaps_subprocess_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Timeout cancels communicate(), kills the subprocess, and awaits wait()."""
    hanging_proc = FakeSubprocess(hang=True, returncode=None)

    async def _hanging_exec(*_args: Any, **_kwargs: Any) -> FakeSubprocess:
        return hanging_proc

    monkeypatch.setattr(
        lighthouse_audit.shutil, "which", lambda _name: "/usr/bin/lighthouse"
    )
    monkeypatch.setattr(lighthouse_audit.asyncio, "create_subprocess_exec", _hanging_exec)

    result = await lighthouse_audit.run_lighthouse_audit(
        "https://example.com",
        timeout_sec=1,
    )

    assert result["ok"] is False
    assert result["available"] is True
    assert "timed out" in result["error"].lower()
    assert hanging_proc.communicate_cancelled is True
    assert hanging_proc.killed is True
    assert hanging_proc.kill_calls == 1
    assert hanging_proc.waited is True
    assert hanging_proc.wait_calls == 1
