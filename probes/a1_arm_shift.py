"""A1 (CPU): is the arm itself off? Per step, the integer image shift (dx, dy) of the sim robot silhouette (arm +
gripper, theta 0) that maximises IoU with SAM 3's "robot arm" mask; search +-100 px at 640x360 (coarse 4 px, then 1 px).
Converted to full resolution px and to cm at the projected TCP depth (shift_px * depth / f). Steps with < 2000 real
px skipped. Output <out>/<lab>_armshift.json."""
import argparse
import json
from pathlib import Path

import numpy as np


def U(a, W):
    return np.unpackbits(a, axis=-1)[..., :W].astype(bool)


def iou_shift(sim, real, dx, dy):
    s = np.roll(np.roll(sim, dy, 0), dx, 1)
    u = (s | real).sum()
    return (s & real).sum() / u if u else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", type=Path, required=True)
    ap.add_argument("--sam3", type=Path, required=True)
    ap.add_argument("--grasp-step", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    z = np.load(a.render)
    T, n, H, W = z["shape"]
    rj = json.loads(a.render.with_suffix(".json").read_text())
    i0 = int(np.argmin(np.abs(z["thetas"])))
    sim = U(z["grip"][:, i0], W) | U(z["arm"], W)
    real = U(np.load(a.sam3)["arm"], W)
    f = rj["K_scaled"][0]
    rows = []
    for k in range(T):
        if real[k].sum() < 2000 or sim[k].sum() < 2000:
            continue
        best = (iou_shift(sim[k], real[k], 0, 0), 0, 0)
        i00 = best[0]
        for dx in range(-100, 101, 4):
            for dy in range(-100, 101, 4):
                v = iou_shift(sim[k], real[k], dx, dy)
                if v > best[0]:
                    best = (v, dx, dy)
        _, bx, by = best
        for dx in range(bx - 3, bx + 4):
            for dy in range(by - 3, by + 4):
                v = iou_shift(sim[k], real[k], dx, dy)
                if v > best[0]:
                    best = (v, dx, dy)
        depth = float(z["pts"][k, i0, 0, 2])
        rows.append({"step": k, "iou0": round(float(i00), 3), "iou_shifted": round(float(best[0]), 3),
                     "dx_px_full": best[1] / rj["scale"], "dy_px_full": best[2] / rj["scale"],
                     "shift_cm_at_tcp": round(100 * np.hypot(best[1], best[2]) * depth / f, 2),
                     "dx_cm": round(100 * best[1] * depth / f, 2), "dy_cm": round(100 * best[2] * depth / f, 2)})
    g = next((r for r in rows if r["step"] == a.grasp_step), None)
    summ = {"n_steps": len(rows), "median_dx_px_full": float(np.median([r["dx_px_full"] for r in rows])),
            "median_dy_px_full": float(np.median([r["dy_px_full"] for r in rows])),
            "median_shift_cm": float(np.median([r["shift_cm_at_tcp"] for r in rows])),
            "median_iou0": float(np.median([r["iou0"] for r in rows])),
            "median_iou_shifted": float(np.median([r["iou_shifted"] for r in rows])), "at_grasp": g}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{rj['uuid'].split('+')[0]}_armshift.json").write_text(json.dumps({"summary": summ, "steps": rows}, indent=1))
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
