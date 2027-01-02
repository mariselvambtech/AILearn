"""
Offline V8 ``.heapsnapshot`` parser, summarizer, and diff analyzer (Rule 9).

Provides pure-stdlib ``summarize_heap_snapshot`` and ``diff_heap_snapshots``
primitives without mutating core execution loops or adding dependencies.
Enforces:
1. Decision 45 privacy blocking (fail closed whenever ``private_task``,
   ``_webai_private_task``, or ``_webai_telemetry.private_task`` is active on
   a non-mapping target or its ``context``).
2. Path containment via ``export_media._validate_export_path`` (against
   ``allowed_roots``, ``WEBAI_EXPORT_ROOT``, or ``export_media.DEFAULT_EXPORT_DIR``)
   and bounded file reads (``max_bytes``, default 32 MiB).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from . import export_media

DEFAULT_MAX_SNAPSHOT_BYTES: int = 32 * 1024 * 1024
MAX_TOP_N: int = 500
_DEFAULT_EDGE_STRIDE: int = 3
_PRIVACY_BLOCKED_MSG: str = (
    "Heap analysis is disabled during private/auth-marked tasks (Decision 45)."
)


def _error(message: str) -> Dict[str, Any]:
    """Return a structured failure payload."""
    return {"ok": False, "error": message}


def _privacy_blocked() -> Dict[str, Any]:
    """Return the Decision 45 fail-closed payload."""
    return {
        "ok": False,
        "privacy_blocked": True,
        "error": _PRIVACY_BLOCKED_MSG,
    }


def _has_private_flag(obj: Any) -> bool:
    """Return True when a non-mapping object or its telemetry marks ``private_task``."""
    if obj is None or isinstance(obj, Mapping):
        return False
    if getattr(obj, "_webai_private_task", False) is True:
        return True
    telemetry = getattr(obj, "_webai_telemetry", None)
    if (
        telemetry is not None
        and not isinstance(telemetry, Mapping)
        and getattr(telemetry, "private_task", False) is True
    ):
        return True
    return False


def _is_private_target(target: Any = None, private_task: bool = False) -> bool:
    """Check whether ``private_task`` or a non-mapping target requires Decision 45 blocking.

    Inspects ``_webai_private_task``, ``_webai_telemetry.private_task``, and
    ``target.context`` equivalents only when ``target`` is a non-mapping object,
    using strict ``is True`` identity checks so unconfigured ``MagicMock`` instances
    do not falsely trigger blocking.
    """
    if private_task:
        return True
    if target is None or isinstance(target, Mapping):
        return False
    if _has_private_flag(target):
        return True
    ctx = getattr(target, "context", None)
    if ctx is not None and ctx is not target and _has_private_flag(ctx):
        return True
    return False


def _validate_top_n(top_n: Any) -> Optional[str]:
    """Validate ``top_n`` as an int in ``[1, 500]``, rejecting booleans."""
    if isinstance(top_n, bool) or not isinstance(top_n, int) or top_n < 1 or top_n > MAX_TOP_N:
        return f"top_n must be an integer between 1 and {MAX_TOP_N} (bool is not allowed)."
    return None


def _validate_max_bytes(max_bytes: Any) -> Optional[str]:
    """Validate ``max_bytes`` as an int >= 1, rejecting booleans."""
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1:
        return "max_bytes must be a positive integer (>= 1; bool is not allowed)."
    return None


def _is_sequence_list(value: Any) -> bool:
    """Return True if ``value`` is a non-string, non-bytes Sequence."""
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray))


def _is_strict_int(value: Any) -> bool:
    """Return True if ``value`` is an integer and not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_allowed_roots(
    allowed_roots: Optional[Sequence[Union[str, Path]]],
) -> Optional[str]:
    """Validate optional ``allowed_roots`` before delegating to ``export_media``."""
    if allowed_roots is None:
        return None
    if not _is_sequence_list(allowed_roots) or len(allowed_roots) == 0:
        return "allowed_roots must be a non-empty sequence of paths."
    for entry in allowed_roots:
        if not isinstance(entry, (str, Path)):
            return f"allowed_roots entries must be str or Path, got {type(entry).__name__}."
        entry_str = str(entry)
        if "\x00" in entry_str or not entry_str.strip():
            return f"Invalid entry in allowed_roots: {entry!r}"
    return None


def _load_snapshot_mapping(
    snapshot_path_or_dict: Union[str, Path, Mapping[str, Any]],
    *,
    allowed_roots: Optional[Sequence[Union[str, Path]]],
    max_bytes: int,
) -> Tuple[Optional[Mapping[str, Any]], Optional[str]]:
    """Resolve and validate a heap snapshot input from a mapping or contained file path."""
    if isinstance(snapshot_path_or_dict, Mapping):
        return snapshot_path_or_dict, None

    if not isinstance(snapshot_path_or_dict, (str, Path)):
        return (
            None,
            "snapshot must be a str, Path, or Mapping[str, Any], "
            f"got {type(snapshot_path_or_dict).__name__}.",
        )

    roots_err = _validate_allowed_roots(allowed_roots)
    if roots_err is not None:
        return None, roots_err

    raw_str = str(snapshot_path_or_dict)
    if "\x00" in raw_str or not raw_str.strip():
        return None, f"Invalid snapshot path: {snapshot_path_or_dict!r}"
    if raw_str.strip().endswith(("/", "\\")):
        return None, f"Snapshot path must reference a file, not a directory: {snapshot_path_or_dict!r}"

    try:
        validated_path = export_media._validate_export_path(
            snapshot_path_or_dict,
            allowed_roots=allowed_roots,
        )
    except (ValueError, PermissionError, TypeError, OSError) as exc:
        return None, str(exc)

    if not validated_path.exists():
        return None, f"Heap snapshot file not found: '{validated_path}'."
    if not validated_path.is_file():
        return None, f"Heap snapshot path must be a regular file: '{validated_path}'."

    try:
        file_size = validated_path.stat().st_size
        if file_size > max_bytes:
            return (
                None,
                f"Heap snapshot file exceeds max_bytes limit ({max_bytes} bytes; size is {file_size} bytes).",
            )
        with validated_path.open("rb") as fh:
            raw_bytes = fh.read(max_bytes + 1)
    except OSError as exc:
        return None, f"Failed to read heap snapshot '{validated_path}': {exc}"

    if len(raw_bytes) > max_bytes:
        return None, f"Heap snapshot file exceeds max_bytes limit ({max_bytes} bytes)."

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        return None, f"Heap snapshot file is not valid UTF-8: {exc}"

    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, ValueError, RecursionError, MemoryError) as exc:
        return None, f"Malformed heap snapshot JSON: {exc}"

    if not isinstance(parsed, Mapping):
        return None, "Malformed heap snapshot: JSON root must be an object."

    return parsed, None


def _resolve_edge_count(
    data: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    meta: Mapping[str, Any],
) -> Tuple[Optional[int], Optional[str]]:
    """Validate optional ``edges`` and ``snapshot.edge_count`` and return ``edge_count``."""
    declared_edges = snapshot.get("edge_count")
    has_declared = "edge_count" in snapshot
    if has_declared and (not _is_strict_int(declared_edges) or declared_edges < 0):
        return None, "Malformed heap snapshot: snapshot.edge_count must be a non-negative integer."

    if "edges" not in data:
        if has_declared and declared_edges != 0:
            return None, "Truncated heap snapshot: missing 'edges' array for non-zero edge_count."
        return 0, None

    edges = data["edges"]
    if not _is_sequence_list(edges):
        return None, "Malformed heap snapshot: 'edges' must be a list."

    if "edge_fields" in meta:
        edge_fields = meta["edge_fields"]
        if (
            not _is_sequence_list(edge_fields)
            or len(edge_fields) == 0
            or not all(isinstance(f, str) for f in edge_fields)
        ):
            return None, "Malformed heap snapshot: snapshot.meta.edge_fields must be a non-empty list of strings."
        edge_stride = len(edge_fields)
    else:
        edge_stride = _DEFAULT_EDGE_STRIDE

    if len(edges) % edge_stride != 0:
        return None, "Truncated or malformed heap snapshot: 'edges' length is not a multiple of edge_fields."

    computed_edges = len(edges) // edge_stride
    if has_declared and declared_edges != computed_edges:
        return (
            None,
            "Truncated or malformed heap snapshot: snapshot.edge_count does not match 'edges' length.",
        )

    return computed_edges, None


def _summarize_full(
    snapshot_path_or_dict: Union[str, Path, Mapping[str, Any]],
    *,
    top_n: int,
    allowed_roots: Optional[Sequence[Union[str, Path]]],
    max_bytes: int,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[Tuple[str, str], Tuple[int, int]]], Optional[Dict[str, Any]]]:
    """Parse and fully aggregate a V8 heap snapshot.

    Returns ``(summary_dict, full_buckets, error_dict)``.
    """
    data, load_err = _load_snapshot_mapping(
        snapshot_path_or_dict,
        allowed_roots=allowed_roots,
        max_bytes=max_bytes,
    )
    if load_err is not None or data is None:
        return None, None, _error(load_err or "Failed to load heap snapshot.")

    snapshot = data.get("snapshot")
    if not isinstance(snapshot, Mapping):
        return None, None, _error("Malformed heap snapshot: missing or invalid 'snapshot' object.")

    meta = snapshot.get("meta")
    if not isinstance(meta, Mapping):
        return None, None, _error("Malformed heap snapshot: missing or invalid 'snapshot.meta' object.")

    node_fields = meta.get("node_fields")
    if (
        not _is_sequence_list(node_fields)
        or len(node_fields) == 0
        or not all(isinstance(f, str) for f in node_fields)
    ):
        return None, None, _error("Malformed heap snapshot: missing or invalid 'snapshot.meta.node_fields'.")

    try:
        type_idx = node_fields.index("type")
        name_idx = node_fields.index("name")
        self_size_idx = node_fields.index("self_size")
    except ValueError as exc:
        return None, None, _error(f"Malformed heap snapshot: node_fields missing required field ({exc}).")

    node_types = meta.get("node_types")
    if not _is_sequence_list(node_types) or type_idx >= len(node_types):
        return None, None, _error("Malformed heap snapshot: missing or invalid 'snapshot.meta.node_types'.")

    type_enum = node_types[type_idx]
    if (
        not _is_sequence_list(type_enum)
        or len(type_enum) == 0
        or not all(isinstance(t, str) for t in type_enum)
    ):
        return None, None, _error("Malformed heap snapshot: invalid node_types entry for 'type'.")

    nodes = data.get("nodes")
    if not _is_sequence_list(nodes):
        return None, None, _error("Malformed heap snapshot: missing or invalid 'nodes' list.")

    strings = data.get("strings")
    if not _is_sequence_list(strings):
        return None, None, _error("Malformed heap snapshot: missing or invalid 'strings' list.")

    stride = len(node_fields)
    total_node_entries = len(nodes)
    if total_node_entries % stride != 0:
        return (
            None,
            None,
            _error("Truncated or malformed heap snapshot: 'nodes' length is not a multiple of node_fields."),
        )

    node_count = total_node_entries // stride
    if "node_count" in snapshot:
        declared_nodes = snapshot["node_count"]
        if not _is_strict_int(declared_nodes) or declared_nodes < 0:
            return None, None, _error("Malformed heap snapshot: snapshot.node_count must be a non-negative integer.")
        if declared_nodes != node_count:
            return (
                None,
                None,
                _error("Truncated or malformed heap snapshot: snapshot.node_count does not match 'nodes' length."),
            )

    edge_count, edge_err = _resolve_edge_count(data, snapshot, meta)
    if edge_err is not None or edge_count is None:
        return None, None, _error(edge_err or "Malformed heap snapshot edges.")

    len_type_enum = len(type_enum)
    len_strings = len(strings)
    total_self_size = 0
    raw_buckets: Dict[Tuple[str, str], List[int]] = {}

    for offset in range(0, total_node_entries, stride):
        raw_type = nodes[offset + type_idx]
        raw_name = nodes[offset + name_idx]
        raw_size = nodes[offset + self_size_idx]

        if not (_is_strict_int(raw_type) and _is_strict_int(raw_name) and _is_strict_int(raw_size)):
            return None, None, _error("Malformed heap snapshot: node fields must contain integers.")
        if raw_size < 0:
            return None, None, _error("Malformed heap snapshot: node self_size must be non-negative.")
        if not (0 <= raw_type < len_type_enum):
            return None, None, _error(f"Malformed heap snapshot: node type index {raw_type} out of range.")
        if not (0 <= raw_name < len_strings):
            return (
                None,
                None,
                _error(f"Truncated or malformed heap snapshot: string index {raw_name} out of range."),
            )

        name_str = strings[raw_name]
        if not isinstance(name_str, str):
            return None, None, _error("Malformed heap snapshot: referenced string entry is not a string.")

        type_label = type_enum[raw_type]
        key = (type_label, name_str)
        bucket = raw_buckets.get(key)
        if bucket is None:
            raw_buckets[key] = [1, raw_size]
        else:
            bucket[0] += 1
            bucket[1] += raw_size
        total_self_size += raw_size

    sorted_items = sorted(
        raw_buckets.items(),
        key=lambda kv: (-kv[1][1], -kv[1][0], kv[0][0], kv[0][1]),
    )
    top_types: List[Dict[str, Any]] = [
        {
            "type": key[0],
            "name": key[1],
            "count": vals[0],
            "self_size": vals[1],
        }
        for key, vals in sorted_items[:top_n]
    ]

    full_buckets: Dict[Tuple[str, str], Tuple[int, int]] = {
        key: (vals[0], vals[1]) for key, vals in raw_buckets.items()
    }
    summary: Dict[str, Any] = {
        "ok": True,
        "node_count": node_count,
        "edge_count": edge_count,
        "total_self_size": total_self_size,
        "top_types": top_types,
    }
    return summary, full_buckets, None


def summarize_heap_snapshot(
    snapshot_path_or_dict: Union[str, Path, Mapping[str, Any]],
    *,
    top_n: int = 10,
    private_task: bool = False,
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
    max_bytes: int = DEFAULT_MAX_SNAPSHOT_BYTES,
) -> Dict[str, Any]:
    """Summarize a V8 ``.heapsnapshot`` from a contained file path or mapping.

    Enforces Decision 45 privacy blocking first, validates ``top_n`` (``1..500``)
    and ``max_bytes`` (``>= 1``), aggregates ``(type_label, name_str)`` node
    counts and ``self_size``, and returns ``top_types`` sorted by ``self_size``
    descending then ``count`` descending.
    """
    if _is_private_target(snapshot_path_or_dict, private_task=private_task):
        return _privacy_blocked()

    top_err = _validate_top_n(top_n)
    if top_err is not None:
        return _error(top_err)

    max_err = _validate_max_bytes(max_bytes)
    if max_err is not None:
        return _error(max_err)

    summary, _, err = _summarize_full(
        snapshot_path_or_dict,
        top_n=top_n,
        allowed_roots=allowed_roots,
        max_bytes=max_bytes,
    )
    if err is not None or summary is None:
        return err or _error("Failed to summarize heap snapshot.")
    return summary


def diff_heap_snapshots(
    before: Union[str, Path, Mapping[str, Any]],
    after: Union[str, Path, Mapping[str, Any]],
    *,
    top_n: int = 10,
    private_task: bool = False,
    allowed_roots: Optional[Sequence[Union[str, Path]]] = None,
    max_bytes: int = DEFAULT_MAX_SNAPSHOT_BYTES,
) -> Dict[str, Any]:
    """Diff two V8 ``.heapsnapshot`` inputs across full constructor/type buckets.

    Enforces Decision 45 privacy blocking first, summarizes both ``before`` and
    ``after`` using full aggregation (not just ``top_n``), and computes
    ``delta_bytes``, ``delta_nodes``, ``top_growth``, ``top_shrunk``, and
    ``likely_leaks`` (growing entries with positive ``delta_self_size`` and
    positive ``delta_count``).
    """
    if _is_private_target(before, private_task=private_task) or _is_private_target(
        after, private_task=private_task
    ):
        return _privacy_blocked()

    top_err = _validate_top_n(top_n)
    if top_err is not None:
        return _error(top_err)

    max_err = _validate_max_bytes(max_bytes)
    if max_err is not None:
        return _error(max_err)

    before_summary, before_buckets, before_err = _summarize_full(
        before,
        top_n=top_n,
        allowed_roots=allowed_roots,
        max_bytes=max_bytes,
    )
    if before_err is not None or before_summary is None or before_buckets is None:
        return before_err or _error("Failed to summarize 'before' heap snapshot.")

    after_summary, after_buckets, after_err = _summarize_full(
        after,
        top_n=top_n,
        allowed_roots=allowed_roots,
        max_bytes=max_bytes,
    )
    if after_err is not None or after_summary is None or after_buckets is None:
        return after_err or _error("Failed to summarize 'after' heap snapshot.")

    delta_bytes = after_summary["total_self_size"] - before_summary["total_self_size"]
    delta_nodes = after_summary["node_count"] - before_summary["node_count"]

    diffs: List[Dict[str, Any]] = []
    for key in before_buckets.keys() | after_buckets.keys():
        b_count, b_size = before_buckets.get(key, (0, 0))
        a_count, a_size = after_buckets.get(key, (0, 0))
        d_count = a_count - b_count
        d_size = a_size - b_size
        if d_count == 0 and d_size == 0:
            continue
        diffs.append(
            {
                "type": key[0],
                "name": key[1],
                "before_count": b_count,
                "after_count": a_count,
                "delta_count": d_count,
                "before_self_size": b_size,
                "after_self_size": a_size,
                "delta_self_size": d_size,
            }
        )

    growing = sorted(
        (entry for entry in diffs if entry["delta_self_size"] > 0 or entry["delta_count"] > 0),
        key=lambda entry: (
            -entry["delta_self_size"],
            -entry["delta_count"],
            entry["type"],
            entry["name"],
        ),
    )
    shrunk = sorted(
        (entry for entry in diffs if entry["delta_self_size"] < 0),
        key=lambda entry: (
            entry["delta_self_size"],
            entry["delta_count"],
            entry["type"],
            entry["name"],
        ),
    )

    top_growth = growing[:top_n]
    top_shrunk = shrunk[:top_n]
    likely_leaks = [
        entry
        for entry in growing
        if entry["delta_self_size"] > 0 and entry["delta_count"] > 0
    ][:top_n]

    return {
        "ok": True,
        "before_summary": before_summary,
        "after_summary": after_summary,
        "delta_bytes": delta_bytes,
        "delta_nodes": delta_nodes,
        "top_growth": top_growth,
        "top_shrunk": top_shrunk,
        "likely_leaks": likely_leaks,
    }
