"""D1: open-loop replay of a DROID episode in a SimFoundry scene, scored with SceneRig's centroid-in-container check.

World frame = SimFoundry's world (counter/table plane at z=0, gravity -z). The robot (robosuite Panda + Robotiq85Gripper,
the DROID hardware) is attached at T_world_base = cam2world_SimFoundry @ inv(cam2base_KarlP): the camera is the one
shared frame. KarlP: [x y z rx ry rz], Euler "xyz", camera -> base, OpenCV axes (checked by probes/d0_droid_calib_check.py).

Replay: arm joints follow observation/robot_state/joint_positions kinematically (qpos and finite-difference qvel set
before every physics step, linear interpolation between the 15 Hz samples); the gripper follows
action/gripper_position (0 open .. 1 closed) through robosuite's position actuators, ctrl = 0.8 * g. Objects move only
through physics. Before the replay, 1 s settle with the arm held at step 0 and the gripper open.

Success (SceneRig App. C.4-C.5, as adapted here): at the end, the moved object's centre of mass lies inside the
container's axis-aligned box in xy (collision hulls, world frame, at the end of the replay) and between the container's
bottom and 5 cm above its top.
MuJoCo/robosuite only (no trimesh in this process).
"""
import os

os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")
import argparse
import json
import sys
from pathlib import Path

import h5py
import imageio
import mujoco
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation as R

sys.path.insert(0, str(Path(__file__).parent))
import r1_settle as r1  # noqa: E402
from d0_droid_calib_check import cam2base_matrix  # noqa: E402
from robosuite.models.grippers import NullGripper, Robotiq85Gripper  # noqa: E402
from robosuite.models.robots import Panda  # noqa: E402

HZ = 15.0
SETTLE_S = 1.0
GRIP_SCALE = 0.8
VID_W, VID_H = 640, 360
# --gripper parallel (Fix 4b, Dec 3): a plain parallel jaw in place of robosuite's Robotiq 2F-85 linkage. Pads sit where
# the 2F-85's pads sit (hand frame, measured from robosuite's model: open at y = +-0.04, z = 0.127-0.135; grip site at
# z = 0.145), close along hand y, and are coupled (one drive, like the 2F-85's single motor). The drive applies a
# constant force, so the pads squeeze with a set force once they meet the object; joint damping sets the closing speed.
# Bench (gravcomp on, 4 cm box, 0.1 kg): measured per-pad force 20.0 / 40.0 / 101.5 N for 20 / 40 / 100 N; held
# (7-10 mm slip in 1.5 s); at 200 N the box is pushed sideways out of the grip.
PJ_OPEN_Y = 0.0425        # pad centre, |y| when open (2F-85 stroke 85 mm)
PJ_Z = 0.131              # pad centre height below the hand (hand frame +z)
PJ_PAD = [0.011, 0.004, 0.019]  # pad half-sizes (x width, y thickness, z height), like the 2F-85 fingertip box
PJ_SPEED = 0.1            # m/s free closing speed (2F-85: 20-150 mm/s): joint damping = drive force / PJ_SPEED
PJ_PAD_MASS = 0.05
PJ_ARMATURE = 0.1         # slide-joint armature (kg) and joint-limit time constant (s): without them the 50 g pads
PJ_LIMIT_TC = 0.004       # push 2-4 cm through the soft joint limits under the drive force (bench: within 1.4 mm with)


def quat_wxyz(Rm):
    x, y, z, w = R.from_matrix(Rm).as_quat()
    return [w, x, y, z]


def scale_spec(spec, s):
    """Scale the whole SimFoundry world by s about the point under the camera on the support plane (Cx, Cy, 0), so the
    support plane stays at z=0, every object keeps its pixel position in the input camera, and depths scale by s.
    Meshes and hulls scale by s, mass by s^3, inertia by s^5 (constant density)."""
    c2w = np.asarray(spec["cam2world"], dtype=float).copy()
    pivot = np.array([c2w[0, 3], c2w[1, 3], 0.0])
    out = json.loads(json.dumps(spec))
    c2w[:3, 3] = pivot + s * (c2w[:3, 3] - pivot)
    out["cam2world"] = c2w.tolist()
    for o in out["objects"]:
        o["init_pos"] = (pivot + s * (np.asarray(o["init_pos"]) - pivot)).tolist()
        o["inertial_pos"] = (s * np.asarray(o["inertial_pos"])).tolist()
        o["mass"] = o["mass"] * s ** 3
        o["diaginertia"] = (np.asarray(o["diaginertia"]) * s ** 5).tolist()
        # visual_scale multiplies (before Dec 8 it was overwritten with s: the drawn mesh lost the per-object snap
        # scale; colliders were scaled correctly, so physics was unaffected)
        vs = o.get("visual_scale") or 1.0  # scalar, or per-axis since F6 (Dec 9)
        o["visual_scale"] = vs * s if np.isscalar(vs) else (np.asarray(vs) * s).tolist()
        for h in o["hulls"]:
            h["scale"] = (np.asarray(h["scale"]) * s).tolist()
        for bx in o.get("collision_boxes", []):  # f5_proxies boxes: object-frame pos and half sizes
            bx["pos"] = (np.asarray(bx["pos"]) * s).tolist()
            bx["half"] = (np.asarray(bx["half"]) * s).tolist()
    out["world_scale_applied"] = s
    return out


def grasp_scale(spec, c2b, q_grasp, obj_index):
    """Scale s that puts the grasped object's centre (pushed along its camera ray) closest to the robot's grip site at
    the grasp step (least squares along the ray). Uses the demonstration, so it is a calibration, not a prediction."""
    m, T_wb, _ = build(spec, c2b, [1, 0, 1, 0], 1280, 720)
    d = mujoco.MjData(m)
    jn = names(m, mujoco.mjtObj.mjOBJ_JOINT, m.njnt)
    arm = sorted([j for j, n in enumerate(jn) if "robot0_joint" in n], key=lambda j: int(jn[j].split("joint")[-1]))
    d.qpos[[m.jnt_qposadr[j] for j in arm]] = q_grasp
    mujoco.mj_forward(m, d)
    site = next(i for i, n in enumerate(names(m, mujoco.mjtObj.mjOBJ_SITE, m.nsite)) if n.endswith("grip_site"))
    w2c = np.linalg.inv(np.asarray(spec["cam2world"]))
    p_tip = w2c[:3, :3] @ d.site_xpos[site] + w2c[:3, 3]
    p_obj = w2c[:3, :3] @ np.asarray(spec["objects"][obj_index]["init_pos"]) + w2c[:3, 3]
    s = float(p_tip @ p_obj / (p_obj @ p_obj))
    return s, p_tip.tolist(), p_obj.tolist()


def add_parallel_jaw(child, force_N, friction, mount_roll_deg=0.0):
    """replace nothing: add two coupled sliding pads to robosuite's bare Panda hand (NullGripper), see PJ_* above.
    mount_roll_deg: pads mounted on a body rolled about the hand z axis (A1: DROID's 2F-85 sits square to the flange,
    i.e. +45 deg from robosuite's Franka-hand frame)."""
    x, y, z, w = R.from_euler("z", mount_roll_deg, degrees=True).as_quat()
    hand = child.body("robot0_right_hand").add_body(name="gripper0_pj_mount", quat=[w, x, y, z])
    child.site("gripper0_grip_site").pos = [0, 0, 0.145]
    child.site("gripper0_grip_site_cylinder").pos = [0, 0, 0.145]
    joints = []
    for side, sgn in (("left", -1.0), ("right", 1.0)):
        b = hand.add_body(name=f"gripper0_{side}_pj_finger", pos=[0, sgn * PJ_OPEN_Y, PJ_Z])
        j = b.add_joint(name=f"gripper0_{side}_pj_joint", type=mujoco.mjtJoint.mjJNT_SLIDE, axis=[0, -sgn, 0],
                        range=[0, PJ_OPEN_Y], limited=mujoco.mjtLimited.mjLIMITED_TRUE, damping=2 * force_N / PJ_SPEED,
                        armature=PJ_ARMATURE, solref_limit=[PJ_LIMIT_TC, 1])
        b.add_geom(name=f"gripper0_{side}_fingerpad_collision", type=mujoco.mjtGeom.mjGEOM_BOX, size=PJ_PAD,
                   mass=PJ_PAD_MASS, friction=friction, condim=4, rgba=[0.2, 0.2, 0.2, 1])
        # finger stem up to the hand: visual only (no collisions), so the pads are the only contact surfaces
        b.add_geom(name=f"gripper0_{side}_pj_stem_visual", type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.009, 0.004, 0.03],
                   pos=[0, 0, -0.045], contype=0, conaffinity=0, mass=0.01, rgba=[0.3, 0.3, 0.3, 1])
        joints.append(j.name)
    e = child.add_equality()  # right joint = left joint (eq data[0:5] = polycoef)
    e.name, e.type, e.objtype = "gripper0_pj_couple", mujoco.mjtEq.mjEQ_JOINT, mujoco.mjtObj.mjOBJ_JOINT
    e.name1, e.name2 = joints[1], joints[0]
    e.data[:5] = [0, 1, 0, 0, 0]
    a = child.add_actuator()
    # constant-force drive (like the 2F-85's force mode): ctrl +1 squeezes with 2*force_N on the coupled pair (about
    # force_N per pad once both pads touch), -1 opens; joint damping limits the closing speed
    a.name, a.trntype, a.target = "gripper0_pj_drive", mujoco.mjtTrn.mjTRN_JOINT, joints[0]
    a.gaintype, a.biastype = mujoco.mjtGain.mjGAIN_FIXED, mujoco.mjtBias.mjBIAS_NONE
    a.gainprm[0] = 1.0
    a.gear[0] = 2 * force_N
    a.ctrllimited, a.ctrlrange = mujoco.mjtLimited.mjLIMITED_TRUE, [-1, 1]


def build(spec, c2b, K_droid, W_d, H_d, weld_object=None, gripper="robotiq", pj_force=40.0, pj_friction=(1.0, 0.005, 0.0001),
          arm_gravcomp=False, robot_dz=0.0, mount_roll=0.0):
    W, H = 448 * r1.UP, 252 * r1.UP
    parent = mujoco.MjSpec.from_string(r1.build_xml(spec, W, H))
    c2w = np.asarray(spec["cam2world"])
    T_wb = c2w @ np.linalg.inv(c2b)
    T_wb[2, 3] += robot_dz  # A3: vertical offset of the robot relative to the whole scene (world z)
    robot = Panda()
    robot.add_gripper(NullGripper() if gripper == "parallel" else Robotiq85Gripper())
    child = mujoco.MjSpec.from_string(robot.get_xml())
    if gripper == "parallel":
        add_parallel_jaw(child, pj_force, list(pj_friction), mount_roll)
    elif mount_roll:
        root = next(b for b in child.bodies if b.name == "gripper0_robotiq_85_adapter_link")
        x, y, z, w = R.from_euler("z", mount_roll, degrees=True).as_quat()
        root.quat = [w, x, y, z]
    if arm_gravcomp:
        # Fix 4b: the replay sets the arm's qpos every substep; without this, gravity pulls the arm down inside each
        # step and the reset lifts it back, which ratchets a held object out of the grip (bench: 2.7 cm/s steady slip
        # at 20 N per pad). Must be set before compiling (MuJoCo applies gravcomp only if ngravcomp > 0 at compile).
        for b in child.bodies:
            if b.name.startswith(("robot0_", "gripper0_")):
                b.gravcomp = 1.0
    fr = parent.worldbody.add_frame(pos=T_wb[:3, 3], quat=quat_wxyz(T_wb[:3, :3]))
    fr.attach_body(child.worldbody.first_body(), "r_", "")
    # DROID camera in world: the SimFoundry input camera pose, with the real (KarlP) intrinsics, for side-by-side video
    fx, cx, fy, cy = K_droid
    s = VID_W / W_d
    cam = parent.worldbody.add_camera(name="droid", pos=c2w[:3, 3], quat=quat_wxyz(c2w[:3, :3] @ np.diag([1.0, -1.0, -1.0])))
    cam.resolution = [VID_W, VID_H]
    cam.sensor_size = [VID_W / 1000, VID_H / 1000]
    cam.focal_pixel = [fx * s, fy * s]
    cam.principal_pixel = [cx * s - VID_W / 2, VID_H / 2 - cy * s]
    parent.visual.global_.offwidth = max(W, VID_W)
    parent.visual.global_.offheight = max(H, VID_H)
    m = parent.compile()
    if weld_object is not None:
        # grasp assist: an inactive weld between the hand (the body carrying the grip site) and the object; the replay
        # loop switches it on and off. eq_data layout and the relpose convention (body2 in body1's frame) were
        # checked against MuJoCo 3.3.1 (mjmodel.h, and a two-body drift test).
        site = next(i for i in range(m.nsite) if (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_SITE, i) or "").endswith("grip_site"))
        hand = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, int(m.site_bodyid[site]))
        e = parent.add_equality()
        e.name, e.type, e.objtype = "grasp_assist", mujoco.mjtEq.mjEQ_WELD, mujoco.mjtObj.mjOBJ_BODY
        e.name1, e.name2, e.active = hand, weld_object, False
        m = parent.compile()
    return m, T_wb, parent.to_xml()


def names(m, objtype, n):
    return [mujoco.mj_id2name(m, objtype, i) or "" for i in range(n)]


def body_hull_box(m, d, b):
    """world AABB of a body's colliding geoms: mesh hull vertices and box corners."""
    pts = []
    corners = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)
    for g in range(m.ngeom):
        if m.geom_bodyid[g] != b or m.geom_contype[g] == 0:
            continue
        if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
            mid = m.geom_dataid[g]
            v = m.mesh_vert[m.mesh_vertadr[mid]: m.mesh_vertadr[mid] + m.mesh_vertnum[mid]]
        elif m.geom_type[g] == mujoco.mjtGeom.mjGEOM_BOX:
            v = corners * m.geom_size[g]
        else:
            continue
        pts.append(v @ d.geom_xmat[g].reshape(3, 3).T + d.geom_xpos[g])
    p = np.concatenate(pts)
    return p.min(0), p.max(0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path, help="scene_spec.json from r1_build_mjcf.py")
    ap.add_argument("--episode-dir", required=True, type=Path)
    ap.add_argument("--karlp", required=True, type=Path)
    ap.add_argument("--cam2base-json", type=Path, default=None,
                    help="F9: refined cam2base (4x4 under key c2b_new) replacing KarlP's; default KarlP")
    ap.add_argument("--object", required=True, help="body name of the moved object, e.g. o1")
    ap.add_argument("--container", required=True, help="body name of the container / target, e.g. o0")
    ap.add_argument("--grip", default="position", help='"position": ctrl = 0.8*cmd; "binary": full close while cmd > 0.5 '
                    '(like a force-limited Robotiq that keeps squeezing once it meets the object); "recorded" (F11, parallel '
                    'jaw only): follow the recorded opening until the real gripper has closed, then squeeze')
    ap.add_argument("--assist", default="none", help='"none" or "weld": attach the object to the hand (kinematically) while '
                    'the gripper is commanded closed and both fingers touch it; released when the command opens')
    ap.add_argument("--scale", default="none", help='"none", "grasp" (calibrate from the recorded grasp), or a number')
    # Fix 4 (Dec 4) gripper physics; defaults = robosuite's model unchanged (position actuators kp 20, no force limit)
    ap.add_argument("--grip-kp", type=float, default=None, help="position-actuator gain for both finger actuators")
    ap.add_argument("--grip-force", type=float, default=None, help="actuator force (joint torque, N m) limit, +-value")
    ap.add_argument("--pad-friction", default=None, help='"slide torsion roll" for finger pad and tip geoms')
    ap.add_argument("--pad-condim", type=int, default=None, help="condim for finger pad and tip geoms (3, 4 or 6)")
    ap.add_argument("--noslip", type=int, default=None, help="opt.noslip_iterations")
    ap.add_argument("--gripper", default="robotiq", choices=["robotiq", "parallel"],
                    help="robotiq: robosuite Robotiq85Gripper (default); parallel: coupled sliding pads, force-capped (Fix 4b)")
    ap.add_argument("--pj-force", type=float, default=40.0, help="parallel: target squeeze per pad (N); 2F-85 spec 20-235 N")
    ap.add_argument("--pj-friction", default="1.0 0.005 0.0001", help='parallel: pad "slide torsion roll" friction')
    ap.add_argument("--arm-gravcomp", action="store_true", help="gravity compensation on robot and gripper bodies (Fix 4b)")
    # A3 (Dec 8): placement and friction sweeps
    ap.add_argument("--shift-object", default=None, help='"dx dy dz" world metres added to the moved object\'s start '
                    'position (after any --scale)')
    ap.add_argument("--shift-container", default=None, help='"dx dy dz" world metres added to the container\'s start '
                    'position (S-search stage 2, Dec 18; default off)')
    ap.add_argument("--shift-scene-z", type=float, default=0.0, help="raise the whole scene (supports and objects) by this "
                    "much relative to the robot (implemented by lowering the robot), metres")
    ap.add_argument("--object-mass", type=float, default=None, help="A4: mass of the moved object, kg (after scaling)")
    ap.add_argument("--object-friction", type=float, default=None, help="sliding friction of the moved object's geoms, "
                    "with geom priority 1 so it overrides the other geom's value in every contact (MuJoCo 3.3.1 takes the "
                    "max of the two otherwise; checked)")
    ap.add_argument("--multiccd", action="store_true", help="F10: several contact points per convex pair (default: one, so "
                    "mesh objects rock and creep on the table)")
    ap.add_argument("--no-video", action="store_true", help="skip rendering (faster sweeps)")
    ap.add_argument("--mount-roll", type=float, default=0.0, help="gripper mount roll about the hand z axis, deg (A1: 45 "
                    "= DROID's 2F-85 square to the flange; 0 = robosuite's Franka-hand mount, used before Dec 8)")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec = json.loads(args.spec.read_text())
    meta = json.loads(next(args.episode_dir.glob("metadata_*.json")).read_text())
    uuid = meta["uuid"]
    ext = json.loads((args.karlp / "cam2base_extrinsics.json").read_text())[uuid]
    serial = next(k for k in ext if k.isdigit())
    intr = json.loads((args.karlp / "intrinsics.json").read_text())[uuid][serial]
    c2b = cam2base_matrix(np.asarray(ext[serial]))
    if args.cam2base_json is not None:  # F9 (Dec 10)
        c2b = np.asarray(json.loads(args.cam2base_json.read_text())["c2b_new"], dtype=float)
    f0 = h5py.File(args.episode_dir / "trajectory.h5")
    g0 = f0["action/gripper_position"][:]
    scale_info = {"mode": args.scale, "s": 1.0}
    if args.scale == "grasp":
        k_g = int(np.argmax(g0 > 0.5))
        s, p_tip, p_obj = grasp_scale(spec, c2b, f0["observation/robot_state/joint_positions"][k_g], int(args.object[1:]))
        scale_info.update(s=round(s, 4), grasp_step=k_g, grip_site_cam_m=np.round(p_tip, 4).tolist(),
                          object_cam_m_unscaled=np.round(p_obj, 4).tolist())
    elif args.scale != "none":
        scale_info["s"] = float(args.scale)
    if scale_info["s"] != 1.0:
        spec = scale_spec(spec, scale_info["s"])
    if args.shift_object:
        oi = int(args.object[1:])
        spec["objects"][oi]["init_pos"] = (np.asarray(spec["objects"][oi]["init_pos"]) +
                                           np.array([float(x) for x in args.shift_object.split()])).tolist()
    if args.shift_container:
        ci = int(args.container[1:])
        spec["objects"][ci]["init_pos"] = (np.asarray(spec["objects"][ci]["init_pos"]) +
                                           np.array([float(x) for x in args.shift_container.split()])).tolist()
    m, T_wb, xml = build(spec, c2b, intr["cameraMatrix"], intr["width"], intr["height"], gripper=args.gripper,
                         pj_force=args.pj_force, pj_friction=[float(x) for x in args.pj_friction.split()],
                         arm_gravcomp=args.arm_gravcomp, robot_dz=-args.shift_scene_z, mount_roll=args.mount_roll)
    (args.out / "model.xml").write_text(xml)
    an0 = names(m, mujoco.mjtObj.mjOBJ_ACTUATOR, m.nu)
    PJ = args.gripper == "parallel"
    gacts = [i for i, n in enumerate(an0) if ("pj_drive" in n if PJ else ("finger_1" in n or "finger_2" in n))]
    gn0 = names(m, mujoco.mjtObj.mjOBJ_GEOM, m.ngeom)
    pads = [g for g, n in enumerate(gn0) if n.endswith("fingerpad_collision") or n.endswith("fingertip_collision")]
    gripper = {"kp": [float(m.actuator_gainprm[a, 0]) for a in gacts],
               "forcelimited": [int(m.actuator_forcelimited[a]) for a in gacts],
               "forcerange": [m.actuator_forcerange[a].tolist() for a in gacts],
               "pad_geoms": [gn0[g] for g in pads], "pad_friction_default": m.geom_friction[pads[0]].tolist(),
               "pad_condim_default": int(m.geom_condim[pads[0]]), "noslip_default": int(m.opt.noslip_iterations)}
    gripper["model"] = args.gripper
    gripper["mount_roll_deg"] = args.mount_roll
    gripper["arm_gravcomp"] = bool(args.arm_gravcomp)
    if PJ:
        gripper.update(pj_force_per_pad_N=args.pj_force, pj_friction=args.pj_friction, pj_closing_speed_mps=PJ_SPEED,
                       pj_stroke_m=2 * PJ_OPEN_Y)
    assert (len(gacts), len(pads)) == ((1, 2) if PJ else (2, 4)), (an0, gripper)
    if args.grip_kp is not None:  # position actuator: gain = kp, bias = [0, -kp, -kv]
        for a in gacts:
            m.actuator_gainprm[a, 0] = args.grip_kp
            m.actuator_biasprm[a, 1] = -args.grip_kp
    if args.grip_force is not None:
        for a in gacts:
            m.actuator_forcelimited[a] = 1
            m.actuator_forcerange[a] = [-args.grip_force, args.grip_force]
    if args.pad_friction is not None:
        m.geom_friction[pads] = [float(x) for x in args.pad_friction.split()]
    if args.pad_condim is not None:
        m.geom_condim[pads] = args.pad_condim
    if args.noslip is not None:
        m.opt.noslip_iterations = args.noslip
    if args.object_friction is not None:
        bo_f = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, args.object)
        ogf = np.arange(m.body_geomadr[bo_f], m.body_geomadr[bo_f] + m.body_geomnum[bo_f])
        m.geom_friction[ogf, 0] = args.object_friction
        m.geom_priority[ogf] = 1
    mass_before = None
    if args.object_mass is not None:
        # A4: set the moved object's mass; inertia scaled by the same factor (same shape, uniform density)
        bo_m = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, args.object)
        mass_before = float(m.body_mass[bo_m])
        m.body_inertia[bo_m] *= args.object_mass / mass_before
        m.body_mass[bo_m] = args.object_mass
        mujoco.mj_setConst(m, mujoco.MjData(m))
    gripper["applied"] = {"kp": args.grip_kp, "force_limit_Nm": args.grip_force, "pad_friction": args.pad_friction,
                          "pad_condim": args.pad_condim, "noslip_iterations": args.noslip}
    if args.multiccd:
        m.opt.enableflags |= int(mujoco.mjtEnableBit.mjENBL_MULTICCD)
    d = mujoco.MjData(m)
    assist = {"mode": args.assist, "engaged_step": None, "released_step": None}
    gn = names(m, mujoco.mjtObj.mjOBJ_GEOM, m.ngeom)
    bn = names(m, mujoco.mjtObj.mjOBJ_BODY, m.nbody)
    # robosuite Robotiq85 bodies are gripper0_left_* / gripper0_right_*; finger geoms carry "finger" in their name
    core = [bn[m.geom_bodyid[g]].split("gripper0_")[-1] if "gripper0_" in bn[m.geom_bodyid[g]] else "" for g in range(m.ngeom)]
    fingers = {side: {g for g in range(m.ngeom) if core[g].startswith(side) and "finger" in gn[g]
                      and m.geom_contype[g] != 0} for side in ("left", "right")}
    assert fingers["left"] and fingers["right"], core
    if args.assist == "weld":
        site_ = next(i for i in range(m.nsite) if (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_SITE, i) or "").endswith("grip_site"))
        b_hand = int(m.site_bodyid[site_])
        bo_ = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, args.object)
        oq, odof = m.jnt_qposadr[m.body_jntadr[bo_]], m.jnt_dofadr[m.body_jntadr[bo_]]
        og = np.arange(m.body_geomadr[bo_], m.body_geomadr[bo_] + m.body_geomnum[bo_])
        att = {"rel": None, "contype": m.geom_contype[og].copy(), "conaff": m.geom_conaffinity[og].copy()}
        assist["method"] = "kinematic attach (object pose set from the hand every step, its contacts off while held)"
        assist["finger_geoms"] = {s: sorted(gn[g] for g in v) for s, v in fingers.items()}

    def pose(b):
        Tb = np.eye(4)
        Tb[:3, :3], Tb[:3, 3] = d.xmat[b].reshape(3, 3), d.xpos[b]
        return Tb

    def touching(side, body):
        for c in d.contact[: d.ncon]:
            g1, g2 = c.geom1, c.geom2
            if (g1 in fingers[side] and m.geom_bodyid[g2] == body) or (g2 in fingers[side] and m.geom_bodyid[g1] == body):
                return True
        return False

    def update_assist(k, gk):
        """Kinematic attach (replaces a weld, which fought the finger contacts and blew up): engage when the gripper is
        commanded closed and fingers on both sides touch the object; while engaged, the object's free joint is set
        from the hand pose every physics step and its contacts are off; release when the command opens."""
        if args.assist != "weld":
            return
        if att["rel"] is None and gk > 0.5 and touching("left", bo) and touching("right", bo):
            att["rel"] = np.linalg.inv(pose(b_hand)) @ pose(bo)
            m.geom_contype[og], m.geom_conaffinity[og] = 0, 0
            if assist["engaged_step"] is None:
                assist["engaged_step"] = k
        elif att["rel"] is not None and gk <= 0.5:
            att["rel"] = None
            m.geom_contype[og], m.geom_conaffinity[og] = att["contype"], att["conaff"]
            d.qvel[odof:odof + 6] = 0
            assist["released_step"] = k
        if att["rel"] is not None:
            To = pose(b_hand) @ att["rel"]
            d.qpos[oq:oq + 3] = To[:3, 3]
            d.qpos[oq + 3:oq + 7] = quat_wxyz(To[:3, :3])
            d.qvel[odof:odof + 6] = 0
            mujoco.mj_forward(m, d)

    jn = names(m, mujoco.mjtObj.mjOBJ_JOINT, m.njnt)
    arm = sorted([j for j, n in enumerate(jn) if "robot0_joint" in n], key=lambda j: int(jn[j].split("joint")[-1]))
    assert len(arm) == 7, jn
    qa, va = [m.jnt_qposadr[j] for j in arm], [m.jnt_dofadr[j] for j in arm]
    an = names(m, mujoco.mjtObj.mjOBJ_ACTUATOR, m.nu)
    grip_act = gacts
    def grip_ctrl(gk):  # gk: recorded command 0 open .. 1 closed
        c = 1.0 if (args.grip == "binary" and gk > 0.5) else gk
        return 2 * c - 1 if PJ else GRIP_SCALE * c  # parallel: force drive, -1 open .. +1 full squeeze
    sn = names(m, mujoco.mjtObj.mjOBJ_SITE, m.nsite)
    grip_site = next(i for i, n in enumerate(sn) if n.endswith("grip_site"))
    bo = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, args.object)
    bc = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, args.container)
    hide = [g for g in range(m.ngeom) if m.geom_group[g] == 3]  # collision hulls: not rendered

    f = h5py.File(args.episode_dir / "trajectory.h5")
    q = f["observation/robot_state/joint_positions"][:]
    g_cmd = f["action/gripper_position"][:]
    ee_rec = f["observation/robot_state/cartesian_position"][:, :3]
    T = len(q)
    rec = None
    if args.grip == "recorded":
        assert PJ, "--grip recorded needs --gripper parallel"
        g_meas = np.clip(f["observation/robot_state/gripper_position"][:], 0, 1)
        kc = int(np.argmax(g_cmd > 0.5))
        kr = next((i for i in range(kc + 1, T) if g_cmd[i] <= 0.5), T)  # release command
        ks = kc + int(np.argmax(g_meas[kc:kr] >= 0.98 * g_meas[kc:kr].max()))  # real gripper has closed
        jq = [m.jnt_qposadr[j] for j, n in enumerate(jn) if n.endswith("_pj_joint")]
        assert len(jq) == 2, jn
        rec = {"close_command_step": kc, "real_closed_step": ks, "release_command_step": kr}

    def recorded_ctrl(k, a):
        """F11. qpos of each pad runs 0 (open) to PJ_OPEN_Y (closed), so the closed fraction is their mean / PJ_OPEN_Y."""
        if ks <= k < kr:
            return 1.0
        want = g_meas[k] + a * (g_meas[min(k + 1, T - 1)] - g_meas[k])
        have = float(np.mean(d.qpos[jq])) / PJ_OPEN_Y
        if k >= kr:
            return -1.0 if have > want else 0.0
        return 1.0 if have < want else (-1.0 if have > want + 0.02 else 0.0)
    n_sub = int(round(1.0 / HZ / m.opt.timestep))

    reader = imageio.get_reader(args.episode_dir / "recordings/MP4" / f"{serial}.mp4", "ffmpeg")
    n_frames = reader.count_frames()
    rend = mujoco.Renderer(m, VID_H, VID_W)
    vopt = mujoco.MjvOption()
    vopt.geomgroup[3] = 0
    vopt.sitegroup[:] = 0  # robosuite's grip-site guide cylinders
    frames = []

    def set_arm(qk, qd):
        d.qpos[qa] = qk
        d.qvel[va] = qd

    def grab(k):
        if args.no_video:
            return
        rend.update_scene(d, camera="droid", scene_option=vopt)
        sim = rend.render().copy()
        real = np.array(Image.fromarray(reader.get_data(min(k, n_frames - 1))).resize((VID_W, VID_H)))
        frames.append(np.concatenate([real, sim], 1))

    # settle with the arm held at step 0, gripper open
    set_arm(q[0], np.zeros(7))
    mujoco.mj_forward(m, d)
    p_obj0, p_con0 = d.xipos[bo].copy(), d.xipos[bc].copy()
    for _ in range(int(SETTLE_S / m.opt.timestep)):
        set_arm(q[0], np.zeros(7))
        d.ctrl[grip_act] = -1.0 if PJ else 0.0
        mujoco.mj_step(m, d)
    p_obj1, p_con1 = d.xipos[bo].copy(), d.xipos[bc].copy()
    grab(0)

    grip_log, vmax, fbuf, pad_mu = [], [0.0], np.zeros(6), [None]
    any_touch = [0]  # A5: substeps with at least one pad touching the object (failure mode "never touched")

    def finger_force(body):
        """summed contact normal force (N) of the left and right finger geoms on `body`."""
        out = [0.0, 0.0]
        for ci in range(d.ncon):
            c = d.contact[ci]
            for k_s, side in enumerate(("left", "right")):
                if (c.geom1 in fingers[side] and m.geom_bodyid[c.geom2] == body) or (c.geom2 in fingers[side] and m.geom_bodyid[c.geom1] == body):
                    pad_mu[0] = float(c.friction[0])
                    mujoco.mj_contactForce(m, d, ci, fbuf)
                    out[k_s] += abs(float(fbuf[0]))
        return out

    obj_traj, site_traj = [d.xipos[bo].copy()], [d.site_xpos[grip_site].copy()]
    for k in range(T - 1):
        qd = (q[k + 1] - q[k]) * HZ
        for s in range(n_sub):
            a = (s + 1) / n_sub
            set_arm(q[k] + a * (q[k + 1] - q[k]), qd)
            gk = float(np.clip(g_cmd[k], 0, 1))
            d.ctrl[grip_act] = recorded_ctrl(k, a) if rec else grip_ctrl(gk)
            mujoco.mj_step(m, d)
            update_assist(k, gk)
            f_side = finger_force(bo)
            if f_side[0] > 0 and f_side[1] > 0:
                grip_log.append((k, f_side[0], f_side[1]))
            if f_side[0] > 0 or f_side[1] > 0:
                any_touch[0] += 1
            vmax[0] = max(vmax[0], float(np.linalg.norm(d.cvel[bo][3:])))
        obj_traj.append(d.xipos[bo].copy())
        site_traj.append(d.site_xpos[grip_site].copy())
        grab(k + 1)
    obj_traj, site_traj = np.array(obj_traj), np.array(site_traj)

    # grasp-time alignment: first step the gripper command passes 0.5
    k_grasp = int(np.argmax(g_cmd > 0.5)) if (g_cmd > 0.5).any() else None
    lo, hi = body_hull_box(m, d, bc)
    c = d.xipos[bo]
    inside_xy = bool(lo[0] <= c[0] <= hi[0] and lo[1] <= c[1] <= hi[1])
    inside_z = bool(lo[2] <= c[2] <= hi[2] + 0.05)
    # sim EE (grip site) vs recorded EE, both in the robot base frame: checks the kinematic replay itself
    T_bw = np.linalg.inv(T_wb)
    site_base = site_traj @ T_bw[:3, :3].T + T_bw[:3, 3]
    res = {
        "uuid": uuid, "lab": meta["lab"], "robot_serial": meta.get("robot_serial"), "camera": serial,
        "karlp_quality_iou": ext.get("quality_metric"), "droid_success": meta.get("success"),
        "scene_spec": str(args.spec), "object": args.object, "container": args.container, "world_scale": scale_info, "grip_mode": args.grip, "grasp_assist": assist,
        "T_world_base": T_wb.round(5).tolist(),
        "base_height_above_support_m": round(float(T_wb[2, 3]), 4),
        "n_steps": T, "hz": HZ, "substeps": n_sub,
        "settle_displacement_m": {"object": round(float(np.linalg.norm(p_obj1 - p_obj0)), 4),
                                  "container": round(float(np.linalg.norm(p_con1 - p_con0)), 4)},
        "grasp_step": k_grasp,
        "grasp_site_to_object_com_m": None if k_grasp is None else round(float(np.linalg.norm(site_traj[k_grasp] - obj_traj[k_grasp])), 4),
        "object_max_lift_m": round(float(obj_traj[:, 2].max() - obj_traj[0, 2]), 4),
        "object_final_displacement_m": round(float(np.linalg.norm(obj_traj[-1] - obj_traj[0])), 4),
        "container_box_world_m": [lo.round(4).tolist(), hi.round(4).tolist()],
        "object_final_com_world_m": c.round(4).tolist(),
        "centroid_in_container_xy": inside_xy, "centroid_in_container_z": inside_z,
        "success": inside_xy and inside_z,
        "gripper": gripper,
        "n_substeps_any_pad_touching": any_touch[0],
        "grip_force_N": None if not grip_log else {
            "n_substeps_both_fingers_touching": len(grip_log), "first_step": int(grip_log[0][0]), "last_step": int(grip_log[-1][0]),
            "median_per_finger": round(float(np.median([min(a, b) for _, a, b in grip_log])), 1),
            "max_per_finger": round(float(max(max(a, b) for _, a, b in grip_log)), 1),
            "p95_per_finger": round(float(np.percentile([max(a, b) for _, a, b in grip_log], 95)), 1)},
        "object_max_speed_mps": round(vmax[0], 3),
        "a3": {"shift_object_m": args.shift_object, "shift_container_m": args.shift_container, "shift_scene_z_m": args.shift_scene_z,
               "object_friction": args.object_friction, "object_mass": args.object_mass,
               "object_mass_before": mass_before, "pad_object_contact_friction_used": pad_mu[0]},
        "multiccd": bool(args.multiccd), "recorded_grip": rec,
        "recorded_ee_vs_sim_grip_site_mean_m": round(float(np.linalg.norm(site_base - ee_rec, axis=1).mean()), 4),
    }
    if frames:
        imageio.mimwrite(args.out / "replay_real_vs_sim.mp4", frames, fps=HZ, macro_block_size=1)
        for k in (0, k_grasp or 0, T - 1):
            Image.fromarray(frames[k]).save(args.out / f"frame_{k:03d}.png")
    np.savez_compressed(args.out / "traj.npz", obj=obj_traj, grip_site=site_traj, q=q, g=g_cmd)
    (args.out / "replay.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
