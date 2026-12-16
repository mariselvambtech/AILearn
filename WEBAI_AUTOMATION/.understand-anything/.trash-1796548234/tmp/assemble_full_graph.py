import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ua_dir = Path(".understand-anything")
scan = json.loads((ua_dir / "intermediate" / "scan-result.json").read_text(encoding="utf-8"))
partial = json.loads((ua_dir / "intermediate" / "assembled-graph.json").read_text(encoding="utf-8"))
layers = json.loads((ua_dir / "intermediate" / "layers.json").read_text(encoding="utf-8"))
tour = json.loads((ua_dir / "intermediate" / "tour.normalized.json").read_text(encoding="utf-8"))

git_hash = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
proj_meta = scan.get("project", {}) if isinstance(scan.get("project"), dict) else {}

languages = sorted({l for l in scan.get("languages", proj_meta.get("languages", ["Python", "JavaScript", "HTML", "CSS", "PowerShell", "Bash", "Dockerfile", "Markdown"])) if l and l != "unknown"})
frameworks = scan.get("frameworks", proj_meta.get("frameworks", ["FastAPI", "Playwright", "SQLAlchemy", "PostgreSQL", "Cloud Run", "WebSockets"]))

raw_desc = proj_meta.get("description") or scan.get("description") or ""
raw_desc = raw_desc.split("Note: this project has over")[0].strip()

full_graph = {
    "version": "1.0.0",
    "project": {
        "name": proj_meta.get("name") or scan.get("name") or "WEBAI_AUTOMATION",
        "languages": languages,
        "frameworks": frameworks,
        "description": raw_desc or (
            "Enterprise self-healing browser automation platform combining a 13-locator Playwright client, "
            "multi-provider Vision LLM WebSocket brain, Corporate SSO/RBAC FastAPI dashboard, Supabase PostgreSQL API, "
            "stateless GCS storage, and GCP Cloud Run deployment."
        ),
        "analyzedAt": datetime.now(timezone.utc).isoformat(),
        "gitCommitHash": git_hash,
    },
    "nodes": partial["nodes"],
    "edges": partial["edges"],
    "layers": layers,
    "tour": tour,
}

(ua_dir / "intermediate" / "assembled-graph.json").write_text(
    json.dumps(full_graph, indent=2), encoding="utf-8"
)
print(f"Assembled full graph: {len(full_graph['nodes'])} nodes, {len(full_graph['edges'])} edges, {len(layers)} layers, {len(tour)} tour steps, commit={git_hash}")
