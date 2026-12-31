"""Unit tests for Experience Store (EXPERIENCE.md lesson extractor) and persistent SessionVars."""
import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

from webai_local_server.experience_store import (
    DEFAULT_MARKDOWN_PATH,
    DEFAULT_STORE_PATH,
    SessionVars,
    extract_lesson_from_rescue,
    load_domain_lessons,
    normalize_domain,
    record_domain_lesson,
)


# ==============================================================================
# 1. Default Paths & Domain Normalization
# ==============================================================================


def test_default_paths_point_to_repo_skills() -> None:
    """Default store and markdown paths point to repo skills/experience_lessons.json and skills/EXPERIENCE.md."""
    assert DEFAULT_STORE_PATH.name == "experience_lessons.json"
    assert DEFAULT_STORE_PATH.parent.name == "skills"
    assert DEFAULT_MARKDOWN_PATH.name == "EXPERIENCE.md"
    assert DEFAULT_MARKDOWN_PATH.parent == DEFAULT_STORE_PATH.parent


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://www.example.com:8443/login?next=/home", "example.com"),
        ("http://APP.Example.COM/dashboard", "app.example.com"),
        ("www.portal.edu/admissions", "portal.edu"),
        ("example.org", "example.org"),
        ("   ", ""),
    ],
)
def test_normalize_domain(raw: str, expected: str) -> None:
    """normalize_domain strips scheme, www., port, path, and lowercases hostname."""
    assert normalize_domain(raw) == expected


# ==============================================================================
# 2. load_domain_lessons
# ==============================================================================


def test_load_domain_lessons_missing_and_corrupt_store(tmp_path: Path) -> None:
    """load_domain_lessons returns [] gracefully on missing, empty, or corrupt JSON stores."""
    missing = tmp_path / "does_not_exist.json"
    assert load_domain_lessons("https://example.com", store_path=missing) == []

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json!!!", encoding="utf-8")
    assert load_domain_lessons("example.com", store_path=corrupt) == []

    wrong_type = tmp_path / "wrong_type.json"
    wrong_type.write_text('"just a string"', encoding="utf-8")
    assert load_domain_lessons("example.com", store_path=wrong_type) == []


def test_load_domain_lessons_filters_and_respects_max_lessons(tmp_path: Path) -> None:
    """load_domain_lessons filters by domain, matches URLs, and caps at max_lessons."""
    store = tmp_path / "experience_lessons.json"
    md = tmp_path / "EXPERIENCE.md"

    for i in range(6):
        record_domain_lesson(
            domain="https://www.example.com/page",
            lesson=f"Unique lesson number {i} for handling dynamic modal step {i}.",
            evidence=f"Observed during run #{i}",
            source="hitl",
            store_path=store,
            markdown_path=md,
        )

    record_domain_lesson(
        domain="other.org",
        lesson="Click Accept Cookies before typing username.",
        evidence="HITL run",
        source="auto",
        store_path=store,
        markdown_path=md,
    )

    matched = load_domain_lessons("https://example.com/checkout", max_lessons=3, store_path=store)
    assert len(matched) == 3
    assert all(item["domain"] == "example.com" for item in matched)

    other_matched = load_domain_lessons("other.org", max_lessons=5, store_path=store)
    assert len(other_matched) == 1
    assert other_matched[0]["source"] == "auto"


def test_load_domain_lessons_respects_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """load_domain_lessons and record_domain_lesson honor WEBAI_EXPERIENCE_* environment variables."""
    store = tmp_path / "env_lessons.json"
    md = tmp_path / "ENV_EXPERIENCE.md"
    monkeypatch.setenv("WEBAI_EXPERIENCE_STORE_PATH", str(store))
    monkeypatch.setenv("WEBAI_EXPERIENCE_MD_PATH", str(md))

    record_domain_lesson(
        domain="envtest.com",
        lesson="Wait for spinner to vanish before clicking Save.",
        evidence="Env test evidence",
    )

    assert store.exists()
    assert md.exists()
    loaded = load_domain_lessons("https://envtest.com/form")
    assert len(loaded) == 1
    assert "Wait for spinner" in loaded[0]["lesson"]


# ==============================================================================
# 3. record_domain_lesson & Deduplication + EXPERIENCE.md Export
# ==============================================================================


def test_record_domain_lesson_writes_json_and_markdown_and_deduplicates(tmp_path: Path) -> None:
    """record_domain_lesson persists JSON, exports EXPERIENCE.md, and deduplicates near-duplicates per domain."""
    store = tmp_path / "skills" / "experience_lessons.json"
    md = tmp_path / "skills" / "EXPERIENCE.md"

    first = record_domain_lesson(
        domain="https://www.portal.example.com/login",
        lesson="Click the 'Accept Cookies' button before filling the login form.",
        evidence="Blocked by overlay modal",
        source="hitl",
        store_path=store,
        markdown_path=md,
    )
    assert first["domain"] == "portal.example.com"
    assert first["occurrences"] == 1

    # Near-duplicate for the same domain (minor wording/punctuation difference)
    second = record_domain_lesson(
        domain="portal.example.com",
        lesson="Click Accept Cookies button before filling login form",
        evidence="Blocked again on second attempt",
        source="hitl",
        store_path=store,
        markdown_path=md,
    )
    assert second["occurrences"] == 2

    # Distinct lesson for the same domain should NOT be deduplicated
    record_domain_lesson(
        domain="portal.example.com",
        lesson="Date of birth input requires YYYY-MM-DD format instead of MM/DD/YYYY.",
        evidence="Validation toast",
        source="hitl",
        store_path=store,
        markdown_path=md,
    )

    # Same first lesson on a DIFFERENT domain should NOT be deduplicated
    record_domain_lesson(
        domain="another.example.com",
        lesson="Click the 'Accept Cookies' button before filling the login form.",
        evidence="Different site",
        source="hitl",
        store_path=store,
        markdown_path=md,
    )

    portal_lessons = load_domain_lessons("portal.example.com", max_lessons=10, store_path=store)
    assert len(portal_lessons) == 2

    raw_json = json.loads(store.read_text(encoding="utf-8"))
    assert len(raw_json["lessons"]) == 3

    md_text = md.read_text(encoding="utf-8")
    assert "## portal.example.com" in md_text
    assert "## another.example.com" in md_text
    assert "Date of birth input requires YYYY-MM-DD" in md_text
    assert "Occurrences: 2" in md_text


# ==============================================================================
# 4. extract_lesson_from_rescue
# ==============================================================================


def test_extract_lesson_from_rescue_deterministic() -> None:
    """extract_lesson_from_rescue builds a concise deterministic summary from blocker, voice, and steps."""
    blocker: Dict[str, Any] = {
        "reason": "ElementClickInterceptedError on Submit button",
        "url": "https://app.example.com/checkout",
    }
    voice = "Close the promo popup first, then click Continue"
    steps: List[Dict[str, Any]] = [
        {"action": "click", "name": "Close Promo"},
        {"action": "click", "name": "Continue"},
    ]

    summary = extract_lesson_from_rescue(blocker, voice, steps)
    assert isinstance(summary, str)
    assert len(summary) > 20
    assert "ElementClickInterceptedError" in summary
    assert "Close the promo popup first" in summary
    assert "Close Promo" in summary
    assert "Continue" in summary


def test_extract_lesson_from_rescue_llm_hook_and_fallback() -> None:
    """extract_lesson_from_rescue uses llm_fn when valid and falls back cleanly on error or empty output."""
    blocker = "Timeout waiting for #save-btn"
    voice = "Scroll down to reveal Save"
    steps = [{"action": "scroll_page", "target": "down"}, {"action": "click", "name": "Save"}]

    def fake_llm_ok(prompt: str) -> str:
        assert "Timeout waiting for #save-btn" in prompt
        return "  Scroll down to reveal the Save button before clicking it.  "

    res_llm = extract_lesson_from_rescue(blocker, voice, steps, llm_fn=fake_llm_ok)
    assert res_llm == "Scroll down to reveal the Save button before clicking it."

    def fake_llm_error(prompt: str) -> str:
        raise RuntimeError("Ollama connection refused")

    res_fallback_err = extract_lesson_from_rescue(blocker, voice, steps, llm_fn=fake_llm_error)
    assert "Timeout waiting for #save-btn" in res_fallback_err
    assert "Scroll down to reveal Save" in res_fallback_err

    def fake_llm_empty(prompt: str) -> str:
        return "   "

    res_fallback_empty = extract_lesson_from_rescue(blocker, voice, steps, llm_fn=fake_llm_empty)
    assert "Timeout waiting for #save-btn" in res_fallback_empty


# ==============================================================================
# 5. SessionVars
# ==============================================================================


def test_session_vars_crud_and_template_substitution() -> None:
    """SessionVars supports set, get, to_dict, and {{var}} template substitution."""
    sv = SessionVars()
    sv.set("username", "alice@example.com")
    sv.set("order_id", 42)

    assert sv.get("username") == "alice@example.com"
    assert sv.get("missing", "fallback") == "fallback"
    assert sv.to_dict() == {"username": "alice@example.com", "order_id": 42}

    rendered = sv.substitute_template("User {{username}} submitted order #{{ order_id }} ({{unknown}})")
    assert rendered == "User alice@example.com submitted order #42 ({{unknown}})"

    rendered_empty = sv.substitute_template(
        "Hello {{username}} {{unknown}}",
        missing_policy="empty",
    )
    assert rendered_empty == "Hello alice@example.com "


def test_session_vars_persistence_across_simulated_tabs_and_reloads(tmp_path: Path) -> None:
    """SessionVars persists state to disk and restores accurately across simulated tabs and reloads."""
    vars_file = tmp_path / "session_vars.json"

    # Tab 1 sets variables and saves
    tab1 = SessionVars(storage_path=vars_file)
    tab1.set("auth_token", "tok_999")
    tab1.set("selected_plan", "enterprise")
    tab1.save()

    # Tab 2 loads from disk (classmethod load), verifies, updates, and saves
    tab2 = SessionVars.load(vars_file)
    assert tab2.get("auth_token") == "tok_999"
    assert tab2.get("selected_plan") == "enterprise"
    tab2.set("invoice_id", "INV-2026-01")
    tab2.save()

    # Tab 1 reloads (instance load) and sees Tab 2's update
    tab1.load()
    assert tab1.get("invoice_id") == "INV-2026-01"
    assert tab1.substitute_template("/invoices/{{invoice_id}}?plan={{selected_plan}}") == (
        "/invoices/INV-2026-01?plan=enterprise"
    )


def test_session_vars_handles_missing_and_corrupt_file_gracefully(tmp_path: Path) -> None:
    """SessionVars.load returns empty state gracefully when file is missing or corrupt."""
    missing = tmp_path / "missing_vars.json"
    sv_missing = SessionVars.load(missing)
    assert sv_missing.to_dict() == {}

    corrupt = tmp_path / "corrupt_vars.json"
    corrupt.write_text("{bad json", encoding="utf-8")
    sv_corrupt = SessionVars.load(corrupt)
    assert sv_corrupt.to_dict() == {}


def test_freeform_consecutive_failures_hitl_records_domain_lesson(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Freeform consecutive_action_failures HITL rescue extracts and records a domain lesson."""
    import asyncio
    import json
    from unittest.mock import patch
    from webai_local_server import local_webai_server_guided as srv

    store_file = tmp_path / "experience_lessons.json"
    md_file = tmp_path / "EXPERIENCE.md"
    monkeypatch.setenv("WEBAI_EXPERIENCE_STORE_PATH", str(store_file))
    monkeypatch.setenv("WEBAI_EXPERIENCE_MD_PATH", str(md_file))
    monkeypatch.setenv("WEBAI_SESSION_VARS_PATH", str(tmp_path / "session_vars.json"))
    monkeypatch.delenv("WEBAI_ARIA_SNAPSHOT_MODE", raising=False)

    class _WS:
        def __init__(self, start_msg: Dict[str, Any]) -> None:
            self.path = "/?key=test"
            self._incoming = [json.dumps(start_msg)]
            self.sent: List[Dict[str, Any]] = []
            self._hitl_triggered = False

        async def recv(self) -> str:
            if not self._incoming:
                raise RuntimeError("No more messages")
            return self._incoming.pop(0)

        async def send(self, payload: str) -> None:
            msg = json.loads(payload)
            self.sent.append(msg)
            if msg.get("type") == "command-request":
                name = msg.get("name", "")
                res: Any = None
                if name == "getCurrentUrl":
                    res = "https://portal.example.com/forms"
                elif name == "getTitle":
                    res = "Portal Forms"
                elif name == "getInteractiveElements":
                    res = []
                elif name == "getAriaSnapshot":
                    res = '- main:\n  - button "Submit"'
                elif name == "clickByRole":
                    res = {"error": "Element detached"}
                elif name == "request_human_intervention":
                    self._hitl_triggered = True
                    res = {
                        "audio_transcription": "Click the secondary submit button",
                        "telemetry": [
                            {
                                "action": "click",
                                "name": "Submit",
                                "locators": [{"type": "role", "value": "button", "name": "Submit"}],
                            }
                        ],
                    }
                self._incoming.append(
                    json.dumps(
                        {
                            "type": "command-response",
                            "taskId": msg.get("taskId"),
                            "index": msg.get("index", 0),
                            "result": json.dumps(res) if res is not None else "null",
                        }
                    )
                )

    round_state = {"idx": 0}

    async def _mock_llm(
        system: str,
        user: str,
        screenshot_base64: Any = None,
        settings: Any = None,
    ) -> str:
        idx = round_state["idx"]
        round_state["idx"] += 1
        if idx == 0:
            return json.dumps([{"action": "click", "ref": "e1"}])
        return json.dumps([{"action": "done", "summary": "Completed after HITL"}])

    ws = _WS(
        {
            "type": "task-start",
            "taskId": "t-hitl-lesson",
            "task": "Submit form on https://portal.example.com/forms",
            "snapshot": {"screenshot": None},
            "options": {},
        }
    )

    with patch.object(
        srv,
        "fetch_runtime_settings",
        return_value={"max_llm_rounds": "3", "max_actions_per_round": "3", "hitl_threshold": "1"},
    ), patch.object(srv, "llm_plan_chat", side_effect=_mock_llm), patch(
        "webai_playwright.hitl_memory_store.lookup_hitl_memory", return_value=[]
    ), patch(
        "webai_playwright.hitl_memory_store.save_hitl_memory", return_value=True
    ):
        asyncio.run(srv.handle_client(ws))

    assert ws._hitl_triggered is True
    lessons = load_domain_lessons("https://portal.example.com/forms", store_path=store_file)
    assert len(lessons) == 1
    assert "Click the secondary submit button" in lessons[0]["lesson"]
    assert md_file.exists()


# ==============================================================================
# 6. Noise Filtering & Sensitive PII Redaction (TDVC)
# ==============================================================================


@pytest.mark.parametrize(
    "blocker,voice,steps",
    [
        ("", "None", None),
        ("", "none", []),
        ("", "User completed actions manually.", []),
        ("", "", None),
        ("waitForText 'Dashboard' timed out after 10000ms", "None", []),
        (
            {"reason": "waitForRole button 'Continue' timed out after 15000ms"},
            "User completed actions...",
            [{"action": "waitForText", "target": "Continue"}],
        ),
    ],
)
def test_extract_lesson_from_rescue_filters_noise_without_calling_llm(
    blocker: Any,
    voice: Any,
    steps: Any,
) -> None:
    """extract_lesson_from_rescue returns '' for placeholder/raw-wait noise without calling llm_fn."""
    llm_called = False

    def _fail_if_called(prompt: str) -> str:
        nonlocal llm_called
        llm_called = True
        return "Should not be called"

    result = extract_lesson_from_rescue(blocker, voice, steps, llm_fn=_fail_if_called)
    assert result == ""
    assert llm_called is False


def test_extract_lesson_from_rescue_preserves_non_noise_long_blocker() -> None:
    """extract_lesson_from_rescue keeps existing long non-noise blocker summaries intact."""
    long_blocker = "A" * 240
    result = extract_lesson_from_rescue(long_blocker)
    assert long_blocker in result


@pytest.mark.parametrize(
    "noisy_lesson",
    [
        "",
        "   ",
        "None",
        "none",
        "User completed actions manually.",
        "User completed actions...",
        "waitForText 'Loading' timed out after 10000ms",
        "waitForRole button 'Submit' timed out after 5000ms",
    ],
)
def test_record_domain_lesson_skips_noise_without_writing_files(
    tmp_path: Path,
    noisy_lesson: str,
) -> None:
    """record_domain_lesson skips noisy/placeholder lessons and avoids writing JSON or EXPERIENCE.md."""
    store = tmp_path / "experience_lessons.json"
    md = tmp_path / "EXPERIENCE.md"

    res = record_domain_lesson(
        domain="https://app.example.com/form",
        lesson=noisy_lesson,
        evidence="waitForText timeout",
        source="hitl",
        store_path=store,
        markdown_path=md,
    )
    assert res.get("skipped") is True
    assert not store.exists()
    assert not md.exists()


def test_extract_and_record_redacts_phone_and_otp_preserving_timestamps(tmp_path: Path) -> None:
    """Phone numbers and OTP/PIN codes are redacted in both voice and steps while keeping timestamps."""
    store = tmp_path / "experience_lessons.json"
    md = tmp_path / "EXPERIENCE.md"

    blocker = "waitForText 'Verified' timed out after 10000ms"
    voice = (
        "Call +91 9876543210 or 98765-43210 or (555) 123-4567, wait 10000ms, "
        "then enter OTP: 482910 and PIN: 7391."
    )
    steps: List[Dict[str, Any]] = [
        {"action": "type", "name": "Phone Number", "value": "+91 9876543210"},
        {"action": "type", "label": "OTP", "value": "482910"},
        {"action": "type", "target": "Verification Code", "value": "918273"},
        {"action": "type", "name": "PIN: 7391", "value": "7391"},
        {"action": "type", "label": "Passcode", "value": "554433"},
        {"action": "click", "name": "Verify"},
    ]

    summary = extract_lesson_from_rescue(blocker, voice, steps)
    assert summary != ""
    assert "[REDACTED_PHONE]" in summary
    assert "[REDACTED_OTP]" in summary
    assert "10000ms" in summary
    for secret in ("9876543210", "98765-43210", "(555) 123-4567", "482910", "918273", "7391", "554433"):
        assert secret not in summary

    saved = record_domain_lesson(
        domain="https://auth.example.com/verify",
        lesson=summary,
        evidence="Failed on OTP: 482910 for +91 9876543210",
        source="hitl",
        store_path=store,
        markdown_path=md,
    )
    assert saved.get("skipped") is not True
    assert store.exists()
    assert md.exists()

    json_text = store.read_text(encoding="utf-8")
    md_text = md.read_text(encoding="utf-8")
    for blob in (json_text, md_text):
        assert "[REDACTED_PHONE]" in blob
        assert "[REDACTED_OTP]" in blob
        assert "10000ms" in blob
        for secret in ("9876543210", "98765-43210", "(555) 123-4567", "482910", "918273", "7391", "554433"):
            assert secret not in blob


def test_reusable_actionable_lesson_with_pii_saves_and_deduplicates(tmp_path: Path) -> None:
    """Reusable actionable lessons redact PII cleanly and deduplicate across episodes."""
    store = tmp_path / "experience_lessons.json"
    md = tmp_path / "EXPERIENCE.md"

    first = record_domain_lesson(
        domain="https://portal.example.com/login",
        lesson="Wait 10000ms, enter phone +91 9876543210 and OTP: 482910, then click Submit.",
        evidence="Episode 1",
        source="hitl",
        store_path=store,
        markdown_path=md,
    )
    assert first["occurrences"] == 1
    assert "[REDACTED_PHONE]" in first["lesson"]
    assert "[REDACTED_OTP]" in first["lesson"]

    second = record_domain_lesson(
        domain="portal.example.com",
        lesson="Wait 10000ms, enter phone (555) 123-4567 and OTP: 112233, then click Submit.",
        evidence="Episode 2",
        source="hitl",
        store_path=store,
        markdown_path=md,
    )
    assert second["occurrences"] == 2

    loaded = load_domain_lessons("portal.example.com", max_lessons=10, store_path=store)
    assert len(loaded) == 1
    md_text = md.read_text(encoding="utf-8")
    assert "Occurrences: 2" in md_text
    assert "9876543210" not in md_text
    assert "482910" not in md_text
    assert "112233" not in md_text

