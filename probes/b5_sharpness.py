"""B5 (CPU): score every frame of a clip for sharpness and find the sharpest frame near the chosen one.

Rule (fixed before scoring): sharpness = variance of the 3x3 Laplacian (OpenCV, ksize 1) of the grayscale frame resized
to 960x540; "near" = within +-WINDOW frames of the chosen frame (default 25 = 0.5 s at 50 fps); the candidate is the
sharpest frame in that window. Writes scores for every frame, a plot, and chosen | candidate crops.
"""
import argparse
import json
from pathlib import Path

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", type=Path, required=True)
    ap.add_argument("--chosen", type=int, required=True, help="0-based frame index of the chosen frame")
    ap.add_argument("--window", type=int, default=25)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(a.video))
    fps = cap.get(cv2.CAP_PROP_FPS)
    s, k = [], 0
    while True:
        ok, f = cap.read()
        if not ok:
            break
        g = cv2.cvtColor(cv2.resize(f, (960, 540), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        s.append(float(cv2.Laplacian(g, cv2.CV_64F, ksize=1).var()))
        k += 1
    s = np.array(s)
    lo, hi = max(0, a.chosen - a.window), min(len(s) - 1, a.chosen + a.window)
    cand = int(lo + np.argmax(s[lo:hi + 1]))
    res = {"video": str(a.video), "fps": fps, "n_frames": len(s), "chosen": a.chosen, "chosen_score": s[a.chosen],
           "chosen_rank_in_clip": int((s > s[a.chosen]).sum()) + 1, "window": [lo, hi],
           "candidate": cand, "candidate_score": s[cand], "ratio": s[cand] / s[a.chosen],
           "window_median": float(np.median(s[lo:hi + 1])), "clip_median": float(np.median(s)),
           "clip_max": [int(np.argmax(s)), float(s.max())]}
    (a.out / "sharpness.json").write_text(json.dumps(res, indent=1))
    np.save(a.out / "sharpness.npy", s)
    plt.figure(figsize=(10, 3))
    plt.plot(np.arange(len(s)) / fps, s, lw=0.7)
    plt.axvline(a.chosen / fps, color="r", label=f"chosen {a.chosen}")
    plt.axvline(cand / fps, color="g", label=f"sharpest within +-{a.window}: {cand}")
    plt.axvspan(lo / fps, hi / fps, color="g", alpha=0.1)
    plt.xlabel("time (s)"); plt.ylabel("var(Laplacian)"); plt.legend(); plt.tight_layout()
    plt.savefig(a.out / "sharpness.png", dpi=110)
    cap = cv2.VideoCapture(str(a.video))
    imgs = {}
    for idx in (a.chosen, cand):
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, f = cap.read()
        imgs[idx] = f
        cv2.imwrite(str(a.out / f"frame_{idx:04d}.png"), f)
    cv2.imwrite(str(a.out / "chosen_vs_candidate.jpg"),
                np.concatenate([cv2.resize(imgs[a.chosen], (960, 540)), cv2.resize(imgs[cand], (960, 540))], 1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
