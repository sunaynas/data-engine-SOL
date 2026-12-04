# Friday fixes for the Dec 4 Mellon meeting

Status as of **2026-12-04 (Fri), final for the meeting**. GPU work stopped Fri early morning; everything below was run, nothing is estimated.
- Repo: `data-engine-SOL`, branch `nov-recon-molmo-goalscript`. Code for Fixes 1–4 is at `1bec762`.
- Last week's report: `results/2026-11-23/report.md`. Every "last week" number below was re-run through this week's probe on last week's run dir, and it reproduces last week's figures (board 6.34 cm, rack 3.23 cm, IoU at start 0.502 vs 0.501).
- Machine: RTX 4090 24 GB, shared; about 950 MiB in use by another process at the start. Disk: **235 GB free** (`df -h /`, 87% used).
- Fixes 1–4 and §6b–6c ran on CPU (EGL for rendering only). From Tue, SimFoundry reruns (§6d, §6h) used the GPU, after checking `nvidia-smi` (no other user at the start). No paid calls all week.

## Summary for Mellon (one page)
- **$0 all week.** FLUX + Qwen run locally; no Gemini or other paid calls (`SPEND_CAP=0`).
- **One command, no per-scene settings:** clip → SimFoundry (frame chosen by its own heuristic) → settled MuJoCo scene
  (`probes/g_clip.sh`). Run on two EPIC clips (frame 1096, `clip_B_room`).
- **Scenes now hold still.** Convex-hull colliders + a sampled pose search with physics in the loop (§6f–6g): on EPIC
  1096, 1 of 5 objects moves > 2 cm when physics starts (last week 4 of 4); the colander stays on the wok.
- **Reconstruction match to the frame** (reference IoU after the settle, EPIC 1096; last week 0.166):
  - single SimFoundry runs vary widely (0.223–0.352, §6h); now seeded and repeatable (§6i);
  - best-of-3 seeds, scored without the references, picks the seed that is best on the references (2 of 2 sets, §6i);
  - using several frames of the video to place objects (§8): **0.344 / 0.266 / 0.259 → 0.545 / 0.316 / 0.331**
    on the three seeds (3 of 3 up). On held-out views the gain is +0.04 with one frame split and flat with another.
- **Gripper (§4b): first plain pick-and-place in sim** (tape into the plate, no assist) with a simple parallel jaw and a
  replay bug fixed (the arm sagged under gravity inside each step). It needs the object where the real one was: 3 of 7
  squeeze settings succeed with a demo-calibrated scale; 0 of 5 in the scene as reconstructed; 0 of 10 on RAIL.
- **Main blockers now:** object placement is off by a few cm (depth and sideways), which is what stops grasps;
  generated meshes are rough (rack, rice cooker) and bad ones still get thrown by physics; evaluation rests on one
  labelled frame, and silhouette IoU from the input camera cannot see depth errors.
- **Open questions** are at the end (gripper model, demo-calibrated scale, ~1 GPU hour per frame for best-of-3,
  invented objects, collision shapes under reconstructed visuals).

## Status

| # | Item | Status | Headline | Where |
|---|---|---|---|---|
| 1 | Objects start inside counter/wall | **done, not fixed** | Snap (A) removes the environment overlap for the rack (40.7 → 0 mm into the counter) and halves it for the board (wall 18.5 → 12.0 mm). It does not stop motion: still **4/4** move > 2 cm. Push-out (B) clears all overlap but needs a 12 cm push for the board. New cause: the rice cooker mesh has no flat base and tips over in every variant. | §1 |
| 2 | Objects start inside each other | **done, partly fixed** | SimFoundry's hulls do **not** fill the rack cavity (0.3–3% of it). With 5 mm boxes, the worst object–object overlap goes 30.5 → 19.5 mm (stand-in), but settling is 18× slower and 5/6 still move. The rest is real surface intersection, i.e. reconstruction error. Finer CoACD throws the colander 1.3–2.3 m. | §2 |
| 1+2 | Combined | **done** | SAM 3 scene: max object–object overlap 24.6 → 13.9 mm; still 4/4 move. | §2 |
| 3 | Size prior instead of stereo | **done, fails** | PennPAL plate: s = 0.99 against stereo 0.86, position error 10.1 → 9.5 cm, gripper still 19.8 cm from the tape. RAIL (toy objects): s = 1.14 / 2.69 where the calibration says 0.69. EPIC: s = 1.20 / 1.22 where the snap says 1.43 / 0.90. | §3 |
| 4 | Sim gripper drops the object | **done, not fixed** | Default gripper: per-finger contact force peaks at **1,427 N**, 6× the 2F-85 maximum of 235 N; the tape is squeezed out at 4.1 m/s. 10 variants (force limit, friction, condim, noslip): **0 plain successes**. The in-spec grips (153–158 N max) don't lift the tape, and 4/10 runs eject the tape or go unstable. | §4 |
| **4b** | **Gripper, second try (added Thu night)** | **first plain success, with a calibrated scene** | Replaced robosuite's 2F-85 linkage with a plain parallel jaw (coupled pads, constant squeeze 20–100 N per pad, ~80 mm/s closing) and found a replay bug: the arm sags under gravity inside each physics step and is reset after it, which ratchets a held object out of the grip (bench: 2.7 cm/s slip; fixed with arm gravity compensation). With both, and the scene scaled so the tape is where the demo grasped it (s = 0.90, uses the demo), the tape is picked up, carried and dropped in the plate with no assist: **3 of 7** squeeze settings succeed (20, 30, 40 of 20–100 N per pad), peak 141 N per pad (2F-85 spec ≤ 235 N). **Uncalibrated scene: 0 of 5** (fingers reach only the top 1.2 cm of the tape). The 2F-85 in the calibrated scene still blows up (649 N, thrown). **RAIL (carrot → pot): 0 of 10**: the pads never reach the carrot (≈3.5 cm sideways error the calibration can't fix). | §4b |
| 5 | Background mesh | **done (visual only)** | Textured mesh from the frame's per-pixel depth; hidden regions filled from the counter/wall planes and SimFoundry's object-removed image. Lines up with the frame from the input camera. Not yet removed: the person's arm (no hand mask), and black seams at depth jumps. | §6c |
| 6 | FLUX for image editing | **done (gate accepted by you Tue)** | FLUX.1-Kontext-dev runs locally for SimFoundry's object removal and completion: 2.4 GB peak GPU with per-layer offload, ~78 s per call. | §6d |
| 7 | SceneRig vs SimFoundry | **blocked** (SAM 3D gate: NO; Isaac EULA: NO) | | Blocked |
| **6b** | **Collision proxies + levelling (added Mon night, after Fixes 1–4)** | **done; the stand-in scene settles** | Stand-in: **1/6** objects move > 2 cm after placement (last week 5/6); only the invented frying pan moves. SAM 3: 2/4 (last week 4/4): the colander's support, the wok, was not reconstructed, and the board slides 5 cm. SAM 3 IoU after the settle **0.436** (last week 0.166). The visual meshes are unchanged. | §6b |
| **6c** | **General pipeline, no per-scene inputs (added Tue)** | **done on EPIC 1096; GPU steps waiting** | Same code and constants for every scene. EPIC 1096 (SAM 3 scene): **2/4** move > 2 cm after placement (last week 4/4); IoU start / after **0.463 / 0.266** (last week 0.502 / 0.166). The two that move are flagged, not hidden: SimFoundry's colander mesh (fused with the missed wok, snapped to 1.43×) starts 209 mm inside the rack, beyond the 3 cm push cap. Upstream SimFoundry still ran with hand-typed arguments; rerun with defaults needs the GPU. | §6c |
| **6d** | **SimFoundry with no per-scene input, $0 (FLUX + Qwen), added Tue** | **done** | Object list from one fixed Qwen prompt; FLUX for removal and completion; all other SimFoundry settings default; $0, no Gemini call. **7 objects**, including the **wok** that last week's run missed. Settle: **5/7** move (on last week's 4 objects: 2/4 vs 4/4). IoU start / after **0.445 / 0.290** (last week 0.502 / 0.166). Colander thrown 1.1 m off the wok (both got solid boxes); 2 junk objects (drain strainer 2 cm, trash bag 5 cm). | §6d |
| **6e** | **Stack rule (lift past the 3 cm cap), added Thu** | **tried, rejected** | Clears every overlap (58 → 0 mm) but lifts objects out of their image position: IoU at start 0.445 → 0.262, and the colander still falls. Off in the pipeline. A 3 cm minimum-size rule was kept (drops the 2 cm drain strainer). | §6e |
| **6f** | **Two published settle methods, added Thu** | **done** | Reimplemented a REST3D-style sampled 6-DoF pose search (MuJoCo in the loop) and Real2Sim stage 1 (SDF penalties on a support graph). Only the sampled search keeps the colander in the scene (moves 0.11 m vs 1.00 m); Real2Sim stage 1 leaves the 58 mm overlap. The input frame shows the wok and colander are **upside down**, the colander resting on the wok's dome: the wok's box collider was the problem. | §6f |
| **6g** | **Convex-hull colliders + sampled search, added Thu** | **done; now the pipeline default** | Hulls cut the colander/wok overlap 58.3 → 1.8 mm. With 1 s rollouts the colander stays on the wok over 3 seeds (moves 3–6 cm); mean IoU after the settle **0.31–0.35** (§6d 0.290, last week 0.166). 3/6 still move > 2 cm. Pipeline end to end: 73 s on CPU. | §6g |
| **6h** | **Invented objects; SimFoundry repeatability, added Thu** | **done** | The flat "cutting board" is not in the photo: FLUX painted it in when erasing the rack. With SimFoundry's 0.15 threshold **and** `include_invalid=false` (the shipped config ignores the threshold), the invented board and the drain strainer are gone. **Three runs of stages 6–12 on identical input differ widely** (mean IoU at start 0.23–0.42; wok IoU 0.04–0.62), so single-run IoU is uncertain by about ±0.2. The settle holds in all three. | §6h |
| **6i** | **Seeded SimFoundry + best-of-3, added Thu night** | **done** | Two randomness sources were unseeded (stage 6 FLUX, stage 8 restarts); seeded them in SimFoundry (`f48fcab`): seed 0 run twice gives **identical** stage-6 images. Best-of-3 keeps the seed whose settled scene best matches SimFoundry's own masks (no reference masks used). It picked **seed 0**, which is also best on the reference IoU (after settle **0.344** vs 0.266 / 0.259); same order on the three unseeded runs. Picking costs 3 min CPU after ~3 × 20 min GPU. | §6i |
| **7** | **Second clip, whole clip with no per-scene input, added Thu** | **done** | EPIC `clip_B_room`: frame chosen by SimFoundry's heuristic; 3 objects (plate, knife labelled "lid", hob); the 0.15 rule rejected a FLUX-invented green disc. Settle: 1/3 move > 2 cm (max 2.1 cm), deepest start overlap 1.3 mm. Only 3 of ~8 counter objects are built. No IoU (no reference masks). | §7 |
| **8** | **Whole video: place objects using several frames (added Fri early)** | **done on EPIC 1096, 3 seeds** | SimFoundry's stage 2 (Depth Anything 3) already estimates camera poses for 15 frames; only one was used. SAM 3 masks in the other frames + a 5-number fit per object (position, size, heading). On frames held out of the fit, IoU rises in **3 of 3 seeds** (0.474→0.518, 0.464→0.505, 0.502→0.538) and the deepest object overlap drops in 3 of 3 (11.5→1.2, 25.0→1.6, 20.6→8.8 mm). After the physics settle it helps seed 0 (reference IoU 0.344→**0.404**, wok no longer lost) but not seeds 1–2 (0.266→0.279, 0.259→0.232): bad meshes still get thrown. Now in `g_clip.sh` / `g_pipeline.sh` with a fixed frame rule and a no-overlap term: reference IoU after settle **0.545 / 0.316 / 0.331** vs 0.344 / 0.266 / 0.259 (3 of 3 up); held-out views flat; seed 0's collider overlap worse (53 mm). Clip B: nothing to fit (frames 3 s apart). | §8 |
| — | Task 2 board swap + grasp | **not run**: condition not met | The board does not stay put in any variant; best is 6.2 cm, upright. | §1 |

## 1. Objects start inside the counter or wall

**Problem.** Object poses and the fitted counter and wall disagree by 1–4 cm, so the settle pushes objects out.

**Cause, found this week.** SimFoundry's stage 8 fits each object to `s5_scene/metric_depth/iter_<k>.npy` (`8_match_object_poses.py:386`). That is depth re-estimated on the *inpainted* image after earlier objects were erased. The counter and wall (§2b last week) are fitted to `s4_frame/image_2_pc_denoised.ply`, the depth of the original frame. So objects and surfaces came from two different depth estimates.

**A: snap to the frame's depth** (`probes/f1_snap.py`).
- **Mask:** each object's SAM 3 `removal_mask` (the one stage 8 uses), mapped to 448×252 exactly as stage 8 does: pad to the mask aspect ratio (34 px), resize, unpad. Masks of earlier objects are subtracted, then the mask is eroded by 2 px.
- **Points:** the s4 cloud points inside that mask.
- **Fit:** ICP for scale + translation, same code as last week's DROID snap. A second fit with rotation is kept only if its residual is lower.
- **Check:** the masks overlay the frame correctly (`runs/f1a-snap-sam3/snap_masks_overlay.png`).

| Object (SAM 3 scene) | depth pts | RMS at SimFoundry pose (mm) | ICP scale | RMS after (mm) | rotation used | centre shift (cm) |
|---|---|---|---|---|---|---|
| colander + spatula | 3143 | 20.9 | **1.43** | 12.6 | no (with rotation: 13.7) | 3.2 |
| dish rack | 2724 | 12.3 | 0.79 | 7.2 | yes, 5.2° | **10.6** (toward the camera) |
| cutting board | 3283 | 4.0 | 0.90 | 2.4 | yes, 4.1° | 1.3 |
| rice cooker | 3964 | 4.9 | 0.99 | 3.1 | yes, 3.8° | 0.7 |

- The colander scale is inflated: its mask and mesh include the spatula.
- In the stand-in scene, the invented frying pan has only **7** depth points, below the 200 minimum. It was not snapped and is counted, not dropped.

**B: push out by the smallest translation** (`probes/f1_settle.py --variants push`).
- Objects are placed bottom-up.
- For each object, the first collision-free translation is found by searching shells from 0 to 20 cm in 2 mm steps, 256 directions per shell, against the environment and the objects already placed. 1 mm is added.
- No rotation, no damping.

**Results.** Raw 2 s settle, Nov 23 physics (`r1_settle.PHYS`). The SAM 3 scene is the main scene. Displacement and rotation are measured from the start pose.

| SAM 3 scene | **last week** | A: snap | B: push-out | A then B |
|---|---|---|---|---|
| max initial overlap, colander (mm) | 6.4 (rack) | 36.4 (rack) | 0 | 0 |
| max initial overlap, dish rack (mm) | **40.7 (counter)** | 36.4 (colander; counter 0) | 0 (push 4.3 cm) | 0 (push 13.1 cm) |
| max initial overlap, cutting board (mm) | 24.6 (rack), 18.5 (wall) | **12.0 (wall; rack 0)** | 0 (push **12.1 cm**) | 0 (push 1.5 cm) |
| max initial overlap, rice cooker (mm) | 14.7 (shelf) | 7.1 (shelf) | 0 (push 1.7 cm) | 0 (push 0.9 cm) |
| displacement / rotation: colander | 7.0 cm / 51° | 6.0 / 24° | 11.3 / 51° | 13.0 / 48° |
| displacement / rotation: dish rack | 3.2 / 3° | 5.7 / 17° | **1.1 / 3°** | 21.3 / 34° |
| displacement / rotation: cutting board | 6.3 / 47° | 9.6 / 50° | 16.7 / 48° | **6.2 / 3°** (slides down the wall, stays upright) |
| displacement / rotation: rice cooker | 81.0 / 129° | 79.4 / 116° | 95.4 / 113° | 80.6 / 114° |
| **objects moving > 2 cm** | **4/4** | 4/4 | 3/4 | 4/4 |
| mask IoU, start / after settle (mean over 5 refs) | **0.502 / 0.166** | 0.496 / 0.126 | 0.396 / 0.139 | 0.346 / 0.125 |

- Last week's report gave 0.50 / 0.22 for the plane-only SAM 3 scene. This table's "last week" column is the SAM 3 scene **with** last week's environment colliders. Its after-settle IoU of 0.166 was not in last week's report: it was scored this week on last week's model.
- Stand-in scene, same columns. Last week: 5/6 moved, IoU 0.582 / 0.428. B: 5/6, 0.528 / **0.470**, the best stand-in IoU after settling. A: 6/6, IoU 0.629 / 0.458 (serial re-run, same as the parallel run). A then B: 6/6; the rack cannot be cleared within 20 cm and is left in place, counted as unresolved.
- Files: `runs/f1-settle-{sam3,standin}/<lastweek|A>/<raw|push>/settle.json`, `iou_*_overlay.png`, `settle_*.mp4`.

**Why it still moves.**
- **Rice cooker (moves 79–95 cm in every variant):** it tips over from rest. Tilt grows smoothly from 0° to 83° over 0.7 s, on 1–2 contact points, with no push. The hull facet under its centre of mass is tilted 14°. Its nearest statically stable facet is 15° from the reconstructed "down" and only **10 cm²** (`probes/f1_stable_facets.py`, `f1_base_tilt.py`). The generated mesh has no flat bottom, so it cannot stand. This is a mesh-generation (unseen bottom) problem; neither snap nor push can fix it. The colander's nearest stable facet is also small (4 cm², 24° off).
- **Cutting board:** after the snap it sits where the depth sees it, but its hidden lower edge has nothing under it in the sim. It drops 6.2 cm and then stays upright against the wall (A then B). It still misses the ≤ 2 cm condition, so the **Task 2 swap and grasp were not run**.
- **B's cost:** a board wedged between the wall and the rack needs a 12 cm translation to clear both, and then it falls.

**Command and git SHA:** `1bec762`.
```bash
~/miniconda3/envs/ie/bin/python probes/f1_snap.py --env-spec runs/r3-env/r1-simfoundry-sam3-mjcf/scene_spec.json --out runs/f1a-snap-sam3
```
```bash
~/miniconda3/envs/ie/bin/python probes/f1_settle.py --spec runs/f1a-snap-sam3/scene_spec.json --variants raw push --bodies '{"colander":"o0","dish rack":"o1","cutting board":"o2","rice cooker":"o3"}' --out runs/f1-settle-sam3/A
```
```bash
~/miniconda3/envs/ie/bin/python probes/f1_settle.py --spec runs/r3-env/r1-simfoundry-sam3-mjcf/scene_spec.json --variants raw push --bodies '<same>' --out runs/f1-settle-sam3/lastweek
```
The stand-in scene uses the same commands with `runs/r3-env/r1-simfoundry-mjcf`, `runs/f1a-snap-standin`, and bodies `{"cutting board":"o4","rice cooker":"o5","wok":"o1","colander":"o0","dish rack":"o3","frying pan (no real object)":"o2"}`.

## 2. Objects start inside each other

**Finding first.** SimFoundry's CoACD hulls (threshold 0.05, ≤ 32 hulls, `asset_conversion_utils.py:732`) **do not fill the rack's cavity**.
- Of the grid points inside the rack's convex hull and more than 1.5 cm from its visual surface, the hulls contain 0.3% (SAM 3 scene) and 3% (stand-in).
- In a drop test (3×3 grid of 3 cm cubes into the rack alone), the cubes rest on the rack's grid deck with the original hulls and with boxes alike.
- The generated SAM 3 rack is a shallow tray whose deck sits 12–15 cm above its lowest point.
- So the nested objects overlap the rack's *actual surface*, not filled hulls. Collision shapes can only remove the extra hull thickness.

**What was tried** (`probes/f2_collision.py`, applied to the colander and the rack):

| Collision variant | parts (colander / rack) | build time | SAM 3: max obj–obj overlap (mm) | SAM 3: moved > 2 cm | SAM 3: IoU start / after | stand-in: max obj–obj overlap (mm) | stand-in: moved > 2 cm | stand-in: IoU start / after | settle physics time, SAM 3 / stand-in (s) |
|---|---|---|---|---|---|---|---|---|---|
| **last week** (CoACD 0.05, ≤ 32) | 32 / 32 | — | **24.6** | **4/4** | 0.502 / 0.166 | **30.5** | **5/6** | 0.582 / 0.428 | 0.08 / 0.44 |
| (a) CoACD 0.02, ≤ 128 | 128 / 128 | 34–67 s per object | 17.1 | 4/4 (**colander thrown 1.34 m**) | 0.502 / 0.073 | 25.8 | 5/6 | 0.582 / 0.367 | 0.08 / 0.78 |
| (a) CoACD 0.01, ≤ 256 | 256 / 256 | 43–109 s | 17.1 | 4/4 (**colander 2.34 m, rack 1.45 m**) | 0.502 / 0.000 | 17.8 | 5/6 | 0.582 / **0.524** | 0.06 / 0.89 |
| (b) boxes from 1 cm surface voxels | 208 / 543 (stand-in 272 / 618) | < 1 s | 18.6 | 4/4 (board 1.24 m) | 0.502 / 0.278 | 24.9 | 5/6 | 0.582 / 0.420 | 0.40 / 1.47 |
| (b) boxes from 5 mm surface voxels | 809 / 3119 (1074 / 3115) | < 2 s | 15.0 | 4/4 | 0.502 / 0.089 | 19.5 | 5/6 | 0.582 / 0.442 | 0.98 / **7.8** |

- **Stand-in rack pairs, last week → 5 mm boxes:** rack–colander 28.0 → 13.2 mm; rack–frying pan 30.5 → 13.1 mm; rack–wok 1.8 → 4.3 mm.
- **Finer CoACD:** thin sliver hulls that start 7 mm inside the rack are ejected (a contact blow-up). Boxes don't blow up.
- **The colander** was converted alongside the rack. Its interior was never filled either (0%).
- **Figures:** `runs/f2-coll-*/<variant>/drop_o*/collision_views.png` (rows: top, oblique; columns: visual, collision). Drop results: `drop.json`. With the original hulls the stand-in rack's cubes reach within 2–5 cm of its base, the same as with boxes.

**Fixes 1 + 2 combined** (snap + 5 mm boxes on colander and rack; `runs/f12-settle-*`):

| | last week | Fix 1A | Fix 2 (5 mm boxes) | **Fix 1A + 2** | Fix 1A + 2 + push-out |
|---|---|---|---|---|---|
| SAM 3: max obj–obj overlap (mm) | 24.6 | 36.4 | 15.0 | **13.9** | 0 |
| SAM 3: moved > 2 cm | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 |
| SAM 3: IoU start / after | 0.502 / 0.166 | 0.496 / 0.126 | 0.502 / 0.089 | 0.496 / 0.141 | 0.295 / 0.105 |
| SAM 3: displacement colander / rack / board / rice cooker (cm) | 7.0 / 3.2 / 6.3 / 81.0 | 6.0 / 5.7 / 9.6 / 79.4 | 11.3 / 6.2 / 15.0 / 78.5 | **4.5 / 4.2** / 10.6 / 79.6 | 12.8 / 21.0 / 6.2 / 80.6 |
| SAM 3: settle physics (s) | 0.08 | 0.26 | 0.98 | 5.93 | 0.27 |
| stand-in: max obj–obj overlap (mm) | 30.5 | 44.1 | 19.5 | 27.4 | 13.6 (an object that could not be cleared within 20 cm is left in place) |
| stand-in: moved > 2 cm | 5/6 | 6/6 | 5/6 | 6/6 | 5/6 |
| stand-in: IoU start / after | 0.582 / 0.428 | 0.629 / 0.458 | 0.582 / 0.442 | 0.629 / 0.379 | 0.394 / 0.308 |
| stand-in: settle physics (s) | 0.44 | 0.67 | 7.8 | 11.3 | 7.5 |

**Reading.** Neither fix, nor both together, gets any object under 2 cm except the stand-in rack, which already stayed put last week. The overlaps that remain are between surfaces that are really there: the colander, wok and pan meshes intersect the rack's deck. That comes from per-object pose and scale errors (snap scale 1.3–1.4 for colander and wok, against 0.8–1.0 for the others), not from collision shapes.

**Command and git SHA:** `1bec762`.
```bash
~/miniforge3/envs/simfoundry/bin/python probes/f2_collision.py --spec runs/r3-env/r1-simfoundry-sam3-mjcf/scene_spec.json --objects o0 o1 --method <original|boxes|coacd> [--voxel 0.005] [--threshold 0.02 --max-hulls 128] --out runs/f2-coll-sam3/<variant>
```
```bash
~/miniconda3/envs/ie/bin/python probes/f2_viz_drop.py --spec runs/f2-coll-sam3/<variant>/scene_spec.json --body o1 --out runs/f2-coll-sam3/<variant>/drop_o1
```
```bash
~/miniconda3/envs/ie/bin/python probes/f1_settle.py --spec runs/f2-coll-sam3/<variant>/scene_spec.json --bodies '<as §1>' --out runs/f2-settle-sam3/<variant>
```
The combination uses the same commands with `--spec runs/f1a-snap-sam3/scene_spec.json` and output `runs/f12-sam3`. The stand-in scene uses objects `o0 o3`.

## 3. Depth on EPIC without stereo: correct from a known size

**Rule, fixed before any result was seen** (`probes/f3_size_prior.py`):
- **s** = the RoboCasa category median of the longest side / the reconstructed oriented-box longest side.
- Each object is scaled about the camera centre by s.
- Supports (the plane, or the counter/wall/floor boxes) are scaled by the median s of the corrected objects.
- Sizes come only from `robocasa_sizes.json`, regenerated with last week's probe for the categories we need: `runs/f3-sizes/robocasa_sizes.json`.
- **Uncorrected, with no RoboCasa category:** tape (PennPAL), dish rack and rice cooker (EPIC).

**Validation on DROID PennPAL against stereo** (stereo + per-object snap from last week, §5b):

| PennPAL | stereo (last week) | size prior | position error vs stereo: before → after |
|---|---|---|---|
| plate | scale **0.86** | s = **0.99** (reconstructed 0.247 m; RoboCasa median 0.245 m, range 0.231–0.257) | 10.1 → 9.5 cm |
| tape | scale 0.89 | uncorrected (no RoboCasa category) | 13.8 → 13.8 cm |

| PennPAL replay, binary grip | gripper → tape at grasp | plain | with assist |
|---|---|---|---|
| unscaled (last week) | 20.0 cm | fail | fail (never engaged) |
| one global scale from the grasp (last week) | 12.9 cm | fail | fail |
| **size prior** | **19.8 cm** | fail | fail (never engaged) |

**RAIL, not replayed:** carrot s = 1.14 and pot s = **2.69**, against last week's grasp calibration of 0.69. RAIL's objects are toys (a 12 cm "pot"), and RoboCasa sizes are real-world.

**EPIC 1096:** colander s = 1.20 and cutting board s = 1.22, so supports are scaled by 1.21. The board's longest side is 0.276 m; RoboCasa's median is 0.337 m, but its smallest board is 0.282 m. The snap in §1 found 1.43 and 0.90 for the same two objects. Settle: 4/4 move. The uncorrected rice cooker is left floating and falls 1.52 m. IoU 0.478 / 0.106, against last week's 0.502 / 0.166.

**Cause.** A category median cannot detect a 10–30% depth error when real objects vary by that much within the category:
- the PennPAL plate is smaller than every RoboCasa plate;
- RAIL's objects are toys;
- the EPIC board is near RoboCasa's smallest.

A known size needs a known *instance*, or another metric cue.

**Command and git SHA:** `1bec762`.
```bash
~/miniconda3/envs/ie/bin/python probes/r1_robocasa_sizes.py --categories plate carrot pot colander cutting_board tape dish_rack rice_cooker --out runs/f3-sizes/robocasa_sizes.json
```
```bash
~/miniconda3/envs/ie/bin/python probes/f3_size_prior.py --spec runs/d-PennPAL-mjcf/scene_spec.json --sizes runs/f3-sizes/robocasa_sizes.json --categories '{"o0":"plate","o1":null}' --out runs/f3-PennPAL-size
```
```bash
~/miniconda3/envs/ie/bin/python probes/d1_droid_replay.py --spec runs/f3-PennPAL-size/scene_spec.json --episode-dir ~/vla-recon/droid/PennPAL --karlp ~/vla-recon/droid/karlp --object o1 --container o0 --scale none --grip binary --assist <none|weld> --out runs/f3-d1-PennPAL-size-binary-<none|weld>
```
EPIC uses `--spec runs/r3-env/r1-simfoundry-sam3-mjcf/scene_spec.json --categories '{"o0":"colander","o1":null,"o2":"cutting_board","o3":null}' --out runs/f3-epic-size`, then `f1_settle.py`. RAIL uses `--categories '{"o0":"carrot","o1":"pot"}'`.

## 4. The sim gripper drops the object

**Spec bound.** Robotiq adaptive grippers product sheet, 2F-85 column: "Grip force (adjustable) 20 to 235 N"; "Closing speed (adjustable) 20 to 150 mm/s"; "Friction grip payload 5 kg". Source: robotiq.com/hubfs/Product-sheets/Adaptive%20Grippers/Product-sheet-Adaptive-Grippers-EN.pdf, copy in `data/refs/`.

**Measured now.** The replay logs per-finger contact normal force on the object while both fingers touch it. On last week's failing run (PennPAL, stereo + snap, binary grip, default gripper), reproduced exactly (gripper 6.58 cm from the tape, lift 5.1 cm):
- both fingers touch the tape for only 12 substeps (steps 57–58);
- per-finger force: median 97 N, **max 1,427 N**;
- the tape's peak speed is **4.1 m/s**.

The tape is squeezed out of the grip, a contact blow-up, not a slow slip.

**Force-limited drive** (position actuator kp 20 → 100, with a joint-torque limit F). PennPAL, stereo + snap, binary grip, plain replay. Grip force is the per-finger normal force while both fingers touch the tape.

| Variant | gripper → tape at grasp | grip force per finger, median / max (N) | tape lift | tape final displacement | tape peak speed | result |
|---|---|---|---|---|---|---|
| **last week** (kp 20, no limit) | 6.58 cm | 97 / **1,427** | 5.1 cm | 50.2 cm | 4.1 m/s | fail: squeezed out |
| kp 100, F 0.5 N·m | 6.58 cm | 39 / 158 (**within 20–235 N**) | 6.0 cm | 68.9 m | 36.7 m/s | fail: ejected |
| kp 100, F 1 N·m | 6.58 cm | — | 3.7 cm | — | 17,806 m/s | **numerically unstable** (MuJoCo: NaN in QACC) |
| kp 100, F 2 N·m | 6.58 cm | never both fingers | 0 | 0 | 0.003 m/s | fail: never grasped |
| kp 100, F 4 N·m | 6.31 cm | never both fingers | 3.3 cm | 6.2 cm | 1.6 m/s | fail |
| kp 100, F 8 N·m | 6.58 cm | never both fingers | 0 | 0 | 0 | fail: never grasped |

**Reading.** The outcome is not monotonic in the force limit: ejection, instability, then never touching. robosuite's 2F-85 is an underactuated linkage coupled by tendons (`robotiq_gripper_85.xml:15-29`). With the arm driven kinematically, a stiffer drive makes finger–object contact chaotic at a 2 ms timestep. A drive that only raises the gain is not a fix for this model.

**Single changes from the default model** (same scene and settings, plain replay):

| Variant | gripper → tape at grasp | grip force per finger, median / max (N) | tape lift | tape final displacement | tape peak speed | result |
|---|---|---|---|---|---|---|
| noslip_iterations 10 | 6.71 cm | 126 / 1,155 | 11.3 cm | 0.2 cm | 7,121 m/s | **numerically unstable** |
| pad friction 2.0 (slide) | 6.58 cm | never both fingers | 0.9 cm | 0.6 cm | 0.8 m/s | fail |
| pad condim 6, friction 1.0 / 0.01 / 0.001 | 6.58 cm | never both fingers | 1.9 cm | 2.6 cm | 1.2 m/s | fail |
| kp 20, force limit 2 N·m | 6.58 cm | never both fingers | 39.7 cm | 60.8 m | 34.4 m/s | fail: ejected |
| kp 20, force limit 1 N·m | 6.58 cm | 86 / 153 (**within 20–235 N**) | 1.0 cm | 4.9 cm | 1.1 m/s | fail |

**Result: no plain success.**
- Every in-spec grip (kp 100 / 0.5 N·m, kp 20 / 1 N·m) fails to lift the tape.
- The contact blow-up from §5b is **not gone**: it shows up as ejection or instability in 4 of 10 runs.
- No single change works, so there was no best combination to try.

**Not run:** the assisted replay for each variant, and RAIL. Last week's assisted default replay still succeeds on PennPAL (`runs/d1w-*`). The assist bypasses finger physics, so it would not separate these variants.

**Cause, as far as it was tested.** The fault is in robosuite's 2F-85 model under a kinematic arm, not in the parameters tried:
- Contact force spikes to 6× the spec maximum within one 15 Hz step.
- Results flip between "never grasped" and "ejected" as the force limit changes.

**Options, not tried:**
- a smaller timestep or implicit integration of the gripper;
- a simplified parallel-jaw model (two sliding pads with a force-limited prismatic drive) that matches the 2F-85 stroke and force;
- driving the arm with torque control instead of setting qpos.

**Files:** `runs/f4/P-<variant>/replay.json` (fields `gripper`, `grip_force_N`, `object_max_speed_mps`), `replay_real_vs_sim.mp4`.

**Command and git SHA:** `1bec762`.
```bash
~/miniconda3/envs/ie/bin/python probes/d1_droid_replay.py --spec runs/d2-PennPAL-stereo-spec/scene_spec.json --episode-dir ~/vla-recon/droid/PennPAL --karlp ~/vla-recon/droid/karlp --object o1 --container o0 --scale none --grip binary [--grip-kp 100] [--grip-force F] [--pad-friction "s t r"] [--pad-condim 6] [--noslip 10] --out runs/f4/P-<variant>
```

## 4b. Gripper, second try: parallel jaw + a replay bug (added Thu night)
**Why.** §4 ended with no plain success and three untried options; you asked to at least try to get the grip working.
(The human-hand / contact stack that would drive grasps from the video is cut until winter, CLAUDE.md; this is the
robot gripper only.) Same episode and scene as §4: PennPAL, stereo + snap, roll of tape `o1` into the plate `o0`,
binary grip command, kinematic arm replay, CPU, no assist.

**1. A plain parallel jaw** (`d1_droid_replay.py --gripper parallel`). In place of robosuite's underactuated 2F-85
linkage: two box pads (2.2 × 0.8 × 3.8 cm, like the 2F-85 fingertip) on sliding joints, placed where robosuite's 2F-85
pads are (measured from its model: 13.1 cm below the hand, open ±4.25 cm, 85 mm stroke), coupled to one drive like the
2F-85's single motor. The drive pushes with a constant force (`--pj-force`, per pad once both touch), closing speed set
by joint damping to 0.1 m/s. Bench checks (4 cm, 0.1 kg box held in the air, gravity on after the close):
- measured squeeze per pad 20.0 / 40.0 / 101.5 N for 20 / 40 / 100 N; box held (7–10 mm slip in 1.5 s); at 200 N the
  coupling lets one pad win and the box is pushed out sideways;
- the pads first pushed 2–4 cm through their joint limits (light pads, soft limits); joint armature 0.1 kg and a 4 ms
  limit time constant keep them within 1.4 mm; closing speed then 77–88 mm/s (2F-85: 20–150 mm/s).

**2. A replay bug** (`--arm-gravcomp`). The bench box first slid out of a 20 N grip at a steady 2.7 cm/s whatever the
friction settings (elliptic cone, impratio 10–100, noslip 10, stiffer pad contacts: all still dropped it). Cause: the
replay sets the arm's joint angles before every physics step; inside the step gravity pulls the arm down and the held
object with it, then the reset lifts the arm back but not the object. With gravity compensation on the robot bodies
(as a real arm controller does) the box holds. Note: the §4 runs had this bug too.

**Results** (PennPAL; s = world scale; "grasp" = scale chosen so the tape is where the demo's gripper closed, i.e. uses
the demonstration, a calibration not a prediction, as in last week's `--scale grasp`):

| Variant | s | gripper → tape at grasp | tape lift | grip per pad, median / max (N) | tape final displacement | in plate |
|---|---|---|---|---|---|---|
| §4 last week: 2F-85, default | 1 | 6.58 cm | 5.1 cm | 97 / 1,427 | 50.2 cm | no |
| 2F-85 + gravcomp | 1 | 6.58 cm | 0 | never both fingers | 0 | no |
| jaw 40 N, no gravcomp | 1 | 6.58 cm | 0.06 cm | never both | 1.3 cm | no |
| jaw 20 / 40 / 100 N + gravcomp | 1 | 6.58 cm | 0.03–0.14 cm | never both | 0.5–0.9 cm | no (0 of 3) |
| 2F-85 + gravcomp | 0.90 | 6.37 cm | 2.7 cm | 26 / **649** | **88 m** (thrown, 41 m/s) | no |
| jaw 40 N, no gravcomp | 0.90 | 1.04 cm | 3.4 cm | 37 / 146 | 13.8 cm | no (dropped) |
| **jaw 20 N + gravcomp** | 0.90 | 1.12 cm | **10.6 cm** | 20 / 141 | 29.6 cm | **yes** |
| **jaw 30 N + gravcomp** | 0.90 | 1.12 cm | **10.6 cm** | 30 / 141 | 29.9 cm | **yes** |
| **jaw 40 N + gravcomp** | 0.90 | 1.12 cm | **10.0 cm** | 37 / 141 | 20.2 cm | **yes** |
| jaw 50 N + gravcomp | 0.90 | 1.12 cm | 11.1 cm | 38 / 141 | 34.6 cm | no (carried past, stays on the finger) |
| jaw 60 / 80 N + gravcomp | 0.90 | 1.12 cm | 5.7 / 4.5 cm | 41 / 142, 39 / 142 | 12.5 / 12.6 cm | no (dropped early in the lift) |
| jaw 100 N + gravcomp | 0.90 | 1.13 cm | 11.1 cm | 37 / 142 | 36.6 cm | no (carried past, stays on the finger) |

"Never both" = both pads never touched the tape at the same time. The 141 N maxima are the first-contact impact; all
squeeze maxima of the jaw are within the 2F-85 spec (≤ 235 N).

- **What made the difference: all three of** a gripper model that doesn't blow up, the gravity-compensation fix, and
  the tape being where the real one was. Remove any one and it fails (rows above).
- **In the reconstructed scene as is (s = 1), the gripper cannot succeed:** at the grasp step the pads' bottoms are at
  0.0 cm and the tape's top at 1.2 cm, so the fingers only touch its upper rim (one pad touched it for 2 steps). This is
  the depth/scale error of §3, not a gripper problem; the success above needs the demo to fix the scale.
- **Window, not a point:** 20–40 N per pad succeed, 50–100 N fail (the grasp is one pad inside the roll's hole, one
  outside; above 40 N the roll stays hooked on the inner pad at release, or is dropped as the lift starts).
- The jaw's pads are drawn without a hand body (they look detached in the video); physics is unaffected.

**RAIL (second episode, carrot `o0` into pot `o1`, same code), run after PennPAL: 0 of 10.**

| Variant | s | gripper → carrot at grasp | carrot lift | both pads on the carrot |
|---|---|---|---|---|
| 2F-85, with / without gravcomp | 1 | 23.6 cm | 0 | never |
| jaw 40 N + gravcomp | 1 | 23.6 cm | 0 | never |
| 2F-85 + gravcomp | 0.69 | 3.1 cm | 0.03 cm | never |
| jaw 20 / 30 / 40 / 60 / 100 N + gravcomp | 0.69 | 3.1 cm | 0 | never |
| jaw 40 N, no gravcomp | 0.69 | 3.1 cm | 0 | never |

- **Why:** in the real video the fingers straddle the carrot; in the sim, at the grasp step, one pad is directly above
  the carrot (pad bottom 2.1 cm, carrot top 2.1 cm) and the other is beside it. The carrot is about 3.5 cm off along
  the closing direction and the pads stay above it. The grasp calibration only corrects distance along the camera ray,
  so it cannot fix a sideways error. RAIL's objects are toys (carrot 9.2 × 3.7 × 2.5 cm in the calibrated scene), so a
  few cm of reconstruction error is larger than the object.
- **So RAIL does not test the gripper:** the pads never reach the carrot. Like PennPAL at s = 1, it fails on where the
  object is, not on how it is held.

**Summary of §4b:** 3 successes, all on PennPAL with the demo-calibrated scale; 0 on PennPAL as reconstructed; 0 on
RAIL. The gripper and the replay bug are fixed; object placement (depth and sideways position) is now the blocker.
Figure `figures/f4b_RAIL_grasp_step64.png` (real | sim at the grasp step). Data `data/f4b-RAIL/`, runs `runs/f4b-RAIL/`.

Figure `figures/f4b_parallel_jaw_success.jpg` (steps 57, 70, 95, 122; real | sim, jaw 40 N). Video
`videos/f4b_PJ40_scalegrasp_gravcomp.mp4`. Data `data/f4b/*.json`, runs `runs/f4b/`. CPU only, ~10 s per replay.
```bash
~/miniconda3/envs/ie/bin/python probes/d1_droid_replay.py --spec runs/d2-PennPAL-stereo-spec/scene_spec.json --episode-dir ~/vla-recon/droid/PennPAL --karlp ~/vla-recon/droid/karlp --object o1 --container o0 --grip binary --gripper parallel --pj-force 40 --arm-gravcomp --scale grasp --out runs/f4b/PJ40-scalegrasp-gravcomp
```

## 6b. Keep the reconstructed look, give physics simple shapes (added after Fixes 1–4)

**Idea.** Fixes 1–4 tried to make the generated meshes physically correct and failed. We need the reconstructed meshes for visual diversity, but the physics doesn't have to use them. Each object keeps its SimFoundry visual mesh and texture, and gets a simple collision proxy fitted to that mesh (`probes/f5_proxies.py`).

**Rules** (fixed before running):
- **Proxy:** the oriented box of the visual mesh.
- **Containers** (dish rack, wok, frying pan): an open tray instead. The base is solid up to the mesh's own floor: the 1 cm height bin with the most upward-facing surface in the inner 60% of the footprint. For the SAM 3 rack that is its grid deck, 11.8 cm above its bottom. The tray has 1 cm side walls.
- **Levelling:** an object whose box axis nearest vertical is within 30° of vertical is rotated about its centre of mass to make that axis vertical. Mass is unchanged. Not levelled: the colander (40–43°) and the frying pan (32°).
- **Push-out:** §1's minimal-translation push-out, placing the largest footprint first so that supports are placed before what they hold (`f1_settle.py --order area`).
- **Physics:** the same 2 s settle and physics as every other table.

| | SAM 3 scene: **last week** | SAM 3: proxies + push-out (tray base at box bottom) | **SAM 3: proxies + push-out (tray floor at mesh floor)** | stand-in: **last week** | **stand-in: proxies + push-out (floor, supports first)** |
|---|---|---|---|---|---|
| moved > 2 cm during the settle | **4/4** | 2/4 | 2/4 | **5/6** | **1/6** |
| moved > 2 cm from the reconstructed pose (incl. the push) | 4/4 | 3/4 | 3/4 | 5/6 | 3/6 |
| displacement in the settle: rack / rice cooker / board / colander (cm) | 3.2 / 81.0 / 6.3 / 7.0 | 0.1 / 0.2 / 2.25 / 12.5 | 0.9 / 0.2 / 5.0 / 9.0 | 0.8 / 3.6 / 7.9 / 6.9 | 0.8 / 0.15 / 1.9 / 1.96 |
| stand-in only: wok / invented frying pan (cm) | | | | 2.9 / 5.1 | 2.0 / 5.5 |
| push-out translation, max (cm) | — | 3.1 (rack) | 8.9 (colander) | — | 19.5 (frying pan); wok 10.9, colander 6.9 |
| mask IoU, start / after (mean over 5 refs) | 0.502 / 0.166 | 0.467 / 0.326 | 0.338 / **0.436** | 0.582 / 0.428 | 0.454 / **0.459** |
| settle physics time (s) | 0.08 | 0.03 | 0.03 | 0.44 | 0.05 |

**Reading.**
- With simple shapes, **the rice cooker, rack and board no longer fall or slide off**. The rice cooker's rounded generated bottom no longer matters; it moves 0.2 cm instead of 81 cm.
- In the stand-in scene, where the wok was reconstructed, the nested stack (rack, wok, colander) holds within 2 cm.
- **In the SAM 3 scene the colander still falls.** It rests on the wok in the real frame, and SAM 3 did not find the wok. That is a detection miss, not a physics problem.
- **The cost** is the push-out. Nested objects move up to 11 cm from their reconstructed poses (the invented pan 19.5 cm), which lowers IoU at the start (0.338–0.454).
- The settle itself is stable: IoU *after* the settle is the best of the week on both scenes. The SAM 3 colander falls into a pose that matches the image better (colander IoU 0.198 → 0.534).
- **Board:** the proxy levels it upright against the wall, a 17° change from the reconstruction. With the tray floor raised to the rack's deck, it is pushed 3.9 cm off the rack's rim and slides 5 cm.

![Proxies, SAM 3 scene: real frame, last week after the settle, proxies at start, proxies after the settle](figures/f6_proxies_before_after_input.jpg)

The figure shows the tray-base-at-box-bottom variant. In it the colander sinks below the rack's visual deck, which is what led to the floor rule.

**Command and git SHA:** `19516df`.
```bash
~/miniconda3/envs/ie/bin/python probes/f5_proxies.py --spec runs/r3-env/r1-simfoundry-sam3-mjcf/scene_spec.json --out runs/f5-proxy-sam3/floor
```
```bash
~/miniconda3/envs/ie/bin/python probes/f1_settle.py --spec runs/f5-proxy-sam3/floor/scene_spec.json --variants raw push --order area --bodies '{"colander":"o0","dish rack":"o1","cutting board":"o2","rice cooker":"o3"}' --out runs/f5-settle-sam3/floor
```
The stand-in uses the same commands with `runs/r3-env/r1-simfoundry-mjcf`, `runs/f5-*-standin/floor`, and the stand-in bodies.

**Next for this approach:**
- Recover the wok in the SAM 3 scene: it was among `force_categories`, but SAM 3 missed it.
- Limit the push-out (e.g. ≤ 3 cm) and report any object that needs more, rather than moving it far.
- Visual-only background mesh (item 5) for the look.

## 6c. General pipeline: no per-scene inputs (added Tue, after §6b)

**Why.** The goal is a pipeline that works on any EPIC or EgoDex video, not just this frame. An audit found per-scene choices in the chain:

| Where | Per-scene choice (until now) | Now |
|---|---|---|
| SimFoundry stage 5 | `force_categories=[spatula, colander, wok, dish rack, cutting board, rice cooker]`, `end_iter=6`, `boundary_proportion=null` | **not yet changed**: SimFoundry defaults (`null` / `null` / per config) need a GPU rerun, see Not run |
| SimFoundry stage 3 | `floor_categories=[counter]`, `floor_threshold=0.3` | **not yet changed**: defaults `[desk, table, counter]`, `0.5`; same rerun |
| `r1_build_mjcf.py` | hand-typed `--labels` per object | SimFoundry's own category; frame index read from stage 5 |
| `r3_env_masks.py` | prompts written for this kitchen ("sink", "draining board", "tiled wall") | one list for every scene: counter `table, desk, countertop, counter`; wall `wall, backsplash`. **Masks not yet regenerated** (SAM 3, GPU); this run still uses last week's masks |
| `f5_proxies.py` | container = label in `[dish rack, wok, frying pan]` | container = the main upward-facing inner surface lies ≥ max(2 cm, 25% of height) below the top (rule fixed before running) |
| `f1_settle.py` push-out | unbounded (up to 19.5 cm) | cap 3 cm; an object that needs more is left in place and flagged |
| missing supports | "recover the wok" (scene-specific) | every object is lowered straight down onto whatever is below it; drops > 1 cm are flagged |
| background | none | `g_background.py`, visual only |

Kept as global constants (same for every scene): 2 cm moved threshold, 2 s settle, physics settings, snap `--min-pts 200`, levelling ≤ 30°, `r3_env_fit` defaults including the 12 cm counter strip in front of each wall (an assumption, not observed). The evaluation inputs (reference masks, label→body map for IoU) are per scene but do not feed back into any step.

**Background** (`probes/g_background.py`):
- One vertex per pixel from `s4_frame/image_<idx>_pc_raw.ply`, which is pixel-ordered (checked in code).
- Pixels under any object (stage-5 masks, dilated 3 px): the camera ray is intersected with the fitted counter and wall planes (nearest hit). EPIC 1096: 19,056 pixels, all filled.
- Triangles across depth jumps (> 5%) dropped: 6,773 of 224,394.
- Texture: the frame, and inside the holes SimFoundry's final object-removed image.
- Visual only (no contacts); the box colliders are hidden in renders when a background is present.
- Check: with and without the background, every displacement and flag is identical; IoU at start 0.463 vs 0.440 (the background now occludes object parts that sit inside the wall or counter).

**Rendering moved to the CPU** (Mesa llvmpipe via EGL, device 1) so the settle never uses the shared GPU. Check: §6b's SAM 3 run re-rendered on the CPU gives the same numbers (IoU 0.338 / 0.436, 2 moved, identical displacements).

**Result, EPIC 1096 (SAM 3 scene), same frame, physics and IoU probe as last week:**

| | **last week** (raw) | §6b (per-scene container list, uncapped push) | **general pipeline** |
|---|---|---|---|
| moved > 2 cm after placement | 4/4 | 2/4 | **2/4** |
| moved > 2 cm from the reconstructed pose | 4/4 | 4/4 | **3/4** |
| mean IoU at start / after settle (5 refs) | 0.502 / 0.166 | 0.338 / 0.436 | **0.463 / 0.266** |
| flagged: push > 3 cm needed | — | — | 2 (colander, rack) |
| flagged: unsupported, dropped > 1 cm | — | — | 1 (board, 5.0 cm) |

Per object (general pipeline): colander 20.0 cm, 123° (flagged); dish rack 10.3 cm (flagged); cutting board 0.2 cm after a 5.0 cm drop; rice cooker 0.04 cm.

Container test: dish rack = tray (cavity 6.1 cm of 15.5 cm). Colander = box (cavity 2.1 cm of 17.4 cm; threshold 4.4 cm). Rice cooker, board = box.

**What the failure is.** SimFoundry's "colander" mesh includes the wok it sits on (the wok was never detected separately). The snap scales it 1.43× (the same as Fix 1A) because its mask covers the wok's pixels. It then starts 209 mm inside the rack and 26 mm into the counter, tilted 40°. Nothing downstream can fix that without moving it far; the pipeline now flags it instead of pushing it 9–12 cm. This is the reconstruction (detection) step, not physics.

**Figure:** `figures/g1_general_before_after_input.jpg` (frame | last week after settle | general start | general after). **Videos:** `videos/g1_general_settle_{input,oblique}.mp4`. **Data:** `data/g1/`.

**Command and git SHA:** `11b8c67`. Steps 1–5 as in `probes/g_pipeline.sh`; the settle:
```bash
__EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json MUJOCO_EGL_DEVICE_ID=1 ~/miniconda3/envs/ie/bin/python probes/f1_settle.py --spec runs/g1-epic1096-sam3/5_bg/scene_spec.json --variants push --order area --max-push 0.03 --drop --bodies '{"colander":"o0","dish rack":"o1","cutting board":"o2","rice cooker":"o3"}' --out runs/g1-epic1096-sam3/6_settle
```

**Still per-scene, waiting for the GPU** (someone else's jobs held it at 99–100% all evening):
1. SimFoundry stages 3–12 with default arguments (no object list, default floor categories) into a new scene dir, `SPEND_CAP=1.00`, cached Gemini responses reused. Last week's run of this scene cost $1.60, so the cap may stop it mid-run.
2. Environment masks with the fixed prompt list (SAM 3).
3. A hand/arm mask (SAM 3, "hand", "arm") added to the background holes so the person is not baked into the background.

## 6d. SimFoundry with no per-scene input, $0: FLUX + Qwen (added Tue)

**Setup.** New scene dir `clip_A_task_general` (stages 1–2 copied from `clip_A_task_sam3`). SimFoundry defaults for everything except `s3_ground.img_idx=2` (held so IoU uses the same frame as last week), `s5_scene.removal_model=flux`, `s6_upsample.model=flux`, and the object list below. Text calls: Qwen3-VL-8B (`SIMFOUNDRY_VLM_BACKEND=qwen3vl`). `SPEND_CAP=0`: the guard refuses any Gemini call. **Ledger: no paid calls; $0.**

**What it took** (SimFoundry local patches `87337ff`, `fce4672`; our runner unchanged):
1. FLUX would not import: xformers rejects flash-attn 2.8.3. `XFORMERS_IGNORE_FLASH_VERSION_CHECK=1` for stages 5–6 only (FLUX uses PyTorch attention).
2. Attempt 1: **0 objects.** Qwen3-VL-8B answers SimFoundry's ~2,000-token detection prompt with `{"objects": [], "detections": []}`; reproduced on a rerun, while a short prompt lists the objects. Fix: `probes/g_object_list.py` asks Qwen once with a fixed short prompt (written from SimFoundry's exclusion rules, not tuned on this frame) and passes the names as `force_categories`. On frame 1096: 15 names.
3. Attempts 2–3: out of GPU memory in stage 5 (23.3 GB). Isolated test: FLUX alone peaks at 9.0 GB with block-level offload (its 9.5 GB T5 encoder loads as one group), **2.4 GB with leaf-level** offload, same speed (78 s per call). Qwen's GPU share also capped at 2 GB.
4. Attempt 4: all stages pass.

| Stage | time | GPU peak (MiB, whole card; no other user) |
|---|---|---|
| 5 decompose (7 FLUX removals + upsample) | 550 s | 20,779 |
| 6 object completion (FLUX) | 654 s | 4,141 |
| 7 meshes | 447 s | 19,265 |
| 8 poses | 117 s | 5,737 |
| 11 sim-ready | 328 s | 2,967 |

**Objects** (SimFoundry categories): strainer (the colander), **pan (the wok)**, dish rack, drain strainer (2 cm, wrong), cutting board, rice cooker, trash bag (5 cm, wrong). SimFoundry's own checks did not drop the two wrong ones.

**General pipeline** (`probes/g_pipeline.sh` @ `5f66f27`, same as §6c plus supports from depth and the hand mask):

| | **last week** | §6c (last week's reconstruction) | **§6d (no per-scene input)** |
|---|---|---|---|
| objects | 4 | 4 | 7 |
| moved > 2 cm after placement | 4/4 | 2/4 | **5/7**; on last week's 4: **2/4** (colander, board 2.6 cm) |
| mean IoU at start / after (5 refs) | 0.502 / 0.166 | 0.463 / 0.266 | **0.445 / 0.290** |
| per ref, after | — | — | rice cooker 0.745, wok 0.445, rack 0.259, colander 0.0, board 0.0 |
| flagged: push > 3 cm | — | 2 | 5 |

- Stays put: dish rack (1.4 cm), rice cooker (0.2 cm). The wok moves 5.7 cm and settles in the rack.
- Colander: thrown 1.13 m. The container test gave the wok a solid box (its reconstructed cavity is 0.9 cm deep), so the colander's box starts 58 mm inside it.
- Cutting board: IoU 0 at start and after; not investigated yet.
- The wok's texture came out blue from FLUX's completion step.

**Figure:** `figures/g4_general_flux_qwen_before_after_input.jpg`. **Videos:** `videos/g4_general_settle_{input,oblique}.mp4`. **Data:** `data/g4/` (settle, proxies, background, env fit, object list, stage times).

**Commands and git SHA:** data-engine-SOL `2c4d889`; SimFoundry `fce4672`.
```bash
SIMFOUNDRY_QWEN_MAX_GPU_GIB=14 ~/miniforge3/envs/simfoundry/bin/python probes/g_object_list.py --image Data/clip_A_task_general/s1_video/frames_subsampled_15/frame_0047.png --out runs/a-recon-general/object_list
```
```bash
SCENE=clip_A_task_general SEGMENTER=sam3 SPEND_CAP=0 SIMFOUNDRY_VLM_BACKEND=qwen3vl SIMFOUNDRY_QWEN_MAX_GPU_GIB=2 SIMFOUNDRY_FLUX_OFFLOAD=group SIMFOUNDRY_FLUX_OFFLOAD_TYPE=leaf_level XFORMERS_IGNORE_FLASH_VERSION_CHECK=1 bash probes/a_recon_stages.sh runs/a-recon-general "5 6" s3_ground.img_idx=2 s5_scene.removal_model=flux s6_upsample.model=flux "s5_scene.force_categories=[<object_list.json>]"
```
```bash
# stages "7 8 10 11 12": same, without XFORMERS_IGNORE_FLASH_VERSION_CHECK
```
```bash
bash probes/g_pipeline.sh ~/vla-recon/repos/SimFoundry/Data/clip_A_task_general runs/g-masks-epic1096/env_masks.npz runs/g4-epic1096-general '{"colander":"o0","wok":"o1","dish rack":"o2","cutting board":"o4","rice cooker":"o5"}' runs/r4-compare/ref_masks_960x540.npz
```

## 6e. Stack rule for deep overlaps: tried, not used (added Thu)

**What:** in §6d, 5 of 7 objects overlapped something by more than the 3 cm push cap and were left at their reconstructed pose,
so the settle threw them apart (colander 58 mm inside the wok, thrown 1.13 m). The rebuilt wok is nearly flat inside (heightmap
from above: inner surface 1.7 cm below its top), so no geometric container test can give it a hollow. Tried a general rule:
past the cap, lift the object straight up until it clears the objects already placed (larger footprint first), then drop it.
Same scene and pipeline as §6d, plus a size rule: objects whose largest extent is under 3 cm are discarded and listed.

| | last week | §6d (FLUX + Qwen) | §6e (+ lift, + 3 cm rule) |
|---|---|---|---|
| objects | 4 | 7 | 6 (drain strainer, 1.9 cm, discarded) |
| unresolved overlaps at start | n/a | 5 | 0 (4 lifted: colander 19.1 cm, wok 7.3, board 13.3, trash bag 5.1) |
| max overlap at start | n/a | 58.3 mm | 0.0 mm |
| moved > 2 cm from start | 4/4 | 5/7 | 2/6 (colander 1.16 m, trash bag 3.7 cm) |
| mean IoU, 5 refs, start / after settle | 0.502 / 0.166 | 0.445 / 0.290 | 0.262 / 0.280 |

**Result:** rejected. The rule clears every overlap, but each lift takes the object out of the place it occupies in the frame (the
wok out of the rack, the board above it), so start IoU drops; the colander, tilted 43° (over the 30° levelling limit), ends up on
one corner of its box 19 cm up and still slides off. `--lift` stays in `f1_settle.py` but is off in `g_pipeline.sh`; the 3 cm
size rule stays on. Data: `data/g5/`, video `videos/g5_lift_rejected_input.mp4`, run `runs/g5-epic1096-stack`.

## 6f. Two published settle methods, compared (added Thu)

**Why:** instead of more hand-made rules (§6e), I read how recent single-image reconstruction papers place objects
so they're physically valid, and reimplemented two of them on our pipeline.
- REST3D (arXiv 2605.30338)
- Real-to-Sim for cluttered scenes, "Real2Sim" (arXiv 2602.12633)
- Also read: SimuScene (2606.03994) and CAST (2502.12894)

None of the four handles a bowl rebuilt solid, or one object nested in another. All four optimise rotation as well as
position; our push and lift moved objects in a straight line only.

**Methods** (code `39b8799`; same scene and proxies as §6e, 3 cm rule on; CPU only):
- **A. Sampled pose search** (`g_pose_search.py`, REST3D-style):
  - Objects are placed lowest first (SimuScene's order).
  - Each one gets a cross-entropy search over 6-DoF pose changes: 256 candidates × 8 rounds, top 5% kept.
  - Every candidate is simulated in MuJoCo for 0.3 s.
  - Energy: drift + disturbance to objects already placed + 2 × overlap + distance from the reconstructed pose.
  - REST3D used 2,048 candidates × 15 rounds in Isaac Gym, with an overlap count where we use overlap depth.
- **B. Real2Sim stage 1** (`g_sdf_opt.py`):
  - Geometric support graph: parent chosen by H = (1 − gap)(1 − COM offset); proximity edges between objects whose bounding boxes overlap.
  - Signed-distance penalties: overlap, plus a pull of 3 points onto the parent; an anchor to the reconstructed pose.
  - All 6 poses optimised jointly with Adam (400 steps); signed distances taken on our box proxies.
  - **Not reproduced:** their stage 2, differentiable physics (DiffSDFSim), which our install doesn't have. By the paper's
    own ablation, stage 1 alone gives 58–61% stable objects, against 86–89% with stage 2.
  - Weights, K and the normalisers aren't in the paper; I set them before running (module docstring).
  - One reading of the paper: a best support score of 0 means no support.

| | last week | §6d push, cap 3 cm | §6e lift | **§6f-A sampled search** | **§6f-B Real2Sim stage 1** |
|---|---|---|---|---|---|
| objects | 4 | 7 | 6 | 6 | 6 |
| deepest object overlap at start | not measured | 58.3 mm | 0.0 mm | 32.9 mm | 58.0 mm |
| moved > 2 cm during the 2 s settle | 4/4 | 5/7 | 2/6 | 2/6 | 3/6 |
| colander moved during settle | not measured | 1.13 m | 1.16 m | **0.11 m** | 1.00 m |
| wok moved during settle | n/a (missing) | 5.7 cm | 1.7 cm | 4.8 cm | 3.9 cm |
| mean IoU, 5 refs, start / after settle | 0.502 / 0.166 | 0.445 / 0.290 | 0.262 / 0.280 | 0.432 / 0.201 | 0.431 / 0.299 |
| method wall time (CPU) | n/a | not timed separately | not timed separately | 14.5 s (12,288 rollouts) | 41.2 s |
| SimuScene bad-mesh flag (fall > 0.15 × height) | n/a | n/a | n/a | 5/6 | 5/6 |

**Findings**
- **A is the only method that keeps the colander in the scene.** It tilts the colander 35°, and after the settle the colander
  rests against the wok and rack (figure, middle row). Its IoU after the settle (0.201) is still lower than B's: the
  colander ends in front of the rice cooker, whose IoU drops from 0.707 to 0.172 though it moved only 1.3 mm.
- **B does not remove deep overlaps.** Its penalty is the *mean* depth over surface samples, so a 58 mm overlap that
  involves only a few samples barely registers against the anchor. The method assumes small overlaps after pose fitting.
  Its support graph also can't name the wok as the colander's support: the colander sits so deep in the wok's box that
  the wok's top is above the colander's centre of mass.
- **The input frame shows what the overlap really is.** The wok and the colander are both upside down, drying, the colander
  resting tilted on the wok's dome. The wok mesh (a dome) is right; the problem is its collision proxy, one flat-topped box
  around a dome, whose corners overlap the colander's rim. REST3D and SimuScene collide with convex hulls (V-HACD), which
  would fit a dome. **This is the next thing to try.**
- **The board's IoU of 0 is a reconstruction error, not a settle one.** In the frame the board stands upright behind the
  rack; the reconstruction has it almost flat (12° tilt, then levelled).
- **SimuScene's bad-mesh test flags 5/6 in both A and B,** so as set it doesn't separate good meshes from bad ones. It divides
  by height, which inflates the ratio for thin objects (board 1.6 cm tall).

Figure `figures/g6_settle_methods_compare.jpg` (rows: §6d, A, B; start | after). Videos `videos/g6_search_input.mp4` and
`videos/g7_real2sim_stage1_input.mp4`. Data `data/g6/`, `data/g7/`. Runs `runs/g6-epic1096-search`, `runs/g7-epic1096-sdf`.
The pipeline (`g_pipeline.sh`) still uses the §6d push; nothing above has been adopted yet.

## 6g. Convex-hull colliders + sampled search: colander stays on the wok (added Thu)

**Why:** the input frame shows the wok and colander are both upside down, drying, with the colander resting tilted on
the wok's dome (§6f). The wok's collider was one flat-topped box around a dome, and its corners overlapped the colander's
rim. REST3D and SimuScene collide with convex hulls. New option `f5_proxies.py --proxy hull`: every object that isn't a
container collides with the convex hull of its visual mesh (containers keep the open tray). Code at the commit below.
Same scene as §6e/§6f (3 cm rule on).

**Result:** with hulls, the colander/wok overlap at the reconstructed pose drops from **58.3 mm to 1.8 mm**. Hulls expose
two other overlaps: wok into rack 26.5 mm, and board into rack 57.0 mm (the board the reconstruction laid flat).

The search was also run with 1 s rollouts per candidate. At 0.3 s the colander passed the search but slid off the dome
during the 2 s settle. REST3D uses 60 steps; with Isaac Gym's default 1/60 s step that would be 1 s (their step size
isn't stated).

| | last week | §6d push, boxes | push, hulls | search, hulls, 0.3 s | **search, hulls, 1 s (seeds 0 / 1 / 2)** |
|---|---|---|---|---|---|
| deepest object overlap at start | not measured | 58.3 mm | 38.1 mm | 10.0 mm | 9.9 / 10.4 / 9.5 mm (board in rack) |
| moved > 2 cm during the 2 s settle | 4/4 | 5/7 | 5/6 | 2/6 | 3/6 / 3/6 / 4/6 |
| colander moved during settle | not measured | 1.13 m | 0.16 m | 1.05 m | **5.6 / 3.5 / 3.1 cm** |
| wok moved during settle | n/a (missing) | 5.7 cm | 4.5 cm | 1.8 cm | 4.8 / 4.2 / 4.8 cm |
| mean IoU, 5 refs, start / after settle | 0.502 / 0.166 | 0.445 / 0.290 | 0.442 / 0.288 | 0.424 / 0.303 | 0.416 / **0.352**; 0.411 / 0.341; 0.421 / 0.309 |
| colander IoU after settle | not measured | 0.0 | 0.083 | 0.0 | 0.291 / 0.281 / 0.179 |
| search wall time (CPU, 8 threads) | n/a | n/a | n/a | 15.7 s | 46.5 / 44.5 / 44.3 s |

**Adopted:** `g_pipeline.sh` now uses `--proxy hull` and `--variants search --search-rollout-s 1.0`. It's the best of
every variant tried on this frame, across 3 seeds.

**Still open:**
- The cutting board is reconstructed lying flat; it stands upright in the frame. IoU 0 in every run.
- 3 of 6 objects still move more than 2 cm: wok about 4.5 cm, rack about 3 cm, colander 3–6 cm.
- SimuScene's bad-mesh flag fires on 3/6, including the board (correctly) and the trash bag.
- One frame only.

Figure `figures/g8_hulls_compare.jpg` (rows: §6d; push + hulls; search 0.3 s; search 1 s). Video
`videos/g8_hull_search_1s_input.mp4`. Data `data/g8/`. Run `runs/g8-epic1096-hull`.

## 6h. Invented objects, and how repeatable SimFoundry is (added Thu)

**The flat cutting board doesn't exist.** When stage 5 erased the dish rack, FLUX filled the hole with a **new blue
board lying flat on the counter**. Two steps later, "cutting board" (from Qwen's list) was segmented as that invented
board, not the real one, which stands upright against the wall and is half hidden. Stages 6–8 then built and posed the
invented board correctly as a flat board. The real board was never segmented; it survives only in the background mesh.

**SimFoundry's guard against this** compares each object's mask with the original frame and keeps the object only
if enough pixels match (`5_decompose_scene.py:1950–1959`). The share that matched:
- colander, rice cooker, trash bag: 1.00
- wok: 0.80
- rack: 0.46
- **invented board: 0.149**
- **drain strainer: 0.125**

Our config (`real2sim_cfg.yaml`) sets the threshold at 0.10, so both passed. SimFoundry's task configs use 0.12–0.15.
**Second catch:** the same config sets `s6_upsample.include_invalid: true` (line 187), so stage 6 processes invalid
objects anyway. The threshold does nothing unless that's off. The first rerun at 0.15 had it on and changed nothing.
`g_clip.sh` now passes both `min_valid_pixel_prop=0.15` and `include_invalid=false`.

**Rerun:** the stage-5 outputs were reused unchanged. The threshold doesn't change stage 5's control flow
(`5_decompose_scene.py:1987`: the erased image carries forward either way), so only the validity flag differs, and
re-applying the threshold to the stored proportions is exact. Stages 6–12 reran in a new scene directory
(`clip_A_task_general_v015b`). **Result: 5 objects (colander, wok, rack, rice cooker, trash bag); the invented board and the
drain strainer are gone.** $0, no ledger file.

**But stages 6–12 are not repeatable.** Three runs of stages 6–12 on identical stage-5 output, each through the same
general pipeline (hulls + 1 s search):

| EPIC 1096, same stage-5 output | §6g: run 1 (Tue) | run 2 (Thu, flag only, nothing excluded) | **§6h: run 3 (Thu, 0.15 in effect)** |
|---|---|---|---|
| objects after the 3 cm rule | 6 (incl. invented board) | 6 (incl. invented board) | **5 (no invented objects)** |
| colander–wok overlap at reconstructed pose | 1.8 mm | 96.9 mm | 95.6 mm |
| deepest object overlap at start (after search) | 9.5–10.4 mm | 1.1 mm | 13.3–35.5 mm |
| moved > 2 cm during the 2 s settle | 3–4 of 6 | 3 of 6 | 2 of 5 (all 3 seeds) |
| wok IoU at start | 0.58–0.62 | 0.207 | **0.036–0.070** |
| colander IoU after settle | 0.18–0.29 | 0.282 | **0.48–0.49** |
| mean IoU, 5 refs, start / after settle | 0.41–0.42 / 0.31–0.35 | 0.234 / 0.223 | 0.25–0.30 / 0.27–0.29 |
| seeds | 3 | 1 | 3 |

The mean is over the same 5 references in every column; a missing object scores 0 (the real board is never built).

- **What varies is the meshes and poses SimFoundry builds**, not the settle (figure): the rack's shape, the rice cooker
  (a plain white bucket in run 2), the colander (white and merged with the spatula in run 3), and the wok's pose (inside
  the rack under the colander in run 3, so wok IoU at start is about 0.05).
- **Consequence:** a single SimFoundry run's IoU is uncertain by about ±0.2, as large as any change made this week. The
  §6c–6g comparisons used one SimFoundry run, so their IoU differences are within this noise. The physics results (the
  colander stays on; at most 2–4 objects move) held in all three runs.
- Not checked: whether SimFoundry's stages 6–8 can be seeded.

Figure `figures/g11_simfoundry_runs_compare.jpg` (rows: runs 1, 2, 3; start | after). Video
`videos/g11_threshold015_input.mp4`. Data `data/g10/`, `data/g11/`. Runs `runs/a-recon-general-v015b`,
`runs/g10-epic1096-rerun-stage6to12`, `runs/g11-epic1096-v015b`. GPU for run 3: stage 6 488 s / 4,144 MiB; 7 334 s /
18,245; 8 91 s / 5,817; 11 235 s / 2,949; 10, 12 < 5 s. No waits for other users.

## 6i. Seeded reconstruction and best-of-3 selection (added Thu night)
**Why.** §6h: three SimFoundry runs on identical input gave very different scenes (wok IoU 0.04–0.62). Published
real-to-sim pipelines treat this as sampling: ACDC keeps the candidate that best matches the real image, SimuScene
resamples and selects by silhouette agreement. Two steps here need a fixed seed first, so each candidate is reproducible.

**1. Seeding.** Stage 7 (Hunyuan) already used the global `seed`. Two draws did not: stage 6's FLUX call (`seed=None`)
and stage 8's restarts (`np.random`, unseeded). SimFoundry local commit `f48fcab` passes `cfg.seed` to both.
Check: stages 6–12 run with `seed=0` twice on a copy of the §6h stage-5 output (`c1096_seed0`, `c1096_seed0rep`):
**stage-6 images byte-identical** (md5 of all `s6_upsample/upsampled/*.png`). Only stage 6 was repeated; stages 7–8 of the
repeat were not run.

**2. Selection** (`probes/g_select.py`, `probes/g_best_of.sh`). Each seed's scene goes through the unchanged general
pipeline (hulls + 1 s search). The settled scene (last frame of the settle) is rendered as a z-buffered label image
from the frame camera. Score = mean over objects of IoU(object's visible pixels, SimFoundry's own stage-5 removal mask).
The evaluation reference masks are not read. Scoring the settled scene, not the reconstructed one, penalises a scene
whose overlaps make physics throw an object; scoring objects one at a time did not discriminate (the wok matched its
mask at 0.80–0.89 in all three unseeded runs, even where it later ended up hidden).

**Results**, EPIC 1096, §6h stage-5 output, seeds 0/1/2, 5 objects each (none removed by the 3 cm rule):

| | seed 0 | seed 1 | seed 2 |
|---|---|---|---|
| selection score (own masks, settled) | **0.383 (chosen)** | 0.324 | 0.286 |
| reference IoU, mean of 4 refs, start / after settle | 0.296 / **0.344** | 0.486 / 0.266 | 0.406 / 0.259 |
| colander / wok / rack / rice cooker IoU after settle | 0.432 / 0.000 / 0.231 / 0.713 | 0.000 / 0.189 / 0.143 / 0.732 | 0.608 / 0.258 / 0.168 / 0.000 |
| moved > 2 cm during the 2 s settle | 1 of 5 | 3 of 5 | 3 of 5 |
| largest move | wok 7.6 cm, 34° | colander **0.59 m**, still moving at 2.3 m/s | rice cooker **0.87 m**, 86° (falls off the counter) |
| deepest object overlap at start (after search) | 11.5 mm | 25.0 mm | 20.6 mm |
| flagged probable bad mesh (SimuScene rule) | 1 | 4 | 5 |
| pose search wall time (CPU, 8 threads) | 35.6 s | 27.2 s | 32.4 s |

Reference IoU is over the same 4 reference masks as §6g (colander, wok, rack, rice cooker); reported only to check
the choice, it is not used by it.

- **The selector picked the best seed by the reference IoU**, and its ranking (0 > 1 > 2) matches the reference ranking
  after settle. On the three unseeded runs of §6h (scored the same way, `runs/g12-select-unseeded-settled`) it picked
  run 1 (0.409 > run 3 0.353 > run 2 0.280), also the reference order after settle (0.31–0.35 > 0.27–0.29 > 0.223).
  So: 2 of 2 sets ranked in the same order as the reference. Two sets of three is a small check.
- **What it does not fix:** the chosen scene still loses the wok (it starts on top of the colander, slides off behind
  it: IoU 0.000 after settle). Seed 1 had the best reconstruction at start (0.486) but its rack is a solid block and
  physics throws the colander, so it loses after settle. Picking the best of N only helps if one of the N is good.
- **Reference IoU after settle across the 6 runs of this scene (§6g–6i):** 0.223–0.352. Seed 0 (0.344) is within that range,
  not above it.

**Cost.** GPU per seed (stages 6, 7, 8, 10, 11, 12; peak MiB): seed 0 489 s / 4,141; 340 s / 18,225; 89 s / 5,777; 4 s;
270 s / 2,969; 18 s. Seed 1 489 / 4,144; 340 / 18,408; 93 / 5,622; 4; 247 / 2,929; 4. Seed 2 483 / 4,144; 344 / 18,068;
94 / 5,679; 4; 269 / 2,951; 4. Repeat check: stage 6 492 s / 4,145. About 20 min GPU per seed, 68 min in total (4,077 s); no waits for other users
(`gpu_wait.sh` before each stage). Selection: 3 min 8 s CPU for all three (pipeline + scoring). $0.

Figure `figures/g13_best_of_3_seeds.jpg` (rows: seeds 0, 1, 2; start | after 2 s, input camera). Data `data/g13/`.
Runs `runs/a-recon-seed-c1096_seed{0,0rep,1,2}`, `runs/g13-best-of-3`. Code: data-engine-SOL `d1fcbb0` (g_select.py, g_best_of.sh), SimFoundry local `f48fcab`.

## 7. Second clip: EPIC `clip_B_room`, whole clip with no per-scene input (added Thu)

**What:** the first scene other than EPIC frame 1096. One script, `probes/g_clip.sh` (code at `96e5a59` + the `include_invalid` fix), with no per-clip settings:
1. SimFoundry stages 3–4, with **SimFoundry's own heuristic frame choice** (`img_idx=auto`, `mode=heuristic`, no VLM call): it picked frame index 3, `frame_0460`.
2. Object names from the fixed Qwen prompt: gas stove, plates, spoon, bottle, container, lid, jar.
3. SAM 3 environment masks with the fixed prompts.
4. SimFoundry stages 5–12 with FLUX + Qwen, `SPEND_CAP=0`, and the invented-object threshold 0.15 **with `s6_upsample.include_invalid=false`** (§6h: without it the threshold does nothing).
5. The general pipeline: hulls, 1 s sampled search, 2 s settle.

Before each GPU step the script checks `nvidia-smi` and waits while another user is on the card (`probes/gpu_wait.sh`). No waits were needed.

**What SimFoundry kept:**

| stage-5 step | label | match with the real frame | kept? | actually |
|---|---|---|---|---|
| 0 | lid | 1.00 | yes | the **knife** on the right-hand plate (mislabelled) |
| 1 | plates | 0.94 | yes | the right-hand plate |
| 2 | lid | **0.001** | **no (0.15 rule)** | a green disc FLUX painted in where the plate was: **invented, correctly rejected** |
| 3 | gas stove | 1.00 | yes | the hob (built into the counter, but rebuilt as a loose object) |

Spoon, bottle, container and jar were detected but dropped by SimFoundry's stage-5 pruning; the log doesn't say why. **Not reconstructed:** the left-hand bowl with the spoon, the yellow jar, the brown container, the red lid (left edge). The chosen frame is motion-blurred.

**Settle** (3 objects; no reference masks for this clip, so **no IoU**):

| | clip B | EPIC 1096, §6g (for scale) |
|---|---|---|
| objects | 3 | 6 |
| deepest overlap at reconstructed pose | 20.4 mm (hob vs counter) | 57.0 mm |
| deepest object overlap at start | 1.3 mm | 9.9 mm |
| moved > 2 cm during the 2 s settle | **1/3** (plate 2.1 cm; knife 1.9 cm; hob 0) | 3/6 |
| search wall time | 16.3 s | 46.5 s |
| SimuScene bad-mesh flag | 3/3 (not informative, §6f) | 3/6 |

**GPU** (`stages.tsv`; times include waiting for our own GPU lock): stage 5 501 s / peak 20,781 MiB; 6 298 s / 4,144; 7 195 s / 18,008; 8 61 s / 5,400; 11 114 s / 2,932; 3, 4, 10, 12 short (stage 3's 392 s is mostly lock wait, see `runs/b-clipB-general-stopped`). $0: no ledger file.

**Read:** the general pipeline runs end to end on a second clip with no per-clip input, and the scene it builds settles (max 2.1 cm). But it builds only 3 of the roughly 8 objects on the counter, and one of the 3 is mislabelled. On this clip, **coverage, not physics, is the limit.**

Figure `figures/b1_clipB_general.jpg` (real frame | start | after | oblique). Video `videos/b1_clipB_settle_input.mp4`. Data `data/b1/`. Runs `runs/b-clipB-general`.

## 8. Whole video: place objects using several frames (added Fri early)
**Why.** §4b and the reconstruction review: object placement (depth, size, sideways position) is off by centimetres,
and one frame cannot tell "small and near" from "large and far". The clip has other frames that see the same objects
from elsewhere.

**What was already there.** SimFoundry's stage 2 runs Depth Anything 3 on the 15 subsampled frames and saves depth
**and camera poses** for all of them (`s2_da/da/exports/npz/results.npz`); only the input frame was used.
- Pose convention checked, not assumed: warping frame 2 into frame 0 with "world-to-camera" gives a median depth
  disagreement of 3.1% (colour difference 39 vs 49 unwarped); the inverse convention gives 55%.
- Our scene's world is DA3's input camera moved by SimFoundry's `cam2world` with no rescaling (s4 point-cloud median
  depth 0.788 = DA3 frame-2 median depth 0.788), so every frame's camera can be placed in the scene.
- Coverage: the clip pans away. Frames 0–5 see 35–97% of the input frame's area (up to 0.5 units away, up to 47°
  turned); frames 6–14 see none of it.

**Method** (no per-scene settings):
1. `w1_track_masks.py` (GPU, 12 s): SAM 3 on frames 0, 1, 3–6 with each object's label as the text prompt. The input
   mask warped by DA3 depth only picks which returned instance is ours (IoU ≥ 0.2); the mask itself comes from the
   image. Found: rice cooker 5 frames, strainer 4, pan 3, dish rack 1, trash bag 0 (misses recorded). Checked by eye.
2. `w2_multiview_fit.py` (CPU, ~30 s): per object, starting from the snapped pose, a cross-entropy search over 5
   numbers (translation, uniform size, yaw) maximising mean IoU of the object's **visible** pixels (all objects
   z-buffered) against its masks in the input frame and **frames 1 and 4 only**. Objects with masks in fewer than 2
   fit frames keep their pose (rack, trash bag).
3. Then the unchanged pipeline steps 4–6 (hull proxies, background, sampled-search settle).
4. `w3_eval_views.py`: IoU against the SAM 3 masks in **frames 0, 3, 5, held out of the fit** (exact z-buffered
   rendering; 8 object-frame pairs have a mask).

**Results**, EPIC 1096, the three seeded reconstructions of §6i (same masks; stage 5 is shared):

| | seed 0 | seed 1 | seed 2 |
|---|---|---|---|
| held-out IoU (frames 0, 3, 5), snap → fit, before settle | 0.474 → **0.518** | 0.464 → **0.505** | 0.502 → **0.538** |
| held-out IoU after settle, snap → fit | 0.317 → **0.372** | 0.298 → 0.287 | 0.199 → 0.122 |
| reference IoU, input frame, 4 refs, start | 0.296 → **0.434** | 0.485 → 0.441 | 0.406 → **0.503** |
| reference IoU, input frame, after settle | 0.344 → **0.404** | 0.266 → 0.279 | 0.259 → 0.232 |
| deepest object overlap at start (after search) | 11.5 → **1.2 mm** | 25.0 → **1.6 mm** | 20.6 → **8.8 mm** |
| moved > 2 cm during the settle | 1 → 1 of 5 | 3 → 3 of 5 | 3 → 3 of 5 |
| wok IoU after settle | 0.000 → **0.222** | 0.189 → 0.076 | 0.258 → 0.448 |

What the fit changed (consistent across seeds): the strainer shrinks (×0.72 / 0.96 / 0.84) and moves 3.0–3.9 cm; the
pan moves 2.1–2.9 cm; the rice cooker grows (×1.09 / 1.09 / 1.16) and moves 1.0–1.5 cm. In the fit's own frames the
scores rise for every fitted object (e.g. seed 0 strainer 0.41 → 0.59).

- **Placement improves:** on views the fit never saw, IoU rises in 3 of 3 seeds (+0.04 each) and the objects overlap
  each other far less (3 of 3). Seed 0, the one best-of-3 chose, improves end to end: reference IoU after the settle
  0.344 → 0.404, above every general-pipeline run of §6g–6i (0.223–0.352; §6b, with per-scene inputs, had 0.436), and the wok is no longer lost.
- **The settle can still undo it:** in seeds 1 and 2 physics still throws an object (seed 1 colander, seed 2 rice
  cooker, as in §6i); that is the mesh, not the placement, and after the settle those seeds are flat or worse.
- **Frame 0 disagrees:** in held-out frame 0 both versions sit to the right of the masks (figure), so DA3's pose for
  frame 0 (the farthest view) or the scene itself (the person is handling objects) differs there. Frame 3 lines up.
- **Limits:** one clip; masks are automatic (SAM 3), not checked by hand beyond the overlay; 8 held-out object-frame
  pairs; the dish rack and trash bag have too few masks to be fitted (the rack mesh is visibly too large); only 6 of
  the 15 frames see the area. DROID's external cameras do not move, so this does not apply to the §4b replays as is.

Figure `figures/w1_multiview_fit.jpg` (rows: input frame 2, held-out 3, held-out 0; snap | fit; white = SAM 3 mask
outline). Data `data/w/`. Runs `runs/w1-masks-c1096s0`, `runs/w2-mvfit-c1096s{0,1,2}`, `runs/w3-eval-c1096s{0,1,2}`.
GPU: one 12 s SAM 3 job (after a 120 s wait while another user was on the card); everything else CPU.
```bash
python probes/w1_track_masks.py --spec runs/g13-best-of-3/seed0/5_bg/scene_spec.json --frames 0,1,3,4,5,6 --out runs/w1-masks-c1096s0  # simfoundry env
python probes/w2_multiview_fit.py --spec runs/g13-best-of-3/seed0/3_snap/scene_spec.json --masks runs/w1-masks-c1096s0 --fit-frames 1,4 --out runs/w2-mvfit-c1096s0
python probes/w3_eval_views.py --spec <snap spec> <fit spec> --names snap mvfit --masks runs/w1-masks-c1096s0 --frames 0,3,5 --out <json>
```

**In the pipeline (added Fri, after the above).** `g_clip.sh` now runs `w1_track_masks.py` after SimFoundry (GPU,
seconds) and `g_pipeline.sh` runs the fit when `MV_MASKS` is set, with two changes found while doing it:
- **Fixed frame rule** instead of hand-picked frames: of the frames with masks, every third is held out and scored,
  the rest are fitted. On EPIC 1096 this fits frames 0, 3, 4 and holds out 1 and 5.
- **No-overlap term.** With that rule, frame 0 gives the dish rack a second mask; the fit shrank it (×0.86) and moved
  it 6.3 cm, and the colander and wok ended up 109 mm inside it (54 mm after the search; 3 of 5 moved). The fit had no
  notion that solids cannot overlap. Added, as in CAST / Real2Sim: penalty = fraction of an object's surface points
  inside another object's voxel shell (both ways), weight 1 against (1 − IoU). SimFoundry's meshes are not watertight,
  so only the shell counts as solid.

Results, pipeline as committed (auto frames + no-overlap term), EPIC 1096, seeds 0 / 1 / 2:

| | snap only (§6i) | pipeline with multi-view fit |
|---|---|---|
| reference IoU, input frame, after settle | 0.344 / 0.266 / 0.259 | **0.545 / 0.316 / 0.331** |
| reference IoU, input frame, start | 0.296 / 0.485 / 0.406 | 0.560 / 0.602 / 0.589 |
| held-out IoU (frames 1, 5), before settle | 0.523 / 0.531 / 0.561 | 0.528 / 0.512 / 0.564 |
| deepest object overlap at start (MuJoCo, hull colliders) | 11.5 / 25.0 / 20.6 mm | 53.3 / 2.5 / 6.6 mm |
| moved > 2 cm during the settle | 1 / 3 / 3 of 5 | 3 / 3 / 2 of 5 |
| fit's own overlap measure, strainer before → after | — | 0.23→0.04 / 0.12→0.03 / 0.02→0.00 |

- **The reference IoU after the settle rises in 3 of 3 seeds** (mean 0.290 → 0.397); seed 0 reaches 0.545, the
  highest on this frame in any run this week (§6b 0.436).
- **Held-out views are flat with this split** (−0.019 to +0.005), unlike the +0.04 with the hand-picked split above,
  so the held-out gain depends on which frames are held out; with 5 frames that see the area, either result is a
  small sample.
- **Seed 0's physics got worse** (53 mm deepest overlap, 3 of 5 move): the fit checks overlap on the visual meshes,
  but physics uses convex-hull colliders, and the upside-down colander's hull is much fatter than the colander.
  Checking overlap on the colliders instead is the next fix.

**Clip B through `g_clip.sh` (resumed at the pipeline, new run dir): the step found nothing to fit and left the scene
unchanged** (1 of 3 move, 1.3 mm, as §7). Not a bug: clip B's 15 subsampled frames are ~3 s apart and the camera moves
~1 m between them; the stove is in view only in the input frame (13% of it in frame 2, where DA3's depth disagrees by
11%). Clips like this need DA3 on denser frames near the input frame.

Data `data/w/pipeline_seed{0,1,2}/`, `data/w/clipB/`. Runs `runs/g14b-pipeline-mv-seed{0,1,2}`, `runs/b-clipB-mv`
(`runs/g14-pipeline-mv-seed0`: the run without the no-overlap term). CPU ~2.5 min per scene for the pipeline; GPU
12 s per clip for the masks.

## Not run
- **More than two scenes.** §6c–6i are on EPIC frame 1096 and §7 on `clip_B_room`. No EgoDex video is on the machine (`~/Desktop/ml-egodex` is the code only).
- **Collider-based overlap check in the multi-view fit (§8):** written (the fit checks overlap on the same convex-hull / tray colliders physics uses, sharing `f5_proxies.tray_or_solid`; the refactor of `f5_proxies.py` gives byte-identical output), but its 3-seed run was **stopped before it finished** when GPU time ended, so there are no results. The §8 numbers are from the voxel-shell version (`9de942b`).
- **Whole video (§8), next:** run DA3 on more frames of the part that sees the scene (only 6 of 15 do); fit the rack and other objects with masks in one frame only; check overlap on the hull colliders, not the visual meshes; clip B (needs denser DA3 frames) and EgoDex; check the SAM 3 masks by hand.
- **FLUX vs Gemini, controlled.** Last week (Gemini) and §6d (FLUX) also differ in the object list, so their numbers don't isolate FLUX. A fair test reruns stages 5–6 with Gemini on Qwen's object list; it costs Gemini calls, so it wasn't run.
- **Real2Sim stage 2** (differentiable physics, DiffSDFSim): not installed; only stage 1 was compared (§6f).
- **Recovering the real cutting board** (§6h): would need a detection pass on the original frame, not on FLUX's edited images.
- **Fix 4 assisted replays per variant, and RAIL:** see §4. §4b ran on PennPAL and RAIL; no other DROID episodes.
- **Task 2 RoboCasa swap + scripted grasp:** the condition (board ≤ 2 cm) was not met in any variant. Best: 6.2 cm, upright.
- **RAIL size-prior replay:** s = 2.69 for the pot contradicts the grasp calibration (0.69) by 3.9×, so a replay would not test anything.

## Blocked
- **Item 6, FLUX.1-Kontext-dev:** unblocked Tue: you accepted the gate and approved the download (32 GB, diffusers parts only). Used in §6d.
- **Item 7, SceneRig:** SAM 3D Objects gate NO and Isaac Sim EULA NO. Not installed, nothing downloaded. SceneRig needs Isaac Sim even for preprocessing (last week §3).
- **Downloads:** FLUX.1-Kontext-dev, 32 GB (Tue, approved). Nothing else.

## Cost and compute
- **Paid calls: 0.** Gemini spend $0.00, so there is no ledger this week. §6d onward run with `SPEND_CAP=0`, which refuses any Gemini call.
- **GPU jobs** (`nvidia-smi` checked first each time; no other user on the card):
  - §6d SimFoundry, FLUX + Qwen (successful attempt): stage 5 550 s / peak 20,779 MiB; stage 6 654 s / 4,141 MiB; stage 7 447 s / 19,265 MiB; stage 8 117 s / 5,737 MiB; stage 11 328 s / 2,967 MiB; stages 10, 12 < 5 s. About 35 min in total.
  - Three failed attempts before it (0 objects; two out-of-memory at 24,047 MiB): logs in `runs/a-recon-general/attempt*`.
  - §6h rerun (stages 6–12): see §6h.
  - §6i seeded runs (3 seeds + a stage-6 repeat): 68 min in total, peak 18,408 MiB (stage 7); see §6i.
  - §7 clip B: see §7.
  - §8 SAM 3 masks across frames: 12 s (one job, after a 120 s wait for another user); clip B's mask step: seconds. All other §4b and §8 work ran on CPU.
  - GPU work stopped Fri early morning; no GPU job was left running.
- **Settle search (§6f–6g), CPU:** 14.5 s (0.3 s rollouts) to 46.5 s (1 s rollouts) for 6 objects on 8 threads; full general pipeline 73 s.
- **CPU:**
  - CoACD: 34–109 s per object (8 runs).
  - Settles: 0.06–11.4 s of physics per 2 s settle. 5 mm boxes cost 12–25× the original hulls.
  - Replays: about 1–2 min each.

## Process notes
- Four EGL processes run in parallel produced at least one wrong IoU: SAM 3 Fix 1A+2 gave 0.000 after the settle in parallel and 0.141 serially, with identical physics. All reported IoUs come from serial runs. The stand-in A column (§1) was re-run serially and matched.

## Figures
- `figures/f1_before_after_input.jpg`: real frame | last week | Fix 1A | Fix 1B, after the 2 s settle, input camera.
- `figures/f2_f12_before_after_input.jpg`: real frame | last week | Fix 2 (5 mm boxes) | Fix 1A + 2.
- `figures/f3_before_after_input.jpg`: real frame | last week | size prior, at start | after the settle.
- `figures/f2_rack_collision_original_vs_boxes.jpg`: stand-in rack, visual vs collision, original hulls (left) vs boxes (right).
- Fix 4 has no figure, because there was no successful replay.
- `figures/g1_general_before_after_input.jpg` (§6c), `figures/g4_general_flux_qwen_before_after_input.jpg` (§6d).
- `figures/g6_settle_methods_compare.jpg` (§6f): push vs sampled search vs Real2Sim stage 1.
- `figures/g8_hulls_compare.jpg` (§6g): boxes vs hulls, push vs search.
- `figures/g11_simfoundry_runs_compare.jpg` (§6h): three SimFoundry runs of stages 6–12 on identical input.
- `figures/f4b_parallel_jaw_success.jpg` (§4b): tape picked and placed with the parallel jaw, real | sim.
- `figures/f4b_RAIL_grasp_step64.png` (§4b): RAIL at the grasp step; one pad lands on top of the carrot.
- `figures/g13_best_of_3_seeds.jpg` (§6i): three seeded SimFoundry runs, start | after; seed 0 chosen.
- `figures/w1_multiview_fit.jpg` (§8): snap vs multi-view fit in the input frame and two held-out frames.
- `figures/b1_clipB_general.jpg` (§7): clip B, real frame | start | after | oblique.

## Open questions for Mellon
- **Simple collision shapes under reconstructed visuals (§6b, §6g):** the scene settles only when physics uses simplified shapes, now one convex hull per object (open tray for containers), under the unchanged reconstructed mesh. Is "visual = reconstruction, collision = convex hull" acceptable for the dataset?
- **Gripper (§4, §4b):** robosuite's 2F-85 cannot hold the tape at any setting tried; a plain parallel jaw (20–40 N per pad) plus an arm gravity-compensation fix gives the first plain success, but only in a scene scaled from the demo. Is the parallel jaw acceptable as the sim gripper, and is a demo-calibrated scale acceptable until depth is solved?
- **Monocular depth without stereo:** a category size prior does not work (§3). Do we accept stereo or other metric depth as a requirement for EPIC-like inputs? Or should the per-object snap use a different metric cue, such as a hand of known size in the frame?
- **Generated meshes with no flat base** (the rice cooker) tip over regardless of pose. Should we level onto the largest stable facet, or replace them with a RoboCasa asset, as Task 2 does for the board?
- **Nested / stacked objects (answered Thu, §6f–6g):** the colander–wok overlap was the wok's box collider around an upside-down (dome) wok, not a pose error. Convex hulls plus a sampled pose search with physics in the loop fix it on this frame.
- **Repeatability (§6h, §6i):** now seeded (stage-6 output identical on repeat), and best-of-3 picks the seed that matches the frame best. It costs 3× the GPU time (~1 h per frame). Is that acceptable per clip, or should N be 1 and the remaining variation accepted?
- **Invented objects (§6h):** FLUX fills each erased region and can paint new objects (a flat board where the rack was), which are then segmented and reconstructed. SimFoundry's guard is a threshold on how much of the mask matches the original frame; shipped values 0.10–0.15. Is 0.15 acceptable, or should every object be detected on the original frame only?
- **Which frame to reconstruct:** frame 1096 was chosen by hand. For EgoDex at scale we need a rule (e.g. the clip's first frame, or the frame with the least hand occlusion).
