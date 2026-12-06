/**
 * WebAI Automation Dashboard — front-end application logic.
 *
 * Dependency-free SPA that talks to the dashboard server (same origin):
 *  - Login/register (API key persisted in localStorage)
 *  - Automation card grid with Run / View Steps / Delete actions
 *  - Import recording via multipart upload
 *  - Executions table with live status polling
 *  - Per-execution logs viewer
 */
"use strict";

// ===== State =====
const state = {
    apiKey: localStorage.getItem("webai_api_key") || null,
    username: localStorage.getItem("webai_username") || null,
    accessToken: localStorage.getItem("webai_access_token") || null,
    user: (() => {
        try {
            const raw = localStorage.getItem("webai_user");
            return raw ? JSON.parse(raw) : null;
        } catch {
            return null;
        }
    })(),
    automations: [],
    skills: [],                // all loaded synthesized skills
    pendingRunId: null,        // automation id awaiting run confirmation
    pendingDeleteId: null,    // automation id awaiting delete confirmation
    executionsTimer: null,     // polling timer for executions table
    stepsCache: {},            // automationId -> steps array (modal perf cache)
    trackedRuns: {},           // run_id -> { name, status } (live process tracker)
};

// ===== DOM helpers =====
const $ = (id) => document.getElementById(id);

function showModal(id) { $(id).classList.remove("hidden"); }
function hideModal(id) { $(id).classList.add("hidden"); }

function toast(message, kind = "info", durationMs = 4500) {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = message;
    $("toastContainer").appendChild(el);
    setTimeout(() => el.remove(), durationMs);
}

function escapeHtml(value) {
    // DOM-based escaping: robust and immune to source-formatting issues
    const div = document.createElement("div");
    div.textContent = String(value ?? "");
    return div.innerHTML;
}


// ===== API client =====
async function api(path, options = {}) {
    const headers = options.headers ? { ...options.headers } : {};
    if (state.apiKey) headers["X-API-Key"] = state.apiKey;
    if (state.accessToken) headers["Authorization"] = `Bearer ${state.accessToken}`;
    if (state.user && state.user.role) headers["X-User-Role"] = state.user.role;
    if (options.json !== undefined) {
        headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(options.json);
        delete options.json;
    }
    const resp = await fetch(path, { ...options, headers });
    let data = null;
    try { data = await resp.json(); } catch { /* non-JSON body */ }
    if (!resp.ok) {
        const detail = data && data.detail ? data.detail : `HTTP ${resp.status}`;
        const err = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
        err.status = resp.status;
        throw err;
    }
    return data;
}

// ===== Health badges =====
async function refreshHealth() {
    try {
        const health = await api("/api/health");
        setBadge("badgeApi", health.api_server);
        setBadge("badgeAi", health.ai_server);
        setBadge("badgeOllama", health.ollama);
    } catch {
        setBadge("badgeApi", "offline");
        setBadge("badgeAi", "offline");
        setBadge("badgeOllama", "offline");
    }
}

function setBadge(id, status) {
    const badge = $(id);
    badge.classList.remove("online", "offline");
    badge.classList.add(status === "online" ? "online" : "offline");
}

// ===== RBAC & Auth =====
function getEffectiveRole() {
    if (state.user && state.user.role) {
        return String(state.user.role).toUpperCase();
    }
    return "ADMIN";
}

function isAdminRole() {
    return getEffectiveRole() === "ADMIN";
}

function canDevelopRole() {
    const role = getEffectiveRole();
    return role === "ADMIN" || role === "DEVELOPER";
}

function setSession(apiKey, username, accessToken = null, user = null) {
    state.apiKey = apiKey;
    state.username = username || (user && user.email) || null;
    state.accessToken = accessToken || null;
    state.user = user || null;
    localStorage.setItem("webai_api_key", apiKey);
    if (state.username) localStorage.setItem("webai_username", state.username);
    else localStorage.removeItem("webai_username");
    if (state.accessToken) localStorage.setItem("webai_access_token", state.accessToken);
    else localStorage.removeItem("webai_access_token");
    if (state.user) localStorage.setItem("webai_user", JSON.stringify(state.user));
    else localStorage.removeItem("webai_user");
    renderAuthArea();
    applyRbacUI();
}

function clearSession() {
    state.apiKey = null;
    state.username = null;
    state.accessToken = null;
    state.user = null;
    localStorage.removeItem("webai_api_key");
    localStorage.removeItem("webai_username");
    localStorage.removeItem("webai_access_token");
    localStorage.removeItem("webai_user");
    renderAuthArea();
    applyRbacUI();
}

function renderAuthArea() {
    const loggedIn = Boolean(state.apiKey || state.accessToken);
    $("loginBtn").hidden = loggedIn;
    $("logoutBtn").hidden = !loggedIn;
    $("userChip").classList.toggle("hidden", !loggedIn);
    $("settingsBtn").classList.toggle("hidden", !loggedIn);

    const displayEl = $("userDisplayName");
    const roleEl = $("userRoleBadge");
    const deptEl = $("userDept");
    const dnEl = $("userLdapDn");

    if (!loggedIn) return;

    if (state.user) {
        const role = getEffectiveRole();
        displayEl.textContent = state.user.full_name || state.user.email || state.username || "SSO User";
        roleEl.textContent = role;
        roleEl.className = `role-badge role-${role.toLowerCase()}`;
        roleEl.classList.remove("hidden");

        if (state.user.department) {
            deptEl.textContent = state.user.department;
            deptEl.classList.remove("hidden");
        } else {
            deptEl.classList.add("hidden");
        }

        if (state.user.ldap_dn) {
            dnEl.textContent = state.user.ldap_dn;
            dnEl.title = state.user.ldap_dn;
            dnEl.classList.remove("hidden");
        } else {
            dnEl.classList.add("hidden");
        }
    } else {
        displayEl.textContent = state.username ? `@${state.username}` : "API key session";
        roleEl.classList.add("hidden");
        deptEl.classList.add("hidden");
        dnEl.classList.add("hidden");
    }
}

function applyRbacUI() {
    const allowDelete = isAdminRole();
    const allowDevelop = canDevelopRole();

    if ($("autonomousBtn")) {
        $("autonomousBtn").classList.toggle("hidden", !allowDevelop);
    }
    if ($("recordBtn")) {
        $("recordBtn").classList.toggle("hidden", !allowDevelop);
    }
    if ($("importBtn")) {
        $("importBtn").classList.toggle("hidden", !allowDevelop);
    }
    if ($("saveSettingsBtn")) {
        $("saveSettingsBtn").disabled = !allowDelete;
        $("saveSettingsBtn").classList.toggle("hidden", !allowDelete);
    }
    if ($("settingsRbacNotice")) {
        $("settingsRbacNotice").textContent = allowDelete
            ? "ADMIN role active — changes save live to the runtime configuration store."
            : `Read-only view (${getEffectiveRole()} role) — ADMIN role is required to modify runtime settings.`;
    }
}

async function handleSsoLogin(event) {
    event.preventDefault();
    $("authError").classList.add("hidden");
    const submitBtn = $("ssoSubmitBtn");
    submitBtn.disabled = true;
    submitBtn.textContent = "Signing in…";
    try {
        const data = await api("/api/auth/sso-login", {
            method: "POST",
            json: {
                email: $("ssoEmail").value.trim(),
                password: $("ssoPassword").value,
            },
        });
        setSession(data.api_key || "", data.user?.email || null, data.access_token, data.user);
        hideModal("authModal");
        toast(`Signed in as ${data.user?.full_name || data.user?.email} (${data.user?.role || "OPERATOR"})`, "success");
        loadDashboard();
    } catch (err) {
        showAuthError(err.message);
    } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = "Sign in with Corporate SSO";
    }
}

async function handleLogin(event) {
    event.preventDefault();
    $("authError").classList.add("hidden");
    try {
        const data = await api("/api/auth/login", {
            method: "POST",
            json: { username: $("loginUsername").value.trim(), password: $("loginPassword").value },
        });
        setSession(data.api_key, $("loginUsername").value.trim());
        hideModal("authModal");
        toast("Logged in successfully", "success");
        loadDashboard();
    } catch (err) {
        showAuthError(err.message);
    }
}

async function handleRegister(event) {
    event.preventDefault();
    $("authError").classList.add("hidden");
    try {
        await api("/api/auth/register", {
            method: "POST",
            json: {
                username: $("regUsername").value.trim(),
                email: $("regEmail").value.trim() || null,
                password: $("regPassword").value,
            },
        });
        toast("Account created — logging you in…", "success");
        const data = await api("/api/auth/login", {
            method: "POST",
            json: { username: $("regUsername").value.trim(), password: $("regPassword").value },
        });
        setSession(data.api_key, $("regUsername").value.trim());
        hideModal("authModal");
        loadDashboard();
    } catch (err) {
        showAuthError(err.message);
    }
}

function handleApiKeySubmit(event) {
    event.preventDefault();
    const key = $("apiKeyInput").value.trim();
    if (!key) return showAuthError("API key cannot be empty.");
    setSession(key, null);
    hideModal("authModal");
    toast("API key saved", "success");
    loadDashboard();
}

function showAuthError(message) {
    const el = $("authError");
    el.textContent = message;
    el.classList.remove("hidden");
}

// ===== Automations =====
async function loadAutomations() {
    const grid = $("automationGrid");
    try {
        state.automations = await api("/api/automations");
        renderAutomations();
    } catch (err) {
        if (err.status === 401) {
            clearSession();
            grid.innerHTML = `<div class="empty-state">Session expired. Please log in again.</div>`;
            showModal("authModal");
        } else {
            grid.innerHTML = `<div class="empty-state">Failed to load automations: ${escapeHtml(err.message)}</div>`;
        }
    }
}

function renderAutomations() {
    const grid = $("automationGrid");
    if (!state.automations.length) {
        grid.innerHTML = `<div class="empty-state">No automations yet. Record one, then use “Import Recording”.</div>`;
        return;
    }
    grid.innerHTML = state.automations.map((a) => {
        const matchingSkills = (state.skills || []).filter((s) => s.source_automation_id === a.id);
        const nestedSkillsHtml = matchingSkills.length ? `
          <div class="nested-skills-container">
            <div class="nested-skills-header">
              <span>⚡ Synthesized Skills</span>
              <span class="badge badge-accent">${matchingSkills.length}</span>
            </div>
            <div class="nested-skills-list">
              ${matchingSkills.map((s) => {
                const params = s.parameters_schema || {};
                const paramFields = Object.keys(params).map((pKey) => {
                    const pInfo = params[pKey] || {};
                    const desc = typeof pInfo === 'object' ? (pInfo.description || pKey) : pKey;
                    const defVal = typeof pInfo === 'object' ? (pInfo.default || '') : pInfo;
                    return `
                      <div class="form-group" style="margin-top: 4px;">
                        <label style="font-size: 0.75rem; color: var(--text-muted);">${escapeHtml(desc)}</label>
                        <input type="text" class="input skill-param-input" data-skill-id="${escapeHtml(s.id)}" data-param-key="${escapeHtml(pKey)}" value="${escapeHtml(defVal)}" placeholder="${escapeHtml(defVal)}" style="padding: 4px 8px; font-size: 0.8rem;" />
                      </div>
                    `;
                }).join("");
                return `
                  <div class="nested-skill-card">
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                      <strong style="font-size: 0.88rem; color: var(--text);">⚡ ${escapeHtml(s.skill_name)}</strong>
                      <span class="badge" style="font-size: 0.7rem;">${s.step_count} steps</span>
                    </div>
                    ${s.description ? `<p style="font-size: 0.78rem; color: var(--text-muted); margin: 4px 0;">${escapeHtml(s.description)}</p>` : ""}
                    <form onsubmit="handleSkillExecute(event, '${escapeHtml(s.id)}', '${escapeHtml(s.filename)}')">
                      ${paramFields}
                      <div style="display: flex; gap: 6px; margin-top: 6px;">
                        <button type="submit" class="btn btn-accent btn-sm" style="flex: 1; padding: 4px 8px; font-size: 0.8rem;">▶ Run Skill</button>
                        ${isAdminRole() ? `<button type="button" class="btn btn-danger btn-sm" onclick="deleteSkill('${escapeHtml(s.id)}')" style="padding: 4px 8px; font-size: 0.8rem;" title="Delete skill">🗑 Delete</button>` : ""}
                      </div>
                    </form>
                  </div>
                `;
              }).join("")}
            </div>
          </div>
        ` : "";

        return `
        <div class="card">
          <div class="card-title">${escapeHtml(a.name)}</div>
          <div class="card-desc">${escapeHtml(a.description || "No description")}</div>
          <div class="card-meta">
            <span class="card-id">ID ${a.id}</span>
            ${a.base_url ? `<span>${escapeHtml(safeHostname(a.base_url))}</span>` : ""}
            <span>${a.created_at ? new Date(a.created_at).toLocaleDateString() : ""}</span>
          </div>
          <div class="card-actions">
            <button class="btn btn-success btn-sm" data-run="${a.id}">▶ Run</button>
            ${canDevelopRole() ? `<button class="btn btn-accent btn-sm" data-synthesize="${a.id}" title="Synthesize AI Skill">⚡ Synthesize</button>` : ""}
            <button class="btn btn-ghost btn-sm" data-steps="${a.id}">View steps</button>
            ${isAdminRole() ? `<button class="btn btn-danger btn-sm" data-delete="${a.id}" title="Delete automation">🗑 Delete</button>` : ""}
          </div>
          ${nestedSkillsHtml}
        </div>
      `;
    }).join("");

    grid.querySelectorAll("[data-run]").forEach((btn) =>
        btn.addEventListener("click", () => openRunModal(Number(btn.dataset.run))));
    grid.querySelectorAll("[data-synthesize]").forEach((btn) =>
        btn.addEventListener("click", () => handleSynthesize(Number(btn.dataset.synthesize))));
    grid.querySelectorAll("[data-steps]").forEach((btn) =>
        btn.addEventListener("click", () => openStepsModal(Number(btn.dataset.steps))));
    grid.querySelectorAll("[data-delete]").forEach((btn) =>
        btn.addEventListener("click", () => openDeleteModal(Number(btn.dataset.delete))));
}

// Safe URL display helper (avoids exceptions on malformed URLs)
function safeHostname(url) {
    try { return new URL(url).hostname; } catch { return url; }
}


// ===== Run flow =====
async function openRunModal(automationId) {
    state.pendingRunId = automationId;
    $("runModalTitle").textContent = `Run Automation #${automationId}`;
    $("runModalDesc").textContent = "Loading step preview…";
    $("runStepsPreview").innerHTML = "";
    showModal("runModal");
    try {
        const automation = await api(`/api/automations/${automationId}`);
        $("runModalTitle").textContent = `Run: ${automation.name}`;
        $("runModalDesc").textContent = automation.description || "";
        const steps = automation.steps_json || [];
        state.stepsCache[automationId] = steps;
        const preview = steps.slice(0, 5).map((s, i) =>
            `<li><b>${escapeHtml(s.action || "unknown")}</b> ${escapeHtml(s.value || s.url || s.name || "")}</li>`
        ).join("");
        $("runStepsPreview").innerHTML =
            `<b>${steps.length} steps</b><ol>${preview}</ol>` +
            (steps.length > 5 ? `<p class="muted">…and ${steps.length - 5} more</p>` : "");
    } catch (err) {
        $("runModalDesc").textContent = `Could not load preview: ${err.message}`;
    }
}

async function confirmRun() {
    const automationId = state.pendingRunId;
    if (!automationId) return;
    const btn = $("confirmRunBtn");
    btn.disabled = true;
    btn.textContent = "Starting…";
    try {
        const result = await api("/api/automations/run", { method: "POST", json: { automation_id: automationId } });
        hideModal("runModal");
        toast(`▶ ${result.message}${result.execution_id ? ` (execution #${result.execution_id})` : ""}`, "success", 6000);
        startExecutionsPolling(true);
    } catch (err) {
        toast(`Run failed: ${err.message}`, "error", 7000);
    } finally {
        btn.disabled = false;
        btn.textContent = "▶ Run now";
    }
}

// ===== Steps viewer =====
async function openStepsModal(automationId) {
    $("stepsModalTitle").textContent = `Steps — Automation #${automationId}`;
    $("stepsList").innerHTML = `<div class="empty-state">Loading…</div>`;
    showModal("stepsModal");
    try {
        const automation = await api(`/api/automations/${automationId}`);
        $("stepsModalTitle").textContent = `Steps — ${automation.name}`;
        const steps = automation.steps_json || [];
        state.stepsCache[automationId] = steps;
        $("stepsList").innerHTML = steps.length ? steps.map((s, i) => `
      <div class="step-item">
        <span class="step-action">${i + 1}. ${escapeHtml(s.action || "unknown")}</span>
        <span class="step-detail">${escapeHtml(s.value || s.url || s.name || "")}</span>
        ${Array.isArray(s.locators) && s.locators.length
                ? `<div class="step-locators">${s.locators.length} locator strategies captured</div>` : ""}
      </div>
    `).join("") : `<div class="empty-state">No steps recorded.</div>`;
    } catch (err) {
        $("stepsList").innerHTML = `<div class="empty-state">Failed: ${escapeHtml(err.message)}</div>`;
    }
}

// ===== Delete flow =====
async function openDeleteModal(automationId) {
    state.pendingDeleteId = automationId;
    const found = state.automations.find((a) => a.id === automationId);
    const name = found ? found.name : `#${automationId}`;
    $("deleteModalTitle").textContent = `Delete Automation #${automationId}`;
    $("deleteModalDesc").textContent = `Are you sure you want to delete automation '${name}'?`;
    showModal("deleteModal");
}

async function confirmDelete() {
    const automationId = state.pendingDeleteId;
    if (!automationId) return;
    const btn = $("confirmDeleteBtn");
    btn.disabled = true;
    btn.textContent = "Deleting…";
    try {
        const result = await api(`/api/automations/${automationId}`, { method: "DELETE" });
        hideModal("deleteModal");
        toast(result.message || `Automation ${automationId} deleted`, "success", 5000);
        // Invalidate steps cache for the deleted automation
        delete state.stepsCache[automationId];
        loadAutomations();
    } catch (err) {
        toast(`Delete failed: ${err.message}`, "error", 7000);
    } finally {
        btn.disabled = false;
        btn.textContent = "Delete";
    }
}

// ===== Import flow =====
async function handleImport(event) {
    event.preventDefault();
    $("importError").classList.add("hidden");
    const fileInput = $("importFile");
    if (!fileInput.files.length) return;

    const submitBtn = $("importSubmitBtn");
    submitBtn.disabled = true;
    submitBtn.textContent = "Importing…";
    try {
        const formData = new FormData();
        formData.append("file", fileInput.files[0]);
        formData.append("name", $("importName").value.trim());
        formData.append("description", $("importDesc").value.trim());
        const result = await api("/api/automations/import", { method: "POST", body: formData });
        hideModal("importModal");
        toast(`Imported '${result.name}' (${result.step_count} steps) as automation #${result.automation_id}`, "success", 6000);
        $("importForm").reset();
        loadAutomations();
    } catch (err) {
        const el = $("importError");
        el.textContent = err.message;
        el.classList.remove("hidden");
    } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = "Import to database";
    }
}

// ===== Record flow =====
async function handleRecord(event) {
    event.preventDefault();
    $("recordError").classList.add("hidden");

    const submitBtn = $("recordSubmitBtn");
    submitBtn.disabled = true;
    submitBtn.textContent = "Launching…";
    try {
        const payload = {
            name: $("recordName").value.trim(),
            start_url: $("recordUrl").value.trim(),
            description: $("recordDesc").value.trim() || undefined,
        };
        const result = await api("/api/automations/record", { method: "POST", json: payload });
        hideModal("recordModal");
        toast(`Recording window launched in Chromium for '${payload.name}'! Complete actions & click Stop Recording.`, "info", 8000);
        $("recordForm").reset();

        if (result && result.run_id) {
            state.trackedRuns[result.run_id] = { name: payload.name, status: "running" };
        }
        startExecutionsPolling(true);
    } catch (err) {
        const el = $("recordError");
        el.textContent = err.message;
        el.classList.remove("hidden");
    } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = "🔴 Launch Recorder";
    }
}

// ===== Executions & Subprocess Runs =====
async function loadExecutions() {
    let anyLive = false;
    try {
        const executions = await api("/api/executions?limit=15");
        renderExecutions(executions);
        if (executions.some((e) => e.live_status === "running" || e.status === "running")) {
            anyLive = true;
        }
    } catch {
        /* ignore execution fetch error */
    }

    try {
        const runs = await api("/api/runs");
        if (runs.some((r) => r.status === "running")) {
            anyLive = true;
        }

        for (const run of runs) {
            const tracked = state.trackedRuns[run.run_id];
            if (tracked) {
                if (run.status === "success") {
                    delete state.trackedRuns[run.run_id];
                    toast(`🎉 Automation '${tracked.name}' recorded & imported to database successfully!`, "success", 7000);
                    loadAutomations();
                } else if (run.status === "failed") {
                    delete state.trackedRuns[run.run_id];
                    toast(`❌ Recording session for '${tracked.name}' failed or exited.`, "error", 7000);
                }
            }
        }
    } catch {
        /* ignore runs fetch error */
    }

    if (Object.keys(state.trackedRuns).length > 0) {
        anyLive = true;
    }

    $("liveIndicator").classList.toggle("hidden", !anyLive);
    return anyLive;
}

function renderExecutions(executions) {
    const body = $("executionsBody");
    if (!executions.length) {
        body.innerHTML = `<tr><td colspan="6" class="empty-state">No executions yet.</td></tr>`;
        return;
    }
    body.innerHTML = executions.map((e) => {
        const effective = e.live_status || e.status || "unknown";
        const duration = e.duration_seconds != null ? `${Number(e.duration_seconds).toFixed(1)}s` : "—";
        return `
      <tr>
        <td>#${e.id}</td>
        <td>${escapeHtml(automationNameFor(e.automation_id))}</td>
        <td><span class="status-pill ${escapeHtml(effective)}">${escapeHtml(effective)}</span></td>
        <td>${e.started_at ? new Date(e.started_at).toLocaleString() : "—"}</td>
        <td>${duration}</td>
        <td><button class="btn btn-ghost btn-sm" data-logs="${e.id}">Logs</button></td>
      </tr>
    `;
    }).join("");
    body.querySelectorAll("[data-logs]").forEach((btn) =>
        btn.addEventListener("click", () => openLogsModal(Number(btn.dataset.logs))));
}

function automationNameFor(automationId) {
    const found = state.automations.find((a) => a.id === automationId);
    return found ? found.name : `Automation #${automationId}`;
}

async function openLogsModal(executionId) {
    $("logsModalTitle").textContent = `Logs — Execution #${executionId}`;
    $("logsList").innerHTML = `<div class="empty-state">Loading…</div>`;
    showModal("logsModal");
    try {
        const logs = await api(`/api/executions/${executionId}/logs`);
        $("logsList").innerHTML = logs.length ? logs.map((log) => `
      <div class="log-entry ${escapeHtml(log.level || "INFO")}">
        <span class="log-meta">${log.timestamp ? new Date(log.timestamp).toLocaleTimeString() : ""} [${escapeHtml(log.level)}] ${escapeHtml(log.source || "")}</span>
        ${escapeHtml(log.message)}
      </div>
    `).join("") : `<div class="empty-state">No logs recorded for this execution.</div>`;
    } catch (err) {
        $("logsList").innerHTML = `<div class="empty-state">Failed: ${escapeHtml(err.message)}</div>`;
    }
}

// ===== Polling =====
function startExecutionsPolling(fast) {
    if (state.executionsTimer) clearInterval(state.executionsTimer);
    const tick = async () => {
        const anyLive = await loadExecutions();
        // Poll fast (5s) while a run is live, slow (30s) otherwise
        if (anyLive !== fast) startExecutionsPolling(anyLive);
    };
    state.executionsTimer = setInterval(tick, fast ? 5000 : 30000);
    loadExecutions();
}

// ===== Boot =====
function loadDashboard() {
    loadAutomations();
    loadSkills();
    startExecutionsPolling(false);
}

// ===== AI Skills =====
async function loadSkills() {
    const grid = $("skillsGrid");
    if (!grid) return;
    try {
        const skills = await api("/api/skills");
        state.skills = skills;
        renderSkills(skills);
        if (state.automations && state.automations.length) {
            renderAutomations();
        }
    } catch (err) {
        grid.innerHTML = `<div class="empty-state">Failed to load AI skills: ${escapeHtml(err.message)}</div>`;
    }
}

async function handleSynthesize(automationId) {
    const btn = document.querySelector(`[data-synthesize="${automationId}"]`);
    if (btn) {
        btn.disabled = true;
        btn.textContent = "⚡ Synthesizing…";
    }
    toast(`Synthesizing AI Skill for Automation #${automationId}…`, "info", 5000);
    try {
        await api(`/api/automations/${automationId}/synthesize`, { method: "POST" });
        toast(`Skill synthesized successfully for Automation #${automationId}!`, "success", 5000);
        await loadSkills();
    } catch (err) {
        toast(`Synthesis failed: ${err.message}`, "error", 6000);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = "⚡ Synthesize";
        }
    }
}

function renderSkills(skills) {
    const grid = $("skillsGrid");
    if (!grid) return;
    if (!skills || skills.length === 0) {
        grid.innerHTML = `<div class="empty-state">No synthesized AI skills found. Record a skill using record_then_run.py!</div>`;
        return;
    }

    grid.innerHTML = skills.map(skill => {
        const params = skill.parameters_schema || {};
        const paramFields = Object.keys(params).map(pKey => {
            const pInfo = params[pKey] || {};
            const desc = typeof pInfo === 'object' ? (pInfo.description || pKey) : pKey;
            const defVal = typeof pInfo === 'object' ? (pInfo.default || '') : pInfo;
            return `
                <div class="form-group" style="margin-top: 8px;">
                    <label style="font-size: 0.85rem; color: var(--text-muted);">${escapeHtml(desc)}</label>
                    <input type="text" class="input skill-param-input" data-skill-id="${escapeHtml(skill.id)}" data-param-key="${escapeHtml(pKey)}" value="${escapeHtml(defVal)}" placeholder="${escapeHtml(defVal)}" style="padding: 6px 10px; font-size: 0.9rem;" />
                </div>
            `;
        }).join("");

        return `
            <div class="card skill-card" id="skill-card-${escapeHtml(skill.id)}">
                <div class="card-header">
                    <h3 class="card-title">⚡ ${escapeHtml(skill.skill_name)}</h3>
                    <div style="display: flex; gap: 6px; align-items: center;">
                        <span class="badge" style="font-size: 0.75rem; opacity: 0.8;">${escapeHtml(skill.filename)}</span>
                        <span class="badge badge-accent">${skill.step_count} steps</span>
                    </div>
                </div>
                <p class="card-desc" style="font-size: 0.9rem; color: var(--text-muted); margin: 8px 0;">${escapeHtml(skill.description)}</p>
                <div class="trigger-phrases" style="font-size: 0.8rem; font-style: italic; opacity: 0.8; margin-bottom: 10px;">
                    Triggers: ${escapeHtml((skill.trigger_phrases || []).join(", "))}
                </div>
                <form onsubmit="handleSkillExecute(event, '${escapeHtml(skill.id)}', '${escapeHtml(skill.filename)}')">
                    ${paramFields}
                    <div style="display: flex; gap: 8px; margin-top: 12px;">
                        <button type="submit" class="btn btn-accent" style="flex: 1;">▶ Run Skill</button>
                        ${isAdminRole() ? `<button type="button" class="btn btn-danger" onclick="deleteSkill('${escapeHtml(skill.id)}')" title="Delete skill">🗑 Delete</button>` : ""}
                    </div>
                </form>
            </div>
        `;
    }).join("");
}

async function deleteSkill(slug) {
    if (!slug) return;
    if (!confirm(`Are you sure you want to delete the synthesized skill '${slug}'? This will permanently delete its recipe and recorded steps.`)) {
        return;
    }
    toast(`Deleting skill '${slug}'…`, "info", 4000);
    try {
        const res = await api(`/api/skills/${encodeURIComponent(slug)}`, { method: "DELETE" });
        toast(res.message || `Skill '${slug}' deleted successfully.`, "success", 5000);
        await loadSkills();
    } catch (err) {
        toast(`Failed to delete skill: ${err.message}`, "danger", 6000);
    }
}

async function handleSkillExecute(event, skillId, filename) {
    event.preventDefault();
    const form = event.target;
    const inputs = form ? form.querySelectorAll(".skill-param-input") : document.querySelectorAll(`.skill-param-input[data-skill-id="${skillId}"]`);
    const parameters = {};
    inputs.forEach(input => {
        const key = input.dataset.paramKey;
        parameters[key] = input.value;
    });

    toast(`Starting execution for skill '${skillId}'...`, "info");
    try {
        const res = await api("/api/skills/execute", {
            method: "POST",
            json: { skill_id: skillId, filename: filename, parameters: parameters }
        });
        if (res.status === "success") {
            toast(`Skill '${res.skill_name || skillId}' completed successfully! (${res.steps_executed} steps)`, "success");
        } else {
            toast(`Skill execution status: ${res.status}`, "warning");
        }
    } catch (err) {
        toast(`Skill execution failed: ${err.message}`, "danger");
    }
}

// ===== Autonomous AI Task =====
async function handleAutonomousRun(event) {
    event.preventDefault();
    $("autonomousError").classList.add("hidden");

    const submitBtn = $("autonomousSubmitBtn");
    submitBtn.disabled = true;
    submitBtn.textContent = "Starting…";
    try {
        const task = $("autonomousTaskText").value.trim();
        const startUrl = $("autonomousStartUrl").value.trim() || undefined;
        const saveAsSkill = $("autonomousSkillName").value.trim() || undefined;
        const result = await api("/api/automations/autonomous", {
            method: "POST",
            json: {
                task,
                start_url: startUrl,
                save_as_skill: saveAsSkill,
            },
        });
        hideModal("autonomousModal");
        toast(result.message || "Autonomous AI execution started.", "success", 6000);
        $("autonomousForm").reset();
        if (result && result.run_id) {
            state.trackedRuns[result.run_id] = {
                name: saveAsSkill || "Autonomous AI Task",
                status: "running",
            };
        }
        startExecutionsPolling(true);
    } catch (err) {
        const el = $("autonomousError");
        el.textContent = err.message;
        el.classList.remove("hidden");
    } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = "✨ Start Autonomous Run";
    }
}

// ===== System Settings =====
async function openSettingsModal() {
    $("settingsError").classList.add("hidden");
    applyRbacUI();
    showModal("settingsModal");
    await loadSystemSettings();
}

async function loadSystemSettings() {
    try {
        const data = await api("/api/settings");
        const map = {};
        (data.settings || []).forEach((item) => { map[item.key] = item.value; });
        if (map.vision_provider) $("settingVisionProvider").value = map.vision_provider;
        if (map.vision_model) $("settingVisionModel").value = map.vision_model;
        if (map.action_timeout_ms) $("settingActionTimeoutMs").value = map.action_timeout_ms;
        if (map.page_load_timeout_ms) $("settingPageLoadTimeoutMs").value = map.page_load_timeout_ms;
        if (map.max_llm_rounds) $("settingMaxLlmRounds").value = map.max_llm_rounds;
        if (map.hitl_threshold) $("settingHitlThreshold").value = map.hitl_threshold;
        if (map.voice_model) $("settingVoiceModel").value = map.voice_model;
        if (map.storage_backend) $("settingStorageBackend").value = map.storage_backend;
    } catch (err) {
        const el = $("settingsError");
        el.textContent = `Failed to load settings: ${err.message}`;
        el.classList.remove("hidden");
    }
}

async function saveSystemSettings() {
    if (!isAdminRole()) {
        toast("ADMIN role is required to update system settings.", "error");
        return;
    }
    $("settingsError").classList.add("hidden");
    const btn = $("saveSettingsBtn");
    btn.disabled = true;
    btn.textContent = "Saving…";
    try {
        const payload = {
            settings: [
                { key: "vision_provider", value: $("settingVisionProvider").value, category: "llm" },
                { key: "vision_model", value: $("settingVisionModel").value.trim(), category: "llm" },
                { key: "action_timeout_ms", value: String($("settingActionTimeoutMs").value), category: "timeouts" },
                { key: "page_load_timeout_ms", value: String($("settingPageLoadTimeoutMs").value), category: "timeouts" },
                { key: "max_llm_rounds", value: String($("settingMaxLlmRounds").value), category: "guardrails" },
                { key: "hitl_threshold", value: String($("settingHitlThreshold").value), category: "guardrails" },
                { key: "voice_model", value: $("settingVoiceModel").value, category: "voice" },
                { key: "storage_backend", value: $("settingStorageBackend").value, category: "storage" },
            ],
        };
        await api("/api/settings", { method: "PUT", json: payload });
        hideModal("settingsModal");
        toast("System settings saved live!", "success", 5000);
    } catch (err) {
        const el = $("settingsError");
        el.textContent = `Save failed: ${err.message}`;
        el.classList.remove("hidden");
    } finally {
        btn.disabled = !isAdminRole();
        btn.textContent = "Save Settings";
    }
}

function bindEvents() {
    $("loginBtn").addEventListener("click", () => showModal("authModal"));
    $("logoutBtn").addEventListener("click", () => { clearSession(); location.reload(); });
    $("settingsBtn")?.addEventListener("click", openSettingsModal);
    $("saveSettingsBtn")?.addEventListener("click", saveSystemSettings);
    $("ssoForm")?.addEventListener("submit", handleSsoLogin);
    document.querySelectorAll("[data-sso-email]").forEach((chip) => {
        chip.addEventListener("click", () => {
            $("ssoEmail").value = chip.dataset.ssoEmail || "";
            $("ssoPassword").focus();
        });
    });
    $("loginForm").addEventListener("submit", handleLogin);
    $("registerForm").addEventListener("submit", handleRegister);
    $("apiKeyForm").addEventListener("submit", handleApiKeySubmit);
    $("tabSso")?.addEventListener("click", () => switchTab("sso"));
    $("tabLogin").addEventListener("click", () => switchTab("login"));
    $("tabRegister").addEventListener("click", () => switchTab("register"));
    $("refreshBtn").addEventListener("click", () => { loadAutomations(); loadSkills(); loadExecutions(); refreshHealth(); });
    $("refreshSkillsBtn")?.addEventListener("click", () => { loadSkills(); toast("Refreshed AI Skills", "info"); });
    $("importBtn").addEventListener("click", () => {
        if (!state.apiKey) return showModal("authModal");
        showModal("importModal");
    });
    $("importForm").addEventListener("submit", handleImport);
    $("recordBtn").addEventListener("click", () => {
        if (!state.apiKey) return showModal("authModal");
        showModal("recordModal");
    });
    $("recordForm").addEventListener("submit", handleRecord);
    $("autonomousBtn")?.addEventListener("click", () => {
        if (!state.apiKey && !state.accessToken) return showModal("authModal");
        showModal("autonomousModal");
    });
    $("autonomousForm")?.addEventListener("submit", handleAutonomousRun);
    $("confirmRunBtn").addEventListener("click", confirmRun);
    $("confirmDeleteBtn").addEventListener("click", confirmDelete);
    document.querySelectorAll("[data-close]").forEach((btn) =>
        btn.addEventListener("click", () => hideModal(btn.dataset.close)));
    document.querySelectorAll(".modal-backdrop").forEach((backdrop) =>
        backdrop.addEventListener("click", (e) => { if (e.target === backdrop) backdrop.classList.add("hidden"); }));
}

function switchTab(mode) {
    $("tabSso")?.classList.toggle("active", mode === "sso");
    $("tabLogin").classList.toggle("active", mode === "login");
    $("tabRegister").classList.toggle("active", mode === "register");
    $("ssoForm")?.classList.toggle("hidden", mode !== "sso");
    $("loginForm").classList.toggle("hidden", mode !== "login");
    $("registerForm").classList.toggle("hidden", mode !== "register");
}

document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    renderAuthArea();
    applyRbacUI();
    refreshHealth();
    setInterval(refreshHealth, 30000);
    if (state.apiKey || state.accessToken) {
        loadDashboard();
    } else {
        showModal("authModal");
    }
});