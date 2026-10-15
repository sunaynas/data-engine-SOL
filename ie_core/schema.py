"""GoalScript v0.1 — the minimal S2 subset of build-plan §1.2.

Naming follows §1.2 where it costs nothing (clip, steps, verb.value/canonical, args, t.frame/seconds,
language.instruction, producer). Deliberately absent until later stages: entities/tracks, contact
geometry, frame_lo/frame_hi windows, spatial relations. Frames are canonical and index the SOURCE video;
seconds are derived from them.

No heavy deps: pydantic only (robot-free invariant, CLAUDE.md rule 2).
"""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "0.1.0"

CanonicalVerb = Literal["reach", "grasp", "place", "release", "unsupported"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Clip(_Strict):
    corpus: Literal["epic-kitchens-100"] = "epic-kitchens-100"
    video_id: str
    start_frame: int = Field(ge=0, description="first source-video frame of the cut clip (0-indexed)")
    end_frame: int = Field(ge=0, description="last source-video frame of the cut clip (inclusive)")
    fps: float = Field(gt=0, description="source-video fps from EPIC_100_video_info.csv")


class Verb(_Strict):
    value: str = Field(description="free-text verb as the model said it")
    canonical: CanonicalVerb = Field(description="mapping into the supported set; 'unsupported' is counted, never dropped")
    confidence: float = Field(ge=0, le=1)


class StepArgs(_Strict):
    object: Optional[str] = Field(default=None, description="free-text noun of the manipulated object")
    target: Optional[str] = Field(default=None, description="free-text noun of the placement target")


class StepTime(_Strict):
    frame: int = Field(ge=0, description="source-video frame (canonical)")
    seconds: float = Field(description="seconds into the source video (derived: frame / fps)")


class Step(_Strict):
    step_id: str
    verb: Verb
    args: StepArgs
    t: StepTime


class Language(_Strict):
    instruction: str


class Producer(_Strict):
    model_id: str
    prompt_hash: str = Field(description="sha256 of the prompt text + response schema, first 16 hex chars")
    pipeline_git_sha: str
    created_at: str


class GoalScript(_Strict):
    schema_version: Literal["0.1.0"] = SCHEMA_VERSION
    script_id: str
    clip: Clip
    steps: list[Step]
    language: Language
    producer: Producer
