"""F9 input: SAM 3 masks of the real robot ("robot arm" + "robot gripper", union, conf 0.3) on the DROID mono frame
at given steps (recon-fixes.md F9 rule, Dec 10). Run in the simfoundry env (GPU). Writes <out>/robot_<step>.png + .json."""
import argparse, json
from pathlib import Path
import imageio, numpy as np
from PIL import Image
ap = argparse.ArgumentParser(); ap.add_argument("--episode-dir", type=Path, required=True); ap.add_argument("--serial", required=True)
ap.add_argument("--steps", required=True); ap.add_argument("--out", type=Path, required=True); a = ap.parse_args()
a.out.mkdir(parents=True, exist_ok=True)
from simfoundry.models.sam_v3_gmask import SAM3
sam = SAM3(confidence_threshold=0.3)
rd = imageio.get_reader(a.episode_dir / "recordings/MP4" / f"{a.serial}.mp4", "ffmpeg")
for k in [int(s) for s in a.steps.split(",")]:
    img = Image.fromarray(rd.get_data(k)).convert("RGB"); W, H = img.size; img.save(a.out / f"frame_{k}.png")
    U = np.zeros((H, W), bool); log = {}
    for p in ("robot arm", "robot gripper"):
        m, bx, sc = sam.predict_segmentation(img, p)
        for mm in m:
            U |= np.asarray(Image.fromarray(mm[0].astype(np.uint8) * 255).resize((W, H), Image.NEAREST)) > 127
        log[p] = {"n": len(m), "scores": [round(float(s), 3) for s in np.ravel(sc)] if sc is not None else []}
    Image.fromarray(U.astype(np.uint8) * 255).save(a.out / f"robot_{k}.png")
    log["px"] = int(U.sum()); (a.out / f"robot_{k}.json").write_text(json.dumps(log)); print(k, log)
