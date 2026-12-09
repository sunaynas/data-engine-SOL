"""A5: SAM 3 masks on the stereo left frame 0 for d2c_stereo_spec.py (rule fixed before running).

Prompts: the instruction's moved object X, its container Y (per-episode inputs, as in A5's object list) and "table".
X and Y: the highest-scoring instance (confidence >= 0.3). Table: union of all instances. A prompt with no instance
is recorded as "none" (the episode's stereo conditions then cannot run and are counted, not dropped).
Writes <stereo_dir>/masks.npz (keys "object", "container", "table") and masks.json. Run in the simfoundry env.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stereo", required=True, type=Path, help="d2a dir (left_000.png)")
    ap.add_argument("--object", required=True)
    ap.add_argument("--container", required=True)
    ap.add_argument("--conf", type=float, default=0.3)
    a = ap.parse_args()
    from simfoundry.models.sam_v3_gmask import SAM3
    sam = SAM3(confidence_threshold=a.conf)
    img = Image.open(a.stereo / "left_000.png").convert("RGB")
    W, H = img.size
    out, log = {}, {}
    for key, p in (("object", a.object), ("container", a.container), ("table", "table")):
        m, bx, sc = sam.predict_segmentation(img, p)
        ms = [np.asarray(Image.fromarray(mm[0].astype(np.uint8) * 255).resize((W, H), Image.NEAREST)) > 127 for mm in m]
        rec = {"prompt": p, "n_instances": len(sc), "scores": [round(float(s), 3) for s in sc]}
        if not ms:
            rec["status"] = "none"
        elif key == "table":
            out[key] = np.any(ms, axis=0)
            rec["status"] = "ok"
        else:
            i = int(np.argmax(sc))
            out[key] = ms[i]
            rec.update(status="ok", score=round(float(sc[i]), 3))
        if key in out:
            rec["px"] = int(out[key].sum())
        log[key] = rec
        print(key, rec)
    np.savez_compressed(a.stereo / "masks.npz", **out)
    (a.stereo / "masks.json").write_text(json.dumps(log, indent=1))
    ov = np.asarray(img).astype(float)
    for key, col in (("object", (255, 0, 0)), ("container", (0, 255, 0)), ("table", (0, 0, 255))):
        if key in out:
            ov[out[key]] = 0.5 * ov[out[key]] + 0.5 * np.array(col)
    Image.fromarray(ov.astype(np.uint8)).save(a.stereo / "masks_overlay.png")


if __name__ == "__main__":
    main()
