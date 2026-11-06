"""S2 extraction probe with an open local VLM, scored exactly like the Gemini run (probes/s2_extract.py).

Throwaway comparison (2026-10-24, requested): CLAUDE.md's production extractor stays Gemini-only.
Same 45 clips, same PROMPT and ModelResponse schema (ie_extract/gemini.py), video sampled at 2 fps, greedy
decoding (Gemini ran at temperature 0), same clip-relative-seconds -> source-frame conversion and the same
score_clip/aggregate (ie_metrics/definitions.py). Local models have no structured-output API here, so the JSON
schema is appended to the prompt and the reply is parsed and validated against ModelResponse; a reply that does
not validate scores as an invalid script (counted, never dropped).

--constrained (Task B, 2026-11-06) makes decoding behave like Gemini's structured output: an xgrammar logits processor
compiled from the same ModelResponse JSON schema masks every token that would leave the schema, and --prompt-variant
plain sends PROMPT alone (Gemini gets the schema out of band, not in the prompt). A reply cut off by the token cap is
still invalid and is counted (hit_token_cap in the raw record). xgrammar API verified against installed 0.2.8
(contrib/hf.py, compiler.py, tokenizer_info.py). An out-of-memory error aborts the run instead of being cached as a
failed clip, since the GPU is shared; the rerun resumes from the cache.

Every raw reply is cached to runs/<run_id>/raw/<clip_id>.json and a cached clip is never re-run.

Qwen3-VL API verified against installed transformers 4.57.1 (models/qwen3_vl/processing_qwen3_vl.py,
video_processing_qwen3_vl.py: default fps=2, do_sample_frames=True, "<t seconds>" timestamps built from the
video's own fps) and the Qwen/Qwen3-VL-8B-Instruct model card (apply_chat_template usage).

Usage: python probes/s2_extract_local.py --family qwen3vl --repo Qwen/Qwen3-VL-8B-Instruct --revision <sha>
       --run-id s2-probe-qwen3vl8b [--limit 5]
"""
import argparse
import hashlib
import json
import math
import platform
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pydantic import ValidationError  # noqa: E402

from ie_core.schema import Clip, GoalScript, Language, Producer, Step, StepArgs, StepTime, Verb  # noqa: E402
from ie_extract.gemini import PROMPT, SCHEMA, VIDEO_FPS, ModelResponse, git_sha  # noqa: E402
from ie_metrics.definitions import DEFINITIONS_VERSION, aggregate, score_clip  # noqa: E402

NOUN_CSV = ROOT / "data/epic/annotations/EPIC_100_noun_classes.csv"
# "example" is a diagnostic variant (2026-10-24): Molmo2 echoed the schema verbatim on all 45 clips under "schema".
# The example reuses only the nouns already in PROMPT (pan, hob); results under it are reported separately.
EXAMPLE_JSON = json.dumps({"steps": [
    {"verb": "pick up", "canonical": "grasp", "confidence": 0.9, "object": "pan", "target": "", "time_s": 1.5},
    {"verb": "put", "canonical": "place", "confidence": 0.9, "object": "pan", "target": "hob", "time_s": 3.0},
    {"verb": "let go", "canonical": "release", "confidence": 0.9, "object": "pan", "target": "hob", "time_s": 3.5}],
    "instruction": "put the pan on the hob"})
PROMPT_VARIANTS = {
    "plain": PROMPT,
    "schema": PROMPT + "\n\nRespond with only a JSON object that matches this JSON schema, and no other text:\n"
              + json.dumps(SCHEMA),
    "example": PROMPT + "\n\nRespond with only a JSON object in exactly this format (the values here are an example "
               "for a different video; describe this video), and no other text:\n" + EXAMPLE_JSON,
}

ap = argparse.ArgumentParser()
ap.add_argument("--family", choices=["qwen3vl", "molmo2"], required=True)
ap.add_argument("--repo", required=True)
ap.add_argument("--revision", required=True, help="exact commit sha of the HF repo")
ap.add_argument("--run-id", required=True)
ap.add_argument("--limit", type=int, default=None, help="run at most this many uncached clips")
ap.add_argument("--score-only", action="store_true")
ap.add_argument("--clips", default="data/probe/clips.jsonl")
ap.add_argument("--prompt-variant", choices=sorted(PROMPT_VARIANTS), default="schema")
ap.add_argument("--constrained", action="store_true", help="xgrammar JSON-schema-guided decoding")
ap.add_argument("--max-new-tokens", type=int, default=1024)
args = ap.parse_args()
MAX_NEW_TOKENS = args.max_new_tokens
LOCAL_PROMPT = PROMPT_VARIANTS[args.prompt_variant]

MODEL_ID = f"{args.repo}@{args.revision[:10]}"
PROMPT_HASH = hashlib.sha256((LOCAL_PROMPT + MODEL_ID + ("xgrammar" if args.constrained else "")).encode()).hexdigest()[:16]
run = ROOT / "runs" / args.run_id
(run / "raw").mkdir(parents=True, exist_ok=True)
(run / "scripts").mkdir(exist_ok=True)
clips = [json.loads(line) for line in (ROOT / args.clips).read_text().splitlines()]
sha = git_sha()
# Other work commits to this branch during long runs, so the SHA is fixed when the run starts.
START_SHA = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def constraint_kwargs(tokenizer, vocab_size):
    """Returns a function giving fresh generate() kwargs; a processor is single-use (xgrammar/contrib/hf.py)."""
    if not args.constrained:
        return lambda: {}
    import xgrammar as xgr
    import xgrammar.contrib.hf as xgr_hf
    info = xgr.TokenizerInfo.from_huggingface(tokenizer, vocab_size=vocab_size)
    # No free whitespace: a greedy decoder can otherwise spend the whole token cap on spaces between keys.
    grammar = xgr.GrammarCompiler(info).compile_json_schema(SCHEMA, any_whitespace=False)
    return lambda: {"logits_processor": [xgr_hf.LogitsProcessor(grammar)]}


# ---------------------------------------------------------------- model adapters
class Qwen3VL:
    def __init__(self, repo, revision):
        import torch
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
        self.torch = torch
        self.model = Qwen3VLForConditionalGeneration.from_pretrained(
            repo, revision=revision, dtype=torch.bfloat16, device_map="cuda")
        self.processor = AutoProcessor.from_pretrained(repo, revision=revision)
        self.constraint = constraint_kwargs(self.processor.tokenizer, self.model.config.text_config.vocab_size)

    def generate(self, video_path):
        messages = [{"role": "user", "content": [{"type": "video", "video": str(video_path)},
                                                 {"type": "text", "text": LOCAL_PROMPT}]}]
        inputs = self.processor.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt",
            fps=VIDEO_FPS)
        inputs = inputs.to(self.model.device)
        out = self.model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False, **self.constraint())
        new = out[0, inputs["input_ids"].shape[1]:]
        text = self.processor.decode(new, skip_special_tokens=True)
        prompt_text = self.processor.decode(inputs["input_ids"][0])
        stamps = re.findall(r"<(\d+\.\d) seconds>", prompt_text)
        info = {"n_input_tokens": int(inputs["input_ids"].shape[1]), "n_output_tokens": int(new.shape[0]),
                "video_grid_thw": inputs["video_grid_thw"].tolist(), "prompt_timestamps_s": stamps}
        return text, info


class Molmo2:
    """allenai/Molmo2-8B via its remote code (pinned revision). Usage follows the model card's "General Video QA"
    snippet (text then video, apply_chat_template, decode with processor.tokenizer). Remote-code defaults checked in
    video_preprocessor_config.json / video_processing_molmo2.py: frame_sample_mode=uniform_last_frame, max_fps=2,
    num_frames cap 384; processing_molmo2.py:160 prefixes each frame with its time in seconds.
    Weights are stored fp32 (~35 GB, does not fit 24 GB), so they are loaded as bf16 (the card says dtype="auto")."""

    def __init__(self, repo, revision):
        import torch
        from transformers import AutoModelForImageTextToText
        from transformers.dynamic_module_utils import get_class_from_dynamic_module
        self.torch = torch
        # AutoProcessor silently fell back to the bare Qwen2 tokenizer here (2026-10-24 pilot), so the video was never
        # processed; load the repo's own processor class at the same pinned revision instead.
        proc_cls = get_class_from_dynamic_module("processing_molmo2.Molmo2Processor", repo, revision=revision)
        self.processor = proc_cls.from_pretrained(repo, revision=revision, trust_remote_code=True)
        assert hasattr(self.processor, "video_processor"), type(self.processor)
        self.model = AutoModelForImageTextToText.from_pretrained(
            repo, revision=revision, trust_remote_code=True, dtype=torch.bfloat16, device_map="cuda")
        self.constraint = constraint_kwargs(self.processor.tokenizer, self.model.get_output_embeddings().out_features)

    def generate(self, video_path):
        messages = [{"role": "user", "content": [{"type": "text", "text": LOCAL_PROMPT},
                                                 {"type": "video", "video": str(video_path)}]}]
        inputs = self.processor.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, return_tensors="pt", return_dict=True)
        inputs = {k: v.to(self.model.device) for k, v in inputs.items()}
        with self.torch.inference_mode():
            out = self.model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False, **self.constraint())
        new = out[0, inputs["input_ids"].size(1):]
        text = self.processor.tokenizer.decode(new, skip_special_tokens=True)
        prompt_text = self.processor.tokenizer.decode(inputs["input_ids"][0])
        stamps = re.findall(r"(?:^|\s)(\d+\.\d) (?=<)", prompt_text)
        info = {"n_input_tokens": int(inputs["input_ids"].shape[1]), "n_output_tokens": int(new.shape[0]),
                "prompt_timestamps_s": stamps}
        return text, info


ADAPTERS = {"qwen3vl": Qwen3VL, "molmo2": Molmo2}


# ---------------------------------------------------------------- reply -> GoalScript (mirrors gemini.to_goal_script)
def parse_reply(text):
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    i, j = t.find("{"), t.rfind("}")
    return t[i:j + 1] if i >= 0 and j > i else t


def to_goal_script(rec, clip):
    if not rec.get("ok"):
        return None, rec.get("error", "generation failed")
    try:
        m = ModelResponse.model_validate_json(parse_reply(rec["output_text"]))
    except ValidationError as e:
        return None, f"schema: {e.errors()[0]['msg']}"
    fps = clip["fps"]
    steps = []
    for i, s in enumerate(m.steps):
        frame = min(clip["start_frame"] + round(s.time_s * fps), clip["end_frame"])
        steps.append(Step(step_id=f"s{i}", verb=Verb(value=s.verb, canonical=s.canonical, confidence=s.confidence),
                          args=StepArgs(object=s.object or None, target=s.target or None),
                          t=StepTime(frame=frame, seconds=round(frame / fps, 4))))
    gs = GoalScript(
        script_id=f"ek-{clip['clip_id']}",
        clip=Clip(video_id=clip["video_id"], start_frame=clip["start_frame"], end_frame=clip["end_frame"], fps=fps),
        steps=steps, language=Language(instruction=m.instruction),
        producer=Producer(model_id=MODEL_ID, prompt_hash=PROMPT_HASH, pipeline_git_sha=sha,
                          created_at=rec["requested_at"]),
    )
    return gs, None


# ---------------------------------------------------------------- run
model, load_s = None, 0.0
rows, errors, n_run, n_cached, gen_s_total = [], {}, 0, 0, 0.0
for i, clip in enumerate(clips):
    cache = run / "raw" / f"{clip['clip_id']}.json"
    if cache.exists():
        rec = json.loads(cache.read_text())
        n_cached += 1
    elif args.score_only or (args.limit is not None and n_run >= args.limit):
        continue
    else:
        if model is None:
            t0 = time.time()
            model = ADAPTERS[args.family](args.repo, args.revision)
            load_s = time.time() - t0
        t0 = time.time()
        try:
            text, info = model.generate(ROOT / clip["path"])
            rec = {"ok": True, "output_text": text, "hit_token_cap": info["n_output_tokens"] >= MAX_NEW_TOKENS, **info}
        except Exception as e:  # recorded, counted, never silently dropped
            if "out of memory" in str(e).lower():
                raise  # shared GPU: not this clip's fault, so nothing is cached and a rerun resumes here
            rec = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        rec.update(clip_id=clip["clip_id"], model_id=MODEL_ID, prompt_hash=PROMPT_HASH, gen_seconds=round(time.time() - t0, 2),
                   requested_at=datetime.now(timezone.utc).isoformat())
        cache.write_text(json.dumps(rec, indent=1))
        n_run += 1
    gen_s_total += rec.get("gen_seconds", 0.0)
    gs, err = to_goal_script(rec, clip)
    if gs is not None:
        (run / "scripts" / f"{clip['clip_id']}.json").write_text(gs.model_dump_json(indent=1))
    else:
        errors[clip["clip_id"]] = err
    row = score_clip(gs.model_dump() if gs else None, clip, NOUN_CSV)
    row.update(stage="extraction", gen_seconds=rec.get("gen_seconds"), input_tokens=rec.get("n_input_tokens"),
               output_tokens=rec.get("n_output_tokens"), error=err,
               instruction=gs.language.instruction if gs else None)
    rows.append(row)
    print(f"[{i + 1}/{len(clips)}] {clip['clip_id']:16s} valid={row['script_valid']!s:5} "
          f"seq={row['verb_sequence_correct']!s:5} obj={row['object_arg_correct']!s:5} "
          f"({row['pred_object']!r}) {rec.get('gen_seconds', 0):.1f}s" + (f"  ERR {err}" if err else ""), flush=True)


def _json_safe(r):
    return {k: (None if isinstance(v, float) and math.isinf(v) else v) for k, v in r.items()}


def sh(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, shell=True).stdout.strip()
    except Exception:
        return None


peak_mib = None
if model is not None:
    peak_mib = round(model.torch.cuda.max_memory_allocated() / 2**20)
(run / "metrics.jsonl").write_text("".join(json.dumps(_json_safe(r)) + "\n" for r in rows))
summary = aggregate(rows) if rows else {}
summary.update(model_id=MODEL_ID, prompt_hash=PROMPT_HASH, clips_in=len(clips), clips_scored=len(rows),
               generated_this_invocation=n_run, cached=n_cached, gen_seconds_total_all_scored=round(gen_s_total, 1),
               max_new_tokens=MAX_NEW_TOKENS, hit_token_cap=[c["clip_id"] for c in clips if (run / "raw" / f"{c['clip_id']}.json").exists()
                                                             and json.loads((run / "raw" / f"{c['clip_id']}.json").read_text()).get("hit_token_cap")],
               model_load_seconds_this_invocation=round(load_s, 1), torch_peak_alloc_mib_this_invocation=peak_mib,
               errors=errors)
(run / "summary.json").write_text(json.dumps(summary, indent=1))
sys.path.insert(0, str(ROOT / "probes"))
from run_manifest import write_manifest  # noqa: E402

constraint_lib = None
if args.constrained:
    from importlib.metadata import version
    constraint_lib = {"library": "xgrammar", "version": version("xgrammar"), "schema": "ModelResponse", "any_whitespace": False}
write_manifest(run, sys.executable, {
    "git_sha": START_SHA, "schema_version": "0.1.0", "model_id": MODEL_ID, "hf_repo": args.repo,
    "hf_revision": args.revision, "gated_access": False, "family": args.family, "prompt_hash": PROMPT_HASH,
    "video_fps": VIDEO_FPS, "decoding": {"do_sample": False, "max_new_tokens": MAX_NEW_TOKENS, "constraint": constraint_lib},
    "load_dtype": "bfloat16", "prompt_variant": args.prompt_variant,
    "epic_annotations_sha": sh(f"git -C {ROOT}/data/epic/annotations rev-parse HEAD"),
})
print(json.dumps({k: v for k, v in summary.items() if k != "errors"}, indent=1))
print("errors:", errors)
