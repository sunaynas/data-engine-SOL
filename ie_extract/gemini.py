"""Stage A: clip -> GoalScript with Gemini (structured output into a pydantic model).

API verified against the installed google-genai 2.30.1 source (_gaos/types/interactions/*) and the current
docs (ai.google.dev video-understanding + structured-output, read 2026-10-14):
  client.interactions.create(model=..., input=[{type: "video", data: <b64>, mime_type, resolution: "low",
  processing: {type: "static", fps}}, {type: "text", ...}], response_format={type: "text",
  mime_type: "application/json", schema: <json schema>}, generation_config={temperature, thinking_level},
  store=False) -> Interaction(.output_text, .usage.total_input_tokens / total_output_tokens / total_thought_tokens)

Every raw response is cached to runs/<run_id>/raw/<clip_id>.json and a cached clip is never re-requested
(CLAUDE.md rule 7).
"""
import base64
import hashlib
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ie_core.schema import (Clip, GoalScript, Language, Producer, Step, StepArgs, StepTime, Verb)

MODEL_ID = "gemini-3.8-flash"
# USD per 1M tokens, paid tier, ai.google.dev/gemini-api/docs/pricing read 2026-10-14 (valid through 2026-12-31).
# Thinking tokens are billed as output.
PRICE_IN, PRICE_OUT = 0.75, 3.75  # free-tier runs cost $0; this is the paid-tier equivalent
VIDEO_FPS = 2.0  # sampling density; clips are 4-12 s, so 8-24 frames at low resolution


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelStep(_Strict):
    verb: str = Field(description="the verb you would naturally use, e.g. 'pick up', 'pour', 'put'")
    canonical: Literal["reach", "grasp", "place", "release", "unsupported"]
    confidence: float = Field(ge=0, le=1)
    object: str = Field(description="noun of the object being manipulated, or '' if none")
    target: str = Field(description="noun of where the object goes (surface, fixture or container), or ''")
    time_s: float = Field(ge=0, description="seconds from the start of this clip when the step happens")


class ModelResponse(_Strict):
    steps: list[ModelStep]
    instruction: str = Field(description="one imperative sentence a robot could follow, e.g. 'put the pan on the hob'")


PROMPT = """You are labelling an egocentric kitchen video clip for a robot that can only do pick-and-place.

Describe the main object-manipulation in the clip as an ordered list of steps. Map each step to one canonical verb:
- reach: the hand moves toward the object before touching it
- grasp: the hand closes on the object (the moment of pickup)
- place: the object is set down on / into its destination (the moment it arrives)
- release: the hand lets go of the object after placing it
- unsupported: anything else (pour, cut, open, stir, wash, wipe, ...). Still list it; do not drop it.

For every step give: the natural verb you would use, the canonical verb, your confidence (0-1), the object noun,
the target noun (the destination surface, fixture or container; '' if none), and the time in seconds from the
start of this clip. Use short everyday nouns ("pan", "chopping board", "cupboard"). Steps must be in time order.
Finally write one imperative instruction a robot could follow to reproduce the pick-and-place."""

SCHEMA = ModelResponse.model_json_schema()
PROMPT_HASH = hashlib.sha256((PROMPT + json.dumps(SCHEMA, sort_keys=True) + MODEL_ID).encode()).hexdigest()[:16]


def git_sha():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception:
        return "unknown"


def request(client, clip_path):
    data = base64.b64encode(Path(clip_path).read_bytes()).decode()
    return client.interactions.create(
        model=MODEL_ID,
        input=[
            {"type": "video", "data": data, "mime_type": "video/mp4", "resolution": "low",
             "processing": {"type": "static", "fps": VIDEO_FPS}},
            {"type": "text", "text": PROMPT},
        ],
        response_format={"type": "text", "mime_type": "application/json", "schema": SCHEMA},
        generation_config={"temperature": 0.0, "thinking_level": "low"},
        store=False,
    )


def extract_raw(client, clip, raw_dir):
    """Return the cached raw record for a clip, calling the API only if no cache exists."""
    path = Path(raw_dir) / f"{clip['clip_id']}.json"
    if path.exists():
        return json.loads(path.read_text()), True
    for attempt in range(RETRIES + 1):
        try:
            resp = request(client, clip["path"])
            rec = {"ok": True, "interaction": resp.model_dump(mode="json", exclude_none=True)}
            break
        except Exception as e:  # recorded, counted, never silently dropped
            rec = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            if "per day" in str(e):
                raise QuotaExhausted(str(e)) from e
            if not _transient(e) or attempt == RETRIES:
                break
            time.sleep(min(60, 5 * 2 ** attempt))
    if not rec["ok"] and _transient_msg(rec["error"]):
        return rec, False  # rate limit / server error: not cached, so a later run retries this clip
    rec.update(clip_id=clip["clip_id"], model_id=MODEL_ID, prompt_hash=PROMPT_HASH,
               requested_at=datetime.now(timezone.utc).isoformat())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, indent=1))
    return rec, False


RETRIES = 4


class QuotaExhausted(RuntimeError):
    """Daily request quota used up: stop the run rather than retrying every remaining clip."""


def _transient_msg(msg):
    return any(s in msg for s in ("429", "RESOURCE_EXHAUSTED", "500", "502", "503", "504", "UNAVAILABLE",
                                  "Timeout", "timed out", "ConnectError"))


def _transient(e):
    return _transient_msg(f"{type(e).__name__}: {e}")


def usage_cost(rec):
    u = (rec.get("interaction") or {}).get("usage") or {}
    tin = u.get("total_input_tokens") or 0
    tout = (u.get("total_output_tokens") or 0) + (u.get("total_thought_tokens") or 0)
    return tin, tout, (tin * PRICE_IN + tout * PRICE_OUT) / 1e6


def to_goal_script(rec, clip, sha):
    """Raw record -> (GoalScript | None, error | None). Clip-relative seconds -> source frames on write."""
    if not rec.get("ok"):
        return None, rec.get("error", "request failed")
    text = (rec.get("interaction") or {}).get("output_text")
    if not text:
        return None, "empty output_text"
    try:
        m = ModelResponse.model_validate_json(text)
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


def make_client():
    from google import genai
    from google.genai import types

    key = os.environ.get("GEMINI_API_KEY")
    env_file = Path(__file__).resolve().parents[1] / ".env"  # gitignored
    if not key and env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.strip().startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("'\"")
    if not key:
        raise SystemExit("GEMINI_API_KEY is not set (environment or .env)")
    # The SDK's own retries honour the server's Retry-After header, which on a daily-quota 429 is hours long
    # and makes a call hang silently. Disable them; extract_raw retries short transient errors itself.
    return genai.Client(api_key=key, http_options=types.HttpOptions(
        timeout=120_000, retry_options=types.HttpRetryOptions(attempts=1, http_status_codes=[503])))
