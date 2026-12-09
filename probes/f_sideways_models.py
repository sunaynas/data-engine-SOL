"""Sideways-bias models Y / G / B (recon-fixes.md rule, Dec 9). CPU, read-only. Reads runs/fix/container_offset.json
(sim centre and reference step per object), the c11 specs, and the DROID trajectory.h5 (gripper orientation:
observation/robot_state/cartesian_position[:, 3:], Euler xyz as used for cam2base)."""
import json, sys
from pathlib import Path
import h5py, numpy as np
from scipy.spatial.transform import Rotation as Rot

rows = json.loads(Path("runs/fix/container_offset.json").read_text())
E_, Y_, G_, S_ = [], [], [], []
for r in rows:
    sc = r["scene"]; R = Path(f"runs/fix-eye/{sc}")
    spec = json.loads((R / "stereo-refit/scene_spec.json").read_text())
    rep = json.loads((R / "replay/c11_stereo_refit-none/replay.json").read_text()); z = np.load(R / "replay/c11_stereo_refit-none/traj.npz")
    o = spec["objects"][int(rep[r["role"]][1:])]; q = o["init_quat_wxyz"]; Rm = Rot.from_quat([q[1], q[2], q[3], q[0]]).as_matrix()
    com = np.asarray(o["init_pos"]) + Rm @ np.asarray(o["inertial_pos"]); k = r["ref_step"]; site = z["grip_site"][k]
    e = (com - site)[:2]; cam = np.asarray(spec["cam2world"])[:3, 3]
    ep = sc[3:]; f = h5py.File(Path.home() / "vla-recon/droid" / ep / "trajectory.h5")
    Rg = Rot.from_euler("xyz", f["observation/robot_state/cartesian_position"][k, 3:]).as_matrix()
    d = (site - cam)[:2]
    E_.append(e); Y_.append(np.array([-d[1], d[0]])); G_.append(Rg[:2, :]); S_.append(sc)
E_ = np.array(E_); Y_ = np.array(Y_); G_ = np.array(G_); S_ = np.array(S_)

def fit(model, idx):
    e = E_[idx].ravel()
    if model == "Y": A = Y_[idx].reshape(-1, 1)
    if model == "G": A = G_[idx].reshape(-1, 3)
    if model == "B": A = np.tile(np.eye(2), (len(idx), 1))
    if model == "none": return np.zeros(0), A[:, :0] if False else None
    p, *_ = np.linalg.lstsq(A, e, rcond=None); return p

def pred(model, p, idx):
    if model == "none": return np.zeros((len(idx), 2))
    A = {"Y": Y_[idx].reshape(-1, 1), "G": G_[idx].reshape(-1, 3), "B": np.tile(np.eye(2), (len(idx), 1))}[model]
    return (A @ p).reshape(-1, 2)

allidx = np.arange(len(E_)); out = {}
for m in ["none", "B", "Y", "G"]:
    p = fit(m, allidx) if m != "none" else None
    rin = float(np.sqrt(((E_ - pred(m, p, allidx)) ** 2).sum(1).mean()))
    res = []
    for s in np.unique(S_):
        tr, te = np.flatnonzero(S_ != s), np.flatnonzero(S_ == s)
        pp = fit(m, tr) if m != "none" else None
        res.append(E_[te] - pred(m, pp, te))
    rlo = float(np.sqrt((np.concatenate(res) ** 2).sum(1).mean()))
    par = None if p is None else (f"theta = {np.degrees(p[0]):.2f} deg" if m == "Y" else np.round(100 * p, 1).tolist())
    out[m] = {"rms_in_cm": round(100 * rin, 2), "rms_leave_one_scene_out_cm": round(100 * rlo, 2), "params": par}
    print(m, out[m])
Path("runs/fix/sideways_models.json").write_text(json.dumps(out, indent=1))
