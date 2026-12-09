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
