# Build Plan: Intent Engine data-generation repo

**Status:** pre-implementation. Written 2026-09-03 to be argued with, not executed.
**Companion notes:** [[architecture]] (the *why* — design rationale, unchanged) · [[research-proposal]] · [[plan-and-feasibility]] · [[open-questions-and-risks]] · [[platform-and-sim-choice]]

This document is the *how*. It assumes [[architecture]]'s core principle (imitate intent, not motion) and the two-stream transport/grip split, and does not re-argue them. Where verification contradicts a decision recorded in [[architecture]] or [[platform-and-sim-choice]], it is flagged as **CONTRADICTS PRIOR DOC** and the evidence is given.

Everything below labelled **CONFIRMED** was read from actual repository source, a real issue thread, or an official model card on 2026-09-03. Everything labelled **UNCONFIRMED** could not be verified and is a seam, not a dependency. Nothing here is inferred from priors about how these libraries "usually" work.

---

## 0. Executive summary — what changed after verification

Seven findings that alter the plan as briefed. In descending order of consequence.

**1. RoboCasa365 does not emit robomimic HDF5. It emits LeRobot.** RoboCasa v1.0 ("RoboCasa365", released 2026-02-18, `robocasa/robocasa@main`) switched its dataset format to LeRobot parquet + mp4, added `lerobot==0.3.3` to `install_requires`, and vendored robomimic's utilities in-tree (`robocasa/utils/robomimic/*`) so the robomimic *package* is no longer required. Only the archived v0.2 docs say "RoboCasa datasets follow the convention of robomimic `.hdf5` files." **CONTRADICTS PRIOR DOC** — the brief's "inherited machinery: robomimic's HDF5 layout for datasets" describes RoboCasa v0.2, not the current release. See §6.1.

**2. That, in turn, undermines OpenVLA as the training target.** OpenVLA's own README states a **~27 GB minimum** for LoRA fine-tuning — above a 4090's 24 GB. The repo has been frozen since 2025-03-23 and its authors redirect to OpenVLA-OFT, whose documented floor is **25.6 GB** — *worse*. Meanwhile π₀/openpi's README names the RTX 4090 explicitly for LoRA ("> 22.5 GB"), SmolVLA trains at ~10–16 GB, both consume LeRobot natively, and **a `lerobot/smolvla_robocasa` pretrained checkpoint already exists**. See §6.6 and Open Decision 4. This is the single highest-value question in the document.

**3. Stage B's runtime asset insertion is a supported extension point, not a fight.** RoboCasa hardcodes `hard_reset=True` and `load_model_on_init=False`, so `_load_model()` re-runs and the entire MJCF is recompiled **on every `reset()`**. Objects can change per episode with no env rebuild. The object registry is a plain module-level dict that accepts runtime insertion, and `model_folders` accepts absolute paths. This is the best news in the verification. See §6.2.

**4. MimicGen does not plan motion. It linearly interpolates.** `mimicgen/datagen/waypoint.py` bridges subtask segments with `interpolate_poses()` — literal linear position interpolation plus axis-angle SLERP — then executes and filters failures. Zero collision checking, zero replanning. If the engine inherits this, the "the robot re-derives its own motion" claim reduces to "MimicGen with a different waypoint source." **The planner is not an engineering convenience; it is the contribution.** See §6.3 and Pushback A.

**5. OMPL is now `pip install ompl`.** Official PyPI wheels since 2026-04 (latest 2.0.1, 2026-06-23), nanobind-based manylinux builds for cp310–cp313. The historic objection to OMPL — the multi-hour Boost.Python binding build — is dead. Combined with `planseqlearn`'s existing robosuite+OMPL reference implementation, a real collision-free planner went from "am I writing one?" to roughly 300 liftable lines. See §6.3.

**6. Three or more mutually incompatible CUDA/Python environments are unavoidable**, and one of them (asset generation, TRELLIS.2-4B at "at least 24 GB") is at or slightly past the 4090's limit. Plan for containers and file-based handoff from day one — which offline batch processing wants anyway. See §6.4 and §6.5.

**7. `robosuite` from PyPI will not work.** RoboCasa365 requires robosuite from git **master**; the commit adding RoboCasa support (`6c10ef2`, 2026-02-11) landed *after* the `v1.5.2` tag and PyPI upload. Both report `__version__ == "1.5.2"`, so a version check cannot distinguish them. See §6.1.

---

## 1. The goal script schema

This is the contract every stage speaks and the most expensive thing to change later, so it is specified first and criticised immediately after.

### 1.1 Design commitments

Six decisions, each of which could have gone the other way:

| Decision | Choice | Rationale |
|---|---|---|
| Timing primitive | **Frame index is canonical; seconds are derived and stored** | Perception operates on frames; seconds survive re-encoding and fps changes. Storing both costs nothing and prevents an entire class of off-by-one bug. `fps` and `frame_count` live on the clip record so seconds are always recomputable. |
| Event timing | **Interval, not instant** — every event carries `frame` plus `frame_lo`/`frame_hi` | A contact frame from a state-transition detector is inherently a window. Collapsing it to a point discards the uncertainty that Stage C needs and that the ±2-frame evaluation protocol measures. |
| Spatial frame | **Object-local, normalized to the object's oriented bbox** | This is the only representation that survives grounding to a *different* asset. A contact point in camera or world coordinates is meaningless once the pot becomes a digital cousin. Every spatial quantity carries an explicit `frame` tag; there is no implicit frame anywhere. |
| Confidence | **Per-element, alongside the element, with its producer** | A script-level confidence is uninterpretable. Each field that a model produced carries `{value, confidence, source}` so downstream filters and the metrics layer can threshold per-component, and so an ablation can swap one producer without touching the schema. |
| Ungroundable arguments | **Represented, never deleted** | Stage B *annotates*; it does not filter. An argument that fails to ground gets `resolution.branch = "discarded"` and stays in the file. This is what makes `grounding_rate` honest — the denominator cannot silently shrink. |
| Versioning | **`schema_version` (semver) at the top, plus a `producer` block per record** | Additive fields bump minor; any change to an existing field's meaning bumps major and gets a migration under `ie_core/migrations/`. The producer block records the git SHA and model IDs of whatever wrote it, so a script found on disk in six months is interpretable. |

### 1.2 The schema

Two documents, not one. `GoalScript` is Stage A's output and is *immutable* thereafter. `GroundedScript` wraps it with Stage B's resolutions. Stage C consumes only `GroundedScript` and writes nothing back. This separation is what lets the invariant test in §2.3 assert byte-identity of the script across two different robots.

```jsonc
// GoalScript — Stage A output. Robot-free by construction.
{
  "schema_version": "1.0.0",
  "script_id": "ek-P01_04-000517",
  "clip": {
    "corpus": "epic-kitchens-100",
    "video_id": "P01_04",
    "start_frame": 517, "end_frame": 903,
    "fps": 59.94,                      // source fps; frames are indices into the SOURCE video
    "resolution": [1920, 1080],
    "intrinsics": {                    // nullable; from MoGe-2 or corpus metadata
      "fx": 1462.9, "fy": 1462.9, "cx": 960.0, "cy": 540.0,
      "source": "moge2-vitl", "confidence": 0.61
    }
  },

  "entities": [                        // every object referenced by any step, declared once
    {
      "entity_id": "e0",
      "noun": {"value": "pot", "confidence": 0.93, "source": "qwen3vl-8b-fp8"},
      "noun_alternatives": ["saucepan", "pan"],   // for retrieval fallback in Stage B
      "track": {                                  // where it is, over time, in the source video
        "mask_ref": "masks/ek-P01_04-000517/e0.rle.npz",
        "source": "sam3.1",
        "visible_frames": [[517, 640], [672, 903]],   // gaps are occlusion
        "confidence": 0.88
      },
      "geometry": {                     // metric estimate, for Stage B scale matching
        "bbox_extent_m": {"value": [0.24, 0.24, 0.16], "confidence": 0.42,
                          "source": "moge2-vitl+mano-scale-anchor"},
        "frame": "object_local"
      },
      "role": "manipuland"              // manipuland | target | fixture | distractor
    },
    {
      "entity_id": "e1",
      "noun": {"value": "stovetop", "confidence": 0.97, "source": "qwen3vl-8b-fp8"},
      "role": "target",
      "track": {"mask_ref": "masks/ek-P01_04-000517/e1.rle.npz", "source": "sam3.1",
                "visible_frames": [[517, 903]], "confidence": 0.95}
    }
  ],

  "steps": [
    {
      "step_id": "s0",
      "verb": {"value": "reach", "confidence": 0.91, "source": "qwen3vl-8b-fp8"},
      "args": {"object": "e0"},
      "t": {"frame": 517, "frame_lo": 512, "frame_hi": 529,
            "seconds": 8.625, "source": "qwen3vl-8b-fp8", "confidence": 0.74},
      "approach": {                     // NOT a tool-frame axis — a scene-frame direction of travel
        "direction": {"value": [0.12, -0.87, 0.48], "confidence": 0.55},
        "frame": "object_local",        // unit vector FROM which side the hand arrives
        "source": "wilor-wrist-trajectory"
      }
    },
    {
      "step_id": "s1",
      "verb": {"value": "grasp", "confidence": 0.96, "source": "hand-object-contact-state"},
      "args": {"object": "e0"},
      "t": {"frame": 604, "frame_lo": 602, "frame_hi": 607,   // ±2-frame window, per HiCE protocol
            "seconds": 10.077, "source": "hand-object-contact-state", "confidence": 0.83},
      "contact": {
        // Deliberately RICHER than a bare point — see §1.3 critique.
        // Everything object-local and normalized to the oriented bbox, so it
        // transfers to a digital cousin of different absolute size.
        "point_norm":    {"value": [0.51, 0.02, 0.63], "confidence": 0.67},
        "surface_normal":{"value": [0.0, -1.0, 0.0],   "confidence": 0.58},
        "principal_axis":{"value": [0.0, 0.0, 1.0],    "confidence": 0.49},
        // ^ the local axis of the grasped feature (a handle's long axis). Stage C
        //   collapses (normal, principal_axis) -> approach + roll. Stage A must not.
        "extent_norm":   {"value": 0.09, "confidence": 0.44},
        // ^ the object-relative size of the grasped feature. NOT a gripper width.
        "frame": "object_local",
        "source": "wilor+sam3.1-intersection",
        "occluded_at_contact": true     // honesty flag; drives a downstream filter
      }
    },
    {
      "step_id": "s2",
      "verb": {"value": "place", "confidence": 0.88, "source": "qwen3vl-8b-fp8"},
      "args": {"object": "e0", "target": "e1"},
      "t": {"frame": 812, "frame_lo": 799, "frame_hi": 830,
            "seconds": 13.547, "source": "qwen3vl-8b-fp8", "confidence": 0.61},
      "spatial_relation": {
        "relation": "on",               // on | in | under | near | against
        "target_region_norm": {"value": [0.34, 0.62], "confidence": 0.40},
        "frame": "target_surface_uv"    // 2D, on the target's support surface
      }
    },
    {
      "step_id": "s3",
      "verb": {"value": "release", "confidence": 0.94, "source": "hand-object-contact-state"},
      "args": {"object": "e0"},
      "t": {"frame": 848, "frame_lo": 846, "frame_hi": 851,
            "seconds": 14.148, "source": "hand-object-contact-state", "confidence": 0.86}
    }
  ],

  "language": {
    "instruction": "put the pot on the stove",
    "source": "qwen3vl-8b-fp8", "confidence": 0.90
  },

  "producer": {
    "pipeline_git_sha": "a1b2c3d",
    "components": {
      "verb_and_steps": "qwen3vl-8b-fp8@2026-08",
      "contact_state": "100doh-hand_object_detector@2020",
      "hand_pose": "wilor@2026-03",
      "segmentation": "sam3.1@2026-06",
      "depth": "moge2-vitl@2025-07"
    },
    "created_at": "2026-09-03T14:22:00Z"
  }
}
```

```jsonc
// GroundedScript — Stage B output. Wraps, never mutates.
{
  "schema_version": "1.0.0",
  "grounded_id": "ek-P01_04-000517.g0",
  "goal_script": { /* verbatim GoalScript, byte-identical */ },
  "scene": {
    "sim": "robocasa",
    "layout_id": 17, "style_id": 42, "split": "pretrain",
    "seed": 20260903
  },
  "resolutions": [
    {
      "entity_id": "e0",
      "branch": "generated",            // exact | cousin | generated | discarded
      "asset": {
        "kind": "mjcf",
        "category": "gen_pot_a1b2c3",
        "registry": "gen",
        "mjcf_path": "robocasa/models/assets/objects/gen/gen_pot_a1b2c3/gen_pot_a1b2c3_0/model.xml",
        "provenance": {
          "method": "embodiedgen-v2",
          "source_crop": "crops/ek-P01_04-000517/e0_f604.png",
          "scale_m": 0.24, "mass_kg": 0.68, "friction": [0.95, 0.3, 0.1],
          "properties_source": "vlm-inferred",     // NOT measured. see §6.4
          "collision": {"method": "coacd", "n_hulls": 21},
          "acceptance": {"passed": true, "gate_version": "1.0.0"}
        },
        "similarity": null
      }
    },
    {
      "entity_id": "e1",
      "branch": "exact",
      "asset": {"kind": "fixture", "fixture_type": "STOVE", "registry": "robocasa"}
    }
  ],
  "placements": [ /* robocasa cfg dicts, VALID_CFG_KEYS-conformant */ ],
  "producer": {"pipeline_git_sha": "a1b2c3d", "created_at": "..."}
}
```

### 1.3 Now argue with it

**What is over-specified.**

- `principal_axis` and `extent_norm` are the two fields I am least sure about. They exist to prevent the leak described below, but there is no published extractor that produces them reliably, and if the contact stack can only deliver a point plus a mask, they will be constant-filled nulls that make the schema look richer than the data is. The alternative is to store the *raw* hand mesh ∩ object mask intersection region (a small point set in object-local coordinates) and let Stage C fit whatever it needs. That is uglier, larger on disk, and honest. **I lean toward the point set.** Open Decision 9.
- `spatial_relation.target_region_norm` as a 2D uv on a support surface assumes every placement target is a planar surface. "in the sink," "in the drawer" break it immediately. This should probably be a discriminated union over relation type, and it currently is not.
- `noun_alternatives` is doing retrieval's job inside the schema. It's convenient and it's a layering violation.

**What will need to change when the arm family arrives.**

Honestly: very little, and that is the point of the design — but two things will bite.

- **Nothing in `GoalScript` changes.** That is the invariant, and if adding UR5e requires a schema change, the architecture has failed and the test in §2.3 will say so.
- **`GroundedScript.placements` will change**, because reachability is embodiment-specific. A placement that a Franka can reach on a RoboCasa counter may be outside a UR5e's workspace. The current design puts placement in Stage B, which is robot-free — so either placements move to Stage C (cleaner, but then two arms get different scenes and the comparison weakens), or Stage B emits a placement *region* and Stage C samples a reachable pose within it (better; more work). **The second is right and the schema above does not support it.** This is a known gap, listed as Risk 6.
- The asset acceptance gate is currently robot-free (does it compile, does it have mass, does it settle). A "can this gripper actually grasp it" check is embodiment-specific and must not migrate into Stage B, or `grounding_rate` stops being comparable across arms. Open Decision 9.

**What happens when a real extractor produces something messier than the clean example.**

This is the important question and the schema above is only partly ready for it. Real EPIC-KITCHENS clips produce:

- **Steps that overlap or nest.** A human reaches for the pot while still holding a lid. The schema's flat `steps` list with point-ish timestamps implies a sequence. It should be a partial order, or at minimum steps need an explicit `hand` field (`left`/`right`/`unknown`) — bimanual kitchen video is the norm, not the exception, and HOPformer outputs bimanual MANO. **The current schema is single-hand by omission, which is a bug, not a simplification.**
- **Verbs outside the closed set.** `stir`, `pour`, `open`, `wipe`, `cut`. The four-verb vocabulary (`reach`/`grasp`/`place`/`release`) covers pick-and-place and nothing else. A real VLM run on kitchen video will emit `pour` constantly. The schema needs `verb.value` to be an open string with a `verb.canonical` mapping into the supported closed set, plus an explicit `unsupported` branch that gets counted rather than silently dropped — otherwise `script_accuracy` is measured only on the subset the pipeline already handles, which is exactly the quiet redefinition the brief wants to prevent.
- **Contradictory sources.** The VLM says the grasp is at frame 610; the contact-state detector says 604. There is no field for disagreement. Adding one (`t.candidates: [{frame, source, confidence}]` with the chosen value promoted) costs little and makes the fusion policy auditable instead of buried in code.
- **Missing everything.** Occluded contact, failed depth, no mask. The schema permits nulls but nothing states which fields are load-bearing. There should be a `completeness` block computed at write time — `has_contact_geometry`, `has_metric_scale`, `has_all_entities_tracked` — so Stage B can triage without re-deriving it.

**Bluntly: the schema above is v0.9, not v1.0.** The four gaps — bimanual, open verb set, source disagreement, completeness — should be closed before any code depends on it, because all four are cheap now and expensive after the first corpus is processed.

### 1.4 The embodiment leak hiding in the contact field

The brief says Stage C collapses the contact point to "approach axis + roll + width for a parallel jaw," which is correctly placed. But note what happened in the schema above: to make that collapse possible, Stage A had to emit a surface normal and a principal axis and a feature extent. Those three quantities together are *almost exactly* a parallel-jaw grasp pose, wearing object-local clothing.

The test is: **would a three-fingered hand or a suction cup want different fields?** A suction gripper wants a large flat patch and its normal — which the schema gives it. A three-fingered hand wants an enclosing volume and multiple contact patches — which the schema does **not** give it, because `point_norm` is singular.

So the honest statement is: **the script is arm-family-agnostic (which is what the brief actually claims and what the probe tests: Franka → UR5e → Kinova3 → IIWA, all parallel-jaw) but it is not end-effector-agnostic.** That is a defensible scope, and it should be written down as scope rather than discovered later as a limitation. The cheap hedge is to make `contact` a list rather than a singleton, so a future multi-contact extractor does not force a major version bump. That costs one character in the schema today.

---

## 2. Module boundaries, data flow, and enforcing the invariant

### 2.1 Packages

One repo, six packages, with dependency-group isolation so that installing the extractor does not pull MuJoCo.

```
intent-engine/
  pyproject.toml            # optional-dependency groups: [extract] [ground] [embodied] [dev]
  ie_core/                  # schema, types, io, run manifests. ZERO third-party heavy deps.
    schema.py               #   pydantic models, extra="forbid"
    frames.py               #   coordinate-frame types + conversions; a Vec3 without a frame tag
                            #   is a type error, not a convention
    io.py                   #   read/write GoalScript, GroundedScript, artifact paths
    migrations/
  ie_extract/               # Stage A.  video -> GoalScript
    verbs/                  #   VLM adapter (API or local), structured JSON decoding
    contact/                #   contact-state timing
    handpose/               #   3D hand pose
    seg/                    #   open-vocab mask + video propagation
    depth/                  #   metric depth + intrinsics
    fuse.py                 #   the source-disagreement policy, in ONE place
    probes/vjepa/           #   SEAM ONLY. interface + a NotImplementedError. build nothing.
  ie_ground/                # Stage B.  GoalScript -> GroundedScript (+ generated assets)
    retrieve.py             #   exact match, then cousin retrieval
    generate/               #   image-to-3D -> URDF -> MJCF; runs OUT OF PROCESS
    accept.py               #   the physics acceptance gate
    place.py                #   emits placement REGIONS, not poses
  ie_embodied/              # Stage C + D.  THE ONLY PACKAGE THAT MAY IMPORT A SIMULATOR.
    registry.py             #   runtime MJCF registration into robocasa
    envs/                   #   robocasa env subclass, per-episode object swap
    transport/              #   interface: plan(start_q, goal_pose) -> list[q]
      interpolate.py        #     baseline (MimicGen-style)
      ompl_planner.py       #     the real one
    grasp/                  #   contact geometry -> approach + roll + width -> primitive
    filters/                #   task success + VLM semantic verification
    record/                 #   rollout -> LeRobot (primary) / RLDS (derived)
  ie_metrics/               # reads artifacts only. never imported by the pipeline.
    definitions.py          #   DEFINITIONS_VERSION lives here
  ie_cli/                   # orchestration; subprocess boundaries between CUDA environments
  tests/
    test_invariant.py       # §2.3
```

### 2.2 What crosses each boundary

| Boundary | Crosses as | Never crosses |
|---|---|---|
| video → `ie_extract` | frame paths + clip metadata | — |
| `ie_extract` → `ie_ground` | one `GoalScript` JSON + a masks sidecar (RLE `.npz`) + object crops (PNG) | any tensor, any model handle, any camera-frame coordinate without a frame tag |
| `ie_ground` → `ie_embodied` | one `GroundedScript` JSON + MJCF asset directories on disk | anything torch-shaped; any image-to-3D model state |
| `ie_embodied` → dataset | LeRobot episode (parquet + mp4 + `ep_meta.json`) | — |
| any stage → `ie_metrics` | files on disk | — |

Every boundary is a **file**, not a function call. This is not architectural purity for its own sake — it is forced by the three-CUDA-environment problem in §6.5, and it is what makes each stage independently re-runnable and each metric independently recomputable.

### 2.3 Enforcing the robot-free invariant

Four layers, weakest to strongest. The brief asks whether this is a test, an import lint, or package structure. The answer is: all three, and the test is the one that matters.

**Layer 1 — dependency groups (prevents accident).** `pip install -e ".[extract]"` does not install robosuite, robocasa, mujoco, or mimicgen. A developer working on Stage A physically cannot import them. Cheap, and catches the 80% case where a leak is unintentional.

**Layer 2 — import lint (prevents drift).** A test that walks the AST of every module under `ie_core/`, `ie_extract/`, `ie_ground/` and fails on any `Import`/`ImportFrom` naming a denylisted root package:

```python
FORBIDDEN = {"robosuite", "robocasa", "mujoco", "mimicgen", "robomimic", "lerobot", "curobo", "ompl"}

def test_no_simulator_imports_upstream():
    for pkg in ("ie_core", "ie_extract", "ie_ground"):
        for path in Path(pkg).rglob("*.py"):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                mods = ([a.name for a in node.names] if isinstance(node, ast.Import)
                        else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
                for m in mods:
                    assert m.split(".")[0] not in FORBIDDEN, f"{path}: imports {m}"
```

~20 lines, runs in a second, unfakeable without deliberately editing the test.

**Layer 3 — vocabulary lint on the schema (prevents conceptual leaks).** Import lint catches `import robosuite`. It does not catch a field named `gripper_width` in `GoalScript`. So: a test that walks the pydantic model fields of `GoalScript` recursively and asserts no field name contains a token from a robot vocabulary:

```python
ROBOT_TOKENS = {"gripper", "eef", "ee", "joint", "jaw", "arm", "width", "franka",
                "panda", "ur5", "kinova", "iiwa", "qpos", "actuator", "link", "wrist_cam"}
```

This is the layer that would have caught the leak described in §1.4 — it forces `extent_norm` rather than `grasp_width`, which forces the collapse to live in Stage C. Note it is a *naming* discipline, and naming discipline is real but weak. It will not catch a field named `extent_norm` that is in fact always populated with a parallel-jaw width. Which is why:

**Layer 4 — the executable claim (the one that matters).**

```python
@pytest.mark.parametrize("robot", ["Panda", "UR5e", "Kinova3", "IIWA"])
def test_one_script_generates_data_for_every_arm(robot, tmp_path):
    script_bytes = FIXTURE_GROUNDED_SCRIPT.read_bytes()
    result = run_stage_c(FIXTURE_GROUNDED_SCRIPT, robot=robot, out=tmp_path, seed=0)
    # 1. the script was not mutated
    assert FIXTURE_GROUNDED_SCRIPT.read_bytes() == script_bytes
    # 2. it actually produced data
    assert result.n_episodes > 0
    # 3. and the ONLY config that differed is the embodiment block
    assert result.manifest["grounding_config"] == EXPECTED_GROUNDING_CONFIG
```

The claim "one processed corpus generates data for an arm family at controller-swap cost" *is* this test. It should be written in Milestone 2, before the extractor exists, against a hand-written script — because if it fails then, the architecture is wrong and it is cheap to find out.

### 2.4 Where the natural implementation leaks embodiment upward

Five places, all of which will feel like the obvious thing to do at the time:

1. **Contact geometry → gripper parameters.** Covered in §1.4. The mitigation is Layer 3 plus keeping the collapse function physically inside `ie_embodied/grasp/`.
2. **Success predicates.** The temptation is to let Stage A emit "success = pot on stove AND hand empty." "Hand empty" is embodiment. Success predicates in `GoalScript` must be **object-state only** (`on(e0, e1)`, `not_held(e0)` expressed as "not in contact with any manipulator" rather than "gripper open"). RoboCasa's own `check_obj_in_receptacle` / `check_obj_upright` are the right shape; `check_obj_grasped` is not, and belongs in Stage C.
3. **Timing → execution duration.** The human took 87 frames to transport the pot. Reusing that as the robot's transport duration imports the human's kinematics through the back door — the exact thing [[architecture]] positions against. Stage C must **re-time**: the script's intervals order events and bound them, they do not schedule the controller.
4. **Reachability filtering in Stage B.** Discussed in §1.3. If Stage B discards an asset because the Franka cannot reach it, `grounding_rate` becomes arm-specific and the headline metric stops meaning what it says. Placement regions in B, reachable pose sampling in C.
5. **Grasp feasibility in the asset acceptance gate.** The gate should ask "is this a valid rigid body" (compiles, non-zero mass, bounded hull count, settles). It must not ask "can a 0.08 m jaw close on it." That check is a Stage C rejection and should show up in `task_success`, not `generation_yield`. Open Decision 9.

---

## 3. Build order with exit criteria

Sequenced so each milestone produces something checkable. Durations assume one person, and are stated as ranges because two of them have genuine variance.

### M0 — The environment composes, headless. **1–3 days.** (Could be a week. See Risk 8.)

The brief's build order starts at the sim vertical slice. I am inserting a milestone before it, because the version graph in §6.1 is nastier than it looks and discovering it mid-M1 costs more than checking it now.

*Exists at the end:* a reproducible env spec (conda + a Dockerfile) with robosuite@master pinned by SHA, robocasa@main, mujoco==3.3.1, numpy==2.2.5; the ~10 GB RoboCasa asset download (or the lite subset); `MUJOCO_GL=egl` verified.

*Test that proves it:* a script that constructs a RoboCasa kitchen env with `renderer="mujoco"`, `has_renderer=False`, `has_offscreen_renderer=True`, steps 100 times, renders 100 offscreen frames, and asserts (a) no exception, (b) frame variance above a noise floor, (c) **`import trimesh` at module top and the frames are still clean** — this is the direct probe for robosuite issue #798. Plus `nvidia-smi` showing non-zero GPU utilisation during render, which is the probe for issue #393.

*Still stubbed:* everything.

*Honest risk:* the `robocasa/__init__.py` hard asserts (`mujoco == 3.3.1`, `numpy in ["2.2.5"]`) plus robocasa's `==` pins do not co-resolve cleanly with the rest of the world. The documented workaround is `pip install -e robocasa --no-deps`. Budget for a fight.

### M1 — Sim vertical slice. **1.5–2 weeks.**

Hand-written `GroundedScript`, no perception, stock RoboCasa assets only, **no asset generation** (see Open Decision 2 — I argue for excluding it here).

*Exists at the end:* `ie_core` schema; `ie_embodied` with the robocasa env subclass, per-episode object swap via runtime registry insertion, `transport/interpolate.py` (the MimicGen-style baseline), a grasp primitive, the task-success filter, and LeRobot episode recording. One dataset file on disk containing ≥10 successful episodes of one pick-and-place task.

*Test that proves it:* `pytest tests/test_vertical_slice.py` — takes the fixture script, runs 20 rollouts, asserts ≥1 success, asserts the LeRobot output loads back via `LeRobotDataset` and round-trips its action array. Plus a rendered mp4 a human watches once.

*Still stubbed:* the entire extractor (`ie_extract` does not exist); asset generation; the semantic verification filter; the planner.

*Why this long:* the grasp primitive is the unknown. No implementation exists to copy anywhere in the robosuite ecosystem (confirmed negative — `maple` is 3 years stale, `robosuite_task_zoo` has none). Tuning approach/close/lift against MuJoCo contact physics on RoboCasa's cluttered counters is the classic multi-day sink.

### M2 — The invariant, as an executable claim. **3–5 days.**

*Exists at the end:* `test_one_script_generates_data_for_every_arm` from §2.3, passing for Panda, UR5e, Kinova3, IIWA; the import lint and vocabulary lint; dependency groups.

*Test that proves it:* itself.

*Still stubbed:* same as M1.

*Why here and not later:* this is the paper's central claim and it costs under a week to test against a hand-written script. If the four arms need four different scripts, the architecture is wrong and everything downstream is built on sand. **Doing this before the extractor exists is the highest-leverage sequencing decision in this plan.** Expect UR5e/IIWA reachability failures on RoboCasa counters — that is the placement-region gap from §1.3 surfacing, and finding it here is the point.

### M3 — A real planner. **1–1.5 weeks.**

*Exists at the end:* `transport/ompl_planner.py` behind the same `plan(start_q, goal_pose) -> list[q]` interface as the interpolator; a config flag selecting between them; a comparison run.

*Test that proves it:* on a fixed set of 100 cluttered scenes, report `task_success` for both transports. The planner should win, and by how much is a paper number.

*Still stubbed:* extractor, generation, semantic filter.

*Contingency:* if `pip install ompl` does not import cleanly (UNCONFIRMED — see §6.3), fall back to `mplib` (needs a Franka URDF that robosuite does not ship) or lift `planseqlearn`'s AITstar-over-`RealVectorStateSpace(7)` with MuJoCo contact validity checking. The interface makes this a swap, not a rewrite.

### M4 — Extractor v0: semantics only, closed API. **1–1.5 weeks.**

*Exists at the end:* `ie_extract/verbs/` calling a closed API (Gemini or equivalent) with a constrained JSON schema, producing `GoalScript` files with verbs, object arguments, step boundaries, and language — and **null contact geometry**. Run over ~200 EPIC-KITCHENS clips.

*Test that proves it:* every output validates against the pydantic schema; `verb_f1` and `object_arg_accuracy` computed against EPIC-KITCHENS verb/noun annotations; `boundary_tolerance@k` computed against EPIC's action segments. Numbers recorded in `metrics.jsonl` with `DEFINITIONS_VERSION`.

*Still stubbed:* all contact perception; Stage B falls back to "grasp the object's bbox centre," which is bad and is *supposed* to be bad — it establishes the floor that the contact stack must beat.

*Why the API:* verified cost is roughly **$2–8 per 1000 thirty-second clips** at documented Gemini video tokenization rates (~100 tokens/sec at low media resolution). Labelling the pilot corpus costs less than an afternoon of 4090 electricity, and it establishes a quality ceiling to measure any local model against before paying the three-CUDA-environment tax. Open Decision 6.

### M5 — The contact stack. **2–3 weeks. This is the long one.**

*Exists at the end:* contact-state timing, 3D hand pose, mask intersection at the contact frame, metric depth with hand-anchored scale correction. `GoalScript.steps[].contact` populated for real.

*Test that proves it:* `contact_timing_tolerance@2` (the ±2-frame protocol) against a labelled subset; `contact_point_error_mm` against 3D ground truth on whatever subset has it. **This is where the ground-truth problem bites** — EPIC-KITCHENS gives verb/noun and coarse segments, not contact points. See §4.1 and Open Decision 8.

*Still stubbed:* generation; semantic filter; the V-JEPA probe (seam only, per the brief).

*Why 2–3 weeks:* three incompatible environments must be stood up (the 100DOH detector wants Py3.8/PT1.12/CUDA11.3; SAM 3.1 wants Py≥3.12/PT≥2.7/CUDA≥12.6), the 100DOH build against sm_89 is unverified, and the hand-anchored depth scale correction is bespoke work with no reference implementation. **EPIC-Contact/HOPformer (ECCV 2026) could collapse most of this into one model** — 62.3K EPIC-KITCHENS frames with dense per-frame 3D hand-object contact, bimanual MANO + object pose, ~107 ms/frame — at the cost of a CC BY-NC dependency. Open Decision 8.

### M6 — Generated assets. **2 weeks, high variance.**

*Exists at the end:* `ie_ground/generate/` running EmbodiedGen v2 out of process; the acceptance gate; `generation_yield` measured.

*Test that proves it:* 50 object crops from real clips → N assets that pass the gate → each loads in a RoboCasa scene and settles. `generation_yield` recorded.

*Still stubbed:* nothing new.

*Why the variance:* TRELLIS.2-4B states "at least 24 GB" and was tested on A100/H100 — a 4090 has exactly 24 GB minus driver overhead. Mitigations in order: run at 512³ rather than 1024³; use the TRELLIS-v1 FP16 fork (~8 GB); swap the EmbodiedGen backend to SAM3D or Hunyuan3D; or rent an A100 for this stage only, since it is a one-time offline pass over the object inventory, not a per-clip cost.

### M7 — Semantic verification + the first end-to-end run. **1 week.**

*Exists at the end:* the VLM semantic-verification filter on rendered rollouts; a full run from raw clips to dataset; every metric in §4 populated.

*Test that proves it:* a deliberately-corrupted control set — take 50 successful rollouts, swap their language instructions, and assert the filter rejects ≥X%. Without this, the filter's value is asserted rather than measured.

### M8 — Training handoff. **3–5 days.**

*Exists at the end:* the emitted dataset consumed by a real fine-tune that starts and produces a decreasing loss. Not a good policy — just proof the contract is right.

*Test that proves it:* one training run reaches step 100 without a shape error. Whichever target Open Decision 4 selects.

**Do this earlier as a probe.** See Risk 3: fine-tuning SmolVLA from `lerobot/smolvla_robocasa` on 100 stock RoboCasa demos is a one-day experiment that can be run *today*, before any of this exists, and it settles the entire Stage E question.

---

## 4. Metrics, defined in code terms, before results exist

All definitions live in `ie_metrics/definitions.py` with a module-level `DEFINITIONS_VERSION = "1.0.0"`. Every row written to `runs/<run_id>/metrics.jsonl` records the version that computed it. Changing a definition requires a version bump, which makes a later redefinition visible in the data rather than invisible in a commit. `ie_metrics` reads artifacts from disk and is never imported by the pipeline, so no metric can be computed from state the pipeline happens to have lying around.

### 4.1 `script_accuracy` — it is not one number, and pretending otherwise is the failure mode

Decomposes into five, each with its own denominator and its own ground-truth availability:

```python
verb_f1(pred, gt)                    # macro-F1 over the canonical verb set.
                                     # denominator: steps whose gt verb is IN the supported set.
                                     # SEPARATELY report unsupported_verb_rate = steps whose
                                     # predicted verb has no canonical mapping. This is the number
                                     # that will be embarrassing and must not be hidden.
object_arg_accuracy(pred, gt)        # per-argument. match rule: exact noun match OR membership
                                     # in a fixed synonym set, declared in definitions.py.
                                     # denominator: all object arguments in gt.
boundary_tolerance_at(pred, gt, k)   # fraction of gt step boundaries with a predicted boundary
                                     # within k frames. report k in {5, 15, 30}. NOT IoU.
contact_timing_tolerance_at(p,g,k)   # same, for grasp/release events only, k in {2, 5, 10}.
                                     # k=2 is the primary, following the HiCE/TouchMoment protocol.
contact_point_error_mm(pred, gt)     # euclidean, in object-local metric coords, at the gt contact
                                     # frame. denominator: contacts with 3D ground truth.
```

**The honest caveat, stated now rather than in the results section:** EPIC-KITCHENS provides verb/noun labels and coarse action segments. It does **not** provide contact points or per-frame contact state. So `verb_f1`, `object_arg_accuracy` and `boundary_tolerance_at` are measurable on EPIC today; `contact_timing_tolerance_at` and `contact_point_error_mm` require either EPIC-Contact / HOI4D / TACO subsets or hand annotation. **Any claim about contact accuracy is only as good as that subset, and its size must be reported alongside every such number.**

### 4.2 `grounding_rate`, by branch

Two denominators, both reported, because they answer different questions:

```python
# per-argument — "how often can we ground a thing?"
grounding_rate_by_branch = {
    b: n_args_with_branch(b) / n_args_total
    for b in ("exact", "cousin", "generated", "discarded")
}
# per-script — "how often can we USE a clip?"  (this is the one that gates corpus size)
script_groundable_rate = n_scripts_where_all_args_grounded / n_scripts_total
```

`discard_rate` is `grounding_rate_by_branch["discarded"]` and is a headline metric. The per-script number will be much worse than the per-argument number (one bad argument kills a script), and reporting only the flattering one is the obvious temptation.

Computed in `ie_metrics/grounding.py`, from `GroundedScript.resolutions[].branch` on disk. No pipeline code writes this number.

### 4.3 `generation_yield`

```python
generation_yield = n_assets_passing_gate / n_generation_attempts
```

The gate — `ie_ground/accept.py`, `GATE_VERSION = "1.0.0"`, all thresholds in `definitions.py`:

1. MJCF compiles under MuJoCo 3.3.1.
2. Total mass > 0 (guards the group-0/`inertiagrouprange` trap in §6.2).
3. Convex hull count ≤ 32 (RoboCasa's own CoACD/V-HACD ceiling).
4. Loads into a RoboCasa scene and **settles**: dropped from 5 cm, its pose changes < 1 cm / < 5° over 2 s of sim.
5. Bounding-box longest dimension within [0.02, 0.60] m.
6. Passes `robocasa`'s own XML round-trip (`reset_from_xml_string(env.sim.model.get_xml())`) — the pattern `robocasa/scripts/asset_scripts/test_objects.py` already uses.

**Not in the gate:** anything about whether a gripper can grasp it. §2.4, leak 5.

Report failures per-stage, not just the ratio: `{compile_fail, zero_mass, hull_explosion, unstable, scale_implausible, roundtrip_fail}`.

### 4.4 `task_success`

Three numbers, always reported together, never collapsed:

```python
physical_success_rate  = n_rollouts_passing_env_predicate / n_rollouts_attempted
semantic_pass_rate     = n_rollouts_passing_vlm_verification / n_rollouts_passing_env_predicate
joint_success_rate     = n_rollouts_passing_both / n_rollouts_attempted
```

`physical_success_rate` alone is the number that looks good and means least — it is exactly what a mislabeled-but-executable script passes. `semantic_pass_rate`'s denominator is deliberately the physically-successful set, so it reads as "of the rollouts that worked, how many were actually the task we said."

### 4.5 The number nobody reports, which is the one that decides the project

```python
data_yield = n_recorded_episodes / n_source_clips_ingested
```

The end-to-end product of extraction, grounding, execution, and both filters. If it is 2%, a 100k-clip corpus yields 2k episodes and the scaling story is in trouble. This should be on the first slide of every update, and it should be tracked from M4 onward even while most of its factors are stubbed at 1.0.

### 4.6 Storage

```
runs/<run_id>/
  manifest.json     # git SHA of intent-engine + every pinned external repo SHA + the
                    # resolved pip freeze + GPU/driver + DEFINITIONS_VERSION + GATE_VERSION
  metrics.jsonl     # one row per unit of work: {run_id, stage, unit_id, metric, value,
                    #  definitions_version, computed_at}
  scripts/          # GoalScript JSONs
  grounded/         # GroundedScript JSONs
  assets/           # generated MJCF dirs
  episodes/         # LeRobot dataset
  logs/
```

JSONL rather than a database because it is append-only, diffable, greppable, and survives a crashed run. Aggregation is a pandas one-liner in `ie_metrics`.

---

## 5. Pushback on the brief

Four places I think the brief is the wrong shape. Ordered by how much it would cost to be wrong.

**A. The training target, and therefore the dataset format.** The brief treats Stage E as out of scope except for "the data contract at the boundary." But the contract *is* the scope, and the verified facts point away from the brief's assumption:

- RoboCasa365 emits LeRobot, not robomimic HDF5.
- OpenVLA's documented LoRA floor is **~27 GB**, above the 4090. The repo is frozen (last commit 2025-03-23). Its own README redirects to OFT, whose floor is **25.6 GB** — worse.
- π₀/openpi documents "> 22.5 GB | RTX 4090" for LoRA. SmolVLA trains at ~10–16 GB. Both take LeRobot natively. **A `lerobot/smolvla_robocasa` checkpoint already exists**, and LeRobot ships RoboCasa365 documentation with a working fine-tune command.
- OpenVLA integration additionally requires **two code edits inside the training repo** (a config entry in `configs.py` and a transform in `transforms.py`), which couples the two repos in a way the brief's clean boundary does not anticipate.

**Recommendation: emit LeRobot as the primary format and derive RLDS from it if an OpenVLA comparison is wanted.** This keeps SmolVLA, π₀ and GR00T open, removes the 27 GB problem, and lets the sim vertical slice land without a format conversion in the critical path. It costs the "OpenVLA fine-tune" framing in the proposal. Open Decision 4.

**B. "Motion-planned transport" needs to be real, and the brief's inherited machinery would make it fake.** MimicGen's actual mechanism is transform-then-linearly-interpolate-then-filter, with no collision reasoning. Inheriting it for transport would make "the robot re-derives its own motion" false in a way a reviewer reading `interpolate_poses()` would catch. The plan above builds the interpolator first anyway — but as **the ablation baseline**, explicitly, with the planner as the shipped path. This reframes M3 from an implementation detail into a paper claim.

Note the second-order effect: interpolate-and-filter does not just lower success rate, it lowers it *non-uniformly*. It will fail preferentially on cluttered configurations — exactly the ones that make the benchmark interesting — so the surviving dataset is biased even though every retained sample is valid. The filter guarantees correctness, not representativeness.

**C. The build order should start one step earlier, and asset generation should be later than "first or third."** M0 (does the stack compose, headless) is a day if lucky and a week if not, and it can invalidate everything after it. As for generation: it depends on a model at the 24 GB line, an external API key for property inference, and its own CUDA environment — three sources of variance that have nothing to do with whether the core idea works. It belongs at M6, after the invariant test and the planner have proven the architecture. (Open Decision 2 states the counter-argument.)

**D. `script_accuracy` as briefed cannot be measured.** Section 4.1 decomposes it, but the deeper issue is that there is no ground truth for "the correct script." EPIC gives verbs, nouns, and coarse segments. It gives nothing for contact points, approach directions, or spatial relations. **The pilot needs a hand-annotated gold set** — I would budget 100 clips, annotated by you, before M5 — or `contact_point_error_mm` will be reported against a subset small enough that it means nothing. This is a real cost the brief does not account for.

---

## 6. Feasibility reality-check

Everything below was verified against real source on 2026-09-03. Repository states are pinned by SHA where it matters.

### 6.1 Do the versions compose? **Yes, in one environment — but not the one the brief assumes.**

**Latest states:** `mujoco` 3.12.0 · `robosuite` v1.5.2 tag (2025-12-23), master `5ce6643` (2026-07-11) · `robocasa` v1.0 tag (2026-02-18), main `4f8a298`, version string **1.0.1** · `robomimic` v0.5.0 · `mimicgen` NVlabs v1.0.0 (stale), `robocasa-benchmark/mimicgen` `b89c3b5` (2025-09-03).

**Recommended pin set (Python 3.11):**

| Package | Pin | Confidence |
|---|---|---|
| robosuite | git `ARISE-Initiative/robosuite` **master**, SHA `5ce6643` | **CONFIRMED required to be master** |
| robocasa | git `robocasa/robocasa` main `4f8a298` (v1.0.1) | CONFIRMED |
| mujoco | **3.3.1** | CONFIRMED (robocasa `setup.py`; inside robosuite master's `>=3.3.0,<3.10`) |
| mimicgen | git `robocasa-benchmark/mimicgen` `b89c3b5` | CONFIRMED as the path robocasa's docs prescribe |
| robomimic | master / v0.5.0 — **not** the `robocasa` branch | **INFERRED** — docs say `-b robocasa`, but that branch pins `numpy==1.23.2` against robocasa's `numpy==2.2.5`. Unresolvable; master has the needed `is_v15_or_higher` path and an open numpy pin. |
| numpy / numba / scipy | 2.2.5 / 0.61.2 / 1.15.3 | CONFIRMED (robocasa hard `==` pins) |
| lerobot | 0.3.3 | CONFIRMED |

Install order: robosuite first, then robocasa (CONFIRMED from docs).

**Three traps.**

1. **PyPI robosuite will not work.** The RoboCasa support commit `6c10ef2` (2026-02-11) postdates the v1.5.2 tag and PyPI upload. Both report `__version__ == "1.5.2"`, so a version check cannot tell them apart. Pin the SHA.
2. **NVlabs MimicGen cannot coexist.** Its docs state verbatim: *"The current codebase does not support robosuite `v1.5+`."* Two concrete breaks: it imports `load_controller_config` (removed in 1.5) and `single_arm_env` (deleted in 1.5). It also pins `mujoco==2.3.2` against robocasa's `3.3.1`. **If the original MimicGen CoRL-2023 tasks are needed, that is a second environment.** For RoboCasa work, use the fork.
3. **robocasa's `==` pins do not co-resolve cleanly** with the wider world, and `robocasa/__init__.py` hard-asserts `mujoco == 3.3.1` and `numpy in ["2.2.5"]` at import. HuggingFace's own LeRobot guide works around this with `pip install -e robocasa --no-deps`. Treat robocasa's pins as advisory and expect to fight resolution.

**RoboCasa365 status: released and public.** It is `robocasa` v1.0/v1.0.1 on `main` — not a separate repo or branch. Verified in the tree: 50 layouts × 50 styles = **2,500 pretrain scenes** (vs v0.2's 11×13 → 120), **380 environment classes**, new fixtures (blender, stand mixer, electric kettle, toaster oven). `README` update log confirms "[2/18/2026] v1.0: RoboCasa365 release, with 365 tasks, 2500+ kitchen scenes." The `robocasa365_release` branch is fully merged (0 commits ahead of main). Zero "coming soon" markers anywhere in the tree.

Known friction: **not pip-installable** (issue #177, open — missing `package_data`), and the `robocasa-benchmark/mimicgen` fork's last commit (2025-09-03) *predates* the v1.0 release, so whether it has been revalidated against v1.0.1's 1.5× horizon change is **UNCONFIRMED**. That is Risk 5.

**Assets: ~10 GB**, with a partial download added in v1.0 — `--type {tex, tex_generative, fixtures_lw, objs_objaverse, objs_aigen, objs_lw}`. **Gotcha: passing no `--type` downloads everything.** A documented lite set skips the two largest object banks. Datasets are a separate, much larger download.

### 6.2 Does RoboCasa give Stage B the hooks it needs? **Yes. This is a supported extension point.**

**The crux, confirmed:** RoboCasa hardcodes `hard_reset=True` and `load_model_on_init=False` (`robocasa/environments/kitchen/kitchen.py:520-521`). `robosuite/environments/base.py:290` therefore re-runs `_load_model()` and `_initialize_sim()` on **every** `reset()`, re-serializing `self.model.get_xml()`. **Objects can change between episodes with no env rebuild.**

The registry (`OBJ_CATEGORIES` in `kitchen_objects.py`, `ObjCat` in `kitchen_object_utils.py`) is built at import time but is a plain dict; runtime insertion works, and `ObjCat.model_folders` accepts **absolute paths**, so generated assets can live outside the robocasa tree. `create_obj` (`utils/env_utils.py:1403`) accepts an exact `model.xml` path via `obj_groups`. Per-episode swap is: register → set the env attribute → `reset()`.

**Sharp edges that will cost time if unknown:**

- **Do not set physics in the generated MJCF.** `MJCFObject._get_geoms` overwrites `solimp`, `solref`, `density`, `friction`, `margin`, `priority` on every geom from constructor kwargs. Anything the generator writes is discarded.
- **`inertiagrouprange="0 0"`** in base.xml means only group-0 geoms contribute mass. A visual-only asset compiles to a zero-mass free body and MuJoCo rejects it. This is gate check 2 in §4.3.
- **`duplicate_collision_geoms=False`** for `MJCFObject` — robosuite will not auto-generate visual copies. Both visual (group 1, `contype=0 conaffinity=0`) and collision (group 0) geoms must be emitted.
- **Convex decomposition is required.** MuJoCo treats every mesh collision geom as its convex hull. RoboCasa runs V-HACD or CoACD at ≤32 hulls.
- **Required MJCF structure:** `worldbody/body/body[@name="object"]` nested exactly; an `<asset>` element (may be empty); a `<geom name="reg_bbox" type="box">` inside the object body. RoboCasa **deletes** robosuite's `bottom_site`/`top_site`/`horizontal_radius_site` and uses `reg_bbox` instead — so following robosuite's own object format is wrong here.
- **Only *named* `<default>` classes survive** the merge; unclassed blocks are silently dropped. `<compiler>` is not merged, so base.xml's `angle="radian"` governs — **all euler values must be radians** regardless of what the generator writes.
- **Add the registry name to the env's `obj_registries` kwarg** (default is `("objaverse","lightwheel")`); an unregistered registry is silently skipped and yields an `rng.choice([])` crash.
- **`OBJ_GROUPS["all"]` is a snapshot** taken at import — append new categories explicitly or distractor configs never see them.
- **Dataset playback rebases asset paths** into the robocasa tree (`env_utils.py:1425`), so generated assets should live under `robocasa/models/assets/objects/` — a symlink works.
- **Placement collision checking is OBB-based, not mesh-based.** A badly-fit `reg_bbox` degrades placement silently. Retry structure: 5000 sampler retries → `PlacementError` → full scene re-roll, up to 50 attempts → `RuntimeError`.
- The cfg dict keys are **whitelisted and asserted** (`VALID_CFG_KEYS`, `VALID_PLACEMENT_KEYS`), so unknown keys hard-fail rather than being ignored. Good for us.

**Reusable machinery — do not rewrite this.** RoboCasa's own GLB→MJCF pipeline is exactly Stage B's back half: `scripts/asset_scripts/import_glb_model.py` (a thin driver over `decompose_convex`, `parse_model_info`, `generate_mjcf` in `utils/model_zoo/mjcf_gen_utils.py`) **followed by** `scripts/asset_scripts/calc_object_bb_reg.py`. The second pass is the one that matters: `generate_mjcf` emits the *legacy robosuite* form (three sites, no `reg_bbox`), and `calc_object_bb_reg.py` is what converts it to RoboCasa-compatible. Also reuse `compute_obj_scale.py` (calibrates a category's scale against a reference registry) and `test_objects.py` (batch smoke test — adapt it directly as the acceptance gate).

**No URDF→MJCF converter exists in either repo.** CONFIRMED negative. EmbodiedGen claims one; that is the seam.

*Verification caveat:* the sub-agent confirmed the registry, class hierarchy, merge semantics and default-inlining **by execution** against a stubbed `mujoco`; MuJoCo compile-time behaviours (zero-mass rejection, mesh convexification) are read from source rather than run. `robosuite.make()` was not executed. Re-verify in M0.

### 6.3 Is there a motion planner? **Not in the stack. But `pip install ompl` now works.**

**Confirmed negative:** no planner, RRT, OMPL usage, or motion-planning code exists anywhere in robosuite, robocasa, either MimicGen, or `robosuite_task_zoo` (last commit 2022-10-04). No grasp primitive to copy either — `maple` is 3 years stale.

**MimicGen's actual mechanism**, read from `datagen/data_generator.py`, `datagen/waypoint.py`, `utils/pose_utils.py`: per subtask, slice the source demo's EE target poses → rigid-transform by the new object pose → bridge segments with `interpolate_poses()`, which is **linear position interpolation plus axis-angle SLERP** (`num_interpolation_steps=5` by default) → convert each waypoint to a normalized OSC delta → step → keep on success, discard on failure. **Zero collision checking, zero replanning.** Feasibility is entirely delegated to physics plus the filter. See Pushback B.

**OMPL is now pip-installable. CONFIRMED from PyPI's file listing and upstream CI config:** `ompl` 2.0.1 (2026-06-23), manylinux_2_17 x86_64 wheels for cp310–cp313, built with scikit-build-core + **nanobind**. The old Py++/Boost.Python generation is gone; issue #818 ("Make OMPL Installable Via Pip?") is closed. **UNCONFIRMED:** the wheel actually importing on your machine — PyPI was blocked from the verification sandbox. **One command settles it; run it in M0.**

**A reference implementation exists:** `mihdalal/planseqlearn` (`psl/mp_env.py`, `robosuite_mp_env.py`) — `og.AITstar` over `ob.RealVectorStateSpace(7)`, with state validity implemented as *set MuJoCo qpos → `sim.forward()` → inspect `sim.data.contact`*, plus `og.PathSimplifier` post-processing. Unmaintained (2024-08), robosuite-1.4 era, and its IK is the old pybullet path — but roughly 300 of the ~500 lines needed. **This is the highest-value artifact the verification found.**

**Why OMPL over the alternatives:** the collision model *is* the execution model. `mplib` (FCL over a URDF) and cuRobo (spheres over a URDF) each introduce a second geometry representation that can silently disagree with the MJCF — and **robosuite ships MJCF only; there is no Franka URDF anywhere under `models/assets/robots/`**, so both would need one supplied and validated frame-for-frame. cuRobo V2 is genuinely attractive (Franka out of the box, a real `plan_grasp` that chains approach→grasp→lift, no Isaac dependency, evaluated on consumer GPUs) but costs a source build, driver ≥580.65.06, and a MuJoCo→cuRobo scene converter owned forever. Take it only if GPU-batched planning across many parallel envs becomes necessary.

**IK — the brief's assumption is out of date.** robosuite **removed the PyBullet IK backend**; `grep -rn pybullet` across master returns two stale docstrings and zero executable references. `robosuite/utils/ik_utils.py::IKSolver` is now MuJoCo-native damped least squares with nullspace posture control, Panda supported. Use it directly: zero new dependencies, guaranteed consistent with the sim's MJCF.

`mink` is *not* usable here, and this is a concrete blocker worth knowing before it wastes a day: mink 0.0.5 requires `numpy<2` (robocasa pins 2.2.5); mink 1.0.0+ requires `mujoco>=3.3.6` (robocasa pins 3.3.1); mink 1.3.0 requires `mujoco>=3.10` (robosuite pins `<3.10`). **No mink release installs against the RoboCasa365 pin set.**

**Controller config, 1.4 vs 1.5 — a silent trap.** 1.5 nests config under `body_parts.arms.right`, replaces `control_delta: true` with `input_type: "delta"`, and adds **`input_ref_frame: "base"`** — 1.4's OSC deltas were world-frame. The RoboCasa MimicGen fork explicitly rotates deltas by the base angle to compensate. Any code copied from a 1.4-era source will be silently wrong rather than broken. Also: there is **no shipped Panda `WHOLE_BODY_IK` config**, and `IKSolver.__init__` carries a GR1-specific hardcode (`self.actuator_ids = np.array([i for i in range(20)])  # TODO no hardcode`) — avoid the composite WBIK path for a 7-DoF arm and call `IKSolver` directly. For executing planned waypoints, set `"input_type": "absolute"` on the `JOINT_POSITION` part config; it defaults to delta.

### 6.4 Perception stack

| Sub-problem | Recommendation | VRAM | Confidence |
|---|---|---|---|
| VLM (verbs, args, boundaries, JSON) | **Closed API first** (Gemini), then Qwen3-VL-8B-FP8 locally | ~9 GB weights | CONFIRMED model/format; VRAM derived |
| Object grounding across occlusion | Molmo2-8B (video pointing, persistent track IDs, Apache-2.0) | ~16–18 GB fp16 | CONFIRMED capability |
| Contact state (per-frame) | 100DOH `hand_object_detector` — the **only** out-of-box per-frame contact label (N/S/O/P/F) | ~2–4 GB | CONFIRMED; sm_89 build UNCONFIRMED |
| Contact + hand + object pose, jointly | **HOPformer / EPIC-Contact (ECCV 2026)** — 62.3K EPIC frames, dense 3D contact, bimanual MANO, ~107 ms/frame | small | CONFIRMED; CC BY-NC |
| 3D hand pose | **WiLoR** over HaMeR — bundles its own detector (no Detectron2), fp16 as of 2026-03 | ~2–3 GB | CONFIRMED |
| Metric depth | **MoGe-2 ViT-L** — MIT license, metric, emits point map + intrinsics + normals in one pass | ~1 GB | CONFIRMED |
| Segmentation | **SAM 3.1** — text noun-phrase prompts segment all instances; no GroundingDINO needed | ~2 GB + memory bank | CONFIRMED |
| Image-to-3D → sim asset | **EmbodiedGen v2.0.0** (Apache-2.0, July 2026) | see below | CONFIRMED |

**Six things that will bite:**

1. **Hand pose is scale-ambiguous.** Both HaMeR and WiLoR regress a weak-perspective camera; mm-denominated MPJPE does not mean metric recovery from your image. **The fix is free:** MANO's mean hand is a real physical size, so the reconstructed hand is the metric ruler that scale-corrects the depth map. Monocular metric depth at close range in kitchen clutter is the least trustworthy number in the pipeline and should never be trusted alone.
2. **Video tokens, not weights, are the VRAM risk.** vLLM issue #28626: a 20 GB-weight VLM on a **40 GB** card yielded ~8k usable context. An 8B model that "obviously fits" will OOM on 128 high-res frames. Cap `max_model_len`, set `--limit-mm-per-prompt`, and sample frames adaptively — contact-state transitions are a far better frame-selection prior than uniform sampling.
3. **EmbodiedGen does produce sim-ready assets, with two caveats.** The V2 paper states URDF as the unified intermediate with an automatic converter to MuJoCo XML and USD, CoACD convex decomposition for collision bodies, and part-level affordances — and it was evaluated on a single RTX 4090. But (a) mass, friction and real-world scale are **inferred by a VLM from renderings**, so `<mass>` is populated, not measured; and (b) it **requires an external GPT API key** (Azure gpt-4o or OpenRouter) configured in `gpt_config.yaml` to run at all. Both belong in `provenance.properties_source`, which is why the schema has that field.
4. **TRELLIS.2-4B states "at least 24 GB" and was tested on A100/H100.** This is the one place in the whole stack at or past the 4090's limit. It also explicitly produces **non-watertight** geometry (open surfaces, non-manifold) as a *feature* — which is fine only because CoACD runs afterward. **Never feed a raw TRELLIS GLB to MuJoCo.**
5. **License contamination is a bigger practical problem than VRAM.** The best option in three separate stages is non-commercial: WiLoR (CC-BY-NC-**ND**), HOPformer/EPIC-Contact (CC BY-NC), MANO, UniDepthV2, the main Depth Anything 3 checkpoints — plus Ultralytics' AGPL riding inside WiLoR and SAM's bespoke license. Fine for a paper; blocking for anything else. Permissive escape hatches: MoGe-2 (MIT), DA3METRIC-LARGE (Apache-2.0), TRELLIS.2 (MIT), EmbodiedGen (Apache-2.0), Molmo2 and Qwen3-VL (Apache-2.0). Open Decision 7.
6. **EPIC-Contact may be the shortcut.** 62.3K EPIC-KITCHENS frames with dense per-frame bijective 3D hand-object contact correspondences and posed meshes, 9 kitchen categories, checkpoints on HF. It is the single best-fit existing resource for this exact problem and would collapse much of M5 — at the cost of a non-commercial dependency and less modularity. Open Decision 8.

### 6.5 Headless EGL. **Works, with one specific landmine.**

`MUJOCO_GL` selects the backend (`egl` / `osmesa` / `glx` on Linux; unset defaults to GLFW, which needs a display). **robosuite force-sets `MUJOCO_GL=egl`** unless you explicitly set `osmesa` or `glx` (`macros.MUJOCO_GPU_RENDERING = True` by default). Recipe: `MUJOCO_GL=egl`, `has_renderer=False`, `has_offscreen_renderer=True`, **`renderer="mujoco"`** (not the default `mjviewer`, which imports `mujoco.viewer` at module load). Set `MUJOCO_EGL_DEVICE_ID` explicitly rather than relying on the `CUDA_VISIBLE_DEVICES` fallback — CUDA and EGL device ordinals are different enumerations, and robosuite's guard is a substring test with a latent multi-GPU footgun. `nvisii` was removed in robosuite 1.5.

**The landmine, and it points straight at us: robosuite issue #798, OPEN, filed 2026-03-05 by a maintainer.** Importing **trimesh** initializes a pyglet OpenGL context that clobbers the EGL context used for offscreen rendering, producing **noise in rendered frames**. Workaround: import trimesh at module top level, *before* env construction. This matters because RoboCasa's entire asset pipeline imports trimesh (`objs_to_mjcf`, `calc_object_bb_reg`, `use_vhacd`, `generate_mesh_coacd`, `mjcf_gen_utils`) — and so will `ie_ground/generate/`. **A pipeline that generates an asset and then renders a rollout in the same process will silently produce corrupted training images.** This is a strong independent argument for the out-of-process boundary in §2.2, and it is M0's explicit test.

Related open issue #779 (corrupted `mjviewer` camera frames). RoboCasa's asset *download* and scene loading need no display; only the Blender-based asset *authoring* script does.

### 6.6 OpenVLA LoRA on 24 GB. **Qualified no on the documented path.**

**The repo's own claim, verbatim from `README.md` L160-163:** *"You can also fine-tune with a smaller GPU, as long as it has at least ~27 GB of memory, by modifying the batch size."* Restated by the successor: `openvla-oft` README, *"Between 1-8 GPUs with 27-80 GB."* `finetune.py`'s docstring benchmarks start at "one 48 GB GPU can fit a batch size of 12." The paper's Table 1 gives LoRA rank-32 at 59.7 GB for batch 16.

**So the documented floor exceeds 24 GB.** The one real counter-datapoint is issue #221 (2025-03-04), where a user reports *"using `batch_size=2` on RTX 3090 (with `grad_accumulation_steps=8`)"* — a 24 GB Ampere card running the stock LoRA script. Their concern there is accuracy, not OOM. Arithmetic supports it: 7.5B bf16 ≈ 15.1 GB frozen weights + ~1 GB for 97.6M LoRA params, grads and AdamW states ≈ 16.1 GB, leaving ~7 GB for activations at batch 1.

**Levers, in order:** (1) **patch in gradient checkpointing — `finetune.py` has none.** `gradient_checkpointing` appears only in the full-FT FSDP/DDP path; adding `vla.gradient_checkpointing_enable()` + `vla.enable_input_require_grads()` after the PEFT wrap is the obvious first fix and **UNCONFIRMED** that anyone has published it. (2) `--batch_size 1 --grad_accumulation_steps 16`. (3) `--shuffle_buffer_size 10000` — the default 100,000 is a **host RAM** buffer. (4) large `--save_steps`, because checkpoint saving loads a **second full bf16 copy on CPU** (`merge_and_unload`) — budget **≥32 GB system RAM**. (5) 4-bit quantization only as a last resort: the flag exists but is annotated *"CAUTION: Reduces memory but hurts performance"*, the paper never benchmarks 4-bit *training*, and issue #286 (open, unanswered, 2025-07-30) reports 4-bit loading currently broken with a `.to()` error.

**The honest sentence for the proposal:** *"OpenVLA's documented LoRA floor is 27 GB. One community report runs it on a 24 GB card at batch_size=2 with grad_accum=8. We would need to add gradient checkpointing, which the script lacks, and budget a week of memory tuning."* Do not write "it fits."

**The data contract, if OpenVLA is kept.** RLDS/TFDS via a fork of `kpertsch/rlds_dataset_builder`; copy `moojink/rlds_dataset_builder`'s LIBERO spec verbatim (it is by an OpenVLA co-first-author and **reads robomimic-layout HDF5 directly with h5py**, so it is ~90% of a converter). Per timestep: `image` + `wrist_image` 256×256 uint8 JPEG, `state` (8,), `action` (7,), plus `discount`/`reward`/`is_first`/`is_last`/`is_terminal`/`language_instruction`, and `episode_metadata.file_path`. Skip `language_embedding`.

Four details that will silently corrupt training if wrong:

- **Action dims 0–5 are DELTAS; dim 6 (gripper) is ABSOLUTE and is not normalized.** Contract comment in `materialize.py`: `absolute_action_mask = [False]*6 + [True]`.
- **Gripper: 1.0 = OPEN, 0.0 = CLOSED. Raw robosuite is the opposite sign** (−1 open, +1 close). `libero_dataset_transform` does `invert_gripper_actions(clip(x, 0, 1))`. Getting this backwards produces a policy that grips at exactly the wrong moments and is very hard to debug.
- **Rotation is axis-angle in the world frame** despite the enum comment saying "Roll-Pitch-Yaw" — OpenVLA passes dims 0:6 through unchanged, and robosuite's `OSC_POSE` is axis-angle. Pick one convention and use it identically at train and deploy.
- **Do not normalize.** The loader computes Q01/Q99 statistics itself (`BOUNDS_Q99`) and caches them; supplying pre-normalized actions double-normalizes.

Also: vanilla OpenVLA uses **one** third-person camera (`load_camera_views=("primary",)`) and discards `wrist_image` at load time — **emit it anyway**, since OFT, π₀ and GR00T all use it and re-running the sim later is expensive. Window is 1 frame, no action chunking. Filter no-ops using the `is_noop` criterion from `regenerate_libero_dataset.py`; OpenVLA's published LIBERO gains depend on it. And LIBERO's builder flips images 180° because robosuite renders upside-down — check this.

**Alternatives, sourced:**

| Model | Documented single-24 GB fine-tune | LeRobot native |
|---|---|---|
| OpenVLA (LoRA) | ✗ — states ~27 GB | ✗ |
| OpenVLA-OFT | ✗ — 25.6 GB minimum | ✗ |
| **π₀ / openpi** | **✓ — README: "> 22.5 GB \| RTX 4090"** | ✓ |
| **SmolVLA** | **✓ — ~10–16 GB @ batch 8** | ✓ |
| GR00T N1.7 | ✗ — 40 GB+ | ✓ |

LeRobot ships first-class RoboCasa365 support (`docs/source/robocasa.mdx`) including a released **`lerobot/smolvla_robocasa` checkpoint** and a documented fine-tune command. That is the strongest single argument for Open Decision 4.

---

## 7. Risks, ordered by how much they would hurt, each with the cheapest probe

| # | Risk | Cheapest probe that would tell you early | Cost |
|---|---|---|---|
| 1 | **Extraction accuracy on wild video is too low to be useful.** The core research risk; everything downstream is conditional on it. | 50 EPIC-KITCHENS clips through a closed VLM API with the JSON schema. Hand-score verbs, object args, boundaries. Do this **before writing any pipeline code.** | 1 day, ~$1 |
| 2 | **Grounding discard rate is so high the corpus is tiny.** A 70% discard rate turns 100k clips into a small dataset and kills the scaling story. | Take the object-noun distribution from probe 1 and match it against RoboCasa's ~350 categories by string + embedding similarity. No grounding code needed. | ½ day |
| 3 | **The training target doesn't fit 24 GB / OpenVLA is a dead end.** Would invalidate the Stage D format and the proposal's framing. | Fine-tune SmolVLA from `lerobot/smolvla_robocasa` on 100 stock RoboCasa demos. Settles Open Decision 4 outright. **Runnable today.** | 1 day |
| 4 | **Generated assets are unusable in physics** — they compile and render but behave insanely. | 5 EmbodiedGen outputs → `calc_object_bb_reg.py` → drop-and-settle test in a RoboCasa scene. | 2 days |
| 5 | **The RoboCasa MimicGen fork is stale** (last commit predates the v1.0 release; unvalidated against v1.0.1's 1.5× horizon change). | Run one of its 65 shipped task templates end to end against robocasa v1.0.1. | 1 day |
| 6 | **Reachability breaks the invariant.** UR5e/IIWA cannot reach placements a Franka can, so "one script, four arms" fails not on representation but on workspace. | Milestone 2 *is* this probe — and it is deliberately placed before the extractor for exactly this reason. | (in M2) |
| 7 | **EGL frame corruption from trimesh** (robosuite #798) silently poisons training images. | Render 100 frames with trimesh imported before vs. after env construction; compare pixel statistics. | 2 hours |
| 8 | **The three-CUDA-environment tax** eats a week mid-project. | Build all three environments (100DOH Py3.8/CU11.3; SAM 3.1 Py3.12/CU12.6; TRELLIS CU12.4) on day one, before pipeline code. | 2 days |
| 9 | **Contact point → stable grasp doesn't work** in MuJoCo contact physics. The grip stream is half the architecture. | Hand-annotate 10 contact points on stock RoboCasa assets, run the primitive, count stable lifts. No perception needed. | 1 day |
| 10 | **`pip install ompl` doesn't import**, and the planner story reverts to a build project. | `pip install ompl` and plan once in an empty scene; time 100 plans. | 1 hour |
| 11 | **The semantic filter doesn't catch mislabeled rollouts**, so label-correlated noise reaches training anyway. | Corrupt 50 successful rollouts by swapping their instructions; measure the rejection rate. | ½ day |
| 12 | **TRELLIS.2 doesn't fit 24 GB.** | Run it once at 512³ on the 4090. If it OOMs, the fallbacks are known (FP16 v1 fork, alternate backend, rent an A100 for one offline pass). | 2 hours |

Risks 1, 2, 3, 7 and 10 total under four days and can all be run before the repo exists. **Doing that block first is the strongest recommendation in this document.**

---

## 8. One-way doors

Reversible unless listed here.

- **The `GoalScript` schema's major version**, once a corpus has been processed. Reprocessing 100k clips to add a field is weeks. This is why §1.3's four gaps (bimanual, open verb set, source disagreement, completeness) should be closed *before* M4.
- **The dataset format**, once episodes exist at scale. LeRobot → RLDS is derivable; RLDS → LeRobot is lossier (RLDS discards wrist views at load, and OpenVLA's normalization statistics are baked next to a checkpoint).
- **RoboCasa v0.2 vs RoboCasa365.** Scene IDs, task names, fixture classes and the dataset format all differ. Switching after data exists invalidates it.
- **Emitting only a single camera view.** Re-running the sim to add a wrist camera later is a full regeneration.
- **Choosing non-commercially-licensed model weights** for a standing pipeline component, if there is any downstream ambition beyond the paper.

Explicitly reversible, and chosen for that reason: the transport implementation (interface-isolated), the VLM behind the verb head (API or local, adapter-isolated), the image-to-3D backend (EmbodiedGen is backend-agnostic), the planner library, and the arm.

---

## 9. Open decisions — for you, unanswered

These are the places I would otherwise be guessing. My lean is given where I have one; the question is the deliverable.

**1. How much of the extractor gets stubbed in the first pass?**
My lean: stub it entirely through M3 (hand-written scripts only), then build the *semantics* head against a closed API in M4 and defer the contact stack to M5. That front-loads the sim half, matching the brief. The counter-argument is that it delays the project's central risk (Risk 1) by a month — which is why probe 1 exists as a separate one-day experiment that does not require the pipeline. **Do you want the extractor risk probed in week 1 as a throwaway script, accepting that its code gets discarded?**

**2. Does asset generation belong in the first milestone or the third?**
My lean: third (M6). It depends on a model at the 24 GB line, an external API key, and its own CUDA environment — three variance sources unrelated to whether the core idea works. The counter-argument is real, though: `grounding_rate` is a headline metric, and without the generation branch its denominator is wrong from day one, so every number before M6 is provisional. **Is a provisional grounding rate acceptable for two months?**

**3. RoboCasa's current release, or RoboCasa365?**
My lean: **RoboCasa365 (v1.0.1)**, decisively. 2,500 scenes vs 120, 365 tasks, actively developed, and it is where the MimicGen fork and LeRobot path live. v0.2 is a dead end. The costs are real: LeRobot instead of robomimic HDF5, robosuite from git master, brittle `==` pins with hard import asserts, and a MimicGen fork whose last commit predates the release. **Confirm — and note this is a one-way door once data exists.**

**4. The dataset format and the training target. The biggest question in this document.**
The brief assumes robomimic HDF5 → OpenVLA. Verification says RoboCasa365 emits LeRobot, OpenVLA's floor is 27 GB and the repo is frozen, its successor needs 25.6 GB, and π₀ (documented for the 4090) and SmolVLA (~10–16 GB) both take LeRobot natively — with a `lerobot/smolvla_robocasa` checkpoint already published. **Do we (a) emit LeRobot and switch the training target, (b) emit LeRobot and derive RLDS for an OpenVLA comparison, or (c) keep OpenVLA as the headline and absorb the 27 GB problem?** I lean (b). Probe 3 settles it in a day.

**5. Does the planner ship in M3, or does interpolate-and-filter carry the first result?**
My lean: build the interpolator in M1 (you need it as the ablation regardless) and the planner in M3, before the extractor. The argument for deferring is that the sim half produces data either way and the extractor is the riskier unknown. The argument against deferring is Pushback B — without a planner, "re-derives its own motion" is not true. **Is the planner a paper claim or an implementation detail?** My reading of [[architecture]] says claim.

**6. Closed API or local VLM for the verb head?**
My lean: API for the pilot (~$2–8 per 1000 clips, and it establishes a quality ceiling), local for the scaled run and for reproducibility in the paper. The cost is maintaining two adapters and a possible quality gap between pilot numbers and scaled numbers. **Is an API dependency acceptable in the reported pipeline, or must every number be reproducible locally?**

**7. Licensing posture.**
The best available model in three stages is non-commercial (WiLoR, HOPformer/EPIC-Contact, MANO, UniDepth, the main DA3 checkpoints), plus Ultralytics AGPL inside WiLoR and SAM's bespoke license. Permissive alternatives exist for depth (MoGe-2, MIT) and generation (TRELLIS.2 MIT, EmbodiedGen Apache) but not for hand pose. **Is a non-commercial pipeline acceptable, or should the plan pay a quality cost to stay permissive?**

**8. Adopt EPIC-Contact / HOPformer, or keep the contact stack modular?**
Adopting it could collapse M5 from 2–3 weeks to under one: 62.3K EPIC frames with dense per-frame 3D hand-object contact, bimanual MANO plus object pose, one forward pass. The costs are a CC BY-NC dependency, a tighter coupling to EPIC-KITCHENS specifically (weakening the wild-video claim), and losing the modularity that lets individual components be ablated. **Shortcut, or keep the stack decomposed because the ablation is part of the contribution?**

**9. Where does grasp feasibility live, and what does `contact` actually store?**
Two linked questions. (a) If Stage B discards an asset because no parallel jaw could grasp it, `grounding_rate` becomes arm-specific and the invariant leaks; my lean is that the check lives in Stage C and shows up as `task_success`, not `generation_yield`. (b) Does `contact` store the fitted `(point, normal, principal_axis, extent)` from §1.2, or the **raw hand-mesh ∩ object-mask point set** in object-local coordinates, leaving all fitting to Stage C? My lean is the raw point set — uglier, larger, and much harder to leak an embodiment through. **Both, please.**

**10. Repo shape.**
One repo with dependency groups (as laid out in §2.1), or two repos split at the Stage B/C boundary — which would make the robot-free invariant structural rather than tested? One repo keeps the schema in one place and the invariant test runnable in CI; two repos make the invariant nearly unfalsifiable but make every cross-stage change a two-PR affair. **My lean is one repo, because the invariant test is stronger evidence than the file layout — but it is your repo to live in.**

---

## 10. What Claude Code should be handed

For the implementing session, in order: §1.2 (the schema, with §1.3's four gaps closed by your answers to Open Decisions 1 and 9), §2.1 (package layout), §2.3 (all four enforcement layers, written before the code they constrain), §4 (`ie_metrics/definitions.py`, written before any result exists), and §3's M0 and M1 only. Do not hand it M4 onward until Open Decisions 1–5 are answered — the milestones after M3 branch on them.

The pin table in §6.1 and the sharp-edge list in §6.2 should go into the repo as `docs/environment.md` verbatim, because every one of those items is a multi-hour debugging session for anyone who does not know it in advance.
