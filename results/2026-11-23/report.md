# Reconstruction for the Nov 23 meeting: SimFoundry in MuJoCo, SceneRig, DROID replay

Status as of **2026-11-22 (Sun) night, after the DROID replay**. Living document: the status table is kept current.
Repo: `data-engine-SOL`, branch `nov-recon-molmo-goalscript`. Every number below names the file it comes from; each section gives its command and git SHA.
Machine: RTX 4090 24 GB, driver 580.95.05, shared. Disk: 7.2 GB free on Saturday; **398 GB free on Sunday evening** after space was freed elsewhere on the machine (not by us).

## Status

| # | Task | Status | Evidence |
|---|---|---|---|
| 0 | Take stock | done | this table. No Nov 13 report exists anywhere (searched `~/vla-project`, `~/vla-recon`, this repo); no commits in any repo between Nov 6 and today. |
| 1 | SimFoundry objects → MuJoCo, settle | **done** | `runs/r1-simfoundry-mjcf/` |
| 1b | SimFoundry re-run with real SAM 3 (gated access now verified) | **done.** First attempt hit CUDA OOM at stage 5 (another user's job on the card); resumed at stage 5 once the card was free, and stages 5–12 all passed. 4 objects (no wok, no invented pan); settled and scored like the stand-in run | `runs/a-recon-sam3/stages.tsv`, `runs/r1-simfoundry-sam3-mjcf/`, §4 |
| 2 | Swap handled object (board) for RoboCasa asset | **done; board does not stay put, so the grasp was not run** | `runs/r2-swap-board/` |
| 2b | Environment in MuJoCo (counter, shelf, wall, floor fitted to depth, trimmed to SAM 3 masks) | **done.** Board 18.9 → 7.9 cm, but still 5/6 (stand-in) and 4/4 (SAM 3) move; every mover starts inside a wall, counter or other object | §2b, `runs/r3-env/` |
| 3 | SceneRig on frame 1096 | **blocked, not installed**: ~150 GB disk (5.5 GB free on Saturday; 398 GB free Sunday evening), gated SAM 3D, Isaac Sim required even for preprocessing, Claude key by default | §3 |
| 4 | SceneRig vs SimFoundry | **SimFoundry column done** (reference masks, IoU, counter, settling); SceneRig column blocked by Task 3 | §4, `runs/r4-compare/` |
| 5 | DROID open-loop replay | **0/2 plain, 1/2 with a grasp assist.** With SimFoundry's monocular depth, alignment fails (objects 1.3–1.45× too far). With stereo depth + per-object snap (PennPAL, 5b–5c), the scene lines up with the real robot; plain replay still fails (the sim gripper drops the tape); with the grasp assist, **PennPAL succeeds**. RAIL stereo needs the ZED SDK (sudo) | §5, `runs/d1-*`, `runs/d1w-*` |
| 6 | Cost and compute | **done for what ran**: both SimFoundry runs measured; SceneRig/Real2Gym paper figures only | §6 |
| 7 | Real2Gym (bonus) | **feasibility checked; blocked** (needs an OpenAI/Codex account; no license). Not run. | §7 |
| 7b | Real2Gym as a SceneRig fallback: requirements table | **done** (repo + paper, no installs) | §7b |

**Data:** every `runs/...` path below is also copied, as of Sunday night, under `data/runs/...` in this folder (`data/README.md`).

## Machine state found at the start (affects everything below)
- **The sim env `ie` had been deleted** (`~/miniconda3/envs/` was empty). Rebuilt with `bash env/install.sh` (log `logs/ie-rebuild-2026-11-21.log`). robosuite `5ce6643f`, robocasa `4f8a2980`, mujoco 3.3.1, numpy 2.2.5 match the pins. Unpinned deps drifted slightly (e.g. opencv-python 5.0.0.93 → 5.1.0.95, pillow 12.3.0 → 13.0.0). The script's last step (`setup_macros`) stops at an interactive prompt because `macros_private.py` already exists; harmless. Added `imageio-ffmpeg` for mp4 writing.
- **Disk:** 7.2 GB free on a 1.9 TB disk (was 55 GB on Nov 6). Our home is 133 GB; the rest is outside our directories. `conda clean` freed only 9 MB: the 8.9 GB package cache is hardlinked into the existing envs. Nothing was deleted.
- **Keys / tokens on the box:** no HF token, no OpenAI key, no Anthropic API key in the environment. This decides what SceneRig can run (Task 3).

## 1. SimFoundry objects into MuJoCo (CPU)

**Input:** the Nov 6 SimFoundry run on clip_A_task, `img_idx=2` = `frame_0047` = **EPIC P01_108 source frame 1096** (same frame as the brief, so no re-run). Grounding DINO + SAM 2.1 stand-in for SAM 3, as on Nov 6. Stage-11 sim-ready objects (URDF, visual OBJ, CoACD hulls), stage-8 `y_up` poses, stage-4 `cam2world`.

**Conversion** (`probes/r1_build_mjcf.py`, trimesh only; `probes/r1_settle.py`, MuJoCo only, separate process for EGL):
- One free body per object: SimFoundry's mass and inertia from the URDF, visual mesh with its texture (no collision), and one MuJoCo mesh geom per CoACD hull with the URDF's per-hull scale. Check: the union box of the scaled hulls matches the visual mesh box to within 3 mm on every object (`mesh_check.json`), so the per-hull scale is read correctly.
- Initial pose = `cam2world @ y_up`, the same transform SimFoundry's stage 12 uses (`12_stabilize_physics.py:180-183`), without its +5 cm drop.
- Support = SimFoundry's single support plane (z = 0 in its stage-4 world frame, fitted to the counter). It is an infinite plane: no counter edge, wall or sink.
- Physics, identical for every method in this report: `timestep 0.002, integrator implicitfast, cone pyramidal, gravity -9.81`, MuJoCo default contact solver, 2.0 s settle. Hull friction = SimFoundry's per-object lateral friction; counter friction 0.8.
- Input camera: DA3 intrinsics × 3 (1344 × 756) via MuJoCo's `focalpixel` (fx 761.6, fy 706.6). **Check:** a marker rendered at each object's origin lands within 0.6 px of its pinhole projection on all 6 (`camera_selfcheck.json`).

**Important difference from SimFoundry's own physics:** its stage 12 sets every object's velocity to zero after each PyBullet step (`12_stabilize_physics.py:52-54, 88-92`), a quasi-static settle that cannot throw anything. The 1.25 m "throws" on Nov 6 happened in OmniGibson (stage 14). Below is a plain dynamic settle.

### Scale check and hulls
| Object (SimFoundry iter) | Recon OBB, sorted (m) | RoboCasa category | Closest-size RoboCasa instance, sorted (m) | RoboCasa range of longest side (m), n | CoACD hulls |
|---|---|---|---|---|---|
| colander+spatula (iter_0) | 0.224 × 0.160 × 0.159 | colander | Colander009: 0.274 × 0.241 × 0.137 | 0.254–0.406, n=12 | 32 |
| wok (iter_1) | 0.203 × 0.186 × 0.069 | pan | pan_7: 0.386 × 0.200 × 0.032 | 0.377–0.435, n=19 | 32 |
| frying pan (likely invented) (iter_2) | 0.265 × 0.139 × 0.070 | pan | pan_7: 0.386 × 0.200 × 0.032 | 0.377–0.435, n=19 | 22 |
| dish rack (iter_3) | 0.398 × 0.325 × 0.126 | none in RoboCasa | — | — | 32 |
| cutting board (iter_4) | 0.278 × 0.201 × 0.024 | cutting_board | cutting_board_12: 0.282 × 0.211 × 0.014 | 0.282–0.376, n=12 | 1 |
| rice cooker (iter_5) | 0.227 × 0.165 × 0.149 | none in RoboCasa | — | — | 18 |

Files: `runs/r1-simfoundry-mjcf/mesh_check.json`, `runs/r1-simfoundry-mjcf/robocasa_sizes.json`

- **Scale:** the cutting board matches RoboCasa's smallest board to within 5% on the two long sides; RoboCasa boards are thinner (1.4 cm vs 2.4 cm). The wok and the invented frying pan are **about half the length of every RoboCasa pan** (0.20–0.27 m vs 0.38–0.44 m), but RoboCasa's pan length includes the handle, and the reconstructed wok's handle is partly out of frame. RoboCasa has no wok, dish-rack or rice-cooker category (`robocasa_sizes.json` reports "not a RoboCasa category"; a `lightwheel/dish_rack` asset folder exists but is not registered).
- The colander mesh is the merged colander + spatula from Nov 6 and is smaller than every RoboCasa colander.

### Settling: interpenetration and displacement
| Object | Initial interpenetration, max (mm) [with] | Lowest point z at start (mm) | Displacement after 2 s: raw / fix / fix_plane (cm) | Max during settle: raw / fix / fix_plane (cm) | Rotation after 2 s: raw / fix / fix_plane (°) | Lift applied by fix (cm) |
|---|---|---|---|---|---|---|
| colander+spatula | 28.0 [o2:25.1, o3:28.0] | 5.6 | 6.6 / 10.5 / 6.7 | 7.0 / 10.5 / 6.7 | 42 / 36 / 45 | 8.9 |
| wok | 8.7 [o2:8.7, o3:1.8] | 85.0 | 2.2 / 3.8 / 11.3 | 2.5 / 5.6 / 11.3 | 49 / 39 / 124 | 19.8 |
| frying pan (likely invented) | 30.5 [o0:25.1, o1:8.7, o3:30.5] | 60.5 | 5.0 / 7.3 / 3.8 | 6.2 / 11.3 / 3.8 | 33 / 22 / 4 | 21.5 |
| dish rack | 30.5 [support:5.7, o0:28.0, o1:1.8, o2:30.5, o4:0.4] | -5.7 | 0.9 / 0.8 / 5.1 | 1.1 / 0.8 / 5.1 | 4 / 4 / 7 | 0.9 |
| cutting board | 0.4 [o3:0.4] | 27.5 | 18.9 / 18.6 / 19.5 | 19.5 / 19.2 / 20.2 | 69 / 69 / 69 | 0.3 |
| rice cooker | 12.0 [support:12.0] | -12.0 | 3.5 / 3.2 / 3.2 | 4.6 / 3.7 / 3.7 | 24 / 17 / 17 | 1.5 |
| **moved > 2 cm** | | | **5/6** / **5/6** / **6/6** | | | |

o0..o5 = iter_0..iter_5; `support` = counter plane. Files: `runs/r1-simfoundry-mjcf/<variant>/settle.json`, `runs/r1-simfoundry-mjcf/camera_selfcheck.json`

Variants (`probes/r1_settle.py`):
- **raw**: all six objects at the reconstructed pose, released together.
- **fix** (the cheap fix from the brief): objects added bottom-up by lowest point; each is lifted until it overlaps nothing already placed, plus 3 mm; each new object gets a 0.3 s settle at damping 5; then all are released, undamped, for 2 s. Displacement is measured from the reconstructed pose, so the lift counts.
- **fix_plane**: the same, but the lift only resolves overlap with the counter plane, leaving object-object overlap in place.

**What this shows:**
- **Nothing is "thrown" in MuJoCo.** The largest motion is the board's 19–20 cm, which is the board falling flat: in the frame it leans on the wall, and SimFoundry has no wall. Every other object moves 1–11 cm.
- **5 of 6 objects move more than 2 cm in the raw settle.** Only the dish rack stays put (0.9 cm). The main cause is **interpenetration between objects of up to 3 cm**: the colander, wok and frying pan each overlap the rack and each other, because they are nested in it in the real scene. The rack's convex hulls fill its interior, so in the sim nothing can sit *inside* the rack. Two objects also start below the counter (rack −5.7 mm, rice cooker −12 mm).
- **The cheap fix does not help, and lifting makes it worse.** To clear the rack's hulls, the wok and frying pan had to be lifted 20–22 cm, and they then drop back. Lifting only against the counter (fix_plane) leaves the 3 cm object-object overlaps, and contact forces push the nested objects apart: 6/6 move. A real fix for nested objects needs collision geometry that keeps the rack's interior open (finer CoACD or more hulls on containers), not a different settle schedule.

Figures: `figures/t1_settle_input_view.jpg` (real frame | reconstructed pose | after 2 s, for each variant, from the input camera), `figures/t1_settle_oblique.jpg`. Videos: `videos/t1_settle_raw_input.mp4`, `videos/t1_settle_raw_oblique.mp4`, `videos/t1_settle_fix_oblique.mp4`.

**Command and git SHA:** `data-engine-SOL` @ `d302819` (ie env).
```bash
~/miniconda3/envs/ie/bin/python probes/r1_build_mjcf.py --scene-dir ~/vla-recon/repos/SimFoundry/Data/clip_A_task --labels '{"iter_0":"colander+spatula","iter_1":"wok","iter_2":"frying pan (likely invented)","iter_3":"dish rack","iter_4":"cutting board","iter_5":"rice cooker"}' --out runs/r1-simfoundry-mjcf
```
```bash
~/miniconda3/envs/ie/bin/python probes/r1_settle.py --run runs/r1-simfoundry-mjcf --variants raw fix fix_plane
```
```bash
~/miniconda3/envs/ie/bin/python probes/r1_robocasa_sizes.py --categories cutting_board pan saucepan pot dish_rack colander rice_cooker spatula --out runs/r1-simfoundry-mjcf/robocasa_sizes.json
```
Labels are from the Nov 6 report (iter_0 is the colander + spatula mesh SimFoundry labelled "wok"; iter_2 is the "frying pan" that is probably invented by Gemini's erase step).

### 1b. Re-run with real SAM 3 (gated access granted during the weekend)

SimFoundry stages 3–12 re-run on the same frame with real SAM 3 instead of the Grounding DINO + SAM 2.1 stand-in, then converted and settled exactly as above. The first attempt ran out of GPU memory at stage 5 when another user's 10.8 GB job started on the shared card; it was resumed at stage 5 once the card was free.
- **Objects:** 4, labels correct by eye: colander + spatula, dish rack, cutting board, rice cooker. The wok is missed, and nothing is invented.
- **Raw 2 s settle:** **4/4** move > 2 cm (board 28.6 cm / 74°, rice cooker 17.8 cm / 101°, colander 7.4 cm, rack 3.2 cm). File: `runs/r1-simfoundry-sam3-mjcf/raw/settle.json`.
- Mask IoU: §4. Stage times and spend: §6.

**Command and git SHA** (SimFoundry checkout @ `8aef5cb` (our local patches on upstream `9e34ebe`); `facebook/sam3` @ `3c879f39`): `data-engine-SOL` @ `ee35bc0 (runner), a27724a (MuJoCo/IoU)`.
```bash
SCENE=clip_A_task_sam3 SEGMENTER=sam3 SPEND_CAP=3.00 bash probes/a_recon_stages.sh runs/a-recon-sam3 "3 4 5 6 7 8 10 11 12" s3_ground.img_idx=2 s3_ground.floor_threshold=0.3 's3_ground.floor_categories=[counter]' s5_scene.end_iter=6 s5_scene.boundary_proportion=null "s5_scene.force_categories=[spatula,colander,wok,dish rack,cutting board,rice cooker]"
```
```bash
# resumed after the stage-5 OOM with the same arguments and stages "5 6 7 8 10 11 12"
```
```bash
~/miniconda3/envs/ie/bin/python probes/r1_build_mjcf.py --scene-dir ~/vla-recon/repos/SimFoundry/Data/clip_A_task_sam3 --labels '{"iter_0":"colander+spatula","iter_1":"dish rack","iter_2":"cutting board","iter_3":"rice cooker"}' --out runs/r1-simfoundry-sam3-mjcf
```
```bash
~/miniconda3/envs/ie/bin/python probes/r1_settle.py --run runs/r1-simfoundry-sam3-mjcf --variants raw
```

**Videos:** `videos/t1b_settle_sam3_raw_oblique.mp4`.

## 2. Swap the handled object for a RoboCasa asset (CPU)

**Handled object:** the chopping board. The clip's goal script (`runs/s2-probe-v1/scripts/P01_108_9.json`, Gemini, clip frames 1066–1436, which contains 1096) is `reach chopping board → grasp chopping board → …`. EPIC's annotation agrees ("pick up cutting board" 1116–1155).

**What ran** (`probes/r2_swap.py`): RoboCasa's `cutting_board_12`, the closest in size of the 12 boards, built exactly as RoboCasa spawns it: `MJCFObject` with the category's mjcf kwargs, i.e. category scale 1.35, density 100, friction (0.95, 0.3, 0.1) and RoboCasa's solref/solimp. It is **not rescaled to match**. It is attached into the Task 1 scene with `MjSpec.attach`, so its collision geometry and inertia are RoboCasa's own. Pose: its bounding box is aligned with the reconstructed board's oriented box (long/middle/short axes matched, centres coincide). The other five reconstructed objects stay at their reconstructed poses. Same physics as Task 1, raw settle.

| | Reconstructed board (SimFoundry) | RoboCasa `cutting_board_12` (unscaled, category scale 1.35) |
|---|---|---|
| Size, sorted (m) | 0.278 × 0.201 × 0.024 | 0.282 × 0.211 × 0.014 |
| Ratio RoboCasa / recon, sorted | | 1.016 / 1.048 / 0.566 |
| Mass (kg) | 0.61 (SimFoundry) | 0.2826 (density 100) |
| Placed tilt from lying flat (°) | | 68.5 |
| Initial interpenetration (mm) | | o3: 8.8 |
| Displacement / rotation after 2 s | | 19.8 cm / 69° |
| Stays put (≤ 2 cm)? | | **no** |

File: `runs/r2-swap-board/swap.json`

**Result:** the board starts leaning at 68.5° from flat, exactly where the reconstruction has it, and **falls flat within 2 s** (19.8 cm, 69°), just like the reconstructed board in Task 1. The cause is the missing wall, not the swap. **The brief's condition ("if it stays put") is not met, so the scripted grasp was not run.** Placing the board flat by hand would test the grasp, but not on a reconstructed scene. Once Task 3 provides a wall collider, re-running this swap in the SceneRig scene is the meaningful version.

Figure: `figures/t2_board_swap.jpg`. Video: `videos/t2_board_swap_oblique.mp4`.

**Command and git SHA:** `data-engine-SOL` @ `d302819`.
```bash
~/miniconda3/envs/ie/bin/python probes/r2_swap.py --run runs/r1-simfoundry-mjcf --iter iter_4 --category cutting_board --model cutting_board_12 --out runs/r2-swap-board
```

## 2b. The environment in MuJoCo: counter, shelf, wall and floor from frame-1096 depth (added Sunday night)
This is our stand-in for SceneRig's support surfaces: planes fitted to the depth we already have, trimmed to SAM 3 masks and added as static boxes. There is no background mesh, because MuJoCo collides a mesh as its convex hull, so one kitchen mesh would act as a solid block.

**Masks:** real SAM 3 on frame 1096 (`probes/r3_env_masks.py`, `runs/r3-env/env_masks_overlay.png`, checked by eye).
- Counter = union of "countertop", "kitchen counter", "counter", "sink" and "draining board". The first three alone missed the stainless sink unit the rack stands on.
- Wall = "backsplash", "tiled wall", "wall".
- Side finding: the counter mask also covers the white trolley, and **the rice cooker sits on the trolley's top shelf, not on the counter**. SimFoundry's single counter plane could not express that.

**Fit** (`probes/r3_env_fit.py`; SimFoundry's frame point cloud, only the points whose pixel is inside each mask):
- **Counter:** RANSAC plane, 3° from SimFoundry's counter plane, RMS 9 mm. One box per connected patch (2 cm grid), so surfaces keep their real edges: 0.57 × 0.43 m (drainboard under the rack), 0.47 × 0.30 m (right of the sink), 0.28 × 0.24 m (trolley shelf, at counter height within 2 cm).
- **Wall:** one plane on the tiled backsplash, 0.68 × 0.36 m, RMS 5 mm, 6.7° from vertical.
- **Assumed, not observed:** a 12 cm counter strip along the foot of the wall. The counter right in front of the backsplash is hidden behind the rack in this view.
- **Floor:** a plane 0.70 m below the counter, RMS 6 mm.
- Files: `runs/r3-env/<scene>/env_fit.json`, `env_fit_topdown.png`.

**Same 2 s settle as §1** (raw variant, identical physics), with the infinite plane replaced by these colliders:

| Object | Stand-in: plane only → with environment (cm, °) | Real SAM 3: plane only → with environment (cm, °) | Starts inside (mm) | Cause |
|---|---|---|---|---|
| cutting board | 18.9, 69° → **7.9, 61°** | 28.6, 74° → **6.3, 47°** | wall 24.9 / wall 18.5 + rack 24.6 | inside the environment |
| rice cooker | 3.5, 24° → 3.7, 36° | 17.8, 101° → 80.2, 109° (rolls off the shelf to the floor) | shelf 12.0 / shelf 14.7 | inside the environment |
| dish rack | 0.9 → 0.8 (stays) | 3.2 → 3.2 | — / counter 40.7 | — / inside the environment |
| colander + spatula | 6.6 → 6.8 | 7.3 → 7.0 | objects 25–28 / object 6.4 | inside another object |
| wok | 2.2 → 2.9 | not reconstructed | object 8.7 | inside another object |
| frying pan (invented) | 5.0 → 5.1 | not produced | objects 9–31 | inside another object |
| **moved > 2 cm** | **5/6 → 5/6** | **4/4 → 4/4** | | |

Files: `runs/r3-env/<scene>/raw/settle.json`, `causes.json` (`probes/r3_causes.py`).

**Why each object moved** (step 2):
- **Labels:** "inside the environment" (starts > 5 mm inside a counter, shelf or wall), "inside another object", "dropped" (floating), "fell over" (nothing to lean on).
- **Result:** every object that moves starts inside something. **None is floating**, and **none simply tips over for lack of support** now that the wall exists.
- **Ablation:** settling each object alone confirms this for objects resting on the counter. For objects stacked on others (colander, wok, pan), "alone" also removes what they rest on, so their label rests on the overlap alone.

**So which fix matters:**
- The wall was necessary: the board moves 2.4–4.5× less.
- The remaining motion is starting poses that overlap. Stand-in: 2 inside the environment, 3 inside other objects. SAM 3: 3 inside the environment, 1 inside another object.
  - Fixing the overlap with the environment is a depth/pose problem: the board sits 2–2.5 cm behind the wall the depth sees, and the rack 4 cm into the counter.
  - Fixing the overlap between objects is a collision-shape problem: CoACD hulls fill the rack's interior (§1).

![Settle with the fitted environment. Top left: §1 plane-only scene after 2 s. Top right: with environment, before. Bottom left: with environment, after 2 s. Bottom right: oblique view, after.](figures/t1b_settle_with_environment.jpg)

**Command and git SHA**: `data-engine-SOL` @ `ad34c6b`.
```bash
cd ~/vla-recon/repos/SimFoundry && ~/miniforge3/envs/simfoundry/bin/python ~/Desktop/data-engine-SOL/probes/r3_env_masks.py --frame Data/clip_A_task/s1_video/frames_subsampled_15/frame_0047.png --out ~/Desktop/data-engine-SOL/runs/r3-env
```
```bash
for b in r1-simfoundry-mjcf r1-simfoundry-sam3-mjcf; do ~/miniconda3/envs/ie/bin/python probes/r3_env_fit.py --base-run runs/$b --masks runs/r3-env/env_masks.npz --out runs/r3-env/$b; ~/miniconda3/envs/ie/bin/python probes/r1_settle.py --run runs/r3-env/$b --variants raw; ~/miniconda3/envs/ie/bin/python probes/r3_causes.py --run runs/r3-env/$b; done
```

**Figures:** `figures/t2b_environment_masks.png`, `figures/t2b_environment_fit_topdown.png`, `figures/t1b_settle_with_environment.jpg`.

**Videos:** `videos/t2b_settle_environment_input.mp4`, `videos/t2b_settle_environment_oblique.mp4`.

## 3. SceneRig on frame 1096: blocked before install

Nothing was installed or run. The repo (github.com/Red-Fairy/SceneRig, read at HEAD on 2026-11-21) needs, before it can process a single image:
- **Disk: about 150 GB** (`README.md:32`); we have 5.5 GB. Weights alone (HF API sizes): SAM 3D Objects 13.2 GB, MolmoPoint-8B 34.7 GB, Qwen-Image-Edit-2509 57.7 GB, SAM 3 (`sam3.pt` only, ~3.45 GB), MoGe-2 1.3 GB.
- **Gated models:** `facebook/sam3` and `facebook/sam-3d-objects` are both manually gated (`scripts/download_weights.sh`). There is no switch to substitute SAM 2 or skip SAM 3D. You now have SAM 3 access; SAM 3D is a separate gate.
- **Isaac Sim 5.1.0, even for preprocessing.** The runner hard-requires `physics/pose_changes.json` (`lib/runners/static_scene.py:36-77`), which only the Isaac settle writes. That means the Isaac EULA and a large install.
- **A Claude key by default** (`claude-opus-5`; $4.22 per scene per the paper's Appendix D). The code routes every provider through an OpenAI-compatible client chosen from the model name (`lib/utils/common.py:892-958`), so Gemini may work, but nobody has tested it. GPT-Image-2 is optional.
- **Output:** USD, `.blend`, and a GLB per object. **No MJCF or URDF writer.** Support surfaces become static triangle-mesh colliders in USD (`isaac_add_physics.py:14`).
- **Its trajectory replay is not on DROID.** The paper's 20/25 (SceneRig) vs 9/25 (SimFoundry) comes from 25 teleop demos on the authors' own calibrated bimanual robot in Isaac Sim (§5.2; the paper never mentions DROID). The criterion (App. C.4–C.5) is a geometric predicate on final object centroids relative to the container: a rim circle for plates and bowls, a wall circle for cups, the bin's box for bins. A missing required object counts as a failure, and so does a hallucinated object left outside the bin.
Sources: subagent read of the repo and paper. I re-checked the disk line, the `pose_changes.json` requirement and the absence of DROID in the paper text myself.

**Command and git SHA:** nothing was installed or run. Repos read at HEAD on 2026-11-21 (SceneRig: github.com/Red-Fairy/SceneRig; Real2Gym: `real2gym/Real2Gym` @ `512548cd`, `real2gym/R2G_Agent` @ `c4c904b6`).

## 4. SceneRig vs SimFoundry on frame 1096

**Reference masks** (one shared set, `runs/r4-compare/ref_masks_960x540.npz`, all checked by eye in `ref_masks_overlay.png`):
- Cutting board, rice cooker and wok come from the Nov 6 SAM 2.1 video tracks (seeded by Grounding DINO at 1096).
- Colander and dish rack were not tracked on Nov 6. They are SAM 2.1.1 image masks from box + point prompts I picked by eye, recorded in `ref_masks.json` (predicted IoU 0.92 and 0.87).
- The spatula is not a reference object: SimFoundry merged it into the colander mesh, and that mesh is scored against the colander.
- The counter is not scored with a mask: the Nov 6 "counter" track is speckle along edges, so it is unusable.

**IoU:** MuJoCo segmentation from the input camera (visible pixels per body, so occlusion matches the reference), downsampled to 960 × 540. A mean over the 5 reference objects counts a missing object as 0. This is a 2D proxy; EPIC has no 3D ground truth.

| Reference object | SimFoundry (GDINO + SAM 2.1 stand-in), reconstructed | stand-in, after 2 s settle | SimFoundry (real SAM 3), reconstructed | real SAM 3, after 2 s settle | SceneRig |
|---|---|---|---|---|---|
| cutting board | 0.666 | 0.294 | **0.707** | 0.330 | blocked (§3) |
| rice cooker | 0.763 | 0.652 | **0.802** | 0.098 | blocked (§3) |
| wok | 0.577 | 0.347 | 0 (not reconstructed) | 0 | blocked (§3) |
| colander | 0.502 | 0.563 | **0.667** | 0.384 | blocked (§3) |
| dish rack | 0.430 | 0.385 | 0.330 | 0.282 | blocked (§3) |
| frying pan (no real object) | — (5243 px, invented) | — (5880 px) | not produced | not produced | blocked (§3) |
| **mean over the 5 reference objects** | **0.588** | **0.448** | **0.501** | **0.219** | blocked (§3) |

Files: `runs/r4-compare/simfoundry_iou.json`, `runs/r4-compare/simfoundry_sam3_iou.json`; figures `runs/r4-compare/simfoundry_*_overlay.png`, `simfoundry_sam3_*_overlay.png` (reference outlines in white).

**Real SAM 3 vs the stand-in:** with real SAM 3, SimFoundry found 4 objects instead of 6. It missed the wok, and it no longer invents a frying pan; the 4 labels are correct by eye. The objects it did find match the image better (board, rice cooker and colander IoU are up 0.04–0.17), but the mean over the 5 references drops (0.588 → 0.501) because the wok counts as 0. After settling, the SAM 3 scene does worse (0.219), mainly because the rice cooker starts 14.7 mm below the counter plane, gets pushed up and rolls over (101°, 17.8 cm). Same input frame, same counter-plane fit settings, same MuJoCo settings.

![SimFoundry with real SAM 3: IoU overlays at the reconstructed pose (left) and after the 2 s settle (right)](figures/t4_simfoundry_sam3_iou.png)

**Counter:** SimFoundry's only support is an infinite plane at its fitted counter height. It has no extent, edge, wall or sink, so "does the counter match the image in extent" is no for SimFoundry by construction.

**Settling** (identical MuJoCo settings, §1 raw variant): SimFoundry stand-in 5/6 objects move more than 2 cm; real SAM 3 **4/4** (board 28.6 cm / 74°, rice cooker 17.8 cm / 101°, colander 7.4 cm, rack 3.2 cm; `runs/r1-simfoundry-sam3-mjcf/raw/settle.json`). No object leaves the support (an infinite plane cannot be left). As before, the board leans on a wall in the frame and falls flat without one.

**Command and git SHA**: `data-engine-SOL` @ `85009a7 (reference masks, stand-in IoU), a27724a (SAM 3 IoU)`.
```bash
~/miniforge3/envs/simfoundry/bin/python probes/r4_ref_masks.py --frame ~/vla-recon/repos/SimFoundry/Data/clip_A_task/s1_video/frames_subsampled_15/frame_0047.png --out runs/r4-compare
```
```bash
~/miniconda3/envs/ie/bin/python probes/r4_iou.py --model runs/r1-simfoundry-mjcf/raw/model.xml --traj runs/r1-simfoundry-mjcf/raw/traj.npz --bodies '{"cutting board":"o4","rice cooker":"o5","wok":"o1","colander":"o0","dish rack":"o3","frying pan (no real object)":"o2"}' --frame ~/vla-recon/repos/SimFoundry/Data/clip_A_task/s1_video/frames_subsampled_15/frame_0047.png --method simfoundry --out runs/r4-compare
```
```bash
~/miniconda3/envs/ie/bin/python probes/r4_iou.py --model runs/r1-simfoundry-sam3-mjcf/raw/model.xml --traj runs/r1-simfoundry-sam3-mjcf/raw/traj.npz --bodies '{"colander":"o0","dish rack":"o1","cutting board":"o2","rice cooker":"o3"}' --frame ~/vla-recon/repos/SimFoundry/Data/clip_A_task/s1_video/frames_subsampled_15/frame_0047.png --method simfoundry_sam3 --out runs/r4-compare
```

**Figures:** `figures/t4_reference_masks.png`, `figures/t4_simfoundry_iou_recon.png`, `figures/t4_simfoundry_iou_settled.png`, `figures/t4_simfoundry_sam3_iou.png`.

## 5. DROID open-loop replay

**Bottom line:** plain replay **0/2**. With a grasp assist, **1/2**: PennPAL, and only on the stereo-aligned scene (5b, 5c). Both real episodes succeeded.

### 5a. SimFoundry's own (monocular) depth

**Method: "SimFoundry with substitutions: Qwen3-VL-8B for Gemini text calls; real SAM 3; Gemini 3 Pro Image for object removal/completion".**
- **Episodes:** RAIL 2023-06-29 13:57:05 (carrot into the silver pot; robot is an FR3, modelled as a Panda) and PennPAL 2023-04-29 18:21:36 (tape roll onto the plate). Both are DROID `success`.
- **Calibration:** KarlP GT, mask IoU 0.91 / 0.89.
- **Dropped:** WEIRD 2023-12-06 (the robot body blocks the view and the objects are tiny) and TRI.
- **Input:** the first 1 s of the calibrated external camera (before the arm enters); SimFoundry stages 1b–12 on frame 0, `force_categories` = the moved object + the container.
- **Calibration check** (`probes/d0_droid_calib_check.py`, `runs/d0-droid-calib/calib_overlay_*.png`): robosuite's Panda rendered at the recorded joints through the KarlP camera lies on the real arm in both episodes (Euler `xyz`, camera→base, OpenCV axes), so the robot side is right.
- **Replay** (`probes/d1_droid_replay.py`):
  - Robot base placed at `cam2world_SimFoundry · inv(cam2base_KarlP)`.
  - 1 s settle with the arm at step 0.
  - Arm joints replayed kinematically at 15 Hz (`observation/robot_state/joint_positions`), gripper from `action/gripper_position` via robosuite's Robotiq actuators; objects move only by physics.
  - **Success = SceneRig-style centroid-in-container** at the end (moved object's COM inside the container's hull box in xy, z between its bottom and top + 5 cm).

| Episode | Scene scale | Grip | Grip site → object at grasp | Object lifted | Object moved | Release point → container centre (xy) | Success |
|---|---|---|---|---|---|---|---|
| RAIL carrot → pot | as reconstructed (1.0) | position | 23.6 cm | 0 | 0.1 cm | — | no |
| RAIL | 0.69, calibrated from the recorded grasp | position | 2.7 cm | 6.3 cm | 9.4 cm | 9.5 cm | no (dropped after lift) |
| RAIL | 0.69 | binary | 2.7 cm | 3.7 cm | 10.5 cm | 9.5 cm | no (dropped) |
| PennPAL tape → plate | 1.0 | position | 20.0 cm | 0 | 0 | 13.6 cm | no |
| PennPAL | 0.75, calibrated | position | 12.9 cm | 0.1 cm | 12.5 cm (pushed) | 17.1 cm | no |
| PennPAL | 0.75 | binary | 12.9 cm | 0.1 cm | 12.5 cm (pushed) | 5.2 cm | no |

Files: `runs/d1-<lab>-<scale>[-<grip>]/replay.json`, `replay_real_vs_sim.mp4` (real left, sim right), `traj.npz`.
- **"Calibrated" scale** is fitted from the demonstration itself: it is the s that puts the moved object, along its camera ray, closest to the grip site at the recorded grasp step. A new task would not have this, so it is an upper bound on what monocular depth plus one scale fix can do.
- **"Binary" grip:** full close while DROID commands > 0.5, standing in for the force-limited real Robotiq.
- RAIL `grasp` without a grip suffix = position grip.

![DROID replay, real (left) vs sim (right). Top: PennPAL at steps 0, 57 (grasp), 110. Bottom: RAIL at steps 0, 64 (grasp), 133.](figures/t5_droid_replay_real_vs_sim.jpg)

**Why it fails:**
1. **Depth.** SimFoundry's monocular depth puts the objects 1.3–1.45× too far from the camera (RAIL scale 0.69, PennPAL 0.75). Its intrinsics are not the problem: fx 184.0 vs the real 183.9 at 448 px. Unscaled, the gripper closes 20–24 cm from the object.
2. **One scale is not enough.** Even after rescaling, the PennPAL tape is 12.9 cm off and the RAIL release point is 9.5 cm from the pot. The depth error differs per object (the tape is also off sideways: 0.50 m vs 0.37 m in the camera's x).
3. **Hold.** RAIL's carrot is picked up (lifted 4–6 cm) and then slips out of robosuite's Robotiq (kp 20). That is a separate sim-gripper issue we did not tune.

**Segmentation problems on the way** (each cost a re-run from stage 5):
- SAM 3 does not find RAIL's toy carrot as "carrot"; "yellow carrot" works (0.51).
- On PennPAL, "tape" matched both a white tape scrap on the table and the roll. Stage 5 works on a Gemini-upsampled copy of the frame, took the scrap first, and Gemini completed it into a rock-like object. "roll of tape" fixed it.

**Cost:** 4 SimFoundry runs (2 redos), 18 Gemini image calls, **$2.49**. Text: 14 Qwen3-VL calls, $0. Stage time 270 / 665 / 599 / 358 s. Proposed fixes, in order: metric depth, per-object alignment, a stronger gripper model. The first two were done next (5b).

**Command and git SHA** (SimFoundry checkout @ `a0d9752` (Qwen3-VL text backend); episodes downloaded over HTTPS from `gs://gresearch/robotics/droid_raw/1.0.1/`): `data-engine-SOL` @ `650f392 (runner, d0, d1), a5729e2 (d1 binary grip)`.
```bash
export SIMFOUNDRY_VLM_BACKEND=qwen3vl SIMFOUNDRY_QWEN_MAX_GPU_GIB=14
```
```bash
SCENE=droid_RAIL VIDEO=~/vla-recon/droid/RAIL/first1s_24259877.mp4 SEGMENTER=sam3 SPEND_CAP=1.60 bash probes/a_recon_stages.sh runs/droid-recon-RAIL "1b 2 3 4 5 6 7 8 10 11 12" s3_ground.img_idx=0 s3_ground.floor_threshold=0.3 "s3_ground.floor_categories=[counter,countertop,table]" s5_scene.img_idx=0 s5_scene.end_iter=2 s5_scene.boundary_proportion=null "s5_scene.force_categories=[carrot,pot]"
```
```bash
# redo from stage 5 in droid_RAIL2 (stages 1-4 copied) with "s5_scene.force_categories=[yellow carrot,pot]", SPEND_CAP=1.00, run dir runs/droid-recon-RAIL2
```
```bash
# PennPAL: same, VIDEO=~/vla-recon/droid/PennPAL/first1s_25455306.mp4, "s3_ground.floor_categories=[table]"; redo from stage 5 in droid_PennPAL2 with "s5_scene.force_categories=[roll of tape,plate]" (runs/droid-recon-PennPAL2)
```
```bash
~/miniconda3/envs/ie/bin/python probes/r1_build_mjcf.py --scene-dir ~/vla-recon/repos/SimFoundry/Data/droid_RAIL2 --img-idx 0 --labels '{"iter_0":"yellow carrot","iter_1":"pot"}' --out runs/d-RAIL-mjcf
```
```bash
~/miniconda3/envs/ie/bin/python probes/r1_build_mjcf.py --scene-dir ~/vla-recon/repos/SimFoundry/Data/droid_PennPAL2 --img-idx 0 --labels '{"iter_0":"plate","iter_1":"roll of tape"}' --out runs/d-PennPAL-mjcf
```
```bash
for l in RAIL PennPAL; do ~/miniconda3/envs/ie/bin/python probes/d0_droid_calib_check.py --episode-dir ~/vla-recon/droid/$l --karlp ~/vla-recon/droid/karlp --steps 0,70,110 --out runs/d0-droid-calib; done
```
```bash
~/miniconda3/envs/ie/bin/python probes/d1_droid_replay.py --spec runs/d-RAIL-mjcf/scene_spec.json --episode-dir ~/vla-recon/droid/RAIL --karlp ~/vla-recon/droid/karlp --object o0 --container o1 --scale <none|grasp> --grip <position|binary> --out runs/d1-RAIL-<scale>[-<grip>]
```
```bash
~/miniconda3/envs/ie/bin/python probes/d1_droid_replay.py --spec runs/d-PennPAL-mjcf/scene_spec.json --episode-dir ~/vla-recon/droid/PennPAL --karlp ~/vla-recon/droid/karlp --object o1 --container o0 --scale <none|grasp> --grip <position|binary> --out runs/d1-PennPAL-<scale>-<grip>
```

**Figures:** `figures/t5_droid_calibration_overlay.png`, `figures/t5_droid_replay_real_vs_sim.jpg`.

**Videos:** `videos/t5_rail_monodepth_onescale_replay.mp4`, `videos/t5_pennpal_monodepth_onescale_replay.mp4`.

### 5b. Stereo depth and per-object alignment (PennPAL)

**Stereo depth** (`probes/d2a_stereo_depth.py`):
- FoundationStereo, the same checkpoint and settings SimFoundry uses (scale 0.5, 32 iterations), on the side-by-side stereo MP4 of the calibrated camera.
- The plain MP4 that SimFoundry and KarlP use is the left lens (mean pixel difference 1.5 vs 38.9 for the right).
- Baseline 0.12 m (ZED 2 spec).
- **Check against the robot** (`probes/d2b_stereo_check.py`): on the robot's own pixels (16k px at steps 57 and 70), stereo depth / rendered robot depth = **1.044 and 1.046** (median), 1.6 cm at 0.36 m. The monocular estimate was off by 33–45%.
- Files: `runs/d2-stereo-PennPAL/stereo.json`, `stereo_check.json`.

**Per-object snap** (`probes/d2c_stereo_spec.py`):
- SAM 3 masks of tape, plate and table on the left frame.
- Each SimFoundry mesh keeps its shape but gets **its own scale and position** from ICP (scale + translation) against its stereo points: plate **0.86** (21 cm, residual 5.5 mm), tape **0.89** (11.7 × 5.1 cm, residual 2 mm).
- Table plane from stereo in the robot base frame: 4 cm below the base, 1.6° tilt, RMS 0.6 mm. SimFoundry's "up" was 11° off it, so objects were re-levelled.
- The plate started 8 mm into the table and was lifted onto it (recorded).
- The scene is built directly in the robot base frame.
- File: `runs/d2-PennPAL-stereo-spec/stereo_fit.json`.

| PennPAL tape → plate | Grip site → tape centre at grasp | Tape lifted | Release point → plate centre (xy) | Success |
|---|---|---|---|---|
| SimFoundry depth, unscaled (5a) | 20.0 cm | 0 | 13.6 cm | no |
| one global scale from the grasp (5a) | 12.9 cm | 0.1 cm | 5.2–17.1 cm | no |
| **stereo + per-object snap, binary grip** | **6.6 cm** (tape radius 5.8 cm: the fingers are on the wall of the roll) | 2.9 cm, then dropped | **6.8 cm** (plate radius 10.6 cm) | no |
| stereo + per-object snap, position grip | 6.6 cm | 12.6 cm, then ejected (contact blow-up) | 6.8 cm | no |

Files: `runs/d1-PennPAL-stereo-{binary,position}/replay.json`, `replay_real_vs_sim.mp4`.

![PennPAL, real (left of each pair) vs sim (right). Top: monocular SimFoundry depth with one global scale, steps 0, 57, 110. Bottom: stereo depth with per-object snap, same steps.](figures/t5_droid_pennpal_mono_vs_stereo.jpg)

**Reading:**
- With metric stereo depth and per-object alignment, **the reconstruction now lines up with the real robot**. The gripper closes on the tape roll's wall, and the recorded release point falls inside the plate.
- The remaining failure is **holding the object in simulation**, not reconstruction:
  - Neither the tape's collision hulls nor its parameters explain it. The 20 hulls leave the roll's hole open, the mass is 0.11 kg, and the pads have friction 1.0.
  - The cause is robosuite's Robotiq 2F-85 model (position actuators, kp 20) closing on a thin wall while the arm is driven kinematically.
- **Next:** a force-limited gripper drive and/or a weld-on-contact grasp check. Report success both with and without it, so grasp physics and reconstruction stay separate.
- **RAIL was not re-run:** its stereo exists only as ZED `.svo` files, which need the ZED SDK (a system install with sudo). Another stereo-MP4 episode (e.g. GuptaLab 2023-05-19) could replace it.

**Command and git SHA** (FoundationStereo checkpoint `23-51-11` from SimFoundry `deps/`): `data-engine-SOL` @ `af6e507 (d2a, d2b, d2c), 49c2fda (30 cm table)`.
```bash
~/miniforge3/envs/simfoundry/bin/python probes/d2a_stereo_depth.py --episode-dir ~/vla-recon/droid/PennPAL --karlp ~/vla-recon/droid/karlp --frames 0,57,70 --out runs/d2-stereo-PennPAL
```
```bash
~/miniconda3/envs/ie/bin/python probes/d2b_stereo_check.py --episode-dir ~/vla-recon/droid/PennPAL --karlp ~/vla-recon/droid/karlp --stereo runs/d2-stereo-PennPAL --frames 57,70
```
```bash
# SAM 3 masks (tape: "roll of tape", plate: "plate", table: "table") on runs/d2-stereo-PennPAL/left_000.png -> runs/d2-stereo-PennPAL/masks.npz (inline script, prompts recorded in masks.json)
```
```bash
~/miniconda3/envs/ie/bin/python probes/d2c_stereo_spec.py --spec runs/d-PennPAL-mjcf/scene_spec.json --stereo runs/d2-stereo-PennPAL --episode-dir ~/vla-recon/droid/PennPAL --karlp ~/vla-recon/droid/karlp --objects '{"o0":"plate","o1":"tape"}' --thick 0.3 --out runs/d2-PennPAL-stereo-spec
```
```bash
~/miniconda3/envs/ie/bin/python probes/d1_droid_replay.py --spec runs/d2-PennPAL-stereo-spec/scene_spec.json --episode-dir ~/vla-recon/droid/PennPAL --karlp ~/vla-recon/droid/karlp --object o1 --container o0 --scale none --grip <binary|position> --out runs/d1-PennPAL-stereo-<grip>
```

**Figures:** `figures/t5_pennpal_stereo_depth.jpg`, `figures/t5_pennpal_sam3_masks.png`, `figures/t5_droid_pennpal_mono_vs_stereo.jpg`.

**Videos:** `videos/t5_pennpal_stereo_replay.mp4`.

### 5c. Grasp assist: separating reconstruction from gripper physics

**Why:** robosuite's simulated Robotiq can't hold the tape even when the reconstruction is right, so plain replay success mixes two things. The assist takes the gripper physics out:
- **Engage:** when DROID commands the gripper closed (> 0.5) and fingers on **both** sides touch the object, the object is attached to the hand. Its pose is set from the hand every physics step, and its contacts are off while held.
- **Release:** it is released when the command opens.
- **Why not a MuJoCo weld:** tried first, it fought the finger contacts and blew up (the object shot 51 cm up).
- **Thicker table:** the stereo table box is now 30 cm thick below its measured top. A 4 cm slab let the squeezed tape tunnel through it.

The assist only helps if both fingers actually close on the object, so a misplaced object still fails. The two numbers should always be reported side by side.

| Episode, scene | Grip | No assist | With assist (engaged / released at step) |
|---|---|---|---|
| PennPAL, **stereo + per-object snap** | binary | fail (lifted 5.1 cm, slips out) | **success** (57 / 105; tape centre inside the plate) |
| PennPAL, stereo + per-object snap | position | fail (fingers never close on both sides) | fail (never engaged) |
| PennPAL, SimFoundry depth, one scale from the grasp | binary | fail | fail (never engaged: gripper 12.9 cm from the tape) |
| PennPAL, SimFoundry depth, unscaled | binary | fail | fail (never engaged: 20 cm away) |
| RAIL, SimFoundry depth, one scale from the grasp | binary | fail (dropped) | fail (carried, released 9.5 cm from the pot) |
| RAIL, SimFoundry depth, unscaled | binary | fail | fail (never engaged: 23.6 cm away) |

Files: `runs/d1w-*/replay.json` (assisted), `runs/d1-PennPAL-stereo-*` (unassisted, re-run on the 30 cm table), `probes/d1_droid_replay.py --assist weld` (the flag kept its first name; it is a kinematic attach).

![PennPAL, stereo + per-object snap + grasp assist: real (left) vs sim (right) at steps 0, 57 (grasp), 80 (carry), 105 (place), 122 (end).](figures/t5_droid_pennpal_assist_success.jpg)

**Reading:**
- **Assisted, 1/2 succeeds:** PennPAL, and only on the stereo-aligned scene. The same episode on SimFoundry's own depth fails with or without the assist, so the assist does not hand out free successes. It turns "is the reconstruction right?" into the score.
- **Unassisted, still 0/2:** that is the gripper-physics gap.
- RAIL needs stereo (the ZED SDK) before this test means anything for it.

**Command and git SHA**: `data-engine-SOL` @ `49c2fda`.
```bash
~/miniconda3/envs/ie/bin/python probes/d1_droid_replay.py <same arguments as in 5a / 5b> --assist weld --out runs/d1w-<episode>-<scene>-<grip>
```

**Figures:** `figures/t5_droid_pennpal_assist_success.jpg`.

**Videos:** `videos/t5_pennpal_stereo_assist_replay_SUCCESS.mp4`, `videos/t5_rail_monodepth_onescale_assist_replay.mp4`.

### 5d. Open-weights substitute for SimFoundry's Gemini text calls (used in 5a)

**What costs money in SimFoundry** (Gemini ledgers): stand-in run $1.79 image editing + $0.34 text; SAM 3 run $1.24 image + $0.36 text (`runs/a-recon-sam2gdino/gemini_ledger.jsonl`, `runs/a-recon-sam3/gemini_ledger.jsonl`). Image editing is object removal in stage 5 and object completion in stage 6.

**Text calls → Qwen3-VL-8B (done, tested).** It is an opt-in switch in SimFoundry's Gemini wrapper (`SIMFOUNDRY_VLM_BACKEND=qwen3vl`; local commit `414f7bb` in the SimFoundry checkout). Callers are unchanged, and image-output calls still go to Gemini. Test (`probes/q1_qwen_vs_gemini.py`): the SAM 3 run's 8 cached Gemini text calls, same prompts and the same image files (found by sha256), replayed through the patched code path:

| Call | Gemini 3.1 Pro | Qwen3-VL-8B |
|---|---|---|
| mass, friction: colander | 0.40 kg, 0.5 | 0.45 kg, 0.3 |
| mass, friction: cutting board | 0.44 kg, 0.5 | 0.63 kg, 0.5 |
| mass, friction: rice cooker | 2.0 kg, 0.5 | 1.5 kg, 0.6 |
| mass, friction: dish rack | 0.8 kg, 0.5 | 0.25 kg, 0.4 |
| front view: colander | NONE | C |
| front view: cutting board | NONE | E |
| front view: dish rack | G | C |
| front view: rice cooker | C | C |

8/8 calls answered in a parseable format, 1/8 identical, 0.3–3.4 s per call, 17.2 GB peak GPU. Masses are the right order of magnitude, except the rack (3× lighter). Front picks look like guesses: Qwen answers with 2 tokens and no reasoning, never says NONE, and says "C" 3/4 times. File: `runs/q1-qwen-vs-gemini/qwen_vs_gemini.json`.

**Image editing → no open option without a license decision.** SimFoundry's only non-Gemini, non-OpenAI option is FLUX.1-Kontext-dev (`flux`, CPU offload supported), which is gated under a non-commercial license. With Qwen for text and Gemini for images, a scene still costs ≈ $1.24–1.79.

**Command and git SHA** (SimFoundry checkout @ `414f7bb`; `Qwen/Qwen3-VL-8B-Instruct` @ `0c351dd`): `data-engine-SOL` @ `63e4801`.
```bash
cd ~/vla-recon/repos/SimFoundry && ~/miniforge3/envs/simfoundry/bin/python ~/Desktop/data-engine-SOL/probes/q1_qwen_vs_gemini.py --gemini-cache ~/Desktop/data-engine-SOL/runs/a-recon-sam3/gemini_cache/gemini --scene-dir Data/clip_A_task_sam3 --out ~/Desktop/data-engine-SOL/runs/q1-qwen-vs-gemini
```

### 5e. DROID groundwork (Saturday, web research; kept for reference)

What was established before the run. This is subagent web research; the file facts below were since confirmed by the download, except where noted.
- **"DROID-D" was not found.** A web search for it returned only the DROID paper, the KarlP/droid annotations and third-party calibration papers. Maybe Mellon means something else by the name (open question).
- **Calibration to use instead:** `huggingface.co/KarlP/droid`, `cam2base_extrinsics.json` (16.2 MB, 36,084 episodes).
  - Each entry is keyed by episode ID and holds one camera serial with `[x, y, z, rx, ry, rz]`, **camera → robot base**, Euler `xyz`.
  - `source: GT` entries carry a mask-IoU quality score (median 0.83).
  - The pose pairs with the left lens per the authors' notebook. That's an inference, not documented.
  - Stock DROID extrinsics give a robot-mask IoU of 0.0186 per arXiv 2409.10441, so they shouldn't be used.
- **Per-episode download** works anonymously over HTTPS from `gs://gresearch/robotics/droid_raw/1.0.1/<lab>/success/<date>/<time>/`, at about 30–40 MB per episode without `trajectory_im128.h5`.
  - `trajectory.h5` has `action/joint_position` (T × 7) and `action/gripper_position`, at about 14.3 Hz measured.
  - Side-by-side stereo MP4s exist for some labs only.
  - Intrinsics for the left lens are in KarlP `intrinsics.json` (126 MB).
- **Candidate episodes** (success folder, GT calibration with IoU ≥ 0.85, single rigid object, "put X on Y"; clutter not checked by eye):
  - GuptaLab 2023-05-19 10:59:41 ("orange block on green block"; stereo)
  - PennPAL 2023-04-29 18:21:36 ("tape on the plate"; stereo)
  - RAIL 2023-06-29 13:57:05 ("carrot on the silver pot")
  - WEIRD 2023-12-06 18:41:15 ("blue cup on the napkin")
  - TRI 2024-01-10 16:03:57 ("bottle on the rack")
- **Robot:** DROID uses a Panda with a Robotiq 2F-85. robosuite (already installed) ships both a Panda and a `Robotiq85Gripper`, which would avoid a download.
- **SceneRig's criterion** (App. C.4–C.5) is a centroid-in-container predicate, so "put X on plate/pot" episodes fit it directly.
- **Important for the comparison:** SceneRig's 20/25 vs 9/25 was **not on DROID**. It was on the authors' own bimanual robot in Isaac Sim, so any DROID numbers we produce are our adaptation and not directly comparable with theirs.

## 6. Cost and compute

| Method | Scene | Stage | Wall time | GPU min | Peak VRAM | API calls | Tokens | USD | Failures | Source |
|---|---|---|---|---|---|---|---|---|---|---|
| SimFoundry (GDINO + SAM 2.1 stand-in) | EPIC 1096 | stages 3–14, Nov 6 run (not re-run) | see `runs/a-recon-sam2gdino/stages.tsv` | — | whole-card peak 24,053 MiB incl. other users | 25 Gemini | 71,300 in / 16,750 out / 18,176 thinking | ≈2.13 (estimate from logged tokens at published prices) | 2 OOM (stage 5, 7) | `runs/a-recon-sam2gdino/gemini_ledger.jsonl`, Nov 6 report |
| SimFoundry → MuJoCo (this work) | EPIC 1096 | conversion + 3 settles + renders | not timed | 0 (CPU; EGL render only) | not measured | 0 | 0 | 0 | 2 crashes, fixed (no mp4 writer; GL backend picked by robosuite import) | `runs/r1-simfoundry-mjcf/` |
| SimFoundry, real SAM 3 | EPIC 1096 | stages 3–8, 10–12 | 3: 12 s, 4: 3 s, 5: 79 s, 6: 85 s, 7: 275 s, 8: 176 s, 10: 4 s, 11: 176 s, 12: 5 s (≈14 min total, excluding the failed attempt) | ≈9 (stages 3, 5, 7, 8) | 18,807 MiB whole-card (stage 7; card otherwise empty) | 17 Gemini (9 image, 8 text), incl. 1 in the failed attempt | 47,606 in / 11,624 out / 23,321 thinking / 10,080 image out | **1.60** (image 1.24, text 0.36; estimate from logged tokens) | first attempt: stage 5 OOM (another user's 10.8 GB job); resumed, then 0 | `runs/a-recon-sam3/stages.tsv`, `gemini_ledger.jsonl` |
| SimFoundry SAM 3 → MuJoCo | EPIC 1096 | conversion + raw settle + IoU | not timed | 0 (CPU; EGL render only) | not measured | 0 | 0 | 0 | 0 | `runs/r1-simfoundry-sam3-mjcf/` |
| SimFoundry for DROID (Qwen3-VL text + Gemini images, real SAM 3) | DROID RAIL, PennPAL frame 0 | 4 runs, stages 1b–12 (2 redos from stage 5) | 270 / 665 / 599 / 358 s | ≤ 32 (total stage time, 1,892 s; not split by GPU use) | 18,245 MiB whole-card (card otherwise empty) | 18 Gemini image + 14 Qwen3-VL text (local) | not summed | **2.49** (Gemini images; Qwen $0) | 2 wrong-object segmentations, redone | `runs/droid-recon-*/stages.tsv`, `gemini_ledger.jsonl` |
| DROID replay (this work) | RAIL, PennPAL | calibration overlay + 6 replays | not timed | 0 (CPU physics; EGL render) | not measured | 0 | 0 | 0 | 0 | `runs/d0-droid-calib/`, `runs/d1-*` |
| SceneRig | — | not installed | — | — | — | — | — | — | blocked (§3) | — |
| Real2Gym | — | not installed | — | — | — | — | — | — | blocked (§7) | — |

**Paper says** (not our measurements):

| Method | Figure | Source |
|---|---|---|
| SceneRig | $4.22 per scene with Claude Opus 5, $6.24 with GPT-6 Astra | SceneRig paper, App. D |
| SceneRig | ~150 GB disk to install | SceneRig `README.md:32` |
| Real2Gym | no cost, GPU or runtime figure for scene construction | paper; repo `getting-started.md` ("No fixed hardware/runtime claim") |
| SimFoundry | not looked up this weekend | — |

## 7. Real2Gym (bonus): feasibility check only

Paper: "Real2Gym: Building Gyms from Videos, Bringing Skills to Robots", arXiv 2609.37089 v1 (2026-09-29). Project page real2gym.github.io links two repos in the `real2gym` GitHub org, both last pushed 2026-09-30, neither a fork.

| Question | Answer | Source |
|---|---|---|
| Code public and runnable? | **Partly.** `real2gym/Real2Gym` is an agent *skill* (a prompt, `skills/real2sim-prompt/SKILL.md`, with reference docs and evidence validators), not a pipeline. `real2gym/R2G_Agent` is Python, but its README says it is "not a turnkey reproduction": no scenes, weights or perception servers ship. | repo READMEs, `getting-started.md` |
| License | **None.** The GitHub API returns `license: null` for both repos (checked 2026-11-21); `docs/guides/licensing.md` says there is no LICENSE granting reuse rights. | api.github.com |
| Simulator / format | **MuJoCo** (MJCF + initial keyframe + NPZ state trajectory), with Blender for appearance. Scenes would come into our MuJoCo setup with no conversion, but none are released: an LLM agent builds each one from a video. | `references/output-contract.md`, `references/mujoco.md` |
| Paid APIs | **An OpenAI model is required.** Scene building is orchestrated by "GPT6 Astra" (`agents/openai.yaml`). The agent side runs the `codex exec` CLI (verified: `R2G_Agent/roboagent/command.py:7`). Gemini would mean rewriting the launcher, which the paper didn't test. | repos |
| Models | MoGe-3 (ViT-L or ViT-g), Pi3X (multi-view), SAM / SAM 3 and Contact-GraspNet as HTTP services; Blender, FFmpeg. SAM 3 is gated, and we have no HF token. No GPU/VRAM/disk figures stated ("No fixed hardware/runtime claim"). | `geometry-initialization.md`, `docs/perception.md` |
| Input | Single- or multi-view video. Intrinsics and poses are optional (estimated if missing). DROID: uses the recorded joint states. EgoDex: retargets hands to dual FR3 arms. | `input-and-retargeting.md` |
| Its physics check | Actions run through MuJoCo actuators (teleporting and grasp welds are forbidden), staged model_import → kinematic_replay → contact_tests → native_task. The reported "simulation success" is **scored by an LLM judge** (action fidelity × task completion / 100), not by a fixed physics criterion. DROID, 12 scenes: sim success 80.88. | paper App. E, Table 1 |

**Decision: not run.** Blockers on this box: no OpenAI key or Codex CLI (a new paid key needs your OK), no license (reuse rights are a question for Mellon). (Gated SAM 3 and disk were also blockers on Saturday; as of Sunday night SAM 3 access is granted and 378 GB is free.) Because its success number is LLM-judged, it is **not comparable** to SceneRig's physics replay criterion even if it ran. What we could use without running it: the no-teleport, staged-contact physics gate, as a design reference.
Subagent research, with the two decisive claims (no license; `codex exec`) re-checked by me. Paper text copy: scratchpad `r2g.txt` (not kept in the report folder).

**Command and git SHA:** nothing was installed or run. Repos read at HEAD on 2026-11-21 (SceneRig: github.com/Red-Fairy/SceneRig; Real2Gym: `real2gym/Real2Gym` @ `512548cd`, `real2gym/R2G_Agent` @ `c4c904b6`).

### 7b. Real2Gym as a SceneRig fallback

Checked on 2026-11-21 with no installs and no model downloads. The project page real2gym.github.io links the official repos `real2gym/Real2Gym` (HEAD `512548cd`, 39 MB shallow clone: an agent skill, prompt and docs, partly in Chinese) and `real2gym/R2G_Agent` (HEAD `c4c904b6`, 3.8 MB: the agent runtime). Both were shallow-cloned to a scratch folder and read, not run. Paper: arXiv 2609.37089 v1.

**Your five paper claims, checked against the repo:**

| Claim | Paper | Repo |
|---|---|---|
| Blender 4.5.3, MuJoCo 3.3.7 | yes (§4.1 implementation details) | **not pinned**: no Blender version anywhere; `R2G_Agent/setup.cfg:24` says `mujoco>=3.2,<4` |
| Support surfaces and background are meshes with collision | supports yes: instances, "supporting surfaces" included, are complete meshes; the MuJoCo model has "collision geometries, container cavities"; edits propagate to "collision meshes, supporting surfaces" | supports yes: display assets and collision proxies are separate, containers keep cavities, and a collision audit covers table legs and bases (`Real2Sim Prompt.md:92,95`). **Background is "core background display"** (step 5 table, `Real2Sim Prompt.md:29`), so it may be visual only. |
| Input: human or robot demo video (single/multi-view) + robot URDF; depth optional (MoGe-3 / π³) | yes | yes: robot via URDF/MJCF (`README.md:84`); MoGe-3 single-view, Pi3X multi-view (`getting-started.md:28-29`) |
| SAM 2 for scene parsing, SAM 3 only in agent perception | yes | consistent: the geometry docs cite SAM 2 (`geometry-initialization.md:79`); SAM 3 only in agent adapters (`R2G_Agent/roboagent/backends/droid.py:160`) |
| GPT-6 Astra builds the scene | yes | yes (`README.md:17`); the agent side runs `codex exec` (`R2G_Agent/roboagent/command.py:7`) |

**Comparison.** Each cell says where it came from.

| | Real2Gym | SceneRig |
|---|---|---|
| Input | demo video, single- or multi-view, plus a robot URDF/MJCF; intrinsics/poses optional; RGB-only allowed with uncertainty marked *(paper; repo `input-and-retargeting.md:11`)* | one RGB image, plus optional metric depth (`.npy`) and intrinsics *(repo `static_scene.py:117-147`)* |
| Simulator | MuJoCo, with Blender for appearance *(paper, repo)* | Isaac Sim 5.1.0, required even for preprocessing *(repo)* |
| Output format | `.blend` + MJCF + initial keyframe + NPZ state trajectory *(repo `output-contract.md`)* | USD, `.blend`, a GLB per object; no MJCF/URDF *(repo)* |
| Loads in our RoboCasa env (mujoco 3.3.1)? | **unknown, not tested.** Built with MuJoCo 3.3.7 *(paper)*; the repo allows ≥3.2. MJCF from a newer 3.3.x may use attributes 3.3.1 rejects. No scenes are released to test with. | no: needs a USD→MJCF converter we would write *(repo)* |
| Support surfaces as colliders | yes for supports; background probably visual only *(paper; repo, see above)* | yes, static triangle-mesh colliders, friction 0.8, in USD *(repo `isaac_add_physics.py:14`)* |
| Gated models | SAM 3 for the agent only; SAM 2, MoGe-3, Pi3X not gated as far as stated *(paper; repo)*. Gating of MoGe-3: **unknown** | SAM 3 and SAM 3D Objects, both manually gated *(repo)* |
| Scene construction without the agent needs SAM 3? | no: construction uses SAM 2 *(paper)*. But **construction is itself done by GPT-6 Astra** following the skill; there is no non-LLM path *(repo)* | yes: SAM 3 is the core segmenter, with no SAM 2 switch *(repo)* |
| Paid APIs, cost per scene | OpenAI GPT-6 Astra (Codex CLI) required *(repo)*; scene-construction cost **unknown** (the paper costs only policy execution, "excluding scene construction") *(paper)* | Claude Opus 5 by default; $4.22/scene with Opus 5, $6.24 with GPT-6 Astra *(paper App. D)*; GPT-Image-2 optional *(repo)* |
| Disk to install, incl. weights | **unknown**: the repo states no figure. Needs MoGe-3, Pi3X, SAM 2, SAM 3 + Contact-GraspNet services, Blender, FFmpeg *(repo)* | ~150 GB *(repo `README.md:32`)* |
| GPU memory, runtime per scene | **unknown**: "No fixed hardware/runtime claim" *(repo `getting-started.md`)* | SAM 3D ~13 GB on GPU *(repo `sam3d_server.py:5`)*; rest unknown |
| Can take an EPIC clip (single-view egocentric) | **probably**: evaluated on EgoDex egocentric human video *(paper)*; single-view via MoGe-3 and RGB-only allowed *(repo)*. EgoDex has 3D hand tracking and EPIC doesn't, so hands would have to be estimated *(repo `input-and-retargeting.md:11`)*. Untested on EPIC. | one frame of it *(repo)* |
| Can replay recorded DROID joint and gripper states | yes: same hardware with measured joints reuses the joint sequence, timestamps and gripper state *(repo `input-and-retargeting.md:33`)*; evaluated on 12 DROID scenes *(paper)* | no replay code released *(repo)*; the paper's replay is on their own robot, not DROID *(paper)* |
| License | **none** (`license: null` on both repos; `docs/guides/licensing.md`) *(repo)* | not checked |
| Own success measure | LLM-judged "simulation success" (action fidelity × task completion), not a physics predicate *(paper App. E)* | geometric centroid predicate *(paper App. C.4)* |

**Bottom line:** Real2Gym is closer to what we need: MuJoCo-native, video in, support surfaces as colliders, recorded DROID joints replayed, and no Isaac Sim or SAM 3D. Its costs:
- **An OpenAI/Codex account is required**, because scene construction *is* the GPT-6 Astra agent.
- **Disk:** an unknown but certainly several-GB set of models.
- **No license.**
- **No version-matched MJCF** to confirm it loads in mujoco 3.3.1.

## Not run
- **Task 3 SceneRig** and therefore its columns in Task 4: install blocked (~150 GB disk on Saturday, gated SAM 3D, Isaac Sim needed even for preprocessing, Claude key by default; §3). Disk is no longer the blocker as of Sunday evening.
- **Task 5 DROID, what was not done:** only 2 episodes (WEIRD and TRI dropped); no metric depth from the DROID stereo; no per-object alignment; robosuite's Robotiq gripper not tuned. Image editing still runs on paid Gemini: SimFoundry's only open option is FLUX.1-Kontext-dev (gated, non-commercial license), deferred to next time.
- **Environment colliders:** only fitted for EPIC frame 1096 (§2b), not for the DROID scenes; the Task 2 board swap and grasp were not re-run on the scene with the environment (the board still starts inside the wall).
- **SimFoundry with real SAM 3: the fix / fix_plane settle variants and the RoboCasa swap** were run only on the stand-in scene. The SAM 3 scene got the raw settle and IoU. (The run itself completed: the first attempt OOM'd at stage 5 at 18:49 ET on Nov 22 when another user's job started on the card; it was resumed at stage 5 once the card was free. `facebook/sam3` @ `3c879f39`, `sam3.pt` only; output `Data/clip_A_task_sam3`.)
- **Protocol funnel counters (§9):** not computed for these runs.
- Task 7 Real2Gym: OpenAI/Codex account required, no license, no released scenes (§7).
- Task 2 grasp: the board did not stay put (19.8 cm after 2 s), per the brief's condition.

## Open questions for Mellon
- **What is the reconstruction metric for EPIC, given no 3D ground truth?** This weekend used per-object 2D mask IoU from the input camera (SimFoundry stand-in 0.59 at the reconstructed pose, 0.45 after settling; with real SAM 3, 0.50 and 0.22, because it misses the wok) plus settle displacement (5/6 and 4/4 objects move > 2 cm). Is that enough, or should a replay test on calibrated robot data (DROID) be the primary metric? SceneRig's own replay result was on their robot, not DROID.
- **Is the environment (counter extent, walls) required for the next milestone?** Yes, but it is not enough. With fitted counter, shelf, wall and floor colliders (§2b), the board moves 2.4–4.5× less, but 5/6 and 4/4 objects still move. Each one starts inside the wall, the counter or another object, so the next fix is depth/pose and collision shapes, not more environment.
- **Nested objects:** CoACD hulls fill containers (the dish rack), so nested pans overlap by up to 3 cm and get pushed out. Real2Gym's construction keeps container cavities. Is cavity-preserving collision worth prioritizing?
- **DROID replay: report it with and without a grasp assist?** Plain replay is 0/2 because robosuite's Robotiq drops the object even when the scene is right. With a kinematic grasp assist (attach while both fingers touch and the gripper is commanded closed), PennPAL succeeds, but only on the stereo-aligned scene, not on SimFoundry's own depth (§5b–5c). Is "assisted success" an acceptable reconstruction metric, provided the plain number is always shown next to it?
- **FLUX.1-Kontext-dev for SimFoundry's image editing** (object removal, completion: 78–84% of its Gemini cost, ≈ $0.7 per DROID scene with 2 objects). It is gated under a non-commercial license. Is that license acceptable for this project? If so, SimFoundry runs with no paid API (Qwen3-VL for text is already wired, §5d).
- **"DROID-D":** I couldn't find it. Did you mean the KarlP/droid re-calibrated extrinsics, or something else?
- If SceneRig stays blocked, should we switch to Real2Gym? It builds MuJoCo scenes directly with support surfaces as colliders, takes video, and doesn't need Isaac Sim or SAM 3D, but it needs disk and a paid OpenAI key. (Also: neither Real2Gym repo has a license, and its success score is LLM-judged; §7b.)
