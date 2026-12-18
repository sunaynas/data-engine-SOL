# Decision log: DROID replay test, placement error (Dec 9–11)

This log records why each approach was tried, what it showed and why it was kept or dropped. Every claim points to
the file, run or commit it comes from. Full rules and tables are in [recon-fixes.md](recon-fixes.md). Literature claims
are quoted verbatim from sources checked on Dec 11 (§3). Nothing here was pushed.

## 0. The test and the fairness rules (fixed before any of this)
- **Test.** Reconstruct a DROID scene from one stereo frame (frame 0), rebuild it in MuJoCo, and replay the real robot's
  recorded joint motion in it. It passes if the object ends up in the container. Two runs per scene: plain physics, and with
  the grasp assist (a weld at grasp). The gripper is the §4b gripper: 40 N per pad, `--arm-gravcomp`, binary grip, `--mount-roll 45`.
- **The demo is the answer key.** The demo's robot motion only *grades* a scene and is never used to *build* it, because
  the target domain (EPIC-KITCHENS) has no robot. Grasp retargeting is not used in DROID.
- **Rules come before results.** Each fix's rule and pass criterion is committed before its code or result. The rule
  commits are listed below.
- **Calibration fairness (stated Dec 10):**
  - Using the robot to *check* the calibration is fair.
  - *Correcting* the scene with the robot is fair only from frame 0, before the demo moves. A real robot knows its start
    pose and can see itself. It must be reported as a separate condition, never replacing the baseline.
  - Fitting a correction from the object errors at grasp (e.g. applying the −1.8° yaw from §2.5) would be cheating,
    because it tunes the scene to the answer key.

## 1. Where we are
| condition | what it adds | plain / assist (8 episodes) | median grip-site-to-object at grasp |
|---|---|---|---|
| c8 | F1, stereo depth scale | 0 / 0 | 6.6 cm |
| c11 | + F4–F8 scene assembly (tilted table, objects rest on a face, refit, height scale) | 0 / **1** | 4.9 cm |
| c12 | c11 + F9 frame-0 silhouette calibration | 0 / 0 | worse in every scene |
| c13 | c11 + F10 several contact points per object | 0 / 1 | – |
| c14 | c13 + F11 recorded gripper closing | 0 / 0 | – |
| c15 | c13 + F13 object width from the mask | 0 / 1 | – |
| c16 | c15 + F15 resting face and heading from the mask | **1 / 2** | – |
| c17 (**best**) | c16 + F16 thin objects get 4 collision slices | **1 / 2** | – |

The remaining problem is placement. At grasp time, the reconstructed objects sit 3.89 cm rms (horizontal) from where the real
gripper actually closed. A parallel gripper tolerates about 1–2 cm.

## 2. Decisions, in order

### 2.1 Scene-assembly fixes F4–F8: kept (c11)
- **Why tried.** The error breakdown (commit `975dbbd`) found three problems: the fingers close 0.8–1.8 cm above every
  object, the table box is too low, and the cubes slide 2–3 cm before the grasp.
- **Rules** `7fff58a`, `11fcc68`, `29f8cc3`. **Result** `9cb6d1e`, `9b7b6ad`.
- **What it showed.** The pads lift the object in 4 of 5 intact scenes (was 1 of 5). Objects move 0–0.5 cm in the settle (was 2.4 cm).
  First assisted success (GuptaLab 10:59), and the first plain carry (AUTOLab 12:38, released 7 cm outside the container).
- **F8's own hypothesis was refuted.** Its shift is ≤ 1.3 cm, but the scene gains were kept.
- **Decision.** c11 is the baseline. The remaining failures come from where objects are placed, not from their shape or how they rest.

### 2.2 "The open cup pushes the fit back along the camera ray" (hypothesis H): refuted
- **Why tried.** The grasped cups sat 5–6 cm along the camera ray from the real grip.
- **Rule** `16045c1`. **Result** `c6d912a` (`runs/fix/container_offset.json`).
- **What it showed.** The cup with 80 % of its points seen through the opening is placed *correctly* (−0.7 cm).
  Containers are within 0.1–1.2 cm along the ray, except one at 4.1 cm.
  About 2.6–2.8 cm of the cups' 5–6 cm is the metric itself: the gripper closes on the near wall, not the centre.
  That leaves about 3 cm unexplained.
- **New finding.** The sideways error has **the same sign in all 10 objects** (median −1.8 cm). That is a systematic bias, not noise.

### 2.3 What kind of bias is the sideways one? Inconclusive
- **Rule** `8c2af09`. **Result** `b591fa4` (`runs/fix/sideways_models.json`).
- **What it showed.** Three models were fitted:
  - A constant shift brings rms from 3.89 cm to 3.06 cm out of sample.
  - A 1.8° camera yaw brings it to 3.09 cm.
  - A gripper-frame yardstick offset makes it worse (4.57 cm).
- **Decision.** With n = 10 the first two cannot be told apart. The yardstick (metric) is probably not the cause.
  The next test had to measure the calibration directly on the robot, not on the objects.

### 2.4 Is DROID's calibration the cause? Direct frame-0 arm check: does not explain it
- **Why tried.** The literature says DROID's calibration is imperfect (§3), and the bias looked like a small yaw.
- **Rule** `5663acc`. **Result** `da95790` (`runs/fix/calib_arm.json`).
- **What it showed.**
  - In AUTOLab and IRIS (3 of 5 scenes), the calibrated robot already matches the stereo view of the arm to within 0.7–1.0 cm.
    Correcting it barely moves the objects, and their sideways errors stay.
  - In GuptaLab (2 scenes, same camera), the arm is off by 3.5 cm. Correcting it overshoots the objects by 6 cm.
  - Overall rms got worse: 3.89 → 4.56 cm.
- **Decision.** The calibration does not explain the bias in 3 of 5 scenes, so the bias is likely ours (reconstruction).
  - **Caveat.** The arm was checked with the same stereo depth that places the objects, so a stereo error shared by both
    would not show up.

### 2.5 Where does the error enter the pipeline? It is in the raw stereo points
- **Commit** `934ace6`.
- **What it showed.** The raw stereo centroid of each object is already off sideways by the same amount as the fitted
  mesh (within 0.3 cm; 1.1 cm for the pen). The mesh fit is not the cause.
- **By eye (Dec 10).** The masks sit on the objects. But the robot drawn from its recorded joints with the
  calibration sits **left of the real robot** at the grasp (GuptaLab, IRIS).

### 2.6 F9: frame-0 robot-silhouette calibration: refuted
- **Why tried.** Following 2.5, refine the calibration by aligning the drawn robot with SAM 3's mask of the real robot at
  frame 0 (fair by §0).
- **Rule** `2f6c63c`. **Result** `da63759` (`runs/fix/calib_sil/`).
- **What it showed.** The alignment itself worked: IoU rose in 4 of 5 scenes, including at the grasp frame the fit never saw
  (0.58–0.79 → 0.71–0.85). But objects ended farther from the real gripper (rms 3.89 → **5.72 cm**), and c12 scored 0 of 8
  both ways.
- **Why it failed (interpretation).** Whole-robot IoU is dominated by the large links near the camera. A correction that
  improves them can move the table region the wrong way. GuptaLab 11:02 also failed outright: the robot is barely visible at
  frame 0 and SAM 3 missed it (IoU 0.09).
- **Decision.** F9 is kept as an option (`--cam2base-json`), off by default. c11 stays the baseline.

### 2.7 Is the stereo itself shifted? Stereo self-consistency check: no, and the "sideways error" is partly the metric
- **Why tried.** §2.5 put the error in the raw stereo points. The cheap remaining candidates were the wrong lens, a
  stereo shift, or the calibration. The decisive test locates the real gripper in the camera's own 3D at the grasp
  frame, with no calibration involved.
- **Rule** `a796634` plus two amendments (the base was picked up instead of the fingers). Amendment 2 came **after** one valid number was seen
  (IRIS −0.7 cm; +0.6 after it).
  **Result:** recon-fixes.md, "Stereo self-consistency check: result".
- **What it showed.**
  - The lens is right in all 5 scenes.
  - Against the real fingertips, the mean sideways error is −1.8 cm, against −1.9 cm with the calibrated robot. So by
    the rule, the calibration is **not** the cause.
  - **Corrected Dec 11:** that verdict holds only for the cups. The mean hid that for the cube and pen the replayed robot
    itself is 0.9 and 2.5 cm sideways of the real fingers (see 2.9).
  - Per scene, cube and pen sit within 0.7 cm of the real fingers. The cups are 3.3–3.8 cm off because the real robot
    grasps the **rim**, one radius from the centre.
- **Decision.**
  - Stop treating "object centre vs grip site" as the placement error for cups: it is not an error there.
  - Small objects: stereo is right; a 1–2 cm robot-side offset remains.
  - Next: grade containers against the real fingertips at release, to find why carried cups land outside.

### 2.8 Why do carried cups land outside? Release check: the container is right; the cup sits ~3 cm too far
- **Corrected Dec 11: the "3 cm too far" part is wrong.** It compared positions at the close *command*, while the arm still moves 3-4 cm before
  the real gripper closes. The container result stands. The cause was the mesh shape (2.9).
- **Rule** `fd6cfa9`. **Result:** recon-fixes.md, "Release check: result". The GPU was checked free before running.
- **What it showed.**
  - In no scene is the container misplaced relative to the real robot.
  - AUTOLab 12:38: the real fingers held the cup 3.8 cm from its centre (rim grasp) and let go 4.0 cm from the
    container's centre, so the real cup was centred over the container.
  - In the sim, the cup starts 5–6 cm from where the fingers close. The fingers drag it about 3 cm inward, so it is
    carried about 3 cm off from the real cup and lands outside the container.
  - Cube and pen (GuptaLab 11:02, IRIS) fail earlier: they are never lifted.
- **Decision.** The cup failures come from one remaining reconstruction error: the grasped cup sits about 3 cm too far
  along the camera ray. This is the "2.5–3.1 cm unexplained" from §2.2. Fixing it is the next step. The container,
  calibration and stereo lens are ruled out.

### 2.9 The meshes were too narrow, and some were upside down: F13, F15 (first plain success)
- **Why tried.** The same orange cup was rebuilt 4.9 cm wide in one episode and 6.7 cm in another. Rule `63f7d24` (measure M1 first).
- **Evidence.** Mask width / mesh width was 1.12-1.52 on all 10 cups and cubes; two cups stood upside down (overlays, by eye). The fixes use
  frame 0 only. Mask IoU of the cubes went from 0.61-0.71 to 0.94-0.95.
- **Result.** c16/c17: 1 of 8 plain, 2 of 8 assist (c11: 0 and 1). The plain success holds in 4 of 8 runs with the cup moved 0.5 cm.
- **Also tried.** F10 (cubes crept on one contact point; kept, physics was wrong without it). F11 (recorded gripper closing; dropped, it lost a success).
  O1 (oracle calibration from demo frames; invalid, it failed its own check, so no replay was run with it).
- **Still open.** In 4 scenes the object is 2-4 cm from where the jaws close. Calibration vs placement is not separated there.

## 3. Literature: DROID calibration is known to be imperfect (verified Dec 11)
Each claim below was checked against the source text on Dec 11. Quotes are verbatim.

| source | what it says (verbatim) | what it supports |
|---|---|---|
| DROID paper, Khazatsky et al., [arXiv 2403.12945](https://arxiv.org/abs/2403.12945) §III-B | "they perform extrinsic camera calibration using a checkerboard and the OpenCV calibration algorithm"; calibration "may not always be accurate due to factors such as checkerboard misalignment, inconsistent lighting" | The dataset's own authors say the original calibration can be wrong. They give no accuracy figure. |
| [KarlP/droid](https://huggingface.co/KarlP/droid) (the calibration we use) | "The original DROID release included noisy camera calibrations."; "higher-accuracy camera calibrations (for 36k episodes)" | Our calibration is the post-hoc improved one. The page gives no method or error figures for it. |
| CtRNet-X, Lu et al., [arXiv 2409.10441](https://arxiv.org/abs/2409.10441) §IV-E | on "10 video episodes from DROID": "the average IoU of the rendered robot mask is 0.0186, demonstrating that the extrinsic calibration is prone to having errors"; their method: "average IoU of 0.8356" | Original DROID extrinsics can be badly off (small sample: 10 episodes). |
| "Unify Robot Actions in Camera Frame" (method: CalibAll), Xie et al., [arXiv 2511.17001](https://arxiv.org/abs/2511.17001) App. D, Table 6 | 20 DROID scenes, 14 refined: "the average position error was only 4.4 cm, with a rotation error of 3.9°"; "The ground truth in DROID sometimes exhibits errors" | An independent calibration differs from DROID's recorded one by about 4 cm / 4° on average. This is a *disagreement* between the two, measured against DROID's own extrinsics, not an error against a true value. |
| 3DROID, Cho et al., [arXiv 2610.01744](https://arxiv.org/abs/2610.01744) §3.3, §4.1 | "DROID camera poses can be noisy"; "Four released scenes contain all-zero DROID intrinsics"; "retains 114 scenes under the refined pose source and 80 under the shipped one" | More scenes are usable with refined poses than with the shipped ones. |

**Retracted citation.** The Dec 9 notes cited "Checkerboard No More" (arXiv 2611.41721) for "two good calibrations
of the same DROID views disagree by ~1.4 cm / 1.6°". Checked on Dec 11, that paper is **withdrawn** ("Accidental public
upload of an unfinished internal group draft"), and its abstract does not mention DROID or those numbers. The figure
came from a search-result snippet, not the paper. It was removed from [recon-fixes.md](recon-fixes.md) and must not be presented.

**How it bears on our results.**
- The literature backs "DROID extrinsics can be off by a few cm and degrees". Our GuptaLab arm check (3.5 cm) fits that.
- But the literature does not explain our bias. In 3 of 5 scenes our arm check says the calibration is fine (§2.4), and
  the one fair correction we tried made placement worse (§2.6).
- So we cannot claim "the remaining error is calibration". The honest claim is: "part of the DROID placement error may be
  calibration (literature, GuptaLab); in the other scenes the error is already in our stereo points".

## 4. Open: what changes next (not yet decided)
Candidates, in the order they could be justified:
1. *(Done Dec 11, see 2.7.)* **Check the stereo pipeline for a sideways bias.** Possible causes:
   - left/right lens mix-up or rectification;
   - the depth reference frame not being the left lens;
   - an offset in the depth-to-mask resampling.

   It runs on CPU and needs no downloads. It fits §2.5: the error is in the points, and the arm and the objects share
   the same depth.
2. **Calibrate from the gripper only, at frame 0.** This is fair, but at frame 0 the gripper is far above the table,
   so it may not fix the offset at the table.
3. **Calibrate from frames where the gripper is near the table.** This would be more accurate, but it uses the demo,
   so it would only be reported as a separate "oracle calibration" condition, labelled as such.
4. **Present c17 as is**, with §3 as context.

When one is chosen, add a section here: what was chosen, why, the rule commit and the result.

## 5. How others get replay to work (read Dec 18; HTML versions on arXiv, excerpts verbatim unless marked [summary])
Context for §4. Asked: is our "object is off" diagnosis sure, and how have others fixed it?

**Correction first.** On Dec 18 I told the user, in chat, that the cube and pen offset is "on the robot side, not the object". That
overstates §2.7: it rests on 2 objects, read after the data were seen, and O1 failed its own check. The standing claim is still §2.9's:
calibration vs placement is **not separated** in the 4 small-object episodes.

| paper | DROID? | replay result | how placement is made to work |
|---|---|---|---|
| RoboSnap, [arXiv 2607.06699](https://arxiv.org/abs/2607.06699) §4.2 | yes, DROID extrinsics as-is ("we use the camera–robot extrinsics provided by DROID dataset for trajectory replay", §3.3) | 5/5 scenes ("succeeds if the gripper grasps the intended object" + moves it to the target); App. C 30 cases, 73.3–83.3 % [summary] | Image only: "object placement is determined by the recovered layout"; replay is a probe. Says ReBot instead "uses gripper poses extracted from real-world trajectories to determine object placement" |
| WorldMirror, [arXiv 2610.31834](https://arxiv.org/abs/2610.31834) §4.4 | yes, "without any trajectory modification" | "100% on the evaluated demonstrations" vs 40 %; episode count and success rule not found | Camera pose refined by a render-to-image objective; objects fitted to masks; base from "the recorded camera-to-base extrinsics". Failure-driven re-reconstruction ("identifies the replay failure"); ablation on one task: without feedback refinement, final error 33.86 vs 2.34 cm |
| Agentic Real2Sim, [arXiv 2607.19190](https://arxiv.org/abs/2607.19190) §III–IV | yes, 500 random episodes, all in the denominator | 48.4 % success, 5.6 % partial, 46.0 % failed; success = VLM judges score ≥ 8/10 vs real keyframes | **Searches object shifts in sim until the replayed grasp works** ("tests small shifts of the manipulated object and retains the placement that produces a successful grasp"); "optimizes the robot base pose against the robot mask" |
| R2S-Eval, [arXiv 2609.03276](https://arxiv.org/abs/2609.03276) App. B | no (own humanoid) | 97.8 % over 3445 replays | Per-task offsets tuned by replaying a few trajectories; on failure, resample ±1 cm / any yaw, up to 8 tries. "Replay outcomes are sensitive to small initialization errors because slight pose deviations may alter contact timing." |
| SceneRig, [arXiv 2610.28585](https://arxiv.org/abs/2610.28585) App. C.5 | no (own bimanual rig, ChArUco calibration) | 20/25 vs **SimFoundry 9/25**; 11/25 without its Move step | Bounded pose search on visual scores (mask/depth, DINOv2 yaw) plus physics checks; no replay retries |

**What this means for us.**
- Those reporting high DROID replay either (a) search object placement using the replay outcome (Agentic Real2Sim) or the robot's
  trajectory (ReBot, per RoboSnap), i.e. the answer key we forbid in §0, or (b) give small or unspecified denominators (RoboSnap 5
  scenes, WorldMirror count not found). Only RoboSnap states it uses DROID extrinsics as-is and no repair; 5/5 there is not comparable to our 8 at a 0.5 cm tolerance without its scenes.
- Nobody reports a cm-level sensitivity study or measured object error against ground truth tied to replay success. R2S-Eval states the sensitivity in words.
- Base/camera refinement against the robot mask (Agentic Real2Sim, WorldMirror) is what our F9 tried; F9 made placement worse (§2.6). The papers do not say which frames they fit, so it is not clear they avoid the same trap.
- Not read verbatim: WorldMirror end of §4.5 and §5, Agentic Real2Sim end of §IV-E and §V, SceneRig middle (§4.3–§5.2, App. B).
