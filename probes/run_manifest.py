"""Write runs/<run_id>/manifest.json and append metrics rows (protocol §9). Stdlib only; usable from any env.

  python probes/run_manifest.py <run_dir> --python <env python> --extra '{"model_revisions": {...}}'
"""
import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def sh(*cmd, cwd=None):
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        return f"failed: {e}"


def definitions_version():
    return re.search(r'DEFINITIONS_VERSION\s*=\s*"([^"]+)"', (REPO / "ie_metrics/definitions.py").read_text()).group(1)


def write_manifest(run_dir, python, extra=None):
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "run_id": run_dir.name,
        "written_at": datetime.now(timezone.utc).isoformat(),
        "git_sha": sh("git", "rev-parse", "HEAD", cwd=REPO),
        "git_branch": sh("git", "rev-parse", "--abbrev-ref", "HEAD", cwd=REPO),
        "git_dirty_files": sh("git", "status", "--short", "--", "probes", "ie_core", "ie_extract", "ie_metrics", "goal_scripts", cwd=REPO).splitlines(),
        "definitions_version": definitions_version(),
        "gpu": sh("nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"),
        "python": sh(python, "--version"),
        "pip_freeze": sh(python, "-m", "pip", "freeze", "--exclude-editable").splitlines(),
        **(extra or {}),
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def metric(run_dir, stage, unit_id, name, value):
    row = {"stage": stage, "unit_id": unit_id, "metric": name, "value": value, "definitions_version": definitions_version()}
    with open(Path(run_dir) / "metrics.jsonl", "a") as f:
        f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--python", required=True)
    ap.add_argument("--extra", default="{}")
    args = ap.parse_args()
    write_manifest(args.run_dir, args.python, json.loads(args.extra))
