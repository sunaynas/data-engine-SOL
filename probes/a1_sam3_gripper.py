"""A1 (part 3, GPU): SAM 3 masks of the real gripper and arm in every frame of a DROID episode (calibrated camera).

Prompts (fixed): "robot gripper", "robot arm". SAM3 wrapper from SimFoundry (simfoundry.models.sam_v3_gmask.SAM3,
predict_segmentation(pil, text) -> masks, boxes, scores), as in w1_track_masks.py; confidence 0.3.
Instance choice (fixed before looking at results): among the returned instances, the one with the largest overlap with
the sim robot's silhouette dilated by 40 px (at 640x360; theta 0 render from a1_render_gripper.py), i.e. the hint only
picks which instance is the robot's, the mask itself comes from the image. No overlap -> "none" (counted).
Masks saved at the render resolution (640x360). Run in the simfoundry env.
"""
import argparse
import json
from pathlib import Path

import imageio
import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation

PROMPTS = {"gripper": "robot gripper", "arm": "robot arm"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode-dir", type=Path, required=True)
    ap.add_argument("--render", type=Path, required=True, help="<lab>_render.npz from a1_render_gripper.py")
    ap.add_argument("--conf", type=float, default=0.3)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    meta = json.loads(next(a.episode_dir.glob("metadata_*.json")).read_text())
    rj = json.loads(a.render.with_suffix(".json").read_text())
    z = np.load(a.render)
    T, n, H, W = z["shape"]
    i0 = int(np.argmin(np.abs(z["thetas"])))
    simg = np.unpackbits(z["grip"][:, i0], axis=-1)[..., :W].astype(bool)
    sima = np.unpackbits(z["arm"], axis=-1)[..., :W].astype(bool)
    reader = imageio.get_reader(a.episode_dir / "recordings/MP4" / f"{rj['serial']}.mp4", "ffmpeg")
    nf = reader.count_frames()
    from simfoundry.models.sam_v3_gmask import SAM3
    sam = SAM3(confidence_threshold=a.conf)
    out = {k: np.zeros((T, H, W), bool) for k in PROMPTS}
    log = {"uuid": meta["uuid"], "prompts": PROMPTS, "conf": a.conf, "steps": []}
    st = np.ones((3, 3), bool)
    for k in range(T):
        img = Image.fromarray(reader.get_data(min(k, nf - 1)))
        rec = {"step": k}
        hint = binary_dilation(simg[k] | sima[k], st, iterations=40)
        for key, p in PROMPTS.items():
            m, bx, sc = sam.predict_segmentation(img, p)
            best, bo = None, 0
            for mm, s in zip(m, sc):
                ms = np.asarray(Image.fromarray(mm[0].astype(np.uint8) * 255).resize((W, H), Image.NEAREST)) > 127
                ov = int((ms & hint).sum())
                if ov > bo:
                    best, bo, bs = ms, ov, float(s)
            if best is None:
                rec[key] = {"status": "none", "n_instances": len(sc)}
            else:
                out[key][k] = best
                rec[key] = {"status": "ok", "n_instances": len(sc), "score": round(bs, 3), "px": int(best.sum())}
        log["steps"].append(rec)
        if k % 20 == 0:
            print(k, rec, flush=True)
    np.savez_compressed(a.out / f"{a.episode_dir.name}_sam3.npz", **{k: np.packbits(v, axis=-1) for k, v in out.items()},
                        shape=[T, H, W])
    (a.out / f"{a.episode_dir.name}_sam3.json").write_text(json.dumps(log, indent=1))


if __name__ == "__main__":
    main()
