"""Task B.5: second object score. Does the predicted object map to the same RoboCasa object as the true EPIC label?

Uses the frozen ie_metrics tables unchanged (ground_manipuland, noun_to_epic_class). Mapping, for both sides:
  noun -> EPIC class -> EPIC key -> ground_manipuland(key, categories); a predicted noun with no EPIC class is passed
  to ground_manipuland directly as a normalized string. Correct = true label grounds AND both give the same category.
A clip whose true label does not ground counts as a miss in the /45 number (never dropped); the groundable-only rate
is printed next to it. Not added to ie_metrics/definitions.py: it is probe-level until promoted, so DEFINITIONS_VERSION
stays 0.1.0. Reads files only.

Usage: python probes/b_robocasa_object_score.py <run_id> [<run_id> ...]
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ie_metrics.definitions import _norm, ground_manipuland, noun_to_epic_class  # noqa: E402

NOUN_CSV = ROOT / "data/epic/annotations/EPIC_100_noun_classes.csv"
KEY = {int(r["id"]): r["key"] for r in csv.DictReader(open(NOUN_CSV))}
RC = json.loads((ROOT / "data/robocasa_categories.json").read_text())
CATSETS = {"on_disk": {k for k, v in RC["categories"].items() if v["usable_with_default_env_registries"]},
           "full": set(RC["categories"])}


def pred_category(noun, cats):
    if not noun:
        return None
    cls = noun_to_epic_class(noun, NOUN_CSV)
    return ground_manipuland(KEY[cls] if cls is not None else _norm(noun), cats)[1]


def score_run(run_id):
    rows = [json.loads(line) for line in (ROOT / "runs" / run_id / "metrics.jsonl").read_text().splitlines()]
    out = {"run_id": run_id, "clips": len(rows), "strict_epic_class": [sum(r["object_arg_correct"] for r in rows), len(rows)]}
    detail = []
    for r in rows:
        d = {"unit_id": r["unit_id"], "pred_object": r["pred_object"], "gt_key": KEY[r["gt_object_class"]],
             "strict_correct": r["object_arg_correct"]}
        for name, cats in CATSETS.items():
            gt, pred = ground_manipuland(KEY[r["gt_object_class"]], cats)[1], pred_category(r["pred_object"], cats)
            d.update({f"gt_cat_{name}": gt, f"pred_cat_{name}": pred, f"robocasa_correct_{name}": gt is not None and gt == pred})
        detail.append(d)
    for name in CATSETS:
        hits = sum(d[f"robocasa_correct_{name}"] for d in detail)
        groundable = sum(d[f"gt_cat_{name}"] is not None for d in detail)
        out[f"robocasa_{name}"] = {"correct_of_all": [hits, len(rows)], "correct_of_groundable": [hits, groundable]}
    (ROOT / "runs" / run_id / "object_robocasa.jsonl").write_text("".join(json.dumps(d) + "\n" for d in detail))
    return out


if __name__ == "__main__":
    print(json.dumps([score_run(r) for r in sys.argv[1:]], indent=1))
