const fs = require("fs");
const path = require("path");

const corePath = path.resolve(
  ".agents/skills/understand-anything/understand-anything-plugin/packages/core/dist/index.js"
);
const { validateGraph, autoFixGraph, sanitizeGraph } = require(corePath);

const graphPath = process.argv[2] || ".understand-anything/intermediate/assembled-graph.json";
const reviewPath = process.argv[3] || ".understand-anything/intermediate/review.json";

const raw = JSON.parse(fs.readFileSync(graphPath, "utf8"));
const issues = [];

// Run schema validation from @understand-anything/core
const res = validateGraph(raw);
if (!res.success) {
  for (const err of res.errors || res.issues || [res.error]) {
    issues.push({ kind: "schema", message: JSON.stringify(err) });
  }
}

// Structural checks
const nodeIds = new Set((raw.nodes || []).map((n) => n.id));
for (const e of raw.edges || []) {
  if (!nodeIds.has(e.source) || !nodeIds.has(e.target)) {
    issues.push({ kind: "dangling_edge", edge: e });
  }
}

const fileLevelTypes = new Set([
  "file", "config", "document", "service", "pipeline",
  "table", "schema", "resource", "endpoint"
]);
const fileNodeIds = new Set(
  (raw.nodes || []).filter((n) => fileLevelTypes.has(n.type)).map((n) => n.id)
);
const layerSeen = new Set();
for (const l of raw.layers || []) {
  for (const nid of l.nodeIds || []) {
    if (!nodeIds.has(nid)) {
      issues.push({ kind: "missing_layer_node", layer: l.id, nodeId: nid });
    }
    if (layerSeen.has(nid)) {
      issues.push({ kind: "duplicate_layer_node", layer: l.id, nodeId: nid });
    }
    layerSeen.add(nid);
  }
  for (const cl of l.containerLabels || []) {
    if (!cl.nodeIds || cl.nodeIds.length < 2) {
      issues.push({ kind: "small_container_label", layer: l.id, label: cl.name });
    }
    for (const nid of cl.nodeIds || []) {
      if (!nodeIds.has(nid)) {
        issues.push({ kind: "missing_container_node", layer: l.id, label: cl.name, nodeId: nid });
      }
    }
  }
}
for (const fid of fileNodeIds) {
  if (!layerSeen.has(fid)) {
    issues.push({ kind: "unlayered_file_node", nodeId: fid });
  }
}

for (const step of raw.tour || []) {
  for (const nid of step.nodeIds || []) {
    if (!nodeIds.has(nid)) {
      issues.push({ kind: "missing_tour_node", order: step.order, nodeId: nid });
    }
  }
}

const review = {
  valid: Boolean(res.success) && issues.length === 0,
  schemaValid: Boolean(res.success),
  schemaWarnings: res.warnings || [],
  issueCount: issues.length,
  issues,
  counts: {
    nodes: (raw.nodes || []).length,
    edges: (raw.edges || []).length,
    layers: (raw.layers || []).length,
    tour: (raw.tour || []).length,
    fileLevelNodes: fileNodeIds.size,
  },
};

fs.writeFileSync(reviewPath, JSON.stringify(review, null, 2));
console.log(JSON.stringify(review, null, 2));
if (!review.valid) process.exit(1);
