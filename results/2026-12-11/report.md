# Results since the Dec 4 meeting: DROID replay, Mellon's Dec 4 items, kitchen background (Dec 8–18)

**One combined result.** There was no meeting on Dec 11, so this file covers everything since Dec 4: the runs of Dec 8–11, and on Dec 18
the papers check, the answer-key shift search, the replay videos and RealVDeblur. Every number is from a run we did; anything not run is under
"Not run / Blocked". The detail sections further down keep their dated notes (what we believed when, and what was corrected).
- Repo: `data-engine-SOL`, branch `nov-recon-molmo-goalscript`. Previous meeting: `results/2026-12-04/report.md`.
- Machine: RTX 4090 24 GB, driver 580.95.05; shared with another user. Paid API $0.
- Why each fix was tried or dropped, with evidence and verified quotes: `decision-log.md`. Fix rules and results: `recon-fixes.md`.

## Summary

### 1. DROID replay from the video only: 0 of 8 → 1 of 8 plain, 2 of 8 with grip assist

![Replay successes by condition](figures/replay_progress.png)

8 episodes, fixed selection rule, all 8 in the denominator (CLVR and PennPAL have no usable scene and count as failures).
"Grip assist" attaches the object to the hand once the jaws close, so it tests placement and carrying, not the grip.

| condition | what it adds | plain | assist |
|---|---|---|---|
| A5 best (c3/c4 stereo) | baseline, Dec 8–9 | 0 | 0 |
| c11 | table = measured plane, objects rest upright, height from stereo (F1, F4–F8) | 0 | 1 |
| c13 | + MuJoCo multi-contact (F10) | 0 | 1 |
| c15 | + mesh width fitted to the frame-0 mask (F13) | 0 | 1 |
| c16 | + resting face and heading from the mask (F15) | 1 | 2 |
| **c17** | + thin-object colliders (F16) | **1** | **2** |

**What it looks like.** Real camera (left) and simulation (right) at the start, the grasp and the end, plain grip. Rows: AUTOLab 12:38
(success: the blue cup ends on the orange cup), IRIS (the jaws close beside the flat pen), GuptaLab 10:59 (the jaws reach the cube and rise
without it), ILIAD (no grip on the marker). **All 12 videos** (6 episodes × plain/assist): [videos/README.md](videos/README.md).

![c17 replays, real vs sim](figures/c17_replay_frames.jpg)

**What unlocked the first success: object shape.** Our meshes were 1.1–1.5× too narrow, and two cups were upside down. Red = our mesh
projected into the first frame, green = the object's mask. Before (c11, top) and after fitting width, resting face and heading to the mask (c16, bottom):

![Mesh outline vs mask, before](figures/mesh_fit_before.jpg)
![Mesh outline vs mask, after](figures/mesh_fit_after.jpg)

The plain success (AUTOLab 12:38) holds in 4 of 8 runs with the cup moved 0.5 cm, and the cup ends tipped on top of the other, not nested.

### 2. Why the rest fail: not mainly where the objects are (answer-key check, Dec 18)

A **diagnostic, not a result**: we moved the object on a ±4 cm grid and replayed at each point (567 replays, CPU). It uses the outcome to
place the object, which a robot in a new scene cannot do, so it never enters the success count above. It answers one question: would the
replay work if the object were in the right place? Rule fixed and committed before the run (`recon-fixes.md`).

![Shift-search grids](figures/shift_search_grid.png)

- **AUTOLab 12:46: placement.** It succeeds 1 cm from where we put the cup.
- **AUTOLab 12:38** succeeds at 32 of 81 points, so the success is not a knife-edge.
- **GuptaLab 10:59, ILIAD and IRIS are never lifted anywhere on the grid.** Their 2–4.5 cm offset is not what stops them. GuptaLab 11:02 lifts at one point only.
- **What that points at (observations, not tested):** IRIS's fingers touch the pen in 0 of 81 replays, and ILIAD's never both at once:
  the jaws close above or beside short, thin objects. GuptaLab 10:59's cube is gripped by both fingers in 28 replays but never lifted above
  0.9 cm: the grip itself fails. These are the next things to look at, from these replays, before any fix.
- With the answer key, 2 of 8 replay plain. That is the ceiling for placement fixes alone within ±4 cm on these scenes.

### 3. How other papers get replay to work

See the section **"How others get replay to work"** below: what 5 recent papers do, their numbers and how they compare with ours.
In one line: the high DROID replay rates come from placing objects with the replay outcome or the robot's trajectory (the answer key we
exclude), or from few or unspecified episodes; the closest to our rules reports 5 of 5 scenes; nobody reports how many cm replay tolerates.

### 4. Kitchen clip rebuilt as a simulator scene (B4)

350 frames; the background and 5 objects open together in Isaac Sim and line up with the video by eye. Left: real clip; right: Isaac Sim from the same camera.

![Kitchen clip, real vs Isaac Sim](figures/b4_real_vs_isaac.jpg)

Faults: the sink area under the dish rack is invented and differs between frames; the moving cupboard door smears; the pan falls 18.7 cm
when physics starts; the background has no collision, so a robot cannot touch it yet. One clip, one run.

### 5. Motion blur (B5): RealVDeblur makes the frame 3.1× sharper

Clip B's chosen frame before (left) and after RealVDeblur (right); bottom row is a crop. Sharpness 37.6 → 116.5 (Restormer: +6 %). It is a
generative model, so fine detail may be invented. Whether the sharper frame builds a better scene is running (one run).

![RealVDeblur before and after](figures/b5_realvdeblur_crops.jpg)

**Scene built from the sharper frame (one run):** the object list grows from 7 to 8 names, and 12 objects reach the settled scene against 3 from the
original frame. By eye (below: detected objects left, settled scene right; top original, bottom deblurred), the real gains are the second plate with
its spoon and knife, and part of the oil bottle. But 4 of the 5 "lids" are the hob's burner caps counted as separate objects, the hob sits tilted
off the counter, and 4 of 12 objects move more than 2 cm in the settle (original: 0 of 3). One run, and B1 shows identical inputs vary run to run.

![Scene from the original vs the deblurred frame](figures/b5_realvdeblur_scene.jpg)

### 6. Mellon's other Dec 4 items, one line each
- **A1 robot vs video:** the real 2F-85 gripper sits +45° from robosuite's mount (fixed; demo-calibrated PennPAL 7 of 7 forces, was 3 of 7). RAIL's arm is 5.5 cm off.
- **A2 depth vs robot (7 episodes):** stereo 0.6–15.5 % too far (median 4.6 %); monocular 1.11–2.05× too far (median 1.61×), a different factor each episode.
- **A3/A4 friction:** not the limit (μ 0.5–1.5 all work); VLM friction and mass change no outcome.
- **B1 seeds:** stages 6 and 7 change object shapes run to run; stage 8 is not repeatable at a fixed seed.
- **B2/B3 colliders:** VLM-chosen colliders give no consistent gain; collider-based overlap cut the deepest start overlap from 53 to 1.8 mm.
- **C hand pose:** blocked (MANO license for HaMeR / WiLoR).

## How others get replay to work (papers read Dec 18)

**Question:** our replay is 1 of 8. How do other groups get recorded robot trajectories to replay in reconstructed scenes, and are their
numbers comparable? Five recent papers, read on arXiv (HTML versions). Quotes are verbatim; numbers are as the papers state them.
Full notes: `decision-log.md` §5.

| paper | data | replay result | how objects end up in the right place | uses the answer key? |
|---|---|---|---|---|
| **Agentic Real2Sim** ([arXiv 2607.19190](https://arxiv.org/abs/2607.19190)) | DROID, 500 random episodes, all counted | 48.4 % succeed, 5.6 % partial, 46.0 % fail; success = AI judges score ≥ 8/10 against real keyframes | "tests small shifts of the manipulated object and retains the placement that produces a successful grasp"; robot base fitted "against the robot mask" | **yes**: object position searched with the replay outcome |
| **RoboSnap** ([arXiv 2607.06699](https://arxiv.org/abs/2607.06699)) | DROID, 5 scenes (30 cases in an appendix) | 5 of 5 scenes; 73–83 % of the 30 cases (appendix, not read verbatim) | "object placement is determined by the recovered layout"; DROID calibration used as-is | **no**: closest to our rules |
| **WorldMirror** ([arXiv 2610.31834](https://arxiv.org/abs/2610.31834)) | DROID, replay "without any trajectory modification" | "100% on the evaluated demonstrations" vs 40 % for a baseline; number of episodes and success rule not found | camera pose and objects fitted to the image; after a failed replay the scene is rebuilt ("identifies the replay failure") | **partly**: a failed replay triggers a rebuild |
| **R2S-Eval** ([arXiv 2609.03276](https://arxiv.org/abs/2609.03276)) | own humanoid, 3,445 replays | 97.8 % | first frame plus per-task offsets tuned by replaying; on failure, move the object up to ±1 cm (any rotation) and retry, up to 8 times | **yes**: retries and tuned offsets |
| **SceneRig** ([arXiv 2610.28585](https://arxiv.org/abs/2610.28585)) | own bimanual rig, 25 demos, calibrated with a checkerboard | 20 of 25; **SimFoundry (our pipeline) 9 of 25**; 11 of 25 without its pose-adjustment step | objects nudged until they match the image and sit stably | **no** |

**What this means for us**
- **Our 1 of 8 uses no answer key, and that is the strict end of the field.** Those with high DROID rates either search placement
  with the replay outcome (Agentic Real2Sim: 48 % on 500 episodes) or report few or unspecified episodes (RoboSnap 5 scenes, WorldMirror count not found).
- **The method closest to our rules (RoboSnap) is the one to compare against.** It uses DROID's calibration unchanged and does not repair
  failures. We have not run it, so we cannot say how it would do on our 8 episodes.
- **Our answer-key check is the same move Agentic Real2Sim makes**, and on our scenes it gives 2 of 8: placement fixes alone would not reach their rates.
- **Replay is very sensitive to small errors**, but nobody measures how much. R2S-Eval: "Replay outcomes are sensitive to small initialization
  errors because slight pose deviations may alter contact timing." Our A3 sweep found about 0.5 cm along the closing axis.
- **SimFoundry is a known weak point:** an independent paper puts it at 9 of 25 replays where SceneRig's image-matching pose step gets 20 of 25.
  That step (nudging objects to match the image and rest stably, no answer key) is allowed under our rules and is a candidate fix.
- **Calibration:** the two DROID papers that refine it (Agentic Real2Sim, WorldMirror) fit the robot or scene to the image. Our version of that
  (F9) made placement worse; neither paper says which frames it uses.
- **Not read verbatim:** the ends of WorldMirror and Agentic Real2Sim, and the middle of SceneRig.

### Starting point: the A5 baseline (Dec 8–9), before the fixes

**What broke the A5 replays first: depth.** Not calibration (at PennPAL), and not friction.

**A5, 8 DROID episodes, 6 conditions, §4b gripper, plain / with assist:**

| | c1 mono | c6 mono, known focal | c2 mono, robot-ref | c3 stereo + snap | c4 stereo + snap, robot-ref | c5 demo-calibrated¹ |
|---|---|---|---|---|---|---|
| success (fixed rule) | 0 / 0 of 8 | – (added later) | 0 / 0 of 8 | 0 / 0 of 8 | 0 / 0 of 8 | 0 / 0 of 8 |
| success (bodies by eye) | 0 / 0 of 8 | 0 / 0 of 8 | 0 / 0 of 8 | 0 / 0 of 8 | 0 / 0 of 8 | 0 / 0 of 8 |
| median grip-site-to-object distance at the grasp (by eye)² | 18.6 cm (n = 6) | 15.6 cm (6) | 10.5 cm (5) | 6.8 cm (4) | 6.7 cm (4) | 3.9 cm (4) |

¹ Uses the demo, so it is an upper bound on the reconstruction, not a reconstruction result. Tolerance along the
closing axis (A3): about **+0.5 cm**. Not run counts as failure: 1 of 8 had no scene (CLVR, stage 3), and under the
fixed rule 4 of 7 had no body (scene labels ≠ instruction nouns).

² **Corrected Dec 9, 15:35.** The first version of this report gave 21.8 / 20.1 / 10.5 / 6.9 / 7.0 / 4.7 cm: for an even
count it took the upper middle value instead of the mean of the two middle values. Recomputed from `runs/a5-eye/table.json`
with `statistics.median`; no per-episode value or success count changes.

- **Depth (A2, 7 episodes, against the rendered robot):** stereo is 0.6–15.5 % too far (median 4.6 %); the monocular
  scene is **1.11–2.05× too far** (median 1.61×), a different factor each episode. The monocular error lies along the
  camera ray (PennPAL: sideways and vertical ≤ 1.7 cm). Fixing DA3's focal length to the known one barely changes it
  (c6 s_K 0.88–1.09; median 18.6 → 15.6 cm, 0 successes either way). Scaling by the robot halves it (10.5 cm) but leaves it 20× the tolerance.
  Stereo is closer, but the per-object snap's free scale mis-sized objects in 5 of 6 stereo episodes (×0.67 to ×2.6,
  worst on thin objects with < 300 points), and 2 of those scenes broke in the settle.
- **Calibration (A1, PennPAL and RAIL only):** at PennPAL the arm lines up with the video within 1.0 cm. The real
  2F-85 sits +45° from robosuite's mount, a convention error, now fixed (`--mount-roll 45`, used in every A5
  replay); with it the demo-calibrated PennPAL scene holds the tape at every force from 20 to 100 N (7 of 7; last
  week 3 of 7). **RAIL's whole arm is 5.5 cm off in the image** (FR3 vs Panda, or calibration; not separated). Arm
  alignment was not measured on the other 7 A5 episodes.
- **Friction (A3, A4):** not the limit. Every μ from 0.5 to 1.5 works in the demo-calibrated PennPAL scene. Qwen's
  friction and mass change no A5 outcome (0 of 24 → 0 of 24; PennPAL demo-calibrated went 3 of 3 → 2 of 3), and its answer for the same tape depends on the crop
  (rubber μ 1.2 vs plastic μ 0.5).

**Closest to showable (all need the assist or the demo):** PennPAL demo-calibrated (Dec 4 scene, with the A1 fix):
7 of 7 plain. A5 AUTOLab 12:46:55 demo-calibrated: 1.1 cm at the grasp, carried with assist, released 4–10 cm
outside the container (the snap shrank it ×0.67). A5 GuptaLab 10:59:41 stereo + robot-ref (no demo): 2.1 cm,
carried with assist, released beside the target cube.

**The other items in one line each:** B1: stages 6 (FLUX) and 7 (Hunyuan) change object shapes run to run, stage
8's seed does not, but stage 8 is not repeatable at a fixed seed. B2: VLM-chosen colliders: no consistent gain on
EPIC 1096 (IoU −0.04 / +0.09 / +0.05); on PennPAL it picked the ring correctly. B3: collider-based overlap took the
deepest start overlap from 53 to 1.8 mm. B4: ran on Dec 11; the kitchen loads in Isaac Sim with 5 objects, but the sink area is partly invented (see §B4). B5: Restormer barely sharpens this frame (+6 %); the sharpest nearby frame builds more objects (7 vs 3) but 4 of 7 move in the settle; one run each. C: no hand-pose
model installable this week (MANO license).

## Status

| # | Item | Status | Headline | Where |
|---|---|---|---|---|
| A1 | Gripper vs video, every step | **done** | Real 2F-85 sits +45° from robosuite's mount (convention); fixed, demo-calibrated PennPAL now 7 of 7 forces (was 3 of 7). RAIL's whole arm is 5.5 cm off in the image | §A1 |
| A2 | Depth error vs robot ground truth | **done** (PennPAL + 7 A5 episodes) | On the robot, 7 episodes: stereo 0.6–15.5 % too far (median 4.6 %); the monocular scene 1.11–2.05× too far (median 1.61×), a different factor each episode. PennPAL detail: mono 2.25–2.63× too far in a 3-frame call (not mainly the focal length: still 1.3–1.8× after correcting it; scale drifts between calls). Robot-referenced stereo: tape 3.6 cm off, 0 of 3 plain, 3 of 3 assist | §A2 |
| A3 | Placement tolerance, friction | **done** (both mounts) | Friction is not the limit (0.5–1.5 all work). Tolerance along the closing axis +0.5 cm; best no-demo scene is +3.1 cm off there | §A3 |
| A4 | Friction and mass from a VLM | **done** | PennPAL tape: rubber μ 1.2 or plastic μ 0.5 depending on the crop. VLM values change no outcome: PennPAL demo-calibrated 3 of 3 → 2 of 3; A5 0 of 24 → 0 of 24 | §A4 |
| A5 | DROID baseline (8 episodes) | **done** | **0 of 8 in every condition** (rule and by eye). Median distance at the grasp: mono 18.6 cm, robot-ref mono 10.5, stereo 6.8, demo-calibrated 3.9 (tolerance ~0.5). Body-mapping rule failed 4 of 7; stereo snap mis-scaled objects in 5 of 6 | §A5 |
| B1 | Seed spread by stage | **Done** (8 variants, 5 objects each) | Stages 6 and 7 change the shapes (box size changes 4–5 of 5 objects by 3–59 %); stage 8's seed does not (0 of 5), but stage 8 is not repeatable at the same seed (strainer 126° / 9 cm on the repeat). Also found: stage 7 was never seeded; stage 8's seed reached only the first object | §B1 |
| B2 | VLM-chosen colliders | **done** | EPIC 1096, IoU after settle VLM − rule: −0.04 / +0.09 / +0.05 over 3 seeds (not consistent; trays up to 8 cm outside the mesh). PennPAL: VLM ring = CoACD (3 of 3 demo-calibrated); single hull 0 of 12, even with assist | §B2 |
| B3 | Collider overlap in multi-view fit | **done** | Deepest overlap at start 53.3 → 1.8 mm (seed 0); 0 / 2 / 1 objects move (last week 3 / 3 / 2); reference IoU after settle 0.442 / 0.248 / 0.381 (last week 0.545 / 0.316 / 0.331) | §B3 |
| B4 | SimFoundry background stage | **done** (1 clip, 1 run) | 350-frame kitchen clip: background and 5 objects load together in Isaac Sim and line up with the video. Faults: inpainting invented surfaces at the sink, the moving cupboard door smears, the pan falls 18.7 cm off its stack in the settle. Background is visual only (no collision) | §B4 |
| B5 | Motion blur | **done** (4 variants, one run each) | RealVDeblur (Dec 18): frame 3.1× sharper (Restormer +6 %); its scene finds the second plate and bottle but splits the hob into parts; 12 objects, 4 move > 2 cm. | Chosen frame ranks 2,002 of 2,300 in sharpness; Restormer +6 % only. Settled objects / moved > 2 cm: control 3 / 0, Restormer 4 / 3, sharpest nearby frame (434, a different view) 7 / 4. The rule's main number (held-out IoU) was not measurable on clip B | §B5 |
| C | Grasp from hand pose | partial: CLAUDE.md updated; no hand-pose model installed (install blocked: MANO license) | | §C |

## A1. Is the robot where the video says? **done**

**1. DROID's recorded EE frame vs robosuite** (`probes/a1_ee_frame_check.py`, CPU, `b9dcad5`). robosuite's Panda forward
kinematics at the recorded joints, compared with DROID's `observation/robot_state/cartesian_position` at every step.
DROID's code isn't installed here, so its Euler convention was tested, not assumed: with scipy `"xyz"` (extrinsic) the
recorded EE frame is a **constant** transform of robosuite's `right_hand` frame (spread 0.000° and 0.0 mm over all
steps, 4 episodes: PennPAL, RAIL, GuptaLab, CLVR); with `"XYZ"` it drifts 15–129°. So:
- DROID's recorded EE = robosuite's hand origin + 0.5 mm along z, rotated **+45.03° about z**: the bare Franka flange
  (link-7 axes), not a gripper TCP.
- robosuite's hand frame is the Franka *hand*, already turned −45° from the flange. Both robosuite's Robotiq and the
  §4b jaw close along hand **y**, i.e. at −45° to the flange's y axis.
- The recorded EE therefore says nothing about how DROID's 2F-85 actually sits on the flange; only the images can.
  If DROID's adapter mounts the 2F-85 square to the flange, every sim replay so far has had its jaw rotated 45° about the
  approach axis.

**2. Real gripper masks.** SAM 3 (GPU, 55 s + 51 s, peak 6,339 MiB whole card, no other user) found **no instance**
for "robot gripper" in any frame of PennPAL or RAIL at confidence 0.3. A prompt test on every 5th frame (52 frames)
found nothing for "gripper", "robotic gripper", "parallel gripper", "gripper fingers" or "claw" either; "robot hand"
returned the whole arm (checked by eye). "robot arm" is found in every frame and, by eye, covers arm + gripper (plus the
wrist-camera bracket, and the tape once it is held). **Fallback, fixed before any comparison:** real gripper mask =
SAM 3 "robot arm" ∩ (union over all 37 sim rolls of the sim gripper silhouette, dilated 8 px at 640×360). The union over
every roll keeps the region roll-neutral; a held object near the fingers can leak in. This deviates from the requested
"robot gripper" prompt because that prompt returns nothing.

**3. Per step** (`probes/a1_measure.py --gripper-from arm`; sim = robosuite's 2F-85 rendered through the KarlP camera at
the recorded joints and gripper opening, roll θ about the hand z axis swept −90…+90° in 5° steps; figures
`figures/a1_PennPAL_per_step.png`, `figures/a1_RAIL_per_step.png`):

![A1 PennPAL per step](figures/a1_PennPAL_per_step.png)
![A1 RAIL per step](figures/a1_RAIL_per_step.png)

| | PennPAL | RAIL |
|---|---|---|
| steps with gripper in view (valid) | 107 of 123 | 108 of 134 |
| whole-robot IoU, median | **0.71** | **0.46** |
| gripper IoU, θ = 0 (current mount), median | 0.55 | 0.17 |
| gripper IoU, best θ per step, median | 0.61 | 0.29 |
| best **fixed** roll over the episode (mean IoU) | **+40°** (curve peaks +45°: 0.597 vs 0.515 at 0°) | −45° (flat: 0.16–0.30 at every roll) |
| approach phase (gripper open, nothing held) | steps 16–55: best roll +35…+50°; IoU ≈ 0.70 vs 0.40 at θ = 0; fingertip error ≈ 5 px vs 35–60 px | not readable (arm off) |
| after the grasp | best roll scatters −20…+55° (mask includes the held tape; closed jaw is near-symmetric) | |
| fingertip error, median θ = 0 / best θ (px, 1280×720) | 32 / 28 | 47 / 34 |
| closing-axis angle sim vs real, median (image) | −12° | −39° |
| **at the grasp step** (PennPAL 57, RAIL 64) | IoU 0.56 → 0.64 (θ* = −10°), tip 14.6 px, angle −25° | IoU 0.18 → 0.27 (θ* = −25°), tip 42 → 26 px, angle −40° |

**4. Is the arm itself off?** (`probes/a1_arm_shift.py`: the image shift of the whole sim robot that best matches SAM 3's
robot mask, per step.)
- **PennPAL:** 10 px right, 0 px down (full res), **1.0 cm** at the gripper (median over 107 steps); at the grasp 1.0 cm.
  IoU 0.727 → 0.735 after the shift: the arm lines up.
- **RAIL: the arm is off.** **52 px right, 16 px down, 5.5 cm at the gripper** (median over 108 steps, consistent over the
  whole episode); at the grasp 5.4 cm sideways, 1.2 cm vertical. IoU 0.46 → **0.72** after the shift. RAIL's robot is an
  FR3 modelled as robosuite's Panda, and KarlP's score for it is 0.91, so either the FR3/Panda difference or the
  calibration is off for this episode; not separated. The calibration source was not changed. **This is likely the
  "≈3.5 cm sideways error" that §4b blamed on reconstruction.**
- Figure `figures/a1_robot_overlay.jpg` (cyan: SAM 3 robot; red: sim robot, θ 0; yellow: sim gripper, θ +45°).

![A1 robot overlay](figures/a1_robot_overlay.jpg)

**5. Cause and fix.** The PennPAL approach phase, where the measurement is clean, says the real 2F-85 is rolled about
+45° from robosuite's mount. +45° is exactly what cancels robosuite's −45° Franka-*hand* offset (part 1), i.e. a 2F-85
mounted square to the flange, as DROID's recorded EE frame is. Taken as a **convention error**: new option
`d1_droid_replay.py --mount-roll 45` (jaw pads, or the 2F-85, mounted on a body rolled 45° about the hand z axis; the
value is the convention, not the fitted number; `af81193`). Roll 0 reproduces last week exactly.

**§4b replays re-run with the fix** (§4b jaw, gravcomp, binary grip; no video):

| scene | s | forces | **last week (θ 0)** plain | **θ +45°** plain | θ +45° with assist |
|---|---|---|---|---|---|
| PennPAL stereo + snap, demo-calibrated | 0.90 | 20, 30, 40, 50, 60, 80, 100 N | 3 of 7 | **7 of 7** (lift 11.8–12.0 cm; grip site 1.7–1.8 cm from the tape) | 7 of 7 |
| PennPAL stereo + snap | 1 | same 7 | 0 of 5 | 0 of 7 (pads never touch: 6.6 cm away) | 0 of 7 |
| PennPAL stereo + snap + robot-referenced (A2) | 1 | 20, 30, 40 N | 0 of 3 (θ 0, A2) | 0 of 3 (both pads touch, lift 0.2–0.3 cm) | **3 of 3** |
| RAIL monocular, demo-calibrated | 0.69 | 20, 30, 40 N | 0 of 10 (pads never on the carrot) | 0 of 3: **both pads now on the carrot**, lift 2.5–3.3 cm, then dropped | 0 of 3 (carried, released outside the pot) |

Runs `runs/a1-fix/`. With the mount fixed, every force from 20 to 100 N holds the tape in the demo-calibrated scene;
the narrow 20–40 N window of last week was the mount. A3 was re-run with the fix (§A3, "re-run with the A1 mount fix").

## A2. Depth: **done**

**Robot-referenced stereo, PennPAL (CPU).** Stereo / rendered robot depth on the robot's pixels was 1.0438 (step 57)
and 1.0464 (step 70) (Nov 23 §5b). Rule (fixed before rebuilding): s = 1 / mean = **0.9568**, applied to the stereo
depth before the per-object snap (`d2c_stereo_spec.py --depth-scale`). Result: plate scale 0.861 → 0.824, tape
0.891 → 0.852; the table plane rises 1.3 cm in the base frame (−4.04 → −2.73 cm).

**Per object, PennPAL** (`probes/a2_decompose.py`; along = farther than the reference; sideways = image right;
vertical = image down; cm):

| object | scene | vs stereo + snap: along / sideways / vertical | vs stereo + snap + robot-ref: along / sideways / vertical |
|---|---|---|---|
| plate | monocular (SimFoundry, Nov 23) | +9.9 / +1.7 / −0.2 | **+12.4** / +1.7 / −0.2 |
| plate | stereo + snap | — | +2.5 / 0.0 / 0.0 |
| tape | monocular (SimFoundry, Nov 23) | +13.7 / +0.1 / +1.1 | **+16.7** / +0.1 / +1.1 |
| tape | stereo + snap | — | +3.0 / 0.0 / 0.0 |

The monocular error is almost entirely along the camera ray; sideways and vertical are ≤ 1.7 cm.

**PennPAL replay at s = 1, stereo + snap + robot-referenced scale** (§4b jaw, gravcomp, binary grip; current θ = 0 mount):

| force per pad | grip site → tape at grasp | **last week** (stereo + snap, s = 1) | plain | with assist |
|---|---|---|---|---|
| 20 N | 3.6 cm (last week 6.6) | fail (pads never both on the tape) | fail: both pads squeeze it (194 substeps), lift 0.75 cm | **success** (engaged step 63) |
| 30 N | 3.6 cm | fail | fail: lift 0.5 cm | **success** |
| 40 N | 3.6 cm | fail | fail: lift 0.5 cm | **success** |

Plain 0 of 3 (last week 0 of 5 at s = 1); assisted 3 of 3. The robot-referenced correction puts both pads on the
tape's wall; the tape still slips out without the assist. Runs `runs/a2-replay/PennPAL-stereorobot-PJ*-*`.

**Monocular depth on the robot** (`probes/a2_mono_depth.py`, `527e81c`; GPU 11 s, peak 11,033 MiB whole card, no
other user). SimFoundry's DA3 (`DA3NESTED-GIANT-LARGE-1.1`, res 448, single pass) on frames 0, 57 and 70 of PennPAL in one
call, compared with the rendered robot (sim mask eroded 3 px; overlay `figures/a2_mono_robot_overlay.png` confirms the
mask sits on the arm):

![A2 monocular depth vs robot](figures/a2_mono_robot_overlay.png)

| PennPAL, robot pixels | step 57 | step 70 | stereo (Nov 23 §5b, last week's reference) |
|---|---|---|---|
| depth / rendered depth, median (IQR) | **2.25** (2.16–2.45) | **2.63** (2.52–2.82) | 1.044 / 1.046 |
| absolute error, median | 44.9 cm | 56.8 cm | — |
| rendered depth, median | 0.37 m | 0.35 m | |

- In this 3-frame call DA3 predicted a focal length of **265 px at 448×252; KarlP's is 185 px** (1.43× too long), and
  DA3-Nested's metric depth is proportional to its predicted focal length (source check below). **Correction
  (Dec 9, 04:00):** correcting for it still leaves the robot **1.56× / 1.83× too far**, and the scene's own 15-frame
  DA3 run predicted 180 px, within 3% of the truth, yet that scene is 1.49× too far. The focal length is not the
  main source of the monocular error; DA3's metric depth itself is. (Earlier text here said the 1.44× focal error
  explained the Nov 23 object error; it does not.)
- **DA3's scale is not stable across calls:** on frame 0 this 3-frame run reads **1.67×** the depth of the scene's own
  15-frame DA3 run (median ratio over all pixels).
- **Robot-referenced scale for the monocular scene** = median(rendered / DA3) over both steps' robot pixels (0.402) ×
  that link ratio (1.673) = **0.673**, i.e. the reconstructed mono scene is 1.49× too far. For comparison, the
  demo-calibrated scales were 0.69 (RAIL mono, Dec 4) and 0.90 (PennPAL stereo). It is applied to the A5 PennPAL
  scene as condition 2 (`--scale 0.673`).

**All 7 A5 episodes with a scene** (from the A5 chain, `runs/a5/<episode>/{stereo/stereo_check.json,mono/mono_check.json}`;
robot pixels at the two steps before the grasp; CLVR: no scene, chain not run):

| episode | stereo / rendered depth (abs. error) | mono / rendered depth, 3-frame call (abs. error) | scale link, 3-frame → scene call | **mono scene too far by** (robot-ref s) |
|---|---|---|---|---|
| AUTOLab 2023-07-21_123845 | 1.006 / 1.006 (0.7 / 0.7 cm) | 1.94 / 1.94 (51 / 51 cm) | 1.04 | **1.86×** (0.537) |
| AUTOLab 2023-07-21_124655 | 1.006 / 1.006 (0.7 / 0.7 cm) | 1.83 / 1.84 (46 / 46 cm) | 0.96 | **1.90×** (0.525) |
| GuptaLab 2023-05-19_105941 | 1.093 / 1.093 (3.5 / 3.5 cm) | 2.62 / 2.42 (59 / 52 cm) | 1.24 | **2.05×** (0.487) |
| GuptaLab 2023-05-19_110238 | 1.095 / 1.096 (3.6 / 3.6 cm) | 2.49 / 2.32 (62 / 53 cm) | 1.51 | **1.61×** (0.622) |
| ILIAD 2023-05-07_162004 | 1.153 / 1.157 (6.7 / 6.7 cm) | 1.21 / 1.23 (7 / 7 cm) | 1.10 | **1.11×** (0.903) |
| IRIS 2023-04-27_141413 | 1.019 / 1.018 (1.1 / 1.1 cm) | 1.45 / 1.43 (24 / 23 cm) | 1.04 | **1.38×** (0.725) |
| PennPAL 2023-04-29_182136 | 1.044 / 1.047 (1.7 / 1.7 cm) | 2.25 / 2.63 (45 / 57 cm) | 1.67 | **1.49×** (0.673) |
| **median** | **1.046** (range 1.006–1.157) | 1.94 (range 1.21–2.63) | | **1.61×** (range 1.11–2.05) |

- **Stereo is within 0.6–15.5 % on the robot** (median 4.6 %; ILIAD worst). **The monocular scene is
  1.11–2.05× too far** (median 1.61×), always too far, by a different factor per
  episode, so no single correction fixes it.
- DA3's scale also moves between calls on the same frame (link 0.96–1.67), so a robot check from one DA3 call does not
  transfer to another call without the link.

## A5. More DROID episodes: selection rule (fixed 2026-12-08 22:15, before any candidate was listed or replayed)

Inputs: DROID `aggregated-annotations-030724.json` (language) and KarlP `cam2base_extrinsics.json` (calibration),
both from the public buckets. Applied in this order, by `probes/a5_select_episodes.py`:
1. **Calibration:** KarlP entry with `source == "GT"` and `quality_metric` (mask IoU) ≥ 0.85, and the episode's
   `relative_path` in a `success/` folder. The camera is the one KarlP calibrated.
2. **Instruction** (`language_instruction1` only; the per-episode input) matches
   `^(put|place|move) [the|a] X (on|onto|in|into|inside|on top of|in to) [the|a] Y[.]$` with X and Y of at most 3 words
   each and no "and", "," or "then".
3. **Rigid object:** X contains none of: cloth, towel, napkin, rag, tissue, paper, bag, rope, cable, wire, string,
   sponge, sock, shirt, clothes, fabric, glove, tape measure… (deformables); Y is not furniture: none of table,
   counter, desk, shelf, drawer, cabinet, sink, floor, stove, oven, microwave, chair, fridge, dishwasher.
4. **Order:** candidates shuffled with `random.Random(0)`; taken in that order.
5. **At most 2 episodes per lab** (spread over labs), PennPAL 2023-04-29 18:21:36 and GuptaLab 2023-05-19 10:59:41
   included first and counted in their labs' 2.
6. **Stereo:** `<serial>-stereo.mp4` exists for the calibrated camera (checked by bucket listing). Skip if not.
7. **Frame 0 by eye** (downloaded mono MP4 of the calibrated camera): the object X and container Y are both visible
   and unoccluded by the arm, and at most ~3 objects on the table. Rejections are listed with the reason.
8. Stop at **8** episodes. RAIL 2023-06-29 13:57:05 is kept as a monocular-only extra, outside the 8.

Every episode considered (accepted or rejected, with the step that rejected it) is listed in
`data/a5/selection.json`.

### A5 replay rules (fixed 2026-12-08 23:17, before any A5 replay; `probes/a5_chain.sh` @ `85233b1`)
- **Reconstruction** (`probes/a5_recon.sh`): frame 0 of the first 1 s of the KarlP-calibrated camera; Dec 4 general
  settings (FLUX + Qwen, `SPEND_CAP=0`, invented-object threshold 0.15 with `include_invalid=false`, seed 0);
  SimFoundry local `be61fc8` (per-stage seeds, defaults = 0; B1). Object list = the fixed Qwen prompt
  (`g_object_list.py`) plus the instruction's two nouns, added only if not already in the list (exact match).
  PennPAL got both "tape" (Qwen) and "masking tape" (instruction). GuptaLab 11:02:38's container noun "green one"
  was entered as "green block" (the instruction's "one" refers to the block); this is the only edited noun.
- **Body mapping:** the moved object X / container Y → the body whose label equals the noun; else the first body
  whose label contains the noun's last word; none → the episode's conditions are "not run (no body)", counted.
- **Robot frames:** k_g = first step with commanded gripper > 0.5, and k_g + 13 (as A2).
- **Stereo:** FoundationStereo on frames 0, k_g, k_g + 13 (`d2a`); SAM 3 masks of X, Y ("best score") and "table"
  (union) on frame 0 (`a5_stereo_masks.py`); per-object snap (`d2c`). Objects without a mask are removed from the
  stereo scene and listed (`stereo_fit.json`).
- **Robot-referenced scale:** stereo s = 1 / mean over the two robot frames of median(stereo / rendered robot depth);
  monocular: DA3 on frames 0, k_g, k_g + 13 in one call, s = median(rendered / DA3) on the robot's pixels, mapped onto
  the scene's own DA3 depth by the frame-0 ratio (`a2_mono_depth.py`).
- **Conditions:** 1 mono, s = 1 · 2 mono × robot-referenced s · 3 stereo + snap · 4 stereo + snap with depth ×
  robot-referenced s · 5 stereo + snap, `--scale grasp` (demo-calibrated; upper bound).
- **Replay:** §4b jaw, 40 N per pad, `--arm-gravcomp`, binary grip, **`--mount-roll 45`** (A1 fix), colliders = the
  scene's SimFoundry CoACD hulls (as every DROID replay so far), plain and `--assist weld`. Success = released with
  its centre inside the container. Failure modes (fixed): **never touched** (no pad contact with X), **dropped**
  (pads touched but X never lifted ≥ 2 cm, or fell before release), **missed the container** (carried, released
  outside). The grip-site-to-object distance at k_g is reported for every replay.

### A5 results (done: 8 of 8 episodes; tables built by `probes/a5_table.py`)
Cell = plain / assist (one entry when both are the same): S, or the failure mode with the grip-site-to-object
distance at the grasp step. Tables are regenerated from `runs/a5*/table.json` by `probes/a5_report_tables.py`. Every
episode counts in every condition's denominator; a condition that could not run is a failure, with its reason.

**Summary.** 0 of 8 in every condition, plain and with assist, under the fixed rule and with bodies chosen by eye.
- **Per episode:** 1 of 8 had no scene. The fixed body-mapping rule failed on 4 of 7: the reconstruction's labels
  ("cube", "pen", "cup") are not the instruction's nouns ("block", "marker", "mug"). The stereo snap mis-scaled
  objects in 5 of 6 stereo episodes (×0.67 to ×2.6, worst on thin objects with < 300 points), and those scenes
  often broke in the settle.
- **Median grip-site-to-object distance at the grasp** (by-eye replays with an intact scene):

  | | mono | mono, known focal | mono, robot-ref | stereo + snap | stereo + snap, robot-ref | demo-calibrated |
  |---|---|---|---|---|---|---|
  | median distance² | 18.6 cm (n = 6) | 15.6 cm (6) | 10.5 cm (5) | 6.8 cm (4) | 6.7 cm (4) | 3.9 cm (4) |

  A3's tolerance along the closing axis is about +0.5 cm. (² medians corrected Dec 9, 15:35; see the summary's note.)
- **"Scene broke"** (an object moved > 5 cm in the settle before the replay) is a reporting label added at 04:50
  after episode 8 showed distances of 200+ m; success counts are unchanged.

<!-- a5:rule -->
| episode | c1 mono s = 1 | c2 mono, robot-ref | c3 stereo + snap | c4 stereo + snap, robot-ref | c5 demo-calibrated |
|---|---|---|---|---|---|
| PennPAL 2023-04-29_182136 | never touched (75.6 cm) | never touched (65.0 cm) | not run (no mask) | not run (no mask) | not run (no mask) |
| GuptaLab 2023-05-19_105941 | not run (no body) | not run (no body) | not run (no body) | not run (no body) | not run (no body) |
| IRIS 2023-04-27_141413 | never touched (28.3 cm) | dropped (4.1 cm) | scene broke (moved 8.7 cm in settle) | scene broke (moved 8.1 cm in settle) | scene broke (moved 9.2 cm in settle) |
| CLVR 2023-05-18_191202 | not run (no scene) | not run (no scene) | not run (no scene) | not run (no scene) | not run (no scene) |
| AUTOLab 2023-07-21_123845 | never touched (50.9 cm) | never touched (11.8 cm) | dropped (6.7 cm) / missed (6.7 cm) | dropped (6.4 cm) / missed (6.4 cm) | missed (3.1 cm) |
| AUTOLab 2023-07-21_124655 | scene broke (moved 5.2 cm in settle) | never touched (10.5 cm) | dropped (7.5 cm) | dropped (7.0 cm) | dropped (1.1 cm) / missed (1.1 cm) |
| GuptaLab 2023-05-19_110238 | not run (no body) | not run (no body) | not run (no body) | not run (no body) | not run (no body) |
| ILIAD 2023-05-07_162004 | not run (no body) | not run (no body) | not run (no body) | not run (no body) | not run (no body) |
| **success, plain / assist** | 0 of 8 / 0 of 8 | 0 of 8 / 0 of 8 | 0 of 8 / 0 of 8 | 0 of 8 / 0 of 8 | 0 of 8 / 0 of 8 |
<!-- /a5 -->

**Condition c6 (added Dec 9, 03:55, at the user's request, rule fixed before any c6 replay): mono scene, DA3 focal
length replaced by the known one.** Source check: DA3-Nested ignores passed-in intrinsics unless extrinsics are
also given (`model/da3.py`, the camera encoder runs only when extrinsics is not None). Its metric depth is
`depth × f_pred / 300` (`utils/alignment.py:118`), with the any-view depth least-squares-aligned to it, so the scene
scales linearly with f_pred. c6 = the mono scene × s_K, s_K = f_known / mean f_pred over the scene's stage-2 frames,
both at DA3's resolution (`probes/a5_focal_fix.py`). It uses only the camera calibration (fair for EPIC with known
intrinsics), not the robot or the demo. Run with the by-eye bodies, plain and assist, same replay settings. Not
in the rule table (added after its rules were fixed).

| episode | f_pred, scene's stage 2 (px) | f_known (px) | s_K | for comparison: robot-referenced mono s (c2) |
|---|---|---|---|---|
| PennPAL | 180.2 | 184.7 | 1.025 | 0.673 |
| GuptaLab 10:59:41 | 207.9 | 182.8 | 0.879 | 0.487 |
| IRIS | 197.3 | 183.0 | 0.927 | 0.725 |

**c6 result (3 episodes):** grip-site-to-object distance, mono s = 1 → known focal: PennPAL 21.8 → 23.8 cm, GuptaLab
9.2 → 2.6 cm (pads touch, cube not lifted), IRIS 28.3 → 20.1 cm; 0 of 3 plain and with assist. As expected from the
small s_K (0.88–1.03): the scenes' focal lengths were already close, so this correction cannot fix monocular depth.

**Second table: bodies chosen by eye** (deviation decided at 03:10 after episodes 1–2 showed the string rule failing
on both, before any other A5 replay; applied to all 8; `probes/a5_chain_eye.sh` reuses each episode's GPU outputs,
SAM 3 masks still prompted with the instruction's nouns; choices and reasons in `data/a5/eye_map.json`):

<!-- a5:eye -->
| episode | c1 mono s = 1 | c2 mono, robot-ref | c3 stereo + snap | c4 stereo + snap, robot-ref | c5 demo-calibrated | c6 mono, known focal |
|---|---|---|---|---|---|---|
| PennPAL 2023-04-29_182136 (o4 / o1) | never touched (21.8 cm) | dropped (7.8 cm) | not run (no mask) | not run (no mask) | not run (no mask) | never touched (23.8 cm) |
| GuptaLab 2023-05-19_105941 (o0 / o1) | never touched (9.2 cm) | scene broke (moved 33.2 cm in settle) | never touched (6.9 cm) | dropped (2.1 cm) / missed (2.1 cm) | dropped (4.7 cm) | dropped (2.6 cm) |
| IRIS 2023-04-27_141413 (o1 / o0) | never touched (28.3 cm) | dropped (4.1 cm) | scene broke (moved 8.7 cm in settle) | scene broke (moved 8.1 cm in settle) | scene broke (moved 9.2 cm in settle) | never touched (20.1 cm) |
| CLVR 2023-05-18_191202 | not run (no scene) | not run (no scene) | not run (no scene) | not run (no scene) | not run (no scene) | not run (no scene) |
| AUTOLab 2023-07-21_123845 (o0 / o1) | never touched (50.9 cm) | never touched (11.8 cm) | dropped (6.7 cm) / missed (6.7 cm) | dropped (6.4 cm) / missed (6.4 cm) | missed (3.1 cm) | never touched (53.6 cm) |
| AUTOLab 2023-07-21_124655 (o0 / o1) | scene broke (moved 5.2 cm in settle) | never touched (10.5 cm) | dropped (7.5 cm) | dropped (7.0 cm) | dropped (1.1 cm) / missed (1.1 cm) | scene broke (moved 5.3 cm in settle) |
| GuptaLab 2023-05-19_110238 (o1 / o0) | dropped (5.6 cm) | scene broke (moved 28.5 cm in settle) | never touched (4.5 cm) | never touched (10.0 cm) | never touched (5.0 cm) | dropped (4.9 cm) |
| ILIAD 2023-05-07_162004 (o1 / o0) | never touched (15.3 cm) | never touched (20.1 cm) | scene broke (moved 29.1 cm in settle) | scene broke (moved 8.8 cm in settle) | scene broke (moved 14.6 cm in settle) | never touched (11.0 cm) |
| **success, plain / assist** | 0 of 8 / 0 of 8 | 0 of 8 / 0 of 8 | 0 of 8 / 0 of 8 | 0 of 8 / 0 of 8 | 0 of 8 / 0 of 8 | 0 of 8 / 0 of 8 |
<!-- /a5 -->

**PennPAL (episode 1)**: reconstruction 3 h 52 min wall, of which ~2 h was waiting for another user's GPU job;
stage 5 57 min, peak 23.9 GB whole card. Chain GPU steps: stereo 10 s (3.9 GB), SAM 3 masks 17 s (6.3 GB), DA3 13 s
(11.0 GB).
- **The fixed body-mapping rule picked the wrong object.** The instruction says "masking tape"; the scene has two
  bodies labelled "tape": o2, a 4 cm scrap of tape on the far side of the table, and o4, the black roll that is moved.
  The rule takes the first, o2. **SAM 3 found no "masking tape"** on frame 0 (0 instances; plate 0.95), so the stereo
  conditions 3–5 are not run under the rules.
- **Deviation, labelled (chosen after seeing the result above, not part of the table):** c1/c2 re-run with X = o4
  (`runs/a5/a5_PennPAL_2023-04-29_182136/replay_o4/`):

  | X = o4 (black roll) | plain | assist | grip site to object at the grasp |
  |---|---|---|---|
  | mono, s = 1 | never touched | never touched | 21.8 cm |
  | mono, robot-referenced s = 0.673 | dropped (pads touch, lift 0.1 cm) | same (assist never engages) | 7.8 cm |

  Robot-referencing cuts the mono error from 22 to 8 cm, still an order of magnitude outside A3's ±0.5 cm tolerance
  along the closing axis.

**GuptaLab 10:59:41 (episode 2)** ("put the orange block on the green block"; two 3 cm cubes): reconstruction 13 min.
The rule found no body ("orange cube" vs "orange block"). By eye: the best is stereo + robot-ref, 2.1 cm off at the
grasp; with assist the cube is carried and released next to the green cube (a 3 cm target). Demo-calibrated is
4.7 cm off (the scale fix corrects distance from the camera, not sideways error). The mono robot-referenced scale
(0.487) made the mono scene worse here (9.2 → 29.5 cm).
**IRIS 2023-04-27 14:14:13 (episode 3)** ("put the yellow pen in the cup"; the rule's mapping matches by eye):
the pen (1.7 cm thick, 15 cm long) got **48 stereo points**, and the snap's ICP diverged: scale ×3.42, translation
2.0 m, so the stereo scene's pen is 2.6× too big (`stereo_fit.json`). That explains c3–c5 at ~12 cm off. The cup is
left floating 3.4 cm above the table. Mono robot-referenced is the closest (4.1 cm, dropped). The snap step has no
check on a size change this large; noted under Open questions rather than changed mid-run.

**AUTOLab 2023-07-21 12:38:45 (episode 5)** ("put the blue cup in the orange cup"; rule mapping = by eye, frame 0
checked): the stereo snap scaled the orange cup **×1.52** (ICP ×2.13 on 263 points), and the blue cup ×0.74. In the
demo-calibrated scene (c5) the inflated orange cup lies tipped against the blue one. At the grasp the fingers
close on the **orange cup** and carry it off; the blue cup stays on the table (`videos/a5_AUTOLab_123845_c5_grabs_inflated_container.mp4`).
The table's "missed" for c5 is therefore "grasped the container". Mono is 51 cm off (54 cm with the known focal).
**AUTOLab 2023-07-21 12:46:55 (episode 6)** (same setup, second take; mapping = by eye, masks checked): the closest
grasp of A5 so far, **c5 demo-calibrated 1.1 cm** off. Plain: pads touch, the cup rises 1.6 cm and slips. With assist:
carried 13 cm up and released **4.2 cm / 9.9 cm outside** the orange cup's footprint. The snap shrank the orange cup
to ×0.67 (225 points); its placement, not the grasp, is what fails here.
**GuptaLab 2023-05-19 11:02:38 (episode 7)** ("put the orange block on the green block"; two 3 cm cubes): the rule
mapped both nouns to o0 ("green block"; the orange one is labelled "red cube"), so no body. By eye X = o1, Y = o0;
SAM 3's masks are on the right cubes (mean colour checked). Nothing lifts the cube. Closest: stereo + snap 4.5 cm,
c6 4.9 cm, mono 5.6 cm. The snap scaled both cubes ×1.29 / ×1.41 (166–371 points). **c2's 218.5 cm is a broken scene,
not a depth miss:** at s = 0.62 the robot base sits 19 cm below the table top, the arm starts inside the table, and
the first contact flings both cubes (moved 28.5 / 18.8 cm during the settle).
**Pattern after 5 stereo episodes:** the snap's free scale wrecked 2 (IRIS pen ×2.6, AUTOLab cup ×1.5) shrank the container in a third (×0.67) and grew both cubes ×1.3–1.4 in a fourth. A cap on the
snap's scale change is the obvious next fix (Open questions).

**CLVR 2023-05-18 19:12:02 (episode 4): no scene.** SimFoundry's stage 3 rejected the ground plane ("got tilted
floor: −0.19", fixed threshold) after 30 s; under the fixed settings this counts as not run in all conditions.

- **Bug fixed on the way** (`9ea5cda`): the table-plane refit in `r3_env_fit.py` used a full SVD, which on this
  episode's 63k table points tried to allocate 30 GB and was killed (the official chain's stereo would have failed
  the same way). Reduced SVD, identical normal (checked, difference 0.0).

## A3. Rules (fixed 2026-12-08 23:00, before any shifted replay)
- **Scene:** PennPAL stereo + snap, `--scale grasp` (s = 0.9025), §4b jaw + `--arm-gravcomp`, binary grip, no assist and
  with assist. Regression: jaw 40 N and 50 N reproduce last week exactly (success / fail, lift 10.02 / 11.09 cm,
  final displacement 20.18 / 34.64 cm).
- **Directions** (world = robot base frame, at the tape's start position, grasp step = first `gripper_position` > 0.5):
  - *ray*: unit vector from the camera centre to the tape's centre (3-D);
  - *closing*: the hand's y axis (both pads close along it) at the grasp step, projected onto the horizontal plane;
  - *across*: horizontal, perpendicular to *closing*;
  - *vertical*: the whole scene (table, tape, plate) raised by dz relative to the robot (implemented by lowering the
    robot). Positive = scene higher = the pads reach lower on the tape. (Moving the tape alone vertically would just
    drop it or push it out of the table.)
- **Offsets:** ±0.5, ±1, ±2, ±3 cm in each direction; forces 20, 30, 40 N per pad.
- **Tolerance** in each signed direction = the largest offset o such that at least 2 of the 3 forces succeed at o
  **and at every smaller offset of the same sign** (contiguous from 0). The non-contiguous largest is also listed.
- **Friction:** tape sliding friction 0.3, 0.5, 0.8, 1.0, 1.5 at the unshifted pose, the 3 forces. MuJoCo 3.3.1 (checked
  by a two-geom test, not from docs) takes the larger of the two geoms' friction unless one has higher `priority`; the
  pads are 1.0 and the table 0.8, so the tape gets priority 1 and its value is used in every one of its contacts (each
  run logs the pad–tape contact friction actually used).
- **Comparison:** the A2 error (per direction) vs this tolerance.

### A3 results (`probes/a3_sweep.py` @ `18ee293`, 222 replays, CPU, 0 errors; `runs/a3/sweep-theta0/sweep.json`)
Directions at the tape (world = base): ray (0.017, −0.916, −0.402); closing (0.340, −0.941, 0); across (0.941, 0.340, 0).
**Ray and closing are only 30° apart** (the camera looks almost along the jaw's closing axis), so the four directions
are not independent; read closing / across / vertical as the orthogonal set.

Success, **plain** (no assist); each cell = 20 / 30 / 40 N per pad (S = success, . = fail). Unshifted: S S S.

| direction | −3 | −2 | −1 | −0.5 | +0.5 | +1 | +2 | +3 cm | **tolerance −/+** (contiguous, ≥ 2 of 3) |
|---|---|---|---|---|---|---|---|---|---|
| ray (+ = farther from camera) | SSS | SSS | SSS | SSS | SSS | SS. | ... | .S. | ≥ 3 / **1.0** |
| closing | SSS | SSS | SSS | SSS | ... | ... | SS. | SS. | ≥ 3 / **< 0.5** (+2, +3 succeed again: non-contiguous) |
| across | ... | ... | SSS | SSS | SS. | SSS | SSS | ... | 1.0 / 2.0 |
| vertical (+ = scene higher, pads reach lower) | ... | ... | ... | SS. | SSS | SSS | SSS | SSS | 0.5 / ≥ 3 |

With the assist: every shifted cell succeeds except vertical −2 and −3 cm (pads above the tape, never both on it).

**Friction** (unshifted; tape priority 1; the pad–tape contact friction logged in each run equals the swept value):

| tape sliding friction | 0.3 | 0.5 | 0.8 | 1.0 | 1.5 |
|---|---|---|---|---|---|
| plain, 20 / 30 / 40 N | . . . (lift 1.3–1.9 cm) | S S S | S S . | S S S | S S S |
| with assist | S S S | S S S | S S S | S S S | S S S |

Note: before this week the tape had no priority, so in pad contacts its own friction was overridden by the pads' 1.0
whenever it was ≤ 1.0 (MuJoCo takes the max).

**A2 error vs this tolerance** (tape position of the no-demo scene minus the demo-calibrated one, projected on the
same directions; `runs/a3/a2_vs_tolerance.json`):

| no-demo scene (s = 1) | ray | closing | across | vertical (table) | plain result |
|---|---|---|---|---|---|
| monocular (Nov 23) | +12 to +17 cm along the ray (A2, against stereo) | — | — | — | 0 / 5 last week |
| stereo + snap | +5.7 | **+5.8** | −2.0 | 0.0 | 0 / 5 last week |
| stereo + snap + robot-referenced | +2.7 | **+3.2** | −1.1 | +1.3 | 0 / 3 (A2) |
| tolerance (plain) | +1.0 | **< +0.5** | −1.0 | ≥ +3 | |

**Reading.** Friction is not the limit: any value from 0.5 to 1.5 works at the calibrated pose. Placement is: the
grasp (one pad inside the roll's hole, one outside) tolerates less than 0.5 cm in the +closing direction, and the best
no-demo scene is still 3.2 cm off in exactly that direction, which is the horizontal part of a depth error (the camera
looks along the closing axis). The robot-referenced correction halves the error (5.8 → 3.2 cm) but does not reach the
tolerance. These numbers use the current (θ = 0) jaw mount; A1 may change the closing axis, and then A3 is re-run.

### A3 re-run with the A1 mount fix (`--mount-roll 45`, `a3_sweep.py` @ `af81193`, 222 replays, 0 errors; `runs/a3/sweep-roll45`)
Same rules. With the jaw rolled 45°, the closing axis at the tape is (−0.424, −0.905, 0) and across is (0.905, −0.424, 0);
ray and closing are now **26°** apart (was 30°).

| direction (plain, 20 / 30 / 40 N) | −3 | −2 | −1 | −0.5 | +0.5 | +1 | +2 | +3 cm | **tolerance −/+** | last week's mount (θ 0) |
|---|---|---|---|---|---|---|---|---|---|---|
| ray | SSS | SSS | SSS | SSS | SSS | ... | ..S | SS. | ≥ 3 / **0.5** | ≥ 3 / 1.0 |
| closing | SSS | SSS | SSS | SSS | SSS | S.. | S.. | .S. | ≥ 3 / **0.5** | ≥ 3 / < 0.5 |
| across | ... | SSS | SSS | SS. | SSS | SSS | ... | ... | 2.0 / 1.0 | 1.0 / 2.0 |
| vertical | ... | ... | SS. | SSS | SSS | SSS | SSS | .SS | 1.0 / ≥ 3 | 0.5 / ≥ 3 |

Friction (unshifted, plain): 0.3 → . S S (θ 0: . . .); 0.5, 0.8, 1.0, 1.5 → S S S.
With the assist, 11 of 111 runs fail. Three are vertical −3 cm (the pads never reach the tape). The other 8 lift and
carry the tape (lift 11.4–13.2 cm) and then **miss the container**: after release the tape ends up about 1.7 cm past the
plate's far edge (e.g. friction 0.5, 30 N: centre y 0.280 vs plate max 0.264). DROID's release point is only 3–6 cm
inside that edge, and with tape priority the swept friction also applies against the plate, so low friction lets it slide
off. The θ 0 sweep had no such failures.

**A2 error on the new axes** (same tape offsets): stereo + snap: ray +5.7, closing **+5.5**, across +2.7 cm;
robot-referenced: ray +2.7, closing **+3.1**, across +1.5, table +1.3 cm. Both are still far beyond the +0.5 cm closing
tolerance, which matches the replays (robot-referenced scene at s = 1: 0 of 3 plain at θ +45°, A1 §5).

**Reading (unchanged by the fix):** friction is not the limit. The plain grasp fails because the tape is placed
3 cm too far along the jaw's closing axis, and that error is the horizontal part of a depth error.

**Selection result** (`probes/a5_select_episodes.py`, `b9dcad5`): 9,720 episodes pass step 1, 1,082 pass steps 2–3;
60 were looked at in shuffle order: 19 skipped for no stereo MP4 (step 6), 28 rejected at steps 2–7, 8 accepted,
5 reached the frame check after the list was full ("not reached"). Downloads: 7 new episodes, 103 MB in total
(metadata, `trajectory.h5`, mono + stereo MP4 of the calibrated camera only), in `~/vla-recon/droid/<lab>_<date>_<time>/`.

| # | episode | instruction (per-episode input) | KarlP IoU | note |
|---|---|---|---|---|
| 1 | PennPAL 2023-04-29 18:21:36 | Put the masking tape on the plate | 0.889 | forced (Nov 23); 5 objects on the table |
| 2 | GuptaLab 2023-05-19 10:59:41 | Put the orange block on the green block | 0.921 | forced (Nov 23) |
| 3 | IRIS 2023-04-27 14:14:13 | Put the yellow pen in the cup | 0.881 | glass table top |
| 4 | CLVR 2023-05-18 19:12:02 | Put the red marker inside the yellow mug | 0.899 | |
| 5 | AUTOLab 2023-07-21 12:38:45 | Put the blue cup inside the orange cup | 0.863 | |
| 6 | AUTOLab 2023-07-21 12:46:55 | Put the blue cup in the orange cup | 0.861 | same scene and objects as #5, another take |
| 7 | GuptaLab 2023-05-19 11:02:38 | Put the orange block on the green one | 0.855 | same table as #2 |
| 8 | ILIAD 2023-05-07 16:20:04 | Put the blue marker inside the black mug | 0.898 | |
| extra | RAIL 2023-06-29 13:57:05 | Put the carrot on the silver pot | (Nov 23) | monocular only (no stereo MP4) |

The 28 rejections by reason: >3 objects on the table 13, object or container not visible / not on a table 5,
deformable object or target 4, several objects (plural) 3, not a place task (regex false positive) 1, target not a
container (a printer) 1, lab cap 1 (full list with reasons: `data/a5/selection.json`). Two
pairs are near-duplicates (#5/#6, #2/#7); the rule allows it and they are kept, so "8 episodes" is 6 distinct scenes.

## B5. Motion blur: **done**

**Sharpness** (`probes/b5_sharpness.py`, CPU; rule fixed before scoring: variance of the Laplacian on the grayscale
frame at 960×540; "near" = ±25 frames = ±0.5 s). Clip B's chosen frame (`frame_0460.png` = frame 459 of `scene.mp4`,
checked by pixel difference 0.0) scores **61.3**, rank **2,002 of 2,300** (clip median 252). The sharpest frame within
±0.5 s is **frame 434** (score 522, **8.5×**). It is at the window's edge, and the camera has turned: it shares the
plates, bin, washing-up bottle and part of the hob with the chosen frame, and adds the sink. `g_clip.sh` on it needs
the GPU (queued). Figures: `runs/b5-sharpness/sharpness.png`, `chosen_vs_candidate.jpg`.

**Deblurring models** (checked against the approvals before downloading anything):
- **Restormer** (motion deblurring, GoPro-trained): code `swz30/Restormer` @ `68dc6ac` (MIT), weights = GitHub release
  v1.0 `motion_deblurring.pth`, 104 MB, ungated (sha256 `194e38fb…79da31`). Approved; downloaded to
  `~/vla-recon/weights/restormer/`. Run at full resolution in 720 px tiles with 32 px overlap (the repo's demo recipe),
  `probes/b5_deblur.py`.
- **RealVDeblur** (OpenImagingLab, 2026): its own checkpoint is 0.18 GB (Apache-2.0, ungated), but it needs the
  Wan2.1-T2V-1.3B base model: 5.68 GB DiT + an 11.36 GB text encoder. **Blocked** (over 2 GB).
- Test design (fixed before running): clip B's 15-frame set copied, frame index 3 (`frame_0460.png`) replaced by
  (a) frame 434 (the sharpest within ±0.5 s), (b) Restormer(frame 459), (c) the original frame (control, same code),
  then stage 2 and `g_clip.sh` with the frame pinned (`IMG_IDX=3`) (`probes/b5_variant.sh`, `69a09a9`).

### B5 Restormer (`probes/b5_deblur.py` @ `a40d2d4`; GPU 5 s, whole-card peak 6,991 MiB, no other user)
Restormer (motion-deblurring checkpoint, 104 MB, MIT) on the chosen clip B frame, 720-px tiles with 32-px overlap.
Sharpness (variance of the Laplacian, same measure as above): **37.6 → 39.8 (+6%)**. Frame 434 scores 8.5× the chosen
frame without any deblurring. Crops: `figures/b5_restormer_crops.png` (same box in all three; frame 434 is from a
different camera position, so that crop shows other objects). The blur here is a large camera motion that this model
does not undo. Whether the small gain changes what the pipeline finds is the B5 variant run (queued behind B1).

![B5 Restormer crops](figures/b5_restormer_crops.png)

**B5 measurement rule (fixed Dec 9, 06:23, before any variant finished).** For each variant (f434, restormer459,
orig): (1) objects in the Qwen object list; (2) stage-5 candidates, and how many pass the 0.15 valid-pixel share,
with each one's share; (3) objects in the final settled scene; (4) objects moved > 2 cm in the settle;
(5) **held-out multi-view IoU** (the §8 fit's score on every third frame, which none of the variants changed), mean
over objects. (5) is the main number, because it does not depend on the substituted frame. (6) Same-box crops of
the input frame with object labels. Reading: B1 found that a repeat with identical inputs moves scene IoU by up to
0.10 (different clip), so differences in (5) under 0.10 are reported as within repeat noise. No repeats of the
variants (one run each).

### B5 results: clip B with the frame replaced (`probes/b5_variant.sh` @ `69a09a9`; 3 runs, all rc = 0, one each)

| | **last week** (§7, SimFoundry's frame) | orig (frame 459, control) | Restormer(frame 459) | frame 434 (sharpest within ±0.5 s) |
|---|---|---|---|---|
| sharpness (var. of Laplacian) | – | 37.6 | 39.8 | 8.5× the chosen frame |
| (1) objects in the Qwen list | – | 7 | 7 (same list) | 10 (incl. "hand") |
| (2) stage-5 candidates / pass the 0.15 share | – | 4 / 3 ("lid", share 0.001, rejected) | 5 / 4 ("lid", 0.000, rejected) | 7 / 7 |
| (3) objects in the settled scene | 3 | 3 (lid, plates, gas stove) | 4 (lid ×2, plates, gas stove) | 7 (plastic container ×3, plate with knife ×2, sponge, glass) |
| (4) moved > 2 cm in the settle | 1 of 3 | **0 of 3** | 3 of 4 | 4 of 7 |

**RealVDeblur column (Dec 18, same rows, same counting; it reproduces the three columns above):** (1) 8 names (adds knife, oil bottle, dish rack;
drops bottle, jar); (2) 12 candidates, all pass the share; (3) 12 settled objects (plates, gas stove, container, 2 knives, 2 spoons, 5 lids, 4 of the
lids being burner caps by eye); (4) 4 of 12 moved > 2 cm; (5) not measurable (0 held-out frames).

| (5) held-out multi-view IoU | – (nothing to fit) | **not measurable** (0 held-out frames) | **not measurable** (0) | **not measurable** (1 frame, one object, no score written) |

- **The main number of the rule could not be computed.** The multi-view fit needs an object's mask in ≥ 2 other
  frames; clip B's 15 subsampled frames are ~3 s apart and the camera turns, so almost every object is out of view
  in every other frame. Last week's report (§8) had already found "Clip B: nothing to fit"; I should have seen that
  when fixing the rule. No other number was substituted after the results.
- **Restormer changed little in what was found** (same Qwen list; one extra candidate, a "lid" on a hob burner by
  eye), but its settled scene is worse: 3 of 4 objects move > 2 cm and the hob is thrown (figure). One run each, and
  B1 shows that identical inputs can change shapes and poses run to run, so this is not evidence that deblurring hurts.
- **Frame 434 sees a different part of the counter** (bottles and the sink side; the hob is cut off), so it is not
  the same scene made sharper. It builds 7 objects (last week 3 of ~8 counter objects), but they include three
  "plastic container"s (the washing-up and soap bottles, by eye) and two "plate with knife", and 4 of 7 move > 2 cm
  (one plate stands on edge in the settled view).
- **Answer for B5:** on this clip, the sharpest nearby frame gives more objects, but a messier scene; Restormer does not
  remove this blur (+6 % sharpness). A blur rule in frame selection is plausible but not shown by one run per variant.

Figure `figures/b5_variants.jpg` (per variant: input frame | stage-5 detections, iteration 0 | settled scene over the
input). Data `data/b5/<variant>/`. GPU per variant (whole-card peaks, no other user): stage 5 435–834 s (20.9 GB),
stage 6 291–662 s (4.3 GB), stage 7 206–402 s (18.3–19.1 GB), stage 8 64–103 s (5.8 GB); wall 06:17–08:23 for all three.

![B5 variants](figures/b5_variants.jpg)

### B5 RealVDeblur: rule (fixed Dec 18, before download finished, code or results)
- **Correction:** RealVDeblur was reported blocked by a 17 GB download. Its inference code (`OpenImagingLab/RealVDeblur` @ `63a2eb0`,
  `model/src/realvdeblur_pipeline.py`) loads only the Wan2.1-T2V-1.3B DiT (5.68 GB) and VAE (0.51 GB) plus its own 0.18 GB checkpoint,
  which carries a precomputed prompt embedding (`prompt_emb`); the 11.4 GB text encoder is never loaded. 6.4 GB total, within the Dec 11 approval.
  Hugging Face shows apache-2.0 and no gate for both weight repos; the GitHub repo shows no license file.
- **Input:** `scene.mp4` frames 449–469 (21 frames, the default temporal window, centred on frame 459 = the chosen `frame_0460.png`), PNG,
  native 1920×1080. The code centre-crops to multiples of 16 (1920×1072); the 4 cut rows top and bottom are taken from the original frame.
  If it runs out of GPU memory at native size: 960×544, output resized back to 1920×1080 (bicubic), reported as such. One step, seed 0, bf16 (defaults).
- **Measured, as for Restormer:** sharpness of output frame 459 (same variance-of-Laplacian function, `b5_deblur.sharp`) vs the original;
  crops in the same box; then `b5_variant.sh realvdeblur459` (frame index 3 replaced) and the same table rows (1)–(5). One run.
- **Reading, fixed now:** sharpness gain ≥ 2× → this model removes this blur (Restormer: +6 %). The scene rows are one run and B1 shows
  run-to-run spread, so they are reported, not judged.

### B5 RealVDeblur: result, sharpness (Dec 18; `probes/b5_realvdeblur.sh`, `runs/b5/realvdeblur/`)
Native size ran (1920×1072, 21 frames, one diffusion step, bf16; the void env, torch 2.7.1, no install). Attempts 1–2 never reached the model
(my input-path bugs); attempt 3 ran.
**Sharpness of frame 459: 37.6 → 116.5 (3.1×).** By the rule (≥ 2×), this model removes this blur; Restormer gave +6 %. By eye
([figure](figures/b5_realvdeblur_crops.jpg), full frame and a crop): the plate rim, knife, spoon, bottle label and hob grate become sharp. It is a
generative model, so fine detail may be invented; not checked against a sharp view of the same spot. The scene rows (1)–(5) run next (`clipB-realvdeblur459`).

## B4. SimFoundry's background reconstruction: **done, one clip, one run**

**Result, Dec 11 (night).** Clip `clip_A_task`, 350 frames at 672x384, local Qwen, $0. Every step finished (`runs/b4/bg.log`, rc=0).
Picture: [real clip (left) vs Isaac Sim from the same camera (right)](figures/b4_real_vs_isaac.jpg).

| step | time |
|---|---|
| VOID pass 1 / pass 2 (remove objects and person) | 2155 s / 1370 s |
| depth on the cleaned frames, seed cloud | 98 s, 8 s |
| splat training | 2202 s |
| bridge to the simulator frame, scene assets | 6 s, 74 s |

- **It loads.** OmniGibson opened the scene file with the robot, 5 objects (rice cooker, dish rack, strainer, wok, towel) and the
  background (`probes/b4_og_view.py`). The pipeline itself only writes the file.
- **Alignment, by eye in 3 views:** rice cooker, rack, strainer and the cloth by the tap land about where they are in the video. Not measured in cm.
- **Fit of the splat to the cleaned frames:** median PSNR 24.3 dB, range 18.6-30.1, on 63 of the 315 training frames
  (`probes/b4_render_bg.py`). These are *training* views of *inpainted* frames: it is neither novel-view quality nor agreement with the real kitchen.
- **Faults seen:**
  - At the sink, where the stack stood, the inpainting invented surfaces, and they differ between frames (a tilted white grid in frames 0 and 44,
    a dark flat panel in frame 88). What is really under the rack is never seen, so this area is not a reconstruction.
  - The cupboard door moves in the clip and the splat assumes a still scene: it is smeared in frame 222. One slipper also stays in the floor (frame 300).
  - The spatula was not masked, so it floats in the background. The mug was removed from the background but is not an object in the scene; the bowl of oranges came back as a red blob.
  - The wok leaves the stack: 18.7 cm between the stage-12 and stage-14 poses. The strainer moves 6.7 cm.
- **Not usable as-is for manipulation:** the background is a picture (`visual_only`), so a robot can't touch the counter or sink; the objects rest on a flat
  floor plane. No robot rollout was run in this scene.
- **What it took:** pyarrow 26.0.1 -> 21.0.0 in the `void` env (needs NumPy 2, env has 1.26.4; attempt 1 died there); person masks from SAM 3
  (the stock prompt leaves people in); a fixed object list, because the model on frame 0 named only a pan and a mug.

_History before this run:_

**(Heading before the run: not run, setup in progress.)**

**Update and correction, Dec 11 (the text below this block is from Dec 9):**
- **Correction: Isaac Sim was never the blocker.** Isaac Sim 5.1.0, OmniGibson 3.8.0 and the robot assets have been in the
  `simfoundry` env since Oct 22, and `clip_A_task` already has stage-14 output. The Dec 9 entry did not check the env.
- **The download limit is lifted** (Dec 11). Downloading: CogVideoX-Fun-V1.5-5b-InP (21.1 GB) and the VOID weights (22.3 GB).
  Installing: `void`, `nerfstudio_simfoundry` and `3dgrut` envs.
- **No paid API.** Step 1 asked for `gemini-3-pro-image`, which the local-Qwen switch never catches. It now uses Qwen3-VL-8B
  (SimFoundry local commit `8e83379`). The long Gemini prompt gives an empty list with Qwen, so it uses the short fixed
  prompt of `probes/g_object_list.py`, unchanged.
- **Step 1 test** (15 frames of `clip_A_task` at 672x384, keyframe 7 chosen by eye because it shows the counter; GPU 91 s, peak 6.3 GB): Qwen named 3 objects;
  SAM 3 segmented 2 (stacked bowls, green coaster) and missed the electric kettle. Qwen did not list the toaster.
- **Limits already known:** the prompt excludes people, so the arm would not be removed without an added hand/arm mask. Every
  object SAM 3 misses stays in the background.
- **Still needed for a result:** the main reconstruction in splat-prep mode (400 frames), then VOID, depth, splat training.


The code **is in our checkout**: `scripts/pipeline/A_reconstruction/stages/auto_bg_reconstruction/` (7 steps: quad
masks → VOID inpainting ×2 → DA3 on the cleaned frames → seed PLY → depth-supervised splat (`splatfacto-big`,
80k iterations, ~2 h on a 24 GB card per its README) → align to the OmniGibson world → OmniGibson scene assets).
It cannot run under this week's approvals:
- **VOID inpainting** uses `CogVideoX-Fun-V1.5-5b-InP` (`scripts/cfg/auto_bg.yaml`), a 5-billion-parameter video model,
  plus a VOID transformer checkpoint; `deps/void-model` is not present. Over 2 GB: not approved.
- **Required input** `Data/<scene>/s14_og/reconstructed_og_scene.json` comes from stage 14 (OmniGibson, Isaac Sim, which
  needs its EULA): not approved. The splat is aligned to that world (step 6).
- Splat training needs a new `nerfstudio_simfoundry` env (torch 2.1.2 cu121, gsplat 1.4.0 compiled, nerfstudio 1.1.5
  with a patch). Not built.
- Export: step 5 writes a Gaussian-splat `.ply`; steps 6–7 load it into OmniGibson. **No mesh export**, so MuJoCo would
  need our own composite even if it ran.
- Not run: the PSNR / SSIM comparison with our depth mesh. Open question for Mellon: approve the CogVideoX + VOID weights
  and an Isaac Sim EULA, or train a splat on the raw frames (no inpainting) as a reduced test?

## A4. Friction and mass from a VLM: rules (fixed 2026-12-08 23:05, before any answer)
- Model: Qwen3-VL-8B through SimFoundry's local wrapper (`_qwen3vl_generate`, greedy decoding), $0.
- Input per object: a crop of stage 5's frame around the object's stage-5 mask (`s5_scene/removal_mask/iter_k.png`
  box, grown 20% per side) and its label. One call per object. Prompt (`probes/a4_qwen_physics.py`, verbatim):
  > This image is a crop around one object, labelled "{name}". Estimate its physical properties for a physics
  > simulator: what it is mostly made of, the sliding friction coefficient between its surface and the rubber finger
  > pads of a robot gripper, and its mass in kilograms. Give one number for each, not a range. Answer only as JSON:
  > {"material": string, "sliding_friction": number, "mass_kg": number, "reason": string}
- Unparsable answers are recorded with `parsed: false` and keep the defaults.
- Applied to the moved object: `--object-friction` (priority 1, as A3) and `--object-mass` (inertia scaled with it).
  Replays: demo-calibrated PennPAL (stereo + snap, `--scale grasp`) and the best no-demo scene (robot-referenced
  stereo, s = 1), 20 / 30 / 40 N, plain and assist, `--mount-roll 45`; defaults = SimFoundry's mass and friction 1.0.

### A4 results: PennPAL (`runs/a4/`, code `527e81c` + `492c1f3`)
Qwen's answers (verbatim values; crops in `runs/a4/PennPAL/`):

| object | material | sliding friction | mass | SimFoundry default (scene) |
|---|---|---|---|---|
| roll of tape (moved) | rubber | **1.2** | **0.05 kg** | friction 1.0 (pads 1.0 win the max); 0.106 kg, 0.078 kg after the demo scale |
| plate (container) | ceramic | 0.4 | 0.3 kg | not applied (the rule changes the moved object only) |

Reason given for the tape: "black … adhesive tape, commonly made of rubber …; rubber on rubber is typically around 1.0
to 1.5 … a standard roll of duct tape weighs approximately 50 grams". The real tape is masking/duct tape, so "rubber"
describes the adhesive side at best; 0.05 kg is plausible for a partly used roll. Both values are unchecked.

Replays (§4b jaw, gravcomp, binary grip, `--mount-roll 45`; defaults = the A1 re-runs at the same settings):

| scene | 20 / 30 / 40 N, plain: defaults → **VLM values** | with assist: defaults → VLM |
|---|---|---|
| demo-calibrated stereo + snap (s = 0.90) | S S S → **S . S** | S S S → S S S |
| robot-referenced stereo, s = 1 (best no-demo scene, A2) | . . . → **. . .** (lift 0.2–0.3 cm both) | S S S → S S S |

The one new failure (30 N) is not a grip failure: the tape is lifted 11.3 cm and carried, but after release the lighter
tape (0.05 vs 0.078 kg; peak speed 1.03 vs 0.35 m/s) ends up standing on its edge against the plate's rim with a pad
still in its hole, centre 5 cm up, so it fails the centre-inside test (video `videos/a4_PennPAL_vlm_PJ30_tape_on_rim.mp4`).
**Reading:** the VLM's friction (1.2) and mass do not rescue the no-demo scene: with the tape 3 cm off along the
closing axis the pads still do not get around it (A3). Friction and mass are not what breaks this replay.

### A4 results: A5 episodes (Qwen 10–15 s per scene, whole-card peak ≈ 17.6 GB, no other user)
Every answer is plastic (one paper cup), μ 0.4–0.5, 0.02–0.15 kg (`data/a4/a5_*.json`). **The same PennPAL tape
got a different answer from the A5 reconstruction's crop: plastic, μ 0.5, 0.05 kg (vs rubber, μ 1.2 from the
`droid_PennPAL2` crop).** So the answer depends on the crop.

Replays with the moved object's VLM values, by-eye bodies, 40 N, roll 45, in the demo-calibrated scene (c5) and the
best no-demo scene (stereo + snap, lowest median distance in §A5), on the 6 episodes where they ran:
**0 of 24 with VLM values, 0 of 24 with defaults**. Lift heights are within 0.4 cm of the defaults except where the
lighter object moves differently in the settle before the replay. That moves its grasp distance (AUTOLab 12:46:55
stereo 7.5 → 19.7 cm, GuptaLab 11:02:38 demo 5.0 → 12.1 cm). Friction and mass do not change any A5 outcome.

## B2. VLM-chosen colliders: rules (fixed 2026-12-08 23:08, before any answer)
- Qwen3-VL-8B, greedy, one call per object with: the photo crop (stage-5 mask box + 20%), a render of the visual mesh
  (left: 30° above; right: straight down; `b2_collider_choice.py`) and the label. Menu and prompt: see the script;
  the answer is one of solid / open_container_up / open_container_down / ring / thin_plate / several_parts.
- Colliders (`f5_proxies.py --choices`, fitted to the visual mesh): solid → convex hull; open container → open tray
  with the open side forced up or down (down = mirrored: solid slab at the top); ring → 12 convex hulls in angular
  sectors about the smallest box axis; thin plate → the oriented box; several parts → SimFoundry's CoACD hulls (stage
  11: threshold 0.05, ≤ 32). Invalid answers keep the default.
- **Baseline = the current pipeline default** (one convex hull per object, open tray for geometric containers), rerun
  through the same driver (`b2_rerun_colliders.sh` with an empty choice file) so only step 4 differs. Check: EPIC 1096
  seed 0 baseline reproduces B3 seed 0 exactly (IoU 0.448 / 0.442, overlap 1.8 mm, 0 moved).
- Measures: collider extent past the visual surface (mean / max mm), deepest overlap at start, objects moving > 2 cm,
  reference IoU after the settle; PennPAL replay success.

### B2 results (done: EPIC 1096 seeds 0–2, clip B, PennPAL). Code `150661e`
**Qwen's choices** (one greedy call per object; 18 s / 17 s / 9 s, whole-card peak 17.6–17.8 GB, no other user):

| scene | strainer | pan | dish rack | rice cooker | trash bag |
|---|---|---|---|---|---|
| EPIC 1096 seed 0 | open up | **open down** | open up | open up | open up |
| EPIC 1096 seed 1 | open up | **open down** | open up | open up | solid |
| EPIC 1096 seed 2 | open up | **open down** | open up | open up | open up |

PennPAL: plate → **thin_plate**, roll of tape → **ring**. Reasons quoted in `data/b2_choices_*.json`. "pan … upside down,
covering the wok" (seed 0) is how the reconstruction posed it, not the real scene (an upright wok). "Rice cooker: open
top" is wrong (it has a lid). Over the three seeds only the trash bag changes (seed 1: solid). Clip B: lid → thin_plate, plates →
thin_plate, gas stove → solid (GPU 11 s and 9 s, whole-card peaks 17.8 / 17.7 GB, no other user).

**EPIC 1096** (start = after the placement search; settle 2 s; IoU vs the 5 reference masks, as in B3):

| | seed 0: rule | seed 0: **VLM** | seed 1: rule | seed 1: **VLM** | seed 2: rule | seed 2: **VLM** |
|---|---|---|---|---|---|---|
| mean IoU at start / after settle | 0.448 / 0.442 | 0.408 / 0.404 | 0.407 / 0.248 | 0.378 / 0.342 | 0.430 / 0.381 | 0.424 / 0.431 |
| per object after settle: colander, wok, rack, cooker | .636 .502 .226 .846 | .436 .494 .239 .849 | .037 .061 .207 .936 | .515 .001 .246 .949 | .235 .645 .351 .675 | .250 .674 .466 .767 |
| deepest overlap at start | 1.8 mm | 1.3 mm | 0.0 mm | 0.2 mm | 0.0 mm | 0.7 mm |
| objects moved > 2 cm | 0 of 5 | 0 of 5 | 2 of 5 | 3 of 5 | 1 of 5 | 1 of 5 |
| collider past the visual surface, mean mm: strainer / pan / rack / cooker / bag | 46 / 3 / 28 / 2 / 1 | 46 / 26 / 28 / 17 / 8 | 10 / 2 / 7 / 2 / 1 | 33 / 18 / 22 / 17 / 1 | 12 / 3 / 24 / 2 / 1 | 33 / 25 / 24 / 19 / 10 |
| same, max mm | 141 / 28 / 149 / 20 / 4 | 141 / 81 / 149 / 71 / 29 | 48 / 10 / 56 / 20 / 4 | 96 / 54 / 80 / 73 / 4 | 62 / 23 / 99 / 22 / 6 | 85 / 83 / 99 / 73 / 32 |

Clip B (no reference masks, so no IoU): rule vs VLM, deepest overlap 1.3 → 0.0 mm, moved 1 → 0 of 3; collider
past the visual surface (mean / max mm) lid 0.7 / 2.9 → 1.2 / 7.3, plates 0.6 / 4.8 → 6.9 / 43.2, stove 13.9 / 28.5 →
15.0 / 27.7.

- The default rule already makes open trays where the mesh has a cavity (seed 0: strainer and rack), so on seed 0 the
  VLM changes only the pan, cooker and bag. The tray is built from the object's box, so it sits **up to 7–8 cm outside
  the visual mesh** on round objects (the pan, cooker); a convex hull sits within 2–3 cm.
- Mean IoU change, VLM − rule, seeds 0 / 1 / 2: at the start −0.040 / −0.029 / −0.006; after the settle **−0.038 /
  +0.094 / +0.050** (mean +0.035). Objects moved: 0 / +1 / 0. The after-settle gain comes from objects staying put
  (seed 1 colander 0.037 → 0.515; seed 2 rack, cooker), at the price of worse starting fits and one object sliding
  off (seed 1 wok 0.061 → 0.001). Three seeds, one negative: a small, inconsistent gain, not established.

**PennPAL replays** (§4b jaw, roll 45, plain at 20 / 30 / 40 N; with assist the same three). Three collider sets for the
same two objects: CoACD hulls (what A1–A5 use; plate 22 parts, tape 20), the default rule (plate → 5-box tray, tape →
one convex hull) and the VLM's (plate → one thin box, tape → 12-sector ring):

| scene | CoACD (A1–A5) | default rule | **VLM choices** |
|---|---|---|---|
| demo-calibrated stereo, `--scale grasp` | SSS / SSS | ... / ... | **SSS / SSS** |
| robot-referenced stereo, s = 1 | ... / SSS | ... / ... | **... / SSS** |

Collider past the visual surface (mean / max mm): CoACD plate 1.8 / 6.3, tape 2.1 / 9.8; rule tray 13.5 / 50.4, tape
hull 3.9 / 36.8; VLM thin box 14.1 / 50.5, ring 1.6 / 10.2.
- **The single hull fails 12 of 12, even with assist.** It fills the tape's hole. In the demo one finger goes down into
  that hole, so in sim it lands on the hull and shoves the tape 13 cm aside before the grasp (7.4 cm from the grip site
  at the grasp step). Both pads never touch together, so the assist never engages either
  (`videos/b2_PennPAL_single_hull_tape_pushed.mp4`).
- The VLM's ring restores what the CoACD hulls already do: the same results in both scenes. The thin-box plate is fine
  as a target (the tape's centre lands within its box).
- To support the replay check, the container's box now includes box colliders as well as meshes
  (`d1_droid_replay.py`). Regression: the CoACD PennPAL replay at 30 N is unchanged in every field.

## B1. Seed spread by stage: **done**
Patch to SimFoundry (local `be61fc8`): `s6_upsample.seed`, `s7_mesh.seed`, `s8_pose.seed`, each defaulting to the
global `seed`. **Two findings while patching:**
- **Stage 7 was never seeded.** Last week's §6i said Hunyuan "already used the global seed"; it did not. Every stage-7
  log shows `Forwarding generation kwargs to the backend: {'seed': 1}` followed by `WARNING: Hunyuan accepts neither
  shape nor texture argument(s) ['seed'] - dropped`. The shape latents came from torch's global RNG, which nothing
  seeded. Hunyuan's `generate_shape` now takes `seed` and builds a seeded generator.
- **Stage 8's seed reached only the first object.** With FoundationPose on (the default), stage 8 calls
  `set_seed(0)` inside the per-object loop, which re-seeds numpy to 0. Last week's `np.random.seed(cfg.seed)` therefore
  only affected the first object's restarts. Now `set_seed(s8_pose.seed)`.
Design (`probes/b1_stage_seeds.sh`, `19257c2`): same stage-5 output and overrides as §6h–6i; base (all 0), a repeat of
stages 7–12 at 0, then stage 6, 7 or 8 at seeds 1 and 2 with the others at 0. Queued after A5 on the GPU.

**Measurement rule (fixed Dec 9, 05:20, before any B1 result was read).** Each variant goes through `g_pipeline.sh`
**without the multi-view fit** (that fit re-places objects and would hide stage 8's spread), with the same
environment masks, reference masks and body mapping as B2/B3 (`runs/b1/eval_queue.sh`). Per object vs base
(`probes/b1_compare.py`, matched by stage-5 iteration): Chamfer (mm, world-space visual meshes, shape + pose),
largest oriented-box extent change (%), stage-8 position (cm) and rotation (°) change. Per scene: reference IoU at
start / after settle, objects moved > 2 cm, own-mask score (`g_select.py`, SimFoundry's own stage-5 masks).
Reading: a stage "makes runs differ" if its seed-1/2 variants differ from base by more than rep78 (the repeat at
seed 0) does.

**Results** (`runs/b1/compare.json`, `data/b1/`; code `50951bd` + this commit; all 8 variants rc = 0). Five objects per
variant (strainer, pan, dish rack, rice cooker, trash bag = stage-5 iterations 0, 1, 2, 5, 6); every object was
present in every variant. Box = largest change of a sorted oriented-box extent vs base; Chamfer and pose are world
space after stage 8.

| Variant | What changed | Chamfer vs base, mm (strainer / pan / rack / cooker / bag) | Box change > 2.4 %¹ | Max box change | IoU start → after settle | Moved > 2 cm | Own-mask score |
|---|---|---|---|---|---|---|---|
| base | – | – | – | – | 0.255 → 0.201 | 2 of 5 | 0.336 |
| rep78 | nothing (7–12 again at 0) | 45.3 / 2.0 / 6.2 / 3.2 / 0.8 | – | 2.4 % | 0.314 → 0.301 | 0 of 5 | 0.371 |
| s8_1 | stage 8 seed 1 | 8.7 / 2.0 / 6.6 / 3.8 / 0.8 | 0 of 5 | 2.0 % | 0.197 → 0.209 | 2 of 5 | 0.301 |
| s8_2 | stage 8 seed 2 | 5.7 / 1.9 / 6.7 / 3.4 / 0.9 | 0 of 5 | 1.8 % | 0.279 → 0.210 | 1 of 5 | 0.320 |
| s7_1 | stage 7 seed 1 | 83.1 / 45.6 / 12.9 / 10.0 / 4.1 | 4 of 5 | 30.5 % | 0.303 → 0.312 | 1 of 5 | 0.439 |
| s7_2 | stage 7 seed 2 | 26.7 / 29.7 / 68.2 / 3.9 / 1.5 | 4 of 5 | 21.8 % | 0.348 → 0.339 | 2 of 5 | 0.396 |
| s6_1 | stage 6 seed 1 (7–8 rerun on it) | 117.4 / 11.4 / 35.6 / 4.1 / 8.5 | 5 of 5 | 59.1 % | 0.380 → 0.262 | 2 of 5 | 0.406 |
| s6_2 | stage 6 seed 2 (7–8 rerun on it) | 131.3 / 25.3 / 41.6 / 5.0 / 5.3 | 5 of 5 | 57.7 % | 0.422 → 0.355 | 2 of 5 | 0.426 |

¹ 2.4 % = the largest box change on the seed-0 repeat. Per-object position/rotation changes are in `compare.json`.

**Reading (by the rule fixed above).**
- **Stage 7 (Hunyuan shape) and stage 6 (FLUX upsample) make runs differ.** Their seed-1/2 variants change object
  size on 4–5 of 5 objects, by up to 30 % (stage 7) and 59 % (stage 6, strainer and trash bag), against at most 2.4 %
  on the repeat. Stage 6 variants include stage 7–8 reruns on the new images, so they measure stage 6 plus what it
  feeds.
- **Stage 8's seed does not.** s8_1/s8_2 stay within the repeat on box size (0 of 5) and on Chamfer for 4 of 5
  objects (rack and cooker are 0.2–0.6 mm above the repeat).
- **But stage 8 is not repeatable at a fixed seed.** The repeat at seed 0 placed the strainer 9.2 cm away and
  rotated 126° (Chamfer 45 mm); the other four objects repeated within 6 mm / 2.5°. The stage-7 shape files are
  bit-identical between base and the repeat (`iter_*_shape.obj` md5 equal for all 5), so the difference enters at
  stage 8 or later. The cause was not checked (FoundationPose on the GPU is the candidate; not verified).
  Rotation changes are therefore not used for the reading: the repeat alone reaches 126°.
- **Scene scores move as much on the repeat as between seeds.** IoU after settle ranges 0.201–0.355 over the 8 runs,
  and the repeat alone moves it by +0.10; own-mask score ranges 0.30–0.44 and the repeat moves it by +0.035.
  Picking "the best seed" by either score is within this noise; one repeat is one sample of it.

**Compute.** GPU, one job at a time under the lock: stage 6 ≈ 480 s (peak 4.3 GB), stage 7 ≈ 340 s (peak 18.4–18.7 GB),
stage 8 ≈ 75–97 s (peak 5.7–6.1 GB), stage 11 ≈ 265 s (peak 3.1 GB); wall 04:29–06:17 for all 8. Peaks are whole-card
`nvidia-smi` samples (start 295–409 MiB, nobody else on the card). Evaluation on CPU (`g_pipeline.sh` 1–2 min each;
`b1_compare.py` < 1 min).

## B3. Collider-based overlap check in the several-frame fit: **done**
**Problem.** Last week's multi-view fit (§8) kept objects apart using the visual meshes, while physics collides with
convex hulls / open trays. Seed 0 started with a 53 mm overlap, because the upside-down colander's hull is much fatter
than the colander. The collider version was written last week but its 3-seed run was stopped.
**What ran.** `g_pipeline.sh` with `MV_MASKS=runs/w1-masks-c1096s0` on the same three SimFoundry scenes
(`c1096_seed0/1/2`); `w2_multiview_fit.py` now scores overlap as the share of collider-surface points inside another
object's collider (the colliders f5_proxies builds). Code `b9dcad5`; CPU only: 17 / 19 / 31 min wall per seed (file times), almost all in the fit, which used ~24 of 30 cores under
`nice` (numpy threads, not capped; later jobs set `OMP_NUM_THREADS`).
Runs `runs/b3-mvcol-seed{0,1,2}`; data `data/b3/`.

| EPIC 1096, seeds 0 / 1 / 2 | last week: overlap on visual meshes (§8) | **this week: overlap on colliders** |
|---|---|---|
| deepest object overlap at start (MuJoCo) | 53.3 / 2.5 / 6.6 mm | **1.8 / 0.0 / 0.0 mm** |
| moved > 2 cm during the settle | 3 / 3 / 2 of 5 | **0 / 2 / 1 of 5** |
| reference IoU, input frame, start | 0.560 / 0.602 / 0.589 | 0.448 / 0.407 / 0.430 |
| reference IoU, input frame, after settle | **0.545 / 0.316 / 0.331** | 0.442 / 0.248 / 0.381 |
| held-out IoU (frames 1, 5), before settle | 0.528 / 0.512 / 0.564 | 0.533 / 0.533 / 0.563 |

Per object after the settle (colander / wok / rack / rice cooker): seed 0 0.636 / 0.502 / 0.226 / 0.846;
seed 1 0.037 / 0.061 / 0.207 / 0.936; seed 2 0.235 / 0.645 / 0.351 / 0.675.

**Check.** B3 ran while A1 rendered on the CPU (last week parallel EGL renders once gave a wrong IoU). Seeds 0 and 1
were re-run serially through B2's baseline driver (steps 4–6, same colliders): identical to 3 decimals.

**Reading.** Checking overlap on the colliders does what it was meant to: starting overlaps are gone and fewer objects
move (3 of 15 vs 8 of 15). But the scenes match the input frame less well, at the start (mean 0.428 vs 0.584) and after
the settle (mean 0.357 vs 0.397). To keep the fat hulls apart the fit has to move objects away from where the images put
them. The held-out views are unchanged (mean 0.543 vs 0.535). So the cost of the physically cleaner start is about
0.04 reference IoU after the settle; better-fitting colliders (B2) are the way to get both.

## Cost and compute
- GPU per item (`probes/gpu_summary.py`, every `gpu_jobs.tsv` / `stages.tsv` written since Dec 8, 22:00; peak = whole-card
  `nvidia-smi` sample while our job held the lock; time includes waits for our own lock, e.g. ~2 h of the PennPAL
  reconstruction).

| item | GPU jobs | GPU time | whole-card peak |
|---|---|---|---|
| A1 | 2 | 2 min | 6,339 MiB |
| A2 | 2 | 1 min | 11,033 MiB |
| A4 | 9 | 2 min | 20,569 MiB |
| A5 chain | 21 | 4 min | 11,152 MiB |
| A5 recon | 86 | 176 min | 23,891 MiB |
| B1 | 41 | 106 min | 18,653 MiB |
| B2V2 | 5 | 1 min | 17,789 MiB |
| B5 | 40 | 86 min | 20,905 MiB |
| **total** | | **6.3 h** | |

- Paid API: $0 (`SPEND_CAP=0`; Qwen3-VL local). Downloads: 7 DROID episodes, 103 MB total (HTTPS); Restormer weights 104 MB.
- **GPU etiquette slip (Dec 9, 00:01–00:04), fixed.** Each job checked for other users before queueing for our GPU lock,
  then could wait up to an hour for the lock and start without checking again. Three of our jobs started next to
  another user's process (gchou, ~3 GB): A2's DA3 run (stopped after 29 s, peak 3.3 GB whole card), A4's Qwen run
  (**finished** before it could be stopped: 44 s, whole-card peak 20.6 GB including gchou's 3.2 GB; its output is the
  A4 result, and greedy decoding makes a re-run identical) and one B2 Qwen call (stopped within seconds, re-queued).
  Killing the old jobs left their memory sampler (`nvidia-smi`) orphaned; it had inherited the lock's file descriptor
  and **held our GPU lock for ~1 h**, so the card sat idle for us from 00:06 to 00:48 while it was free. Found and
  killed at 01:04; the new wrappers close the lock descriptor for the sampler. Fix `a065ead` / `6b8b316`: every GPU step now re-checks after taking the lock (`gpu_job.sh`,
  `gpu_locked.sh`, `a_recon_stages.sh`), and memory and time are sampled only while the lock is held.

## C. Grasping groundwork (done early, while the GPU was held by another user)
- **CLAUDE.md:** the "cut until winter" line now says grasp retargeting from the video's hand pose is in scope from
  2026-12-08; the rest of the contact stack stays cut.
- **Inventory** (2026-12-09 02:10): no hand-pose model is installed. Checked every Python env (`ie`, `simfoundry`,
  `any6d`, `da3`, `hunyuan`) for `hamer`, `wilor`, `mediapipe`, `smplx`, `manopth`, `mano`, `frankmocap`, and the
  disk (`~` to depth 4 for *hamer* / *wilor* / MANO_RIGHT*; `/` to depth 3 for *hamer*): none.
- **Installing one is blocked:** HaMeR and WiLoR both need the MANO hand model (`MANO_RIGHT.pkl`), which is distributed
  only after registration and accepting its license at mano.is.tue.mpg.de. Not approved this week.
- Not run: hand detection per frame and the derived grasp on EPIC 1096.

## Not run / Blocked
- **B4:** one clip, one run. Alignment judged by eye, no held-out views, no robot rollout in the scene.
- **RealVDeblur:** ran Dec 18 (the 11.36 GB text encoder is not loaded; 6.4 GB). Scene variant: one run.
- **Hand pose (C): blocked.** HaMeR / WiLoR need MANO (registration + license). Hand detection and the derived grasp
  on EPIC 1096: not run.
- **A5 CLVR:** no scene (SimFoundry stage 3 "tilted floor" −0.19), so all its conditions count as not run.
- **A5 PennPAL stereo conditions (c3–c5):** SAM 3 found no "masking tape" on frame 0; not run under the rules.
- **A1 on the A5 episodes:** arm and gripper alignment was measured only on PennPAL (A5 episode 1) and RAIL, not on the other 7.
- **B1:** one repeat at seed 0, so repeat noise is one sample. Why stage 8 is not repeatable was not checked.
- **B5:** one run per variant, no repeats.
- **A4:** mass was set from the VLM but not checked against any measured mass (no ground truth for DROID objects).

## Open questions
1. **Monocular depth without a robot in view.** DA3's scene is 1.11–2.05× too far, a different factor per episode,
   and not from the focal length. On DROID the robot gives a reference; on EPIC nothing in the frame does. What
   reference do we use for EPIC (a known object size, the counter height, the hand)?
2. **Cap the snap's scale.** The per-object ICP with free scale mis-sized 5 of 6 stereo episodes' objects (×0.67 to
   ×2.6). A cap (e.g. ±20 %) or a fixed scale from the mask extent is the obvious next fix; not tried this week, so
   that it would not be tuned on these results.
3. **Body mapping.** The string rule (instruction noun vs scene label) failed 4 of 7. Match by synonyms, by the VLM, or
   by SAM 3 mask overlap with each body?
4. **Stage 8 at a fixed seed.** The strainer moved 9 cm / 126° on an identical re-run. FoundationPose on the GPU is the
   candidate; needs a repeat with deterministic CUDA settings.
5. **RAIL's 5.5 cm arm offset.** FR3 modelled as a Panda, or a calibration error? Matters for any FR3 episode.
6. **Placement after the grasp.** In the two closest A5 runs the grasp works with assist but the release lands outside
   the target, because the container was mis-sized.
