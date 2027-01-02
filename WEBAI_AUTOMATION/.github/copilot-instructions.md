# WebAI Platform — AI Coding Assistant Instructions

This repository uses the **`memory-bank/`** folder as the **single source of truth** for architecture, invariants, current session state, and working rules. Do not guess or rely on prior assumptions when those docs are available.

## 1. Read First
Before planning, editing code, or running commands, read the relevant files in `memory-bank/`:
- **`memory-bank/AI_RULES.md`** — Mandatory working protocol (TDVC, Context Diet, Plugin Isolation, Modification Plan approval gates, doc/graph sync, safety).
- **`memory-bank/activeContext.md`** — Current session state, recent changes, and open bugs/tasks.
- **`memory-bank/progress.md`** — Feature status, known issues, and test coverage.
- **`memory-bank/systemPatterns.md`** — Architecture, 13-tier `LOCATOR_PRIORITY`, and core design patterns.
- **`memory-bank/decisionLog.md`** — Architectural decisions and guardrails (check before changing behavior).
- **`memory-bank/techContext.md`** — Tech stack, ports, env vars, and local setup.

## 2. Quick Environment Reference
Always use the local virtual environments (never global Python):
- API Server: `webai_api_server\venv\Scripts\python.exe`
- AI Server / Dashboard: `webai_local_server\.venv\Scripts\python.exe`
- Playwright Client / Graphify: `webai_playwright_python\.venv\Scripts\python.exe`

## 3. Core Non-Negotiables
- Never break the unified 13-tier `LOCATOR_PRIORITY` alignment (`fallback_helpers.py` ↔ `local_webai_server_guided.py`) or Guided Mode's LLM bypass.
- Always output a **Modification Plan** and wait for approval before modifying core files (`AI_RULES.md` Rule 10).
- Never modify existing test assertions to force a pass (`AI_RULES.md` Rule 7).
- Never commit changes or run destructive commands autonomously (`AI_RULES.md` Rule 6).