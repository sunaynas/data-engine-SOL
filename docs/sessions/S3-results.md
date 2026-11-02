# S3 results: scripted executor (2026-11-01)

**Exit criterion met: one successful rollout video.** A hand-written OSC waypoint script picks the tangerine off the counter and drops it in the sink in a stock RoboCasa kitchen. RoboCasa's own `_check_success()` returns True.

- Video: `docs/sessions/s3-frames/s3_pnp_success_seed2_tangerine.mp4` (207 control steps, 10.4 s at 20 fps; left agent-view camera, right wrist camera).
- Stills: `s3-frames/s3_pnp_success_strip.jpg`.
- Failure example: `s3-frames/s3_pnp_fail_seed3_colander.mp4` (empty grasp).
- Videos are gitignored, so they exist on the lab machine only.

## What ran

- `probes/s3_scripted_pnp.py`:
  - Task: `PickPlaceCounterToSink` (stock).
  - Robot: `PandaOmron`, with base and torso actions held at 0 so only the arm and gripper move.
  - Waypoints: straighten wrist → above object (+15 cm) → descend to object centre → close → lift 20 cm → above the nearest sink basin → descend to 6 cm above the rim → open → retreat 30 cm → settle.
  - The gripper is kept pointing straight down throughout. There is no planner, no grasp-pose search and no per-object tuning.
- **Success** = the env's `_check_success()`: object at least partly inside the sink (`obj_inside_of(..., partial_check=True)`) **and** gripper more than 0.25 m from the object. It is not "gripper closed".
- **Seeds:** 0–19, styles restricted to 1–10 (see "What broke"). Each trial is about 14 s of wall time headless (EGL, RTX 4090), single process, niced.

## Numbers

Two full 20-seed runs, both reported, because the same seed did not always give the same scene (see "What broke").

| | Run A (hash seed random) | Run B (`PYTHONHASHSEED=0`) |
|---|---|---|
| attempted | 20 | 20 |
| scene loaded | 20 | 20 |
| object lifted > 10 cm | 12 | 10 |
| **env success** | **11 / 20** | **9 / 20** |
| never lifted | 8 (4 never reached the approach point) | 10 (2 never reached it) |

- **Run A successes:** jug, potato, apple, sweet potato, soap dispenser, glass cup, dish brush, bell pepper, eggplant, ketchup, strainer.
- **Run B successes:** potato, tangerine, apple, glass cup, bell pepper, eggplant, ketchup, strainer, pizza cutter.
- **Per-trial logs:** `runs/s3-scripted/_unpinned/trials.jsonl` (A) and `runs/s3-scripted/trials.jsonl` (B; copy in `s3-frames/s3_trials_seeds0-19.jsonl`). Each records the object, layout/style, start/end positions, gripper offset at close, finger opening after close, lift height and waypoint flags. Manifest: `runs/s3-scripted/manifest.json`.

**Failure modes seen:**
1. **Empty grasp:** the fingers close fully on nothing. Seen on hollow or thin objects (colander, tupperware, cream-cheese stick, squash) and when the object is pushed while descending.
2. **Approach point out of reach:** objects about 0.73–0.85 m sideways from the starting gripper position (egg, teapot) with the base held still.
3. **Unexplained:** the straw (run B, seed 19) was lifted and ended at sink-floor height, but `_check_success()` is False. Not diagnosed.

## Versions

- robosuite `5ce6643` (`third_party/robosuite`); robocasa `4f8a298` (v1.0.1); mujoco 3.3.1; conda env `ie` (full pip freeze in the manifest).
- GPU: RTX 4090, driver 580.95.05, `MUJOCO_GL=egl`, `MUJOCO_EGL_DEVICE_ID=0`.
- Runtime check of the action layout: `action_dim` 12. Composite split: right arm OSC (0,6), delta in the **base** frame, output_max 0.05 m / 0.5 rad; gripper (6,7), −1 open / +1 close; base (7,10); torso (10,11).

## What broke

1. **Only 10 of 60 kitchen styles load with our assets.** All 50 *train* styles reference `gentex*` registry keys, which resolve to `generative_textures/...` (the `tex_generative` pack, not downloaded in S1). The 10 *test* styles (style001–010) don't.
   - With all styles allowed, 6 of 8 seeds failed at scene load with `Error opening file …/generative_textures/wall/tex063.png`.
   - **This collides with the protocol's split rule:** we cannot sample training scenes from the train split without the `tex_generative` download.
   - **Resolved 2026-11-02:** downloaded `tex_generative`. The zip is 1,184,675,536 bytes (906 files) and unpacks to 1.2 GB in `models/assets/generative_textures/`. It is now part of `env/fetch_robocasa_assets.sh`.
     - Check: seeds 0–7 with `--style-ids 11..60` all loaded (styles 12, 22, 23, 30, 45, 46, 51, 57) with no asset error.
     - The scripted policy succeeded on 5 of the 8 (`runs/s3-trainstyles/trials.jsonl`). That is a load check, not a success-rate estimate.
2. **Scenes are not reproducible from the seed.**
   - Run alone, seed 2 put the tangerine left or right of the sink on different runs: 0.44 m vs 0.85 m from the gripper, giving success vs failure. Across 11 single-seed runs of seed 2 under the settings below: 5 × 0.44 m, 6 × 0.85 m (`runs/s3-scripted/{hash_*,repro_final,rep3_*,pin_*}/trials.jsonl`).
   - Other seeds (0, 4) were stable.
   - **Did not fix it:** pinning `PYTHONHASHSEED` (in a re-exec); seeding `np.random`/`random`; making RoboCasa's unseeded `np.random.default_rng()` fallbacks deterministic (`utils/placement_samplers.py:53`, `models/fixtures/fixture.py:215` and others). Those changes were removed again.
   - Cause not found. Suspect: iteration over sets of Python objects, whose order follows memory addresses.
   - Consequence: the S4 recorder must save the actual scene (model XML + `ep_meta`) with each episode rather than rely on the seed. Fixed train/test splits by seed are not trustworthy until this is fixed.
3. **Not tuned:** the grasp is the plan's deliberate floor (top-down at the object's position, no yaw alignment), and these are its numbers.

## What blocks the next session (S4, LeRobot recording)

- ~~Decide whether to download `tex_generative`~~: done 2026-11-02 (see "What broke" 1). Train-split styles 11–60 now load.
- Record the scene XML + `ep_meta` per episode, because seeds don't pin scenes.
- Fix the gripper sign / rotation / delta conventions once in `ie_metrics/definitions.py` before recording (`docs/environment.md`, last trap).
