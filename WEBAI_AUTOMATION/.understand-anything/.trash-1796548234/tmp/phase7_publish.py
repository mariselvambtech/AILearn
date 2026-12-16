import json
import shutil
import subprocess
from pathlib import Path

ua_dir = Path(".understand-anything")
scan = json.loads((ua_dir / "intermediate" / "scan-result.json").read_text(encoding="utf-8"))
git_hash = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

# 1. Copy assembled-graph.json -> knowledge-graph.json and move code-lessons
shutil.copy2(ua_dir / "intermediate" / "assembled-graph.json", ua_dir / "knowledge-graph.json")
shutil.move(str(ua_dir / "intermediate" / "code-lessons.normalized.json"), str(ua_dir / "code-lessons.json"))

# 2. Write fingerprint-input.json
file_paths = [f["path"] for f in scan["files"]]
assert len(file_paths) == 165, f"Expected 165 paths, got {len(file_paths)}"
fp_input = {
    "projectRoot": str(Path(".").resolve()),
    "filePaths": file_paths,
    "gitCommitHash": git_hash,
}
(ua_dir / "intermediate" / "fingerprint-input.json").write_text(
    json.dumps(fp_input, indent=2), encoding="utf-8"
)
print(f"Published knowledge-graph.json & code-lessons.json; wrote fingerprint-input.json for {len(file_paths)} files.")
