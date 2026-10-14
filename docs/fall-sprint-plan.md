# Fall Sprint Plan: sign-of-life by late October (written 2026-10-08)

**Goal:** get from "no code" to a real, showable result before REU season, using about 22 long sessions (3–4 hrs each).
**Companion notes:** [[build-plan]] · [[plan-and-feasibility]] · [[Mellon notes on proposal]] ("quickest sign of life experiment — proof it can work")

## Headline result we're aiming for
> "Goal scripts extracted automatically from N real EPIC-KITCHENS clips drove a simulated Franka in RoboCasa to complete pick-and-place, giving X verified episodes. The **same scripts** also ran on UR5e / Kinova3 / IIWA. A SmolVLA fine-tuned on this data reaches Y% success."

## Defaults taken (from build-plan Open Decisions)
- RoboCasa365 (v1.0.1), robosuite @ master SHA, mujoco 3.3.1, `pip install -e robocasa --no-deps`
- LeRobot dataset format. **SmolVLA** (from `lerobot/smolvla_robocasa`) is the first training target. OpenVLA moves to later or becomes a derived-RLDS comparison.
- Closed-API VLM (Gemini) for extraction. No local perception stack yet.
- Task scope is pick-and-place only (reach / grasp / place / release).

## Cut until winter break (on purpose)
Contact stack (M5), asset generation (M6), OMPL planner (M3; interpolation/OSC is the baseline for now), VLM semantic filter, V-JEPA probe. Grasping uses a simple top-down grasp at the object's bbox. That floor is what the contact stack must beat later.

## Prep tonight (15 min)
- [ ] Start the RoboCasa asset download (lite set) and download 5–10 EPIC-KITCHENS videos + the annotation CSVs
- [ ] Get a Gemini API key

## Weekend 1: Oct 10–11
- **S1, environment (M0):** install the pin set; headless EGL; step a kitchen env and render 100 frames; trimesh-import probe (robosuite #798); `pip install ompl` import check. ✅ *Exit:* kitchen env renders frames headless.
- **S2, extraction probe (Risk 1 + 2):** cut 30–50 take/put clips from EPIC annotations; Gemini with a minimal pydantic GoalScript (verbs, objects, step times, instruction); hand-score against EPIC labels; match object nouns to RoboCasa categories. ✅ *Exit:* verb/object accuracy on ~40 clips + groundable-noun rate. **First real numbers.**

## Weekend 2: Oct 17–18
- **S3, scripted executor:** hand-written script → OSC waypoints (above object → down → close → lift → above target → down → open) on a stock pick-and-place task. ✅ *Exit:* one successful rollout video.
- **S4, make it a data generator:** 20 seeds, success predicate, record LeRobot episodes (+ wrist cam). ✅ *Exit:* ≥10 successful episodes on disk, success rate known.

## Oct 19–25 (3 sessions): **SIGN OF LIFE**
- S5: glue extraction → grounding (noun → RoboCasa category → place in scene) → executor. First clip → robot rollout.
- S6: batch over all clips; log the funnel: clips → valid scripts → grounded → executed successfully (`data_yield`).
- S7: funnel figure + rollout montage next to the source clips. **Send to Mellon.**

## Oct 26–Nov 1 (3): **one script, four arms** (M2, the central claim)
- S8–S9: rerun the same scripts on UR5e, Kinova3, IIWA; fix controller configs; log reachability failures.
- S10: per-arm success table + a test asserting scripts are byte-identical across arms.

## Nov 2–8 (3): **first VLA number**
- S11: SmolVLA fine-tune on stock RoboCasa demos (Risk 3, settles the training target). Let it run overnight.
- S12: scale engine data (more clips/seeds); fine-tune SmolVLA on engine episodes.
- S13: eval engine-data vs. equal-count stock demos vs. pretrained checkpoint.

## Nov 9–15 (3): **package it**
- S14–S15: fix the biggest leak in the funnel (likely grasp or grounding); rerun numbers.
- S16: 2-page results memo + figures; reusable 1-paragraph research description for REU statements.

## Nov 16–29: buffer / heavy weeks / Thanksgiving
Slack for slips. If ahead: VLM semantic filter, or preprint outline.

## Winter break
Contact stack (or the EPIC-Contact/HOPformer shortcut), OMPL planner vs. interpolation ablation, start the preprint.

## Rule if a session slips
Slide everything one session later. Do not cut S5–S7. The sign of life matters most.
