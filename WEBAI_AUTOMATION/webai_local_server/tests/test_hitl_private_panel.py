"""Chromium regressions for private human confirmation, without real credentials."""
import asyncio
from contextlib import suppress
from unittest.mock import patch

import pytest
from playwright.async_api import async_playwright, expect
from webai_local_server import local_webai_server_guided as server
from webai_playwright.plugins.hitl_plugin import HITLPlugin

BUTTON = '#webai-hitl-resume-btn'
HTML = '''<style>button {all:unset!important; display:none!important; color:transparent!important;
pointer-events:none!important} div {font-size:0!important}</style>
<input><section style="position:fixed;inset:0;background:#2228;z-index:999999"></section>'''


@pytest.mark.asyncio
async def test_private_resume_after_replacement_and_navigation(capsys: pytest.CaptureFixture[str]) -> None:
    """Exercise consecutive pauses, hostile styles, replacement, reload, tabs and shortcut."""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        context = await browser.new_context()
        page = await context.new_page()
        await page.context.route('https://shop.test/**', lambda route: route.fulfill(content_type='text/html', body=HTML))
        await page.goto('https://shop.test/start')
        plugin = HITLPlugin()
        try:
            with patch.object(plugin, '_speak_tts_cue_async') as speak:
                for keyboard in (False, True):
                    task = asyncio.create_task(plugin.trigger_intervention(page, {'private': True}, timeout_sec=12))
                    try:
                        button = page.locator(BUTTON)
                        await expect(button).to_be_visible(timeout=2500)
                        await expect(button).to_have_css('pointer-events', 'auto')
                        assert await button.evaluate('b => getComputedStyle(b).color !== getComputedStyle(b).backgroundColor && b.offsetHeight >= 40')
                        await button.click(trial=True, timeout=2000)
                        await button.evaluate('b => b.click()')
                        assert not task.done()
                        await page.evaluate('document.body.replaceChildren()')
                        await expect(button).to_be_visible(timeout=3500)
                        await page.goto('https://shop.test/after')
                        await expect(button).to_be_visible(timeout=3500)
                        assert await page.evaluate('!window.__webai_type_handler && !window.__webai_telemetry')
                        if keyboard:
                            other = await page.context.new_page()
                            await other.goto('https://shop.test/tab')
                            await expect(other.locator(BUTTON)).to_be_visible(timeout=3500)
                            await other.keyboard.press('Control+Shift+Enter')
                        else:
                            await button.click(timeout=2000)
                        assert await asyncio.wait_for(task, 3) == {'status':'resolved','action':'observer_mode_complete','private':True}
                        for tab in page.context.pages:
                            await expect(tab.locator(BUTTON)).to_have_count(0)
                    finally:
                        if not task.done():
                            task.cancel()
                            with suppress(asyncio.CancelledError):
                                await task
                assert speak.call_count == 2
                assert 'Ctrl+Shift+Enter' in capsys.readouterr().out
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_timeout_and_cancellation_never_resume() -> None:
    """Timeout and cancellation must remove both panel and shortcut, never confirm."""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        try:
            page = await browser.new_page()
            await page.goto('data:text/html,<main>Waiting</main>')
            plugin = HITLPlugin()
            with patch.object(plugin, '_speak_tts_cue_async'):
                with pytest.raises(RuntimeError, match='without manual confirmation'):
                    await plugin.trigger_intervention(page, {'private': True}, timeout_sec=.15)
                task = asyncio.create_task(plugin.trigger_intervention(page, {'private': True}))
                await expect(page.locator(BUTTON)).to_be_visible()
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                assert await page.evaluate('!window.__webai_resume_shortcut && !document.querySelector("#webai-hitl-observer-panel")')
        finally:
            await browser.close()