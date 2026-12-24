CRITICAL: Before writing any code, modifying files, or answering questions, you MUST read and strictly follow the instructions in `memory-bank/AI_RULES.md`.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

When the user types `/graphify`, use the installed graphify skill or instructions before doing anything else.

Rules:
- For codebase questions, first run `graphify query "<question>"` when graphify-out/graph.json exists. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- Dirty graphify-out/ files are expected after hooks or incremental updates; dirty graph files are not a reason to skip graphify. Only skip graphify if the task is about stale or incorrect graph output, or the user explicitly says not to use it.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` and `python scripts/graphify_to_mermaid.py` to keep the AST knowledge graph and Mermaid visual diagrams current.

## understand-anything

This project maintains an Understand-Anything knowledge graph and code-lessons index under `.understand-anything/`.

Rules:
- When the user types `/understand` or `/understand-dashboard`, use the skill in `.agents/skills/understand-anything`.
- After modifying any source code, update `.understand-anything/knowledge-graph.json`, `.understand-anything/code-lessons.json`, and `.understand-anything/fingerprints.json` incrementally for the changed files using `.agents/skills/understand-anything` before concluding the task.

