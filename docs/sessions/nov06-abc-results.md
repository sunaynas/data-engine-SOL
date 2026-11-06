# 2026-11-06: SimFoundry stand-in, constrained extraction, script-driven execution

Full write-up: `~/vla-project/summary-2026-11-06.md`. Per-task: `runs/a-recon-sam2gdino/report.md`, `runs/s2-probe-constrained-table.md`, `runs/c-goalscript-exec/report.md`.

## Numbers
- A: SimFoundry reached stage 14 on clip_A_task with Grounding DINO + SAM 2.1. 6 objects, including a separate cutting board mesh. The scene has no counter or sink, and 2 of 6 objects moved about 1.25 m while settling. Gemini about $2.13.
- B: valid scripts /45: Molmo2 constrained 43, Qwen constrained 34, Gemini 45. Object strict /45: 25, 11, 32. Destination /24: 15, 6, 12.
- B: a constant time with no model scores grasp 44/45/45 and release 45/45/45 at ±5/±15/±30. Grasp and release timing on this probe set can't rank models, including every earlier reported number.
- C: 29/40 on four hand-written scripts, by `_check_success()`; rice cooker negative control 0/10 as intended. 29 LeRobot episodes, 13,401 frames. Action replay passes 23/29.

## Versions
Branches: `nov-recon-molmo-goalscript` here, `sam2-gdino-standin` in SimFoundry (8aef5cb). GPU RTX 4090, driver 580.95.05. robosuite 5ce6643f, robocasa 4f8a2980. Model revisions in each run's manifest.

## What broke
Two OOMs in A from sharing the card with another user's 9.6 GB job. Stage 5 pruned the board as "near image boundary". Qwen's constrained replies loop to the token cap on 11/45 clips.

## What blocks the next session
- Probe clips need re-cutting with varied padding before timing means anything.
- Executor hasn't run an extracted script. It handles only sink and plate destinations.
- C's success rates have no held-out seeds.
- PandaOmron vs the fixed-base Franka in CLAUDE.md is still unresolved.
