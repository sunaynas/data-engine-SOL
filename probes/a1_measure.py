"""A1 (part 4, CPU): sim vs real gripper, every step. Definitions fixed before any result was seen:

- gripper IoU(theta) = IoU(sim gripper mask at mount roll theta, SAM 3 "robot gripper" mask). Reported at theta = 0
  (robosuite's mount, used by every replay so far) and at theta* = argmax over the sweep (per step).
- fingertip error (px, at 640x360 -> reported at full 1280x720): the same operator on both masks: the mask pixel farthest
  from the projected flange (right_hand origin; the arm is well calibrated, so the flange is a shared anchor). The
  distance between the sim and real tip points.
- closing-axis angle (deg, image): angle between the projected pad-to-pad line of the sim gripper at theta = 0 and at
  theta* (mod 180). theta* is the real gripper's mount roll as seen through this camera at this step.
- whole-robot IoU: sim (arm + gripper at theta 0) vs SAM 3 ("robot arm" OR "robot gripper").
- valid step: real gripper mask present with >= 200 px (at 640x360), and sim gripper in frame (>= 200 px).
- grasp step: first step with action/gripper_position > 0.5 (as d1_droid_replay.py).
The episode-level mount roll = median theta* over valid steps whose best IoU >= 0.3.
--gripper-from arm (Dec 8, after SAM 3 found no instance for "robot gripper", "gripper", "robotic gripper",
"parallel gripper", "gripper fingers" or "claw" in any of 52 test frames, and "robot hand" returned the whole arm):
real gripper mask = SAM 3 "robot arm" mask AND the union over ALL rolls of the sim gripper silhouette, dilated 8 px
(640x360). The union over every roll makes the region roll-neutral. A held object near the fingers can leak in.
"""
import argparse
import json
from pathlib import Path

import h5py
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def unpack(a, W):
    return np.unpackbits(a, axis=-1)[..., :W].astype(bool)


def iou(a, b):
    u = (a | b).sum()
    return float((a & b).sum() / u) if u else np.nan


def tip(mask, anchor):
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    d = (xs - anchor[0]) ** 2 + (ys - anchor[1]) ** 2
    i = int(np.argmax(d))
    return np.array([xs[i], ys[i]], float)


def axis_angle(p):  # p: (4, 3) tcp, padL, padR, flange
    v = p[2, :2] - p[1, :2]
    return np.degrees(np.arctan2(v[1], v[0]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode-dir", type=Path, required=True)
    ap.add_argument("--render", type=Path, required=True)
    ap.add_argument("--sam3", type=Path, required=True)
    ap.add_argument("--gripper-from", default="sam3", choices=["sam3", "arm"])
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    z = np.load(a.render)
    T, n, H, W = z["shape"]
    th = z["thetas"]
    rj = json.loads(a.render.with_suffix(".json").read_text())
    full = 1.0 / rj["scale"]
    sg = unpack(z["grip"], W)
    sa = unpack(z["arm"], W)
    s3 = np.load(a.sam3)
    rg, ra = unpack(s3["gripper"], W), unpack(s3["arm"], W)
    if a.gripper_from == "arm":
        from scipy.ndimage import binary_dilation
        region = np.stack([binary_dilation(sg[k].any(0), np.ones((3, 3), bool), iterations=8) for k in range(T)])
        rg = ra & region
    pts = z["pts"]
    i0 = int(np.argmin(np.abs(th)))
    g = h5py.File(a.episode_dir / "trajectory.h5")["action/gripper_position"][:]
    k_grasp = int(np.argmax(g > 0.5)) if (g > 0.5).any() else None
    rows = []
    for k in range(T):
        r = {"step": k, "real_px": int(rg[k].sum()), "sim_px": int(sg[k, i0].sum())}
        r["robot_iou"] = iou(sa[k] | sg[k, i0], ra[k] | rg[k])
        r["valid"] = r["real_px"] >= 200 and r["sim_px"] >= 200
        if r["valid"]:
            ious = np.array([iou(sg[k, i], rg[k]) for i in range(n)])
            ib = int(np.nanargmax(ious))
            fl = pts[k, i0, 3, :2]
            t_real = tip(rg[k], fl)
            t0, tb = tip(sg[k, i0], fl), tip(sg[k, ib], pts[k, ib, 3, :2])
            dang = (axis_angle(pts[k, ib]) - axis_angle(pts[k, i0]) + 90) % 180 - 90
            r.update(iou_theta0=ious[i0], theta_best=float(th[ib]), iou_best=float(ious[ib]),
                     tip_err_px_theta0=float(np.linalg.norm(t0 - t_real) * full),
                     tip_err_px_best=float(np.linalg.norm(tb - t_real) * full),
                     closing_axis_angle_deg=float(dang), iou_curve=[round(float(x), 4) for x in ious])
        rows.append(r)
    V = [r for r in rows if r["valid"]]
    good = [r for r in V if r["iou_best"] >= 0.3]
    summ = {"gripper_from": a.gripper_from, "uuid": rj["uuid"], "n_steps": int(T), "n_valid": len(V), "n_good_fit": len(good), "grasp_step": k_grasp,
            "mount_roll_median_deg": float(np.median([r["theta_best"] for r in good])) if good else None,
            "mount_roll_iqr_deg": np.percentile([r["theta_best"] for r in good], [25, 75]).tolist() if good else None}
    for key in ["iou_theta0", "iou_best", "tip_err_px_theta0", "tip_err_px_best", "closing_axis_angle_deg"]:
        v = np.array([r[key] for r in V])
        summ[key + "_median"] = float(np.median(v)) if len(v) else None
    summ["robot_iou_median"] = float(np.nanmedian([r["robot_iou"] for r in rows]))
    # mean IoU curve over good steps: which fixed roll fits the whole episode best
    if good:
        curve = np.nanmean([r["iou_curve"] for r in V], 0)
        summ["fixed_roll_best_deg"] = float(th[int(np.nanargmax(curve))])
        summ["fixed_roll_curve"] = dict(zip([float(x) for x in th], [round(float(x), 4) for x in curve]))
    if k_grasp is not None:
        gr = rows[k_grasp]
        summ["at_grasp"] = {k: gr.get(k) for k in ["valid", "iou_theta0", "theta_best", "iou_best", "tip_err_px_theta0",
                                                    "tip_err_px_best", "closing_axis_angle_deg", "robot_iou"]}
    (a.out / f"{a.episode_dir.name}_a1.json").write_text(json.dumps({"summary": summ, "steps": rows}, indent=1))
    print(json.dumps(summ, indent=1))
    ks = [r["step"] for r in V]
    fig, ax = plt.subplots(4, 1, figsize=(9, 10), sharex=True)
    ax[0].plot(ks, [r["iou_theta0"] for r in V], label="theta 0 (robosuite mount)")
    ax[0].plot(ks, [r["iou_best"] for r in V], label="best theta per step")
    ax[0].plot(range(T), [r["robot_iou"] for r in rows], label="whole robot, theta 0", alpha=0.6)
    ax[0].set_ylabel("mask IoU"); ax[0].legend(fontsize=8)
    ax[1].plot(ks, [r["tip_err_px_theta0"] for r in V], label="theta 0")
    ax[1].plot(ks, [r["tip_err_px_best"] for r in V], label="best theta")
    ax[1].set_ylabel("fingertip error (px, 1280x720)"); ax[1].legend(fontsize=8)
    ax[2].plot(ks, [r["closing_axis_angle_deg"] for r in V], ".")
    ax[2].set_ylabel("closing-axis angle\nsim vs real (deg, image)")
    ax[3].plot(ks, [r["theta_best"] for r in V], ".")
    ax[3].set_ylabel("best mount roll (deg)"); ax[3].set_xlabel("step")
    for x in ax:
        if k_grasp is not None:
            x.axvline(k_grasp, color="k", ls="--", lw=0.8)
    fig.suptitle(f"{a.episode_dir.name}: sim vs real gripper (dashed: grasp step)")
    fig.tight_layout()
    fig.savefig(a.out / f"{a.episode_dir.name}_a1.png", dpi=110)


if __name__ == "__main__":
    main()
