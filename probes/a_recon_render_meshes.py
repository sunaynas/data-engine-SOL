"""Task A: render stage-8 posed meshes through the real camera of the reconstruction frame, next to that frame.

Pose convention from stage 10 (10_compile_scene.py:100): v_cam = scale * v @ R.T + t, with R, t, scale from
s8_pose/info/<iter>.json["z_up"], in the DA3 camera frame of s3_ground.img_idx. Also writes per-object metrics.
Run in the simfoundry env.
"""
import argparse
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("PYOPENGL_PLATFORM", "egl")
import numpy as np
import pyrender
import trimesh
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).parent))
from run_manifest import metric

UPSCALE = 3  # DA3 intrinsics are at 448x252


def posed(scene_dir, name):
    mesh = trimesh.load(scene_dir / f"s8_pose/canonical_mesh/{name}.glb", force="mesh")
    pose = json.loads((scene_dir / f"s8_pose/info/{name}.json").read_text())["z_up"]
    verts = np.asarray(pose["scale"]) * mesh.vertices @ np.asarray(pose["rot"]).T + np.asarray(pose["trans"])
    mesh.vertices = verts
    return mesh


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene-dir", required=True, type=Path)
    ap.add_argument("--img-idx", type=int, default=2)
    ap.add_argument("--frame", required=True)
    ap.add_argument("--labels", required=True, help="JSON: iter name -> label as seen in masked_object images")
    ap.add_argument("--out", required=True)
    ap.add_argument("--run-dir", required=True)
    args = ap.parse_args()
    labels = json.loads(args.labels)
    K = np.load(args.scene_dir / "s2_da/da/exports/npz/results.npz")["intrinsics"][args.img_idx] * UPSCALE
    W, H = 448 * UPSCALE, 252 * UPSCALE
    frame = np.array(Image.open(args.frame).convert("RGB").resize((W, H)))

    scene = pyrender.Scene(bg_color=[0, 0, 0, 0], ambient_light=[0.9, 0.9, 0.9])
    flip = np.diag([1.0, -1.0, -1.0, 1.0])  # OpenCV camera -> OpenGL camera
    scene.add(pyrender.IntrinsicsCamera(K[0, 0], K[1, 1], K[0, 2], K[1, 2], znear=0.01, zfar=20), pose=flip)
    rows = []
    for name in sorted(labels):
        mesh = posed(args.scene_dir, name)
        scene.add(pyrender.Mesh.from_trimesh(mesh, smooth=False))
        pc = trimesh.load(args.scene_dir / f"s8_pose/pc/{name}.ply").vertices
        sampled = mesh.sample(20000)
        d_pc_to_mesh = cKDTree(sampled).query(pc)[0]
        obb = sorted(mesh.bounding_box_oriented.primitive.extents.tolist(), reverse=True)
        row = {"iter": name, "label": labels[name], "obb_extents_m_sorted": [round(x, 3) for x in obb],
               "median_dist_depth_points_to_mesh_m": round(float(np.median(d_pc_to_mesh)), 4),
               "p90_dist_depth_points_to_mesh_m": round(float(np.percentile(d_pc_to_mesh, 90)), 4),
               "n_depth_points": len(pc), "faces": len(mesh.faces), "watertight": bool(mesh.is_watertight)}
        rows.append(row)
        print(row)
        for key in ("obb_extents_m_sorted", "median_dist_depth_points_to_mesh_m", "p90_dist_depth_points_to_mesh_m"):
            metric(args.run_dir, "A.mesh", f"{name}:{labels[name]}", key, row[key])
    color, depth = pyrender.OffscreenRenderer(W, H).render(scene, flags=pyrender.RenderFlags.RGBA)
    color = color[..., :3]
    hit = depth > 0
    only = np.full_like(frame, 255)
    only[hit] = color[hit]
    over = frame.copy()
    over[hit] = (0.25 * frame[hit] + 0.75 * color[hit]).astype(np.uint8)

    sheet = Image.new("RGB", (W * 3, H), "white")
    font = ImageFont.load_default(size=26)
    for i, (img, title) in enumerate([(frame, "real frame (source 1096)"), (only, "posed meshes, same camera"), (over, "overlay")]):
        p = Image.fromarray(img)
        ImageDraw.Draw(p).text((10, 8), title, fill="yellow", stroke_width=2, stroke_fill="black", font=font)
        sheet.paste(p, (i * W, 0))
    sheet.save(args.out)
    (Path(args.run_dir) / "mesh_metrics.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
