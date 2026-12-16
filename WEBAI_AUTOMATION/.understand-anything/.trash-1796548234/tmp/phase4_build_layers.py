import json
from collections import Counter, defaultdict, deque
from pathlib import Path

ua_dir = Path(".understand-anything")
graph = json.loads((ua_dir / "intermediate" / "assembled-graph.json").read_text(encoding="utf-8"))
nodes = graph["nodes"]
edges = graph["edges"]

FILE_LEVEL_TYPES = {"file", "config", "document", "service", "pipeline", "table", "schema", "resource", "endpoint"}
file_nodes = [n for n in nodes if n.get("type") in FILE_LEVEL_TYPES]
node_by_id = {n["id"]: n for n in nodes}
fp_to_file_id = {n["filePath"]: n["id"] for n in file_nodes}

def assign_layer(n):
    fp = n["filePath"]
    ntype = n["type"]

    # 1. Tests
    if (
        fp.startswith("webai_local_server/tests/")
        or fp.startswith("webai_playwright_python/test_")
        or fp == "webai_playwright_python/tests_e2e_page.html"
        or fp.startswith("webai_api_server/test_")
    ):
        return "layer:tests"

    # 2. Infrastructure & Cloud Run Deployment
    if (
        ntype == "service"
        or fp.endswith("Dockerfile")
        or fp.endswith(".dockerignore")
        or fp == "webai_local_server/start_cloud_services.py"
        or fp.startswith("scripts/")
    ):
        return "layer:infrastructure"

    # 3. Config & Skill Recipes
    if (
        ntype == "config"
        or fp.endswith("requirements.txt")
        or fp == "webai_local_server/pytest.ini"
    ):
        return "layer:config-and-recipes"

    # 4. Documentation & Artifacts
    if (
        ntype == "document"
        or fp in {".clinerules", "e", "memory-bank/activeContext"}
    ):
        return "layer:documentation"

    # 5. Dashboard UI & Gateway
    if fp.startswith("webai_local_server/webai_dashboard/"):
        return "layer:dashboard-ui"

    # 6. AI Brain & WebSocket Server
    if (
        fp.startswith("webai_local_server/webai_local_server/")
        or fp == "webai_local_server/local_webai_server.py"
    ):
        return "layer:ai-brain"

    # 7. FastAPI Platform & Database
    if fp.startswith("webai_api_server/") or fp == "web":
        return "layer:api-platform"

    # 8. Browser Automation & Recording Core
    return "layer:browser-core"

layer_defs = [
    (
        "layer:browser-core",
        "Browser Automation & Recording Core",
        "Playwright browser engine, 13-locator self-healing fallback, DOM/CDP inspection, audio-aligned recorder, HITL memory, GCS storage adapter, and CLI task runners."
    ),
    (
        "layer:ai-brain",
        "AI Planning & WebSocket Server",
        "Guided and autonomous WebSocket AI server orchestrating multi-provider VisionLLMRouter calls, circuit breakers, intent routing, and buffered log shipping."
    ),
    (
        "layer:dashboard-ui",
        "Enterprise Dashboard & SSO Portal",
        "FastAPI dashboard gateway and vanilla JS single-page application handling corporate SSO login, RBAC enforcement, live runtime settings, and headless subprocess orchestration."
    ),
    (
        "layer:api-platform",
        "FastAPI Backend & PostgreSQL Platform",
        "Stateless REST API service managing JWT/API-key auth, RBAC roles, Fernet-encrypted credentials, skills/automations CRUD, log retention, and Supabase PostgreSQL models."
    ),
    (
        "layer:infrastructure",
        "Cloud Run Containers & Deployment",
        "Dockerfiles, Cloud Run supervisor entrypoint, and GCP Secret Manager deployment scripts for serverless deployment in asia-south1."
    ),
    (
        "layer:config-and-recipes",
        "Configuration & Skill Recipes",
        "Package manifests, dependency requirements, client configs, HITL recovery caches, and synthesized automation skill JSON recipes."
    ),
    (
        "layer:tests",
        "Verification & Enterprise Test Suites",
        "Unit, integration, end-to-end Playwright dropdown, RBAC, GCS/LLM router, Docker audit, and 50-worker concurrent load test suites."
    ),
    (
        "layer:documentation",
        "Documentation, Memory Bank & Logs",
        "Architectural memory-bank knowledge base, onboarding walkthroughs, Cloud Run client demo runbook, agent rules, and sample extraction text artifacts."
    ),
]

layer_members = defaultdict(list)
for n in sorted(file_nodes, key=lambda x: x["filePath"]):
    lid = assign_layer(n)
    layer_members[lid].append(n["id"])

def assign_container(lid, nid):
    fp = node_by_id[nid]["filePath"]
    if lid == "layer:browser-core":
        if "plugins/" in fp or fp.endswith(("recorder.py", "audio_aligner.py", "audio_transcriber.py")):
            return "Recorder & Plugins"
        if any(fp.endswith(x) for x in ("playwright_actions.py", "fallback_helpers.py", "cdp.py", "cdp_interactive_elements.js", "crawl_helper.py")):
            return "DOM & Self-Healing"
        if any(fp.endswith(x) for x in ("ai.py", "websocket_client.py", "config.py", "meta.py", "__init__.py", "hitl_memory_store.py", "storage_adapter.py", "skill_executor.py", "skill_synthesizer.py")):
            return "Skill & Cloud Core"
        return "CLI & Task Runners"
    if lid == "layer:ai-brain":
        if fp.endswith(("local_webai_server_guided.py", "vision_llm_router.py", "kimi_client.py", "intent_router.py", "server_logger.py")):
            return "WebSocket & Vision Brain"
        return "Compatibility & Module Shims"
    if lid == "layer:api-platform":
        if fp.endswith(("main.py", "run.py", "auth.py", "encryption.py", "utils.py", "timezone_fix.py", "__init__.py")):
            return "API Gateway & Auth"
        if fp.endswith(("database.py", "models.py", "crud.py", "schemas.py", "log_crud.py", "log_schemas.py")):
            return "ORM Models & CRUD"
        if fp == "web" or "add_" in fp or "migrate_" in fp or "init_db" in fp or "view_database" in fp or "check_executions" in fp:
            return "Schema Migrations & Ops"
        return "API Gateway & Auth"
    if lid == "layer:infrastructure":
        if fp.endswith(("Dockerfile", ".dockerignore")) or fp == "webai_local_server/start_cloud_services.py":
            return "Container Images & Runtime"
        return "Deployment & Graph Scripts"
    if lid == "layer:config-and-recipes":
        if "skills/" in fp or fp.endswith(("recorded_steps.json", "synthesized_skill.json")):
            return "Skill & HITL Recipes"
        return "Package & Client Config"
    if lid == "layer:tests":
        if "test_phase" in fp or fp.endswith(("test_dashboard_api.py", "test_dash_synthesize.py", "test_dashboard_skill_delete.py")):
            return "Cloud & RBAC Suites"
        if fp.startswith("webai_local_server/tests/"):
            return "Brain & Core Unit Tests"
        if fp.startswith("webai_api_server/"):
            return "API Endpoint Smoke Tests"
        return "Playwright & CDP Suites"
    if lid == "layer:documentation":
        if fp.startswith("memory-bank/"):
            return "Memory Bank Knowledge"
        if fp.startswith(".agents/") or fp in {".clinerules", "graphify update.txt"}:
            return "Agent & Graphify Rules"
        if fp in {"CLIENT_DEMO_RUNBOOK.md", "walkthrough.md", "implementation_plan.md"} or fp.startswith("webai_"):
            return "Architecture & Runbooks"
        return "Sample Data & Snapshots"
    return None

layers_out = []
for lid, name, desc in layer_defs:
    members = layer_members[lid]
    layer_obj = {
        "id": lid,
        "name": name,
        "description": desc,
        "nodeIds": members,
    }
    if len(members) >= 8:
        groups = defaultdict(list)
        unassigned = []
        for nid in members:
            cname = assign_container(lid, nid)
            if cname:
                groups[cname].append(nid)
            else:
                unassigned.append(nid)
        labels = []
        for cname, g_ids in groups.items():
            if len(g_ids) >= 2:
                labels.append({"name": cname, "nodeIds": g_ids})
        if labels:
            layer_obj["containerLabels"] = labels
    layers_out.append(layer_obj)

# Verify invariant
all_assigned = [nid for l in layers_out for nid in l["nodeIds"]]
assert len(all_assigned) == len(file_nodes), f"Mismatch {len(all_assigned)} vs {len(file_nodes)}"
assert len(set(all_assigned)) == len(file_nodes), "Duplicate node IDs across layers!"

(ua_dir / "intermediate" / "layers.json").write_text(json.dumps(layers_out, indent=2), encoding="utf-8")

# Compute Tour structural analysis (fanIn, fanOut, clusters, nodeSummaryIndex)
fp_fan_in = Counter()
fp_fan_out = Counter()
adj = defaultdict(set)
for e in edges:
    s, t = e["source"], e["target"]
    if s in node_by_id and t in node_by_id:
        sfp = node_by_id[s].get("filePath")
        tfp = node_by_id[t].get("filePath")
        if sfp and tfp and sfp != tfp:
            sn = fp_to_file_id.get(sfp)
            tn = fp_to_file_id.get(tfp)
            if sn and tn:
                fp_fan_out[sn] += 1
                fp_fan_in[tn] += 1
                adj[sn].add(tn)
                adj[tn].add(sn)

tour_stats = {
    "totalFileNodes": len(file_nodes),
    "layersSummary": [{"id": l["id"], "name": l["name"], "count": len(l["nodeIds"]), "containers": [c["name"] for c in l.get("containerLabels", [])]} for l in layers_out],
    "topFanIn": [{"id": k, "count": v, "summary": node_by_id[k]["summary"]} for k, v in fp_fan_in.most_common(25)],
    "topFanOut": [{"id": k, "count": v, "summary": node_by_id[k]["summary"]} for k, v in fp_fan_out.most_common(20)],
}
(ua_dir / "tmp" / "ua-tour-results.json").write_text(json.dumps(tour_stats, indent=2), encoding="utf-8")
print("Wrote layers.json and ua-tour-results.json cleanly!")
for l in layers_out:
    cl = l.get("containerLabels", [])
    print(f"  {l['id']:26s} | files={len(l['nodeIds']):3d} | containers={len(cl)} ({', '.join(c['name'] + ':' + str(len(c['nodeIds'])) for c in cl)})")
