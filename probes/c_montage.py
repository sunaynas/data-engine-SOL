"""Task C: per script, pick the best successful run (fewest control steps), write a still of each and one montage mp4."""
import argparse
import json
import subprocess
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/c-goalscript-exec")
    args = ap.parse_args()
    run = Path(args.run)
    rows = [json.loads(l) for l in (run / "trials.jsonl").read_text().splitlines()]
    best = {}
    for r in rows:
        if r["success"] and (r["script_id"] not in best or r["n_steps"] < best[r["script_id"]]["n_steps"]):
            best[r["script_id"]] = r
    (run / "stills").mkdir(exist_ok=True)
    picks = []
    for sid, r in sorted(best.items()):
        vid = run / r["video"]
        still = run / "stills" / f"{sid}.jpg"
        # 45 control steps into the release step (20 fps): the object is down and the gripper is lifting away.
        # The final frame hides it: by then the arm is back at its start pose, in front of the agent camera.
        release = next(st["first_control_step"] for st in r["steps"] if st["verb"] == "release")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "2", "-ss", f"{(release + 45) / 20:.2f}", "-i", str(vid), "-frames:v", "1", "-q:v", "3", str(still)], check=True)
        picks.append({"script_id": sid, "seed": r["seed"], "n_steps": r["n_steps"], "video": r["video"], "still": str(still.relative_to(run))})
    (run / "montage_picks.json").write_text(json.dumps(picks, indent=1))
    print(json.dumps(picks, indent=1))
    if picks:
        lst = run / "montage_list.txt"
        lst.write_text("".join(f"file '{(run / p['video']).resolve()}'\n" for p in picks))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "2", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(run / "montage_best_per_script.mp4")], check=True)
        lst.unlink()


if __name__ == "__main__":
    main()
