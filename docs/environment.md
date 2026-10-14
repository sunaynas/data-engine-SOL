# Environment — pins, install order, traps

Condensed from build-plan §6.1–6.3 and §6.5 (verified 2026-09-03) and experiment-protocol §7 (verified 2026-10-13). Upstream may have moved since then: pin what you actually install, and record the SHAs in `env/` and in every run manifest.

## Pin set (Python 3.11)

| Package | Pin | Note |
|---|---|---|
| robosuite | git `ARISE-Initiative/robosuite` master, SHA `5ce6643` (2026-07-11) | **Must be master.** PyPI 1.5.2 predates RoboCasa support and reports the same `__version__`, so a version check can't tell them apart. Check the SHA. |
| robocasa | git `robocasa/robocasa` main, SHA `4f8a298` (v1.0.1) | Not installable from PyPI (issue #177). |
| mujoco | 3.3.1 | Hard-asserted at `import robocasa`. |
| numpy / numba / scipy | 2.2.5 / 0.61.2 / 1.15.3 | robocasa `==` pins; numpy is hard-asserted at import. |
| lerobot | 0.3.3 | robocasa's own requirement. SmolVLA training may need a newer lerobot in a separate env; not an S1 problem. |
| ompl | `pip install ompl` (2.0.1 wheels, cp310–cp313) | Import check only. The planner is cut until winter. |

## Install order
1. robosuite from git at the pinned SHA.
2. robocasa with `pip install -e <path>/robocasa --no-deps` (its `==` pins don't co-resolve cleanly; this is the workaround LeRobot's own guide uses). Then install its remaining requirements by hand, respecting the pins above.
3. Assets via robocasa's download script. **Passing no `--type` downloads everything (~10 GB).** Types: `tex, tex_generative, fixtures_lw, objs_objaverse, objs_aigen, objs_lw`. Use the documented lite set unless told otherwise, and record exactly which object banks are on disk.

## Headless rendering
- `MUJOCO_GL=egl` (robosuite sets this by default), `has_renderer=False`, `has_offscreen_renderer=True`, and **`renderer="mujoco"`** (the default `mjviewer` imports `mujoco.viewer`).
- Set `MUJOCO_EGL_DEVICE_ID` explicitly. CUDA and EGL device ordinals are different enumerations; on a multi-GPU lab box the fallback can pick the wrong card.
- Confirm `nvidia-smi` shows GPU utilisation while rendering (robosuite #393), i.e. it isn't silently software-rendering.

## Traps
- **trimesh corrupts EGL frames** (robosuite #798, open). Importing trimesh after env construction clobbers the EGL context and puts noise in rendered images, invisible until a trained policy fails. Import trimesh at module top, before env construction, and keep asset work out of process. The M0 probe compares frame pixel statistics with trimesh imported before vs. after.
- **Object registries.** The env's `obj_registries` must match the object banks actually on disk (default `("objaverse", "lightwheel")`). A mismatch is skipped silently and ends in an `rng.choice([])` crash. Groundability numbers must be computed against the registries you actually have.
- **RoboCasa object MJCF is not robosuite's object format.** RoboCasa uses a `reg_bbox` geom and deletes robosuite's sites; placement collision checks are bbox-based, so a bad `reg_bbox` degrades placement quietly. (Matters later, for any new asset.)
- **robosuite 1.5 controller configs differ from 1.4:** config nests under `body_parts.arms.right`, `input_type: "delta"` replaces `control_delta`, and `input_ref_frame: "base"` is new (1.4 deltas were world-frame). Code copied from 1.4-era examples is silently wrong rather than broken.
- **IK:** use robosuite's MuJoCo-native `robosuite/utils/ik_utils.py::IKSolver`; the PyBullet backend is gone. No release of `mink` installs against this pin set.
- **MimicGen:** NVlabs MimicGen doesn't support robosuite ≥1.5 and pins mujoco 2.3.2. If it's ever needed, use the `robocasa-benchmark/mimicgen` fork.
- **Gripper sign convention:** raw robosuite is −1 open / +1 close; other ecosystems invert it. Before recording episodes (S4), read the convention off a stock RoboCasa365 LeRobot episode and fix it once in `ie_metrics/definitions.py`, together with the rotation convention and whether actions are deltas. A sign error doesn't crash; it trains a policy that grips at exactly the wrong moments.
