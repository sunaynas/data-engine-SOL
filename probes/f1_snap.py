"""Fix 1A (Dec 4): snap each SimFoundry object to the frame depth inside its own SAM 3 mask.

The environment colliders (probes/r3_env_fit.py) are fitted to s4_frame/image_<idx>_pc_denoised.ply, the depth of the
ORIGINAL frame. SimFoundry's stage 8 fits each object to s5_scene/metric_depth/iter_<base>.npy instead, i.e. depth
re-estimated on the image after earlier objects were erased (8_match_object_poses.py:386). This probe re-fits every
object to the s4 cloud, so objects and surfaces come from one measurement.

Per object:
  mask   = s5_scene/removal_mask/iter_k.png (the SAM 3 mask stage 8 uses, 8_match_object_poses.py:390), mapped to
           448x252 the way stage 8 does (resize to the frame padded to the mask's aspect ratio, then unpad), minus the
           masks of objects removed before it (those pixels show the earlier object in the original frame), eroded 2 px.
  points = s4 cloud points (camera frame) whose projection with K_448x252 falls inside that mask.
  ICP    = d2c_stereo_spec.icp_scale_translation (scale + translation, trimmed 80%) between the points and the
           camera-facing half of the visual mesh at SimFoundry's pose, starting from the median-depth ratio about the
           camera centre. A second fit adds rotation (Umeyama similarity per iteration); it is kept only if its
           residual is lower (brief: "add rotation only if it lowers the residual").
Writes <out>/scene_spec.json (env supports kept from --env-spec), <out>/snap_fit.json, <out>/snap_masks_overlay.png.
Mesh/point work only (trimesh); MuJoCo runs in a separate process (robosuite #798).
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image
from scipy.ndimage import binary_erosion
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation as R

sys.path.insert(0, str(Path(__file__).parent))
from d2c_stereo_spec import icp_scale_translation  # noqa: E402

W0, H0 = 448, 252


def mask_to_frame(mask_padded):
    """stage 8's mapping: frame padded (black, centred) to the mask's aspect ratio, mask resized to it, then unpadded."""
    Hm, Wm = mask_padded.shape
    ratio = Wm / Hm
    if W0 / H0 > ratio:
        new_w, new_h = W0, int(W0 / ratio)
    else:
        new_w, new_h = int(H0 * ratio), H0
    dw, dh = new_w - W0, new_h - H0
    m = np.array(Image.fromarray(mask_padded).resize((new_w, new_h), Image.BILINEAR)) > 127
    t, l = dh // 2, dw // 2
    return m[t:t + H0, l:l + W0], (dw, dh)


def icp_similarity(P, M, iters=30, trim=0.8):
    """s, Rm, t minimising |P - (s Rm M + t)| over trimmed nearest neighbours (Umeyama each iteration)."""
    s, Rm, t = 1.0, np.eye(3), np.zeros(3)
    for _ in range(iters):
        Mt = s * M @ Rm.T + t
        dist, idx = cKDTree(Mt).query(P)
        keep = dist <= np.quantile(dist, trim)
        p, m = P[keep], M[idx[keep]]
        pc, mc = p.mean(0), m.mean(0)
        X, Y = m - mc, p - pc
        U, S, Vt = np.linalg.svd(Y.T @ X / len(p))
        D = np.diag([1, 1, np.sign(np.linalg.det(U @ Vt))])
        Rm = U @ D @ Vt
        s = float(np.trace(np.diag(S) @ D) / (X ** 2).sum(1).mean())
        t = pc - s * Rm @ mc
    dist, _ = cKDTree(s * M @ Rm.T + t).query(P)
    return s, Rm, t, float(np.sqrt(np.mean(np.minimum(dist, np.quantile(dist, trim)) ** 2)))


def q2R(q):
    w, x, y, z = q
    return R.from_quat([x, y, z, w]).as_matrix()


def R2q(Rm):
    x, y, z, w = R.from_matrix(Rm).as_quat()
    return [w, x, y, z]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-spec", required=True, type=Path, help="r3-env scene_spec.json (objects + fitted supports)")
    ap.add_argument("--no-rotation", action="store_true", help="scale + translation only")
    ap.add_argument("--min-pts", type=int, default=200, help="fewer depth points: pose kept, recorded as not snapped")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec = json.loads(args.env_spec.read_text())
    sd, idx = Path(spec["scene_dir"]), spec["img_idx"]
    c2w = np.asarray(spec["cam2world"])
    w2c = np.linalg.inv(c2w)
    K = np.asarray(spec["K_448x252"])
    Pc = np.asarray(trimesh.load(sd / f"s4_frame/image_{idx}_pc_denoised.ply").vertices)
    uvz = Pc @ K.T
    u = np.round(uvz[:, 0] / uvz[:, 2]).astype(int)
    v = np.round(uvz[:, 1] / uvz[:, 2]).astype(int)
    inside = (u >= 0) & (u < W0) & (v >= 0) & (v < H0) & (Pc[:, 2] > 0)
    fit = {"depth": f"s4_frame/image_{idx}_pc_denoised.ply", "n_points": int(len(Pc)), "objects": {}}

    raw = Image.open(sd / "s3_ground/raw_img.png").convert("RGB")
    assert raw.size == (W0, H0)
    over = np.asarray(raw).astype(float)
    cols = np.array([(230, 25, 75), (60, 180, 75), (0, 130, 200), (255, 225, 25)])
    earlier = np.zeros((H0, W0), bool)
    out = json.loads(json.dumps(spec))
    for i, o in enumerate(out["objects"]):
        mp = np.array(Image.open(sd / f"s5_scene/removal_mask/{o['iter']}.png").convert("L"))
        m_full, pad = mask_to_frame(mp)
        m_vis = m_full & ~earlier
        m_use = binary_erosion(m_vis, iterations=2)
        earlier |= m_full
        over[m_vis] = 0.45 * over[m_vis] + 0.55 * cols[i % 4]
        sel = inside.copy()
        sel[inside] = m_use[v[inside], u[inside]]
        P = Pc[sel]
        if len(P) < args.min_pts:
            fit["objects"][f"o{i}"] = {"label": o["label"], "iter": o["iter"], "n_depth_pts": int(len(P)),
                                       "mask_px_visible": int(m_vis.sum()), "snapped": False,
                                       "reason": f"fewer than {args.min_pts} depth points in its visible mask; pose kept"}
            print(fit["objects"][f"o{i}"])
            continue

        mesh = trimesh.load(o["visual"], force="mesh")
        vs = o.get("visual_scale", 1.0)
        pts, fidx = trimesh.sample.sample_surface(mesh, 20000, seed=0)
        pts = pts * vs
        nrm = mesh.face_normals[fidx]
        Rw, tw = q2R(o["init_quat_wxyz"]), np.asarray(o["init_pos"])
        Mc = (pts @ Rw.T + tw) @ w2c[:3, :3].T + w2c[:3, 3]
        Nc = nrm @ Rw.T @ w2c[:3, :3].T
        M = Mc[np.einsum("ij,ij->i", Nc, Mc) < 0]
        s0 = float(np.median(P[:, 2]) / np.median(M[:, 2]))
        # residual of the unmodified SimFoundry pose against the same points, for reference
        d_before, _ = cKDTree(M).query(P)
        rms_before = float(np.sqrt(np.mean(np.minimum(d_before, np.quantile(d_before, 0.8)) ** 2)))
        s_st, t_st, rms_st = icp_scale_translation(P, s0 * M)
        s_r, R_r, t_r, rms_r = icp_similarity(P, s0 * M)
        use_rot = (not args.no_rotation) and rms_r < rms_st
        if use_rot:
            s, Rc, t, rms = s_r, R_r, t_r, rms_r
        else:
            s, Rc, t, rms = s_st, np.eye(3), t_st, rms_st
        s_total = s * s0
        c_cam0 = w2c[:3, :3] @ tw + w2c[:3, 3]
        c_cam = s * Rc @ (s0 * c_cam0) + t
        R_cam = Rc @ w2c[:3, :3] @ Rw
        c_w = c2w[:3, :3] @ c_cam + c2w[:3, 3]
        R_w = c2w[:3, :3] @ R_cam
        rot_change = float(np.degrees(np.arccos(np.clip((np.trace(Rc) - 1) / 2, -1, 1))))
        o["init_pos"] = c_w.tolist()
        o["init_quat_wxyz"] = R2q(R_w)
        o["inertial_pos"] = (s_total * np.asarray(o["inertial_pos"])).tolist()
        o["mass"] = o["mass"] * s_total ** 3
        o["diaginertia"] = (np.asarray(o["diaginertia"]) * s_total ** 5).tolist()
        o["visual_scale"] = vs * s_total
        for h in o["hulls"]:
            h["scale"] = (np.asarray(h["scale"]) * s_total).tolist()
        fit["objects"][f"o{i}"] = {
            "label": o["label"], "iter": o["iter"], "mask_pad_dw_dh": list(pad),
            "mask_px_full": int(m_full.sum()), "mask_px_visible": int(m_vis.sum()), "mask_px_eroded": int(m_use.sum()),
            "n_depth_pts": int(len(P)), "n_mesh_pts_facing": int(len(M)),
            "rms_simfoundry_pose_m": round(rms_before, 4),
            "scale_init_depth_ratio": round(s0, 4),
            "icp_scale_translation": {"scale_total": round(s_st * s0, 4), "rms_m": round(rms_st, 4)},
            "icp_with_rotation": {"scale_total": round(s_r * s0, 4), "rms_m": round(rms_r, 4),
                                  "rotation_deg": round(float(np.degrees(np.arccos(np.clip((np.trace(R_r) - 1) / 2, -1, 1)))), 2)},
            "used": "with_rotation" if use_rot else "scale_translation",
            "scale_total": round(s_total, 4), "rms_m": round(rms, 4), "rotation_change_deg": round(rot_change, 2),
            "centre_shift_m": round(float(np.linalg.norm(c_w - tw)), 4),
            "centre_shift_world_m": np.round(c_w - tw, 4).tolist(),
            "depth_centroid_cam_m": np.round(P.mean(0), 4).tolist(),
        }
        print(fit["objects"][f"o{i}"])
    Image.fromarray(over.astype(np.uint8)).resize((W0 * 3, H0 * 3), Image.NEAREST).save(args.out / "snap_masks_overlay.png")
    out["snap"] = {"probe": "f1_snap.py", "rotation_allowed": not args.no_rotation}
    (args.out / "scene_spec.json").write_text(json.dumps(out, indent=1))
    (args.out / "snap_fit.json").write_text(json.dumps(fit, indent=1))


if __name__ == "__main__":
    main()
