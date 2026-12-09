"""A2 (CPU): per-object position error, split along the camera ray / sideways (image x) / vertical (image y).

e = p - p_ref (camera frame, OpenCV axes: x right, y down, z forward). r = p_ref / |p_ref|.
along = e . r (positive = farther than the reference); the rest, e - along*r, is split onto camera x and y made
orthogonal to r (sideways: + = right in the image; vertical: + = down in the image). All in cm.
Input: JSON {"objects": {name: {variant: [x, y, z] camera metres}}, "reference": variant}.
"""
import argparse
import json
from pathlib import Path

import numpy as np


def split(p, ref):
    p, ref = np.asarray(p, float), np.asarray(ref, float)
    r = ref / np.linalg.norm(ref)
    e = p - ref
    along = e @ r
    perp = e - along * r
    ex = np.array([1.0, 0, 0]) - r[0] * r
    ex /= np.linalg.norm(ex)
    ey = np.cross(r, ex)  # completes a right-handed (ex, ey, r): ey ~ +y (down)
    return {"along_cm": round(100 * along, 2), "sideways_cm": round(100 * perp @ ex, 2),
            "vertical_cm": round(100 * perp @ ey, 2), "total_cm": round(100 * np.linalg.norm(e), 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--positions", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    P = json.loads(a.positions.read_text())
    out = {"definition": __doc__, "references": P["references"], "rows": []}
    for ref in P["references"]:
        for name, var in P["objects"].items():
            for v, p in var.items():
                if v == ref:
                    continue
                out["rows"].append(dict(object=name, variant=v, reference=ref, **split(p, var[ref])))
    a.out.write_text(json.dumps(out, indent=1))
    for r in out["rows"]:
        print(r)


if __name__ == "__main__":
    main()
