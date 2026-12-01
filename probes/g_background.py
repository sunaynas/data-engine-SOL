"""General pipeline, item 5: a visual-only background mesh for any SimFoundry scene (no per-scene settings).

Input: a scene_spec.json with fitted supports (probes/r3_env_fit.py) and its env_fit.json.
  vertices  one per pixel of the 448x252 frame, from s4_frame/image_<idx>_pc_raw.ply (one point per pixel, row-major,
            camera frame), mapped to world with cam2world.
  holes     pixels under any object (union of the stage-5 removal masks, mapped as stage 8 does, dilated HOLE_DILATE_PX):
            the camera ray is intersected with the fitted support planes (counter z = 0 and each accepted wall plane);
            the nearest hit in front of the camera is used. Rays that hit none keep the measured depth.
  faces     two triangles per pixel quad; a triangle is dropped where its depths differ by more than EDGE_RATIO
            (depth discontinuity, e.g. an object edge against the wall).
  texture   the frame, upsampled to the stage-5 image resolution; inside the holes, SimFoundry's final object-removed
            image (s5_scene/post_object_removal/<last iter>.png), cropped as stage 8 crops its masks.
  person    with --masks (r3_env_masks.py, key "hand"): hand/arm pixels are holes too (depth from the support planes);
            their colour is filled by OpenCV inpainting (Telea, radius INPAINT_R px), since SimFoundry only erases objects.
  physics   none: the geom is contype 0 / conaffinity 0. Contacts stay with the fitted supports, which are hidden
            in renders when a background is present (r1_settle.build_xml).
Writes <out>/background.obj, <out>/background.png, <out>/scene_spec.json (= input + "background"), background.json.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image
from scipy.ndimage import binary_dilation

W0, H0 = 448, 252
HOLE_DILATE_PX = 3
EDGE_RATIO = 1.05
INPAINT_R = 5


def frame_crop_box(Wm, Hm):
    """the frame's region inside a stage-5 padded image of size Wm x Hm (stage 8's padding: centred, black)."""
    ratio = Wm / Hm
    if W0 / H0 > ratio:
        new_w, new_h = W0, int(W0 / ratio)
    else:
        new_w, new_h = int(H0 * ratio), H0
    l, t = (new_w - W0) // 2, (new_h - H0) // 2
    sx, sy = Wm / new_w, Hm / new_h
    return (round(l * sx), round(t * sy), round((l + W0) * sx), round((t + H0) * sy))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--env-fit", required=True, type=Path)
    ap.add_argument("--masks", type=Path, help="env_masks.npz with a 'hand' mask (optional)")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec = json.loads(args.spec.read_text())
    fit = json.loads(args.env_fit.read_text())
    sd, idx = Path(spec["scene_dir"]), spec["img_idx"]
    c2w = np.asarray(spec["cam2world"])
    K = np.asarray(spec["K_448x252"])

    P = np.asarray(trimesh.load(sd / f"s4_frame/image_{idx}_pc_raw.ply").vertices)
    assert len(P) == W0 * H0, len(P)
    uvz = P @ K.T
    assert np.allclose(uvz[:, 0] / uvz[:, 2], np.tile(np.arange(W0), H0), atol=1e-2), "raw cloud is not pixel-ordered"

    # holes = union of every object's removal mask
    iters = sorted((sd / "s5_scene/removal_mask").glob("iter_*.png"), key=lambda p: int(p.stem.split("_")[1]))
    hole = np.zeros((H0, W0), bool)
    for f in iters:
        mp = Image.open(f).convert("L")
        x0, y0, x1, y1 = frame_crop_box(*mp.size)
        hole |= np.asarray(mp.crop((x0, y0, x1, y1)).resize((W0, H0), Image.BILINEAR)) > 127
    person = np.zeros((H0, W0), bool)
    if args.masks:
        mz = np.load(args.masks)
        if "hand" in mz.files:
            person = np.asarray(Image.fromarray(mz["hand"].astype(np.uint8) * 255).resize((W0, H0), Image.BILINEAR)) > 127
            person = binary_dilation(person, iterations=HOLE_DILATE_PX)
    hole = binary_dilation(hole, iterations=HOLE_DILATE_PX) | person

    # rays (camera frame) and support planes (world -> camera)
    uu, vv = np.meshgrid(np.arange(W0), np.arange(H0))
    rays = np.c_[uu.ravel(), vv.ravel(), np.ones(W0 * H0)] @ np.linalg.inv(K).T
    planes = [(np.array([0, 0, 1.0]), 0.0, "counter z=0")]
    planes += [(np.asarray(w["normal"]), float(w["plane_d"]), f"wall{i}") for i, w in enumerate(fit.get("walls", []))
               if not w.get("rejected")]
    Rcw, tcw = c2w[:3, :3], c2w[:3, 3]
    best_t = np.full(W0 * H0, np.inf)
    for n, dd, _ in planes:  # world plane n.x + d = 0; x = Rcw (t ray) + tcw
        nc = Rcw.T @ n
        denom = rays @ nc
        with np.errstate(divide="ignore", invalid="ignore"):
            tt = -(n @ tcw + dd) / denom
        ok = np.isfinite(tt) & (tt > 0.05)
        best_t = np.where(ok & (tt < best_t), tt, best_t)
    hv = hole.ravel()
    filled = hv & np.isfinite(best_t)
    Pc = P.copy()
    Pc[filled] = rays[filled] * best_t[filled, None]
    Pw = Pc @ Rcw.T + tcw

    # faces, dropping depth discontinuities
    z = Pc[:, 2]
    ids = np.arange(W0 * H0).reshape(H0, W0)
    a, b, c, d = ids[:-1, :-1].ravel(), ids[:-1, 1:].ravel(), ids[1:, :-1].ravel(), ids[1:, 1:].ravel()
    F = np.r_[np.c_[a, c, b], np.c_[b, c, d]]
    zf = z[F]
    keep = (zf.min(1) > 0) & (zf.max(1) / np.maximum(zf.min(1), 1e-6) <= EDGE_RATIO)
    F = F[keep]

    # texture: frame upsampled to the stage-5 crop size; object-removed image inside the holes
    last = Image.open(sd / f"s5_scene/post_object_removal/{iters[-1].name}").convert("RGB")
    box = frame_crop_box(*last.size)
    inp = last.crop(box)
    Wt, Ht = inp.size
    raw = Image.open(sd / "s3_ground/raw_img.png").convert("RGB").resize((Wt, Ht), Image.BICUBIC)
    hole_t = np.asarray(Image.fromarray(hole.astype(np.uint8) * 255).resize((Wt, Ht), Image.NEAREST)) > 127
    tex = np.where(hole_t[..., None], np.asarray(inp), np.asarray(raw)).astype(np.uint8)
    if person.any():
        import cv2
        person_t = np.asarray(Image.fromarray(person.astype(np.uint8) * 255).resize((Wt, Ht), Image.NEAREST))
        tex = cv2.inpaint(tex, person_t, INPAINT_R, cv2.INPAINT_TELEA)
    Image.fromarray(tex.astype(np.uint8)).save(args.out / "background.png")

    # OBJ with per-vertex texcoords at pixel centres (v measured from the bottom, OBJ convention)
    vt = np.c_[(uu.ravel() + 0.5) / W0, 1 - (vv.ravel() + 0.5) / H0]
    with open(args.out / "background.obj", "w") as fh:
        fh.write("".join(f"v {x:.5f} {y:.5f} {zz:.5f}\n" for x, y, zz in Pw))
        fh.write("".join(f"vt {s:.5f} {t:.5f}\n" for s, t in vt))
        fh.write("".join(f"f {i + 1}/{i + 1} {j + 1}/{j + 1} {k + 1}/{k + 1}\n" for i, j, k in F))

    spec["background"] = {"obj": str((args.out / "background.obj").resolve()),
                          "texture": str((args.out / "background.png").resolve()), "probe": "g_background.py"}
    (args.out / "scene_spec.json").write_text(json.dumps(spec, indent=1))
    rep = {"n_vertices": int(len(Pw)), "n_faces": int(len(F)), "faces_dropped_discontinuity": int((~keep).sum()),
           "hole_px": int(hv.sum()), "person_px": int(person.sum()), "hole_px_filled_from_planes": int(filled.sum()),
           "planes": [p[2] for p in planes], "texture_wh": [Wt, Ht], "hole_dilate_px": HOLE_DILATE_PX,
           "edge_ratio": EDGE_RATIO, "removed_image": f"s5_scene/post_object_removal/{iters[-1].name}"}
    (args.out / "background.json").write_text(json.dumps(rep, indent=1))
    print(rep)


if __name__ == "__main__":
    main()
