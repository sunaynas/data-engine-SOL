"""S2(c,d): run Stage A over data/probe/clips.jsonl and score it.

  python probes/s2_extract.py --limit 1     # smoke-test one clip (cached; never re-requested)
  python probes/s2_extract.py               # the rest; stops if spend would pass --max-usd
  python probes/s2_extract.py --score-only  # re-score from cache, no API calls

Writes runs/<run_id>/{raw/, scripts/, metrics.jsonl, summary.json, manifest.json}.
"""
import argparse
import json
import math
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ie_extract import gemini  # noqa: E402
from ie_metrics.definitions import DEFINITIONS_VERSION, aggregate, score_clip  # noqa: E402

NOUN_CSV = ROOT / "data/epic/annotations/EPIC_100_noun_classes.csv"

ap = argparse.ArgumentParser()
ap.add_argument("--run-id", default="s2-probe-v1")
ap.add_argument("--limit", type=int, default=None)
ap.add_argument("--max-usd", type=float, default=5.0)
ap.add_argument("--score-only", action="store_true")
ap.add_argument("--clips", default="data/probe/clips.jsonl")
args = ap.parse_args()

run = ROOT / "runs" / args.run_id
(run / "raw").mkdir(parents=True, exist_ok=True)
(run / "scripts").mkdir(exist_ok=True)
clips = [json.loads(line) for line in (ROOT / args.clips).read_text().splitlines()]
sha = gemini.git_sha()

client = None if args.score_only else gemini.make_client()
spent, tin_all, tout_all, n_called, n_cached = 0.0, 0, 0, 0, 0
rows, errors = [], {}
for i, clip in enumerate(clips):
    cache = run / "raw" / f"{clip['clip_id']}.json"
    if cache.exists():
        rec = json.loads(cache.read_text())
        n_cached += 1
    elif args.score_only or (args.limit is not None and n_called >= args.limit):
        rec = None
    else:
        if spent >= args.max_usd:
            sys.exit(f"stopping: spent ${spent:.4f} >= --max-usd {args.max_usd}")
        try:
            rec, _ = gemini.extract_raw(client, clip, run / "raw")
        except gemini.QuotaExhausted as e:
            print(f"stopping at clip {i + 1}/{len(clips)}: daily quota exhausted ({e})")
            args.limit, client = n_called, None
            continue
        n_called += 1
    if rec is None:
        continue
    tin, tout, usd = gemini.usage_cost(rec)
    spent += usd; tin_all += tin; tout_all += tout
    gs, err = gemini.to_goal_script(rec, clip, sha)
    if gs is not None:
        (run / "scripts" / f"{clip['clip_id']}.json").write_text(gs.model_dump_json(indent=1))
    else:
        errors[clip["clip_id"]] = err
    row = score_clip(gs.model_dump() if gs else None, clip, NOUN_CSV)
    row.update(stage="extraction", input_tokens=tin, output_tokens=tout, usd=round(usd, 6), error=err,
               instruction=gs.language.instruction if gs else None)
    rows.append(row)
    print(f"[{i + 1}/{len(clips)}] {clip['clip_id']:16s} valid={row['script_valid']!s:5} "
          f"seq={row['verb_sequence_correct']!s:5} obj={row['object_arg_correct']!s:5} "
          f"({row['pred_object']!r}) ${usd:.4f}" + (f"  ERR {err}" if err else ""))


def _json_safe(r):
    return {k: (None if isinstance(v, float) and math.isinf(v) else v) for k, v in r.items()}


(run / "metrics.jsonl").write_text("".join(json.dumps(_json_safe(r)) + "\n" for r in rows))
summary = aggregate(rows) if rows else {}
summary.update(model_id=gemini.MODEL_ID, prompt_hash=gemini.PROMPT_HASH, clips_in=len(clips), clips_scored=len(rows),
               api_calls_this_invocation=n_called, cached=n_cached, input_tokens=tin_all, output_tokens=tout_all,
               usd_total=round(spent, 4), price_per_1m={"in": gemini.PRICE_IN, "out": gemini.PRICE_OUT},
               errors=errors)
(run / "summary.json").write_text(json.dumps(summary, indent=1))


def sh(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, shell=True).stdout.strip()
    except Exception:
        return None


manifest = {
    "run_id": args.run_id, "written_at": datetime.now(timezone.utc).isoformat(), "git_sha": sha,
    "definitions_version": DEFINITIONS_VERSION, "schema_version": "0.1.0",
    "model_id": gemini.MODEL_ID, "prompt_hash": gemini.PROMPT_HASH, "video_fps": gemini.VIDEO_FPS,
    "media_resolution": "low", "python": platform.python_version(),
    "pip_freeze": sh(f"{sys.executable} -m pip freeze").splitlines(),
    "epic_annotations_sha": sh(f"git -C {ROOT}/data/epic/annotations rev-parse HEAD"),
    "gpu": sh("nvidia-smi --query-gpu=name,driver_version --format=csv,noheader"),
}
(run / "manifest.json").write_text(json.dumps(manifest, indent=1))
print(json.dumps({k: v for k, v in summary.items() if k != "errors"}, indent=1))
print("errors:", errors)
