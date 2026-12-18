# Results since the Dec 4 meeting (run Dec 8–11; literature Dec 18): one combined result

No meeting was held on Dec 11; this file and `results/2026-12-11/` are one result for the next meeting. Headline: DROID replay 1 of 8 plain, 2 of 8 with assist (was 0 of 8); kitchen clip rebuilt in Isaac Sim (B4). The "Numbers" section below is the Dec 8–10 baseline; the final state is under "Added Dec 11".

Full write-up, figures and commands: `results/2026-12-11/report.md` (one-page summary at the top, then one section per
item). This file is the short version for the planning notes. Every number was produced by a run this week; nothing was
estimated.

## What ran
- **A5:** DROID baseline. 8 episodes by a fixed selection rule (28 rejected, reasons recorded); 6 scene conditions ×
  plain / assist, under the fixed body-mapping rule and with bodies chosen by eye. `probes/a5_chain.sh`, `a5_chain_eye.sh`,
  `a5_c6.sh`, `a5_table.py`.
- **A1:** robot and gripper vs the video, every step (PennPAL, RAIL). Found and fixed the 2F-85 mount convention
  (`d1_droid_replay.py --mount-roll 45`).
- **A2:** depth vs the rendered robot: stereo and monocular, PennPAL plus all 7 A5 episodes that have a scene.
- **A3:** placement tolerance and friction sweep, 222 + 222 replays (both mounts).
- **A4:** friction/mass from Qwen3-VL (local), PennPAL and the A5 episodes.
- **B1:** SimFoundry seed spread per stage (6 / 7 / 8), 8 variants.
- **B2:** VLM-chosen colliders (EPIC 1096 × 3 seeds, clip B, PennPAL). **B3:** collider-based overlap in the
  multi-view fit (3 seeds).
- **B5:** frame sharpness, Restormer deblurring, clip B with the frame replaced (3 variants).
- **C:** CLAUDE.md updated (grasp retargeting from hand pose in scope); hand-pose inventory.

## Numbers (with denominators)
- **A5 success: 0 of 8 in every condition**, plain and with assist, by rule and by eye. Median grip-site-to-object
  distance at the grasp (by eye): mono 18.6 cm (n = 6), mono + known focal 15.6 (6), mono robot-ref 10.5 (5),
  stereo + snap 6.8 (4), stereo + snap robot-ref 6.7 (4), demo-calibrated 3.9 (4; upper bound, uses the demo).
  Tolerance along the closing axis (A3): +0.5 cm.
- **A5 losses before the replay:** 1 of 8 no scene (CLVR, stage 3 tilted floor); fixed body-mapping rule failed on
  4 of 7; the stereo snap mis-scaled objects in 5 of 6 stereo episodes (×0.67 to ×2.6).
- **A2, depth vs robot, 7 episodes:** stereo 0.6–15.5 % too far (median 4.6 %); monocular scene 1.11–2.05× too far
  (median 1.61×). Known focal changes the scene by s_K 0.88–1.09 only.
- **A1:** PennPAL arm within 1.0 cm in the image; RAIL arm 5.5 cm off. Mount fix: demo-calibrated PennPAL 7 of 7
  forces (last week 3 of 7).
- **A3:** μ 0.5–1.5 all succeed in the demo-calibrated scene; tolerance +0.5 cm along the closing axis.
- **A4:** VLM friction/mass: A5 0 of 24 → 0 of 24; PennPAL demo-calibrated 3 of 3 → 2 of 3. Same tape: rubber μ 1.2
  or plastic μ 0.5 depending on the crop.
- **B1 (5 objects):** stage 7 seed changes box size > 2.4 % on 4 of 5 objects (up to 30 %); stage 6 on 5 of 5
  (up to 59 %); stage 8 on 0 of 5. Identical re-run: strainer moved 9.2 cm / 126° (stage 8 not repeatable). Scene
  IoU after settle moves +0.10 on the identical re-run.
- **B2:** EPIC 1096 IoU after settle, VLM − rule: −0.04 / +0.09 / +0.05. PennPAL single hull 0 of 12.
- **B3:** deepest start overlap 53.3 → 1.8 mm; objects moved 0 / 2 / 1 (last week 3 / 3 / 2).
- **B5:** chosen clip B frame ranks 2,002 of 2,300 in sharpness; Restormer +6 %. Clip B frame replaced, settled objects / moved > 2 cm: control 3 / 0, Restormer 4 / 3, frame 434 (sharpest within ±0.5 s, a different view) 7 / 4; one run each. Held-out multi-view IoU (the rule's main number) not measurable on clip B.

## Versions
- data-engine-SOL branch `nov-recon-molmo-goalscript`; per-item SHAs in the report. SimFoundry local `be61fc8`
  (per-stage seeds) on `f48fcab`, `fce4672`.
- RTX 4090 24 GB, driver 580.95.05; shared (another user on the card at the start and in several windows).
- Paid API $0 (`SPEND_CAP=0`). Downloads: 7 DROID episodes (103 MB), Restormer weights (104 MB). GPU ≈ 6.3 h total, incl. waits for our own lock
  (`probes/gpu_summary.py`).

## What broke
- The GPU lock was held for ~1 h by an orphaned `nvidia-smi` sampler; three jobs started next to another user's
  process. Fixed: re-check after taking the lock, sampler closes the lock descriptor (`a065ead`, `6b8b316`).
- `body_hull_box` failed on box-only colliders (B2) → fixed `150661e`. Full SVD in `r3_env_fit.py` OOM on 63k points →
  reduced SVD `9ea5cda`.
- SimFoundry: stage 7 was never seeded, and stage 8's seed reached only the first object (fixed in `be61fc8`).
- An earlier report claim (A2 focal error explains the mono error) was wrong and was corrected in the report.

## What blocks the next session
- **Monocular depth scale on EPIC** (no robot for reference); this is the main blocker for EPIC grounding.
- Snap free scale (cap or mask-extent scale), and body mapping by label → both need a fix before another DROID batch.
- Hand pose: MANO license (HaMeR / WiLoR). B4: no longer blocked, done Dec 11 (below). RealVDeblur: > 2 GB base model.

## Added Dec 11 (night): replay and B4
- **DROID replay: 1 of 8 plain, 2 of 8 with assist** (c17; was 0 and 1). Plain success AUTOLab 12:38 holds in 4 of 8 runs with the cup moved 0.5 cm. Frame-0 video only.
  What changed: contacts (F10), mesh width (F13), resting face and heading (F15), thin-object colliders (F16). Dropped: F11. Invalid: O1 oracle calibration.
- **Blocks more successes:** in 4 scenes the object is 2-4 cm from where the jaws close (placement vs calibration not separated); AUTOLab 12:46's plain grip slips;
  CLVR and PennPAL have no stereo scene in these conditions and count as failures.
- **B4:** done on the kitchen clip (1 clip, 1 run, 350 frames, local Qwen, $0). Background + 5 objects load in Isaac Sim and line up with the video by eye. Splat fit to the cleaned training frames: median 24.3 dB (63 of 315 frames). Faults: invented surfaces at the sink, smeared cupboard door, wok falls 18.7 cm in the settle, background has no collision. First attempt failed on pyarrow/NumPy in the `void` env (pinned 21.0.0).

## Added Dec 18: literature on replay (no new runs)
- Read 5 papers on replaying robot trajectories in reconstructed scenes (`results/2026-12-11/decision-log.md` §5). High DROID replay rates come from searching placement with the replay outcome or trajectory (excluded by our rules) or from small or unspecified denominators; none reports a cm-level tolerance. SceneRig reports SimFoundry at 9 of 25 replays on their rig.
- Correction: the cube/pen "robot side, not the object" reading is 2 objects, post hoc; placement vs calibration stays not separated.
