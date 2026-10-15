# S1 + S2 results (2026-10-14 → 15)

**S1 (M0): PASS, with one blocker for S3** (a fixed-base Panda can't reset in a RoboCasa kitchen at the pinned SHA).
**S2: done.** All 45 clips extracted, auto-scored and in a review sheet waiting for hand-scoring. Total Gemini spend: **$0.13**.

## Hardware and environment
- 1× RTX 4090 24 GB, driver 580.95.05, CUDA 13.0, 32 cores, 62 GB RAM. Shared box: user `mellon` runs CARLA at ~90–99% GPU utilisation throughout.
- EGL device 0 = RTX 4090; EGL device 2 = Mesa **llvmpipe** (software), so `MUJOCO_EGL_DEVICE_ID=0` must be set explicitly.
- Sim env `ie` (`env/install.sh`, `env/pip-freeze-ie.txt`): Python 3.11, robosuite `5ce6643f` (master, reports 1.5.2), robocasa `4f8a2980` (1.0.1), mujoco 3.3.1, numpy 2.2.5, trimesh 5.1.1, ompl 2.0.1.
  - **Deferred:** `lerobot==0.3.3` and `tianshou==0.4.10`. `import robocasa` doesn't need them, and lerobot pulls in ~5 GB of torch. lerobot must be installed in S4.
- Extraction env `ie-extract`: Python 3.11, google-genai 2.30.1, pydantic 2.14.1, rapidfuzz 3.14.6, pandas.
- RoboCasa assets (`env/fetch_robocasa_assets.sh`): textures, lightwheel fixtures, objaverse and lightwheel objects, **9.6 GB on disk** (zips deleted).
  - Skipped `objs_aigen` (5.8 GB) and `tex_generative` (1.2 GB). The pinned robocasa has no documented "lite" set.
- EPIC-100 annotations at `ea8b404`. 5 videos used (P01_108, P02_116, P03_118, P04_108, P11_109; 2.2 GB) and **deleted after cutting**.

## S1: M0 environment
| Check | Result | Evidence |
|---|---|---|
| Kitchen renders headless | **PASS** | `PickPlaceCounterToCabinet`, layout 1 / style 1, 100 steps, 256² frames in 1.6 s. Per-frame pixel std min 68.2 vs. noise floor 5. Frames in `docs/sessions/s1-frames/`. |
| On the GPU, not software | **PASS** | `GL_RENDERER = NVIDIA GeForce RTX 4090/PCIe/SSE2`, and the probe asserts it isn't llvmpipe. `nvidia-smi pmon` lists the render process as a graphics client on GPU 0, but shows "–" for its SM%, probably because CARLA's load dominates. |
| trimesh probe (robosuite #798) | **No corruption reproduced** | `top` vs. no-trimesh: bit-identical. `after` vs. no-trimesh: max difference 1/255, mean 5e-8 (`s1-frames/trimesh_compare.json`). **pyglet isn't installed**, so the #798 trigger path can't fire here. Rerun if pyglet arrives as a dependency (e.g. via lerobot). Keep importing trimesh first anyway. |
| `import ompl` | **PASS** | 2.0.1, 7-D `RealVectorStateSpace` built |
| Category dump | done | `data/robocasa_categories.json`: 198 object categories, **138 with models on disk** (objaverse 84 categories / 875 models, lightwheel 58 / 658; the 60 aigen-only categories are missing), 27 fixture types |

**Blocker for S3:** `robots="Panda"` (fixed base) raises `ValueError` at `env.reset()`. `Kitchen._reset_internal → EnvUtils.set_robot_base` (`robocasa/utils/env_utils.py:1609`) always writes `mobilebase0_joint_mobile_yaw`. M0 therefore ran with **`PandaOmron`**, the same Panda on RoboCasa's mobile base with the base held still. **Decision needed:**
- **(a) PandaOmron with the base frozen.** This matches the RoboCasa365 LeRobot schema, whose 12-D action includes base dims (protocol §4).
- **(b) Patch robocasa to allow a fixed base.** This diverges from upstream.

The plan's "fixed-base Franka" assumption doesn't hold at this pin.

## S2: extraction probe
**Setup:**
- Pairs: take family = verb keys {`take`, `remove`}, put family = {`put`, `insert`}, with IDs resolved from `EPIC_100_verb_classes.csv`. Each take is paired with the next put of the same `noun_class` in the same video, spanning 2–10 s.
- Train-split counts: 15,913 takes → 13,032 with a later put → 10,535 after deduplicating by put → **5,939 in span**.
- 45 clips picked round-robin from the 5 videos, cut with 1 s padding, re-encoded to 480p with no audio. **Frame alignment verified:** clip frame 69 of `P01_108_9` best matches source frame 1135 (mean abs diff 4.6, vs. ≥10.8 for neighbours).
- Model **`gemini-3.8-flash`** via the Interactions API: low media resolution, 2 fps sampling, temperature 0, thinking `low`, `store=False`. Prompt hash `85245494bc96a37f`. Run `runs/s2-probe-v1`, `DEFINITIONS_VERSION 0.1.0`.

### Automatic scores (n = 45 clips)
| Metric | Value |
|---|---|
| Valid script | 45 / 45 |
| **Verb sequence correct** (a grasp before a place) | **36 / 45 (80%)** |
| `unsupported_verb_rate` (steps) | 12 / 166 (7%) |
| **`object_arg_accuracy`** (manipuland → EPIC class = take's class) | **32 / 45 (71%)** |
| Target accuracy (puts that name a target) | 12 / 24 (50%) |
| Grasp within the take segment ±5 / ±15 / ±30 frames | 34 / 36 / 41 of 45 |
| Release vs. the put's end ±5 / ±15 / ±30 frames | 3 / 12 / 26 of 45 |
| Gemini cost | **$0.1285** (48,444 input + 24,575 output tokens, 45 calls) |

Reading these:
- **The object and target scores are strict EPIC-class matches.** EPIC files *tupperware* under class `box`, so "plastic container" scores wrong on 2 objects (P11_109_6, _13) and **8 of the 12 target misses** (all P02_116 clips). Counting container ≡ box would give objects 34/45 and targets 20/24. That isn't applied, because changing a definition needs a version bump and your hand-scores should decide it first.
- **Release timing is biased, not noisy.** Predicted release is a median **21 frames (0.4 s) before** EPIC's put end (IQR −35 to −7). The annotated put segment ends after the hand withdraws, while the model marks the moment of letting go. Grasp is a median 25 frames after the take starts, which is inside the segment.

### Most common extraction failures
1. **Food identity confusion.** "Pie" was called cookie or bun: P02_116_4, _6, _8, _12, _16 (5 clips, all the same pie from one video). "Cocktail stick" was called cheese (P04_108_61).
2. **Clip starts mid-action, so no grasp.** The script begins at `place`: P01_108_34, P04_108_15. In P03_118_18 and P04_108_58 it stops at the grasp, so there's no place.
3. **Pick-and-place verbs marked `unsupported`.** "lift" (P01_108_29), "take off" (P03_118_0), "close" (P03_118_39) and "wipe hands with" (P01_108_63) broke the sequence. The prompt should map lift/take-off to grasp.
4. **Container taxonomy mismatch** (tupperware = EPIC `box`). See above: P11_109_6, P11_109_13 and the P02_116 targets.
5. **Several objects in one clip.** P11_109_26 interleaves two glasses, so a place comes before a grasp.

### Groundability, over all train segments (`data/probe/groundable_nouns.json`)
Rule: frozen synonym table in `ie_metrics/definitions.py`, then exact string, then fuzzy match (rapidfuzz ≥ 90; the only fuzzy hit was grape → grapes), else discarded. Targets go to a fixture table, or to an object category that can act as a receptacle.

| | on disk (138 categories) | full list (198) |
|---|---|---|
| Manipuland, per noun class | 99 / 270 (37%) | 118 / 270 (44%) |
| **Manipuland, weighted by take segments** | **12,443 / 15,913 (78%)** | 12,792 / 15,913 (80%) |
| Target, puts that name one | 3,462 / 4,474 (77%) | same |
| Puts with **no** target noun | 10,767 / 15,241 (71%) | same |
| **Pair fully groundable, strict** | **958 / 5,939 (16%)** | 988 / 5,939 (17%) |
| **Pair fully groundable, unnamed target = counter** | **4,649 / 5,939 (78%)** | 4,731 / 5,939 (80%) |

- **The skipped aigen bank costs about 2 points.** Its biggest losses are pasta, tofu, butter, chilli and courgette.
- **Top discarded manipulands** are mostly deformables and non-objects: cloth 352, skin 178, paper 163, towel 145, rubbish 121, hob 109, leaf 104, glove 103.
- **Top discarded target:** bin (235; RoboCasa has no bin).
- **The corpus-size question is a policy one.** 71% of puts don't name a target, and treating those as "on the counter" moves the usable-clip rate from 16% to 78%.

## Hand-scoring
`runs/s2-probe-v1/review.html` is self-contained (frame strips inlined) and has a verdict per clip. Verdicts autosave in the browser and export as CSV; `review.csv` is the same table. **No hand-scores yet.**

## What broke along the way
- **The free-tier key allows 20 requests per day for `gemini-3.8-flash`.** The SDK silently honoured a 7-hour `Retry-After`, so calls hung. Fixed: SDK retries are limited to 503, there's a 120 s timeout, and the run stops on a daily-quota error. S2 ran on a paid key. Note that free-tier content may be used by Google, and EPIC is licensed non-commercial.
- Two of my background helpers matched their own command lines with `pgrep`/`pkill -f`. This delayed clip cutting; it didn't affect results.

## What blocks S3
1. **Robot choice** (above): PandaOmron with a frozen base, or patch robocasa for a fixed Panda.
2. **Target policy for puts with no target noun.** Default to the counter or not; this sets the corpus size (16% vs. 78%).
3. Your hand-scores on the 45 clips, to settle the container/box question and whether the extractor is good enough for S5. That's not blocking S3 itself, which uses a hand-written script.
4. S4 needs `lerobot==0.3.3` installed in `ie`, and the gripper-sign convention fixed in `definitions.py`.
