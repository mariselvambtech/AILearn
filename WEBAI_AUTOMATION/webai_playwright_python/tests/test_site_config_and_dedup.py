"""
TDVC suite for per-site timeout/wait config (``site_config.py``), HITL-aware
download waits, ``SkillExecutor`` post-tab-switch wait wiring, and
``clean_action_history`` deduplication in ``run_autonomous.py``.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))


class _FakeDownload:
    """Mocked Playwright Download resolving after ``delay_sec`` unless cancelled."""

    def __init__(self, target_path: str = "/tmp/report.pdf", delay_sec: float = 0.01) -> None:
        self._target_path = target_path
        self._delay_sec = delay_sec
        self.cancelled = False

    async def path(self) -> str:
        await asyncio.sleep(self._delay_sec)
        if self.cancelled:
            raise asyncio.CancelledError("Download cancelled")
        return self._target_path

    async def cancel(self) -> None:
        self.cancelled = True


class _FakeHITLPlugin:
    """Mocked HITLPlugin recording checkpoint prompt payloads and returning scripted decisions."""

    def __init__(self, decisions: List[Dict[str, Any]]) -> None:
        self._decisions = list(decisions)
        self.calls: List[Dict[str, Any]] = []

    async def trigger_intervention(
        self,
        page: Any,
        payload: Optional[Dict[str, Any]] = None,
        timeout_sec: float = 120.0,
    ) -> Dict[str, Any]:
        self.calls.append({"page": page, "payload": dict(payload or {}), "timeout_sec": timeout_sec})
        if self._decisions:
            return self._decisions.pop(0)
        return {"action": "stop"}


def test_load_and_resolve_site_config_precedence_and_corrupt_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify 6-tier site config resolution precedence, download overrides, and corrupt JSON resilience."""
    from webai_playwright.site_config import (
        DEFAULT_SITE_CONFIG,
        load_site_profiles,
        resolve_site_config,
        suggest_timeout_override,
    )

    # 1) Corrupt file degrades gracefully to {} and defaults
    corrupt_file = tmp_path / "corrupt_profiles.json"
    corrupt_file.write_text("{not valid json", encoding="utf-8")
    assert load_site_profiles(corrupt_file) == {}

    monkeypatch.setenv("WEBAI_SITE_CONFIG_JSON", "[1, 2, 3]")
    assert load_site_profiles() == {}
    monkeypatch.delenv("WEBAI_SITE_CONFIG_JSON", raising=False)

    # 2) Valid profile hierarchy: default -> parent domain -> exact host -> download -> step
    profiles_file = tmp_path / "site_profiles.json"
    profiles_data: Dict[str, Any] = {
        "default": {
            "page_load_timeout_ms": 25000,
            "wait_until": "domcontentloaded",
        },
        "sairam.edu.in": {
            "page_load_timeout_ms": 40000,
            "networkidle_timeout_ms": 7000,
            "download_timeout_ms": 90000,
            "steps": {
                "download_syllabus": {
                    "download_timeout_ms": 150000,
                    "timeout_ms": 150000,
                }
            },
        },
        "ece.sairam.edu.in": {
            "wait_until": "load",
            "post_tab_switch_wait": False,
            "steps": {
                "open_timetable": {"action_timeout_ms": 22000}
            },
        },
    }
    profiles_file.write_text(json.dumps(profiles_data), encoding="utf-8")
    loaded = load_site_profiles(profiles_file)

    # Exact host inherits parent domain values (40000, 7000, 90000) while overriding wait_until & post_tab_switch_wait
    cfg_host = resolve_site_config("https://ece.sairam.edu.in/curriculum", profiles=loaded)
    assert cfg_host["page_load_timeout_ms"] == 40000
    assert cfg_host["networkidle_timeout_ms"] == 7000
    assert cfg_host["wait_until"] == "load"
    assert cfg_host["post_tab_switch_wait"] is False
    assert cfg_host["action_timeout_ms"] == DEFAULT_SITE_CONFIG["action_timeout_ms"]

    # action_type="download" applies download_timeout_ms as timeout_ms
    cfg_dl = resolve_site_config(
        "https://ece.sairam.edu.in/files/handbook.pdf",
        action_type="download",
        profiles=loaded,
    )
    assert cfg_dl["timeout_ms"] == 90000

    # Step-level override wins over both host and action_type defaults
    cfg_step = resolve_site_config(
        "https://ece.sairam.edu.in/files/syllabus.pdf",
        step_key="download_syllabus",
        action_type="download",
        profiles=loaded,
    )
    assert cfg_step["download_timeout_ms"] == 150000
    assert cfg_step["timeout_ms"] == 150000

    cfg_step_exact = resolve_site_config(
        "https://ece.sairam.edu.in/timetable",
        step_key="open_timetable",
        profiles=loaded,
    )
    assert cfg_step_exact["action_timeout_ms"] == 22000

    # Empty / malformed URLs never raise and apply default profile fallback
    cfg_empty = resolve_site_config("", profiles=loaded)
    assert cfg_empty["page_load_timeout_ms"] == 25000
    cfg_bad = resolve_site_config("not a url ::: ///", profiles=loaded)
    assert cfg_bad["page_load_timeout_ms"] == 25000

    # suggest_timeout_override rounds up cleanly to nearest 5000ms
    assert suggest_timeout_override(10000) == 30000
    assert suggest_timeout_override(42000) == 55000


@pytest.mark.asyncio
async def test_wait_for_download_with_hitl_fast_continue_and_cancel(tmp_path: Path) -> None:
    """Verify checkpoint fast completion, HITL continue extension, user cancel, and no silent config writes."""
    from webai_playwright.site_config import resolve_site_config, wait_for_download_with_hitl

    before_files = set(tmp_path.iterdir())
    cfg = resolve_site_config("https://sairam.edu.in/downloads")
    cfg["download_prompt_after_ms"] = 40
    cfg["download_timeout_ms"] = 200

    # Case 1: Completes cleanly within first checkpoint without invoking HITL
    hitl_unused = _FakeHITLPlugin([])
    res_fast = await wait_for_download_with_hitl(
        _FakeDownload(target_path=str(tmp_path / "fast.pdf"), delay_sec=0.01),
        site_config=cfg,
        hitl_plugin=hitl_unused,
        page=object(),
        step_name="ECE Brochure",
    )
    assert res_fast["success"] is True
    assert res_fast["status"] == "completed"
    assert res_fast["path"].endswith("fast.pdf")
    assert res_fast["suggested_timeout_ms"] >= 30000
    assert hitl_unused.calls == []

    # Case 2: Exceeds first checkpoint -> prompts HITL -> user approves continue -> completes
    hitl_continue = _FakeHITLPlugin([{"action": "continue"}])
    res_cont = await wait_for_download_with_hitl(
        _FakeDownload(target_path=str(tmp_path / "slow.pdf"), delay_sec=0.065),
        site_config=cfg,
        hitl_plugin=hitl_continue,
        page=object(),
        step_name="Lab Manual",
    )
    assert res_cont["success"] is True
    assert res_cont["status"] == "completed"
    assert len(hitl_continue.calls) == 1
    msg = hitl_continue.calls[0]["payload"]["message"]
    assert "Hey boss, 'Lab Manual' is taking longer than expected" in msg
    assert "Do you want to continue waiting or stop?" in msg

    # Case 3: Exceeds checkpoint -> user chooses stop -> download cancelled cleanly
    slow_dl = _FakeDownload(target_path=str(tmp_path / "never.pdf"), delay_sec=0.5)
    hitl_stop = _FakeHITLPlugin([{"decision": "stop"}])
    res_stop = await wait_for_download_with_hitl(
        slow_dl,
        site_config=cfg,
        hitl_plugin=hitl_stop,
        page=object(),
        step_name="Large Archive",
    )
    assert res_stop["success"] is False
    assert res_stop["status"] == "cancelled_by_user"
    assert slow_dl.cancelled is True
    assert res_stop["suggested_timeout_ms"] >= 30000
    assert set(tmp_path.iterdir()) == before_files


@pytest.mark.asyncio
async def test_skill_executor_applies_site_config_after_tab_switch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify SkillExecutor applies site_config wait_until and best-effort networkidle on new tab switch."""
    from webai_playwright import skill_executor as se_mod
    from webai_playwright.skill_executor import SemanticVerificationError, SkillExecutor

    class _FakeTabPage:
        def __init__(self, url: str, context: Any, fail_networkidle: bool = False) -> None:
            self.url = url
            self.context = context
            self.fail_networkidle = fail_networkidle
            self.load_calls: List[Tuple[str, Dict[str, Any]]] = []
            self.front_calls = 0

        async def bring_to_front(self) -> None:
            self.front_calls += 1

        async def wait_for_load_state(self, state: str = "load", **kwargs: Any) -> None:
            self.load_calls.append((state, kwargs))
            if state == "networkidle" and self.fail_networkidle:
                raise TimeoutError("Slow networkidle")

    class _FakeContext:
        def __init__(self) -> None:
            self.pages: List[Any] = []

    monkeypatch.setenv(
        "WEBAI_SITE_CONFIG_JSON",
        json.dumps({"ece.sairam.edu.in": {"wait_until": "domcontentloaded", "networkidle_timeout_ms": 2500}}),
    )

    # Normal step tab switch
    ctx = _FakeContext()
    p1 = _FakeTabPage("https://example.com/", ctx)
    p2 = _FakeTabPage("https://ece.sairam.edu.in/portal", ctx, fail_networkidle=True)
    ctx.pages = [p1]

    async def _fake_click(page: Any, locators: Any, expected_context: Any = None) -> bool:
        ctx.pages.append(p2)
        return True

    monkeypatch.setattr(se_mod, "click_with_fallback", _fake_click)
    executor = SkillExecutor(
        {
            "skill_name": "tab_test",
            "parameterized_steps": [{"action": "click", "name": "Open Portal", "locators": []}],
        }
    )
    result = await executor.execute_skill(p1)  # type: ignore[arg-type]
    assert result["status"] == "success"
    assert p2.front_calls == 1
    assert any(state == "domcontentloaded" for state, _ in p2.load_calls)
    assert any(state == "networkidle" and kw.get("timeout") == 2500 for state, kw in p2.load_calls)

    # Post-HITL recovery tab switch
    ctx_hitl = _FakeContext()
    p3 = _FakeTabPage("https://example.com/", ctx_hitl)
    p4 = _FakeTabPage("https://ece.sairam.edu.in/hitl-portal", ctx_hitl, fail_networkidle=False)
    ctx_hitl.pages = [p3]

    async def _raise_semantic(page: Any, locators: Any, expected_context: Any = None) -> bool:
        raise SemanticVerificationError("Mismatch")

    monkeypatch.setattr(se_mod, "click_with_fallback", _raise_semantic)
    hitl_exec = SkillExecutor(
        {
            "skill_name": "hitl_tab_test",
            "parameterized_steps": [{"action": "click", "name": "Open HITL Portal", "locators": []}],
        }
    )

    async def _fake_recovery(*args: Any, **kwargs: Any) -> bool:
        ctx_hitl.pages.append(p4)
        return True

    hitl_exec._handle_stuck_recovery = _fake_recovery  # type: ignore[method-assign]
    res_hitl = await hitl_exec.execute_skill(p3)  # type: ignore[arg-type]
    assert res_hitl["status"] == "success"
    assert p4.front_calls == 1
    assert any(state == "domcontentloaded" for state, _ in p4.load_calls)
    assert any(state == "networkidle" and kw.get("timeout") == 2500 for state, kw in p4.load_calls)


def test_clean_action_history_prunes_redundant_sairam_loops_and_saves_clean_skill(
    tmp_path: Path,
) -> None:
    """Verify clean_action_history prunes redundant loops/re-opens while preserving distinct actions."""
    import run_autonomous

    noisy_history: List[Dict[str, Any]] = [
        {"action": "open", "url": "https://sairam.edu.in"},
        {"action": "click", "name": "Departments", "locators": [{"type": "text", "value": "Departments"}]},
        {"action": "click", "name": "ECE", "locators": [{"type": "text", "value": "ECE"}]},
        {"action": "click", "name": "ECE", "locators": [{"type": "text", "value": "ECE"}]},
        {"action": "open", "url": "https://sairam.edu.in"},
        {"action": "click", "name": "Departments", "locators": [{"type": "text", "value": "Departments"}]},
        {"action": "click", "name": "ECE", "locators": [{"type": "text", "value": "ECE"}]},
        {"action": "type", "name": "Search", "value": "syllabus", "locators": [{"type": "name", "value": "q"}]},
        {"action": "type", "name": "Search", "value": "syllabus", "locators": [{"type": "name", "value": "q"}]},
        {"action": "type", "name": "Search", "value": "timetable", "locators": [{"type": "name", "value": "q"}]},
        {"action": "extract_text", "name": "ECE Vision", "value": "Excellence in ECE"},
    ]

    cleaned = run_autonomous.clean_action_history(noisy_history)
    assert [
        (s.get("action"), s.get("url") or s.get("name"), s.get("value"))
        for s in cleaned
    ] == [
        ("open", "https://sairam.edu.in", None),
        ("click", "Departments", None),
        ("click", "ECE", None),
        ("type", "Search", "syllabus"),
        ("type", "Search", "timetable"),
        ("extract_text", "ECE Vision", "Excellence in ECE"),
    ]

    saved = run_autonomous.save_synthesized_skill(
        "Sairam ECE Test",
        "Extract ECE details",
        noisy_history,
        base_skills_dir=tmp_path,
    )
    recorded = json.loads(saved["recorded_steps_path"].read_text(encoding="utf-8"))
    skill_json = json.loads(saved["skill_json_path"].read_text(encoding="utf-8"))
    assert len(recorded) == 6
    assert len(skill_json["parameterized_steps"]) == 6
