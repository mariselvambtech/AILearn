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

const DEFAULT_CURATED_VISION_MODELS = {
    kimi_k3: [
        { id: "moonshotai/kimi-k2.5", label: "Kimi K2.5 (1M | Multimodal)" },
        { id: "kimi-k3", label: "Kimi K3 (Default)" },
        { id: "google/gemini-2.5-flash", label: "Gemini 2.5 Flash (OpenRouter)" },
    ],
    gemini: [
        { id: "gemini-2.5-flash", label: "Gemini 2.5 Flash (Fast)" },
        { id: "gemini-2.5-pro", label: "Gemini 2.5 Pro (1M | High)" },
        { id: "gemini-2.0-flash", label: "Gemini 2.0 Flash" },
    ],
    openai: [
        { id: "gpt-4o", label: "GPT-4o (Vision)" },
        { id: "gpt-4o-mini", label: "GPT-4o Mini (Fast)" },
        { id: "gpt-4.1", label: "GPT-4.1 (1M | High)" },
    ],
    ollama: [
        { id: "hermes3", label: "Hermes 3 (Local)" },
        { id: "llama3.2-vision", label: "Llama 3.2 Vision (Local)" },
        { id: "qwen2.5vl", label: "Qwen 2.5 VL (Local)" },
    ],
};

function cloneDefaultCuratedModels() {
    const out = {};
    Object.entries(DEFAULT_CURATED_VISION_MODELS).forEach(([prov, items]) => {
        out[prov] = items.map((it) => ({ id: it.id, label: it.label }));
    });
    return out;
}

function parseCuratedModels(raw) {
    const base = cloneDefaultCuratedModels();
    if (!raw || typeof raw !== "string") return base;
    try {
        const parsed = JSON.parse(raw);
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return base;
        Object.keys(base).forEach((prov) => {
            const arr = parsed[prov];
            if (Array.isArray(arr) && arr.length) {
                const cleaned = arr
                    .filter((item) => item && typeof item.id === "string" && item.id.trim())
                    .map((item) => ({
                        id: item.id.trim(),
                        label: (typeof item.label === "string" && item.label.trim()) ? item.label.trim() : item.id.trim(),
                    }));
                if (cleaned.length) base[prov] = cleaned;
            }
        });
    } catch {
        return base;
    }
    return base;
}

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
    runs: [],                  // dashboard-spawned subprocesses from /api/runs
    machines: [],              // registered target machines from /api/machines
    selectedMachineId: localStorage.getItem("webai_target_machine") || "cloud_run",
    schedules: [],             // cron triggers from /api/schedules
    timelineTimer: null,       // 1.5s live modal polling timer
    activeTimelineRunId: null, // active run_id in #videoTimelineModal
    curatedModels: cloneDefaultCuratedModels(), // per-provider curated {id, label} vision models
    activeWorkspaceTab: "automationsWorkspaceTab",
    securityScan: null,
    upgradeScan: null,
    currentUpgradeRun: null,
    findingsPage: 1,
    findingsPageSize: 10,
    findingsSearch: "",
    findingsSeverity: "ALL",
    findingsSource: "ALL",
    findingsTier: "ALL",
    isUpgradeRunning: false,
    isSecurityScanning: false,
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

function formatMachineOptionLabel(m) {
    const statusUpper = String(m.status || "offline").toUpperCase();
    if (m.machine_id === "cloud_run") {
        return `${m.machine_name} — ${m.os_info || "Linux Container"} (${statusUpper})`;
    }
    const cpu = Math.round(Number(m.cpu_percent || 0));
    const ram = Math.round(Number(m.ram_percent || 0));
    return `${m.machine_name} — ${m.os_info || "Worker"} (${statusUpper} | ${cpu}% CPU / ${ram}% RAM)`;
}

function syncMachineSelectors() {
    const selectors = [$("targetMachineSelect"), $("runTargetMachineSelect"), $("autonomousTargetMachineSelect")].filter(Boolean);
    const machines = state.machines && state.machines.length
        ? state.machines
        : [{ machine_id: "cloud_run", machine_name: "Cloud Run (Built-in)", os_info: "Linux Container", status: "online" }];

    const availableIds = new Set(machines.map((m) => m.machine_id));
    if (!availableIds.has(state.selectedMachineId)) {
        state.selectedMachineId = "cloud_run";
    }

    for (const sel of selectors) {
        sel.innerHTML = machines.map((m) => {
            const disabled = String(m.status || "").toLowerCase() === "offline" ? "disabled" : "";
            return `<option value="${escapeHtml(m.machine_id)}" ${disabled}>${escapeHtml(formatMachineOptionLabel(m))}</option>`;
        }).join("");
        sel.value = state.selectedMachineId;
    }
}

function setSelectedMachineId(machineId) {
    state.selectedMachineId = machineId || "cloud_run";
    localStorage.setItem("webai_target_machine", state.selectedMachineId);
    syncMachineSelectors();
}

async function loadMachines() {
    try {
        const machines = await api("/api/machines");
        if (Array.isArray(machines) && machines.length) {
            state.machines = machines;
            syncMachineSelectors();
        }
    } catch {
        // Keep previously cached machine list if transient network error occurs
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
    if ($("scheduleForm")) {
        $("scheduleForm").classList.toggle("hidden", !allowDevelop);
    }
    if ($("saveSettingsBtn")) {
        $("saveSettingsBtn").disabled = !allowDelete;
        $("saveSettingsBtn").classList.toggle("hidden", !allowDelete);
    }
    if ($("manageCuratedModelsBtn")) {
        $("manageCuratedModelsBtn").classList.toggle("hidden", !allowDelete);
    }
    if (!allowDelete && $("curatedModelsManager")) {
        $("curatedModelsManager").classList.add("hidden");
    }
    if ($("settingsRbacNotice")) {
        $("settingsRbacNotice").textContent = allowDelete
            ? "ADMIN role active — changes save live to the runtime configuration store."
            : `Read-only view (${getEffectiveRole()} role) — ADMIN role is required to modify runtime settings.`;
    }
    if ($("tabUpgradesSecurity")) {
        $("tabUpgradesSecurity").classList.toggle("hidden", !allowDevelop);
    }
    if (!allowDevelop && state.activeWorkspaceTab === "upgradesSecurityTab") {
        switchWorkspaceTab("automationsWorkspaceTab");
    }
    if (typeof updateUpgradeActionButtons === "function") {
        updateUpgradeActionButtons();
    }
    if (state.securityScan && typeof renderSecurityFindings === "function") {
        renderSecurityFindings(state.securityScan);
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
    if (typeof populateScheduleAutomations === "function") {
        populateScheduleAutomations();
    }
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
        const result = await api("/api/automations/run", {
            method: "POST",
            json: {
                automation_id: automationId,
                target_machine_id: state.selectedMachineId || "cloud_run",
            },
        });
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
    let executions = [];

    try {
        const runs = await api("/api/runs");
        state.runs = runs || [];
        if (state.runs.some((r) => r.status === "running")) {
            anyLive = true;
        }

        const runMap = {};
        state.runs.forEach((r) => { runMap[String(r.run_id)] = r; });

        for (const [runId, tracked] of Object.entries(state.trackedRuns)) {
            const run = runMap[String(runId)];
            if (!run) {
                delete state.trackedRuns[runId];
                continue;
            }
            if (run.status === "success") {
                delete state.trackedRuns[runId];
                toast(`🎉 Automation '${tracked.name}' completed successfully!`, "success", 7000);
                loadAutomations();
            } else if (run.status !== "running") {
                delete state.trackedRuns[runId];
                toast(`⚠ Execution for '${tracked.name}' ended with status: ${run.status}.`, "warning", 7000);
            }
        }
    } catch {
        /* ignore runs fetch error */
    }

    try {
        executions = await api("/api/executions?limit=15");
        if (executions.some((e) => (e.live_status || e.status) === "running")) {
            anyLive = true;
        }
    } catch {
        /* ignore execution fetch error */
    }

    renderExecutions(executions, state.runs);

    if (Object.keys(state.trackedRuns).length > 0) {
        anyLive = true;
    }

    $("liveIndicator").classList.toggle("hidden", !anyLive);
    return anyLive;
}

function renderExecutions(executions, runs = state.runs || []) {
    const body = $("executionsBody");
    const runByExecId = {};
    const standaloneRuns = [];

    (runs || []).forEach((r) => {
        if (r.execution_id != null) {
            runByExecId[r.execution_id] = r;
        } else {
            standaloneRuns.push(r);
        }
    });

    const rowsHtml = [];

    standaloneRuns.slice().sort((a, b) => Number(b.run_id) - Number(a.run_id)).forEach((r) => {
        const isRunning = r.status === "running";
        const label = r.automation_name || r.task_summary || (r.automation_id === 0 ? "Autonomous AI Task" : automationNameFor(r.automation_id));
        const dur = r.elapsed_sec != null ? `${Number(r.elapsed_sec).toFixed(1)}s` : "—";
        rowsHtml.push(`
      <tr>
        <td>run-${r.run_id}</td>
        <td>${escapeHtml(label)}</td>
        <td><span class="status-pill ${escapeHtml(r.status)}">${escapeHtml(r.status)}</span></td>
        <td>${r.started_at ? new Date(r.started_at).toLocaleString() : "—"}</td>
        <td>${dur}</td>
        <td class="exec-actions">
          <button class="btn btn-ghost btn-sm" data-timeline="${r.run_id}">📺 Live / Timeline</button>
          ${isRunning && canDevelopRole() ? `<button class="btn btn-danger btn-sm" data-stop-run="${r.run_id}">⏹ Stop</button>` : ""}
        </td>
      </tr>
    `);
    });

    (executions || []).forEach((e) => {
        const linkedRun = runByExecId[e.id];
        const effective = e.live_status || e.status || "unknown";
        const isRunning = effective === "running" && linkedRun && linkedRun.status === "running";
        const duration = e.duration_seconds != null ? `${Number(e.duration_seconds).toFixed(1)}s` : (linkedRun && linkedRun.elapsed_sec != null ? `${Number(linkedRun.elapsed_sec).toFixed(1)}s` : "—");
        const timelineBtn = linkedRun
            ? `<button class="btn btn-ghost btn-sm" data-timeline="${linkedRun.run_id}">📺 Live / Timeline</button>`
            : "";
        const stopBtn = isRunning && canDevelopRole()
            ? `<button class="btn btn-danger btn-sm" data-stop-run="${linkedRun.run_id}">⏹ Stop</button>`
            : "";
        rowsHtml.push(`
      <tr>
        <td>#${e.id}</td>
        <td>${escapeHtml(automationNameFor(e.automation_id))}</td>
        <td><span class="status-pill ${escapeHtml(effective)}">${escapeHtml(effective)}</span></td>
        <td>${e.started_at ? new Date(e.started_at).toLocaleString() : "—"}</td>
        <td>${duration}</td>
        <td class="exec-actions">
          ${timelineBtn}
          ${stopBtn}
          <button class="btn btn-ghost btn-sm" data-logs="${e.id}">Logs</button>
        </td>
      </tr>
    `);
    });

    if (!rowsHtml.length) {
        body.innerHTML = `<tr><td colspan="6" class="empty-state">No executions yet.</td></tr>`;
        return;
    }

    body.innerHTML = rowsHtml.join("");
    body.querySelectorAll("[data-logs]").forEach((btn) =>
        btn.addEventListener("click", () => openLogsModal(Number(btn.dataset.logs))));
    body.querySelectorAll("[data-timeline]").forEach((btn) =>
        btn.addEventListener("click", () => openTimelineModal(Number(btn.dataset.timeline))));
    body.querySelectorAll("[data-stop-run]").forEach((btn) =>
        btn.addEventListener("click", () => stopJobRun(Number(btn.dataset.stopRun))));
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
    loadSchedules();
    startExecutionsPolling(false);
}

// ===== Live Execution & Video Timeline Modal =====
async function stopJobRun(runId) {
    try {
        await api(`/api/runs/${runId}/stop`, { method: "POST" });
        toast(`⏹ Stop requested for run #${runId}`, "warning", 4000);
        await loadExecutions();
        if (state.activeTimelineRunId === runId) {
            await refreshTimelineRun(runId);
        }
    } catch (err) {
        toast(`Failed to stop job: ${err.message}`, "error", 6000);
    }
}

function closeTimelineModal() {
    if (state.timelineTimer) {
        clearInterval(state.timelineTimer);
        state.timelineTimer = null;
    }
    state.activeTimelineRunId = null;
    const vid = $("timelineVideo");
    if (vid) {
        vid.pause();
        vid.removeAttribute("src");
        vid.removeAttribute("data-loaded-run");
    }
    const streamEl = $("timelineStream");
    if (streamEl) {
        streamEl.removeAttribute("src");
        streamEl.removeAttribute("data-streaming-run");
        streamEl.classList.add("hidden");
    }
    $("timelineLiveBadge")?.classList.add("hidden");
    const dlBtn = $("timelineDownloadExportBtn");
    if (dlBtn) {
        dlBtn.classList.add("hidden");
        dlBtn.onclick = null;
    }
    hideModal("videoTimelineModal");
}

async function downloadRunExport(runId, fallbackFilename) {
    try {
        const headers = {};
        if (state.apiKey) headers["X-API-Key"] = state.apiKey;
        if (state.accessToken) headers["Authorization"] = `Bearer ${state.accessToken}`;
        const resp = await fetch(`/api/runs/${runId}/export`, { headers });
        if (!resp.ok) {
            throw new Error(`HTTP ${resp.status}`);
        }
        const blob = await resp.blob();
        let filename = fallbackFilename || `run_${runId}_export`;
        const disp = resp.headers.get("content-disposition") || "";
        const m = disp.match(/filename="?([^";]+)"?/i);
        if (m && m[1]) filename = m[1];
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
    } catch (err) {
        toast(`Download failed: ${err.message}`, "error", 6000);
    }
}

async function openTimelineModal(runId) {
    state.activeTimelineRunId = runId;
    if (state.timelineTimer) clearInterval(state.timelineTimer);
    $("timelineModalTitle").textContent = `📺 Live Execution & Video Timeline (Run #${runId})`;
    $("timelineLogs").innerHTML = `<div class="empty-state">Loading live timeline…</div>`;
    $("timelineVideo").classList.add("hidden");
    $("timelineImage").classList.add("hidden");
    $("timelineStream")?.classList.add("hidden");
    $("timelineLiveBadge")?.classList.add("hidden");
    $("timelineDownloadExportBtn")?.classList.add("hidden");
    const outInit = $("timelineOutputBody");
    if (outInit) {
        outInit.textContent = "No extracted output recorded for this run yet.";
        outInit.classList.add("muted");
    }
    const emptyInit = $("timelineMediaEmpty");
    if (emptyInit) {
        emptyInit.textContent = "Waiting for run recording…";
        emptyInit.classList.remove("hidden");
    }
    showModal("videoTimelineModal");

    const initialStatus = await refreshTimelineRun(runId);
    if (initialStatus === "running" && state.activeTimelineRunId === runId) {
        state.timelineTimer = setInterval(() => {
            if ($("videoTimelineModal").classList.contains("hidden") || state.activeTimelineRunId !== runId) {
                clearInterval(state.timelineTimer);
                state.timelineTimer = null;
                return;
            }
            refreshTimelineRun(runId);
        }, 1500);
    }
}

async function refreshTimelineRun(runId) {
    try {
        const live = await api(`/api/runs/${runId}/live`);
        const badge = $("timelineStatusBadge");
        badge.textContent = live.status;
        badge.className = `status-pill ${escapeHtml(live.status)}`;
        $("timelineElapsed").textContent = `${Number(live.elapsed_sec || 0).toFixed(1)}s`;

        const stopBtn = $("timelineStopBtn");
        stopBtn.classList.toggle("hidden", !(live.status === "running" && canDevelopRole()));
        stopBtn.onclick = () => stopJobRun(runId);

        const videoEl = $("timelineVideo");
        const imgEl = $("timelineImage");
        const streamEl = $("timelineStream");
        const liveBadge = $("timelineLiveBadge");
        const emptyEl = $("timelineMediaEmpty");

        if (live.status === "running" && streamEl) {
            liveBadge?.classList.remove("hidden");
            videoEl.classList.add("hidden");
            imgEl.classList.add("hidden");
            emptyEl.classList.add("hidden");
            if (streamEl.getAttribute("data-streaming-run") !== String(runId)) {
                streamEl.setAttribute("data-streaming-run", String(runId));
                streamEl.src = `/api/runs/${runId}/stream.mjpg`;
            }
            streamEl.classList.remove("hidden");
        } else {
            liveBadge?.classList.add("hidden");
            if (streamEl) {
                streamEl.removeAttribute("src");
                streamEl.removeAttribute("data-streaming-run");
                streamEl.classList.add("hidden");
            }
            if (live.has_media) {
                emptyEl.classList.add("hidden");
                const mediaUrl = `/api/runs/${runId}/media`;
                if (live.media_type === "video") {
                    imgEl.classList.add("hidden");
                    if (videoEl.getAttribute("data-loaded-run") !== String(runId)) {
                        videoEl.setAttribute("data-loaded-run", String(runId));
                        videoEl.src = mediaUrl;
                    }
                    videoEl.classList.remove("hidden");
                } else {
                    videoEl.classList.add("hidden");
                    imgEl.src = mediaUrl;
                    imgEl.classList.remove("hidden");
                }
            } else if (live.status !== "running") {
                videoEl.classList.add("hidden");
                imgEl.classList.add("hidden");
                emptyEl.textContent = "No video or screenshot was retained for this completed run.";
                emptyEl.classList.remove("hidden");
            }
        }

        const outEl = $("timelineOutputBody");
        if (live.output_data) {
            outEl.innerHTML = renderOutputCard(live.output_data);
            outEl.classList.remove("muted");
        } else if (live.status === "running") {
            outEl.textContent = "Waiting for run completion output…";
            outEl.classList.add("muted");
        } else {
            outEl.textContent = "No extracted output was produced by this run.";
            outEl.classList.add("muted");
        }

        const dlBtn = $("timelineDownloadExportBtn");
        if (dlBtn) {
            const exportMeta = (live.export_file && live.export_file.rel_path)
                ? live.export_file
                : (live.output_data && live.output_data.export_file && live.output_data.export_file.rel_path
                    ? live.output_data.export_file
                    : null);
            if (exportMeta) {
                dlBtn.textContent = `📥 Download ${exportMeta.filename || "Exported File"}`;
                dlBtn.classList.remove("hidden");
                dlBtn.onclick = () => downloadRunExport(runId, exportMeta.filename);
            } else {
                dlBtn.classList.add("hidden");
                dlBtn.onclick = null;
            }
        }

        const logs = live.logs || [];
        const logsBox = $("timelineLogs");
        if (logs.length) {
            logsBox.innerHTML = logs.map((log) => {
                const offset = Number(log.offset_sec || 0);
                return `
                  <div class="timeline-log-row ${escapeHtml(log.level || "INFO")}" data-seek="${offset}" title="Click to jump video to ${offset.toFixed(2)}s">
                    <span class="timeline-offset">[${offset.toFixed(2)}s]</span>
                    <span class="timeline-level">${escapeHtml(log.level || "INFO")}</span>
                    <span class="timeline-text">${escapeHtml(log.text || "")}</span>
                  </div>
                `;
            }).join("");
            logsBox.querySelectorAll("[data-seek]").forEach((row) => {
                row.addEventListener("click", () => {
                    const sec = Number(row.dataset.seek || 0);
                    if (!videoEl.classList.contains("hidden")) {
                        videoEl.currentTime = sec;
                        videoEl.play().catch(() => {});
                    }
                });
            });
            if (live.status === "running") {
                logsBox.scrollTop = logsBox.scrollHeight;
            }
        } else {
            logsBox.innerHTML = `<div class="empty-state">No log lines captured yet.</div>`;
        }

        if (live.status !== "running" && state.timelineTimer) {
            clearInterval(state.timelineTimer);
            state.timelineTimer = null;
        }
        return live.status;
    } catch (err) {
        $("timelineLogs").innerHTML = `<div class="empty-state">Timeline unavailable: ${escapeHtml(err.message)}</div>`;
        return "unknown";
    }
}

function renderOutputCard(outputData) {
    if (!outputData || typeof outputData !== "object") {
        return `<div class="muted">No output recorded.</div>`;
    }
    const res = (outputData.result && typeof outputData.result === "object") ? outputData.result : {};
    const summaryText = res.summary || res.result || res.value || res.error || (typeof outputData.result === "string" ? outputData.result : "");
    const parts = [];

    if (summaryText) {
        const isErr = res.success === false;
        parts.push(`<div class="output-summary ${isErr ? "error" : ""}">${escapeHtml(String(summaryText))}</div>`);
    }
    if (outputData.error_traceback) {
        parts.push(`<pre class="output-pre" style="color:var(--danger);margin-top:0.5rem;">${escapeHtml(String(outputData.error_traceback))}</pre>`);
    }

    const extracted = outputData.extracted_data;
    if (Array.isArray(extracted) && extracted.length) {
        if (typeof extracted[0] === "object" && extracted[0] !== null) {
            const cols = Object.keys(extracted[0]).slice(0, 6);
            const header = cols.map((c) => `<th>${escapeHtml(c)}</th>`).join("");
            const rows = extracted.slice(0, 15).map((r) =>
                `<tr>${cols.map((c) => `<td>${escapeHtml(String(r[c] ?? ""))}</td>`).join("")}</tr>`
            ).join("");
            parts.push(`<div class="table-wrap" style="margin-top:0.5rem;"><table class="table"><thead><tr>${header}</tr></thead><tbody>${rows}</tbody></table></div>`);
        } else {
            parts.push(`<ul style="margin:0.4rem 0 0 1.2rem;">${extracted.slice(0, 15).map((item) => `<li>${escapeHtml(String(item))}</li>`).join("")}</ul>`);
        }
    }

    parts.push(`<details style="margin-top:0.65rem;"><summary style="cursor:pointer;font-size:0.78rem;color:var(--text-muted);">Raw Execution JSON</summary><pre class="output-pre" style="margin-top:0.4rem;">${escapeHtml(JSON.stringify(outputData, null, 2))}</pre></details>`);
    return parts.join("");
}

// ===== Scheduled Triggers (Cron) =====
function populateScheduleAutomations() {
    const sel = $("scheduleAutomationSelect");
    if (!sel) return;
    const prev = sel.value;
    const options = [`<option value="">Select automation…</option>`].concat(
        (state.automations || []).map((a) => `<option value="${a.id}">#${a.id} — ${escapeHtml(a.name)}</option>`)
    );
    sel.innerHTML = options.join("");
    if (prev) sel.value = prev;
}

async function loadSchedules() {
    const body = $("schedulesBody");
    if (!body) return;
    try {
        const schedules = await api("/api/schedules");
        state.schedules = schedules || [];
        renderSchedules(state.schedules);
    } catch (err) {
        body.innerHTML = `<tr><td colspan="6" class="empty-state">Schedules unavailable: ${escapeHtml(err.message)}</td></tr>`;
    }
}

function renderSchedules(schedules) {
    const body = $("schedulesBody");
    if (!body) return;
    if (!schedules.length) {
        body.innerHTML = `<tr><td colspan="6" class="empty-state">No scheduled triggers configured.</td></tr>`;
        return;
    }
    body.innerHTML = schedules.map((s) => {
        const badgeCls = s.is_active ? "success" : "failed";
        const badgeTxt = s.is_active ? "active" : "paused";
        const canEdit = canDevelopRole();
        return `
      <tr>
        <td>#${s.id}</td>
        <td>${escapeHtml(automationNameFor(s.automation_id))}</td>
        <td><code>${escapeHtml(s.cron_expression || "")}</code></td>
        <td>${s.next_run_at ? new Date(s.next_run_at).toLocaleString() : "—"}</td>
        <td><span class="status-pill ${badgeCls}">${badgeTxt}</span></td>
        <td class="exec-actions">
          ${canEdit ? `<button class="btn btn-ghost btn-sm" data-toggle-schedule="${s.id}" data-active="${s.is_active ? "1" : "0"}">${s.is_active ? "⏸ Pause" : "▶ Enable"}</button>` : ""}
          ${canEdit ? `<button class="btn btn-danger btn-sm" data-delete-schedule="${s.id}">🗑 Delete</button>` : ""}
        </td>
      </tr>
    `;
    }).join("");

    body.querySelectorAll("[data-toggle-schedule]").forEach((btn) =>
        btn.addEventListener("click", () => toggleSchedule(Number(btn.dataset.toggleSchedule), btn.dataset.active !== "1")));
    body.querySelectorAll("[data-delete-schedule]").forEach((btn) =>
        btn.addEventListener("click", () => deleteSchedule(Number(btn.dataset.deleteSchedule))));
}

async function handleCreateSchedule(event) {
    event.preventDefault();
    const automationId = Number($("scheduleAutomationSelect").value);
    const cron = $("scheduleCronInput").value.trim();
    if (!automationId || !cron) return;
    try {
        await api("/api/schedules", {
            method: "POST",
            json: { automation_id: automationId, cron_expression: cron, is_active: true },
        });
        toast(`⏰ Trigger '${cron}' created for automation #${automationId}`, "success");
        await loadSchedules();
    } catch (err) {
        toast(`Schedule creation failed: ${err.message}`, "error", 6000);
    }
}

async function toggleSchedule(scheduleId, nextActive) {
    try {
        await api(`/api/schedules/${scheduleId}`, {
            method: "PATCH",
            json: { is_active: nextActive },
        });
        toast(`Schedule #${scheduleId} ${nextActive ? "enabled" : "paused"}`, "info");
        await loadSchedules();
    } catch (err) {
        toast(`Schedule update failed: ${err.message}`, "error");
    }
}

async function deleteSchedule(scheduleId) {
    try {
        await api(`/api/schedules/${scheduleId}`, { method: "DELETE" });
        toast(`Schedule #${scheduleId} deleted`, "success");
        await loadSchedules();
    } catch (err) {
        toast(`Schedule delete failed: ${err.message}`, "error");
    }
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
                target_machine_id: state.selectedMachineId || "cloud_run",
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
function loadProviderModels(provider, selectedModel = "") {
    const sel = $("settingVisionModel");
    if (!sel) return;
    const prov = (provider || "kimi_k3").trim();
    const currentVal = (selectedModel || "").trim();
    const baseItems = (state.curatedModels && Array.isArray(state.curatedModels[prov]))
        ? state.curatedModels[prov]
        : (DEFAULT_CURATED_VISION_MODELS[prov] || []);
    const items = baseItems.map((it) => ({ id: it.id, label: it.label || it.id }));

    if (currentVal && !items.some((it) => it.id === currentVal)) {
        items.unshift({ id: currentVal, label: `${currentVal} (Saved)` });
    }

    if (!items.length) {
        sel.innerHTML = `<option value="">No curated models configured</option>`;
    } else {
        sel.innerHTML = items
            .map((it) => `<option value="${escapeHtml(it.id)}">${escapeHtml(it.label)}</option>`)
            .join("");
        if (currentVal) {
            sel.value = currentVal;
        } else {
            sel.selectedIndex = 0;
        }
    }
    renderCuratedModelsManager(prov);
}

function renderCuratedModelsManager(provider) {
    const prov = (provider || $("settingVisionProvider")?.value || "kimi_k3").trim();
    const labelEl = $("curatedModelsProviderLabel");
    if (labelEl) labelEl.textContent = prov === "kimi_k3" ? "OpenRouter (kimi_k3)" : prov;

    const listEl = $("curatedModelsList");
    if (!listEl) return;
    const items = (state.curatedModels && Array.isArray(state.curatedModels[prov]))
        ? state.curatedModels[prov]
        : [];
    if (!items.length) {
        listEl.innerHTML = `<div class="muted" style="font-size:0.8rem;">No curated models yet for this provider. Add one below.</div>`;
        return;
    }
    listEl.innerHTML = items.map((item) => `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;padding:0.25rem 0.45rem;border:1px solid var(--border);border-radius:6px;font-size:0.82rem;">
        <span><b>${escapeHtml(item.label)}</b> <span class="muted">(${escapeHtml(item.id)})</span></span>
        <button type="button" class="btn btn-ghost btn-sm curated-remove-btn" data-remove-provider="${escapeHtml(prov)}" data-remove-id="${escapeHtml(item.id)}" title="Remove">×</button>
      </div>
    `).join("");

    listEl.querySelectorAll(".curated-remove-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            removeCuratedModel(btn.dataset.removeProvider, btn.dataset.removeId);
        });
    });
}

function toggleCuratedModelsManager() {
    const box = $("curatedModelsManager");
    if (!box) return;
    box.classList.toggle("hidden");
    if (!box.classList.contains("hidden")) {
        renderCuratedModelsManager($("settingVisionProvider")?.value || "kimi_k3");
    }
}

function addCuratedModel() {
    const prov = ($("settingVisionProvider")?.value || "kimi_k3").trim();
    const idInput = $("curatedModelIdInput");
    const labelInput = $("curatedModelLabelInput");
    const modelId = (idInput?.value || "").trim();
    const modelLabel = (labelInput?.value || "").trim() || modelId;
    if (!modelId) {
        toast("Enter a Model ID to add.", "warning", 3000);
        return;
    }
    if (!state.curatedModels || typeof state.curatedModels !== "object") {
        state.curatedModels = cloneDefaultCuratedModels();
    }
    if (!Array.isArray(state.curatedModels[prov])) {
        state.curatedModels[prov] = [];
    }
    const existing = state.curatedModels[prov].find((it) => it.id === modelId);
    if (existing) {
        existing.label = modelLabel;
    } else {
        state.curatedModels[prov].push({ id: modelId, label: modelLabel });
    }
    if (idInput) idInput.value = "";
    if (labelInput) labelInput.value = "";
    loadProviderModels(prov, modelId);
}

function removeCuratedModel(provider, modelId) {
    const prov = (provider || $("settingVisionProvider")?.value || "kimi_k3").trim();
    if (!state.curatedModels || !Array.isArray(state.curatedModels[prov])) return;
    state.curatedModels[prov] = state.curatedModels[prov].filter((it) => it.id !== modelId);
    const currentSelected = ($("settingVisionModel")?.value || "").trim();
    const nextSelected = currentSelected === modelId ? "" : currentSelected;
    loadProviderModels(prov, nextSelected);
}

async function loadLiveModelSuggestions() {
    const prov = ($("settingVisionProvider")?.value || "kimi_k3").trim();
    const btn = $("loadLiveSuggestionsBtn");
    const dl = $("liveModelSuggestions");
    if (btn) {
        btn.disabled = true;
        btn.textContent = "Loading…";
    }
    try {
        const data = await api(`/api/settings/models?provider=${encodeURIComponent(prov)}`);
        const models = Array.isArray(data?.models) ? data.models : [];
        if (dl) {
            dl.innerHTML = models.map((m) => `<option value="${escapeHtml(m)}"></option>`).join("");
        }
        toast(`Loaded ${models.length} ${data?.source || ""} suggestion(s) into Model ID autocomplete.`, "info", 3500);
    } catch (err) {
        toast(`Could not load live suggestions: ${err.message}`, "warning", 4000);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = "Load live suggestions";
        }
    }
}

async function openSettingsModal() {
    $("settingsError").classList.add("hidden");
    $("curatedModelsManager")?.classList.add("hidden");
    applyRbacUI();
    showModal("settingsModal");
    await loadSystemSettings();
    const modelSel = $("settingVisionModel");
    if (modelSel && !modelSel.options.length) {
        loadProviderModels($("settingVisionProvider")?.value || "kimi_k3", "");
    }
}

async function loadSystemSettings() {
    try {
        const data = await api("/api/settings");
        const map = {};
        (data.settings || []).forEach((item) => { map[item.key] = item.value; });
        state.curatedModels = parseCuratedModels(map.curated_vision_models);
        if (map.vision_provider) $("settingVisionProvider").value = map.vision_provider;
        loadProviderModels($("settingVisionProvider")?.value || "kimi_k3", map.vision_model || "");
        if (map.action_timeout_ms) $("settingActionTimeoutMs").value = map.action_timeout_ms;
        if (map.page_load_timeout_ms) $("settingPageLoadTimeoutMs").value = map.page_load_timeout_ms;
        if (map.max_llm_rounds) $("settingMaxLlmRounds").value = map.max_llm_rounds;
        if (map.hitl_threshold) $("settingHitlThreshold").value = map.hitl_threshold;
        if (map.voice_model) $("settingVoiceModel").value = map.voice_model;
        if (map.storage_backend) $("settingStorageBackend").value = map.storage_backend;
        if (map.job_recording_mode && $("settingJobRecordingMode")) $("settingJobRecordingMode").value = map.job_recording_mode;
        if (map.recording_retention_days && $("settingRecordingRetentionDays")) $("settingRecordingRetentionDays").value = map.recording_retention_days;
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
                { key: "curated_vision_models", value: JSON.stringify(state.curatedModels || cloneDefaultCuratedModels()), category: "llm" },
                { key: "action_timeout_ms", value: String($("settingActionTimeoutMs").value), category: "timeouts" },
                { key: "page_load_timeout_ms", value: String($("settingPageLoadTimeoutMs").value), category: "timeouts" },
                { key: "max_llm_rounds", value: String($("settingMaxLlmRounds").value), category: "guardrails" },
                { key: "hitl_threshold", value: String($("settingHitlThreshold").value), category: "guardrails" },
                { key: "voice_model", value: $("settingVoiceModel").value, category: "voice" },
                { key: "storage_backend", value: $("settingStorageBackend").value, category: "storage" },
                { key: "job_recording_mode", value: $("settingJobRecordingMode").value, category: "recording" },
                { key: "recording_retention_days", value: String($("settingRecordingRetentionDays").value), category: "recording" },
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

// ===== Upgrades & Security Control Plane =====
function switchWorkspaceTab(tabId) {
    const requested = tabId === "upgradesSecurityTab" ? "upgradesSecurityTab" : "automationsWorkspaceTab";
    if (requested === "upgradesSecurityTab" && !canDevelopRole()) {
        toast("DEVELOPER or ADMIN role is required to access Upgrades & Security.", "error");
        return;
    }
    state.activeWorkspaceTab = requested;
    document.querySelectorAll(".dashboard-nav-tab").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.workspaceTab === requested);
    });
    $("automationsWorkspaceTab")?.classList.toggle("hidden", requested !== "automationsWorkspaceTab");
    $("upgradesSecurityTab")?.classList.toggle("hidden", requested !== "upgradesSecurityTab");
}

function renderToolBadges(toolStatus) {
    const container = $("securityToolBadges");
    if (!container) return;
    if (!toolStatus || typeof toolStatus !== "object") {
        container.innerHTML = `<span class="badge"><i class="dot"></i>No tool telemetry available</span>`;
        return;
    }
    const entries = Object.entries(toolStatus);
    if (!entries.length) {
        container.innerHTML = `<span class="badge"><i class="dot"></i>No tools checked</span>`;
        return;
    }
    container.innerHTML = entries.map(([name, info]) => {
        const available = Boolean(info && info.available);
        const cls = available ? "available" : "missing";
        const label = available ? "available" : "missing";
        const title = info && info.path ? String(info.path) : label;
        return `<span class="badge ${cls}" title="${escapeHtml(title)}"><i class="dot"></i>${escapeHtml(name)}: ${escapeHtml(label)}</span>`;
    }).join("");
}

function renderTrivyFreshnessBadge(trivyDb, dbUpdatedAt) {
    const badge = $("trivyFreshnessBadge");
    if (!badge) return;
    const statusText = (trivyDb && trivyDb.status) ? String(trivyDb.status) : "unavailable";
    const updated = dbUpdatedAt || (trivyDb && trivyDb.db_updated_at) || null;
    badge.classList.remove("fresh", "available", "unavailable", "online", "offline");
    if (statusText === "fresh") {
        badge.classList.add("fresh");
    } else if (statusText === "available") {
        badge.classList.add("available");
    } else {
        badge.classList.add("unavailable");
    }
    const tsLabel = updated ? ` (${new Date(updated).toLocaleString()})` : "";
    badge.innerHTML = `<i class="dot"></i>Trivy DB: ${escapeHtml(statusText)}${escapeHtml(tsLabel)}`;
}

const BANDIT_DISMISSAL_REASONS = [
    { value: "false_positive", label: "False positive" },
    { value: "used_in_tests", label: "Used in tests" },
    { value: "wont_fix", label: "Won't fix" },
    { value: "mitigated", label: "Mitigated (comment required)" },
];

const CVE_DISMISSAL_REASONS = [
    { value: "fix_started", label: "A fix has already been started" },
    { value: "inaccurate", label: "This alert is inaccurate or incorrect" },
    { value: "not_used", label: "Vulnerable code is not actually used" },
    { value: "no_bandwidth", label: "No bandwidth to fix this" },
    { value: "tolerable_risk", label: "Risk is tolerable to this project (comment required)" },
];

const COMMENT_REQUIRED_REASONS = new Set(["mitigated", "tolerable_risk"]);

const TIER_REQUIREMENTS_MAP = {
    api_server: "webai_api_server/requirements.txt",
    dashboard: "webai_local_server/webai_dashboard/requirements.txt",
    playwright_client: "webai_playwright_python/requirements.txt",
    worker: "worker/requirements.txt",
};

function resolveFindingFile(finding) {
    if (!finding || typeof finding !== "object") return "";
    const source = String(finding.source || "").trim().toLowerCase();
    if (source === "pip-audit") {
        const tier = String(finding.tier || "").trim();
        return TIER_REQUIREMENTS_MAP[tier] || "requirements.txt";
    }
    return String(finding.target || "").replace(/\\/g, "/").replace(/^\.\//, "");
}

function renderSecurityFindings(scanData) {
    renderToolBadges(scanData.tool_status);
    renderTrivyFreshnessBadge(scanData.trivy_db, scanData.db_updated_at);

    const summaryEl = $("securitySummaryBadges");
    const summary = scanData.summary || {};
    if (summaryEl) {
        const levels = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"];
        summaryEl.innerHTML = levels.map((lvl) => {
            const count = Number(summary[lvl] || 0);
            return `<span class="sev-pill ${lvl}">${lvl}: ${count}</span>`;
        }).join("");
    }

    const warningsEl = $("securityWarnings");
    const warnings = Array.isArray(scanData.warnings) ? scanData.warnings : [];
    if (warningsEl) {
        if (warnings.length) {
            warningsEl.classList.remove("hidden");
            warningsEl.innerHTML = warnings.map((w) => `<div>⚠ ${escapeHtml(w)}</div>`).join("");
        } else {
            warningsEl.classList.add("hidden");
            warningsEl.innerHTML = "";
        }
    }

    const allFindings = Array.isArray(scanData.findings) ? scanData.findings : [];
    const suppressedCount = Number(
        scanData.suppressed_count ?? allFindings.filter((f) => Boolean(f && f.suppressed)).length
    );
    const activeCount = Number(
        scanData.total_findings ?? allFindings.filter((f) => !(f && f.suppressed)).length
    );

    if ($("suppressedCountBadge")) {
        $("suppressedCountBadge").textContent = String(suppressedCount);
    }

    const metaEl = $("securityFindingsMeta");
    if (metaEl) {
        const scannedAt = scanData.scanned_at ? new Date(scanData.scanned_at).toLocaleString() : "just now";
        metaEl.textContent = `${activeCount} active / ${suppressedCount} dismissed — scanned ${scannedAt}`;
    }

    const tbody = $("securityFindingsBody");
    if (!tbody) return;
    const showDismissed = Boolean($("showDismissedToggle")?.checked);
    const searchQuery = String(state.findingsSearch || "").trim().toLowerCase();
    const severityFilter = String(state.findingsSeverity || "ALL").trim().toUpperCase();
    const sourceFilter = String(state.findingsSource || "ALL").trim().toLowerCase();
    const tierFilter = String(state.findingsTier || "ALL").trim().toLowerCase();

    const visibleFindings = (showDismissed
        ? allFindings
        : allFindings.filter((f) => !(f && f.suppressed))
    ).filter((f) => {
        if (!f) return false;
        if (severityFilter !== "ALL" && String(f.severity || "UNKNOWN").trim().toUpperCase() !== severityFilter) {
            return false;
        }
        if (sourceFilter !== "all" && String(f.source || "").trim().toLowerCase() !== sourceFilter) {
            return false;
        }
        if (tierFilter !== "all" && String(f.tier || "").trim().toLowerCase() !== tierFilter) {
            return false;
        }
        if (searchQuery) {
            const fileToEdit = resolveFindingFile(f);
            const haystack = `${f.issue_id || ""} ${f.target || ""} ${fileToEdit} ${f.summary || ""}`.toLowerCase();
            if (!haystack.includes(searchQuery)) return false;
        }
        return true;
    });

    const total = visibleFindings.length;
    const pageSize = Math.max(1, Number(state.findingsPageSize) || 10);
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    state.findingsPage = Math.min(Math.max(1, Number(state.findingsPage) || 1), totalPages);

    const startIdx = (state.findingsPage - 1) * pageSize;
    const endIdx = Math.min(startIdx + pageSize, total);
    const pageFindings = visibleFindings.slice(startIdx, endIdx);

    if ($("findingsPaginationSummary")) {
        $("findingsPaginationSummary").textContent = total === 0
            ? "Showing 0 of 0"
            : `Showing ${startIdx + 1}–${endIdx} of ${total}`;
    }
    if ($("findingsPageIndicator")) {
        $("findingsPageIndicator").textContent = `Page ${state.findingsPage} of ${totalPages}`;
    }
    if ($("findingsPrevBtn")) {
        $("findingsPrevBtn").disabled = total === 0 || state.findingsPage <= 1;
    }
    if ($("findingsNextBtn")) {
        $("findingsNextBtn").disabled = total === 0 || state.findingsPage >= totalPages;
    }
    if ($("findingsPageSizeSelect")) {
        $("findingsPageSizeSelect").value = String(pageSize);
    }

    if (!total) {
        const hasFilters = Boolean(searchQuery || severityFilter !== "ALL" || sourceFilter !== "all" || tierFilter !== "all");
        const emptyMsg = hasFilters
            ? "No findings match the current search or filters."
            : (suppressedCount > 0 && !showDismissed
                ? `No active vulnerabilities or SAST issues (${suppressedCount} dismissed — enable “Show Dismissed” to view).`
                : "No vulnerabilities or SAST issues detected.");
        tbody.innerHTML = `<tr><td colspan="10" class="empty-state">${escapeHtml(emptyMsg)}</td></tr>`;
        return;
    }

    const validTiers = new Set(["api_server", "dashboard", "playwright_client", "worker"]);
    const allowDismiss = isAdminRole();

    tbody.innerHTML = pageFindings.map((f, idx) => {
        const sev = String(f.severity || "UNKNOWN").toUpperCase();
        const rawTarget = String(f.target || "");
        const fileToEdit = resolveFindingFile(f);
        const pkgName = rawTarget.includes("==") ? rawTarget.split("==")[0].trim() : rawTarget;
        const fixVer = f.fix_available ? String(f.fix_available).trim() : "";
        const fixTier = validTiers.has(String(f.tier || "")) ? String(f.tier) : "dashboard";
        const isSuppressed = Boolean(f.suppressed);
        const supMeta = (f.suppression && typeof f.suppression === "object") ? f.suppression : null;

        const actionButtons = [];
        const scanBusy = Boolean(state.isSecurityScanning);
        const fixDisabledAttr = (scanBusy || state.isUpgradeRunning) ? " disabled" : "";
        const actionDisabledAttr = scanBusy ? " disabled" : "";
        if (!isSuppressed && fixVer) {
            actionButtons.push(
                `<button type="button" class="btn btn-accent btn-sm test-fix-upgrade-btn" data-fix-target="${escapeHtml(pkgName)}" data-fix-version="${escapeHtml(fixVer)}" data-fix-tier="${escapeHtml(fixTier)}"${fixDisabledAttr}>🧪 Test Fix Upgrade</button>`
            );
        }
        if (!isSuppressed && allowDismiss) {
            actionButtons.push(
                `<button type="button" class="btn btn-ghost btn-sm dismiss-alert-btn" data-finding-index="${idx}"${actionDisabledAttr}>Dismiss</button>`
            );
        }
        if (isSuppressed && allowDismiss && supMeta && supMeta.id) {
            actionButtons.push(
                `<button type="button" class="btn btn-ghost btn-sm restore-suppression-btn" data-suppression-id="${escapeHtml(String(supMeta.id))}"${actionDisabledAttr}>Restore</button>`
            );
        }

        const actionCell = actionButtons.length
            ? `<div class="finding-actions-cell">${actionButtons.join("")}</div>`
            : `<span class="muted">${isSuppressed ? "Dismissed" : "—"}</span>`;

        const supBadge = isSuppressed && supMeta
            ? `<div><span class="suppression-badge" title="${escapeHtml(String(supMeta.comment || ""))}">Dismissed: ${escapeHtml(String(supMeta.reason || ""))}</span></div>`
            : "";

        return `
          <tr class="${isSuppressed ? "finding-row-suppressed" : ""}">
            <td><span class="sev-pill ${escapeHtml(sev)}">${escapeHtml(sev)}</span></td>
            <td>${escapeHtml(f.source || "")}</td>
            <td>${escapeHtml(f.tier || "")}</td>
            <td><code>${escapeHtml(rawTarget)}</code></td>
            <td class="file-to-edit-cell"><code>${escapeHtml(fileToEdit)}</code></td>
            <td><code>${escapeHtml(f.issue_id || "")}</code></td>
            <td>${fixVer ? `<code>${escapeHtml(fixVer)}</code>` : `<span class="muted">None</span>`}</td>
            <td>${escapeHtml(f.action_type || "")}</td>
            <td>${escapeHtml(f.summary || "")}${supBadge}</td>
            <td>${actionCell}</td>
          </tr>
        `;
    }).join("");

    tbody.querySelectorAll(".test-fix-upgrade-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            const target = btn.dataset.fixTarget || "";
            const version = btn.dataset.fixVersion || "";
            const tier = btn.dataset.fixTier || "dashboard";
            if ($("upgradeTierSelect")) $("upgradeTierSelect").value = tier;
            if ($("upgradeTargetInput")) $("upgradeTargetInput").value = target;
            if ($("upgradeTargetVersionInput")) $("upgradeTargetVersionInput").value = version;
            ["upgradePythonSelect", "upgradeNodeSelect", "upgradePlaywrightSelect", "upgradePackageSelect"].forEach((selId) => {
                const sel = $(selId);
                if (sel) {
                    sel.value = "";
                    sel.selectedIndex = 0;
                }
            });
            $("upgradeScorecardSection")?.scrollIntoView({ behavior: "smooth", block: "start" });
            runUpgradeSandbox(target, version, tier, Boolean($("upgradeDryRunCheckbox")?.checked));
        });
    });

    tbody.querySelectorAll(".dismiss-alert-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            const idx = Number(btn.dataset.findingIndex);
            const finding = pageFindings[idx];
            if (finding) openDismissModal(finding);
        });
    });

    tbody.querySelectorAll(".restore-suppression-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            const supId = btn.dataset.suppressionId || "";
            if (supId) restoreSuppression(supId);
        });
    });
}

function updateDismissCommentRequirement() {
    const reason = String($("dismissReasonSelect")?.value || "").trim();
    const required = COMMENT_REQUIRED_REASONS.has(reason);
    const hint = $("dismissCommentHint");
    const input = $("dismissCommentInput");
    if (hint) {
        hint.textContent = required ? "(required)" : "(optional)";
        hint.style.color = required ? "var(--warning)" : "";
    }
    if (input) {
        input.required = required;
    }
}

function openDismissModal(finding) {
    if (!isAdminRole()) {
        toast("ADMIN role is required to dismiss alerts.", "error");
        return;
    }
    state.pendingDismissFinding = finding;
    const source = String(finding.source || "").toLowerCase();
    const reasons = (source === "bandit" || source === "gitleaks")
        ? BANDIT_DISMISSAL_REASONS
        : CVE_DISMISSAL_REASONS;

    if ($("dismissAlertContext")) {
        $("dismissAlertContext").innerHTML = `
          <div><strong>Source:</strong> <code>${escapeHtml(source)}</code> &nbsp; <strong>Issue:</strong> <code>${escapeHtml(finding.issue_id || "")}</code></div>
          <div style="margin-top:0.25rem;"><strong>Target:</strong> <code>${escapeHtml(finding.target || "")}</code></div>
        `;
    }
    const sel = $("dismissReasonSelect");
    if (sel) {
        sel.innerHTML = reasons.map((r) => `<option value="${escapeHtml(r.value)}">${escapeHtml(r.label)}</option>`).join("");
    }
    if ($("dismissCommentInput")) $("dismissCommentInput").value = "";
    if ($("dismissAlertError")) {
        $("dismissAlertError").textContent = "";
        $("dismissAlertError").classList.add("hidden");
    }
    updateDismissCommentRequirement();
    showModal("dismissAlertModal");
}

async function submitDismissAlert(event) {
    event.preventDefault();
    const finding = state.pendingDismissFinding;
    if (!finding) return;

    const reason = String($("dismissReasonSelect")?.value || "").trim();
    const comment = String($("dismissCommentInput")?.value || "").trim();
    const errEl = $("dismissAlertError");
    if (errEl) errEl.classList.add("hidden");

    if (COMMENT_REQUIRED_REASONS.has(reason) && !comment) {
        if (errEl) {
            errEl.textContent = `A comment is required when dismissing with '${reason}'.`;
            errEl.classList.remove("hidden");
        }
        return;
    }

    const btn = $("confirmDismissAlertBtn");
    if (btn) {
        btn.disabled = true;
        btn.textContent = "Dismissing…";
    }
    try {
        await api("/api/security/suppressions", {
            method: "POST",
            json: {
                source: String(finding.source || "").toLowerCase(),
                issue_id: String(finding.issue_id || ""),
                target: String(finding.target || ""),
                tier: String(finding.tier || "codebase"),
                reason,
                comment,
            },
        });
        hideModal("dismissAlertModal");
        state.pendingDismissFinding = null;
        toast(`Dismissed ${finding.issue_id} (${reason}).`, "success");
        await runSecurityScan({ resetPage: false });
    } catch (err) {
        if (errEl) {
            errEl.textContent = `Dismiss failed: ${err.message}`;
            errEl.classList.remove("hidden");
        }
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = "Confirm Dismiss";
        }
    }
}

async function restoreSuppression(suppressionId) {
    if (!isAdminRole()) {
        toast("ADMIN role is required to restore alerts.", "error");
        return;
    }
    try {
        await api(`/api/security/suppressions/${encodeURIComponent(suppressionId)}`, {
            method: "DELETE",
        });
        toast("Alert restored.", "success");
        await runSecurityScan({ resetPage: false });
    } catch (err) {
        toast(`Restore failed: ${err.message}`, "error", 6000);
    }
}

function setSecurityScanUiBusy(busy) {
    const isBusy = Boolean(busy);
    if ($("scanVulnerabilitiesBtn")) {
        $("scanVulnerabilitiesBtn").disabled = isBusy;
    }
    if ($("checkUpgradesBtn")) {
        $("checkUpgradesBtn").disabled = isBusy;
    }
    if ($("testUpgradeBtn")) {
        $("testUpgradeBtn").disabled = isBusy || Boolean(state.isUpgradeRunning);
    }
    const tbody = $("securityFindingsBody");
    if (tbody) {
        tbody.querySelectorAll(".test-fix-upgrade-btn").forEach((btn) => {
            btn.disabled = isBusy || Boolean(state.isUpgradeRunning);
        });
        tbody.querySelectorAll(".dismiss-alert-btn, .restore-suppression-btn").forEach((btn) => {
            btn.disabled = isBusy;
        });
    }
    $("securityFindingsTable")?.classList.toggle("is-readonly", isBusy);
    $("upgradeSelectorPanel")?.classList.toggle("is-readonly", isBusy);
}

async function runSecurityScan({ resetPage = true } = {}) {
    if (!state.apiKey && !state.accessToken) return showModal("authModal");
    if (state.isSecurityScanning) {
        return;
    }
    state.isSecurityScanning = true;
    setSecurityScanUiBusy(true);
    const btn = $("scanVulnerabilitiesBtn");
    if (btn) {
        btn.textContent = "Scanning…";
    }
    try {
        const data = await api("/api/security/scan", { method: "POST", json: {} });
        state.securityScan = data;
        if (resetPage) {
            state.findingsPage = 1;
        }
        renderSecurityFindings(data);
        toast(`Security scan finished (${Number(data.total_findings ?? (data.findings || []).length)} findings).`, "success");
    } catch (err) {
        toast(`Security scan failed: ${err.message}`, "error", 6000);
    } finally {
        state.isSecurityScanning = false;
        setSecurityScanUiBusy(false);
        if (btn) {
            btn.textContent = "🔍 Scan Vulnerabilities";
        }
    }
}

function populateUpgradeSelectors(scanData) {
    if (scanData.tool_status) {
        renderToolBadges(scanData.tool_status);
    }
    const metaEl = $("upgradeScanMeta");
    if (metaEl) {
        const scannedAt = scanData.scanned_at ? new Date(scanData.scanned_at).toLocaleString() : "just now";
        const pkgCount = Array.isArray(scanData.packages) ? scanData.packages.length : 0;
        metaEl.textContent = `Loaded ${pkgCount} package(s) across tiers — ${scannedAt}`;
    }

    const runtimes = Array.isArray(scanData.runtimes) ? scanData.runtimes : [];
    const runtimeSelects = [
        { id: "upgradePythonSelect", name: "python" },
        { id: "upgradeNodeSelect", name: "node" },
        { id: "upgradePlaywrightSelect", name: "playwright" },
    ];
    runtimeSelects.forEach(({ id, name }) => {
        const sel = $(id);
        if (!sel) return;
        const item = runtimes.find((r) => String(r.name || "").toLowerCase() === name);
        if (!item) {
            sel.innerHTML = `<option value="">Not detected</option>`;
            return;
        }
        const cur = item.current_version || "missing";
        const latest = item.latest_version || "";
        const label = latest ? `${item.name} ${cur} → ${latest}` : `${item.name} ${cur}`;
        const valObj = JSON.stringify({
            target: item.name,
            version: latest || cur,
            tier: item.tier === "system" ? "dashboard" : (item.tier || "dashboard"),
        });
        sel.innerHTML = `
          <option value="" selected>Select ${escapeHtml(item.name)}…</option>
          <option value="${escapeHtml(valObj)}">${escapeHtml(label)}</option>
        `;
        sel.value = "";
        sel.selectedIndex = 0;
    });

    const pkgSel = $("upgradePackageSelect");
    const packages = Array.isArray(scanData.packages) ? scanData.packages : [];
    if (pkgSel) {
        const options = packages.map((p) => {
            const cur = p.current_version || "?";
            const latest = p.latest_version || "";
            const badge = p.update_available ? " [UPDATE]" : "";
            const label = `[${p.tier}] ${p.name} (${cur}${latest ? ` → ${latest}` : ""})${badge}`;
            const valObj = JSON.stringify({
                target: p.name,
                version: latest || cur,
                tier: p.tier || "dashboard",
            });
            return `<option value="${escapeHtml(valObj)}">${escapeHtml(label)}</option>`;
        });
        pkgSel.innerHTML = `<option value="" selected>Select a library…</option>${options.join("")}`;
        pkgSel.value = "";
        pkgSel.selectedIndex = 0;
        if (pkgSel.value) {
            handleUpgradeDropdownSelection(pkgSel);
        }
    }
}

function handleUpgradeDropdownSelection(selectEl) {
    if (!selectEl || !selectEl.value) return;
    ["upgradePythonSelect", "upgradeNodeSelect", "upgradePlaywrightSelect", "upgradePackageSelect"].forEach((selId) => {
        const other = $(selId);
        if (other && other !== selectEl) {
            other.value = "";
            other.selectedIndex = 0;
        }
    });
    try {
        const parsed = JSON.parse(selectEl.value);
        if (parsed.tier && $("upgradeTierSelect")) {
            const validTiers = new Set(["api_server", "dashboard", "playwright_client", "worker"]);
            $("upgradeTierSelect").value = validTiers.has(parsed.tier) ? parsed.tier : "dashboard";
        }
        if (parsed.target && $("upgradeTargetInput")) {
            $("upgradeTargetInput").value = parsed.target;
        }
        if (parsed.version && $("upgradeTargetVersionInput")) {
            $("upgradeTargetVersionInput").value = parsed.version;
        }
    } catch {
        // Ignore malformed option payload
    }
}

async function checkAvailableUpgrades() {
    if (!state.apiKey && !state.accessToken) return showModal("authModal");
    const btn = $("checkUpgradesBtn");
    if (btn) {
        btn.disabled = true;
        btn.textContent = "Checking…";
    }
    try {
        const data = await api("/api/upgrades/scan?check_pypi=true");
        state.upgradeScan = data;
        populateUpgradeSelectors(data);
        toast("Checked runtime and package upgrades.", "success");
    } catch (err) {
        toast(`Upgrade scan failed: ${err.message}`, "error", 6000);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = "⬆ Check Upgrades";
        }
    }
}

function updateUpgradeActionButtons() {
    const run = state.currentUpgradeRun;
    const approveBtn = $("approveUpgradeBtn");
    const discussBtn = $("discussUpgradeBtn");
    const rejectBtn = $("rejectUpgradeBtn");

    const finalized = Boolean(run && (run.status === "approved" || run.status === "rejected"));
    if (approveBtn) {
        const canApprove = Boolean(run && run.all_gates_green === true && isAdminRole() && !finalized);
        approveBtn.disabled = !canApprove;
        approveBtn.title = !isAdminRole()
            ? "ADMIN role is required to approve upgrades"
            : (run && run.all_gates_green ? "Approve and prepare upgrade branch" : "Requires all 5 gates green");
    }
    if (discussBtn) {
        discussBtn.disabled = !(run && run.triage_payload);
    }
    if (rejectBtn) {
        rejectBtn.disabled = !(run && run.run_id && !finalized);
    }
}

function renderImpactMap(impactMap) {
    const body = $("upgradeImpactMapBody");
    if (!body) return;
    if (!impactMap || typeof impactMap !== "object") {
        body.innerHTML = `<span class="muted">No impact map returned.</span>`;
        return;
    }
    const files = Array.isArray(impactMap.affected_files) ? impactMap.affected_files : [];
    const tests = Array.isArray(impactMap.affected_tests) ? impactMap.affected_tests : [];
    const nodes = Array.isArray(impactMap.graph_nodes) ? impactMap.graph_nodes : [];

    const formatEntries = (arr, emptyText) => {
        if (!arr.length) return `<span class="muted">${escapeHtml(emptyText)}</span>`;
        return `<div class="impact-chip-list">${arr.map((item) => {
            if (typeof item === "string") {
                return `<span class="impact-chip">${escapeHtml(item)}</span>`;
            }
            const label = item.path || item.name || item.id || JSON.stringify(item);
            const lines = Array.isArray(item.lines) && item.lines.length ? ` (L${item.lines.join(",")})` : "";
            return `<span class="impact-chip">${escapeHtml(String(label) + lines)}</span>`;
        }).join("")}</div>`;
    };

    body.innerHTML = `
      <div><strong>Affected Files (${files.length}):</strong> ${formatEntries(files, "None detected")}</div>
      <div><strong>Affected Tests (${tests.length}):</strong> ${formatEntries(tests, "None detected")}</div>
      <div><strong>Graphify Nodes (${nodes.length}):</strong> ${formatEntries(nodes, "None linked")}</div>
    `;
}

function renderUpgradeScorecard(run) {
    const subtitle = $("upgradeScorecardSubtitle");
    const overallBadge = $("upgradeOverallStatusBadge");
    if (subtitle) {
        subtitle.textContent = `Run ${run.run_id}: ${run.target} (${run.current_version || "?"} → ${run.target_version}) in tier '${run.tier}'`;
    }
    if (overallBadge) {
        const st = String(run.status || (run.all_gates_green ? "passed" : "blocked")).toLowerCase();
        overallBadge.textContent = st.toUpperCase();
        overallBadge.className = `status-pill ${escapeHtml(st)}`;
    }

    const gates = run.gates || {};
    const gateDefs = [
        { key: "gate1_static_import", defaultDesc: "uv install, compileall, node --check, import smoke" },
        { key: "gate2_security_scan", defaultDesc: "Unified CVE diff check" },
        { key: "gate3_pytest_diff", defaultDesc: "Regression test suite diff" },
        { key: "gate4_golden_e2e", defaultDesc: "ARIA snapshot hash verification" },
        { key: "gate5_ai_triage", defaultDesc: "Structured remediation bundle" },
    ];

    gateDefs.forEach(({ key, defaultDesc }) => {
        const card = $(`gateCard_${key}`);
        if (!card) return;
        const gate = gates[key] || {};
        const st = String(gate.status || (gate.passed ? "passed" : "failed")).toLowerCase();
        card.classList.remove("gate-passed", "gate-failed", "gate-skipped", "gate-ready");
        card.classList.add(`gate-${st}`);
        const pill = card.querySelector(".status-pill");
        if (pill) {
            pill.textContent = st;
            pill.className = `status-pill ${st}`;
        }
        const detailEl = card.querySelector(".gate-detail");
        if (detailEl) {
            const errs = Array.isArray(gate.errors) ? gate.errors : [];
            if (errs.length) {
                detailEl.textContent = errs.join("; ");
            } else if (key === "gate5_ai_triage" && gate.needed) {
                detailEl.textContent = "Triage bundle ready — click Discuss / Propose Fix.";
            } else if (key === "gate5_ai_triage" && st === "skipped") {
                detailEl.textContent = "Skipped (Gates 1–4 green).";
            } else {
                detailEl.textContent = defaultDesc;
            }
        }
    });

    renderImpactMap(run.impact_map);
    const resultEl = $("upgradeActionResult");
    if (resultEl) {
        resultEl.classList.add("hidden");
        resultEl.innerHTML = "";
    }
    updateUpgradeActionButtons();
}

function setUpgradeButtonsDisabled(disabled) {
    const freezeUpgrade = Boolean(disabled);
    const isDisabled = freezeUpgrade || Boolean(state.isSecurityScanning);
    const testBtn = $("testUpgradeBtn");
    if (testBtn) {
        testBtn.disabled = isDisabled;
    }
    const tbody = $("securityFindingsBody");
    if (tbody) {
        tbody.querySelectorAll(".test-fix-upgrade-btn").forEach((btn) => {
            btn.disabled = isDisabled;
        });
    }
    $("upgradeScorecardSection")?.classList.toggle("is-readonly", freezeUpgrade);
    if (freezeUpgrade) {
        [$("approveUpgradeBtn"), $("discussUpgradeBtn"), $("rejectUpgradeBtn")].forEach((b) => {
            if (b) b.disabled = true;
        });
        const overallBadge = $("upgradeOverallStatusBadge");
        if (overallBadge) {
            overallBadge.textContent = "TESTING…";
            overallBadge.className = "status-pill running";
        }
    } else {
        const overallBadge = $("upgradeOverallStatusBadge");
        if (overallBadge && overallBadge.textContent === "TESTING…") {
            const run = state.currentUpgradeRun;
            if (run) {
                const st = String(run.status || (run.all_gates_green ? "passed" : "blocked")).toLowerCase();
                overallBadge.textContent = st.toUpperCase();
                overallBadge.className = `status-pill ${st}`;
            } else {
                overallBadge.textContent = "PENDING";
                overallBadge.className = "status-pill";
            }
        }
        updateUpgradeActionButtons();
    }
}

async function runUpgradeSandbox(target, targetVersion, tier, dryRun = false) {
    if (!state.apiKey && !state.accessToken) return showModal("authModal");
    if (state.isUpgradeRunning) {
        toast("An upgrade sandbox run is already in progress. Please wait for it to finish.", "info");
        return;
    }
    if (!target || !targetVersion) {
        toast("Target and target version are required.", "error");
        return;
    }
    state.isUpgradeRunning = true;
    setUpgradeButtonsDisabled(true);
    const btn = $("testUpgradeBtn");
    if (btn) {
        btn.textContent = "Testing 5 Gates…";
    }
    try {
        const res = await api("/api/upgrades/run", {
            method: "POST",
            json: {
                target: target.trim(),
                target_version: targetVersion.trim(),
                tier: (tier || "dashboard").trim(),
                dry_run: Boolean(dryRun),
            },
        });
        state.currentUpgradeRun = res;
        renderUpgradeScorecard(res);
        toast(
            res.all_gates_green
                ? `All 5 gates passed for ${res.target}==${res.target_version}!`
                : `Upgrade sandbox blocked for ${res.target}==${res.target_version}. Check failed gates or AI Triage.`,
            res.all_gates_green ? "success" : "info",
            6000
        );
    } catch (err) {
        toast(`Upgrade sandbox failed: ${err.message}`, "error", 6000);
    } finally {
        state.isUpgradeRunning = false;
        setUpgradeButtonsDisabled(false);
        updateUpgradeActionButtons();
        if (btn) {
            btn.textContent = "🧪 Test Upgrade";
        }
    }
}

async function approveCurrentUpgrade() {
    const run = state.currentUpgradeRun;
    if (!run || !run.run_id) return;
    if (!isAdminRole()) {
        toast("ADMIN role is required to approve upgrades.", "error");
        return;
    }
    const btn = $("approveUpgradeBtn");
    if (btn) {
        btn.disabled = true;
        btn.textContent = "Applying…";
    }
    try {
        const res = await api("/api/upgrades/approve", {
            method: "POST",
            json: { run_id: run.run_id },
        });
        state.currentUpgradeRun = { ...run, status: "approved" };
        const overallBadge = $("upgradeOverallStatusBadge");
        if (overallBadge) {
            overallBadge.textContent = "APPROVED";
            overallBadge.className = "status-pill approved";
        }
        const resultEl = $("upgradeActionResult");
        if (resultEl) {
            resultEl.classList.remove("hidden");
            const filesList = Array.isArray(res.updated_files) ? res.updated_files.join(", ") : "";
            resultEl.innerHTML = `<strong>✅ Approved on branch <code>${escapeHtml(res.branch_name || "")}</code></strong><div>${escapeHtml(res.message || "")}</div>${filesList ? `<div class="muted">Updated files: <code>${escapeHtml(filesList)}</code></div>` : ""}`;
        }
        toast(res.message || "Upgrade approved on branch.", "success", 6000);
    } catch (err) {
        toast(`Approve failed: ${err.message}`, "error", 6000);
    } finally {
        if (btn) btn.textContent = "✅ Approve & Apply on Branch";
        updateUpgradeActionButtons();
    }
}

async function rejectCurrentUpgrade() {
    const run = state.currentUpgradeRun;
    if (!run || !run.run_id) return;
    const btn = $("rejectUpgradeBtn");
    if (btn) {
        btn.disabled = true;
        btn.textContent = "Rejecting…";
    }
    try {
        const res = await api("/api/upgrades/reject", {
            method: "POST",
            json: { run_id: run.run_id, reason: "Rejected from dashboard" },
        });
        state.currentUpgradeRun = { ...run, status: "rejected", can_approve: false };
        const overallBadge = $("upgradeOverallStatusBadge");
        if (overallBadge) {
            overallBadge.textContent = "REJECTED";
            overallBadge.className = "status-pill rejected";
        }
        const resultEl = $("upgradeActionResult");
        if (resultEl) {
            resultEl.classList.remove("hidden");
            resultEl.innerHTML = `<strong>✖ Upgrade run <code>${escapeHtml(res.run_id || run.run_id)}</code> rejected.</strong>`;
        }
        toast(`Upgrade run ${run.run_id} rejected.`, "info", 4500);
    } catch (err) {
        toast(`Reject failed: ${err.message}`, "error", 6000);
    } finally {
        if (btn) btn.textContent = "✖ Reject";
        updateUpgradeActionButtons();
    }
}

function openTriageModal() {
    const run = state.currentUpgradeRun;
    const payload = run && run.triage_payload;
    if (!payload) {
        toast("No AI triage bundle available for this run.", "info");
        return;
    }
    if ($("aiTriageMeta")) {
        $("aiTriageMeta").textContent = `${payload.target || ""} (${payload.current_version || "?"} → ${payload.target_version || ""}) | Tier: ${payload.tier || ""} | Failing gates: ${(payload.failing_gates || []).join(", ")}`;
    }
    if ($("aiTriagePromptText")) {
        $("aiTriagePromptText").textContent = payload.suggested_prompt || "";
    }
    if ($("aiTriageDetailsText")) {
        $("aiTriageDetailsText").textContent = JSON.stringify({
            tracebacks: payload.tracebacks || {},
            diffs: payload.diffs || {},
        }, null, 2);
    }
    const snippetsEl = $("aiTriageSnippets");
    if (snippetsEl) {
        const snippets = Array.isArray(payload.affected_snippets) ? payload.affected_snippets : [];
        snippetsEl.innerHTML = snippets.length
            ? snippets.map((s) => `
                <div style="margin-top:0.5rem;">
                  <div class="muted" style="font-size:0.78rem;margin-bottom:0.2rem;"><code>${escapeHtml(s.path || "")}</code></div>
                  <pre class="output-pre triage-pre">${escapeHtml(s.snippet || "")}</pre>
                </div>
              `).join("")
            : `<div class="muted" style="font-size:0.82rem;">No AST snippets captured.</div>`;
    }
    showModal("aiTriageModal");
}

async function copyTriagePrompt() {
    const text = $("aiTriagePromptText")?.textContent || "";
    if (!text) return;
    try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(text);
        }
        toast("Copied AI triage prompt to clipboard.", "success", 3000);
    } catch {
        toast("Clipboard unavailable; select and copy the prompt manually.", "info", 3500);
    }
}

function bindEvents() {
    $("loginBtn").addEventListener("click", () => showModal("authModal"));
    $("logoutBtn").addEventListener("click", () => { clearSession(); location.reload(); });
    $("settingsBtn")?.addEventListener("click", openSettingsModal);
    $("saveSettingsBtn")?.addEventListener("click", saveSystemSettings);
    $("manageCuratedModelsBtn")?.addEventListener("click", toggleCuratedModelsManager);
    $("addCuratedModelBtn")?.addEventListener("click", addCuratedModel);
    $("loadLiveSuggestionsBtn")?.addEventListener("click", loadLiveModelSuggestions);
    $("settingVisionProvider")?.addEventListener("change", (e) => {
        loadProviderModels(e.target.value, "");
    });
    [$("targetMachineSelect"), $("runTargetMachineSelect"), $("autonomousTargetMachineSelect")].forEach((sel) => {
        sel?.addEventListener("change", (e) => setSelectedMachineId(e.target.value));
    });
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
    $("refreshBtn").addEventListener("click", () => { loadAutomations(); loadSkills(); loadExecutions(); refreshHealth(); loadMachines(); });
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
    $("scheduleForm")?.addEventListener("submit", handleCreateSchedule);
    $("refreshSchedulesBtn")?.addEventListener("click", loadSchedules);
    $("confirmRunBtn").addEventListener("click", confirmRun);
    $("confirmDeleteBtn").addEventListener("click", confirmDelete);
    document.querySelectorAll(".dashboard-nav-tab").forEach((btn) =>
        btn.addEventListener("click", () => switchWorkspaceTab(btn.dataset.workspaceTab)));
    $("scanVulnerabilitiesBtn")?.addEventListener("click", () => runSecurityScan({ resetPage: true }));
    $("checkUpgradesBtn")?.addEventListener("click", checkAvailableUpgrades);
    $("showDismissedToggle")?.addEventListener("change", () => {
        state.findingsPage = 1;
        if (state.securityScan) renderSecurityFindings(state.securityScan);
    });
    $("findingsSearchInput")?.addEventListener("input", (e) => {
        state.findingsSearch = String(e.target.value || "");
        state.findingsPage = 1;
        if (state.securityScan) renderSecurityFindings(state.securityScan);
    });
    $("findingsSeverityFilter")?.addEventListener("change", (e) => {
        state.findingsSeverity = String(e.target.value || "ALL");
        state.findingsPage = 1;
        if (state.securityScan) renderSecurityFindings(state.securityScan);
    });
    $("findingsSourceFilter")?.addEventListener("change", (e) => {
        state.findingsSource = String(e.target.value || "ALL");
        state.findingsPage = 1;
        if (state.securityScan) renderSecurityFindings(state.securityScan);
    });
    $("findingsTierFilter")?.addEventListener("change", (e) => {
        state.findingsTier = String(e.target.value || "ALL");
        state.findingsPage = 1;
        if (state.securityScan) renderSecurityFindings(state.securityScan);
    });
    $("findingsClearFiltersBtn")?.addEventListener("click", () => {
        state.findingsSearch = "";
        state.findingsSeverity = "ALL";
        state.findingsSource = "ALL";
        state.findingsTier = "ALL";
        state.findingsPage = 1;
        if ($("findingsSearchInput")) $("findingsSearchInput").value = "";
        if ($("findingsSeverityFilter")) $("findingsSeverityFilter").value = "ALL";
        if ($("findingsSourceFilter")) $("findingsSourceFilter").value = "ALL";
        if ($("findingsTierFilter")) $("findingsTierFilter").value = "ALL";
        if (state.securityScan) renderSecurityFindings(state.securityScan);
    });
    $("findingsPageSizeSelect")?.addEventListener("change", (e) => {
        state.findingsPageSize = Math.max(1, Number(e.target.value) || 10);
        state.findingsPage = 1;
        if (state.securityScan) renderSecurityFindings(state.securityScan);
    });
    $("findingsPrevBtn")?.addEventListener("click", () => {
        if (state.findingsPage > 1) {
            state.findingsPage -= 1;
            if (state.securityScan) renderSecurityFindings(state.securityScan);
        }
    });
    $("findingsNextBtn")?.addEventListener("click", () => {
        state.findingsPage += 1;
        if (state.securityScan) renderSecurityFindings(state.securityScan);
    });
    $("dismissReasonSelect")?.addEventListener("change", updateDismissCommentRequirement);
    $("dismissAlertForm")?.addEventListener("submit", submitDismissAlert);
    [$("upgradePythonSelect"), $("upgradeNodeSelect"), $("upgradePlaywrightSelect"), $("upgradePackageSelect")].forEach((sel) => {
        sel?.addEventListener("change", () => handleUpgradeDropdownSelection(sel));
    });
    $("upgradeRunForm")?.addEventListener("submit", (e) => {
        e.preventDefault();
        runUpgradeSandbox(
            $("upgradeTargetInput")?.value || "",
            $("upgradeTargetVersionInput")?.value || "",
            $("upgradeTierSelect")?.value || "dashboard",
            Boolean($("upgradeDryRunCheckbox")?.checked)
        );
    });
    $("approveUpgradeBtn")?.addEventListener("click", approveCurrentUpgrade);
    $("discussUpgradeBtn")?.addEventListener("click", openTriageModal);
    $("rejectUpgradeBtn")?.addEventListener("click", rejectCurrentUpgrade);
    $("copyTriagePromptBtn")?.addEventListener("click", copyTriagePrompt);
    document.querySelectorAll("[data-close]").forEach((btn) =>
        btn.addEventListener("click", () => {
            if (btn.dataset.close === "videoTimelineModal") {
                closeTimelineModal();
            } else {
                hideModal(btn.dataset.close);
            }
        }));
    document.querySelectorAll(".modal-backdrop").forEach((backdrop) =>
        backdrop.addEventListener("click", (e) => {
            if (e.target === backdrop) {
                if (backdrop.id === "videoTimelineModal") closeTimelineModal();
                else backdrop.classList.add("hidden");
            }
        }));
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
    loadMachines();
    setInterval(refreshHealth, 30000);
    setInterval(loadMachines, 10000);
    if (state.apiKey || state.accessToken) {
        loadDashboard();
    } else {
        showModal("authModal");
    }
});