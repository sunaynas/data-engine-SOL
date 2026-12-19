# Intent Engine — Claude Code context

Read this first, every session. Where it disagrees with anything older in `docs/`, this file wins.

## What this repo is
A data engine for robot manipulation. Unlabeled EPIC-KITCHENS clips → a timed, object-relative **goal script** (`reach / grasp / place / release` + an instruction) extracted by a VLM → objects grounded to RoboCasa assets → a fixed-base Franka re-executes the script in a RoboCasa kitchen → successful rollouts recorded as LeRobot episodes → SmolVLA fine-tuned on them and compared against a teleop baseline.

Current goal (fall sprint): a sign of life by late October. N real clips → X verified simulated pick-and-place episodes, logged as a funnel. Session numbers (S1, S2, …) refer to `docs/fall-sprint-plan.md`.

## Decisions in force (2026-10-14)
- **Hardware:** expected one RTX 4090 (24 GB), headless. Confirm with `nvidia-smi` at the start of a session; if it differs, record it in the session results.
- **Sim:** RoboCasa365 (`robocasa` main, v1.0.1) on `robosuite` git master pinned by SHA, `mujoco==3.3.1`, `numpy==2.2.5`, Python 3.11. Pins and traps: `docs/environment.md`.
- **Robot / task:** fixed-base Franka (Panda), pick-and-place only. Grasp = simple top-down grasp at the object's bbox. Transport = OSC waypoints (above object → descend → close → lift → above target → descend → open).
- **Dataset format:** LeRobot, matching the RoboCasa365 LeRobot schema exactly (`docs/experiment-protocol.md` §4). Not robomimic HDF5, not RLDS.
- **Training target:** SmolVLA (`lerobot/smolvla_base` or `lerobot/smolvla_robocasa`). Read protocol §7.4 before trusting any eval number.
- **Extraction:** Gemini API with structured output into a pydantic `GoalScript`. No local perception models.

**In scope from 2026-12-08:** grasp retargeting from the video's hand pose (hand-pose model → parallel-jaw grasp: jaw centre, closing axis, width). Hand pose is no longer cut.

**Cut until winter — do not build, scaffold or stub these:** the rest of the contact stack (contact state, depth, segmentation), asset generation (EmbodiedGen / TRELLIS), OMPL planner, VLM semantic-verification filter, V-JEPA probe.

**Superseded — ignore if you see it in older notes:** OpenVLA as the training target, robomimic HDF5 output, the `src/…` layout from the August repo-setup prompt, generated assets in an early milestone.

## Layout (create only what the current session needs)
```
ie_core/      schema.py (GoalScript, GroundedScript), io.py — no heavy deps
ie_extract/   Stage A: clip → GoalScript (Gemini)              — robot-free
ie_ground/    Stage B: GoalScript → GroundedScript             — robot-free
ie_embodied/  Stage C/D: RoboCasa execution + LeRobot recording — the ONLY place a simulator is imported
ie_metrics/   definitions.py (DEFINITIONS_VERSION); reads files on disk only
probes/       throwaway experiments (M0 render test, extraction probe)
env/          install script, environment spec, pinned SHAs
docs/         plans, environment notes, sessions/<S#>-results.md
data/ runs/   gitignored
```

## Rules
1. **Verify every external API against the installed source or current docs before calling it.** If you can't confirm a signature, say so; never write a plausible guess. This is the most expensive failure mode on this project.
2. **Robot-free invariant.** Nothing in `ie_core`, `ie_extract` or `ie_ground` imports robosuite, robocasa, mujoco, mimicgen, robomimic, lerobot or ompl. If grounding needs RoboCasa's category list, dump it to `data/robocasa_categories.json` from the sim env and read the JSON. Add the AST import test (build-plan §2.3, layer 2) as soon as those packages exist.
3. **Every stage boundary is a file on disk** (JSON / JSONL / LeRobot episode), so each stage re-runs on its own.
4. **Never drop, always count.** An ungroundable argument is recorded with `branch: "discarded"`; a verb outside the supported set is recorded as `canonical: "unsupported"`. Denominators never shrink silently.
5. **Metrics live in `ie_metrics/definitions.py`** with a `DEFINITIONS_VERSION`; changing a definition bumps it. Rows go to `runs/<run_id>/metrics.jsonl`. Each run gets a `manifest.json`: git SHA, pinned upstream SHAs, pip freeze, GPU/driver, definitions version.
6. **Shared lab machine.** Use a conda env, no system-level installs, and ask before any download over ~15 GB or anything that needs sudo. Set `MUJOCO_EGL_DEVICE_ID` explicitly.
7. **API spend.** Cache every raw Gemini response to disk and never re-request a clip that already has one. Stop and ask if a run would cost more than $5.
8. Commit in logical increments with real messages, and push the working branch to `origin` (github.com/sunaynas/data-engine-SOL, over SSH) after committing (user, 2026-12-19). Never push to someone else's repo (e.g. SimFoundry's origin is NVlabs).
9. **End every session** by writing `docs/sessions/<S#>-results.md`: what ran, the numbers with their denominators, versions and SHAs, what broke, what blocks the next session. That file is how results get back into the planning notes.

## Reference docs (read on demand)
- `docs/fall-sprint-plan.md` — the schedule and each session's exit criterion. Start here for "what are we doing today".
- `docs/experiment-protocol.md` (2026-10-13, newest) — pipeline stages and file boundaries (§3), the LeRobot dataset contract (§4), known traps (§7), run order (§8).
- `docs/build-plan.md` (2026-09-03) — deep reference: schema design §1.2–1.3, metric definitions §4, verified library facts §6. Its OpenVLA, EmbodiedGen, contact-stack and OMPL material is background, not current work.
- `docs/environment.md` — pin set, install order, headless rendering recipe, traps.
