"""F2 (recon-fixes.md, rule fixed Dec 9): map instruction nouns to scene bodies by mask overlap, not by label.

SAM 3 (conf >= 0.3) on the scene's stage-5 frame (s5_scene/source_padded_resized.png); the highest-scoring instance per
noun; IoU with each body's stage-5 mask (s5_scene/removal_mask/<iter>.png; body o<i> = scene_spec objects[i]).
X = argmax IoU; Y = argmax over the remaining bodies. Best IoU < 0.1 or no instance -> the A5 string rule; neither ->
null. Run in the simfoundry env. Writes <out> (JSON).
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

MIN_IOU = 0.1


def string_rule(noun, labs, exclude=None):  # A5's rule (a5_chain.sh map())
    n = noun.lower()
    for i, l in enumerate(labs):
        if l == n and f"o{i}" != exclude:
            return f"o{i}"
    for i, l in enumerate(labs):
        if n.split()[-1] in l.split() and f"o{i}" != exclude:
            return f"o{i}"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene-dir", required=True, type=Path)
    ap.add_argument("--spec", required=True, type=Path, help="mono scene_spec.json (body order)")
    ap.add_argument("--x", required=True); ap.add_argument("--y", required=True)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    from simfoundry.models.sam_v3_gmask import SAM3
    s5 = a.scene_dir / "s5_scene"
    img = Image.open(s5 / "source_padded_resized.png").convert("RGB"); W, H = img.size
    objs = json.loads(a.spec.read_text())["objects"]
    labs = [o["label"].lower() for o in objs]
    bm = [np.asarray(Image.open(s5 / "removal_mask" / f"{o['iter']}.png")) > 0 for o in objs]
    sam = SAM3(confidence_threshold=0.3)
    res = {"rule": "recon-fixes.md F2", "labels": labs, "nouns": {}}
    taken = None
    for key, noun in (("X", a.x), ("Y", a.y)):
        m, _, sc = sam.predict_segmentation(img, noun)
        rec = {"noun": noun, "n_instances": len(sc), "scores": [round(float(s), 3) for s in sc]}
        body, how = None, None
        if len(sc):
            i = int(np.argmax(sc))
            mk = np.asarray(Image.fromarray(m[i][0].astype(np.uint8) * 255).resize((W, H), Image.NEAREST)) > 127
            ious = [float((mk & b).sum() / max(1, (mk | b).sum())) for b in bm]
            rec["iou_per_body"] = {f"o{j}": round(v, 3) for j, v in enumerate(ious)}
            order = [j for j in np.argsort(ious)[::-1] if f"o{j}" != taken]
            if order and ious[order[0]] >= MIN_IOU:
                body, how = f"o{order[0]}", "mask"
        if body is None:
            body = string_rule(noun, labs, exclude=taken)
            how = "string rule" if body else None
        rec.update(body=body, how=how)
        res["nouns"][key] = rec
        taken = body if key == "X" else taken
        print(key, rec)
    res["X"], res["Y"] = res["nouns"]["X"]["body"], res["nouns"]["Y"]["body"]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
