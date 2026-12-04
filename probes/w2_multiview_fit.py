"""Whole-video step 2: re-place each object so it matches its masks in several frames of the clip, not one.

One frame cannot separate "small and near" from "large and far", or pin an object's position along the camera ray;
other frames, seen from elsewhere, can. Cameras: SimFoundry stage 2 (Depth Anything 3) poses for every subsampled frame;
our scene's world is DA3's input-frame camera mapped by the scene's cam2world with no rescaling (checked Dec 4: s4 point
cloud median depth = DA3 frame depth median, 0.788), so frame b's camera in the scene is
    cam2world_b = cam2world @ E_input @ inv(E_b)        (E = DA3 world-to-camera, 4x4)

Per object, starting from the snapped pose (f1_snap.py), the fit changes 5 numbers: world translation (3), uniform
scale about the object's centre (1) and yaw about world z (1). Score = mean over fit frames of (1 - IoU) between the
object's VISIBLE pixels (all objects rendered together with a z-buffer, so occlusion counts) and its mask:
  input frame   stage-5 mask minus the masks of objects removed before it (what is visible in the real frame; as f1_snap)
  other frames  w1_track_masks.py SAM 3 masks (frames listed in --fit-frames only; the rest are held out for scoring)
--fit-frames auto (the general pipeline): of the other frames that have at least one object mask, sorted, every
third (positions 1, 4, 7, ...) is held out for w3_eval_views.py and the rest are fitted; recorded in mv_fit.json.
Optimiser: cross-entropy method per object (SAMPLES x ITERS), objects in stage-5 order, ROUNDS passes. An object
with masks in fewer than MIN_FRAMES fit frames keeps its pose (recorded).
Rendering for the fit: surface points splatted into a z-buffer at half resolution (224x126), 3x3 closing per object.
Mass, inertia, hull and visual scales follow the scale change as in f1_snap.py.
Writes <out>/scene_spec.json and <out>/mv_fit.json (per object: frames used, score before/after, change).
"""
import argparse
import json
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image
from scipy.ndimage import binary_closing
from scipy.spatial.transform import Rotation as R

from f5_proxies import q2R, tray_or_solid
from g_background import H0, W0, frame_crop_box
from scipy.spatial import ConvexHull

SS = 2               # fit renders at (W0/SS, H0/SS)
N_PTS = 15000
SAMPLES, ITERS, ELITE, ROUNDS = 48, 8, 8, 2
SIG_T, SIG_LOGS, SIG_YAW = 0.03, 0.10, np.radians(10)
MIN_FRAMES = 2       # incl. the input frame
# no-overlap term (as in CAST / Real2Sim: fit to the images AND keep solids apart), on the SAME colliders physics will
# use (f5_proxies.tray_or_solid, --proxy hull: convex hull of the visual mesh, or an open tray of boxes for containers),
# built once at the start pose (the fit's yaw/scale/translation do not change which axis is up; f5's later levelling
# of up to 30 deg is not applied here). Every piece is convex, so "inside" is exact. Penalty = fraction of the object's
# collider-surface points inside another object's collider (deeper than PEN_TOL) + the same for the other objects'
# points inside it, times W_PEN. (Dec 4: a first version on the visual meshes' voxel shells let the fit pass while the
# hull colliders overlapped 53 mm.)
N_PEN_PTS, W_PEN, PEN_TOL = 2000, 1.0, 0.001


def h(E):
    M = np.eye(4)
    M[:3] = E
    return M


def cameras(spec):
    sd = Path(spec["scene_dir"])
    z = np.load(sd / "s2_da/da/exports/npz/results.npz")
    E, K = z["extrinsics"], z["intrinsics"]
    a = int(spec["img_idx"])
    c2w = np.asarray(spec["cam2world"])
    return {b: (K[b], c2w @ h(E[a]) @ np.linalg.inv(h(E[b]))) for b in range(len(E))}


def input_visible_masks(spec):
    """stage-5 masks on the input frame minus earlier-removed objects' masks (448x252)."""
    sd = Path(spec["scene_dir"])
    its = sorted({o["iter"] for o in spec["objects"]} | {p.stem for p in (sd / "s5_scene/removal_mask").glob("iter_*.png")},
                 key=lambda s: int(s.split("_")[1]))
    earlier, out = np.zeros((H0, W0), bool), {}
    for it in its:
        mp = Image.open(sd / f"s5_scene/removal_mask/{it}.png").convert("L")
        x0, y0, x1, y1 = frame_crop_box(*mp.size)
        m = np.asarray(mp.crop((x0, y0, x1, y1)).resize((W0, H0), Image.BILINEAR)) > 127
        out[it] = m & ~earlier
        earlier |= m
    return out


def down(m):
    return np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((W0 // SS, H0 // SS), Image.BILINEAR)) > 127


class Scene:
    def __init__(self, spec):
        self.objs = spec["objects"]
        self.pts = []
        for o in self.objs:
            m = trimesh.load(o["visual"], force="mesh")
            p, _ = trimesh.sample.sample_surface(m, N_PTS, seed=0)
            self.pts.append(np.asarray(p))
        self.pose = [self.base(o) for o in self.objs]  # (R, t, s) with s = visual_scale
        self.col = []  # per object: (s_ref, [(kind, data)], surface points), in the object frame scaled by s_ref
        for o, (R0, _, s_ref) in zip(self.objs, self.pose):
            m = trimesh.load(o["visual"], force="mesh")
            m.apply_scale(s_ref)
            obb = m.bounding_box_oriented
            T, e = np.asarray(obb.primitive.transform), np.asarray(obb.primitive.extents)
            container, boxes, _, _, _ = tray_or_solid(m, T, e, R0, 0.01, 0.02, 0.25)
            pieces, surf = [], []
            if container:
                for bx in boxes:
                    Rb, pos, half = q2R(bx["quat"]), np.asarray(bx["pos"]), np.asarray(bx["half"])
                    pieces.append(("box", (Rb, pos, half)))
                    tf = np.eye(4)
                    tf[:3, :3], tf[:3, 3] = Rb, pos
                    surf.append(trimesh.creation.box(extents=2 * half, transform=tf).sample(N_PEN_PTS // len(boxes)))
            else:
                hull = m.convex_hull
                pieces.append(("hull", ConvexHull(hull.vertices).equations))
                surf.append(hull.sample(N_PEN_PTS))
            self.col.append((s_ref, pieces, np.concatenate(surf), "open tray" if container else "convex hull"))

    def to_local(self, j, Pw, pose_j=None):
        Rm, t, s = pose_j or self.pose[j]
        return ((Pw - t) @ Rm) * (self.col[j][0] / s)

    def col_world(self, i, pose=None):
        Rm, t, s = pose or self.pose[i]
        return (self.col[i][2] * (s / self.col[i][0])) @ Rm.T + t

    def inside(self, j, Pw, pose_j=None):
        """fraction of world points Pw inside object j's collider (any piece), deeper than PEN_TOL."""
        L = self.to_local(j, Pw, pose_j)
        hit = np.zeros(len(L), bool)
        for kind, d in self.col[j][1]:
            if kind == "hull":
                hit |= (L @ d[:, :3].T + d[:, 3] < -PEN_TOL).all(1)
            else:
                Rb, pos, half = d
                hit |= (np.abs((L - pos) @ Rb) < half - PEN_TOL).all(1)
        return float(hit.mean())

    def penetration(self, i, pose=None):
        pose = pose or self.pose[i]
        Pi = self.col_world(i, pose)
        tot = 0.0
        for j in range(len(self.objs)):
            if j == i:
                continue
            tot += self.inside(j, Pi) + self.inside(i, self.col_world(j), pose)
        return tot

    @staticmethod
    def base(o):
        w, x, y, z = o["init_quat_wxyz"]
        return R.from_quat([x, y, z, w]).as_matrix(), np.asarray(o["init_pos"], float), float(o.get("visual_scale", 1.0))

    def world_pts(self, i, pose=None):
        Rm, t, s = pose or self.pose[i]
        return (self.pts[i] * s) @ Rm.T + t

    def labels(self, cam, override=None):
        """label image (W0/SS x H0/SS), -1 = background, z-buffered over all objects."""
        K, c2w = cam
        Ks = K.copy()
        Ks[:2] /= SS
        W, H = W0 // SS, H0 // SS
        P, L = [], []
        for i in range(len(self.objs)):
            P.append(self.world_pts(i, override[1] if override and override[0] == i else None))
            L.append(np.full(len(P[-1]), i))
        P, L = np.concatenate(P), np.concatenate(L)
        Pc = (P - c2w[:3, 3]) @ c2w[:3, :3]
        ok = Pc[:, 2] > 0.02
        Pc, L = Pc[ok], L[ok]
        u = np.floor(Ks[0, 0] * Pc[:, 0] / Pc[:, 2] + Ks[0, 2]).astype(int)
        v = np.floor(Ks[1, 1] * Pc[:, 1] / Pc[:, 2] + Ks[1, 2]).astype(int)
        ok = (u >= 0) & (u < W) & (v >= 0) & (v < H)
        u, v, z, L = u[ok], v[ok], Pc[ok, 2], L[ok]
        order = np.argsort(-z)  # far first, near last: near overwrites
        lab = np.full(H * W, -1)
        lab[(v * W + u)[order]] = L[order]
        lab = lab.reshape(H, W)
        out = np.full((H, W), -1)
        for i in np.unique(L):  # fill splat holes per object (closing), keeping nearer objects on top is not needed at 1 px
            mi = binary_closing(lab == i, iterations=1)
            out[mi & (out == -1)] = i
        return out


def iou(a, b):
    return float((a & b).sum() / max((a | b).sum(), 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path, help="3_snap/scene_spec.json")
    ap.add_argument("--masks", required=True, type=Path, help="w1_track_masks.py output dir")
    ap.add_argument("--fit-frames", required=True, help='comma list of OTHER frames used for fitting (input frame always used), or "auto"')
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec = json.loads(args.spec.read_text())
    a = int(spec["img_idx"])
    cams = cameras(spec)
    mz = np.load(args.masks / "masks.npz")
    vis_in = input_visible_masks(spec)
    seen = sorted({int(k.split("_")[0][1:]) for k in mz.files} - {a})
    if args.fit_frames == "auto":
        held = seen[1::3]
        fit_frames = [a] + [b for b in seen if b not in held]
    else:
        fit_frames = [a] + [int(x) for x in args.fit_frames.split(",")]
        held = [b for b in seen if b not in fit_frames]
    targets = {}  # (frame, object index) -> half-res mask
    for i, o in enumerate(spec["objects"]):
        targets[(a, i)] = down(vis_in[o["iter"]])
        for b in fit_frames[1:]:
            k = f"f{b}_{o['iter']}"
            if k in mz.files:
                targets[(b, i)] = down(mz[k])
    sc = Scene(spec)
    rng = np.random.default_rng(args.seed)
    rep = {"fit_frames": fit_frames, "heldout_frames": held, "frames_with_masks": seen, "input_frame": a, "params": "translation xyz, log-scale, yaw (world z)",
           "objective": "mean(1 - IoU) over fit frames + W_PEN * overlap (fractions of collider-surface points inside other objects' colliders)",
           "w_pen": W_PEN, "pen_tol_m": PEN_TOL,
           "cem": {"samples": SAMPLES, "iters": ITERS, "elite": ELITE, "rounds": ROUNDS,
                   "sigma_t_m": SIG_T, "sigma_logscale": SIG_LOGS, "sigma_yaw_deg": float(np.degrees(SIG_YAW))},
           "objects": {}}

    def score(i, pose=None, parts=False):
        fr = [b for b in fit_frames if (b, i) in targets]
        sil = float(np.mean([1 - iou(sc.labels(cams[b], (i, pose) if pose else None) == i, targets[(b, i)]) for b in fr]))
        pen = sc.penetration(i, pose)
        return (sil, pen) if parts else sil + W_PEN * pen

    start = [tuple(p) for p in sc.pose]
    for i, o in enumerate(spec["objects"]):
        fr = [b for b in fit_frames if (b, i) in targets]
        sil, pen = score(i, parts=True)
        rep["objects"][f"o{i}"] = {"label": o["label"], "iter": o["iter"], "frames": fr, "collider": sc.col[i][3],
                                   "score_before": round(1 - sil, 4), "overlap_before": round(pen, 4)}
    for rnd in range(ROUNDS):
        for i, o in enumerate(spec["objects"]):
            fr = rep["objects"][f"o{i}"]["frames"]
            if len(fr) < MIN_FRAMES:
                rep["objects"][f"o{i}"]["kept"] = f"masks in {len(fr)} fit frame(s) < {MIN_FRAMES}; pose kept"
                continue
            R0, t0, s0 = sc.pose[i]
            c0 = sc.world_pts(i).mean(0)  # scale and yaw about the object's current centre
            mu, sig = np.zeros(5), np.array([SIG_T] * 3 + [SIG_LOGS, SIG_YAW])
            best = (score(i), np.zeros(5))

            def pose_of(x):
                Ry = R.from_euler("z", x[4]).as_matrix()
                s = np.exp(x[3])
                # point p -> Ry @ (s*(p - c0)) + c0 + dt ; in (R, t, scale) form:
                return Ry @ R0, Ry @ (s * (t0 - c0)) + c0 + x[:3], s0 * s

            for _ in range(ITERS):
                X = mu + sig * rng.standard_normal((SAMPLES, 5))
                X[0] = mu
                f = np.array([score(i, pose_of(x)) for x in X])
                el = X[np.argsort(f)[:ELITE]]
                if f.min() < best[0]:
                    best = (float(f.min()), X[np.argmin(f)].copy())
                mu, sig = el.mean(0), np.maximum(el.std(0), [0.002] * 3 + [0.005, np.radians(0.5)])
            sc.pose[i] = pose_of(best[1])
            print(f"round {rnd} o{i} {o['label']}: objective {best[0]:.3f}", flush=True)
    for i, o in enumerate(spec["objects"]):
        r = rep["objects"][f"o{i}"]
        Rm, t, s = sc.pose[i]
        R0, t0, s0 = start[i]
        k = s / s0
        sil, pen = score(i, parts=True)
        r.update(score_after=round(1 - sil, 4), overlap_after=round(pen, 4), scale_change=round(k, 4),
                 translation_m=np.round(t - t0, 4).tolist(),
                 centre_shift_m=round(float(np.linalg.norm(sc.world_pts(i).mean(0) - sc.world_pts(i, start[i]).mean(0))), 4),
                 yaw_change_deg=round(float(np.degrees(R.from_matrix(Rm @ R0.T).magnitude())), 2))
        o["init_pos"], o["init_quat_wxyz"] = t.tolist(), (lambda q: [q[3], q[0], q[1], q[2]])(R.from_matrix(Rm).as_quat().tolist())
        o["inertial_pos"] = (k * np.asarray(o["inertial_pos"])).tolist()
        o["mass"] = o["mass"] * k ** 3
        o["diaginertia"] = (np.asarray(o["diaginertia"]) * k ** 5).tolist()
        o["visual_scale"] = s
        for hh in o["hulls"]:
            hh["scale"] = (np.asarray(hh["scale"]) * k).tolist()
        print(o["label"], r, flush=True)
    spec["multiview_fit"] = {"probe": "w2_multiview_fit.py", "fit_frames": fit_frames}
    (args.out / "scene_spec.json").write_text(json.dumps(spec, indent=1))
    (args.out / "mv_fit.json").write_text(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
