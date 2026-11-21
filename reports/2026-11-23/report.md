# Reconstruction for the Nov 23 meeting: SimFoundry in MuJoCo, SceneRig, DROID replay

Status as of **2026-11-21 (Sat)**. Living document: the status table is kept current.
Repo: `data-engine-SOL`, branch `nov-recon-molmo-goalscript`. Every number below names the file it comes from.
Machine: RTX 4090 24 GB, driver 580.95.05, shared. Disk: **7.2 GB free at start, 5.5 GB now** (the disk is 100% full; see "Machine state").

## Status

| # | Task | Status | Evidence |
|---|---|---|---|
| 0 | Take stock | done | this table. No Nov 13 report exists anywhere (searched `~/vla-project`, `~/vla-recon`, this repo); no commits in any repo between Nov 6 and today. |
| 1 | SimFoundry objects → MuJoCo, settle | **done** | `runs/r1-simfoundry-mjcf/` |
| 2 | Swap handled object (board) for RoboCasa asset | **done; board does not stay put, so the grasp was not run** | `runs/r2-swap-board/` |
| 3 | SceneRig on frame 1096 | not started; feasibility check running | — |
| 4 | SceneRig vs SimFoundry | not started | — |
| 5 | DROID open-loop replay | not started; episode/calibration search running | — |
| 6 | Cost and compute | partial (SimFoundry from the Nov 6 run) | §6 |
| 7 | Real2Gym (bonus) | **feasibility checked; blocked** (needs an OpenAI/Codex account; no license). Not run. | §7 |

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

Commands (ie env, git `1bfca44`):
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
```bash
~/miniconda3/envs/ie/bin/python probes/r2_swap.py --run runs/r1-simfoundry-mjcf --iter iter_4 --category cutting_board --model cutting_board_12 --out runs/r2-swap-board
```

## 3. SceneRig on frame 1096
Not started yet: install and feasibility check in progress.

## 4. SceneRig vs SimFoundry on frame 1096
Not started.

## 5. DROID open-loop replay
Not started.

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

**Decision: not run.** Blockers on this box: no OpenAI key or Codex CLI (a new paid key needs your OK), no license (reuse rights are a question for Mellon), gated SAM 3, and ~5 GB of free disk for MoGe-3, Blender, SAM 3 and GraspNet together. Because its success number is LLM-judged, it is **not comparable** to SceneRig's physics replay criterion even if it ran. What we could use without running it: the no-teleport, staged-contact physics gate, as a design reference.
Subagent research, with the two decisive claims (no license; `codex exec`) re-checked by me. Paper text copy: scratchpad `r2g.txt` (not kept in the report folder).

## 6. Cost and compute

| Method | Scene | Stage | Wall time | GPU min | Peak VRAM | API calls | Tokens | USD | Failures | Source |
|---|---|---|---|---|---|---|---|---|---|---|
| SimFoundry (GDINO + SAM 2.1 stand-in) | EPIC 1096 | stages 3–14, Nov 6 run (not re-run) | see `runs/a-recon-sam2gdino/stages.tsv` | — | whole-card peak 24,053 MiB incl. other users | 25 Gemini | 71,300 in / 16,750 out / 18,176 thinking | ≈2.13 (estimate from logged tokens at published prices) | 2 OOM (stage 5, 7) | `runs/a-recon-sam2gdino/gemini_ledger.jsonl`, Nov 6 report |
| SimFoundry → MuJoCo (this work) | EPIC 1096 | conversion + 3 settles + renders | TBD | 0 (CPU; EGL render only) | — | 0 | 0 | 0 | 0 | `runs/r1-simfoundry-mjcf/` |

"Paper says" column: to be filled from each paper.

## Not run
- Task 7 Real2Gym: OpenAI/Codex account required, no license, no released scenes (§7).
- Task 2 grasp: the board did not stay put (19.8 cm after 2 s), per the brief's condition.

## Open questions for Mellon
- (to be filled)
