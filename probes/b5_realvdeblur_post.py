"""B5 RealVDeblur post-processing (rule in report.md, Dec 18): rebuild a 1920x1080 frame 459 (native run: centre 1920x1072 from the
model, the 4 cut rows top and bottom from the original; fallback run: bicubic resize to 1920x1080), score sharpness with b5_deblur.sharp.
Usage: b5_realvdeblur_post.py <model_out_dir> <native|fallback> <out.png>"""
import sys, json
import numpy as np
from pathlib import Path
from PIL import Image
sys.path.insert(0, str(Path(__file__).parent)); from b5_deblur import sharp
d, mode, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
orig = Image.open("runs/b5/realvdeblur/in/frame_0459.png").convert("RGB")
m = Image.open(d / "frame_0459.png").convert("RGB")
if mode == "native":
    assert m.size == (1920, 1072), m.size
    a = np.asarray(orig).copy(); a[4:1076] = np.asarray(m); res = Image.fromarray(a)
else:
    res = m.resize((1920, 1080), Image.BICUBIC)
res.save(out)
rec = {"mode": mode, "model_out_size": m.size, "sharp_orig": round(sharp(orig), 1), "sharp_realvdeblur": round(sharp(res), 1)}
rec["gain"] = round(rec["sharp_realvdeblur"] / rec["sharp_orig"], 3); print(rec)
out.with_suffix(".json").write_text(json.dumps(rec, indent=1))
