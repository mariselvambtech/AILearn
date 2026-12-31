"""Offline regressions for search progress, private pauses and evidence-gated lessons."""
import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from webai_local_server import local_webai_server_guided as srv
from webai_local_server.task_progress import TaskProgressLedger
from webai_local_server.experience_validator import ADVICE, RecoveryCandidate, eligible_lesson
from webai_playwright.plugins.intervention_privacy import is_private, safe_memory
from test_hitl_checkpoint_and_guards import _MockWebSocket

TASK = 'Search for "red shirt with black stripes". Click the first matching shirt to open its product page. Extract the price from the product page.'
URL = 'https://shop.example.test/search?q=red+shirt+with+black+stripes'
RESULTS = '- heading "Showing 1 – 40 of 700 results for red shirt with black stripes"\n- link "Red striped shirt ₹499"'
DETAIL = '- heading "Red striped shirt"\n- text: ₹499\n- button "Add to cart"'
REPEAT = {'action': 'type', 'text': 'RED SHIRT WITH BLACK STRIPES', 'target': {'by': 'placeholder', 'placeholder': 'Search'}}


def test_progress_requires_current_evidence() -> None:
    """Suggestions alone do not complete search; a listing price is insufficient."""
    ledger = TaskProgressLedger(TASK)
    ledger.observe(URL, '- textbox "Search"')
    assert not ledger.reject(REPEAT)
    ledger.observe(URL + '&tracking=1', RESULTS)
    assert ledger.reject(REPEAT)
    assert ledger.reject({'action': 'press_key', 'key': 'Enter'})
    assert ledger.reject({'action': 'done', 'summary': '₹499'})
    ledger.observe('https://shop.example.test/', '- textbox "Search"')
    assert not ledger.reject(REPEAT)
    ledger.observe(URL, RESULTS)
    ledger.observe('https://shop.example.test/item', DETAIL)
    assert ledger.reject({'action': 'done', 'summary': '₹499'})
    ledger.extracted('₹499')
    assert ledger.reject({'action': 'done', 'summary': '₹100'})
    assert not ledger.reject({'action': 'done', 'summary': 'Red striped shirt ₹499'})
    ledger.observe('https://shop.example.test/other', DETAIL)
    assert ledger.reject({'action': 'done', 'summary': '₹499'})


def test_lesson_requires_observed_transition() -> None:
    """Only a verified dismissal may be reused for an equivalent obstruction."""
    before = RESULTS + '\n- listbox "Suggestions"'
    steps = [{'action': 'click', 'name': 'Close Dialog (X)'}]
    candidate = RecoveryCandidate.capture(URL, before, 'SELECT_PRODUCT', steps, 'Thank you.')
    assert candidate and not candidate.verify(URL, before, 'SELECT_PRODUCT')
    assert not candidate.verify(URL, '', 'SELECT_PRODUCT')
    assert candidate.verify(URL, RESULTS, 'SELECT_PRODUCT')
    row = {'source': 'verified_search_dismissal', 'lesson': ADVICE}
    assert eligible_lesson(row, 'SELECT_PRODUCT', before)
    assert not eligible_lesson(row, 'SELECT_PRODUCT', RESULTS)
    assert not eligible_lesson(row, 'SEARCH', before)
    assert not eligible_lesson({'lesson': 'Thank you.'}, 'SELECT_PRODUCT', before)
    assert not RecoveryCandidate.capture(URL, before, 'SELECT_PRODUCT', [], "I don't know.")


def test_private_data_never_reusable() -> None:
    """Reject sensitive and fragmented typing before replay or persistence."""
    assert is_private('Please log in manually') and is_private('Enter OTP')
    assert not is_private('Close search suggestions')
    assert not safe_memory({'learned_steps_json': [{'action': 'type', 'value': '5'}]})
    assert not safe_memory({'voice_context': 'Login', 'learned_steps_json': [{'action': 'click'}]})


@pytest.mark.asyncio
async def test_media5_replan_without_repeat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A duplicate search batch must not execute or finish on listing evidence."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('WEBAI_SESSION_VARS_PATH', str(tmp_path / 'vars.json'))
    state = {'url': URL}
    def open_detail(_: dict) -> bool:
        state['url'] = 'https://shop.example.test/item'
        return True
    ws = _MockWebSocket({'type': 'task-start', 'taskId': 'offline', 'task': TASK, 'snapshot': {'screenshot': 'old'}, 'options': {}}, {
        'getCurrentUrl': lambda _: state['url'], 'getTitle': 'Store', 'getInteractiveElements': [],
        'getAriaSnapshot': lambda _: RESULTS if state['url'] == URL else DETAIL,
        'clickByText': open_detail, 'extract_text': '₹499',
    })
    plans = [[REPEAT, {'action': 'press_key', 'key': 'Enter'}],
             [{'action': 'click', 'target': {'by': 'text', 'text': 'Red striped shirt'}}],
             [{'action': 'extract_text', 'target': {'by': 'text', 'text': '₹499'}}],
             [{'action': 'done', 'summary': 'Red striped shirt ₹499'}]]
    with patch.object(srv, 'fetch_runtime_settings', return_value={'max_llm_rounds': '4'}), patch.object(
        srv, 'llm_plan_chat', side_effect=[json.dumps(p) for p in plans]
    ) as llm, patch.object(srv, '_save_txt_extraction'), patch.object(srv, '_save_excel_extraction'), patch.object(
        srv, '_save_word_extraction'
    ), patch.object(srv, '_record_extracted_file'), patch.object(srv, 'load_domain_lessons', return_value=[]):
        await srv.handle_client(ws)
    names = [m.get('name') for m in ws.sent_messages]
    assert 'typeByPlaceholder' not in names and 'pressKey' not in names
    assert 'SELECT_PRODUCT' in llm.call_args_list[1].args[1]
    assert all(c.kwargs.get('screenshot_base64') != 'old' for c in llm.call_args_list[1:])
    assert 'extract_text' in names and ws.sent_messages[-1]['success']


@pytest.mark.asyncio
async def test_private_panel_real_browser() -> None:
    """Simulate a private pause without using a live site or any real account data."""
    from playwright.async_api import async_playwright
    from webai_playwright.plugins.hitl_plugin import HITLPlugin
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.goto('data:text/html,<input id="field">')
            plugin = HITLPlugin()
            pause = asyncio.create_task(plugin.trigger_intervention(page, {'message': 'Log in manually'}, timeout_sec=8))
            await page.locator('#webai-hitl-resume-btn').wait_for(timeout=5000)
            await page.locator('#field').fill('synthetic')
            assert await page.evaluate('() => !window.__webai_type_handler && !window.__webai_telemetry')
            await page.locator('#webai-hitl-resume-btn').click()
            assert await pause == {'action': 'observer_mode_complete', 'status': 'resolved', 'private': True}
            assert page.context._webai_hitl_state['telemetry'] == []
        finally:
            await browser.close()


def test_offline_loop_scope_and_price_refresh() -> None:
    """Reject only completed actions, allow unrelated tasks and invalidate changed prices."""
    general = TaskProgressLedger('Search for "a" and then search for "b"')
    assert not general.reject(REPEAT)
    ledger = TaskProgressLedger(TASK)
    ledger.observe(URL, RESULTS)
    assert not ledger.reject({'action': 'press_key', 'key': 'Escape'})
    assert not ledger.reject({'action': 'click', 'target': {'by': 'role', 'role': 'link', 'name': 'Next'}})
    ledger.observe(URL.replace('/search', '/item'), DETAIL)
    ledger.extracted('₹499')
    ledger.observe(URL.replace('/search', '/item'), DETAIL.replace('499', '4999'))
    assert ledger.reject({'action': 'done', 'summary': '₹499'})


def test_filler_and_memory_boundaries() -> None:
    """Filter noise at entry and typed memories from both API and local paths."""
    from webai_playwright import hitl_memory_store as store
    from webai_local_server.experience_store import extract_lesson_from_rescue
    assert not extract_lesson_from_rescue('', 'Thank you. Please.', [])
    assert not extract_lesson_from_rescue('', "I don't know.", [])
    bad = [{'action': 'type', 'value': 'synthetic'}]
    with patch.object(store, '_save_to_local_file') as write, patch.object(store.requests, 'post') as post:
        assert not store.save_hitl_memory(URL, '', bad)
        write.assert_not_called()
        post.assert_not_called()
    with patch.object(store.requests, 'get') as get, patch.object(store, '_lookup_from_local_file') as local:
        local.return_value = get.return_value.json.return_value = [{'learned_steps_json': bad}]
        get.return_value.status_code = 200
        assert store.lookup_hitl_memory(URL) == []
        get.return_value.status_code = 503
        assert store.lookup_hitl_memory(URL) == []


@pytest.mark.asyncio
async def test_private_pause_then_verified_recovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate private login, duplicate search, overlay dismissal and fresh detail evidence."""
    monkeypatch.setenv('WEBAI_SESSION_VARS_PATH', str(tmp_path / 'vars.json'))
    pages = iter(['https://shop.example.test/', URL, URL, URL, 'https://shop.example.test/item'])
    overlay = RESULTS + '\n- listbox "Suggestions"'
    snapshots = iter(['- dialog "Login"', overlay, overlay, RESULTS, DETAIL])
    responses = iter([{'status': 'resolved', 'private': True, 'telemetry': [{'action': 'type', 'value': 'synthetic'}]},
                      {'status': 'resolved', 'telemetry': [{'action': 'click', 'name': 'Close Dialog (X)'}]}])
    ws = _MockWebSocket({'type': 'task-start', 'taskId': 'private', 'task': 'Log in manually. ' + TASK,
                         'options': {}, 'snapshot': {'screenshot': 'old'}}, {
        'getCurrentUrl': lambda _: next(pages), 'getTitle': 'Store', 'getInteractiveElements': [],
        'getAriaSnapshot': lambda _: next(snapshots), 'request_help': lambda _: next(responses),
        'clickByText': True, 'extract_text': '₹499'})
    plans = [[{'action': 'request_help', 'message': 'Please assist'}], [REPEAT],
             [{'action': 'request_help', 'message': 'Dismiss suggestions'}],
             [{'action': 'click', 'target': {'by': 'text', 'text': 'Red striped shirt'}}],
             [{'action': 'extract_text', 'target': {'by': 'text', 'text': '₹499'}},
              {'action': 'done', 'summary': 'Red striped shirt ₹499'}]]
    with patch.object(srv, 'fetch_runtime_settings', return_value={'max_llm_rounds': '5'}), patch.object(
        srv, 'llm_plan_chat', side_effect=[json.dumps(p) for p in plans]
    ) as llm, patch.object(srv, '_save_txt_extraction'), patch.object(srv, '_save_excel_extraction'), patch.object(
        srv, '_save_word_extraction'
    ), patch.object(srv, '_record_extracted_file'), patch.object(srv, 'record_domain_lesson') as save, patch.object(
        srv, 'load_domain_lessons', return_value=[{'lesson': 'unverified junk'}]
    ):
        await srv.handle_client(ws)
    assert ws.sent_messages[-1]['success']
    assert 'synthetic' not in str(llm.call_args_list) + str(ws.sent_messages)
    assert 'unverified junk' not in str(llm.call_args_list)
    assert save.call_count == 1 and save.call_args.kwargs['lesson'] == ADVICE
    assert all(c.kwargs['screenshot_base64'] is None for c in llm.call_args_list)
    assert 'SUBGOAL: ACTION' not in llm.call_args_list[-1].args[1]


@pytest.mark.asyncio
async def test_explicit_private_pause_precedes_planner() -> None:
    """Require explicit resume before any page observation or planner invocation."""
    task = 'Use the request_help action immediately so I can log in manually. ' + TASK
    ws = _MockWebSocket({'type': 'task-start', 'taskId': 'pause', 'task': task, 'options': {}}, {
        'getCurrentUrl': URL, 'request_help': {'status': 'cancelled'}, 'getAriaSnapshot': RESULTS,
    })
    with patch.object(srv, 'fetch_runtime_settings', return_value={'max_llm_rounds': '2'}), patch.object(
        srv, 'llm_plan_chat', return_value='[]'
    ) as planner:
        await srv.handle_client(ws)
    planner.assert_not_called()
    assert [m['name'] for m in ws.sent_messages if 'name' in m] == ['getCurrentUrl', 'request_help']
    assert ws.sent_messages[-1]['success'] is False


def test_unrelated_detail_cannot_complete() -> None:
    """Do not accept the price of an obviously unrelated product."""
    ledger = TaskProgressLedger(TASK)
    ledger.observe(URL, RESULTS)
    ledger.observe('https://shop.example.test/item', DETAIL.replace('Red striped shirt', 'Green trousers'))
    ledger.extracted('₹499')
    assert ledger.reject({'action': 'done', 'summary': 'Green trousers ₹499'})