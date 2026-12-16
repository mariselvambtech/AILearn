import ast
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ua_dir = Path(".understand-anything")
graph = json.loads((ua_dir / "intermediate" / "assembled-graph.json").read_text(encoding="utf-8"))
tour = json.loads((ua_dir / "intermediate" / "tour.normalized.json").read_text(encoding="utf-8"))

FILE_LEVEL_TYPES = {"file", "config", "document", "service", "pipeline", "table", "schema", "resource", "endpoint"}
file_nodes = {n["filePath"]: n for n in graph["nodes"] if n.get("type") in FILE_LEVEL_TYPES}

# Map filePath -> list of tour orders referencing it
fp_to_orders = {}
for step in tour:
    order = step["order"]
    for nid in step["nodeIds"]:
        # find matching node
        for n in graph["nodes"]:
            if n["id"] == nid:
                fp_to_orders.setdefault(n["filePath"], []).append(order)
                break

def extract_python_sections(path: Path, text: str, summary: str, first_order: int):
    lines = text.splitlines()
    total = len(lines)
    if total == 0:
        return []
    tree = ast.parse(text)
    defs = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = node.lineno
            end = getattr(node, "end_lineno", node.lineno) or node.lineno
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            doc = ast.get_docstring(node) or ""
            first_doc = doc.strip().splitlines()[0] if doc.strip() else ""
            defs.append((start, end, kind, node.name, first_doc))

    sections = []
    if defs:
        first_start = defs[0][0]
        if first_start > 1:
            sections.append({
                "title": "Imports & Module Configuration",
                "lineRange": [1, first_start - 1],
                "explanation": f"Sets up module-level imports, environment configuration, and shared constants required by `{path.name}`.",
                "tourOrder": first_order,
            })
        # Merge into at most 9 sections so total <= 10
        if len(defs) > 8:
            chunk = max(1, (len(defs) + 7) // 8)
            for i in range(0, len(defs), chunk):
                grp = defs[i : i + chunk]
                s_line = grp[0][0]
                e_line = grp[-1][1]
                names = ", ".join(f"`{g[3]}`" for g in grp[:4])
                extra = f" and {len(grp) - 4} more" if len(grp) > 4 else ""
                title = f"{grp[0][3]} & Helpers" if len(grp) > 1 else f"{grp[0][2].title()} {grp[0][3]}"
                sections.append({
                    "title": title[:60],
                    "lineRange": [s_line, e_line],
                    "explanation": f"Defines {names}{extra} ({grp[0][2]} definitions lines {s_line}-{e_line}). {grp[0][4] or summary}",
                })
        else:
            for start, end, kind, name, fdoc in defs:
                sections.append({
                    "title": f"{kind.title()} {name}"[:60],
                    "lineRange": [start, end],
                    "explanation": f"{fdoc + ' ' if fdoc else ''}Implements `{name}` in `{path.name}` spanning lines {start}-{end}.",
                })
    else:
        sections.append({
            "title": "Module Body",
            "lineRange": [1, total],
            "explanation": summary,
            "tourOrder": first_order,
        })
    return sections[:10]

def extract_generic_sections(path: Path, text: str, summary: str, first_order: int):
    lines = text.splitlines()
    total = len(lines)
    if total == 0:
        return []
    anchors = []
    if path.suffix == ".md":
        for idx, line in enumerate(lines, 1):
            if re.match(r"^#{1,2}\s+\S", line):
                anchors.append((idx, line.lstrip("# ").strip()[:45]))
    elif path.name == "Dockerfile":
        for idx, line in enumerate(lines, 1):
            if re.match(r"^(FROM|RUN|COPY|WORKDIR|ENV|EXPOSE|CMD|ENTRYPOINT)\b", line):
                anchors.append((idx, line.split()[0] + " Stage/Step"))
    elif path.suffix == ".ps1":
        for idx, line in enumerate(lines, 1):
            if re.match(r"^\s*(param\(|function\s+\S+|#\s*==|#\s*\d+\.)", line):
                anchors.append((idx, line.strip().lstrip("#= ")[:45] or "Deployment Step"))
    elif path.suffix == ".js":
        for idx, line in enumerate(lines, 1):
            if re.match(r"^(async\s+)?function\s+\w+|^(const|let)\s+\w+\s*=\s*(async\s+)?\(", line):
                name = re.sub(r"[^A-Za-z0-9_ ]", " ", line).strip()[:40]
                anchors.append((idx, f"Function {name.split()[1] if len(name.split()) > 1 else name}"))

    sections = []
    if len(anchors) >= 2:
        # Collapse nearby anchors into up to 8 sections
        step = max(1, (len(anchors) + 7) // 8)
        picked = anchors[::step][:8]
        if picked[0][0] > 1:
            sections.append({
                "title": "Header & Preamble",
                "lineRange": [1, picked[0][0] - 1],
                "explanation": f"Initial header, parameters, and setup declarations for `{path.name}`.",
                "tourOrder": first_order,
            })
        for i, (s_line, label) in enumerate(picked):
            e_line = picked[i + 1][0] - 1 if i + 1 < len(picked) else total
            if e_line < s_line:
                continue
            sec = {
                "title": (label or f"Section {i+1}")[:60],
                "lineRange": [s_line, e_line],
                "explanation": f"Covers `{label}` across lines {s_line}-{e_line} of `{path.name}`. {summary}",
            }
            if i == 0 and not sections:
                sec["tourOrder"] = first_order
            sections.append(sec)
    else:
        mid = max(1, total // 2)
        sections.append({
            "title": "Configuration & Setup",
            "lineRange": [1, mid],
            "explanation": f"Opening declarations and core structure of `{path.name}`. {summary}",
            "tourOrder": first_order,
        })
        if total > mid:
            sections.append({
                "title": "Execution & Final Directives",
                "lineRange": [mid + 1, total],
                "explanation": f"Completes `{path.name}` execution directives and trailing definitions (lines {mid + 1}-{total}).",
            })
    return sections[:10]

files_lessons = {}
detailed_count = 0
overview_count = 0

for fp in sorted(file_nodes):
    node = file_nodes[fp]
    summary = node.get("summary") or f"Component file at `{fp}`."
    if fp in fp_to_orders:
        orders = fp_to_orders[fp]
        p = Path(fp)
        text = p.read_text(encoding="utf-8", errors="replace")
        if p.suffix == ".py":
            sections = extract_python_sections(p, text, summary, orders[0])
        else:
            sections = extract_generic_sections(p, text, summary, orders[0])
        # Guarantee strictly non-overlapping valid 1-based inclusive lineRanges
        clean_sections = []
        last_end = 0
        max_lines = max(1, len(text.splitlines()))
        for s in sections:
            a, b = s["lineRange"]
            a = max(a, last_end + 1)
            b = min(b, max_lines)
            if a <= b:
                s["lineRange"] = [a, b]
                clean_sections.append(s)
                last_end = b
        files_lessons[fp] = {
            "overview": f"{summary} Covered in guided tour step(s): {', '.join(str(o) for o in orders)}.",
            "sections": clean_sections,
        }
        detailed_count += 1
    else:
        files_lessons[fp] = {
            "overview": summary,
            "sections": [],
        }
        overview_count += 1

payload = {
    "version": 1,
    "generatedAt": datetime.now(timezone.utc).isoformat(),
    "files": files_lessons,
}
(ua_dir / "intermediate" / "code-lessons.normalized.json").write_text(
    json.dumps(payload, indent=2), encoding="utf-8"
)
print(f"Generated code-lessons.normalized.json: {detailed_count} detailed, {overview_count} overview-only, {len(files_lessons)} total")
