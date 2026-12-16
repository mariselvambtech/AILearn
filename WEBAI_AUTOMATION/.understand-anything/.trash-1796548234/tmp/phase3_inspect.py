import json
from collections import Counter, defaultdict
from pathlib import Path

ua_dir = Path(".understand-anything")
graph = json.loads((ua_dir / "intermediate" / "assembled-graph.json").read_text(encoding="utf-8"))
scan = json.loads((ua_dir / "intermediate" / "scan-result.json").read_text(encoding="utf-8"))
imp = json.loads((ua_dir / "tmp" / "ua-import-map-output.json").read_text(encoding="utf-8"))

nodes = graph["nodes"]
edges = graph["edges"]

FILE_LEVEL_TYPES = {"file", "config", "document", "service", "pipeline", "table", "schema", "resource", "endpoint"}
VALID_NODE_TYPES = FILE_LEVEL_TYPES | {"class", "function"}

node_by_id = {n["id"]: n for n in nodes}
type_counts = Counter(n.get("type") for n in nodes)
bad_types = [n for n in nodes if n.get("type") not in VALID_NODE_TYPES]
bad_comp = [n for n in nodes if n.get("complexity") not in {"simple", "moderate", "complex"}]

file_level_nodes = [n for n in nodes if n.get("type") in FILE_LEVEL_TYPES]
file_paths_in_nodes = {n.get("filePath") for n in file_level_nodes}
scan_paths = {f["path"] for f in scan["files"]}

missing_scan = sorted(scan_paths - file_paths_in_nodes)
extra_paths = sorted(file_paths_in_nodes - scan_paths)

# Check multiple file-level nodes for the same filePath
by_fp = defaultdict(list)
for n in file_level_nodes:
    by_fp[n.get("filePath")].append(n["id"])
multi_fp = {k: v for k, v in by_fp.items() if len(v) > 1}

# Check import-map edges
existing_edge_keys = {(e["source"], e["target"], e["type"]) for e in edges}
primary_file_node = {fp: ids[0] for fp, ids in by_fp.items()}

missing_import_edges = []
for edge in imp.get("edges", []):
    src_fp = edge.get("source")
    tgt_fp = edge.get("target")
    src_id = primary_file_node.get(src_fp)
    tgt_id = primary_file_node.get(tgt_fp)
    if src_id and tgt_id and src_id != tgt_id:
        if (src_id, tgt_id, "imports") not in existing_edge_keys:
            missing_import_edges.append({"source": src_id, "target": tgt_id, "src_fp": src_fp, "tgt_fp": tgt_fp})

print(f"Total nodes: {len(nodes)}, Total edges: {len(edges)}")
print(f"Node types: {dict(type_counts)}")
print(f"File-level nodes count: {len(file_level_nodes)}")
print(f"Bad types: {len(bad_types)} | Bad complexity: {len(bad_comp)}")
print(f"Missing scan paths: {missing_scan}")
print(f"Extra filePaths not in scan: {extra_paths}")
print(f"Multiple file-level nodes per path ({len(multi_fp)}): {multi_fp}")
print(f"Missing import-map edges: {len(missing_import_edges)}")
for m in missing_import_edges[:20]:
    print("  MISSING IMP:", m)

# Check fan-in / fan-out on file-level nodes
fan_in = Counter()
fan_out = Counter()
for e in edges:
    if e["type"] in {"imports", "calls", "depends_on", "configures", "deploys", "tested_by", "documents", "contains"}:
        if e["source"] in node_by_id and e["target"] in node_by_id:
            # map child node to its file-level node if available
            s_fp = node_by_id[e["source"]].get("filePath")
            t_fp = node_by_id[e["target"]].get("filePath")
            if s_fp and t_fp and s_fp != t_fp:
                s_fn = primary_file_node.get(s_fp)
                t_fn = primary_file_node.get(t_fp)
                if s_fn and t_fn:
                    fan_out[s_fn] += 1
                    fan_in[t_fn] += 1

print("\nTop 15 File Fan-In:")
for nid, cnt in fan_in.most_common(15):
    print(f"  {cnt:3d}  {nid}")

print("\nTop 15 File Fan-Out:")
for nid, cnt in fan_out.most_common(15):
    print(f"  {cnt:3d}  {nid}")

# Print all file-level nodes grouped by top-level directory
dir_groups = defaultdict(list)
for n in file_level_nodes:
    fp = n.get("filePath", "")
    parts = fp.split("/")
    top = parts[0] if len(parts) > 1 else "_root"
    if top == "webai_local_server" and len(parts) > 2:
        top = f"{parts[0]}/{parts[1]}"
    elif top == "webai_playwright_python" and len(parts) > 2:
        top = f"{parts[0]}/{parts[1]}"
    elif top == "webai_api_server" and len(parts) > 2:
        top = f"{parts[0]}/{parts[1]}"
    dir_groups[top].append((n["id"], n["type"], n.get("name"), n.get("tags", [])))

print("\nDirectory Breakdown:")
for grp in sorted(dir_groups):
    print(f"  [{grp}] ({len(dir_groups[grp])})")
    for item in sorted(dir_groups[grp]):
        print(f"    - {item[0]} ({item[1]}) tags={item[3][:4]}")
