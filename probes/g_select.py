"""General pipeline: best-of-N reconstruction (no per-scene settings). Report §6i.

SimFoundry's meshes and poses depend on random draws (stage 6 FLUX completion, stage 8 restarts; §6h). Following the
published pattern (ACDC: keep the candidate that best matches the real image; SimuScene: resample and select by
silhouette agreement), run SimFoundry stages 6-12 with N seeds and keep the run whose scene best matches THE INPUT FRAME.

  candidate  one seed's whole scene, run through the general pipeline (g_pipeline.sh), scored at its FINAL settled
             poses (6_settle/search/traj.npz, last frame), so a mesh whose overlaps force a large correction is
             penalised where the correction moves it (tested Dec 3: at the snapped pose run 3's wok scored 0.61 against
             its mask, but the search then moved it 10 cm under the colander). Whole scenes, not objects
             mixed across seeds: tested Dec 3 on three unseeded runs, every object's own silhouette matched its mask
             (wok 0.80-0.89 in all three) even where the wok later ended up hidden under the colander, so objects must
             be judged together with their neighbours.
  render     a z-buffered label image of all objects of the scene, projected through the frame camera (448x252).
  score      mean over objects of the IoU between the object's VISIBLE pixels and its own stage-5 mask (SimFoundry's
             removal mask, mapped to the frame as stage 8 does). Uses only the frame and SimFoundry's own masks; the
             evaluation reference masks are never read. Objects are matched across seeds by their stage-5 iter, so all
             candidates are scored on the same object set (an object missing from a candidate scores 0).
  tie        lower mean snap depth RMS (f1_snap), then lower seed.
--stage snap scores the snapped poses (3_snap) instead. Writes <out>/select.json and labels_<name>.png.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image
from scipy.spatial.transform import Rotation as R

from g_background import H0, W0, frame_crop_box


def frame_mask(scene_dir, it):
    mp = Image.open(Path(scene_dir) / f"s5_scene/removal_mask/{it}.png").convert("L")
    x0, y0, x1, y1 = frame_crop_box(*mp.size)
    return np.asarray(mp.crop((x0, y0, x1, y1)).resize((W0, H0), Image.BILINEAR)) > 127


def label_image(objs, K, c2w, ss=2):
    """per-pixel index of the nearest object (-1 = none), by rasterising every triangle with a z-buffer."""
    W, H = W0 * ss, H0 * ss
    zbuf = np.full(H * W, np.inf)
    lab = np.full(H * W, -1)
    Ks = K * np.array([[ss], [ss], [1]])
    for idx, o in enumerate(objs):
        m = trimesh.load(o["visual"], force="mesh")
        V = np.asarray(m.vertices) * o.get("visual_scale", 1.0)
        w, x, y, z = o["init_quat_wxyz"]
        Vw = V @ R.from_quat([x, y, z, w]).as_matrix().T + np.asarray(o["init_pos"])
        Vc = (Vw - c2w[:3, 3]) @ c2w[:3, :3]
        F = np.asarray(m.faces)
        F = F[(Vc[F][:, :, 2] > 0.01).all(1)]
        uvz = Vc @ Ks.T
        uv = uvz[:, :2] / uvz[:, 2:3]
        T = uv[F]  # (nf, 3, 2)
        Z = Vc[F][:, :, 2]
        lo = np.floor(T.min(1)).astype(int).clip([0, 0], [W - 1, H - 1])
        hi = np.ceil(T.max(1)).astype(int).clip([0, 0], [W - 1, H - 1])
        for f in np.nonzero(((hi - lo) >= 0).all(1) & (T.max(1)[:, 0] >= 0) & (T.min(1)[:, 0] < W)
                            & (T.max(1)[:, 1] >= 0) & (T.min(1)[:, 1] < H))[0]:
            (x0, y0), (x1, y1) = lo[f], hi[f]
            xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            a, b, c = T[f]
            d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(d) < 1e-12:
                continue
            l1 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / d
            l2 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / d
            l3 = 1 - l1 - l2
            inside = (l1 >= 0) & (l2 >= 0) & (l3 >= 0)
            if not inside.any():
                continue
            zz = (l1 * Z[f, 0] + l2 * Z[f, 1] + l3 * Z[f, 2])[inside]
            pix = (ys[inside].astype(int)) * W + xs[inside].astype(int)
            closer = zz < zbuf[pix]
            zbuf[pix[closer]] = zz[closer]
            lab[pix[closer]] = idx
    lab = lab.reshape(H, W)
    # downsample by majority (nearest of the ss x ss block's top-left is enough at ss=2 for an IoU)
    return lab[::ss, ::ss]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True, type=Path, help="g_pipeline.sh output dir per seed")
    ap.add_argument("--stage", choices=["settled", "snap"], default="settled")
    ap.add_argument("--labels", nargs="+", help="name per spec (default seed0, seed1, ...)")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    names = args.labels or [f"seed{k}" for k in range(len(args.specs))]
    specs = []
    for r in args.runs:
        if args.stage == "snap":
            specs.append(json.loads((r / "3_snap/scene_spec.json").read_text()))
            continue
        sp = json.loads((r / "5_bg/scene_spec.json").read_text())
        q = np.load(r / "6_settle/search/traj.npz")["qpos"][-1]
        for i, o in enumerate(sp["objects"]):  # free joints only, in object order: 7 numbers each
            o["init_pos"], o["init_quat_wxyz"] = q[7 * i: 7 * i + 3].tolist(), q[7 * i + 3: 7 * i + 7].tolist()
        specs.append(sp)
    args.specs = [r / ("3_snap" if args.stage == "snap" else "5_bg") / "scene_spec.json" for r in args.runs]
    K, c2w = np.asarray(specs[0]["K_448x252"]), np.asarray(specs[0]["cam2world"])
    base_dir = specs[0]["scene_dir"]
    iters = sorted({o["iter"] for sp in specs for o in sp["objects"]}, key=lambda s: int(s.split("_")[1]))
    masks = {it: frame_mask(base_dir, it) for it in iters}
    rep = {"score": "mean over objects of IoU(visible pixels, own stage-5 mask), z-buffered, 448x252", "stage": args.stage,
           "objects": iters, "candidates": {}}
    rows = []
    for k, (sp, p) in enumerate(zip(specs, args.specs)):
        lab = label_image(sp["objects"], K, c2w)
        per = {}
        for it in iters:
            j = next((j for j, o in enumerate(sp["objects"]) if o["iter"] == it), None)
            vis = (lab == j) if j is not None else np.zeros_like(masks[it])
            per[it] = round(float((vis & masks[it]).sum() / max((vis | masks[it]).sum(), 1)), 4)
        f = p.parent.parent / "3_snap" / "snap_fit.json"
        rms = [v["rms_m"] for v in json.loads(f.read_text())["objects"].values() if v.get("rms_m") is not None] if f.exists() else []
        score = float(np.mean(list(per.values())))
        rep["candidates"][names[k]] = {"run": str(p.parent.parent), "per_object_iou": per, "score": round(score, 4),
                                       "mean_snap_rms_mm": round(1000 * float(np.mean(rms)), 1) if rms else None}
        rows.append((-score, rep["candidates"][names[k]]["mean_snap_rms_mm"] or 1e9, k))
        Image.fromarray(((lab + 1) * (255 // (len(sp["objects"]) + 1))).astype(np.uint8)).save(args.out / f"labels_{names[k]}.png")
        print(names[k], round(score, 4), per)
    best = sorted(rows)[0][2]
    rep["chosen"] = names[best]
    (args.out / "select.json").write_text(json.dumps(rep, indent=1))
    print("chosen", names[best], args.runs[best])


if __name__ == "__main__":
    main()
