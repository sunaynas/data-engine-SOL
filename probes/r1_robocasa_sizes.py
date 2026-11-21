"""Task R1/R2: sizes of RoboCasa instances per category, as RoboCasa spawns them.

For every model.xml of a category's registries, build robocasa's MJCFObject with that category's
get_mjcf_kwargs() (category scale included) and read .size (full extents of the object's reg_bbox geom, m).
No simulator stepping, no trimesh. Writes <out>/robocasa_sizes.json.
"""
import argparse
import json
import os
from pathlib import Path

from robocasa.models.objects.kitchen_object_utils import OBJ_CATEGORIES
from robocasa.models.objects.objects import MJCFObject


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--categories", nargs="+", required=True)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    res = {}
    for cat in args.categories:
        if cat not in OBJ_CATEGORIES:
            res[cat] = {"error": "not a RoboCasa category"}
            continue
        rows = []
        for reg, oc in OBJ_CATEGORIES[cat].items():
            for i, path in enumerate(oc.mjcf_paths):
                kw = oc.get_mjcf_kwargs()
                try:
                    obj = MJCFObject(name=f"{cat}_{i}", mjcf_path=path, **kw)
                    rows.append({"registry": reg, "model": Path(path).parent.name, "path": path,
                                 "scale": kw["scale"], "density": kw["density"], "friction": list(kw["friction"]),
                                 "size_m": [round(float(x), 4) for x in obj.size]})
                except Exception as e:  # count, never drop
                    rows.append({"registry": reg, "model": Path(path).parent.name, "path": path, "error": repr(e)})
        res[cat] = rows
        print(cat, len(rows))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
