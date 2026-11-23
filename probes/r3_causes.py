"""R3 step 2: why did each object move? Label every object from its starting state plus an "alone" ablation.

For each object: settle it ALONE in the environment (same PHYS, same 2 s, raw variant, other objects removed) and
compare with the full-scene settle already on disk (<run>/raw/settle.json).

Labels (first matching rule; thresholds below):
  stayed            moved <= 2 cm in the full scene
  pushed out        started inside something: initial penetration > PEN_MM with another object or a support
                    (object = "inside another object" -> better collision shapes / placement;
                     support = "inside the counter/wall" -> better depth / pose)
  dropped           no initial contact and lowest point > GAP_MM above z=0 (floating) -> better depth
  fell over         none of the above and rotation > ROT_DEG (nothing to lean on) -> environment
  slid              none of the above
The label follows what the object starts inside (support first). The alone run is context: for an object stacked on
others (lowest point > 2 cm above the counter) it also removes its supports, so it is not informative there.
MuJoCo only.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import r1_settle as r1  # noqa: E402

PEN_MM, GAP_MM, ROT_DEG = 5.0, 5.0, 30.0


def label(row):
    if not row["moved_gt_2cm"]:
        return "stayed", None
    pen = {k: v * 1000 for k, v in row["init_penetration_m"].items() if v * 1000 > PEN_MM}
    objs = {k: round(v, 1) for k, v in pen.items() if k.startswith("o") and k[1:].isdigit()}
    sups = {k: round(v, 1) for k, v in pen.items() if k not in objs}
    if objs or sups:
        what = []
        if sups:
            what.append("inside support " + ", ".join(f"{k} {v} mm" for k, v in sups.items()))
        if objs:
            what.append("inside object " + ", ".join(f"{k} {v} mm" for k, v in objs.items()))
        return "pushed out", "; ".join(what)
    if not row["init_penetration_m"] and row["init_lowest_point_z_m"] * 1000 > GAP_MM:
        return "dropped", f"floating {row['init_lowest_point_z_m'] * 1000:.1f} mm above z=0"
    if row["rotation_after_settle_deg"] > ROT_DEG:
        return "fell over", f"{row['rotation_after_settle_deg']:.0f} deg"
    return "slid", None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, type=Path, help="dir with scene_spec.json and raw/settle.json")
    args = ap.parse_args()
    spec = json.loads((args.run / "scene_spec.json").read_text())
    full = json.loads((args.run / "raw" / "settle.json").read_text())
    W, H = 448 * r1.UP, 252 * r1.UP
    rows = []
    for i, (o, fr) in enumerate(zip(spec["objects"], full["objects"])):
        alone = r1.run({**spec, "objects": [o]}, "raw", args.run / "alone" / f"o{i}", W, H, record=False)["objects"][0]
        lab, why = label(fr)
        stacked = fr["init_lowest_point_z_m"] > 0.02  # rests on other objects, not on a fitted surface
        if lab == "pushed out" and why.startswith("inside support"):
            fix = "starts inside the environment (counter/wall): depth / object pose"
        elif lab == "pushed out":
            fix = "starts inside another object: collision shapes (CoACD hulls fill cavities) / placement"
        else:
            fix = {"dropped": "depth (it was floating)", "fell over": "environment (nothing to lean on)",
                   "stayed": "-", "slid": "friction / support tilt"}[lab]
        rows.append({"object": f"o{i}", "label": o["label"], "full_scene": {
            "displacement_cm": round(fr["displacement_after_settle_m"] * 100, 1),
            "rotation_deg": round(fr["rotation_after_settle_deg"], 0)},
            "alone": {"displacement_cm": round(alone["displacement_after_settle_m"] * 100, 1),
                      "rotation_deg": round(alone["rotation_after_settle_deg"], 0),
                      "init_penetration_mm": {k: round(v * 1000, 1) for k, v in alone["init_penetration_m"].items()}},
            "stacked_on_objects": bool(stacked),
            "alone_note": "removes its supporting objects too, so not informative" if stacked else None,
            "cause": lab, "detail": why, "points_to": fix})
    out = {"thresholds": {"pen_mm": PEN_MM, "gap_mm": GAP_MM, "rot_deg": ROT_DEG, "moved_m": r1.MOVED_M},
           "rows": rows}
    (args.run / "causes.json").write_text(json.dumps(out, indent=1))
    for r in rows:
        print(f'{r["label"]:28s} full {r["full_scene"]["displacement_cm"]:5.1f} cm | alone {r["alone"]["displacement_cm"]:5.1f} cm '
              f'| {r["cause"]:10s} | {r["detail"] or ""} | -> {r["points_to"]}')


if __name__ == "__main__":
    main()
