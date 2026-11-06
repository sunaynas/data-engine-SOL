"""Re-cut the 45 S2 take->put pairs with randomized padding, so timing can't be scored by a constant.

Same pairs as data/probe/clips.jsonl; only start_frame/end_frame change. Padding before and after is drawn independently
from U(PAD_MIN, pad_max) with a fixed seed, clamped to the video. `--baselines-only` needs no video: it reports the best
no-model guess, tuned on this very set, so it is an upper bound on what a constant can do.
Writes data/probe_recut/clips.jsonl and clips; clip frame 0 is source frame start_frame, as in s2_clips.py.
"""
import argparse
import json
import random
import subprocess
from pathlib import Path

from s2_clips import n_frames, video_path

ROOT = Path(__file__).resolve().parents[1]
SEED, PAD_MIN = 20261106, 0.5
TOLS = (5, 15, 30)


def grasp_err(f, c):
    lo, hi = c["take_start_frame"], c["take_stop_frame"]
    return 0 if lo <= f <= hi else min(abs(f - lo), abs(f - hi))  # same as ie_metrics score_clip


def hits(errs):
    return [sum(e <= k for e in errs) for k in TOLS]


def draw(clips, pad_max):
    rng = random.Random(SEED)
    out = []
    for c in clips:
        before, after = rng.uniform(PAD_MIN, pad_max), rng.uniform(PAD_MIN, pad_max)
        start = max(0, c["take_start_frame"] - round(before * c["fps"]))
        out.append({**c, "start_frame": start, "end_frame": c["put_stop_frame"] + round(after * c["fps"])})
    return out


def best_guess(clips):
    """Best constant per rule, chosen by the ±15 score, then ±5. Tuned on the same clips it is scored on."""
    grid_s = [i * 0.25 for i in range(0, 121)]
    fracs = [i / 100 for i in range(0, 101)]
    rules = {
        "s after clip start": lambda c, v: c["start_frame"] + round(v * c["fps"]),
        "s before clip end": lambda c, v: c["end_frame"] - round(v * c["fps"]),
    }
    res = {}
    for event, err in (("grasp", grasp_err), ("release", lambda f, c: abs(f - c["put_stop_frame"]))):
        for name, rule in rules.items():
            h, v = max(((hits([err(rule(c, v), c) for c in clips]), v) for v in grid_s), key=lambda x: (x[0][1], x[0][0], x[0][2]))
            res[f"{event}: {name}"] = {"value": v, "hits": h}
        h, v = max(((hits([err(c["start_frame"] + round(v * (c["end_frame"] - c["start_frame"])), c) for c in clips]), v) for v in fracs),
                   key=lambda x: (x[0][1], x[0][0], x[0][2]))
        res[f"{event}: fraction of clip"] = {"value": v, "hits": h}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pad-max", type=float, default=15.0)
    ap.add_argument("--baselines-only", action="store_true")
    args = ap.parse_args()
    clips = [json.loads(l) for l in (ROOT / "data/probe/clips.jsonl").read_text().splitlines()]
    if args.baselines_only:
        print("original cut", json.dumps(best_guess(clips)))
        for pad in (3.0, 6.0, 10.0, 15.0):
            d = draw(clips, pad)
            secs = [(c["end_frame"] - c["start_frame"] + 1) / c["fps"] for c in d]
            print(f"pad_max={pad}: total {sum(secs):.0f} s, longest {max(secs):.1f} s", json.dumps(best_guess(d)))
        return
    out_dir = ROOT / "data/probe_recut/clips"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for c in draw(clips, args.pad_max):
        out = out_dir / f"{c['clip_id']}.mp4"
        n = c["end_frame"] - c["start_frame"] + 1
        if not out.exists():
            subprocess.run(["nice", "-n", "10", "ffmpeg", "-v", "error", "-y", "-ss", f"{c['start_frame'] / c['fps']:.6f}",
                            "-i", str(ROOT / video_path(c["video_id"])), "-frames:v", str(n), "-vf", "scale=-2:480", "-an",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-threads", "2", str(out)], check=True)
        got = n_frames(out)  # clipped by the video end if the padding ran past it
        rows.append({**c, "path": str(out.relative_to(ROOT)), "end_frame": c["start_frame"] + got - 1, "n_frames": got,
                     "pad_seed": SEED, "pad_max_s": args.pad_max})
    (ROOT / "data/probe_recut/clips.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(json.dumps({"clips": len(rows), "total_s": sum(r["n_frames"] / r["fps"] for r in rows), "baselines": best_guess(rows)}))


if __name__ == "__main__":
    main()
