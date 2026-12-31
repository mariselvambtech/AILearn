---
trigger: always_on
description: Keep the local E2E Test Bench (test_bench_site/) and its E2E test cases in sync whenever new WebAI features or behavior changes are implemented.
---

## Test Bench Parity (`test_bench_site/`)

When adding a new functionality or modifying browser/automation behavior in this repository (and `test_bench_site/` is present):

1. **Follow `test_bench_site/EXTENDING.md`** as the blueprint for adding new labs, endpoints, and test cases.
2. **Extend the Test Bench Site (`test_bench_site/app.py` / `static/`):** Add a deterministic local route, UI control, or API endpoint covering the new feature whenever existing pages do not already exercise it (for example, a `/kb` multi-page docs lab when adding RAG).
3. **Add Respective Test Cases (`test_bench_site/e2e_verify.py`):** Every new functionality MUST have corresponding E2E test case(s) added in `test_bench_site/e2e_verify.py` (covering both happy-path and failure/guardrail behavior), plus sample steps or prompts in `test_bench_site/samples/` when applicable.
4. **Stay Website-Agnostic:** Never hardcode `test_bench_site` URLs, port `5050`, or test-site selectors inside core WebAI modules.
5. **Run Verification Before Concluding:** Execute `.\webai_playwright_python\.venv\Scripts\python.exe -m pytest test_bench_site\e2e_verify.py -v` and confirm all applicable tests pass.
