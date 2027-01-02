"""
TDVC suite for ``webai_playwright.storage_crud``: cookie CRUD, ``localStorage`` CRUD,
``sessionStorage`` CRUD, input/URL validation, and Decision 45 privacy fail-closed guards.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

from webai_playwright import storage_crud  # noqa: E402


class FakeTelemetry:
    """Minimal telemetry stub carrying ``private_task``."""

    def __init__(self, private_task: bool = False) -> None:
        self.private_task = private_task


class FakeContext:
    """Mock Playwright BrowserContext supporting modern keyword-arg ``clear_cookies``."""

    def __init__(self, initial_cookies: Optional[List[Dict[str, Any]]] = None) -> None:
        self._cookies: List[Dict[str, Any]] = [dict(c) for c in (initial_cookies or [])]
        self.cookie_read_calls: int = 0
        self.cookie_url_args: List[Any] = []
        self.added_batches: List[List[Dict[str, Any]]] = []
        self.clear_calls: List[Dict[str, Any]] = []

    async def cookies(self, urls: Optional[Union[str, Sequence[str]]] = None) -> List[Dict[str, Any]]:
        self.cookie_read_calls += 1
        self.cookie_url_args.append(urls)
        if urls is None:
            return [dict(c) for c in self._cookies]
        url_list = [urls] if isinstance(urls, str) else list(urls)
        matched: List[Dict[str, Any]] = []
        for cookie in self._cookies:
            c_url = str(cookie.get("url") or "")
            c_dom = str(cookie.get("domain") or "").lstrip(".")
            if any((c_url and u.startswith(c_url.rstrip("/"))) or (c_dom and c_dom in u) for u in url_list):
                matched.append(dict(cookie))
        return matched

    async def add_cookies(self, cookies: Sequence[Dict[str, Any]]) -> None:
        batch = [dict(c) for c in cookies]
        self.added_batches.append(batch)
        for item in batch:
            self._cookies = [
                c for c in self._cookies
                if not (
                    c.get("name") == item.get("name")
                    and c.get("domain") == item.get("domain")
                    and c.get("path") == item.get("path")
                    and c.get("url") == item.get("url")
                )
            ]
            self._cookies.append(item)

    async def clear_cookies(
        self,
        *,
        name: Optional[str] = None,
        domain: Optional[str] = None,
        path: Optional[str] = None,
    ) -> None:
        self.clear_calls.append({"name": name, "domain": domain, "path": path})
        if name is None and domain is None and path is None:
            self._cookies.clear()
            return
        self._cookies = [
            c for c in self._cookies
            if not (
                (name is None or c.get("name") == name)
                and (domain is None or c.get("domain") == domain)
                and (path is None or c.get("path") == path)
            )
        ]


class FakeLegacyContext:
    """Mock BrowserContext whose ``clear_cookies()`` rejects keyword arguments."""

    def __init__(self, initial_cookies: Optional[List[Dict[str, Any]]] = None) -> None:
        self._cookies: List[Dict[str, Any]] = [dict(c) for c in (initial_cookies or [])]
        self.add_calls: int = 0
        self.clear_calls: int = 0

    async def cookies(self) -> List[Dict[str, Any]]:
        return [dict(c) for c in self._cookies]

    async def add_cookies(self, cookies: Sequence[Dict[str, Any]]) -> None:
        self.add_calls += 1
        for item in cookies:
            self._cookies.append(dict(item))

    async def clear_cookies(self) -> None:
        self.clear_calls += 1
        self._cookies.clear()


class FakePage:
    """Mock Playwright Page with in-memory ``localStorage`` and ``sessionStorage``."""

    def __init__(
        self,
        context: Optional[Any] = None,
        url: str = "https://app.example.test/dashboard",
        raise_on_eval: Optional[Exception] = None,
    ) -> None:
        self.context = context
        self.url = url
        self.raise_on_eval = raise_on_eval
        self.local_storage: Dict[str, str] = {}
        self.session_storage: Dict[str, str] = {}
        self.eval_calls: int = 0

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        self.eval_calls += 1
        if self.raise_on_eval is not None:
            raise self.raise_on_eval
        if "localStorage" in script:
            store = self.local_storage
        elif "sessionStorage" in script:
            store = self.session_storage
        else:
            raise ValueError(f"Unexpected script: {script}")

        if "getItem" in script and "removeItem" not in script and "length" not in script:
            return store.get(arg)
        if "setItem" in script:
            k, v = arg
            store[str(k)] = str(v)
            return True
        if "removeItem" in script:
            existed = arg in store
            store.pop(arg, None)
            return existed
        if ".clear()" in script:
            count = len(store)
            store.clear()
            return count
        if ".length" in script and ".key(" in script:
            return dict(store)
        raise ValueError(f"Unhandled evaluation script: {script}")


# ---------------------------------------------------------------------------
# Cookie CRUD tests
# ---------------------------------------------------------------------------


def test_get_cookies_via_context_and_page_with_filters() -> None:
    ctx = FakeContext(
        [
            {"name": "sid", "value": "abc", "domain": "app.example.test", "path": "/"},
            {"name": "prefs", "value": "dark", "domain": "other.example.test", "path": "/"},
        ]
    )
    page = FakePage(context=ctx)

    all_res = asyncio.run(storage_crud.get_cookies(ctx))
    assert all_res == {
        "ok": True,
        "cookies": [
            {"name": "sid", "value": "abc", "domain": "app.example.test", "path": "/"},
            {"name": "prefs", "value": "dark", "domain": "other.example.test", "path": "/"},
        ],
        "count": 2,
    }

    filtered = asyncio.run(storage_crud.get_cookies(page, urls="https://app.example.test/home", name="sid"))
    assert filtered["ok"] is True
    assert filtered["count"] == 1
    assert filtered["cookies"][0]["value"] == "abc"
    assert ctx.cookie_url_args[-1] == "https://app.example.test/home"


def test_set_cookie_infers_url_from_page_without_path_conflict() -> None:
    ctx = FakeContext()
    page = FakePage(context=ctx, url="https://app.example.test/account")

    res = asyncio.run(storage_crud.set_cookie(page, "token", "xyz123", http_only=True, same_site="Lax"))
    assert res["ok"] is True
    cookie = res["cookie"]
    assert cookie["name"] == "token"
    assert cookie["value"] == "xyz123"
    assert cookie["url"] == "https://app.example.test/account"
    assert cookie["httpOnly"] is True
    assert cookie["secure"] is False
    assert cookie["sameSite"] == "Lax"
    # Playwright forbids combining `url` with `path` or `domain`.
    assert "path" not in cookie
    assert "domain" not in cookie
    assert len(ctx._cookies) == 1


def test_set_cookie_with_domain_and_optional_flags() -> None:
    ctx = FakeContext()
    res = asyncio.run(
        storage_crud.set_cookie(
            ctx,
            "csrf",
            "tkn",
            domain="example.test",
            path="/api",
            expires=1893456000.0,
            http_only=False,
            secure=True,
            same_site="Strict",
        )
    )
    assert res["ok"] is True
    assert res["cookie"] == {
        "name": "csrf",
        "value": "tkn",
        "domain": "example.test",
        "path": "/api",
        "expires": 1893456000.0,
        "httpOnly": False,
        "secure": True,
        "sameSite": "Strict",
    }


def test_set_cookie_validation_errors() -> None:
    ctx = FakeContext()
    blank_page = FakePage(context=ctx, url="about:blank")
    file_page = FakePage(context=ctx, url="file:///tmp/test.html")
    good_page = FakePage(context=ctx, url="https://example.test/")

    # Missing url/domain on context or non-http(s) page.url
    for target in (ctx, blank_page, file_page):
        err = asyncio.run(storage_crud.set_cookie(target, "a", "b"))
        assert err["ok"] is False
        assert "error" in err

    # Invalid cookie names (empty, whitespace, CR/LF/null)
    for bad_name in ("", "   ", "bad\rname", "bad\nname", "bad\x00name"):
        err = asyncio.run(storage_crud.set_cookie(good_page, bad_name, "val"))
        assert err["ok"] is False
        assert "error" in err

    # Invalid same_site
    err_ss = asyncio.run(storage_crud.set_cookie(good_page, "a", "b", same_site="Invalid"))
    assert err_ss["ok"] is False

    # Both url and domain supplied
    err_both = asyncio.run(
        storage_crud.set_cookie(good_page, "a", "b", url="https://example.test", domain="example.test")
    )
    assert err_both["ok"] is False
    assert ctx._cookies == []


def test_set_cookie_explicit_url_and_value_expires_validation() -> None:
    ctx = FakeContext()
    res = asyncio.run(
        storage_crud.set_cookie(ctx, "session", "ok_val", url="http://127.0.0.1:8080/home", same_site="None")
    )
    assert res["ok"] is True
    assert res["cookie"]["url"] == "http://127.0.0.1:8080/home"
    assert "path" not in res["cookie"]

    assert asyncio.run(storage_crud.set_cookie(ctx, "a", "bad\nval", url="https://example.test"))["ok"] is False
    assert asyncio.run(storage_crud.set_cookie(ctx, "a", "val", url="ftp://example.test"))["ok"] is False
    assert asyncio.run(storage_crud.set_cookie(ctx, "a", "val", url="https://example.test", expires=-5))["ok"] is False
    assert asyncio.run(storage_crud.set_cookie(ctx, "a", "val", url="https://example.test", expires=True))["ok"] is False


def test_get_cookies_urls_list_and_invalid_targets() -> None:
    ctx = FakeContext(
        [
            {"name": "sid", "value": "1", "domain": "a.test", "path": "/"},
            {"name": "sid", "value": "2", "domain": "b.test", "path": "/"},
        ]
    )
    res = asyncio.run(storage_crud.get_cookies(ctx, urls=["https://a.test/", "https://b.test/"]))
    assert res["ok"] is True
    assert res["count"] == 2
    assert ctx.cookie_url_args[-1] == ["https://a.test/", "https://b.test/"]

    assert asyncio.run(storage_crud.get_cookies(None))["ok"] is False
    assert asyncio.run(storage_crud.get_cookies(ctx, name=""))["ok"] is False
    assert asyncio.run(storage_crud.get_cookies(ctx, urls=""))["ok"] is False
    assert asyncio.run(storage_crud.clear_cookies(None))["ok"] is False


def test_delete_cookie_modern_context_uses_keyword_clear_cookies() -> None:
    ctx = FakeContext(
        [
            {"name": "sid", "value": "1", "domain": "a.test", "path": "/"},
            {"name": "sid", "value": "2", "domain": "b.test", "path": "/"},
            {"name": "keep", "value": "3", "domain": "a.test", "path": "/"},
        ]
    )
    res = asyncio.run(storage_crud.delete_cookie(ctx, "sid", domain="a.test", path="/"))
    assert res["ok"] is True
    assert ctx.clear_calls == [{"name": "sid", "domain": "a.test", "path": "/"}]
    assert len(ctx._cookies) == 2
    assert {c["value"] for c in ctx._cookies} == {"2", "3"}


def test_delete_cookie_legacy_fallback_and_skip_readd_when_empty() -> None:
    legacy = FakeLegacyContext(
        [
            {"name": "sid", "value": "1", "domain": "a.test", "path": "/"},
            {"name": "keep", "value": "2", "domain": "a.test", "path": "/"},
        ]
    )
    page = FakePage(context=legacy)

    res = asyncio.run(storage_crud.delete_cookie(page, "sid"))
    assert res["ok"] is True
    assert legacy.clear_calls == 1
    assert legacy.add_calls == 1
    assert legacy._cookies == [{"name": "keep", "value": "2", "domain": "a.test", "path": "/"}]

    # Deleting the last remaining cookie must NOT call add_cookies([])
    res2 = asyncio.run(storage_crud.delete_cookie(page, "keep"))
    assert res2["ok"] is True
    assert legacy.clear_calls == 2
    assert legacy.add_calls == 1
    assert legacy._cookies == []


def test_delete_cookie_with_url_scoping_and_clear_cookies() -> None:
    ctx = FakeContext(
        [
            {"name": "sid", "value": "app", "domain": ".example.test", "path": "/app"},
            {"name": "sid", "value": "other", "domain": "other.test", "path": "/"},
        ]
    )
    res = asyncio.run(storage_crud.delete_cookie(ctx, "sid", url="https://sub.example.test/app/settings"))
    assert res["ok"] is True
    assert ctx._cookies == [{"name": "sid", "value": "other", "domain": "other.test", "path": "/"}]

    bad_del = asyncio.run(storage_crud.delete_cookie(ctx, "bad\x00name"))
    assert bad_del["ok"] is False

    cleared = asyncio.run(storage_crud.clear_cookies(ctx))
    assert cleared == {"ok": True, "cleared": True}
    assert ctx._cookies == []


# ---------------------------------------------------------------------------
# localStorage & sessionStorage CRUD tests
# ---------------------------------------------------------------------------


def test_local_storage_full_crud_lifecycle() -> None:
    page = FakePage(context=FakeContext())
    page.session_storage["keep_me"] = "session_val"

    set_res = asyncio.run(storage_crud.set_local_storage(page, "theme", "dark"))
    assert set_res == {"ok": True, "key": "theme", "value": "dark"}

    # Coerces non-string values to str
    set_num = asyncio.run(storage_crud.set_local_storage(page, "retry_count", 3))
    assert set_num == {"ok": True, "key": "retry_count", "value": "3"}

    get_hit = asyncio.run(storage_crud.get_local_storage(page, "theme"))
    assert get_hit == {"ok": True, "key": "theme", "value": "dark", "exists": True}

    get_miss = asyncio.run(storage_crud.get_local_storage(page, "missing"))
    assert get_miss == {"ok": True, "key": "missing", "value": None, "exists": False}

    listed = asyncio.run(storage_crud.list_local_storage(page))
    assert listed == {
        "ok": True,
        "items": {"theme": "dark", "retry_count": "3"},
        "count": 2,
    }

    rem_hit = asyncio.run(storage_crud.remove_local_storage(page, "theme"))
    assert rem_hit == {"ok": True, "key": "theme", "removed": True}
    rem_miss = asyncio.run(storage_crud.remove_local_storage(page, "theme"))
    assert rem_miss == {"ok": True, "key": "theme", "removed": False}

    clr = asyncio.run(storage_crud.clear_local_storage(page))
    assert clr == {"ok": True, "cleared": True}
    assert page.local_storage == {}
    assert page.session_storage == {"keep_me": "session_val"}


def test_session_storage_full_crud_lifecycle() -> None:
    page = FakePage(context=FakeContext())
    page.local_storage["persist_me"] = "local_val"

    assert asyncio.run(storage_crud.set_session_storage(page, "step", 2)) == {
        "ok": True,
        "key": "step",
        "value": "2",
    }
    assert asyncio.run(storage_crud.get_session_storage(page, "step")) == {
        "ok": True,
        "key": "step",
        "value": "2",
        "exists": True,
    }
    assert asyncio.run(storage_crud.get_session_storage(page, "absent")) == {
        "ok": True,
        "key": "absent",
        "value": None,
        "exists": False,
    }
    assert asyncio.run(storage_crud.list_session_storage(page)) == {
        "ok": True,
        "items": {"step": "2"},
        "count": 1,
    }
    assert asyncio.run(storage_crud.remove_session_storage(page, "step")) == {
        "ok": True,
        "key": "step",
        "removed": True,
    }
    asyncio.run(storage_crud.set_session_storage(page, "tmp", "x"))
    assert asyncio.run(storage_crud.clear_session_storage(page)) == {"ok": True, "cleared": True}
    assert page.session_storage == {}
    assert page.local_storage == {"persist_me": "local_val"}


def test_web_storage_validation_and_eval_error_handling() -> None:
    ctx = FakeContext()
    page = FakePage(context=ctx)

    # Invalid keys rejected across local/session storage functions
    for bad_key in ("", "   ", "a\x00b"):
        assert asyncio.run(storage_crud.get_local_storage(page, bad_key))["ok"] is False
        assert asyncio.run(storage_crud.set_local_storage(page, bad_key, "v"))["ok"] is False
        assert asyncio.run(storage_crud.remove_local_storage(page, bad_key))["ok"] is False
        assert asyncio.run(storage_crud.get_session_storage(page, bad_key))["ok"] is False
        assert asyncio.run(storage_crud.set_session_storage(page, bad_key, "v"))["ok"] is False
        assert asyncio.run(storage_crud.remove_session_storage(page, bad_key))["ok"] is False

    # Passing a BrowserContext (lacks .evaluate) returns structured error
    assert asyncio.run(storage_crud.list_local_storage(ctx))["ok"] is False
    assert asyncio.run(storage_crud.list_session_storage(ctx))["ok"] is False
    assert asyncio.run(storage_crud.clear_local_storage(None))["ok"] is False

    # DOMException / evaluate failure returns structured error instead of crashing
    broken_page = FakePage(context=ctx, raise_on_eval=RuntimeError("SecurityError: Access is denied"))
    err = asyncio.run(storage_crud.get_local_storage(broken_page, "k"))
    assert err["ok"] is False
    assert "SecurityError" in err["error"]


# ---------------------------------------------------------------------------
# Decision 45 privacy fail-closed tests
# ---------------------------------------------------------------------------


def test_is_private_target_detection_variants() -> None:
    ctx = FakeContext()
    page = FakePage(context=ctx)
    assert storage_crud._is_private_target(page) is False
    assert storage_crud._is_private_target(page, private_task=True) is True

    # Unconfigured MagicMock must NOT falsely trigger `is True` checks
    assert storage_crud._is_private_target(MagicMock()) is False

    p_flag = FakePage(context=FakeContext())
    p_flag._webai_private_task = True
    assert storage_crud._is_private_target(p_flag) is True

    p_tel = FakePage(context=FakeContext())
    p_tel._webai_telemetry = FakeTelemetry(private_task=True)
    assert storage_crud._is_private_target(p_tel) is True

    ctx_flag = FakeContext()
    ctx_flag._webai_private_task = True
    assert storage_crud._is_private_target(FakePage(context=ctx_flag)) is True

    ctx_tel = FakeContext()
    ctx_tel._webai_telemetry = FakeTelemetry(private_task=True)
    assert storage_crud._is_private_target(FakePage(context=ctx_tel)) is True


@pytest.mark.parametrize(
    "mode",
    [
        "kwarg_private_task",
        "page_attr",
        "page_telemetry",
        "context_attr",
        "context_telemetry",
    ],
)
def test_all_read_list_operations_fail_closed_when_private(mode: str) -> None:
    ctx = FakeContext([{"name": "secret_sid", "value": "topsecret", "domain": "example.test", "path": "/"}])
    page = FakePage(context=ctx)
    page.local_storage["auth_token"] = "secret-local"
    page.session_storage["otp_code"] = "secret-session"

    kw: Dict[str, Any] = {}
    if mode == "kwarg_private_task":
        kw["private_task"] = True
    elif mode == "page_attr":
        page._webai_private_task = True
    elif mode == "page_telemetry":
        page._webai_telemetry = FakeTelemetry(private_task=True)
    elif mode == "context_attr":
        ctx._webai_private_task = True
    elif mode == "context_telemetry":
        ctx._webai_telemetry = FakeTelemetry(private_task=True)

    calls = [
        storage_crud.get_cookies(page, **kw),
        storage_crud.get_local_storage(page, "auth_token", **kw),
        storage_crud.list_local_storage(page, **kw),
        storage_crud.get_session_storage(page, "otp_code", **kw),
        storage_crud.list_session_storage(page, **kw),
    ]
    for coro in calls:
        res = asyncio.run(coro)
        assert res == {
            "ok": False,
            "privacy_blocked": True,
            "error": "Storage reads are disabled during private/auth-marked tasks (Decision 45).",
        }

    # Ensure zero underlying cookie reads or JS evaluations occurred
    assert ctx.cookie_read_calls == 0
    assert page.eval_calls == 0
