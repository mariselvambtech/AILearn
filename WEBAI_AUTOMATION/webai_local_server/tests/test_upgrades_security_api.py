"""
FastAPI TestClient & UI asset smoke tests for Upgrades & Security Control Plane.

Verifies API key enforcement, RBAC matrix (OPERATOR / DEVELOPER / ADMIN),
status-code mapping (200 / 400 / 401 / 403 / 404 / 409), and static SPA assets
(`index.html`, `app.js`, `styles.css`) for Phase 5.
"""

from __future__ import annotations

from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

from webai_dashboard import dashboard_server, security_scanner, upgrade_checker
from webai_dashboard.dashboard_server import app

client = TestClient(app)

API_KEY = "test-upgrades-security-key"
ADMIN_HEADERS = {"X-API-Key": API_KEY, "X-User-Role": "ADMIN"}
DEVELOPER_HEADERS = {"X-API-Key": API_KEY, "X-User-Role": "DEVELOPER"}
OPERATOR_HEADERS = {"X-API-Key": API_KEY, "X-User-Role": "OPERATOR"}


def _sample_security_scan() -> Dict[str, Any]:
    """Return a realistic unified security scan payload for mocked route tests."""
    return {
        "scanned_at": "2026-12-27T03:00:00+00:00",
        "repo_root": "/repo",
        "target_dir": "/repo",
        "tiers_scanned": ["dashboard"],
        "db_updated_at": "2026-12-27T02:00:00+00:00",
        "trivy_db": {
            "available": True,
            "status": "fresh",
            "db_updated_at": "2026-12-27T02:00:00+00:00",
            "path": "/cache/trivy/db/metadata.json",
            "error": None,
        },
        "tool_status": {
            "pip-audit": {"command": "pip-audit", "status": "available", "available": True, "path": "/bin/pip-audit"},
            "bandit": {"command": "bandit", "status": "available", "available": True, "path": "/bin/bandit"},
            "trivy": {"command": "trivy", "status": "available", "available": True, "path": "/bin/trivy"},
            "gitleaks": {"command": "gitleaks", "status": "missing", "available": False, "path": None},
        },
        "findings": [
            {
                "source": "pip-audit",
                "severity": "HIGH",
                "target": "fastapi==0.109.0",
                "issue_id": "CVE-2026-0001",
                "fix_available": "0.115.0",
                "summary": "Upgrade fastapi to 0.115.0",
                "action_type": "upgrade_package",
                "tier": "dashboard",
            }
        ],
        "summary": {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0},
        "total_findings": 1,
        "has_blocking_cves": True,
        "warnings": [],
        "errors": {},
    }


def _sample_upgrade_scan() -> Dict[str, Any]:
    """Return a realistic available upgrades payload for mocked route tests."""
    return {
        "runtimes": [
            {"name": "python", "tier": "system", "current_version": "3.11.9", "latest_version": None, "update_available": False, "kind": "runtime"},
            {"name": "node", "tier": "dashboard", "current_version": "20.11.0", "latest_version": None, "update_available": False, "kind": "runtime"},
            {"name": "playwright", "tier": "playwright_client", "current_version": "1.48.0", "latest_version": "1.49.0", "update_available": True, "kind": "runtime"},
        ],
        "packages": [
            {"name": "fastapi", "tier": "dashboard", "current_version": "0.109.0", "latest_version": "0.115.0", "specifier": "==0.109.0", "update_available": True, "kind": "package"},
        ],
        "tool_status": {
            "pip-audit": {"command": "pip-audit", "status": "available", "available": True, "path": "/bin/pip-audit"},
            "git": {"command": "git", "status": "available", "available": True, "path": "/bin/git"},
            "uv": {"command": "uv", "status": "available", "available": True, "path": "/bin/uv"},
        },
        "scanned_at": "2026-12-27T03:00:00+00:00",
        "warnings": [],
    }


def _sample_sandbox_run(*, all_green: bool = True) -> Dict[str, Any]:
    """Return a realistic 5-gate sandbox scorecard record."""
    return {
        "run_id": "run123456789",
        "target": "fastapi",
        "current_version": "0.109.0",
        "target_version": "0.115.0",
        "tier": "dashboard",
        "status": "passed" if all_green else "blocked",
        "impact_map": {
            "affected_files": [{"path": "webai_local_server/webai_dashboard/dashboard_server.py", "lines": [43]}],
            "affected_tests": [{"path": "webai_local_server/tests/test_dashboard_api.py", "lines": [25]}],
            "graph_nodes": ["dashboard_server.py"],
        },
        "gates": {
            "gate1_static_import": {"name": "gate1_static_import", "status": "passed", "passed": True, "errors": []},
            "gate2_security_scan": {"name": "gate2_security_scan", "status": "passed", "passed": True, "errors": []},
            "gate3_pytest_diff": {"name": "gate3_pytest_diff", "status": "passed" if all_green else "failed", "passed": all_green, "errors": [] if all_green else ["1 new failure"]},
            "gate4_golden_e2e": {"name": "gate4_golden_e2e", "status": "passed", "passed": True, "errors": []},
            "gate5_ai_triage": {
                "name": "gate5_ai_triage",
                "status": "skipped" if all_green else "ready",
                "passed": all_green,
                "needed": not all_green,
                "prompt_payload": None if all_green else {
                    "target": "fastapi",
                    "current_version": "0.109.0",
                    "target_version": "0.115.0",
                    "tier": "dashboard",
                    "failing_gates": ["gate3_pytest_diff"],
                    "tracebacks": {"gate3_pytest_diff": "AssertionError"},
                    "diffs": {},
                    "affected_snippets": [],
                    "suggested_prompt": "Analyze upgrade of fastapi",
                },
            },
        },
        "all_gates_green": all_green,
        "can_approve": all_green,
        "triage_payload": None if all_green else {"suggested_prompt": "Analyze upgrade of fastapi"},
        "warnings": [],
        "created_at": "2026-12-27T03:05:00+00:00",
    }


class TestUpgradesSecurityAuthAndRbac:
    """Verify 401/403/200/404/409 behavior on all Upgrades & Security endpoints."""

    def test_missing_api_key_returns_401_on_all_endpoints(self) -> None:
        assert client.post("/api/security/scan", json={}).status_code == 401
        assert client.get("/api/upgrades/scan").status_code == 401
        assert client.post(
            "/api/upgrades/run",
            json={"target": "fastapi", "target_version": "0.115.0", "tier": "dashboard"},
        ).status_code == 401
        assert client.post(
            "/api/upgrades/approve",
            json={"run_id": "run123456789"},
        ).status_code == 401
        assert client.post(
            "/api/upgrades/reject",
            json={"run_id": "run123456789"},
        ).status_code == 401

    def test_operator_role_forbidden_on_all_endpoints(self) -> None:
        assert client.post("/api/security/scan", json={}, headers=OPERATOR_HEADERS).status_code == 403
        assert client.get("/api/upgrades/scan", headers=OPERATOR_HEADERS).status_code == 403
        assert client.post(
            "/api/upgrades/run",
            json={"target": "fastapi", "target_version": "0.115.0", "tier": "dashboard"},
            headers=OPERATOR_HEADERS,
        ).status_code == 403
        assert client.post(
            "/api/upgrades/approve",
            json={"run_id": "run123456789"},
            headers=OPERATOR_HEADERS,
        ).status_code == 403
        assert client.post(
            "/api/upgrades/reject",
            json={"run_id": "run123456789"},
            headers=OPERATOR_HEADERS,
        ).status_code == 403

    def test_developer_can_scan_and_run_but_cannot_approve(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured_calls: List[Dict[str, Any]] = []

        def fake_security_scan(tiers: Any = None) -> Dict[str, Any]:
            captured_calls.append({"fn": "security", "tiers": tiers})
            return _sample_security_scan()

        def fake_upgrade_scan(check_pypi: bool = True) -> Dict[str, Any]:
            captured_calls.append({"fn": "upgrades_scan", "check_pypi": check_pypi})
            return _sample_upgrade_scan()

        def fake_run_sandbox(
            target: str,
            target_version: str,
            tier: str = "dashboard",
            dry_run: bool = False,
        ) -> Dict[str, Any]:
            captured_calls.append(
                {
                    "fn": "run_sandbox",
                    "target": target,
                    "target_version": target_version,
                    "tier": tier,
                    "dry_run": dry_run,
                }
            )
            return _sample_sandbox_run(all_green=True)

        monkeypatch.setattr(security_scanner, "run_security_scan", fake_security_scan)
        monkeypatch.setattr(upgrade_checker, "scan_available_upgrades", fake_upgrade_scan)
        monkeypatch.setattr(upgrade_checker, "run_upgrade_sandbox", fake_run_sandbox)

        sec_resp = client.post("/api/security/scan", json={"tiers": ["dashboard"]}, headers=DEVELOPER_HEADERS)
        assert sec_resp.status_code == 200
        assert sec_resp.json()["trivy_db"]["status"] == "fresh"
        assert sec_resp.json()["findings"][0]["issue_id"] == "CVE-2026-0001"

        scan_resp = client.get("/api/upgrades/scan?check_pypi=false", headers=DEVELOPER_HEADERS)
        assert scan_resp.status_code == 200
        assert len(scan_resp.json()["runtimes"]) == 3
        assert scan_resp.json()["packages"][0]["name"] == "fastapi"

        run_resp = client.post(
            "/api/upgrades/run",
            json={"target": "fastapi", "target_version": "0.115.0", "tier": "dashboard", "dry_run": True},
            headers=DEVELOPER_HEADERS,
        )
        assert run_resp.status_code == 200
        assert run_resp.json()["all_gates_green"] is True

        approve_resp = client.post(
            "/api/upgrades/approve",
            json={"run_id": "run123456789"},
            headers=DEVELOPER_HEADERS,
        )
        assert approve_resp.status_code == 403

        assert captured_calls == [
            {"fn": "security", "tiers": ["dashboard"]},
            {"fn": "upgrades_scan", "check_pypi": False},
            {"fn": "run_sandbox", "target": "fastapi", "target_version": "0.115.0", "tier": "dashboard", "dry_run": True},
        ]

    def test_run_upgrade_validates_empty_target_and_checker_errors(self, monkeypatch: pytest.MonkeyPatch) -> None:
        empty_resp = client.post(
            "/api/upgrades/run",
            json={"target": "   ", "target_version": "0.115.0", "tier": "dashboard"},
            headers=DEVELOPER_HEADERS,
        )
        assert empty_resp.status_code == 400

        def fake_bad_tier(**_kwargs: Any) -> Dict[str, Any]:
            raise upgrade_checker.UpgradeCheckerError("Unknown dependency tier: 'bogus'")

        monkeypatch.setattr(upgrade_checker, "run_upgrade_sandbox", fake_bad_tier)
        bad_tier_resp = client.post(
            "/api/upgrades/run",
            json={"target": "fastapi", "target_version": "0.115.0", "tier": "bogus"},
            headers=DEVELOPER_HEADERS,
        )
        assert bad_tier_resp.status_code == 400
        assert "Unknown dependency tier" in bad_tier_resp.json()["detail"]

    def test_admin_approve_status_mapping_200_409_404(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_approve_green(run_id: str, branch_name: Any = None) -> Dict[str, Any]:
            return {
                "run_id": run_id,
                "approved": True,
                "branch_name": branch_name or "upgrade/fastapi-0.115.0",
                "updated_files": ["webai_local_server/webai_dashboard/requirements.txt"],
                "message": "Prepared upgrade fastapi==0.115.0 on branch.",
            }

        monkeypatch.setattr(upgrade_checker, "approve_upgrade", fake_approve_green)
        ok_resp = client.post(
            "/api/upgrades/approve",
            json={"run_id": "run_green", "branch_name": "upgrade/fastapi-fix"},
            headers=ADMIN_HEADERS,
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["approved"] is True
        assert ok_resp.json()["branch_name"] == "upgrade/fastapi-fix"

        def fake_approve_blocked(run_id: str, branch_name: Any = None) -> Dict[str, Any]:
            _ = branch_name
            raise upgrade_checker.UpgradeGateBlockedError(f"Upgrade run '{run_id}' blocked; failing gates: gate3_pytest_diff")

        monkeypatch.setattr(upgrade_checker, "approve_upgrade", fake_approve_blocked)
        conflict_resp = client.post(
            "/api/upgrades/approve",
            json={"run_id": "run_red"},
            headers=ADMIN_HEADERS,
        )
        assert conflict_resp.status_code == 409
        assert "blocked" in conflict_resp.json()["detail"]

        def fake_approve_missing(run_id: str, branch_name: Any = None) -> Dict[str, Any]:
            _ = branch_name
            raise upgrade_checker.UpgradeNotFoundError(f"Upgrade run '{run_id}' not found")

        monkeypatch.setattr(upgrade_checker, "approve_upgrade", fake_approve_missing)
        missing_resp = client.post(
            "/api/upgrades/approve",
            json={"run_id": "missing_id"},
            headers=ADMIN_HEADERS,
        )
        assert missing_resp.status_code == 404

    def test_reject_endpoint_200_and_404(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_reject_ok(run_id: str, reason: Any = None) -> Dict[str, Any]:
            return {
                "run_id": run_id,
                "rejected": True,
                "status": "rejected",
                "reason": reason,
                "rejected_at": "2026-12-27T03:10:00+00:00",
            }

        monkeypatch.setattr(upgrade_checker, "reject_upgrade", fake_reject_ok)
        ok_resp = client.post(
            "/api/upgrades/reject",
            json={"run_id": "run_red", "reason": "Incompatible breaking change"},
            headers=DEVELOPER_HEADERS,
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["rejected"] is True

        def fake_reject_missing(run_id: str, reason: Any = None) -> Dict[str, Any]:
            _ = reason
            raise upgrade_checker.UpgradeNotFoundError(f"Upgrade run '{run_id}' not found")

        monkeypatch.setattr(upgrade_checker, "reject_upgrade", fake_reject_missing)
        missing_resp = client.post(
            "/api/upgrades/reject",
            json={"run_id": "unknown_id"},
            headers=DEVELOPER_HEADERS,
        )
        assert missing_resp.status_code == 404


class TestUpgradesSecurityStaticUiAssets:
    """Smoke checks ensuring SPA HTML/JS/CSS contain required Phase 5 controls and XSS guards."""

    def test_index_html_and_app_js_include_upgrades_security_controls(self) -> None:
        static_dir = dashboard_server.STATIC_DIR
        index_html = (static_dir / "index.html").read_text(encoding="utf-8")
        app_js = (static_dir / "app.js").read_text(encoding="utf-8")
        styles_css = (static_dir / "styles.css").read_text(encoding="utf-8")

        for element_id in (
            "dashboardNavTabs",
            "tabAutomations",
            "tabUpgradesSecurity",
            "automationsWorkspaceTab",
            "upgradesSecurityTab",
            "scanVulnerabilitiesBtn",
            "checkUpgradesBtn",
            "trivyFreshnessBadge",
            "securityToolBadges",
            "securityFindingsBody",
            "upgradePythonSelect",
            "upgradeNodeSelect",
            "upgradePlaywrightSelect",
            "upgradePackageSelect",
            "testUpgradeBtn",
            "upgradeScorecardSection",
            "gateCard_gate1_static_import",
            "gateCard_gate2_security_scan",
            "gateCard_gate3_pytest_diff",
            "gateCard_gate4_golden_e2e",
            "gateCard_gate5_ai_triage",
            "upgradeImpactMap",
            "approveUpgradeBtn",
            "discussUpgradeBtn",
            "rejectUpgradeBtn",
            "aiTriageModal",
            "copyTriagePromptBtn",
        ):
            assert element_id in index_html, f"Missing '{element_id}' in index.html"

        for js_token in (
            "/api/security/scan",
            "/api/upgrades/scan",
            "/api/upgrades/run",
            "/api/upgrades/approve",
            "/api/upgrades/reject",
            "Test Fix Upgrade",
            "test-fix-upgrade-btn",
            "canDevelopRole",
            "isAdminRole",
            "escapeHtml",
            "all_gates_green",
        ):
            assert js_token in app_js, f"Missing '{js_token}' in app.js"

        assert ".dashboard-nav-tabs" in styles_css
        assert ".gates-grid" in styles_css
        assert ".sev-pill.CRITICAL" in styles_css
        assert ".finding-row-suppressed" in styles_css

        for sup_id in (
            "showDismissedToggle",
            "suppressedCountBadge",
            "dismissAlertModal",
            "dismissReasonSelect",
            "dismissCommentInput",
            "confirmDismissAlertBtn",
            "findingsPaginationBar",
            "findingsPaginationSummary",
            "findingsPageSizeSelect",
            "findingsPrevBtn",
            "findingsPageIndicator",
            "findingsNextBtn",
            "findingsFilterBar",
            "findingsSearchInput",
            "findingsSeverityFilter",
            "findingsSourceFilter",
            "findingsTierFilter",
            "findingsClearFiltersBtn",
            "<th>File to Edit</th>",
            'colspan="10"',
        ):
            assert sup_id in index_html, f"Missing '{sup_id}' in index.html"

        for sup_token in (
            "/api/security/suppressions",
            "BANDIT_DISMISSAL_REASONS",
            "CVE_DISMISSAL_REASONS",
            "dismiss-alert-btn",
            "restore-suppression-btn",
            "openDismissModal",
            "restoreSuppression",
            "findingsPage",
            "findingsPageSize",
            "Showing 0 of 0",
            "findingsSearch",
            "findingsSeverity",
            "findingsSource",
            "findingsTier",
            "TIER_REQUIREMENTS_MAP",
            "resolveFindingFile",
            "isSecurityScanning",
            "setSecurityScanUiBusy",
            "isUpgradeRunning",
            "setUpgradeButtonsDisabled",
        ):
            assert sup_token in app_js, f"Missing '{sup_token}' in app.js"

        assert ".findings-pagination" in styles_css
        assert ".findings-filter-bar" in styles_css
        assert ".file-to-edit-cell" in styles_css
        assert ".is-readonly" in styles_css


class TestSecuritySuppressionsApi:
    """RBAC, validation, and lifecycle checks for /api/security/suppressions."""

    def test_suppressions_auth_and_rbac_matrix(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        store_path = tmp_path / "security_suppressions.json"
        monkeypatch.setattr(security_scanner, "DEFAULT_SUPPRESSIONS_PATH", store_path)

        # Missing API key -> 401
        assert client.get("/api/security/suppressions", headers={"X-User-Role": "ADMIN"}).status_code == 401
        assert client.post(
            "/api/security/suppressions",
            json={"source": "bandit", "issue_id": "B104", "target": "a.py:1", "reason": "false_positive"},
            headers={"X-User-Role": "ADMIN"},
        ).status_code == 401
        assert client.delete(
            "/api/security/suppressions/sup-123",
            headers={"X-User-Role": "ADMIN"},
        ).status_code == 401

        # OPERATOR -> 403 on all
        assert client.get("/api/security/suppressions", headers=OPERATOR_HEADERS).status_code == 403
        assert client.post(
            "/api/security/suppressions",
            json={"source": "bandit", "issue_id": "B104", "target": "a.py:1", "reason": "false_positive"},
            headers=OPERATOR_HEADERS,
        ).status_code == 403
        assert client.delete(
            "/api/security/suppressions/sup-123",
            headers=OPERATOR_HEADERS,
        ).status_code == 403

        # DEVELOPER -> 200 on GET, 403 on POST/DELETE
        dev_get = client.get("/api/security/suppressions", headers=DEVELOPER_HEADERS)
        assert dev_get.status_code == 200
        assert dev_get.json()["count"] == 0
        assert "bandit" in dev_get.json()["reasons_by_source"]
        assert client.post(
            "/api/security/suppressions",
            json={"source": "bandit", "issue_id": "B104", "target": "a.py:1", "reason": "false_positive"},
            headers=DEVELOPER_HEADERS,
        ).status_code == 403
        assert client.delete(
            "/api/security/suppressions/sup-123",
            headers=DEVELOPER_HEADERS,
        ).status_code == 403

    def test_admin_create_validate_and_restore_suppression(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        store_path = tmp_path / "security_suppressions.json"
        monkeypatch.setattr(security_scanner, "DEFAULT_SUPPRESSIONS_PATH", store_path)

        # Invalid reason or missing mandatory comment -> 422
        bad_reason = client.post(
            "/api/security/suppressions",
            json={"source": "bandit", "issue_id": "B104", "target": "a.py:1", "reason": "not_used"},
            headers=ADMIN_HEADERS,
        )
        assert bad_reason.status_code == 422

        missing_comment = client.post(
            "/api/security/suppressions",
            json={"source": "pip-audit", "issue_id": "CVE-2026-1", "target": "pkg==1.0", "reason": "tolerable_risk", "comment": ""},
            headers=ADMIN_HEADERS,
        )
        assert missing_comment.status_code == 422

        # ADMIN create -> 200
        created = client.post(
            "/api/security/suppressions",
            json={
                "source": "bandit",
                "issue_id": "B104",
                "target": "webai_local_server/webai_dashboard/dashboard_server.py:618",
                "tier": "dashboard",
                "reason": "mitigated",
                "comment": "Normalized to 127.0.0.1",
            },
            headers=ADMIN_HEADERS,
        )
        assert created.status_code == 200
        entry = created.json()["suppression"]
        assert entry["reason"] == "mitigated"
        assert entry["dismissed_by"] == "ADMIN"

        # GET lists the entry
        listed = client.get("/api/security/suppressions", headers=DEVELOPER_HEADERS)
        assert listed.status_code == 200
        assert listed.json()["count"] == 1

        # DELETE restores it, second DELETE returns 404
        deleted = client.delete(f"/api/security/suppressions/{entry['id']}", headers=ADMIN_HEADERS)
        assert deleted.status_code == 200
        assert deleted.json()["restored"] is True

        missing = client.delete(f"/api/security/suppressions/{entry['id']}", headers=ADMIN_HEADERS)
        assert missing.status_code == 404
