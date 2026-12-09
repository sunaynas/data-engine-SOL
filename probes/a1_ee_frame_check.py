"""A1 (part 1, CPU): DROID's recorded end-effector pose vs robosuite's Panda forward kinematics.

For every step: robosuite Panda at observation/robot_state/joint_positions -> pose of `right_hand` (robosuite's gripper
mount frame) in the robot base frame. DROID's observation/robot_state/cartesian_position = [x y z a b c]; the Euler
convention is not documented in the files we have and DROID's code is not installed, so both scipy readings are tried
("xyz" extrinsic and "XYZ" intrinsic). For each, rel_k = inv(T_hand_k) @ T_ee_k should be constant over the episode if
the convention is right; its mean is DROID's EE frame expressed in robosuite's hand frame (offset and rotation).
Also reports where robosuite's Robotiq85 `grip_site` and the parallel jaw's pad centre line sit in the hand frame, and
the closing axis of each (hand frame), so a mount-rotation mismatch shows up as an angle.
MuJoCo/robosuite only; no rendering.
"""
import argparse
import json
from pathlib import Path

import h5py
import mujoco
import numpy as np
from scipy.spatial.transform import Rotation as R

from robosuite.models.grippers import Robotiq85Gripper
from robosuite.models.robots import Panda


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode-dirs", nargs="+", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    robot = Panda()
    robot.add_gripper(Robotiq85Gripper())
    m = mujoco.MjSpec.from_string(robot.get_xml()).compile()
    d = mujoco.MjData(m)
    jn = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_JOINT, j) or "" for j in range(m.njnt)]
    arm = sorted([j for j, n in enumerate(jn) if n.startswith("robot0_joint")], key=lambda j: int(jn[j][-1]))
    qa = [m.jnt_qposadr[j] for j in arm]
    hand = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "robot0_right_hand")
    base = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "robot0_base")
    site = next(i for i in range(m.nsite) if (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_SITE, i) or "") == "gripper0_grip_site")
    # Robotiq 2F-85 closing axis in the hand frame: direction between the two finger-pad bodies at q=0
    bn = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, b) or "" for b in range(m.nbody)]
    padL = next(b for b, n in enumerate(bn) if n.endswith("left_inner_finger"))
    padR = next(b for b, n in enumerate(bn) if n.endswith("right_inner_finger"))

    def T(b):
        t = np.eye(4)
        t[:3, :3], t[:3, 3] = d.xmat[b].reshape(3, 3), d.xpos[b]
        return t

    out = {}
    for ed in a.episode_dirs:
        f = h5py.File(ed / "trajectory.h5")
        q = f["observation/robot_state/joint_positions"][:]
        ee = f["observation/robot_state/cartesian_position"][:]
        rels = {"xyz": [], "XYZ": []}
        for k in range(len(q)):
            d.qpos[qa] = q[k]
            mujoco.mj_forward(m, d)
            Tb = T(base)
            Th = np.linalg.inv(Tb) @ T(hand)
            for conv in rels:
                Te = np.eye(4)
                Te[:3, :3], Te[:3, 3] = R.from_euler(conv, ee[k, 3:]).as_matrix(), ee[k, :3]
                rels[conv].append(np.linalg.inv(Th) @ Te)
        res = {}
        for conv, L in rels.items():
            L = np.array(L)
            Rm = R.from_matrix(L[:, :3, :3])
            Rmean = Rm.mean()
            ang = (Rmean.inv() * Rm).magnitude() * 180 / np.pi
            p = L[:, :3, 3]
            res[conv] = {"offset_in_hand_m_mean": p.mean(0).round(4).tolist(), "offset_std_mm": (p.std(0) * 1000).round(2).tolist(),
                         "rot_in_hand_rotvec_deg": (Rmean.as_rotvec() * 180 / np.pi).round(2).tolist(),
                         "rot_in_hand_euler_xyz_deg": Rmean.as_euler("xyz", degrees=True).round(2).tolist(),
                         "rot_spread_deg_median_max": [round(float(np.median(ang)), 3), round(float(ang.max()), 3)]}
        # robosuite gripper geometry in the hand frame (any step)
        Th_w = T(hand)
        inv = np.linalg.inv(Th_w)
        gs = inv[:3, :3] @ d.site_xpos[site] + inv[:3, 3]
        cl = inv[:3, :3] @ (d.xpos[padR] - d.xpos[padL])
        res["robosuite_robotiq_grip_site_in_hand_m"] = gs.round(4).tolist()
        res["robosuite_robotiq_closing_axis_in_hand"] = (cl / np.linalg.norm(cl)).round(4).tolist()
        res["parallel_jaw_closing_axis_in_hand"] = [0, 1, 0]
        res["n_steps"] = len(q)
        out[ed.name] = res
        print(ed.name, json.dumps(res, indent=1))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
