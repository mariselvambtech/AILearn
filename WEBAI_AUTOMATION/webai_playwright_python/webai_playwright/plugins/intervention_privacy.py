"""Privacy checks shared by browser pauses and the HITL storage boundary."""
import re
from typing import Any

_AUTH = re.compile(r'\b(?:log[ -]?in|sign[ -]?in|otp|one[ -]?time|verification code|pass(?:word|code)|credentials?|auth(?:entication)?|sso|captcha|phone|mobile number|2fa|mfa|pin)\b', re.I)


def is_private(text: str) -> bool:
    """Recognize authentication pauses before collecting actions or audio."""
    return bool(_AUTH.search(str(text).replace('_', ' ')))


def safe_memory(record: dict[str, Any]) -> bool:
    """Fail closed on legacy typed actions, private context and empty recoveries."""
    if not isinstance(record, dict) or is_private(str(record)):
        return False
    steps = record.get('learned_steps_json')
    return bool(isinstance(steps, list) and steps and all(
        isinstance(step, dict) and step.get('action') in ('click', 'scroll_page')
        for step in steps
    ))


# Presentation only: private pauses never install the learning-mode listeners.
RESUME_PANEL = r'''(privateMode, confirm) => {
    if (!document.body) return false;
    document.getElementById('webai-hitl-observer-panel')?.remove();
    if (window.__webai_resume_shortcut) window.removeEventListener('keydown', window.__webai_resume_shortcut, true);
    const panel = document.createElement('div');
    panel.id = 'webai-hitl-observer-panel';
    panel.style.cssText = `all:initial!important;display:block!important;position:fixed!important;
        right:12px!important;bottom:12px!important;width:min(320px,95vw)!important;
        box-sizing:border-box!important;padding:16px!important;background:#1e1e2e!important;
        color:#fff!important;border:2px solid #89b4fa!important;border-radius:12px!important;
        font:14px/1.5 system-ui,sans-serif!important;z-index:2147483647!important;
        pointer-events:auto!important;white-space:pre-line!important;box-shadow:0 6px 24px #0008!important`;
    panel.textContent = privateMode
        ? 'WebAI — Private assistance\nFinish sign-in manually. Input and voice capture are off.\n'
        : 'WebAI — Observer mode\nDemonstrate the action, then resume.\n';
    const button = document.createElement('button');
    button.id = 'webai-hitl-resume-btn';
    button.type = 'button';
    button.textContent = 'Resume AI';
    button.style.cssText = `all:initial!important;display:block!important;width:100%!important;
        box-sizing:border-box!important;min-height:46px!important;margin:10px 0!important;
        background:#89b4fa!important;color:#11111b!important;-webkit-text-fill-color:#11111b!important;
        font:bold 16px/1.4 system-ui,sans-serif!important;text-align:center!important;
        border:2px solid #fff!important;border-radius:8px!important;pointer-events:auto!important;cursor:pointer!important`;
    const highlight = on => button.style.setProperty('outline', on ? '3px solid #a6e3a1' : 'none', 'important');
    for (const name of ['focus','blur','mouseenter','mouseleave'])
        button.addEventListener(name, () => highlight(button.matches(':focus,:hover')));
    const status = document.createTextNode('Ctrl+Shift+Enter to resume');
    let pending = false;
    const resume = async e => {
        if (!e.isTrusted || pending) return;
        e.preventDefault();
        e.stopPropagation();
        pending = true;
        button.textContent = 'Resuming…';
        try {
            await confirm(e);
        } catch {
            pending = false;
            button.textContent = 'Retry Resume AI';
            status.data = 'Confirmation unavailable. Still paused.';
        }
    };
    button.addEventListener('click', resume);
    window.__webai_resume_shortcut = e => {
        if (e.ctrlKey && e.shiftKey && e.key === 'Enter' && !e.repeat) resume(e);
    };
    window.addEventListener('keydown', window.__webai_resume_shortcut, true);
    panel.append(button, status);
    document.body.appendChild(panel);
    const r = button.getBoundingClientRect();
    return typeof window.resumeWebAI === 'function' && r.height >= 40 && r.width > 0 &&
        document.elementFromPoint(r.x + r.width/2, r.y + r.height/2) === button;
}'''

PRIVATE_PANEL = "() => (" + RESUME_PANEL + ")(true, () => window.resumeWebAI({status:'resolved', targetTag:'RESUME_AI'}))"