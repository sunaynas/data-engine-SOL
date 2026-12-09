"""B2: a VLM picks each object's collision shape from a fixed menu; f5_proxies.py --choices builds it.

Rules (fixed 2026-12-08, before any answer was seen):
  inputs per object: (1) photo crop = the object's stage-5 mask (s5_scene/removal_mask/iter_k.png) box in stage 5's frame (s5_scene/source_padded_resized
  .png), grown 20% per side (as A4); (2) a render of its visual mesh (as placed in the scene, world z up): left = from
  30 deg above, right = straight down; flat grey shading; (3) its label. One call per object, greedy decoding.
  menu (PROMPT): solid | open_container_up | open_container_down | ring | thin_plate | several_parts.
  An unparsable answer or a name outside the menu is recorded as "invalid" and that object keeps the default collider.
  colliders built (f5_proxies.py): solid = convex hull; open_container_* = open tray, open side forced up / down;
  ring = 12 convex hulls in angular sectors about the smallest OBB axis; thin_plate = the OBB box; several_parts =
  SimFoundry's own CoACD hulls (stage 11, threshold 0.05, <= 32 hulls).
Modes: --mode prep (ie env, CPU): crops + renders into <out>/; --mode ask (simfoundry env, Qwen3-VL-8B, $0):
  <out>/choices.json.
"""
import argparse
import json
import re
from pathlib import Path

import numpy as np

MENU = ["solid", "open_container_up", "open_container_down", "ring", "thin_plate", "several_parts"]
PROMPT = (
    "You are choosing a collision shape for an object in a physics simulator. Image 1 is a photo crop of the object, "
    "labelled \"{name}\". Image 2 shows its reconstructed 3-D mesh (left: seen from the side and above; right: seen "
    "from directly above). Choose the ONE shape type that best matches the real object's geometry:\n"
    "solid: a compact object with no cavity and no hole; one convex shape fits it well\n"
    "open_container_up: a tray, bowl, pot, cup or basket with its open side facing up\n"
    "open_container_down: the same kind of container, but upside down (open side facing down)\n"
    "ring: an object with a hole all the way through it, such as a roll of tape\n"
    "thin_plate: a flat, thin object such as a plate, lid, board or book\n"
    "several_parts: an object with handles, legs, a spout or several distinct parts that one convex shape would fill in\n"
    'Answer only as JSON: {{"shape": "<one of: solid, open_container_up, open_container_down, ring, thin_plate, '
    'several_parts>", "reason": "<short>"}}'
)
PAD = 0.2


def q2R(q):
    from scipy.spatial.transform import Rotation as R
    w, x, y, z = q
    return R.from_quat([x, y, z, w]).as_matrix()


def prep(a):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import trimesh
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from PIL import Image
    spec = json.loads(a.spec.read_text())
    s5 = a.scene_dir / "s5_scene"
    im = Image.open(s5 / "source_padded_resized.png").convert("RGB")
    W, H = im.size
    rows = []
    for i, o in enumerate(spec["objects"]):
        key = f"o{i}"
        al = np.asarray(Image.open(s5 / "removal_mask" / f"{o['iter']}.png")) > 0
        assert al.shape == (H, W)
        ys, xs = np.nonzero(al)
        x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        dx, dy = PAD * (x1 - x0), PAD * (y1 - y0)
        box = [max(0, int(x0 - dx)), max(0, int(y0 - dy)), min(W, int(x1 + dx)), min(H, int(y1 + dy))]
        im.crop(box).save(a.out / f"{key}_crop.png")
        mesh = trimesh.load(o["visual"], force="mesh")
        mesh.apply_scale(o.get("visual_scale") or 1.0)
        v = mesh.vertices @ q2R(o["init_quat_wxyz"]).T
        f = mesh.faces
        if len(f) > 30000:
            f = f[np.random.default_rng(0).choice(len(f), 30000, replace=False)]
        tri = v[f]
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        fig = plt.figure(figsize=(8, 4), dpi=100)
        for j, (elev, azim) in enumerate([(30, -60), (90, -90)]):
            ax = fig.add_subplot(1, 2, j + 1, projection="3d")
            e, az = np.radians(elev), np.radians(azim)
            view = np.array([np.cos(e) * np.cos(az), np.cos(e) * np.sin(az), np.sin(e)])
            shade = 0.1 + 0.6 * np.abs(n @ view)
            pc = Poly3DCollection(tri, facecolors=np.repeat(shade[:, None], 3, 1), edgecolor="none")
            ax.add_collection3d(pc)
            c, r = v.mean(0), np.ptp(v, 0).max() / 2
            ax.set_xlim(c[0] - r, c[0] + r); ax.set_ylim(c[1] - r, c[1] + r); ax.set_zlim(c[2] - r, c[2] + r)
            ax.set_box_aspect((1, 1, 1)); ax.view_init(elev, azim); ax.set_axis_off()
        fig.savefig(a.out / f"{key}_mesh.png", bbox_inches="tight", facecolor="white")
        plt.close(fig)
        rim = np.asarray(Image.open(a.out / f"{key}_mesh.png").convert("L"))
        yy, xx = np.nonzero(rim < 250)
        Image.open(a.out / f"{key}_mesh.png").crop((max(0, xx.min() - 10), max(0, yy.min() - 10), xx.max() + 10,
                                                    yy.max() + 10)).save(a.out / f"{key}_mesh.png")
        rows.append({"key": key, "label": o["label"], "iter": o["iter"], "crop_box": box})
    (a.out / "prep.json").write_text(json.dumps({"spec": str(a.spec), "scene_dir": str(a.scene_dir), "objects": rows},
                                                indent=1))


def ask(a):
    from simfoundry.models.vlm import QWEN3VL_REPO, _qwen3vl_generate
    prep_ = json.loads((a.out / "prep.json").read_text())
    rows, choices = [], {}
    for r in prep_["objects"]:
        p = PROMPT.format(name=r["label"])
        text, n_in, n_out = _qwen3vl_generate(p, [str(a.out / f"{r['key']}_crop.png"), str(a.out / f"{r['key']}_mesh.png")],
                                              256)
        row = dict(r, raw_text=text, tokens_in=n_in, tokens_out=n_out, shape="invalid")
        m = re.search(r"\{.*?\}", text, re.S)
        try:
            j = json.loads(m.group(0))
            if j.get("shape") in MENU:
                row.update(shape=j["shape"], reason=j.get("reason"))
        except Exception as e:  # noqa: BLE001 — recorded as invalid, not dropped
            row["parse_error"] = repr(e)
        rows.append(row)
        if row["shape"] != "invalid":
            if r["label"] in choices and choices[r["label"]] != row["shape"]:
                row["label_conflict"] = choices[r["label"]]  # same label, different choice: first one is used
            else:
                choices[r["label"]] = row["shape"]
        print(r["key"], r["label"], row["shape"])
    (a.out / "choices.json").write_text(json.dumps({"model": QWEN3VL_REPO, "prompt": PROMPT, "menu": MENU,
                                                    "choices": choices, "objects": rows}, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["prep", "ask"], required=True)
    ap.add_argument("--spec", type=Path)
    ap.add_argument("--scene-dir", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    prep(a) if a.mode == "prep" else ask(a)


if __name__ == "__main__":
    main()
