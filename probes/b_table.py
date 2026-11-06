"""Task B: comparison table and distortion checks from files on disk; run after the extractions. No GPU, no API.

Usage: python probes/b_table.py > runs/s2-probe-constrained-numbers.md
"""
import json
from pathlib import Path

import b_robocasa_object_score as rc

ROOT = Path(__file__).resolve().parents[1]
RUNS = [("Gemini 3.8 Flash (S2)", "s2-probe-v1"), ("Molmo2-8B constrained", "s2-probe-molmo2-8b-constrained"),
        ("Qwen3-VL-8B constrained", "s2-probe-qwen3vl8b-constrained"), ("Qwen3-VL-8B unconstrained (Oct)", "s2-probe-qwen3vl8b"),
        ("Molmo2-8B unconstrained (Oct)", "s2-probe-molmo2-8b")]
CLIPS = {json.loads(l)["clip_id"]: json.loads(l) for l in (ROOT / "data/probe/clips.jsonl").read_text().splitlines()}


def frac(pair):
    return f"{pair[0]}/{pair[1]}"


def triple(s, name):
    return " / ".join(str(s[f"{name}_boundary_tol@{k}"][0]) for k in (5, 15, 30))


def distortion(run_id):
    """Things schema-forced decoding could cause, counted over every raw reply."""
    out = dict(replies=0, cap_hit=[], empty_steps=[], all_conf_1=0, time_past_clip_end=[], adjacent_duplicate_steps=[],
               schema_words=[], empty_object_all_steps=[], one_time_only=[])
    for f in sorted((ROOT / "runs" / run_id / "raw").glob("*.json")):
        d = json.loads(f.read_text())
        cid, text = d["clip_id"], d.get("output_text", "")
        out["replies"] += 1
        if d.get("hit_token_cap"):
            out["cap_hit"].append(cid)
        if any(w in text for w in ('"$defs"', '"properties"', "additionalProperties", "ModelStep")):
            out["schema_words"].append(cid)
        try:
            m = json.loads(text)
        except json.JSONDecodeError:
            continue
        st = m["steps"]
        if not st:
            out["empty_steps"].append(cid)
            continue
        c = CLIPS[cid]
        if all(s["confidence"] == 1.0 for s in st):
            out["all_conf_1"] += 1
        if any(s["time_s"] > c["n_frames"] / c["fps"] for s in st):
            out["time_past_clip_end"].append(cid)
        key = lambda s: (s["verb"], s["canonical"], s["object"], s["target"])
        if any(key(a) == key(b) for a, b in zip(st, st[1:])):
            out["adjacent_duplicate_steps"].append(cid)
        if not any(s["object"] for s in st):
            out["empty_object_all_steps"].append(cid)
        if len(st) > 1 and len({s["time_s"] for s in st}) == 1:
            out["one_time_only"].append(cid)
    return out


rows = {}
for name, rid in RUNS:
    if (ROOT / "runs" / rid / "summary.json").exists():
        rows[name] = (rid, json.loads((ROOT / "runs" / rid / "summary.json").read_text()), rc.score_run(rid))
names = list(rows)
print("| Metric | " + " | ".join(names) + " |")
print("|---|" + "---|" * len(names))
METRICS = [("valid script", lambda s, r: frac(s["script_valid_rate"])), ("order", lambda s, r: frac(s["verb_sequence_correct"])),
           ("object, strict EPIC class", lambda s, r: frac(s["object_arg_accuracy"])),
           ("object, same RoboCasa category (on disk)", lambda s, r: frac(r["robocasa_on_disk"]["correct_of_all"])),
           ("  of clips whose label grounds", lambda s, r: frac(r["robocasa_on_disk"]["correct_of_groundable"])),
           ("object, same RoboCasa category (full list)", lambda s, r: frac(r["robocasa_full"]["correct_of_all"])),
           ("destination", lambda s, r: frac(s["target_arg_accuracy"])),
           ("grasp time ±5/±15/±30, /45", lambda s, r: triple(s, "grasp")),
           ("release time ±5/±15/±30, /45", lambda s, r: triple(s, "release")),
           ("generation s (sum over clips)", lambda s, r: s.get("gen_seconds_total_all_scored", "n/a")),
           ("torch peak MiB", lambda s, r: s.get("torch_peak_alloc_mib_this_invocation", "n/a")),
           ("token cap", lambda s, r: s.get("max_new_tokens", "n/a")),
           ("replies at the cap", lambda s, r: len(s.get("hit_token_cap", [])) if "hit_token_cap" in s else "n/a")]
for label, fn in METRICS:
    print(f"| {label} | " + " | ".join(str(fn(rows[n][1], rows[n][2])) for n in names) + " |")
print()
for name, rid in RUNS[1:3]:
    if name in rows:
        print(f"**Distortion checks, {name}:** `{json.dumps(distortion(rid))}`\n")
        errs = rows[name][1].get("errors")
        print(f"Errors: `{json.dumps(errs)}`\n")
gt = json.loads((ROOT / "runs/s2-probe-v1/object_robocasa.jsonl").read_text().splitlines()[0])
print("Labels that do not ground (on disk): `" + json.dumps(sorted({d["gt_key"] for d in map(json.loads, (ROOT / "runs/s2-probe-v1/object_robocasa.jsonl").read_text().splitlines()) if d["gt_cat_on_disk"] is None})) + "`")
