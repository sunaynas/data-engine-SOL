"""S2(e): groundability of EPIC take/put nouns against RoboCasa, over ALL train segments.

Denominators (all reported):
  take segments  -> manipuland noun groundable?        (every take-family segment in EPIC_100_train.csv)
  put segments   -> target noun groundable?            (every put-family segment; most have no target noun)
  pairs (2-10 s) -> manipuland AND target groundable   (the Stage 0 candidates; gates corpus size)
Each against two category sets: the registries actually on disk, and the full declared list.
Writes data/probe/groundable_nouns.json. Reads data/robocasa_categories.json (no robocasa import).
"""
import ast
import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ie_metrics.definitions import (DEFAULT_TARGET_FIXTURE, DEFINITIONS_VERSION, ground_manipuland,  # noqa: E402
                                    ground_target)
from s2_pairs import ANN, load_pairs, verb_ids, TAKE_KEYS, PUT_KEYS  # noqa: E402

rc = json.loads(Path("data/robocasa_categories.json").read_text())
CATSETS = {
    "on_disk": {k for k, v in rc["categories"].items() if v["usable_with_default_env_registries"]},
    "full": set(rc["categories"]),
}
FIXTURES = set(rc["fixture_types"])
nc = pd.read_csv(ANN / "EPIC_100_noun_classes.csv").set_index("id")
key = nc["key"].to_dict()

tr = pd.read_csv(ANN / "EPIC_100_train.csv")
take_ids, put_ids = verb_ids(TAKE_KEYS), verb_ids(PUT_KEYS)
takes = tr[tr["verb_class"].isin(take_ids.values())]
puts = tr[tr["verb_class"].isin(put_ids.values())]
pairs, pair_stats, _, _ = load_pairs()


def put_target(noun_class, all_noun_classes):
    rest = [c for c in ast.literal_eval(all_noun_classes) if c != noun_class] if isinstance(all_noun_classes, str) \
        else [c for c in all_noun_classes if c != noun_class]
    return rest[0] if rest else None  # narration order: "put plate in cupboard" -> [plate, cupboard]


def rate(n, d):
    return {"n": int(n), "of": int(d), "rate": round(n / d, 4) if d else None}


out = {"definitions_version": DEFINITIONS_VERSION, "robocasa_sha": rc["robocasa_sha"],
       "category_set_sizes": {k: len(v) for k, v in CATSETS.items()},
       "segment_counts": {"take_segments": len(takes), "put_segments": len(puts), **pair_stats},
       "summary": {}, "manipuland_classes": {}, "target_classes": {}}

take_counts = takes["noun_class"].value_counts()
puts = puts.assign(target=[put_target(n, a) for n, a in zip(puts["noun_class"], puts["all_noun_classes"])])
tgt_counts = puts["target"].dropna().astype(int).value_counts()

for mode, cats in CATSETS.items():
    s = out["summary"].setdefault(mode, {})
    # manipulands
    g = {c: ground_manipuland(key[c], cats) for c in take_counts.index}
    ok = {c for c, (b, cat) in g.items() if cat}
    s["manipuland_per_class"] = rate(len(ok), len(g))
    s["manipuland_weighted_by_take_segments"] = rate(take_counts[list(ok)].sum(), take_counts.sum())
    s["manipuland_branch_weighted"] = {b: int(take_counts[[c for c, (bb, _) in g.items() if bb == b]].sum())
                                       for b in ("exact", "cousin", "discarded")}
    for c, (b, cat) in g.items():
        out["manipuland_classes"].setdefault(key[c], {"noun_class": int(c), "take_segments": int(take_counts[c])})[mode] = \
            {"branch": b, "category": cat}
    # targets
    gt = {c: ground_target(key[c], cats, FIXTURES) for c in tgt_counts.index}
    okt = {c for c, (b, _, _) in gt.items() if b != "discarded"}
    n_put, n_untargeted = len(puts), int(puts["target"].isna().sum())
    s["target_per_class"] = rate(len(okt), len(gt))
    s["target_weighted_strict"] = rate(tgt_counts[list(okt)].sum(), n_put)  # untargeted puts count as ungrounded
    s["target_weighted_default_counter"] = rate(tgt_counts[list(okt)].sum() + n_untargeted, n_put)
    s["target_weighted_labelled_only"] = rate(tgt_counts[list(okt)].sum(), n_put - n_untargeted)
    s["puts_without_target_noun"] = rate(n_untargeted, n_put)
    for c, (b, kind, name) in gt.items():
        out["target_classes"].setdefault(key[c], {"noun_class": int(c), "put_segments": int(tgt_counts[c])})[mode] = \
            {"branch": b, "kind": kind, "name": name}
    # pairs (script-level: one bad argument kills the clip)
    m_ok = pairs["noun_class"].isin(ok)
    t = [put_target(n, a) for n, a in zip(pairs["noun_class"], pairs["put_all_noun_classes"])]
    t_ok = pd.Series([x in okt for x in t])
    t_none = pd.Series([x is None for x in t])
    s["pair_manipuland_groundable"] = rate(m_ok.sum(), len(pairs))
    s["pair_script_groundable_strict"] = rate((m_ok & t_ok).sum(), len(pairs))
    s["pair_script_groundable_default_counter"] = rate((m_ok & (t_ok | t_none)).sum(), len(pairs))

out["default_target_fixture"] = DEFAULT_TARGET_FIXTURE
top_discarded = sorted(((v["take_segments"], k) for k, v in out["manipuland_classes"].items()
                        if v["on_disk"]["branch"] == "discarded"), reverse=True)[:25]
out["top_discarded_manipulands_on_disk"] = [{"key": k, "take_segments": n} for n, k in top_discarded]
gap = sorted(((v["take_segments"], k, v["full"]["category"]) for k, v in out["manipuland_classes"].items()
              if v["on_disk"]["branch"] == "discarded" and v["full"]["branch"] != "discarded"), reverse=True)
out["on_disk_vs_full_gap"] = [{"key": k, "take_segments": n, "full_category": c} for n, k, c in gap]

Path("data/probe").mkdir(parents=True, exist_ok=True)
Path("data/probe/groundable_nouns.json").write_text(json.dumps(out, indent=1))
print(json.dumps({"segment_counts": out["segment_counts"], "summary": out["summary"]}, indent=1))
print("top discarded (on disk):", [(d["key"], d["take_segments"]) for d in out["top_discarded_manipulands_on_disk"][:15]])
print("on-disk vs full gap:", [(d["key"], d["take_segments"], d["full_category"]) for d in out["on_disk_vs_full_gap"]])
