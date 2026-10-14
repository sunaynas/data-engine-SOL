# Session kickoff — S1 + S2 (2026-10-14)

Paste everything below the line into Claude Code, from the repo root, after `CLAUDE.md` and `docs/` are in place.

---

Today is **S1 and S2** of `docs/fall-sprint-plan.md`, in one sitting. Before doing anything, read `CLAUDE.md`, `docs/environment.md`, the S1/S2 entries in `docs/fall-sprint-plan.md`, and Stage 0 in `docs/experiment-protocol.md` §3.

S1 and S2 are independent: S2 needs no simulator. So start the slow downloads first, work S1 while they run, and don't let an S1 dependency fight eat S2. **S2's numbers are today's priority**: they're the first real data on the project's biggest risk.

## 0. Take stock (10 min), then report back before step 1
- `nvidia-smi` (GPU model, VRAM, driver, other users' jobs), CUDA version, free disk, whether conda is available, whether you have sudo.
- Which prep items already exist: RoboCasa assets, EPIC-100 annotation CSVs, any EPIC videos, `GEMINI_API_KEY` in the environment.
- If there's no repo yet: `git init`, a `.gitignore` covering `data/`, `runs/`, videos and assets, and a first commit with `CLAUDE.md` and `docs/`.

## 1. Start the slow stuff in the background
- Clone robosuite and robocasa at the pinned SHAs (`docs/environment.md`).
- EPIC-KITCHENS-100 annotations from `github.com/epic-kitchens/epic-kitchens-100-annotations` (small).
- From `EPIC_100_train.csv`, pick 5–10 videos with the most take→put pairs, spread over ≥3 participants, and download them with the official EPIC download scripts. Tell me the total size before starting.
- RoboCasa assets: the lite set. Ask me before anything over ~15 GB.

## 2. S1 — environment (M0). Timebox: ~90 min of active debugging
- Build a conda env per `docs/environment.md`, writing the steps to `env/install.sh` as you go so it reproduces.
- `probes/m0_render.py`: build a RoboCasa kitchen env headless with a Panda, step 100 times, save 100 offscreen frames, assert frame variance above a noise floor. Then the trimesh probe (imported before vs. after env construction; compare pixel statistics). Confirm GPU utilisation in `nvidia-smi` during rendering.
- `pip install ompl` and import it. Just the import.
- Dump RoboCasa's object categories (category → registries) and fixture types to `data/robocasa_categories.json`, marking which are actually on disk. S2 needs this.
- **Exit:** kitchen frames render headless and look clean. Save 3 sample frames to `docs/sessions/s1-frames/`.
- If the timebox runs out, write down exactly where it's stuck (error, versions, what you tried) and move to S2.

## 3. S2 — extraction probe (Risks 1 and 2)

**a. Clips** (protocol §3, Stage 0). From `EPIC_100_train.csv`: find the take-family and put-family verb classes in `EPIC_100_verb_classes.csv` (don't hard-code IDs). Pair each take with the next put of the same `noun_class` in the same video, keeping pairs whose take-start → put-end span is 2–10 s. Frames are 0-indexed; fps comes from `EPIC_100_video_info.csv`. Pick 40–50 pairs from the downloaded videos, cut each with ffmpeg with ~1 s padding either side, and write `data/probe/clips.jsonl`.

**b. Minimal schema** in `ie_core/schema.py`: pydantic, `extra="forbid"`, `schema_version = "0.1.0"`. Follow build-plan §1.2 naming wherever it costs nothing, but only these fields:
- clip: `video_id`, start/end frame, fps;
- steps: `verb.value` (free text), `verb.canonical` ∈ {reach, grasp, place, release, unsupported}, a confidence; object and target as free-text nouns; step times (the model gives seconds relative to the clip; convert to source-video frames on write; frames are canonical);
- one instruction string;
- a producer block: model ID, prompt hash, git SHA.
No contact fields.

**c. Extraction** in `ie_extract/`. Check the current `google-genai` docs for video input and pydantic structured output before writing the call, and record the exact model ID. Low media resolution, one call per clip, raw responses cached under `runs/<run_id>/raw/`.

**d. Scoring** in `ie_metrics/definitions.py` (`DEFINITIONS_VERSION = "0.1.0"`), per-clip rows to `runs/<run_id>/metrics.jsonl`:
- verb sequence correct (a grasp before a place), and `unsupported_verb_rate`;
- `object_arg_accuracy`: map the predicted manipuland noun to an EPIC noun class via the instances column of `EPIC_100_noun_classes.csv` (check the column names), compare with the take's `noun_class`; score the target noun against the put's `all_noun_classes`;
- boundary error: predicted grasp vs. the take segment, predicted release vs. the put's end; report tolerance at k = 5, 15, 30 frames.

**e. Groundability.** Over **all** take/put segments in the train CSV, not just the 40 clips: map each manipuland noun class to a RoboCasa object category (exact string → fuzzy or embedding match → discarded), and each target noun class to a fixture or receptacle (counter, hob, sink, drawer, …). Freeze the synonym table in code. Report the groundable rate per noun class **and weighted by segment count**; the weighted one is what decides corpus size. Compute it against the registries actually on disk, and also against the full category list, so the gap is visible. Save `data/probe/groundable_nouns.json`; later stages build on it.

**f. Review sheet for me.** One local HTML page or CSV: each clip (playable, or a frame strip), the EPIC narrations, the predicted script, the auto-scores, and an empty column for my verdict. I'll hand-score the 40.

**Exit:** verb and object accuracy on ~40 clips, the groundable-noun rate (raw and weighted), total Gemini cost.

## 4. Wrap-up
Write `docs/sessions/S1-S2-results.md` per `CLAUDE.md` rule 9: hardware; versions and SHAs; M0 pass/fail with evidence; every S2 number with its denominator; the 3–5 most common extraction failures with clip IDs; what blocks S3. Commit. Don't push.
