"""A4: Qwen3-VL-8B (SimFoundry's local wrapper, greedy decoding, $0) estimates mass and friction of the moved object.

PROMPT is fixed before any answer was seen and is the same for every object; one call per (image, object name).
Input: the scene's stage-5 frame (s5_scene/source_padded_resized.png; A5: frame 0 of the calibrated camera), cropped around each object's stage-5 mask
(PAD); label = the object's stage-5 name. The answer is parsed as JSON; an unparsable answer is recorded with
"parsed": false (never dropped). Run in the simfoundry env. Writes <out>/<scene>.json.
"""
import argparse
import json
import re
from pathlib import Path

PROMPT = (
    "This image is a crop around one object, labelled \"{name}\". Estimate its physical properties for a physics "
    "simulator: what it is mostly made of, the sliding friction coefficient between its surface and the rubber "
    "finger pads of a robot gripper, and its mass in kilograms. Give one number for each, not a range. "
    'Answer only as JSON: {{"material": string, "sliding_friction": number, "mass_kg": number, "reason": string}}'
)
PAD = 0.2  # crop = the object's stage-5 mask box in the input frame, grown by 20% of its size on each side


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene-dir", required=True, type=Path, help="SimFoundry Data/<scene>; objects = stage-5 iterations")
    ap.add_argument("--only", default=None, help="comma-separated labels to ask about (default: every object)")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    from simfoundry.models.vlm import QWEN3VL_REPO, _qwen3vl_generate
    from PIL import Image
    import numpy as np
    s5 = a.scene_dir / "s5_scene"
    a.image = s5 / "source_padded_resized.png"  # stage 5's padded + resized frame: same pixel grid as its masks
    im = Image.open(a.image).convert("RGB")
    W, H = im.size
    crops = {}
    for it in sorted(s5.glob("obj_cat_list/iter_*.json"), key=lambda q: int(q.stem.split("_")[1])):
        name = json.loads(it.read_text())["removed_obj_phrase"]
        al = np.asarray(Image.open(s5 / "removal_mask" / f"{it.stem}.png")) > 0
        assert al.shape == (H, W), (al.shape, H, W)
        ys, xs = np.nonzero(al)
        if name in crops or not len(xs):
            continue
        if a.only is None or name in a.only.split(","):
            crops[name] = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
    cdir = a.out.with_suffix("")
    cdir.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, (x0, y0, x1, y1) in crops.items():
        dx, dy = PAD * (x1 - x0), PAD * (y1 - y0)
        box = [max(0, int(x0 - dx)), max(0, int(y0 - dy)), min(W, int(x1 + dx)), min(H, int(y1 + dy))]
        cp = cdir / f"{name.replace(' ', '_')}.png"
        im.crop(box).save(cp)
        p = PROMPT.format(name=name)
        text, n_in, n_out = _qwen3vl_generate(p, [str(cp)], 256)
        row = {"name": name, "crop_box": box, "prompt": p, "raw_text": text, "tokens_in": n_in, "tokens_out": n_out,
               "parsed": False}
        m = re.search(r"\{.*?\}", text, re.S)
        try:
            j = json.loads(m.group(0))
            row.update(material=str(j.get("material")), sliding_friction=float(j["sliding_friction"]),
                       mass_kg=float(j["mass_kg"]), reason=str(j.get("reason")), parsed=True)
        except Exception as e:  # noqa: BLE001 — recorded, not dropped
            row["parse_error"] = repr(e)
        rows.append(row)
        print(name, row.get("material"), row.get("sliding_friction"), row.get("mass_kg"), row["parsed"])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"model": QWEN3VL_REPO, "image": str(a.image), "rows": rows}, indent=1))


if __name__ == "__main__":
    main()
