# Dec 4 "Friday fixes" session: results

Full write-up, figures and commands: `results/2026-12-04/report.md` (summary at the top, then one section per item).
This file is the short version for the planning notes. Every number was produced by a run this week; nothing was estimated.

## What ran
- Reconstruction → settle pipeline made general (no per-scene settings): `probes/g_clip.sh` → `g_pipeline.sh`.
  SimFoundry with FLUX + Qwen locally, $0, `SPEND_CAP=0`.
- Stacking: lift rule (rejected, §6e); REST3D-style sampled pose search vs Real2Sim stage 1 (§6f); convex-hull
  colliders, now the default (§6g).
- Invented objects: the threshold only works with `s6_upsample.include_invalid=false` (§6h).
- Repeatability: SimFoundry seeded (local patch `f48fcab`), plus best-of-3 selection (§6i).
- Second clip: EPIC `clip_B_room` through the general pipeline (§7).
- Gripper: parallel jaw + arm gravity compensation in the DROID replay (§4b); tried on PennPAL and RAIL.
- Whole video: multi-view object placement using the camera poses that SimFoundry's Depth Anything 3 stage already
  estimates (§8). Now in `g_clip.sh` / `g_pipeline.sh`.

## Numbers (with denominators)
- **Settle, EPIC 1096:** 1 of 5 objects move > 2 cm, chosen seed (last week 4 of 4).
- **Reference IoU after settle, EPIC 1096, 4 reference masks** (last week 0.166):

  | | seed 0 | seed 1 | seed 2 |
  |---|---|---|---|
  | snap only | 0.344 | 0.266 | 0.259 |
  | with multi-view fit | 0.545 | 0.316 | 0.331 |

  Three unseeded runs on identical input ranged 0.223–0.352.
- **Best-of-3:** the scorer, which never sees the references, ranked seeds in the same order as the references in
  2 of 2 sets.
- **Held-out views (§8):**
  - hand-picked split: +0.04 in 3 of 3 seeds;
  - automatic split: −0.019 to +0.005.
- **Seeding:** stage-6 images were byte-identical on a repeat of seed 0. Stages 7–8 were not repeated.
- **Gripper, plain success (no assist):**

  | Scene | Successes |
  |---|---|
  | PennPAL, demo-calibrated scale | 3 of 7 squeeze settings (20–40 N per pad) |
  | PennPAL, scale as reconstructed | 0 of 5 |
  | RAIL | 0 of 10 |

  The 2F-85 model still blows up: 649 N peak, tape thrown.
- **Clip B:** 3 objects built, 1 of 3 moves. The multi-view step had nothing to fit: frames are about 3 s apart and the
  camera moves about 1 m between them.

## Versions
| | |
|---|---|
| data-engine-SOL | branch `nov-recon-molmo-goalscript`; see the final commit of this session |
| SimFoundry | local `f48fcab` (seeding patch) |
| robosuite | `third_party/robosuite` `5ce6643f` |
| MuJoCo / trimesh | 3.3.1 / 5.2.1 |
| GPU | RTX 4090, driver 580.95.05, shared |

## Compute and cost
- **GPU time:**
  - §6i seeds: 68 min, peak 18,408 MiB;
  - §6h and §7 runs: see the report;
  - §8 masks: 12 s.
- **Waits:** `gpu_wait.sh` yielded to another user twice (about 2 min each).
- **Everything else:** CPU.
- **Cost:** $0.

## What broke
- SimFoundry's shipped `include_invalid: true` silently disables the invented-object threshold.
- SimFoundry stages 6 and 8 were unseeded, so runs were not repeatable. Patched.
- The DROID replay's per-step joint reset let gravity ratchet held objects out of the grip. Fixed with `--arm-gravcomp`;
  the earlier Fix 4 runs had this bug.
- robosuite's 2F-85 model is unstable on contact under a kinematic arm.
- The multi-view fit without a no-overlap term pushed objects into each other. The voxel-shell version still let the
  hull colliders overlap 53 mm (seed 0).
- A collider-based overlap check was written, but its run was stopped when GPU time ended, so it is unevaluated.

## What blocks the next session
1. **Object placement accuracy** (a few cm in depth and sideways) is what stops grasps now. The next steps:
   - check overlap on the colliders (code written, not run);
   - run DA3 on denser frames near the input frame (needed for clip B and EgoDex-like clips);
   - a label-free 3D metric from DROID: distance from the reconstructed object to where the real gripper closed.
2. **Mesh quality:** the CLAUDE.md plan is to ground objects to RoboCasa assets (Stage B). SimFoundry's generated meshes
   are rough, and bad ones are thrown by physics.
3. **Evaluation:** only one hand-referenced frame (EPIC 1096). More labelled frames are needed before any IoU difference
   under about 0.1 can be trusted.
4. **GPU access:** no longer available to this work, as of Dec 4.
