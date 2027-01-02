"""
TDVC unit test suite for ``webai_playwright.heap_analyzer``:
- Decision 45 privacy gate (``_is_private_target`` with MagicMock-safety & non-mapping guard,
  fail-closed ``summarize_heap_snapshot`` & ``diff_heap_snapshots``)
- Parameter validation (``top_n`` in [1, 500] rejecting bool, ``max_bytes >= 1`` rejecting bool)
- V8 ``.heapsnapshot`` parsing & summarization (dict + file path, dynamic ``node_fields`` index
  resolution, ``(type_label, name_str)`` aggregation, deterministic ``top_types`` ordering)
- Snapshot diffing (full aggregation beyond ``top_n``, ``delta_bytes``, ``delta_nodes``,
  ``top_growth``, ``top_shrunk``, ``likely_leaks`` SPA leak detection)
- Path containment (``allowed_roots``, ``WEBAI_EXPORT_ROOT``, ``export_media.DEFAULT_EXPORT_DIR``,
  traversal / directory / null-byte rejection), ``max_bytes`` enforcement, missing & malformed
  / truncated snapshot rejection
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_ROOT = REPO_ROOT / "webai_playwright_python"
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))

from webai_playwright import export_media  # noqa: E402
from webai_playwright import heap_analyzer  # noqa: E402


DEFAULT_NODE_TYPES: List[Any] = [
    [
        "hidden",
        "array",
        "string",
        "object",
        "code",
        "closure",
        "regexp",
        "number",
        "native",
        "synthetic",
    ],
    "string",
    "number",
    "number",
    "number",
    "number",
    "number",
]

DEFAULT_NODE_FIELDS: List[str] = [
    "type",
    "name",
    "id",
    "self_size",
    "edge_count",
    "trace_node_id",
    "detachedness",
]

DEFAULT_EDGE_FIELDS: List[str] = ["type", "name_or_index", "to_node"]
DEFAULT_EDGE_TYPES: List[Any] = [
    ["context", "element", "property", "internal", "hidden", "shortcut", "weak"],
    "string_or_number",
    "node",
]


def _make_snapshot(
    items: Sequence[Tuple[str, str, int]],
    *,
    edge_count: int = 0,
    node_fields: Optional[Sequence[str]] = None,
    reordered_layout: bool = False,
) -> Dict[str, Any]:
    """Build a valid V8 .heapsnapshot dictionary from ``(type_label, name_str, self_size)`` tuples."""
    type_enum: List[str] = list(DEFAULT_NODE_TYPES[0])
    strings: List[str] = [""]
    string_index: Dict[str, int] = {"": 0}

    def _intern(val: str) -> int:
        if val not in string_index:
            string_index[val] = len(strings)
            strings.append(val)
        return string_index[val]

    if reordered_layout:
        fields = ["self_size", "edge_count", "name", "id", "type"]
        types_meta: List[Any] = ["number", "number", "string", "number", type_enum]
    else:
        fields = list(node_fields) if node_fields is not None else list(DEFAULT_NODE_FIELDS)
        types_meta = list(DEFAULT_NODE_TYPES)

    flat_nodes: List[int] = []
    for idx, (type_label, name_str, self_size) in enumerate(items, start=1):
        if type_label not in type_enum:
            type_enum.append(type_label)
        t_idx = type_enum.index(type_label)
        n_idx = _intern(name_str)
        if reordered_layout:
            flat_nodes.extend([self_size, 0, n_idx, idx, t_idx])
        else:
            row = [0] * len(fields)
            row[fields.index("type")] = t_idx
            row[fields.index("name")] = n_idx
            if "id" in fields:
                row[fields.index("id")] = idx
            row[fields.index("self_size")] = self_size
            flat_nodes.extend(row)

    flat_edges: List[int] = []
    for e_idx in range(edge_count):
        flat_edges.extend([2, 0, (e_idx * len(fields)) if items else 0])

    return {
        "snapshot": {
            "meta": {
                "node_fields": fields,
                "node_types": types_meta,
                "edge_fields": list(DEFAULT_EDGE_FIELDS),
                "edge_types": list(DEFAULT_EDGE_TYPES),
            },
            "node_count": len(items),
            "edge_count": edge_count,
        },
        "nodes": flat_nodes,
        "edges": flat_edges,
        "strings": strings,
    }


class _FakeTelemetry:
    def __init__(self, private_task: bool = False) -> None:
        self.private_task = private_task


class _FakeContext:
    def __init__(self) -> None:
        self._webai_private_task = False
        self._webai_telemetry: Optional[_FakeTelemetry] = None


class _FakeTarget:
    def __init__(self, context: Optional[_FakeContext] = None) -> None:
        self.context = context


class _CustomMappingWithAttrs(Mapping[str, Any]):
    """Mapping subclass carrying page-like attributes to test the non-mapping guard."""

    def __init__(self, data: Dict[str, Any]) -> None:
        self._data = data
        self._webai_private_task = True
        self._webai_telemetry = _FakeTelemetry(private_task=True)
        ctx = _FakeContext()
        ctx._webai_private_task = True
        self.context = ctx

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)


# ---------------------------------------------------------------------------
# Decision 45 Privacy Gate Tests
# ---------------------------------------------------------------------------


def test_is_private_target_variants_and_magicmock_safety() -> None:
    assert heap_analyzer._is_private_target() is False
    assert heap_analyzer._is_private_target(None) is False
    assert heap_analyzer._is_private_target(None, private_task=True) is True
    assert heap_analyzer._is_private_target(MagicMock()) is False

    # Mapping objects (including Mapping subclasses with attributes) must not trigger attr checks
    snap_dict = _make_snapshot([("object", "Item", 32)])
    assert heap_analyzer._is_private_target(snap_dict) is False
    assert heap_analyzer._is_private_target(snap_dict, private_task=True) is True
    custom_map = _CustomMappingWithAttrs(snap_dict)
    assert heap_analyzer._is_private_target(custom_map) is False
    assert heap_analyzer._is_private_target(custom_map, private_task=True) is True

    # Non-mapping objects: direct and context flags
    t_plain = _FakeTarget(context=_FakeContext())
    assert heap_analyzer._is_private_target(t_plain) is False

    t_attr = _FakeTarget()
    t_attr._webai_private_task = True  # type: ignore[attr-defined]
    assert heap_analyzer._is_private_target(t_attr) is True

    t_tel = _FakeTarget()
    t_tel._webai_telemetry = _FakeTelemetry(private_task=True)  # type: ignore[attr-defined]
    assert heap_analyzer._is_private_target(t_tel) is True

    ctx_attr = _FakeContext()
    ctx_attr._webai_private_task = True
    assert heap_analyzer._is_private_target(_FakeTarget(context=ctx_attr)) is True

    ctx_tel = _FakeContext()
    ctx_tel._webai_telemetry = _FakeTelemetry(private_task=True)
    assert heap_analyzer._is_private_target(_FakeTarget(context=ctx_tel)) is True

    # Explicit MagicMock configured with _webai_private_task = True triggers; context MagicMock default does not
    mm_priv = MagicMock()
    mm_priv._webai_private_task = True
    assert heap_analyzer._is_private_target(mm_priv) is True


def test_privacy_gate_fails_closed_for_summarize_and_diff(tmp_path: Path) -> None:
    expected = {
        "ok": False,
        "privacy_blocked": True,
        "error": "Heap analysis is disabled during private/auth-marked tasks (Decision 45).",
    }
    snap = _make_snapshot([("object", "SecretToken", 128)])

    # Even with otherwise invalid path/outside-root or missing file, privacy gate fires first
    res_sum_dict = heap_analyzer.summarize_heap_snapshot(snap, private_task=True)
    res_sum_path = heap_analyzer.summarize_heap_snapshot(
        tmp_path / "does_not_exist.heapsnapshot",
        private_task=True,
    )
    res_diff = heap_analyzer.diff_heap_snapshots(
        snap,
        snap,
        private_task=True,
    )

    assert res_sum_dict == expected
    assert res_sum_path == expected
    assert res_diff == expected

    # Non-mapping private target passed directly also fails closed
    priv_target = _FakeTarget()
    priv_target._webai_private_task = True  # type: ignore[attr-defined]
    assert heap_analyzer.summarize_heap_snapshot(priv_target) == expected  # type: ignore[arg-type]
    assert heap_analyzer.diff_heap_snapshots(priv_target, snap) == expected  # type: ignore[arg-type]
    assert heap_analyzer.diff_heap_snapshots(snap, priv_target) == expected  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Parameter Validation Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_top_n", [0, -1, 501, True, False, 1.5, "10", None])
def test_invalid_top_n_rejected(bad_top_n: Any) -> None:
    snap = _make_snapshot([("object", "Foo", 16)])
    res_sum = heap_analyzer.summarize_heap_snapshot(snap, top_n=bad_top_n)
    res_diff = heap_analyzer.diff_heap_snapshots(snap, snap, top_n=bad_top_n)
    assert res_sum["ok"] is False
    assert "top_n" in res_sum["error"]
    assert res_diff["ok"] is False
    assert "top_n" in res_diff["error"]


@pytest.mark.parametrize("bad_max_bytes", [0, -5, True, False, 2.5, "1024", None])
def test_invalid_max_bytes_rejected(bad_max_bytes: Any) -> None:
    snap = _make_snapshot([("object", "Foo", 16)])
    res_sum = heap_analyzer.summarize_heap_snapshot(snap, max_bytes=bad_max_bytes)
    res_diff = heap_analyzer.diff_heap_snapshots(snap, snap, max_bytes=bad_max_bytes)
    assert res_sum["ok"] is False
    assert "max_bytes" in res_sum["error"]
    assert res_diff["ok"] is False
    assert "max_bytes" in res_diff["error"]


# ---------------------------------------------------------------------------
# Summarization Tests (Dict + File Path + Dynamic Fields)
# ---------------------------------------------------------------------------


def test_summarize_heap_snapshot_dict_aggregation_and_sorting() -> None:
    snap = _make_snapshot(
        [
            ("object", "LeakyItem", 200),
            ("object", "LeakyItem", 300),  # total 500, count 2
            ("closure", "LeakyItem", 500),  # same name, different type -> distinct bucket (500, count 1)
            ("string", "CacheKey", 100),
            ("string", "CacheKey", 100),
            ("string", "CacheKey", 100),  # total 300, count 3
            ("array", "Buffer", 800),     # total 800, count 1
            ("native", "DOMRect", 50),    # total 50, count 1
        ],
        edge_count=4,
    )

    res = heap_analyzer.summarize_heap_snapshot(snap, top_n=3)
    assert res["ok"] is True
    assert res["node_count"] == 8
    assert res["edge_count"] == 4
    assert res["total_self_size"] == 2150
    assert res["top_types"] == [
        {"type": "array", "name": "Buffer", "count": 1, "self_size": 800},
        # Tie on self_size == 500 broken by count descending (2 > 1)
        {"type": "object", "name": "LeakyItem", "count": 2, "self_size": 500},
        {"type": "closure", "name": "LeakyItem", "count": 1, "self_size": 500},
    ]

    # Boundary top_n=1 and top_n=500
    res_one = heap_analyzer.summarize_heap_snapshot(snap, top_n=1)
    assert len(res_one["top_types"]) == 1
    res_500 = heap_analyzer.summarize_heap_snapshot(snap, top_n=500)
    assert len(res_500["top_types"]) == 5


def test_summarize_heap_snapshot_dynamic_node_fields_and_empty_snapshot() -> None:
    reordered = _make_snapshot(
        [
            ("object", "Widget", 64),
            ("object", "Widget", 36),
            ("string", "label", 24),
        ],
        edge_count=2,
        reordered_layout=True,
    )
    res = heap_analyzer.summarize_heap_snapshot(reordered, top_n=5)
    assert res == {
        "ok": True,
        "node_count": 3,
        "edge_count": 2,
        "total_self_size": 124,
        "top_types": [
            {"type": "object", "name": "Widget", "count": 2, "self_size": 100},
            {"type": "string", "name": "label", "count": 1, "self_size": 24},
        ],
    }

    empty_snap = _make_snapshot([], edge_count=0)
    res_empty = heap_analyzer.summarize_heap_snapshot(empty_snap)
    assert res_empty == {
        "ok": True,
        "node_count": 0,
        "edge_count": 0,
        "total_self_size": 0,
        "top_types": [],
    }


def test_summarize_heap_snapshot_from_file_path(tmp_path: Path) -> None:
    export_root = (tmp_path / "exports").resolve()
    nested = export_root / "runs"
    nested.mkdir(parents=True)
    snap_file = nested / "capture_é.heapsnapshot"

    snap = _make_snapshot(
        [
            ("object", "SPAView", 400),
            ("object", "SPAView", 600),
            ("string", "café", 48),
        ],
        edge_count=1,
    )
    snap_file.write_text(json.dumps(snap), encoding="utf-8")

    # Relative path resolved under allowed_roots[0]
    res_rel = heap_analyzer.summarize_heap_snapshot(
        "runs/capture_é.heapsnapshot",
        allowed_roots=[export_root],
    )
    # Absolute Path inside allowed_roots
    res_abs = heap_analyzer.summarize_heap_snapshot(
        snap_file,
        allowed_roots=[export_root],
    )

    expected = {
        "ok": True,
        "node_count": 3,
        "edge_count": 1,
        "total_self_size": 1048,
        "top_types": [
            {"type": "object", "name": "SPAView", "count": 2, "self_size": 1000},
            {"type": "string", "name": "café", "count": 1, "self_size": 48},
        ],
    }
    assert res_rel == expected
    assert res_abs == expected


# ---------------------------------------------------------------------------
# Diffing & SPA Leak Detection Tests
# ---------------------------------------------------------------------------


def test_diff_heap_snapshots_detects_leaks_and_full_aggregation(tmp_path: Path) -> None:
    # Ranked outside top_n=2 in `before` (TinyNew starts at 0, CacheEntry shrinks, Stable stays big)
    before = _make_snapshot(
        [
            ("array", "StaticTable", 5000),
            ("object", "CacheEntry", 400),
            ("object", "CacheEntry", 400),
            ("object", "CacheEntry", 400),  # 1200, count 3 -> shrinks to 1
            ("object", "DetachedModal", 100),  # rank #3 in before (below top_n=2)
            ("array", "ResizableBuffer", 200),  # grows in bytes only, count stays 1
            ("synthetic", "ZeroPing", 0),  # grows in count only, delta_self_size == 0
        ],
        edge_count=3,
    )
    after = _make_snapshot(
        [
            ("array", "StaticTable", 5000),
            ("object", "CacheEntry", 400),  # shrunk by -800, count -2
            ("object", "DetachedModal", 100),
            ("object", "DetachedModal", 250),
            ("object", "DetachedModal", 250),  # grew +500, count +2 -> likely leak!
            ("object", "LeakedListener", 300),
            ("object", "LeakedListener", 300),  # new constructor: +600, count +2 -> likely leak!
            ("array", "ResizableBuffer", 900),  # grew +700 bytes, delta_count == 0 -> NOT likely leak
            ("synthetic", "ZeroPing", 0),
            ("synthetic", "ZeroPing", 0),  # grew +2 count, delta_self_size == 0 -> NOT likely leak
        ],
        edge_count=5,
    )

    before_path = tmp_path / "before.heapsnapshot"
    after_path = tmp_path / "after.heapsnapshot"
    before_path.write_text(json.dumps(before), encoding="utf-8")
    after_path.write_text(json.dumps(after), encoding="utf-8")

    # top_n=2 exercises full aggregation even when DetachedModal was rank #3 in before
    res = heap_analyzer.diff_heap_snapshots(
        before_path,
        after_path,
        top_n=2,
        allowed_roots=[tmp_path],
    )
    assert res["ok"] is True
    assert res["before_summary"]["node_count"] == 7
    assert res["before_summary"]["total_self_size"] == 6500
    assert len(res["before_summary"]["top_types"]) == 2

    assert res["after_summary"]["node_count"] == 10
    assert res["after_summary"]["total_self_size"] == 7500
    assert len(res["after_summary"]["top_types"]) == 2

    assert res["delta_bytes"] == 1000
    assert res["delta_nodes"] == 3

    # Top 2 growth by delta_self_size desc: ResizableBuffer (+700), LeakedListener (+600)
    assert res["top_growth"] == [
        {
            "type": "array",
            "name": "ResizableBuffer",
            "before_count": 1,
            "after_count": 1,
            "delta_count": 0,
            "before_self_size": 200,
            "after_self_size": 900,
            "delta_self_size": 700,
        },
        {
            "type": "object",
            "name": "LeakedListener",
            "before_count": 0,
            "after_count": 2,
            "delta_count": 2,
            "before_self_size": 0,
            "after_self_size": 600,
            "delta_self_size": 600,
        },
    ]

    # Top shrunk: CacheEntry (-800, -2)
    assert res["top_shrunk"] == [
        {
            "type": "object",
            "name": "CacheEntry",
            "before_count": 3,
            "after_count": 1,
            "delta_count": -2,
            "before_self_size": 1200,
            "after_self_size": 400,
            "delta_self_size": -800,
        }
    ]

    # Likely leaks: positive delta_self_size AND positive delta_count
    assert res["likely_leaks"] == [
        {
            "type": "object",
            "name": "LeakedListener",
            "before_count": 0,
            "after_count": 2,
            "delta_count": 2,
            "before_self_size": 0,
            "after_self_size": 600,
            "delta_self_size": 600,
        },
        {
            "type": "object",
            "name": "DetachedModal",
            "before_count": 1,
            "after_count": 3,
            "delta_count": 2,
            "before_self_size": 100,
            "after_self_size": 600,
            "delta_self_size": 500,
        },
    ]

    # With larger top_n, ZeroPing (delta_count > 0, delta_self_size == 0) appears in top_growth but NOT likely_leaks
    res_all = heap_analyzer.diff_heap_snapshots(before, after, top_n=10)
    growth_names = [(e["type"], e["name"]) for e in res_all["top_growth"]]
    leak_names = [(e["type"], e["name"]) for e in res_all["likely_leaks"]]
    assert ("synthetic", "ZeroPing") in growth_names
    assert ("synthetic", "ZeroPing") not in leak_names
    assert ("array", "ResizableBuffer") in growth_names
    assert ("array", "ResizableBuffer") not in leak_names


def test_diff_heap_snapshots_identical_snapshots_zero_deltas() -> None:
    snap = _make_snapshot([("object", "Steady", 128)], edge_count=1)
    res = heap_analyzer.diff_heap_snapshots(snap, snap)
    assert res["ok"] is True
    assert res["delta_bytes"] == 0
    assert res["delta_nodes"] == 0
    assert res["top_growth"] == []
    assert res["top_shrunk"] == []
    assert res["likely_leaks"] == []


# ---------------------------------------------------------------------------
# Path Containment, max_bytes, Missing & Malformed Snapshot Rejection
# ---------------------------------------------------------------------------


def test_path_containment_and_root_resolution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    export_root = (tmp_path / "exports").resolve()
    export_root.mkdir()
    outside_dir = (tmp_path / "outside").resolve()
    outside_dir.mkdir()
    sub_dir = export_root / "subdir"
    sub_dir.mkdir()

    snap = _make_snapshot([("object", "Node", 64)])
    outside_file = outside_dir / "secret.heapsnapshot"
    outside_file.write_text(json.dumps(snap), encoding="utf-8")

    for bad_path in (
        "",
        "   ",
        "bad\x00name.heapsnapshot",
        ".",
        "..",
        "subdir/",
        "subdir\\",
        sub_dir,
        export_root,
        "../outside/secret.heapsnapshot",
        str(outside_file),
    ):
        res_sum = heap_analyzer.summarize_heap_snapshot(bad_path, allowed_roots=[export_root])
        assert res_sum["ok"] is False
        assert "error" in res_sum

    # Diff must reject outside path on either side
    inside_file = export_root / "inside.heapsnapshot"
    inside_file.write_text(json.dumps(snap), encoding="utf-8")
    assert heap_analyzer.diff_heap_snapshots(
        inside_file, outside_file, allowed_roots=[export_root]
    )["ok"] is False
    assert heap_analyzer.diff_heap_snapshots(
        outside_file, inside_file, allowed_roots=[export_root]
    )["ok"] is False

    # Invalid allowed_roots fails cleanly
    assert heap_analyzer.summarize_heap_snapshot(
        "inside.heapsnapshot", allowed_roots=[]
    )["ok"] is False
    assert heap_analyzer.summarize_heap_snapshot(
        "inside.heapsnapshot", allowed_roots=str(export_root)  # type: ignore[arg-type]
    )["ok"] is False

    # WEBAI_EXPORT_ROOT resolution
    env_root = (tmp_path / "env_root").resolve()
    env_root.mkdir()
    env_file = env_root / "env.heapsnapshot"
    env_file.write_text(json.dumps(snap), encoding="utf-8")
    monkeypatch.setenv("WEBAI_EXPORT_ROOT", str(env_root))
    assert heap_analyzer.summarize_heap_snapshot("env.heapsnapshot")["ok"] is True
    assert heap_analyzer.summarize_heap_snapshot(inside_file)["ok"] is False

    # export_media.DEFAULT_EXPORT_DIR fallback
    monkeypatch.delenv("WEBAI_EXPORT_ROOT", raising=False)
    default_root = (tmp_path / "default_exports").resolve()
    default_root.mkdir()
    default_file = default_root / "default.heapsnapshot"
    default_file.write_text(json.dumps(snap), encoding="utf-8")
    monkeypatch.setattr(export_media, "DEFAULT_EXPORT_DIR", default_root)
    assert heap_analyzer.summarize_heap_snapshot("default.heapsnapshot")["ok"] is True
    assert heap_analyzer.summarize_heap_snapshot(inside_file)["ok"] is False


def test_max_bytes_and_missing_file_rejection(tmp_path: Path) -> None:
    snap = _make_snapshot([("object", "Item", 32)])
    payload = json.dumps(snap).encode("utf-8")
    snap_file = tmp_path / "snap.heapsnapshot"
    snap_file.write_bytes(payload)

    # Exact max_bytes boundary succeeds
    res_exact = heap_analyzer.summarize_heap_snapshot(
        snap_file, allowed_roots=[tmp_path], max_bytes=len(payload)
    )
    assert res_exact["ok"] is True

    # Exceeding max_bytes fails cleanly
    res_over = heap_analyzer.summarize_heap_snapshot(
        snap_file, allowed_roots=[tmp_path], max_bytes=len(payload) - 1
    )
    assert res_over["ok"] is False
    assert "max_bytes" in res_over["error"]

    res_diff_over = heap_analyzer.diff_heap_snapshots(
        snap, snap_file, allowed_roots=[tmp_path], max_bytes=len(payload) - 1
    )
    assert res_diff_over["ok"] is False
    assert "max_bytes" in res_diff_over["error"]

    # Missing file fails cleanly
    res_missing = heap_analyzer.summarize_heap_snapshot(
        tmp_path / "missing.heapsnapshot", allowed_roots=[tmp_path]
    )
    assert res_missing["ok"] is False
    assert "error" in res_missing


def test_malformed_and_truncated_snapshots_rejected(tmp_path: Path) -> None:
    # Malformed / truncated JSON file
    bad_json = tmp_path / "broken.heapsnapshot"
    bad_json.write_text('{"snapshot": {"meta": ', encoding="utf-8")
    res_bad_json = heap_analyzer.summarize_heap_snapshot(bad_json, allowed_roots=[tmp_path])
    assert res_bad_json["ok"] is False

    # Non-UTF8 binary file
    bad_bin = tmp_path / "binary.heapsnapshot"
    bad_bin.write_bytes(b"\xff\xfe\x00\x80")
    res_bad_bin = heap_analyzer.summarize_heap_snapshot(bad_bin, allowed_roots=[tmp_path])
    assert res_bad_bin["ok"] is False

    # JSON array instead of object
    arr_json = tmp_path / "array.heapsnapshot"
    arr_json.write_text("[1, 2, 3]", encoding="utf-8")
    assert heap_analyzer.summarize_heap_snapshot(arr_json, allowed_roots=[tmp_path])["ok"] is False

    # Non-path / non-mapping types
    for bad_input in (None, 123, [1, 2, 3]):
        assert heap_analyzer.summarize_heap_snapshot(bad_input)["ok"] is False  # type: ignore[arg-type]

    # Missing required sections or fields
    bad_dicts: List[Dict[str, Any]] = [
        {},
        {"snapshot": {}, "nodes": [], "strings": []},
        {"snapshot": {"meta": "bad"}, "nodes": [], "strings": []},
        {
            "snapshot": {"meta": {"node_fields": ["type", "name"], "node_types": [["object"], "string"]}},
            "nodes": [],
            "strings": [],
        },
        {
            "snapshot": {"meta": {"node_fields": ["type", "name", "self_size"], "node_types": "bad"}},
            "nodes": [],
            "strings": [],
        },
        {
            # Truncated nodes array (length not divisible by stride 3)
            "snapshot": {"meta": {"node_fields": ["type", "name", "self_size"], "node_types": [["object"], "string", "number"]}},
            "nodes": [0, 0],
            "edges": [],
            "strings": ["Obj"],
        },
        {
            # Declared node_count mismatch (truncated nodes)
            "snapshot": {
                "meta": {"node_fields": ["type", "name", "self_size"], "node_types": [["object"], "string", "number"]},
                "node_count": 2,
            },
            "nodes": [0, 0, 16],
            "edges": [],
            "strings": ["Obj"],
        },
        {
            # Out-of-range string index (truncated strings table)
            "snapshot": {
                "meta": {"node_fields": ["type", "name", "self_size"], "node_types": [["object"], "string", "number"]},
            },
            "nodes": [0, 5, 16],
            "edges": [],
            "strings": ["OnlyZero"],
        },
        {
            # Negative self_size
            "snapshot": {
                "meta": {"node_fields": ["type", "name", "self_size"], "node_types": [["object"], "string", "number"]},
            },
            "nodes": [0, 0, -10],
            "edges": [],
            "strings": ["Obj"],
        },
        {
            # Boolean in nodes array
            "snapshot": {
                "meta": {"node_fields": ["type", "name", "self_size"], "node_types": [["object"], "string", "number"]},
            },
            "nodes": [0, 0, True],
            "edges": [],
            "strings": ["Obj"],
        },
        {
            # Truncated edges array
            "snapshot": {
                "meta": {
                    "node_fields": ["type", "name", "self_size"],
                    "node_types": [["object"], "string", "number"],
                    "edge_fields": ["type", "name_or_index", "to_node"],
                },
            },
            "nodes": [0, 0, 16],
            "edges": [0, 1],
            "strings": ["Obj"],
        },
    ]

    for bad_snap in bad_dicts:
        res = heap_analyzer.summarize_heap_snapshot(bad_snap)
        assert res["ok"] is False
        assert "error" in res
