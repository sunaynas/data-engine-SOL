# Experiment Protocol: engine data vs. teleop baseline (written 2026-10-13)

**What this is.** The runnable version of the experiment the projected numbers in
`projected-metrics` / the fall report describe: unlabeled EPIC-KITCHENS clips → goal scripts →
RoboCasa rollouts → LeRobot episodes → a SmolVLA fine-tune → a measured comparison against a
teleop baseline. Nothing here has been run yet. Companion notes: [[fall-sprint-plan]] ·
[[build-plan]] · [[plan-and-feasibility]].

**Everything labelled VERIFIED was read from upstream docs or an upstream issue on 2026-10-13.
Estimates are labelled ESTIMATE and should be replaced with measurements as soon as they exist.**

---

## 0. The claim this experiment tests

> A policy fine-tuned on engine-generated data (plus the same teleop demos) succeeds more often on
> held-out kitchen scenes than the same policy fine-tuned on the teleop demos alone.

Everything below exists to make that sentence falsifiable. The secondary output is the **funnel**
(`data_yield`), which is the engine's own health metric and is reportable even if the policy
comparison is null.

---

## 1. Conditions (arms)

One task family: pick-and-place in RoboCasa kitchens. Each arm is the *same* policy, the *same*
hyperparameters, the *same* eval set — only the training mixture differs.

| Arm | Training data | What it isolates |
|---|---|---|
| **A — baseline** | 50 teleop/stock demos | The number everything is compared to |
| **B — engine only** | ~200 engine episodes | Can video-derived data stand alone? (the R2R2R-style comparison) |
| **C — co-train** | 50 teleop + ~200 engine | **The headline (+5 pts projected)** |
| **D — count control** | 250 stock demos | Separates "more data" from "engine data" |
| **E — scene control** | 50 teleop + 200 *scripted* episodes with randomly sampled objects/targets (no video) | **Separates "video intent" from "scene and object randomization"** |

Arm E is the cheap control that decides whether the result means anything. Without it, the honest
reading of a win in C is "engine data adds scene diversity", which stock RoboCasa randomization
also provides. Build E from the same executor with randomly generated scripts — a day of work.

---

## 2. Splits — fix these before generating a single episode

- **Scenes.** Generate engine data only in RoboCasa365 **pretrain** scenes; evaluate in a disjoint
  held-out set (the **target** scenes, or a reserved slice of pretrain layouts/styles). Never let a
  (layout, style) pair appear in both.
- **Objects.** Hold out object *instances*, not just categories — a policy that memorizes one
  specific mug asset will look like generalization.
- **Clips.** Hold out EPIC participants (`participant_id`), so eval objects never came from a
  training kitchen.
- **Seeds.** The eval set is a frozen list of `(task, layout, style, object_instance, placement_seed)`
  tuples, written to `runs/eval_set_v1.json` once and reused by every arm forever. Paired evaluation
  is what makes small effects detectable (see §6).

---

## 3. Pipeline stages, with the file that crosses each boundary

Every boundary is a file on disk (build-plan §2.2), so each stage re-runs independently.

**Stage 0 — clip selection.** `EPIC_100_train.csv` has 15 columns including `narration_id`,
`participant_id`, `video_id`, `start_frame`, `stop_frame`, `narration`, `verb_class`, `noun_class`,
`all_noun_classes`; frame indices are **0-indexed**, and fps lives in `EPIC_100_video_info.csv`
(e.g. 50.0), not in the annotation rows. 97 verb classes, 300 noun classes. [VERIFIED]
Select segments whose `verb_class` is in the take/put family, length 2–10 s, whose `noun_class` is in
the groundable set from the Oct 11 probe. Pair a `take` with the following `put` in the same video to
form one pick-and-place episode candidate. Output: `clips.jsonl`.

**Stage A — extraction.** Gemini with a constrained pydantic `GoalScript` schema (build-plan §1.2):
verbs, object args, step boundaries, instruction string. Contact geometry is **null** in this phase
(the contact stack is cut until winter). Output: `scripts/<narration_id>.json`.

**Stage B — grounding.** noun → RoboCasa category by string match, then embedding similarity against
the category list, with a frozen synonym table in `definitions.py`. Record the branch
(`exact | cousin | discarded`) per argument — never delete an ungroundable argument, or
`grounding_rate` silently flatters itself. Sample (layout, style) from the training split. Output:
`grounded/<narration_id>.json`.

**Stage C — execution.** Reset the env, place objects, run the scripted executor: above-object →
descend → close → lift → above-target → descend → open, as OSC waypoints. Success predicate is
object-in/on-receptacle (reuse RoboCasa's `check_obj_in_receptacle`), **not** "gripper closed".
Re-time from scratch: the human's 50 fps timing orders the events, it does not schedule the
controller. Output: LeRobot episode + `ep_meta.json`.

**Stage D — filtering.** Physical success now; VLM semantic verification later. Report
`physical_success_rate`, `semantic_pass_rate` and `joint_success_rate` separately (build-plan §4.4).

**Stage E — training/eval.** §5–§6 below.

---

## 4. The dataset contract (get this wrong and nothing loads)

RoboCasa365 LeRobot datasets use, [VERIFIED from the LeRobot RoboCasa docs]:

- **Cameras:** `observation.images.robot0_agentview_left`, `observation.images.robot0_eye_in_hand`,
  `observation.images.robot0_agentview_right`, each 256×256 HWC uint8.
- **State:** `observation.state`, **16-dim** — base position, base quaternion, relative EEF position,
  relative EEF quaternion, gripper qpos.
- **Action:** `Box(-1, 1, shape=(12,))` — base motion (4) + control mode (1) + EEF position (3) +
  EEF rotation (3) + gripper (1).

The engine's recorder must emit this exact schema even though the base never moves on a fixed-base
Franka. Also pin down, once, in `definitions.py`: the gripper sign convention (robosuite's raw
convention is the opposite of the LIBERO/OpenVLA one — build-plan §6.6), the rotation convention
(axis-angle), and whether actions are deltas.

---

## 5. Training

Start from `lerobot/smolvla_base` (or `lerobot/smolvla_robocasa`) and fine-tune per arm. The
documented RoboCasa recipe is `lerobot-train --policy.type=smolvla --policy.load_vlm_weights=true
--dataset.repo_id=... --env.type=robocasa --env.task=<Task> --steps=100000 --batch_size=4
--save_freq=10000` [VERIFIED].

Three rules that matter more than the hyperparameters:

1. **Identical hyperparameters and step count across arms.** Only the dataset changes.
2. **≥2 training seeds per arm**, reported as mean and spread. Seed-to-seed variance on a small
   fine-tune can easily exceed 5 points, and one seed per arm cannot tell the two apart.
3. **One instruction convention**, used in training *and* eval. See the trap in §7.4.

---

## 6. Evaluation, and how many trials it actually takes

Run `lerobot-eval` over the frozen eval set, same seeds for every arm. LeRobot's published protocol
is `--eval.n_episodes=20` per task [VERIFIED] — that is a smoke test, not an experiment.

Trials needed per arm, α=0.05 two-sided, power 0.80, baseline ≈30%:

| Effect to detect | Unpaired, per arm | Paired (McNemar), pairs |
|---|---|---|
| +5 points | ~1,374 | ~630–1,250 (depends on discordance) |
| +10 points | ~353 | ~230 |
| +15 points | ~160 | — |

At 15–30 s per rollout [ESTIMATE], 1,374 trials is 6–11 hours per arm; 353 is 1.5–3 hours.

**Consequence:** either run the paired design on a frozen eval set of ~600–1,000 initial conditions,
or stop claiming 5 points and power the study for 10. Report the effect with a confidence interval
and the exact trial count — a bare "+5%" with n=20 is not a result. Use McNemar on the paired
outcomes rather than two independent proportions; it is the same data and much more sensitive.

---

## 7. Known traps

### 7.1 Environment
- `robosuite` must come from **git master** (PyPI 1.5.2 predates RoboCasa support and reports the
  same version string); install `robocasa` with `pip install -e ~/robocasa --no-deps`; mujoco 3.3.1
  and numpy 2.2.5 are hard-asserted at import. [VERIFIED]
- Headless: `MUJOCO_GL=egl`, `renderer="mujoco"` (not `mjviewer`), set `MUJOCO_EGL_DEVICE_ID`
  explicitly.
- **trimesh corrupts EGL frames** (robosuite #798, open): importing trimesh after env construction
  silently poisons rendered images. Import it at module top, keep asset work out of process, and run
  the pixel-statistics probe in M0 — corrupted training images are invisible until the policy fails.

### 7.2 Assets and placement
- Enable the object registries you rely on (`--env.obj_registries='[objaverse,lightwheel]'`);
  an unregistered registry is skipped silently and ends in an `rng.choice([])` crash. [VERIFIED]
- Placement collision checking is bounding-box based, so a bad `reg_bbox` degrades placement quietly.

### 7.3 Dataset schema
- 12-dim action / 16-dim state / three cameras, as in §4. A shape mismatch fails loudly; a **sign**
  or convention mismatch does not — it trains a policy that grips at exactly the wrong moments.

### 7.4 The SmolVLA checkpoint trap (read before you trust any eval number)
Upstream issue #4548 reports that `lerobot/smolvla_robocasa` was trained on **bare task names**
(`OpenDrawer`, `CloseFridge`) while `lerobot-eval` feeds **sentence instructions** from
`get_ep_meta()["lang"]` ("Open the right drawer."). Measured effect: **0/41 across 13 atomic tasks**
with sentence instructions, versus 4/9 on a 3-task subset with bare names via a local monkeypatch
(different episode sets, so not a strict paired control). The same issue reports the docs'
`--rename_map` example swaps camera2/camera3 relative to the checkpoint's embedded
`policy_preprocessor.json`, and that passing the flag *overrides* the stored map. A commenter
mentions PR #4578 as a fix; unverified. [VERIFIED as of 2026-10-13]

This lands directly on this project, because the engine's whole point is natural-language
instructions mined from video ("put the pot on the stove"). Decide the instruction convention once,
use it in training and eval, and run a sanity eval of the released checkpoint before trusting any
number from your own fine-tune. A 0% result that is really a string-format mismatch will otherwise
read as "the engine failed".

### 7.5 Interpretation
- **Survivorship bias.** The success filter keeps the configurations the scripted executor can
  handle, so the dataset skews uncluttered even though every retained sample is valid. Report the
  distribution of scenes that survived, not just the count.
- **Correlated label noise.** Mis-extracted-but-executable scripts produce systematically wrong
  language. With the semantic filter cut, hand-check ≥30 episodes against their source clips and
  report that rate.
- **What is actually being tested right now.** With a top-down bbox grasp and no contact extraction,
  this experiment tests *script extraction + grounding + execution*, not contact-point transfer.
  Say so, or a reviewer will say it for you.

---

## 8. Run order (each step gated on the previous)

1. **M0 environment** — kitchen env renders 100 clean frames headless; trimesh probe passes.
2. **Executor on a hand-written script** — one successful rollout video.
3. **20-seed data generator** — ≥10 successful episodes on disk, success rate known.
4. **Pilot, 50 clips** — the funnel end to end. Gate: ≥1 episode from a real clip.
5. **500 clips** — first honest `data_yield`. Gate: yield ≥2% and ≥20 episodes.
6. **Full run, ~7,000 clips** — [ESTIMATE] 5–10 days on one 4090 at 1–2 GPU-min/clip; Gemini cost
   ~$2–8 per 1,000 clips.
7. **Train arms A–E**, ≥2 seeds each, identical hyperparameters.
8. **Paired eval** on the frozen eval set; McNemar; report CI and n.

Stop and report after step 5 if the yield is far below projection — the funnel alone, with the
failure-mode breakdown, is a publishable sign-of-life and an honest essay paragraph.

---

## 9. What to log

```
runs/<run_id>/
  manifest.json     # git SHAs, pip freeze, GPU/driver, DEFINITIONS_VERSION, eval_set version
  metrics.jsonl     # one row per unit: {stage, unit_id, metric, value, definitions_version}
  clips.jsonl  scripts/  grounded/  episodes/  evals/
```

Funnel counters, each with a failure-reason breakdown: `clips_in → scripts_valid → args_grounded →
scripts_grounded → rollouts_attempted → physical_success → semantic_pass → episodes_recorded`.
`data_yield = episodes_recorded / clips_in` is the headline.

---

## Sources

- LeRobot RoboCasa365 docs — https://huggingface.co/docs/lerobot/en/robocasa
- LeRobot issue #4548 (smolvla_robocasa eval mismatch) — https://github.com/huggingface/lerobot/issues/4548
- EPIC-KITCHENS-100 annotations — https://github.com/epic-kitchens/epic-kitchens-100-annotations
- RoboCasa365 — arXiv 2603.04356 · RoboCasa — arXiv 2406.02523 · MimicGen — arXiv 2310.17596
