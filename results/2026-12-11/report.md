# DROID baseline and Mellon's Dec 4 items (Mellon meeting Fri Dec 11, 11 AM)

Status: **in progress** (started 2026-12-08 22:07). Updated as items finish; anything not yet run is under "Not run".
- Repo: `data-engine-SOL`, branch `nov-recon-molmo-goalscript`. Last week: `results/2026-12-04/report.md`.
- Machine at start (2026-12-08 22:07): RTX 4090 24 GB, driver 580.95.05; **another user on the card** (3 python
  processes, 16,956 MiB, 100% util). Disk 147 GB free (`df -h /`, 92% used).

## Status

| # | Item | Status | Headline | Where |
|---|---|---|---|---|
| A1 | Gripper vs video, every step | not started | | §A1 |
| A2 | Depth error vs robot ground truth | not started | | §A2 |
| A3 | Placement tolerance, friction | not started | | §A3 |
| A4 | Friction and mass from a VLM | not started | | §A4 |
| A5 | DROID baseline (~8 episodes) | selection rule fixed | | §A5 |
| B1 | Seed spread by stage | not started | | §B1 |
| B2 | VLM-chosen colliders | not started | | §B2 |
| B3 | Collider overlap in multi-view fit | not started | | §B3 |
| B4 | SimFoundry background stage | not started | | §B4 |
| B5 | Motion blur | not started | | §B5 |
| C | Grasp from hand pose | not started | | §C |

## A1. Is the robot where the video says? (partial: real-gripper masks wait for the GPU)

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

**2. By eye, before measuring** (`runs/a1-gripper/test_full/crops.jpg`; PennPAL steps 20, 45, 57, 70, 100; rolls −45,
0, +45, +90° about the hand z axis): at step 20 the real fingers are seen edge-on (narrow silhouette); θ = +45° renders
it narrow, θ = 0 (current) wide. At steps 57 and 100 the θ = +45° outline follows the real gripper body. **Not a
measurement**; the per-step IoU / tip / angle numbers come from the SAM 3 masks (GPU, queued).

**Prepared, waiting for the GPU:** roll sweep −90…+90° in 5° steps rendered for every step of PennPAL and RAIL (CPU,
`a1_render_gripper.py`); `a1_sam3_gripper.py` ("robot gripper", "robot arm"; instance picked by overlap with the sim
robot dilated 40 px); `a1_measure.py` (definitions in its docstring, fixed before any mask exists).

## A2. Depth (partial)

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

**Not yet run (GPU):** SimFoundry's monocular depth on frame 0 + an arm-visible frame together; stereo for the A5
episodes; the monocular robot-referenced scene.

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

## B5. Motion blur (partial)

**Sharpness** (`probes/b5_sharpness.py`, CPU; rule fixed before scoring: variance of the Laplacian on the grayscale
frame at 960×540; "near" = ±25 frames = ±0.5 s). Clip B's chosen frame (`frame_0460.png` = frame 459 of `scene.mp4`,
checked by pixel difference 0.0) scores **61.3**, rank **2,002 of 2,300** (clip median 252). The sharpest frame within
±0.5 s is **frame 434** (score 522, **8.5×**). It is at the window's edge, and the camera has turned: it shares the
plates, bin, washing-up bottle and part of the hob with the chosen frame, and adds the sink. `g_clip.sh` on it needs
the GPU (queued). Figures: `runs/b5-sharpness/sharpness.png`, `chosen_vs_candidate.jpg`.
