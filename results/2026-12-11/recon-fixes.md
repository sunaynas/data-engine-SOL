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
