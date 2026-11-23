"""Q1: replay SimFoundry's cached Gemini *text* calls through the local Qwen3-VL backend and compare answers.

Input: a SimFoundry run's Gemini response cache (prompt + image sha256 + Gemini reply) and the scene folder the
images came from. Images are found by sha256 among the scene's files. Each request is sent through
simfoundry.models.vlm.Gemini with SIMFOUNDRY_VLM_BACKEND=qwen3vl, so the exact patched code path is tested.
Run in the simfoundry env. GPU: one Qwen3-VL-8B in bf16 (~17 GB).
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

os.environ["SIMFOUNDRY_VLM_BACKEND"] = "qwen3vl"


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def final_answer(text):
    """The parsed value the pipeline would use: a JSON object if present, else the last non-empty line."""
    m = re.search(r"\{[^{}]*\}", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    lines = [l.strip() for l in text.strip().splitlines() if l.strip()]
    return lines[-1] if lines else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gemini-cache", required=True, type=Path)
    ap.add_argument("--scene-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    os.environ["CACHE_MODE"] = "1"
    os.environ["SIMFOUNDRY_MODEL_CACHE_DIR"] = str(args.out / "qwen_cache")

    by_sha = {}
    for p in args.scene_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg"):
            by_sha.setdefault(sha(p), p)

    from simfoundry.models.vlm import Gemini, QWEN3VL_REPO, QWEN3VL_REVISION
    import torch

    rows = []
    for f in sorted(args.gemini_cache.glob("*.json")):
        d = json.loads(f.read_text())
        if "image" in d["model"]:
            continue
        req = d["request"]
        imgs = [by_sha.get(i["sha256"]) for i in req["image_inputs"]]
        gem_text = "".join(c["text"] for c in d["response"]["chunks"])
        row = {"cache_file": f.name, "gemini_model": d["model"], "prompt_head": req["prompt"][:120],
               "n_images": len(imgs), "gemini_answer": final_answer(gem_text)}
        if any(i is None for i in imgs):
            row["status"] = "skipped: image not found by sha256"
            rows.append(row)
            continue
        vlm = Gemini(model=d["model"])
        t0 = time.time()
        res = vlm(prompt=req["prompt"], image_paths=[str(i) for i in imgs])
        qtext = vlm.get_result_text(res)
        row.update(status="ok", wall_s=round(time.time() - t0, 1), qwen_answer=final_answer(qtext),
                   qwen_text_tail=qtext[-400:], images=[str(i) for i in imgs])
        row["same_answer"] = row["qwen_answer"] == row["gemini_answer"]
        rows.append(row)
        print(json.dumps({k: row[k] for k in ("prompt_head", "gemini_answer", "qwen_answer", "wall_s")}), flush=True)

    summary = {"qwen": f"{QWEN3VL_REPO}@{QWEN3VL_REVISION}", "n_text_calls": len(rows),
               "n_ok": sum(r["status"] == "ok" for r in rows),
               "n_same_answer": sum(bool(r.get("same_answer")) for r in rows),
               "peak_torch_gpu_mib": round(torch.cuda.max_memory_allocated() / 2**20), "rows": rows}
    (args.out / "qwen_vs_gemini.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}))


if __name__ == "__main__":
    main()
