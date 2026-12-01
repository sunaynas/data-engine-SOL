"""General pipeline: the object list for SimFoundry stage 5 (s5_scene.force_categories), from one fixed prompt.

Why: with Qwen3-VL-8B as the text backend, SimFoundry's own ~2,000-token detection prompt returns no objects on EPIC
frame 1096 (cached answer: {"objects": [], "detections": []}), while a short prompt lists them. Instead of a hand-typed
list per scene (Nov 23), this asks Qwen once, with PROMPT below (fixed for every scene; written from SimFoundry's own
exclusion rules 10-11, not tuned on any frame), and writes the names for force_categories.

Run in the simfoundry env (uses SimFoundry's Qwen3-VL wrapper, local, $0). Writes <out>/object_list.json and prints the
Hydra override.
"""
import argparse
import json
import re
from pathlib import Path

PROMPT = (
    "List the movable objects resting on the main work surface (counter or table) in this image. "
    "Do not list walls, floors, windows, the work surface itself, fixtures built into the room (sinks, taps, "
    "cabinets, shelves fixed to the wall), people or body parts, or things stuck onto other objects. "
    "Give each object a short name of 1 to 3 words that would work for image segmentation. "
    'Answer only as JSON: {"objects": ["name", ...]}'
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--max-new-tokens", type=int, default=512)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    from simfoundry.models.vlm import QWEN3VL_REPO, _qwen3vl_generate

    text, n_in, n_out = _qwen3vl_generate(PROMPT, [str(args.image)], args.max_new_tokens)
    m = re.search(r"\{.*\}", text, re.S)
    names = json.loads(m.group(0))["objects"] if m else []
    # Hydra list syntax: no commas or brackets inside a name
    clean = []
    for n in names:
        n = re.sub(r"[\[\],=]", " ", str(n)).strip().lower()
        n = re.sub(r"\s+", " ", n)
        if n and n not in clean:
            clean.append(n)
    rec = {"model": QWEN3VL_REPO, "prompt": PROMPT, "image": str(args.image), "raw_text": text,
           "tokens_in": n_in, "tokens_out": n_out, "objects": clean,
           "hydra_override": "s5_scene.force_categories=[" + ",".join(clean) + "]"}
    (args.out / "object_list.json").write_text(json.dumps(rec, indent=1))
    print(rec["hydra_override"])


if __name__ == "__main__":
    main()
