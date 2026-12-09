"""F3 (recon-fixes.md, rule fixed Dec 9): monocular scene scale from a known-size prior (no robot, no demo).

Per object of the mono scene: crop = its stage-5 mask box + 20 % (as A4) on s5_scene/source_padded_resized.png; one
Qwen3-VL-8B call (SimFoundry's local wrapper, greedy) with the fixed PROMPT; per-object scale = prior longest side /
max(obb_extents) of the reconstructed object. s_prior = median over parsed answers (unparsed recorded, not dropped).
Run in the simfoundry env. Writes <out> (JSON) and the crops next to it.
"""
import argparse
import json
import re
from pathlib import Path

PROMPT = (
    "This image is a crop around one object, labelled \"{name}\". How long is its longest side (or its diameter, if it "
    "is round), in centimetres? Give one number for a typical object of this kind as it looks here, not a range. "
    'Answer only as JSON: {{"longest_cm": number, "reason": string}}'
)
PAD = 0.2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene-dir", required=True, type=Path)
    ap.add_argument("--spec", required=True, type=Path, help="mono scene_spec.json")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    import numpy as np
    from PIL import Image
    from simfoundry.models.vlm import QWEN3VL_REPO, _qwen3vl_generate
    s5 = a.scene_dir / "s5_scene"
    im = Image.open(s5 / "source_padded_resized.png").convert("RGB"); W, H = im.size
    cdir = a.out.with_suffix(""); cdir.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, o in enumerate(json.loads(a.spec.read_text())["objects"]):
        al = np.asarray(Image.open(s5 / "removal_mask" / f"{o['iter']}.png")) > 0
        ys, xs = np.nonzero(al)
        recon = float(max(o["obb_extents"]))
        row = {"body": f"o{i}", "iter": o["iter"], "name": o["label"], "recon_longest_m": round(recon, 4), "parsed": False}
        if not len(xs):
            row["error"] = "empty mask"; rows.append(row); continue
        x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        dx, dy = PAD * (x1 - x0), PAD * (y1 - y0)
        box = [max(0, int(x0 - dx)), max(0, int(y0 - dy)), min(W, int(x1 + dx)), min(H, int(y1 + dy))]
        cp = cdir / f"o{i}_{o['label'].replace(' ', '_')}.png"; im.crop(box).save(cp)
        p = PROMPT.format(name=o["label"])
        text, n_in, n_out = _qwen3vl_generate(p, [str(cp)], 256)
        row.update(crop_box=box, prompt=p, raw_text=text, tokens_in=n_in, tokens_out=n_out)
        try:
            j = json.loads(re.search(r"\{.*?\}", text, re.S).group(0))
            cm = float(j["longest_cm"])
            row.update(longest_cm=cm, reason=str(j.get("reason")), scale=round(cm / 100 / recon, 4), parsed=True)
        except Exception as e:  # noqa: BLE001 — recorded, not dropped
            row["parse_error"] = repr(e)
        rows.append(row); print(row["body"], row["name"], row.get("longest_cm"), recon, row.get("scale"))
    sc = [r["scale"] for r in rows if r["parsed"]]
    res = {"rule": "recon-fixes.md F3", "model": QWEN3VL_REPO, "n_objects": len(rows), "n_parsed": len(sc),
           "s_prior": round(float(np.median(sc)), 4) if sc else None, "rows": rows}
    a.out.write_text(json.dumps(res, indent=1)); print("s_prior", res["s_prior"])


if __name__ == "__main__":
    main()
