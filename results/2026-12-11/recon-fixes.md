# Reconstruction fixes (added Dec 9, after the main report)

Three changes to the reconstruction method, requested on Dec 9 after the A5 baseline (0 of 8). None of them uses the
demo trajectory, the robot's recorded pose, or any value chosen by looking at replay results. The robot is used only
to **measure** the depth error afterwards, as in A2. DROID replays test reconstruction only: no grasp retargeting, no
demo-anchored placement.

## Rules (fixed Dec 9, before any code for them was written or any result was seen)

**F1. Snap without a free scale.** In `d2c_stereo_spec.py` each object is first rescaled about the camera centre so its
median depth matches stereo (`s0`). Under a pinhole camera that keeps its image exactly where it was, so `s0` is the
only scale consistent with both the stage-5 mask and the stereo depth. The ICP's extra free scale is what produced
×2.6 objects from < 300 points. New option `--snap-scale depth`: scale = `s0`, ICP fits translation only. There is no
tuned constant. The old behaviour stays as `--snap-scale free` (the default, so old runs reproduce).

**F2. Automatic body mapping by masks, not labels.** For each instruction noun (X = moved object, Y = container):
SAM 3 (confidence ≥ 0.3, as in A5) on the scene's stage-5 frame (`s5_scene/source_padded_resized.png`, the same pixel
grid as its masks); the highest-scoring instance; IoU with every scene body's stage-5 mask
(`s5_scene/removal_mask/<iter>.png`); X = the body with the highest IoU, then Y = the highest among the rest. A noun
whose best IoU is < 0.1, or that SAM 3 does not find, falls back to the A5 string rule. Neither → "no body". Scored
against the by-eye map (`runs/a5-select/eye_map.json`, 7 episodes) for agreement, and used for every condition.

**F3. Monocular scale from a known-size prior (no robot, so it also works on EPIC).** For every object in the mono
scene: the same crop as A4 (stage-5 mask box + 20 %), and one local Qwen3-VL-8B call (greedy) with the fixed prompt:

> This image is a crop around one object, labelled "{name}". How long is its longest side (or its diameter, if it is
> round), in centimetres? Give one number for a typical object of this kind as it looks here, not a range. Answer only
> as JSON: {"longest_cm": number, "reason": string}

per-object scale = prior longest / the reconstructed object's longest oriented-box extent (`obb_extents`, mono scene).
Scene scale `s_prior` = the median over objects with a parsed answer (unparsed answers recorded, not dropped). It is
applied like c2's robot-referenced scale (`--scale s_prior`).
Measured against the robot: `s_prior / s_robot` (1 = as good as the robot reference), per episode.

**Conditions** (§4b gripper as in A5: 40 N per pad, `--arm-gravcomp`, binary grip, `--mount-roll 45`, plain and
`--assist weld`):

| | scene | new? |
|---|---|---|
| c1 | mono, s = 1 | as A5 |
| c3 | stereo + snap (free scale) | as A5 |
| **c7** | **mono × s_prior (F3)** | new, no robot, no demo |
| **c8** | **stereo + snap, depth scale only (F1)** | new, no robot, no demo |
| c2, c4 | robot-referenced (as A5) | measuring stick, not a method |

Each table is run twice: bodies from **F2** (the automatic method), and bodies **by eye** (to separate mapping from
reconstruction). Success, failure modes and the grip-site-to-object distance at the grasp are defined as in A5. Every
episode counts in every denominator.

**Held-out episodes.** The 5 candidates that the A5 selection reached after its list was full (never viewed), in
list order: IPRL 2023-09-22 23:43:29, REAL 2023-04-17 14:48:04, CLVR 2023-05-15 22:53:34, ILIAD 2023-06-11 15:55:24,
CLVR 2023-05-18 19:17:56. The A5 step-7 frame check is applied as written; the first 3 that pass are downloaded (keeping
the total at 10 of the 10 approved) and run through the same reconstruction and the conditions above, with no change
after the A5 results. With no by-eye map for them, F2 is checked on their frame 0 by eye after their replays, and
recorded.

**GPU:** every GPU step checks `nvidia-smi` for other users right before it starts (`gpu_locked.sh`, re-checked after
the lock is taken); CPU work continues while anyone else is on the card.

## Results on the 7 A5 episodes with a scene (run Dec 9, 15:13–15:20; code `a6193b3`)

Runs `runs/fix/<episode>/` (F2, F3 outputs), `runs/fix-auto/`, `runs/fix-eye/`; tables `runs/fix/table_{auto,eye}.{md,json}`
(`probes/a5_table.py --conds …`). GPU: F2 9–10 s per episode (whole-card peak 4.5–6.4 GB), F3 9–18 s (17.6 GB), each
behind `gpu_locked.sh`, nobody else on the card. Replays on CPU. **Success: 0 of 8 in every condition, plain and with
assist, with both body mappings.**

**F2, body mapping.** Agrees with the by-eye map on **6 of 7** episodes (the A5 string rule: 3 of 7). On PennPAL, SAM 3
finds no "masking tape" in the stage-5 frame (as in A5's stereo masks), so F2 falls back to the string rule and takes
the 4 cm tape scrap (o2) instead of the roll (o4). The auto and by-eye tables are identical on the other 6.

**F1 and F3, by eye bodies** (median grip-site-to-object distance at the grasp, plain, over replays whose scene did not
break; "broke" = an object moved > 5 cm in the settle):

| | c1 mono | **c7 mono × s_prior (F3)** | c3 stereo + snap | **c8 stereo + snap, depth scale (F1)** | c2 mono robot-ref | c4 stereo robot-ref |
|---|---|---|---|---|---|---|
| median distance | 18.6 cm (n = 6) | **18.9 cm** (6) | 6.8 cm (4) | **6.6 cm** (5) | 10.5 cm (5) | 6.7 cm (4) |
| scenes broken in the settle | 1 | 1 | 2 | **1** | 2 | 2 |
| success | 0 of 8 | 0 of 8 | 0 of 8 | 0 of 8 | 0 of 8 | 0 of 8 |

(Per-episode c1–c4 distances are identical to A5 under the same bodies. A5's report first gave 21.8 cm for the c1
median; that was a median error, corrected to 18.6 cm.)

Per episode (by eye, plain): see `runs/fix/table_eye.md`. Changes from A5 worth naming:
- **F1 kept IRIS's scene intact** (A5 stereo: the pen inflated ×2.6 and the scene broke): pen now 9.3 cm long, gripper
  4.8 cm from it, never touched. **F1 did not save ILIAD**: the 88-point pen, lifted 1.3 cm onto the table, is launched
  4.2 m in the settle (cause not checked). Elsewhere F1 changes the distance by ≤ 0.6 cm.
- **F3 did not help:** median 18.9 vs 18.6 cm. It helped where mono was already close (GuptaLab 11:02 5.6 → 3.1 cm;
  ILIAD 15.3 → 6.6) and hurt elsewhere (GuptaLab 10:59 9.2 → 19.1; AUTOLab 12:38 50.9 → 78.1).

**F3 against the robot** (`s_prior / s_robot`; 1 = as good as the robot reference): 1.26, 1.35, 1.50, 1.75, 1.85, 2.25,
2.34 (IRIS, ILIAD, PennPAL, GuptaLab 11:02, AUTOLab 12:46, AUTOLab 12:38, GuptaLab 10:59). All answers parsed
(19 of 19 objects). Typical-size answers per object are in `size_prior.json`; most episodes have only 2 objects, so
the median is of 2 numbers.

**Observation (not used to change anything): the robot and the objects disagree about the monocular scale.** Stereo
is within 0.6–15.5 % on the robot (A2), so the stereo/mono depth ratio on each object (`s0` in the snap) is a
per-object measurement of the mono error. It is 0.92–0.96 on GuptaLab 10:59's cubes, where the robot says 0.49;
0.64–0.72 on AUTOLab, where the robot says 0.53; 1.01–1.26 on ILIAD (robot 0.90). And the stereo-measured object sizes
mostly match the size priors (cubes 4.0–5.7 cm vs 2–5 cm; ILIAD mug 10.4 vs 10, pen 14.3 vs 14), so F3's priors are
not far wrong. DA3's monocular error is not one scale for the whole scene: it is larger on the arm (close to the
camera) than on the table objects. Two consequences: the robot-referenced mono scale (c2) is a poor correction for the
objects (it made GuptaLab 10:59 worse in A5, 9.2 → 29.5 cm), and `s_prior / s_robot` above overstates F3's error on
the objects.

## Held-out episodes: 0 of 2 reconstructed
Step 7 on the 5 unviewed candidates (frame sheet `runs/a5-select/frame0_sheet_heldout.jpg`): IPRL 23:43:29 rejected
(> 3 objects on the counter), REAL 14:48:04 rejected (≈ 5 items: board, 2 bolts, pen, mug), ILIAD 15:55:24 rejected
(the cup is in the sink, not on a table; full drainer), **CLVR 05-15 22:53:34 and CLVR 05-18 19:17:56 accepted**. Only
2 passed, so 2 were downloaded (24 MB; 9 of the 10 approved episodes used). **Both failed SimFoundry stage 3**
("tilted floor" −0.128 and −0.180, fixed threshold), like A5's CLVR episode (−0.19). So F1–F3 have **no held-out test**:
all three CLVR episodes we have are oblique views of a white table that stage 3 rejects. No episode was added after
the fact.

## Reading
- **F2 is a real improvement in the harness** (6 of 7 vs 3 of 7 against the by-eye map); its one miss is SAM 3 not
  finding "masking tape" at all.
- **F1 removes the worst snap failure** (IRIS no longer breaks) but does not move the median (6.8 → 6.6 cm) or any
  success. The stereo path's remaining ~5–7 cm is not object size.
- **F3 does not help on DROID** (18.6 → 18.9 cm). The priors are close to the stereo-measured sizes, but a median of 2
  objects with ±50 % priors is too noisy, and the mono error differs per object.
- **Still 0 of 8.** None of the three fixes brings any condition near the 0.5 cm tolerance; the closest no-demo scenes
  stay at 2–7 cm. What is left is in the open questions below.

## Open questions after the fixes
1. Where does the remaining 5–7 cm in the stereo scenes come from, if not size? Candidates: the object's centre from a
   one-sided point cloud (stereo sees only the front), the mesh shape, and the settle. Measurable: object centre vs
   stereo-point centroid, per object.
2. DA3's mono error differs between the arm and the table objects (above). Is it depth-dependent (nearer = more wrong)?
   That would decide whether any single scale, from a robot or a prior, can work.
3. Stage 3 rejects every CLVR view (3 of 3). Relax the tilt threshold, or let it fail and count it?

## Where the remaining stereo error comes from: rule (fixed Dec 9, before computing any of it)
For every by-eye replay of c3 / c8 / c4 (plain) whose scene did not break, at the grasp step k_g (base frame = world):
1. **Settle:** object COM after the settle (step 0) − its COM in the spec (`init_pos` + R·`inertial_pos`).
2. **Pushed before the grasp:** COM at k_g − COM at step 0.
3. **Static placement error:** spec COM − grip site at k_g, split along the camera ray / sideways / vertical
   (`a2_decompose.split`, camera = the spec's `cam2world`). 1 + 2 + 3 = the reported grip-site-to-COM distance vector.
4. **Grasp point vs COM:** the real gripper need not close at the object's COM (a cup's rim is a radius away), so
   also: distance from the grip site to the nearest point of the object's mesh at k_g (spec pose moved by 1 + 2, no
   rotation), and whether the grip site lies inside the mesh's oriented box.
5. **One-sided stereo:** per object, the stereo-point centroid vs the fitted object centre, along the ray (stereo sees
   only the front surface; the fit should put the centre behind it by about half the object's depth).
6. **Check on the yardstick:** the recorded-EE-to-grip-site offset must be constant over the episode (spread over steps);
   if it is not, the replayed gripper is not where the real one was and 3 is not a reconstruction error.
The recorded gripper pose is used only to measure, as in A2; nothing is changed in any scene.

## Where the remaining stereo error comes from: results
Scripts `probes/f_error_breakdown.py` (13 intact stereo replays, by eye; `runs/fix/error_breakdown.json`),
`probes/f_table_height.py` (`runs/fix/table_height.json`), diagnostic replays `runs/fix/diag_creep/`,
`runs/fix/diag_video/`. CPU only.

**The yardstick holds.** Recorded end-effector to sim grip site: 14.4–14.5 cm, spread 0.0 cm over every episode, so the
sim gripper is exactly where the real one was. In the image the sim matches the real scene: at the grasp step the sim
fingers are over the right object in the same place as the real gripper (`figures/fix_real_vs_sim_grasp.jpg`: AUTOLab
12:46:55 and GuptaLab 10:59:41, step 0 and the grasp step, real | sim). **The remaining error is not where the object
is in the image: it is how high the object is, and how it moves once physics starts.**

Per target object, F1 stereo scenes (cm):

| episode | total | settle: drop / slide | slide before the grasp | static (along ray / sideways / vertical) | grip site above the object's top at the grasp | box top below the measured table under the object | object height: sim / stereo-measured top above the table |
|---|---|---|---|---|---|---|---|
| GuptaLab 10:59 (cube) | 6.6 | 2.2 / 1.5 | **2.1** | 2.5 (2.0 / 1.2 / 0.8) | **1.8** | 0.9 | 3.9 / 4.1 |
| GuptaLab 11:02 (cube) | 4.3 | 2.4 / 0.9 | **2.6** | 1.8 (0.5 / 1.7 / 0.3) | **0.9** | 1.4 | 3.6 / 4.2 |
| IRIS (pen) | 4.8 | 2.2 / 1.0 | 1.0 | 4.1 (−0.1 / 4.1 / 0.1) | **0.8** | 0.3 | 4.2 / 1.9 |
| AUTOLab 12:38 (cup) | 7.0 | 1.7 / 1.6 | 0.0 | 6.8 (5.6 / 3.8 / 1.1) | **1.0** | 0.3 | 7.6 / 8.1 |
| AUTOLab 12:46 (cup) | 6.9 | 3.6 / 0.3 | 0.0 | 5.8 (5.3 / 0.8 / −2.2) | **1.3** | 0.3 | **5.2 / 8.3** |

**What this says:**
1. **The fingers close above every object** (0.8–1.8 cm above its top in all 5). The objects end up too low:
   - **Floating start, then a drop.** Stereo sees only the top of an object, so the snap leaves its mesh bottom
     0.1–3.3 cm above the table, and it falls 0.8–3.6 cm in the settle.
   - **The table box is too low under the objects.** The measured table is tilted 1–3° in the robot base frame, and
     d2c builds a level box at the median height of all table points, so under the objects its top is 0.3–1.4 cm
     below the real surface.
   - **Objects can be too short.** The mono mesh × the depth ratio (F1) gives AUTOLab 12:46's cup a height of
     5.2 cm, where stereo sees its rim 8.3 cm above the table. The other objects are within 0.6 cm (except IRIS's
     pen, which stereo barely sees: 48 points).
2. **The cubes slide 2.1–2.6 cm on the table before the arm arrives**, steadily from step 0, while the gripper is
   35–60 cm away (the IRIS pen 1.0 cm; the cups 0). Not the other object (11–13 cm away), and not soft-contact creep:
   MuJoCo's no-slip solver (`--noslip 10`) changes nothing. Object friction 1.0 stops it (GuptaLab 10:59: slide
   2.1 → 0.1 cm, grasp distance 6.6 → 4.9 cm), so some sideways force of nearly 0.8 × its weight acts on it.
   Cause not found. It matches the table tilt so far (3.1° and 3.1° slide, 1.2° slides less, 1.0–1.4° cups do not):
   the objects are levelled to the 3°-tilted measured table but stand on a level box. One untested hypothesis.
3. **The cups are 5.3–5.6 cm too far along the camera ray** even though stereo is within 0.6 % on AUTOLab's robot.
   Part is the grasp point: a jaw closes on a cup's wall, about a radius (3.5 cm here) from its centre. The grip site
   is still 1.2–2.2 cm outside the cup's half-width horizontally, and 3.5–4.7 cm from its mesh surface.
4. **What F1 fixed and what it could not.** Object size in the image is now right. Object height, the table under the
   objects, and the start pose (floating, levelled to a tilted plane) are scene-assembly problems in d2c, not depth.

**Fixes this suggests** (all from the video alone; none uses the demo; not run, each needs a rule first):
- table = the measured plane (tilted box), or the box top at the plane's height under each object;
- each object placed resting on that plane at start (no drop);
- object height from stereo (top above the plane), not from the mono mesh's proportions;
- then find what drives the cube slide (start with the tilt: level the objects to the box, or tilt the box).

## Scene-assembly fixes F4–F6: rules (fixed Dec 9, before any code for them or any result)
All three change only how `d2c_stereo_spec.py` assembles the stereo scene (new option `--assembly plane`; the old
behaviour stays the default, `level`). They use only the stereo frame 0, its masks and the camera calibration: no
demo, no robot pose. Applied on top of F1 (`--snap-scale depth`).
- **F4, table = the measured plane.** The table box's top face lies in the RANSAC plane already fitted to the
  table points (same plane, same patch and size); the box is tilted by the rotation from base z to the plane normal,
  instead of level at the median height of the points.
- **F5, objects start resting on the table.** After the fit and the levelling to the plane normal (unchanged), each
  object is moved along the normal until its lowest mesh point lies on the plane: down as well as up (the old code
  only lifted objects that started below it). Recorded per object.
- **F6, object height from stereo.** Stereo height = the 95th percentile of the object's stereo points' height above
  the plane (stereo sees the top). The mesh is scaled along its own local axis closest to the plane normal by
  stereo height / mesh height along the normal, in both directions, for every object; mass is scaled by the same
  factor (inertia approximated the same way). If no local axis is within 15° of the normal, the height is left as is
  and recorded. Visual mesh and collision hulls get the same per-axis scale.
- **The cube slide** gets no separate fix: whether it stops with F4 (objects levelled to the plane, standing on a
  plane-aligned box) is measured.

**Condition c9 = stereo + snap, F1 + F4–F6**, plain and with the assist, auto (F2) and by-eye bodies, on the 7 A5
episodes with a scene (CLVR: no scene, counted). Same replay settings and success rule as A5; the error breakdown
above is rerun on c9. Reading: does the grip site still close above the object, does the cube slide stop, and does
the grasp distance move toward the 0.5 cm tolerance.

## c9 (F4–F6) first result, and F7 (rule fixed Dec 9, after c9 and the diagnosis below, before any F7 code)
**c9 result (by eye bodies, plain; auto identical):** still 0 of 8. Grasp distance vs c8: GuptaLab 10:59 6.6 → 4.3 cm,
GuptaLab 11:02 4.3 → 7.1, IRIS 4.8 → 4.9; both AUTOLab scenes now break in the settle (container moves 6.5–6.8 cm;
distances 6.8 / 6.7 cm); ILIAD still breaks. With every object starting on the plane, the settle still moves the
target 0.5–2.5 cm and the cubes now slide **more** (3.6 and 5.2 cm).

**Diagnosis (`runs/fix/` notes; measured on the c9 scenes):** the angle between "down" and the nearest large face of
each object's convex hull (faces ≥ 10 % of the largest face's area). An object resting on a face has 0°. Measured:
cubes 16–35°, IRIS cup 12°, AUTOLab cups 30°, 39°, **83° and 89°** (lying on their side), ILIAD cup 44°; only the ILIAD
pen is near rest (6°). In the video every one of them stands upright. **The objects start in poses they cannot rest
in**, so physics tips them over at the start: that is the settle motion and the cube slide. The orientation comes
from SimFoundry's single-view pose (stage 8); d2c corrects only the scene's overall "up" (one rotation for all
objects), not each object's.

**F7, objects rest on a face (video-only, physical prior: objects on a table are at rest).** Per object, before F6
and F5: among its convex-hull faces with area ≥ 10 % of the largest, take the one whose outward normal is closest to
straight down (−plane normal); rotate the object about its centre by the smallest rotation that points that normal
straight down. Recorded: the rotation angle and which face. Known risk, accepted in advance: an object whose two large
faces are top and bottom (a cup) can be put upside down if the top is nearer. Then F6 (height along the normal) and F5
(rest on the plane) as before. **Condition c10 = c9 + F7**, same everything else.

## c10 (F4–F7) result, and F8 (rule fixed Dec 9, after c10, before any F8 code)
**c10 (by eye; auto identical): still 0 of 8, but the first plain grasp of any no-demo DROID scene.** AUTOLab 12:38:
the blue cup is lifted 11.8 cm and carried **without the assist**, then released 7.3 cm outside the (4.9 cm wide)
orange cup. Pads now touch and lift in 4 of 5 intact scenes (c8: 1 of 5). Grasp distance: GuptaLab 10:59 2.7 cm (c8 6.6),
GuptaLab 11:02 3.6 (4.3), AUTOLab 12:38 6.6 (7.0), AUTOLab 12:46 5.2 (6.9), IRIS 6.6 (4.8); median 5.2 (6.6). The
settle now moves the targets 0.0–0.5 cm (c8: 1.7–3.6), except the pens (IRIS 4.5 cm; ILIAD still launched). The grip
site is no longer above the objects (−2.8 to +0.1 cm from the top; IRIS pen +1.9). Remaining (`runs/fix/error_breakdown_c10.json`):
**the cups sit 5.9 cm too far along the camera ray** (unchanged), the cubes 0.6–2.2 cm; the cubes still slide 0.7–2.9 cm.

**F8, refit the position after F7.** F7 turns each object about its centre *after* the stereo fit, but the fit had
placed that centre so the camera-facing surface of the *tipped* mesh matched the stereo points; once upright, the
facing surface is somewhere else. F8: after F7, rerun the same translation-only ICP (F1's) between the object's stereo
points and the camera-facing half of the rotated, scaled mesh; then F6 and F5 as before. **c11 = c10 + F8.**

## c11 (F4–F8) result
`probes/f_c11.sh`; tables `runs/fix/table_c11_{eye,auto}.md` (auto = eye on every cell). **Plain 0 of 8; with the
assist 1 of 8** (GuptaLab 10:59: the orange cube is carried and released on the green cube).
- **F8's hypothesis is refuted.** The refit moves objects only 0.1–1.3 cm (≤ 0.3 cm along the ray), so the cups'
  5.9 cm along-ray offset is not the fit centre being left behind by F7. Grasp distances change by ≤ 1.7 cm (IRIS
  6.6 → 4.9; others ± 0.3).
- **The one success is fragile:** in c10 the same replay carried the cube and released it outside the target; in
  c11 a 0.1 cm shift of the target puts the release inside. It counts by the rule, but it is a near-miss tipping over,
  not a robust gain. It uses the assist (weld) after the pads close on the cube; plain, the cube slips (lift 0.4 cm).

## Where this leaves the stereo path (c8 → c11, same 8 episodes, by eye)
| | c8 (F1) | c11 (F1 + F4–F8) |
|---|---|---|
| success plain / assist | 0 / 0 of 8 | 0 / **1** of 8 |
| intact scenes in which the pads touch and lift the object | 1 of 5 | **4 of 5** |
| plain carry ≥ 2 cm (no assist) | 0 | **1** (AUTOLab 12:38, 11.8 cm, released 7 cm outside) |
| target moved in the settle (median) | 2.4 cm | **0.0–0.5 cm** (pens excepted) |
| median grip-site-to-COM distance at the grasp | 6.6 cm | **4.9 cm** |

**What still fails:** (1) the cups sit ~6 cm farther along the camera ray than where the real gripper closed. A cup's
wall is ~3.5 cm from its centre, so part of this is the metric, not an error (the AUTOLab 12:38 grasp works). But the
containers are also placed off by about this much: the carried objects land 7 cm outside them. Cause still not found.
(2) The cubes still slide 0.7–2.9 cm before the grasp. (3) Thin pens (48 and 88 stereo points) are still badly
placed, and ILIAD's is still launched. (4) The held-out test could not run (CLVR, stage 3).

## The container offset along the camera ray: rule (fixed Dec 9, before measuring)
**Measure** (c11 scenes, by-eye bodies, the 5 intact episodes; the demo is used only as a yardstick, as in A2):
the real gripper released the object over the real container, so the grip site at the release step (first step after
the grasp with commanded gripper < 0.5) is a point above the real container. Container error = sim container centre
(c11 spec) − grip site at release, horizontal part, split along the camera ray (projected on the table) / sideways.
Same for the moved object with the grip site at the grasp step.
**Hypothesis H (open containers):** stereo sees into a cup through its opening (inner wall, bottom), points that lie
behind the cup's outer front surface; the fit matches the mesh's outer camera-facing surface to all of them, pushing
the cup back along the ray. Test: per object, the share of its stereo points that lie > 1 cm behind the fitted mesh's
camera-facing surface along their own camera ray (ray-cast through the mesh), and the ray offset predicted if those
points are dropped (translation-only ICP on the rest). Prediction if H holds: cups have a large share and a predicted
shift toward the camera close to their measured along-ray error; cubes (solid, control) have neither.

## The container offset: result (`probes/f_container_offset.py`, `runs/fix/container_offset.json`)
Sim centre minus the real grip site, horizontal (5 intact c11 scenes, by eye). Containers are measured against the site
at release, moved objects against the site at grasp.

| scene | moved object: along ray / sideways (cm) | container: along ray / sideways (cm) | container: share of points behind the front surface |
|---|---|---|---|
| GuptaLab 10:59 (cubes) | 1.6 / −1.1 | 1.2 / −0.7 | 0.02 |
| GuptaLab 11:02 (cubes) | 0.4 / −1.6 | 0.1 / −1.6 | 0.02 |
| IRIS (pen → cup) | −1.1 / −3.0 | 0.6 / −2.0 | 0.04 |
| AUTOLab 12:38 (cup → cup) | 5.2 / −3.5 | −0.7 / −3.4 | **0.80** |
| AUTOLab 12:46 (cup → cup) | 5.8 / −0.9 | 4.1 / −4.8 | 0.15 |

- **H is refuted.** The cup with 80 % of its points seen through the opening (AUTOLab 12:38 container) is placed
  *correctly* along the ray (−0.7 cm), and dropping those points would move it 1.5 cm *away* from the camera, not toward it.
  The other cups have 1–15 % such points, and dropping them moves them ≤ 0.3 cm.
- **"Containers ~6 cm off along the ray" was wrong.** Containers are off 0.1–1.2 cm along the ray, except AUTOLab 12:46
  (4.1 cm). The 5–6 cm belonged to the two *grasped* cups. Part of that is the metric: the real gripper closes on the
  near wall, which is 2.6–2.8 cm from the centre of these 5.2–5.6 cm cups. That leaves 2.5–3.1 cm unexplained.
- **New, not yet tested:** the sideways error has the same sign in all 10 objects (median −1.8 cm, range −0.7 to −4.8).
  A random placement error would not do that. Candidates: a small yaw in the camera-to-base calibration, or a sideways
  offset in the grip-site yardstick. Neither has been tested; it needs its own rule. The carried objects land 7 cm
  outside the containers because errors add up: the container is off about 3.5 cm sideways, plus the grasp offset on the cup.

## The sideways bias: rule (fixed Dec 9, before running these fits; the 10 errors above were already seen)
Same 10 errors (5 c11 scenes, object at grasp, container at release; horizontal error = sim centre − real grip site).
- **Model Y (calibration yaw about the camera):** error ≈ θ × (z-axis × (point − camera)), horizontal; one θ fitted
  by least squares. Predicts sideways error proportional to horizontal range from the camera.
- **Model G (yardstick offset fixed in the gripper):** error ≈ R_gripper(step) · c, one constant 3-vector c in the
  gripper frame (least squares), horizontal part compared.
- **Model B (constant offset in the base frame)**, as a baseline: one constant horizontal 2-vector.
Score = rms of the horizontal residual (all 10 points, x and y), vs rms with no model. A model **explains** the bias if
it cuts rms by ≥ 30 % and beats the other two by ≥ 20 %; otherwise inconclusive with n = 10. Leave-one-scene-out rms is
reported too (a model that only wins in-sample does not count). No scene is rebuilt from these fits.

## The sideways bias: result (`probes/f_sideways_models.py`, `runs/fix/sideways_models.json`)
| model | rms in-sample | rms leave-one-scene-out | fit |
|---|---|---|---|
| none | 3.89 cm | 3.89 cm | |
| B constant in base frame | 2.67 (−31 %) | 3.06 (−21 %) | (−1.3, −2.5) cm |
| Y calibration yaw | 3.04 (−22 %) | 3.09 (−21 %) | θ = −1.8° |
| G yardstick offset in gripper frame | 3.41 (−12 %) | 4.57 (worse than none) | |

**By the rule: inconclusive.** No model cuts rms by 30 % and beats the others by 20 %. Y and B are tied out of sample.
- **What the data do say:** G gets worse out of sample, so the gripper-frame yardstick offset is unlikely. The bias is
  in the scene or the calibration, not the metric.
- Most of the remaining rms is the two grasped cups' 5–6 cm along-ray error, which none of these models address.
- n = 10 from 5 scenes cannot separate a 1.8° camera yaw from a constant shift. **The decisive test does not use the
  objects:** measure the calibration on the robot itself. Overlay the arm rendered with KarlP's cam2base on the real arm
  in several frames (D0 did this by eye), and fit the yaw/shift that best aligns the silhouettes. A yaw of ~1.8° would
  show up as a ~2 cm shift at the arm's range.

## Context: DROID's camera calibration is known to be imperfect (literature, Dec 9; snippets, papers not yet read in full)
- KarlP's release (the calibration we use) exists because the original DROID calibrations were noisy; it re-calibrates
  ~36k episodes ([KarlP/droid](https://huggingface.co/KarlP/droid)).
- With the **original** DROID calibration, rendered robot masks barely overlap the real robot (IoU 0.02 vs 0.84 with a
  learned estimate) ([CtRNet-X, arXiv 2409.10441](https://arxiv.org/pdf/2409.10441)).
- ~~Two independent good calibrations of the same DROID views disagree by a median ~1.4 cm and 1.6° (arXiv 2611.41721)~~
  **Retracted Dec 11:** that paper is withdrawn, and this figure is not in it; it came from a search snippet. Do not present it.
- CalibAll ([arXiv 2511.17001](https://arxiv.org/abs/2511.17001), App. D) differs from DROID's recorded extrinsics by
  a mean 4.4 cm / 3.9° on 14 of 20 DROID scenes. [3DROID, arXiv 2610.01744](https://arxiv.org/abs/2610.01744) says
  "DROID camera poses can be noisy" and that some scenes ship all-zero intrinsics.
- All sources re-checked verbatim on Dec 11: see [decision-log.md](decision-log.md) §3.

**Why it matters for presenting:** our sideways bias (~1.8°, ~2 cm) is the size of the disagreement between good
calibrations reported by others. Part of the DROID placement error may be calibration, not reconstruction. This is a
DROID-test issue only: EPIC has no robot calibration (its robot frame comes from the reconstruction).

## Direct calibration check on the robot (rule fixed Dec 10, before code or results)
**Diagnostic only: no scene is rebuilt and no replay is rerun from it.** Per intact c11 scene (5), **frame 0 only**
(the robot at its start pose, before the demo moves it):
- Render the Panda arm links (no gripper) at the recorded step-0 joints with KarlP cam2base, as a depth image at the stereo resolution.
  Take the stereo points from frame 0's stereo depth inside the rendered arm silhouette, dilated 20 px.
- Fit a rigid correction (rotation + translation) with trimmed ICP (keep the closest 80 %, 30 iterations), rendered
  arm → stereo points.
- Report: arm rms before / after, the correction as yaw about base z (°), its total rotation (°), and the horizontal
  shift it implies at the objects (cm). A scene is unreliable if fewer than 500 arm points or after-rms > 2 cm.
- **Test:** map each of the 10 object centres through the corrected calibration and recompute the sideways error against the same
  grip sites. The calibration **explains** the bias if the mean sideways error shrinks by ≥ 50 % and the horizontal rms
  falls. If yes, a frame-0-calibrated condition can be proposed later as a separate condition (never replacing c11).

## Direct calibration check: result (`probes/f_calib_arm.py`, `runs/fix/calib_arm.json`)
| scene | arm vs stereo before → after ICP | correction: yaw / total rotation | object centres moved |
|---|---|---|---|
| AUTOLab 12:38 | 0.70 → 0.35 cm | 0.9° / 2.1° | 1.6 cm |
| AUTOLab 12:46 | 0.66 → 0.39 cm | 0.2° / 1.3° | 0.7 cm |
| IRIS | 1.00 → 0.57 cm | 1.2° / 1.3° | 2.7–2.9 cm |
| GuptaLab 10:59 | **3.51** → 0.29 cm | 1.9° / 3.7° | 6.1–6.3 cm |
| GuptaLab 11:02 | **3.51** → 0.36 cm | 1.7° / 2.5° | 5.7 cm |
All 5 fits are reliable by the rule (17–26k arm points, after-rms ≤ 0.6 cm).

**Test, by the rule: the calibration does not explain the sideways bias.** The mean sideways error goes from −2.27 to
−0.31 cm, but the horizontal rms gets **worse** (3.89 → 4.56 cm); the rule needed both. The mean shrinks only because
errors cancel:
- **AUTOLab and IRIS:** KarlP's calibration already agrees with the stereo view of the arm to 0.7–1.0 cm. The
  correction barely moves the objects, and their sideways errors stay (−3.5 → −3.2, −4.8 → −4.7, −3.0 → −2.2 cm).
  **The bias in these 3 scenes is not the calibration.**
- **GuptaLab (one lab, same camera, two episodes):** the arm is off by 3.5 cm, so this calibration really is off by
  ~2–4°, in line with the literature above. But the objects were already within 1–2 cm of where the real gripper
  closed, and correcting moves them 6 cm past it (sideways −1.1 → +3.4 cm). So either the stereo depth is off in the
  same way as the calibration (the two errors cancelled in c11), or the arm fit absorbed a stereo error. Can't tell
  which from this.

**For presenting:** DROID calibrations are imperfect (literature), and one of our two labs (GuptaLab) shows it on the
robot (3.5 cm). But the calibration is **not** what makes the reconstructed objects land 2–5 cm to the side in the
other scenes. That error is in the reconstruction (object placement), so it is ours to fix. Caveat: the stereo depth
is the measuring stick for the arm too.

## Where the sideways error enters (Dec 10, read-only check)
Sideways offset from the real grip site of (a) the fitted mesh centre and (b) the raw stereo points' centroid (the
object's masked, eroded stereo points; no mesh involved). Same 10 objects:
fitted / raw (cm): −1.1/−1.2, −0.7/−1.0, −1.6/−1.6, −1.6/−1.4, pen −3.0/−1.9, −2.0/−2.1, −3.5/−3.5, −3.4/−3.7, −0.9/−0.8, −4.8/−5.0.
**The mesh fit is not the cause:** the raw stereo points are already off sideways by the same amount (within
0.3 cm, pen 1.1 cm). The error is in the points, before any fitting. Since the stereo sees the arm in the right place (≤ 1 cm in 3 of 5
scenes), the remaining candidates are:
(1) the masks: which pixels count as the object (e.g. a mask offset from the depth image or bleeding to one side);
(2) the yardstick: the real gripper not grasping/releasing at the object's centre.
The arm check uses no masks, so it could not catch (1).

## The replayed robot is offset from the real one: F9 rule (fixed Dec 10, before code or results)
**Seen (Dec 10, by eye; `d0` overlays and grip-site projections):** the object masks sit on the objects. But the robot
rendered from the recorded joints with KarlP's calibration sits left of the real robot in the image at the grasp
(GuptaLab, IRIS; visible at frame 0 in GuptaLab). The scene is placed relative to the camera, the robot relative to
the calibration, so a calibration error near the table shows up as object error, even though the frame-0 arm-depth ICP
looked fine.

**Measure (diagnostic, uses demo frames only to grade):** SAM 3 masks of the real robot (prompts "robot arm" and
"robot gripper", union of instances, conf 0.3) at frame 0 and at the grasp step, 5 intact scenes. Score = IoU of the
rendered robot silhouette (robosuite Panda + Robotiq85, recorded joints) with the real robot mask, at the grasp step,
before and after F9.

**F9 (the fix; frame 0 only, so it is fair: a robot knows its start pose and can see itself):** refine cam2base by a
small rigid correction (3 rotation, 3 translation; |rot| ≤ 5°, |t| ≤ 10 cm) that maximises the IoU of the rendered
robot with the real robot mask **at frame 0** (Nelder–Mead from zero, then keep only if the frame-0 IoU rises). The
scene is then rebuilt from the same stereo, masks and settings as c11 with the refined cam2base (objects mapped to the
base through it), and replayed plain and with assist. **c12 = c11 + F9.** The 3 failed-scene episodes are counted as
before. Success: same rule as A5.

## F9 result: the frame-0 silhouette calibration makes placement worse (Dec 10)
`probes/f_robot_masks.py` (SAM 3, GPU 89 s, peak 6.4 GB), `probes/f_calib_silhouette.py`, `probes/f_c12.sh`;
`runs/fix/calib_sil/<scene>/calib.json` + `overlay.jpg`, tables `runs/fix/table_c12_{eye,auto}.md`.

| scene | robot-mask IoU, frame 0: before → after | IoU at the grasp (not used by the fit) | correction | object/container error vs real grip site, c11 → c12 |
|---|---|---|---|---|
| AUTOLab 12:38 | 0.70 → 0.75 | 0.79 → 0.84 | 1.6°, 0.4 cm | 6.3 → 6.5 / 3.5 → 3.6 cm |
| AUTOLab 12:46 | 0.71 → 0.77 | 0.78 → 0.81 | 1.8°, 1.0 cm | 5.9 → 6.1 / 6.3 → 6.7 |
| IRIS | 0.73 → 0.83 | 0.74 → 0.85 | 1.9°, 2.5 cm | 3.2 → 4.4 / 2.1 → 2.6 |
| GuptaLab 10:59 | 0.62 → 0.71 | 0.58 → 0.71 | 4.9°, 3.4 cm | 1.9 → 1.7 / 1.3 → 3.1 |
| GuptaLab 11:02 | 0.09 → 0.30 (robot barely in view; SAM 3 missed it) | 0.59 → 0.23 | 4.9°, 7.3 cm | 1.7 → 9.1 / 1.6 → 8.1 |

**c12: 0 of 8 plain, 0 of 8 with assist** (c11: 0 / 1). Horizontal rms vs the real grip site 3.89 → **5.72 cm**.
Grasp distances grew in every scene. ILIAD has no F9 fit (not among the 5) and is counted not run. **F9 is refuted
as a fix.**
- In 4 of 5 scenes the frame-0 fit really does line the whole robot up better, including at the grasp frame it never
  saw. Yet the objects end up farther from the real gripper.
- So whole-robot overlap is the wrong target. It is dominated by the big links near the camera, and a correction that
  improves it can move the table region the wrong way.
- The by-eye observation stands: at the grasp the rendered gripper sits left of the real one. But no frame-0-only
  measurement has yet recovered that offset at the table.

**c11 stays the best condition.** The `--cam2base-json` option is kept, off by default; the default reproduces c11 exactly
(checked on GuptaLab 10:59).

## Stereo self-consistency check: rule (fixed Dec 11, before code or results)
**Question:** the sideways error is already in the raw stereo object points (§ above). Is the stereo itself shifted, or
is it the link from camera to robot (calibration / robot model) that makes the stereo objects disagree with the robot's
recorded grip site? Diagnostic only: no scene rebuilt, no replay rerun. 5 intact scenes, CPU, existing files only.
- **S1 lens identity.** Compare KarlP cam2base with DROID's own `<serial>_left` and `_right` extrinsics (trajectory.h5, step 0).
  Bug if KarlP is closer to the right lens (we build from the left image).
- **S2 calibration-free grasp check (decisive).** All in the left camera frame, no cam2base and no robot model:
  real gripper = SAM 3 robot mask at the grasp step (`runs/fix/robot_masks`, already computed), back-projected with the
  grasp-step stereo depth; its fingertips = robot points within 3 cm of its lowest point above the frame-0 table plane
  (RANSAC on the table mask; lowest = 2nd percentile of height). Object = eroded object-mask stereo points at frame 0
  (same as the raw-centroid check). Error = object centroid − fingertip centroid, in the table plane, split along the
  camera ray / sideways (same sign convention as before). Reported beside the same split with the FK grip site
  (mapped into the camera through KarlP) in place of the fingertips. A scene counts only if ≥ 50 fingertip points and
  the overlay shows them on the gripper (by eye, recorded).
  - **Stereo is self-consistent (bias is on the robot side)** if, over the counted scenes, |mean sideways| ≤ 0.7 cm
    with the stereo fingertips while the FK version keeps its bias (|mean| ≥ 1.2 cm).
  - **Stereo object position is off from the real gripper in the camera's own view** if the fingertip version's mean
    is within 0.7 cm of the FK version's mean. The cause then lies in the object centroid (visible-side bias) or an off-centre real grasp, not
    calibration.
  - Otherwise inconclusive.
- **S3 depth scale (context, along the ray).** Report the existing d2b robot-vs-stereo depth ratios (`stereo_check.json`).
- **Amendment (Dec 11, after the first run's overlays, before any valid S2 number):** "lowest robot points" also picks
  up the robot's base, which sits on the table (overlays: red on the pedestal, 40–55 cm from the object), so that run
  fails the rule's own validity check and is discarded. Fix: split the low points into image-connected clusters
  (≥ 50 points) and take the cluster whose 3D centroid is nearest the object centroid (base and gripper are ≥ 30 cm
  apart, so the choice does not shift the chosen cluster's centroid). Still calibration-free. Pass criteria unchanged.
- **Amendment 2 (Dec 11):** with amendment 1 only IRIS was valid (seen: object − fingertips −0.7 cm sideways). In the
  other 4 the base is the lowest robot part and the gripper lies above the 3 cm band. Fix: first keep robot points
  within 25 cm (3D) of the object centroid (the whole gripper and wrist fit; the base is ≥ 30 cm away), then take the
  lowest 3 cm of those. Pass criteria unchanged; IRIS's number above is disclosed as seen before this change.

## Stereo self-consistency check: result (`probes/f_stereo_selfcheck.py`, `runs/fix/stereo_selfcheck/`)
**S1: our lens is right.** In all 5 scenes KarlP's cam2base equals DROID's own `_left` extrinsics (0.0 cm; 11.6–12.6 cm
from `_right`). The left image and the left calibration match.

**S2 (amended rule above; fingertip overlays checked by eye: on the fingers in 4 scenes; GuptaLab 10:59 invalid, no
low gripper cluster near the object).** Object centroid minus real point, horizontal, cm (along ray / sideways):

| scene | object | vs real fingertips (stereo, no calibration) | vs FK grip site (KarlP) | fingertips vs FK grip site |
|---|---|---|---|---|
| GuptaLab 11:02 | cube | −0.8 / **−0.7** | −0.7 / −1.6 | 0.1 / −0.9 |
| IRIS | pen | 3.5 / **0.6** | −1.7 / −1.8 | −5.1 / −2.5 |
| AUTOLab 12:38 | cup | 7.6 / **−3.8** | 4.0 / −3.5 | −3.6 / 0.5 |
| AUTOLab 12:46 | cup | 8.1 / **−3.3** | 4.4 / −0.8 | −3.6 / 2.7 |
| mean sideways | | **−1.8** | **−1.9** | |

**By the rule:** the fingertip mean (−1.8) is within 0.7 cm of the FK mean (−1.9). So the sideways bias is also there
in the camera's own view and is **not** caused by the calibration. The cause lies in where the object centre is taken or
in an off-centre real grasp.

**What the table shows (observation, not part of the rule):** the scenes split by object type.
- **Small solid objects (cube, pen):** the stereo object is within 0.7 cm sideways of the real fingers. Here the stereo is
  right, and it is the FK grip site that is 1–2 cm off (robot side: calibration or gripper model).
- **Cups:** the real fingers close 3.3–3.8 cm to the side of the cup's centre, about one cup radius. The real robot
  grasps the **rim**, not the centre (fingertips 9–11 cm above the table, at rim height). The FK site agrees with the
  real fingers here (sideways 0.5 / 2.7). So for cups, most of the "sideways error" is the metric (object centre vs
  grip point), not a misplaced cup. This matches c10/c11, where the AUTOLab 12:38 cup was really lifted.
- **Along the ray,** the fingertips are measured on their camera-facing surface, so they are biased toward the camera by
  the finger's thickness. Along-ray numbers here are not comparable.

**S3 (context):** robot depth, stereo / rendered, at the grasp: AUTOLab 1.006, IRIS 1.019, **GuptaLab 1.093–1.096**
(3.5 cm). The GuptaLab stereo disagrees with the robot model in depth by 9 %, which fits the 3.5 cm arm offset found
there (§ direct calibration check).

**Consequences.**
1. The single sideways-error number mixes two things, and the cup half of it is not an error. Grading object
   placement by "object centre vs grip site" is wrong for objects grasped off-centre.
2. The stereo reconstruction is consistent with the real gripper to ≤ 0.7 cm sideways on the two small objects where
   this can be checked. The remaining 1–2 cm there is on the robot side.
3. So the cups fail for another reason than placement: the AUTOLab 12:38 cup is lifted and then released 7 cm outside the
   container. Next: grade the containers against the real fingertips at release in the same way.

## Release check: rule (fixed Dec 11, before running anything for it)
**Question:** carried objects land outside the container. Is the container misplaced, or did the real robot release
off-centre over it? Diagnostic only. 5 intact scenes, c11 by-eye.
Release step = first step after the grasp with commanded gripper < 0.5 (as before).
- **R1 (camera frame, no calibration):** stereo depth (d2a, same settings) and SAM 3 robot mask (`f_robot_masks.py`,
  same prompts) at the release step (GPU, after checking it is free). Real fingertips = the same amended S2 procedure,
  centred on the container's frame-0 stereo centroid instead of the object's. Report container centroid − fingertips
  and container centroid − FK grip site (along ray / sideways, cm). Valid only if ≥ 50 fingertip points and the
  overlay shows them on the fingers, not on the held object (by eye, recorded).
  - **Container placed right, real release off-centre** if |container − fingertips| horizontal ≥ 2 cm in a scene. The
    real robot then let go away from the container centre, so a sim drop away from the centre is expected.
  - **Container misplaced relative to the real robot** if |container − fingertips| < 2 cm but |container − FK| ≥ 2 cm.
  - Otherwise: the release point is near the centre by both measures, and the landing error comes from the carry or the drop.
- **R2 (sim only, read existing c11 weld replays):** at the release step, the sim object COM relative to the sim grip
  site, compared with the same at the grasp step (does the object shift in the grip during the carry?). Also the final
  object position relative to the container box. Report only.

## Release check: result (`probes/f_release_gpu.sh` GPU 295 s, peak 6.6 GB, card free at start; `f_stereo_selfcheck.py --role container --at release`, `runs/fix/release_check/`; `f_release_sim.py`, `runs/fix/release_sim.json`)
**R1. Container centroid (frame-0 stereo) minus the real fingertips at release, cm (along ray / sideways).** The overlays
show the points on the fingers, with the held object below them and outside the mask, in 4 scenes. AUTOLab 12:46 is
invalid: no robot points within 25 cm of the container.

| scene | container − real fingertips | container − FK site | horizontal, real | by the rule |
|---|---|---|---|---|
| GuptaLab 10:59 | −2.0 / 0.5 | 0.2 / −1.0 | 2.1 | real release off-centre (borderline) |
| GuptaLab 11:02 | 0.5 / −1.9 | −1.1 / −1.4 | 2.0 (1.96) | near the centre by both |
| IRIS | −2.2 / −1.3 | −1.1 / −2.0 | 2.6 | real release off-centre |
| AUTOLab 12:38 | 1.6 / **−4.0** | 0.8 / −3.8 | 4.3 | real release off-centre |

None of the 4 is "container misplaced relative to the real robot".
- **AUTOLab 12:38, the cup carried to a cup:** the real fingers let go 4.0 cm to the side of the container's centre.
  At the grasp, the real fingers held the cup 3.8 cm to the side of the cup's centre (S2: they hold the rim). The
  two match: the real cup hung centred over the container. **The container is placed right.**

**R2. Sim, the object relative to the sim grip site (world x, y, z cm):**

| scene | at the grasp | 10 steps later | at release | lifted | outcome |
|---|---|---|---|---|---|
| AUTOLab 12:38, plain | −0.5, **−5.7**, −3.7 | −0.9, **−2.4**, −2.4 | −1.0, −3.1, −1.9 | 9.2 cm | released 7 cm outside |
| AUTOLab 12:38, assist | −0.5, **−5.7**, −3.7 | −1.0, −2.2, −2.6 | −2.0, −2.1, −2.2 | 8.9 cm | lands 2.7 cm outside the box |
| AUTOLab 12:46, plain | 1.3, **−5.0**, −1.3 | 0.3, −2.6, −2.0 | dropped during the carry | 0.1 | |
| AUTOLab 12:46, assist | 1.3, **−5.0**, −1.3 | 0.3, −1.9, −2.1 | −0.3, −2.2, −1.8 | 8.0 | never let go (31 cm up; assist artifact) |
| GuptaLab 10:59, assist | −0.6, −1.4, −2.2 | −0.5, −0.7, −2.1 | −0.5, −0.7, −2.1 | 4.7 | **success** |

GuptaLab 11:02 and IRIS are never lifted, even with the assist, so they fail at the grasp, not the release.

**Reading (cups):**
1. In the sim, the cup starts about 5–6 cm from the closing point. The fingers close on its wall and drag it about
   3 cm toward the gripper's centre. The real cup stayed where the real fingers held it, about 3.8 cm sideways.
2. The real cup is carried at that offset and hangs centred over the container. The sim cup is carried about 3 cm
   closer in, so it lands 3 cm off: 2.7 cm outside the box with the assist, 7 cm outside plain.
3. **So the cups' remaining error is not the container and not the calibration.** The sim cup sits about 3 cm farther
   from the real fingers than the real cup did, along the camera ray. This is the "2.5–3.1 cm unexplained" along-ray
   error found for the grasped cups earlier. The closing fingers turn it into a carry offset.

**Next:** find why the grasped cups sit about 3 cm too far along the ray. Candidates: the cup mesh too wide (its
camera-facing wall fitted to the stereo points pushes the centre back), or the stereo seeing the cup's far inner wall.

## Correction to the release check, and F10/F11: rule (fixed Dec 11, before any replay with them)
**Correction.** "The sim cup starts ~3 cm too far and the fingers drag it" (release check, reading 1-3) is **wrong**. It
compared positions at the step the close *command* passes 0.5. The arm is still moving then: from that step until the real
gripper has closed (recorded `robot_state/gripper_position` levels off 4-11 steps later) the grip site itself moves 3-4 cm
along the ray, and in the first 8 steps the sim cup moves only ~1 cm. At real closure the AUTOLab grip site is 1.7-2.5 cm
from the cup centre along the ray, about a wall radius. The cups' "2.5-3.1 cm unexplained" along-ray error is this timing error in the metric.
All earlier grasp distances in this file use the command step and share it.
**Two replay faults found (seen before this rule: the scenes without a replay, and the c11 trajectories):**
- **Objects rock on one contact.** MuJoCo returns one contact point for a convex mesh on a box unless `multiccd` is enabled.
  Standing still for 5 s, robot parked: GuptaLab 11:02 cube drifts 4.2 cm (0.2 with multiccd), its container 12.7 cm (0.2);
  10:59 cube 0.9 (0.3), container 0.7 (0.25); AUTOLab cup 0.04 either way; IRIS pen 2.8 (2.6, not fixed). This is the
  cube slide left unexplained on Dec 9.
- **The sim gripper closes before the real one.** It shuts fully at command > 0.5 (about 6 steps at 0.1 m/s), while the real
  one is still closing and the arm is still approaching.
**F10:** `multiccd` on (`--multiccd`). **F11:** the jaw follows the robot's own recorded opening
(`robot_state/gripper_position`, width = 8.5 cm x (1 - value)) until that closing levels off (first step >= 98 % of its maximum
between the command and the release), then squeezes at 40 N as before; after the command drops it opens, never ahead of the recorded
opening (`--grip recorded`). The arm already replays recorded joint positions, so this treats the gripper the same way. It is
robot state, not scene information: no object is placed, scaled or moved with it.
**Conditions (scenes = c11, unchanged):** c13 = c11 + F10; c14 = c11 + F10 + F11. Both maps, plain and assist, all 8 episodes in
the denominator. Success = the A5 rule, unchanged. Defaults must reproduce c11 exactly. Both conditions are reported whatever they give.

## F10/F11 result (Dec 11): the drift is fixed, the replays are not
`probes/f_c13.sh`, `runs/fix-{eye,auto}/*/replay/c1{3,4}_stereo_refit-{none,weld}/`. Defaults reproduce c11 exactly (max
difference 0.0 m, GuptaLab 10:59). Both maps give the same outcomes. CLVR and PennPAL have no c11 scene and count as failures.

| condition | plain | assist |
|---|---|---|
| c11 | 0 of 8 | 1 of 8 (GuptaLab 10:59) |
| c13 = + F10 multiccd | 0 of 8 | 1 of 8 (GuptaLab 10:59) |
| c14 = + F10 + F11 recorded closing | 0 of 8 | **0 of 8** (10:59 lost) |

F10 does what it was meant to: the GuptaLab cubes now move ≤ 0.3 cm in the settle (container 2 cm before). It is kept because the
physics was wrong without it, not because it raised the count. **F11 does not help** and lost the one assisted success. c13, not c14, is
the base for what follows.

**Re-reading of the stereo self-check.** Its rule used the mean over scenes, and gave "not calibration". That mean mixes two
cases. For the cube and pen the object is ≤ 0.7 cm sideways from the real fingertips, but the fingertips are 0.9 and 2.5 cm
sideways of the replayed grip site: there the replayed robot is off (calibration or robot model). The verdict holds only for the cups.
This is a post-hoc reading of 2 scenes, so it is tested next rather than assumed.

## Next: rules M1, M2, O1 (fixed Dec 11, before code or results)
- **M1, object width (video only, read-only).** Project each c11 mesh (final pose) into the frame-0 left image. Compare with its
  SAM 3 mask: width ratio r = mask width / projected width, where width = 5th-95th percentile of pixel columns. Reported for all
  objects. If the median |r − 1| over the 4 AUTOLab cups is ≥ 0.10, the mesh width is a real fault and the fix is **F13**: scale the two local axes
  across the table normal by r (clipped to 0.6-1.6), then redo F8, F6, F5. F13 is fair: frame 0 only.
- **M2, table extent.** For every scene: is each object's footprint on the table box? If not, the fix is **F14**: extend the box (same
  measured plane) to cover every object's footprint plus 5 cm. Fair: frame 0 only.
- **O1, oracle calibration (NOT a method, a labelled diagnostic).** It uses demo frames, which §0 of the decision log forbids for a scene condition. It
  answers one question: with a right camera-to-robot link, does our reconstruction replay? Refine KarlP's cam2base (|rot| ≤ 8°,
  |t| ≤ 10 cm) on the robot only, at the grasp and release frames, inside a window of 15 cm (projected) around KarlP's grip site.
  Cost per pixel of the union of rendered and real robot mask: 1 if only one has it, else min(|depth difference| / 5 cm, 1), real
  depth = stereo. No object pixel or position enters. Check: |fingertips − FK| sideways must fall in the scenes where S2 is valid.
  Reported only as "oracle calibration", never as our result.
- **Conditions.** c15 = c13 + whichever of F13/F14 is triggered (fair). c15o = c15 with the O1 calibration (oracle). All 8 in the denominator,
  plain and assist, success rule unchanged, reported whatever they give.

## M1/M2 and F13 result (Dec 11): our meshes were far too narrow
`probes/f_m1_width.py`, `runs/fix/m1_width_stereo-{refit,width}.json`, overlays `runs/fix/m1_overlay_stereo-{refit,width}.jpg` (checked by eye).
- **M1 triggers F13.** Mask width / mesh width in c11: AUTOLab cups 1.32, 1.45, 1.49, 1.12 (median |r−1| 0.39); GuptaLab cubes 1.46, 1.52,
  1.46, 1.36; ILIAD cup 1.19, IRIS cup 1.12. Pens are a pose problem, not a width one. This matches F6's height factors of ~1.4 in the same objects: the
  meshes were too small in all directions, and only the height had been corrected.
- **M2 does not trigger** (every footprint is on the table box), so F14 is not built. ILIAD's marker falls for another reason.
- **After F13** (`--fit-width`; off by default, c11 scene reproduced byte for byte): width ratio 1.00-1.06 on all 10 cups and cubes, and
  mask IoU rises on all 10 (c11 0.54-0.84, now 0.61-0.94). F13 was skipped on both pens (no mesh axis within 15 deg of the normal).
- **Seen in the overlays:** two cups stand **upside down** (AUTOLab 12:38 container, 12:46 object: wide end on the table).

**c15 = c13 + F13: plain 0 of 8, assist 1 of 8** (both maps). Same count as c11, but closer: GuptaLab 11:02 with assist goes from never
lifted to lifted 10.2 cm, landing 1.7 cm outside the container; AUTOLab 12:38 plain lands 3.1 cm outside (c11: 7).

## F15 rule: resting face and heading from the frame-0 mask (fixed Dec 11, before code or results)
F7 turns each object onto the *nearest* large hull face, so a mesh that arrives tilted can end up upside down, and heading is never
checked. **F15:** try every distinct resting face (hull facets ≥ 10 % of the largest area, normals ≥ 10 deg apart) at 36 headings. For each, apply F13
width, the F8 translation fit, F6 height and F5, and score by IoU between the projected mesh outline (convex hull, for speed) and the frame-0 mask.
Take the best, but only if it beats the F13 pose by > 0.02. If no mesh axis is within 15 deg of the normal, the width factor is applied to all
three axes and F6 is skipped. Fair: frame 0 only.
**c16 = c15 + F15.** O1's labelled oracle calibration is applied on top of c16 as **c16o** (instead of c15o). All 8 in the denominator.

## F15 result (Dec 11): first plain success
`--fit-width --fit-pose`, scenes `runs/fix-{eye,auto}/*/stereo-pose/`, overlays `runs/fix/m1_overlay_stereo-pose.jpg` (checked by eye).
Applied to 9 of 12 objects (the other 3 gained ≤ 0.02). Both upside-down cups are turned upright; cube mask IoU 0.94-0.95 (c11 0.61-0.71);
pens 0.68-0.70 (c11 0.32-0.38). AUTOLab 12:38's container still projects ~7 px low (IoU 0.74).

| condition | plain | assist |
|---|---|---|
| c11 | 0 of 8 | 1 of 8 |
| c15 (+ F10, F13) | 0 of 8 | 1 of 8 |
| **c16 (+ F15)** | **1 of 8** (AUTOLab 12:38) | **2 of 8** (AUTOLab 12:46, GuptaLab 10:59) |

Both maps agree. The 12:38 success is plain only: with assist the cup lands 2.8 cm outside. GuptaLab 11:02 went backwards (assist lifted it in c15, not in c16).

## O1 result: the oracle calibration is invalid, c16o is not run
`probes/f_calib_oracle.py`, `runs/fix/calib_oracle/`. Fit cost stays high (0.55-0.81 from 0.67-0.90), three rotations are 6.9-7.7 deg (limit 8), and one
release frame has no robot pixels. Its own check fails: mean sideways |fingertips − FK| rises 1.7 → 2.3 cm. So it says nothing about whether calibration
is what stops GuptaLab and IRIS. That stays a hypothesis (2 scenes, post hoc).

## Rules: F16 and the robustness test (fixed Dec 11, before code or results)
- **F16, thin objects sink.** ILIAD's marker gets one contact at a time, alternating between its ends, and sinks 1 cm into the table within 0.1 s, then
  falls through. Fix: an object with a single collision hull whose longest extent is > 3x the second is cut into 4 equal slices along its long axis
  (each slice's convex hull; mass and look unchanged). **c17 = c16 + F16.** Applies to the 2 pens only; all 8 in the denominator.
- **Robustness of c16's successes (and c17's, if new).** Replay each success with the moved object shifted by 0.5 cm in 8 horizontal directions. Reported as k of 8 next to the
  success. A success with k < 4 is called fragile.

## F16 and robustness result (Dec 11)
- **F16 (`--split-thin`)** applies to the 2 pens only (length / width 6.9 and 7.7); the other 4 scenes are byte-identical to c16. Both pens now stay put in the
  settle (ILIAD 0.02 cm, was falling through the table; IRIS 0.01 cm, was 0.3). **c17: plain 1 of 8, assist 2 of 8**, same as c16. Neither pen is touched.
- **Robustness (`probes/f_robust.sh`, object shifted 0.5 cm in 8 directions):** AUTOLab 12:38 plain **4 of 8**; GuptaLab 10:59 assist 5 of 8;
  AUTOLab 12:46 assist **2 of 8 (fragile by the rule)**.
- **The plain success, by eye** (`runs/fix/video_c16_AUTOLab1238/replay_real_vs_sim.mp4`): picked up, carried and released over the orange cup like the real one, but it
  ends tipped on its side on top of the orange cup, not nested in it. It counts by the fixed rule (centre over the container, at most 5 cm above it).
- **What is left (c17, object start minus jaws when the real gripper has closed, cm, along ray / sideways):** GuptaLab 10:59 1.8 / −1.7, 11:02 −0.1 / −2.2,
  IRIS −1.1 / −3.9, ILIAD −4.3 / −1.3; AUTOLab 12:46 0.8 / −0.1 (aligned, but the plain grip slips). Not separated: robot-to-camera calibration vs object placement.

## Answer-key placement search (S-search): rule (fixed Dec 18, before code or results)
**Labelled diagnostic, not a method.** It places the object using the replay outcome, i.e. the demo as answer key (§0 of the
decision log forbids that for a scene condition). Reported only as "answer-key placement", never in the c-series success count.
Question: **if the objects were in the right place, would the c17 scenes replay?** It does not separate reconstruction from calibration
error: both show up as "object in the wrong place relative to the robot".
- **Scenes:** c17 (`stereo-thin`), by-eye map only (both maps gave the same c17 counts; halves the CPU). 6 episodes have a scene;
  CLVR and PennPAL have none and count as failures. Denominator 8.
- **Replay:** exactly the c17 plain settings (`f_cond.sh`: binary grip, multiccd, parallel jaw 40 N, gravcomp, mount roll 45, assist none),
  plus `--shift-object "dx dy 0"` (world frame, metres).
- **Stage 1, moved object:** grid dx, dy ∈ {−4, −3, …, +4} cm (81 replays per episode, the zero shift included as a check that it reproduces c17).
- **Stage 2, container:** only for episodes where some stage-1 shift lifts the object ≥ 5 cm but none succeeds. Object fixed at the
  lifting shift nearest zero; container shifted on the same grid. This needs a `--shift-container` option (added with the same semantics
  as `--shift-object`; default off reproduces c17).
- **Success:** the unchanged A5 rule (`success` in replay.json). Lift: `object_max_lift_m` ≥ 0.05.
- **Reported per episode:** any success (yes/no); the successful shift nearest zero (vector and length); number of successful grid points
  (a rough tolerance region); the same for lift. **Headline:** "with answer-key placement within ±4 cm, N of 8 replay plain".
- **Reading, fixed now:** an episode that succeeds within ±4 cm → its failure is placement (source not separated). One that lifts but never
  succeeds after stage 2 → something besides placement (release, contact, shape). One that never lifts → not placement within ±4 cm
  (grip, shape, collisions, or an offset > 4 cm). The comparison of the found shift with the measured 2–4.5 cm offsets is an observation, not a test.

## Answer-key placement search: result (Dec 18; `probes/f_shift_search.py` @ `8aa82ef`, `runs/fix/shift_search/`, CPU only, 567 replays, 0 errors)
**Labelled diagnostic, not a result.** It uses the replay outcome to place objects. The c-series headline stays 1 of 8 plain.

| episode | succeeds at zero shift (= c17) | grid points (of 81) that succeed / lift ≥ 5 cm | nearest success | replays with any pad contact / both fingers | max lift |
|---|---|---|---|---|---|
| AUTOLab 12:38 (cup) | yes | 32 / 49 | 0 cm | 73 / 54 | 12.2 cm |
| AUTOLab 12:46 (cup) | no | 10 / 24 | 1 cm | 80 / 55 | 13.6 cm |
| GuptaLab 11:02 (cube) | no | 0 / 1; stage 2 (container grid): 0 of 81 | – | 56 / 31 | 7.2 cm |
| GuptaLab 10:59 (cube) | no | 0 / 0 | – | 65 / 28 | 0.9 cm |
| ILIAD (marker) | no | 0 / 0 | – | 16 / 0 | 0.3 cm |
| IRIS (pen) | no | 0 / 0 | – | 0 / 0 | 0.0 cm |
| CLVR, PennPAL | no scene | – | – | – | – |

**Headline (labelled): with answer-key placement within ±4 cm, 2 of 8 replay plain.**
**Reading, by the rule fixed before the run:**
- AUTOLab 12:46: its failure is placement (1 cm). Source (reconstruction or calibration) not separated.
- **GuptaLab 10:59, ILIAD, IRIS: not placement within ±4 cm on the table.** The object is never lifted anywhere on the grid.
- GuptaLab 11:02: lifts at one point only, and no container position then gives success.

**This changes §2.9's "still open" item.** The 2–4.5 cm offset in the small-object episodes is not what stops them.
Observations, not tested: IRIS's fingers touch the pen in none of 81 replays, and ILIAD's in 16 with never both fingers. That points at height
(the fingers closing above a short object) or the object's shape or size, not at a sideways error. The search moves objects only within the table plane.
GuptaLab 10:59 is gripped by both fingers in 28 replays but never lifted above 0.9 cm, so the grip itself fails.
Next is to find out why, from these replays, before any fix. Nothing here goes into a scene condition.
