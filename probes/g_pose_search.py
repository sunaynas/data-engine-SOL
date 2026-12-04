"""General pipeline, settle step: sampled 6-DoF pose search with MuJoCo in the loop (no per-scene settings).

Replaces the translation-only push-out (f1_settle "push"), which cannot fix a tilted object and, with a hard cap, either
leaves deep overlaps in place (§6d) or lifts objects out of their image position (§6e). Follows the published pattern
(read Dec 3; report §6f):
  REST3D (arXiv 2605.30338)      cross-entropy search over 6-DoF pose offsets, every candidate simulated; energy =
                                 stability (drift after a short rollout) + penetration + layout (distance from the
                                 reconstructed pose), all soft, no hard cap.
  SimuScene (arXiv 2606.03994)   objects processed in ascending order of their lowest point, earlier ones in the scene;
                                 an object whose gravity-axis displacement exceeds 0.15 x its height is a reconstruction
                                 failure (they resample the mesh; here it is only flagged, see f1_settle).
Rules (fixed before any run):
  order     ascending lowest collision point at the reconstructed pose. Objects not yet placed are parked far away.
  sample    offset d = (dx, dy, dz, rotation vector); rotation about the object's centre of mass, applied before the
            reconstructed orientation. Initial std SIGMA_T (m) / SIGMA_R (rad); K candidates x T rounds; the ELITE
            fraction with the lowest energy sets the next mean and std. The zero offset is always candidate 0, so the
            result is never worse (by E) than the reconstructed pose.
  rollout   ROLLOUT_S of free dynamics (same physics as the 2 s settle) with every placed object free, from rest.
  energy    E = drift_i + rot_i / 10deg + sum_j (drift_j + rot_j / 10deg) + W_PEN * pen_i + |dt| + |dr| / 10deg
            drift in cm, pen_i = deepest overlap of object i with anything (world or placed objects) at the candidate
            pose, in cm; j runs over objects already placed (penalises knocking them).
"""
import mujoco
import mujoco.rollout
import numpy as np
from scipy.spatial.transform import Rotation as R

SIGMA_T, SIGMA_R = 0.03, np.radians(15.0)
K, T, ELITE = 256, 8, 0.05
ROLLOUT_S = 0.3  # §6f; §6g also runs 1.0 s (REST3D: 60 steps, likely 1/60 s each in Isaac Gym; dt not stated)
W_PEN = 2.0
DEG_PER_CM = 10.0  # 10 degrees of rotation cost as much as 1 cm of translation
PARK = np.array([50.0, 50.0, 5.0])


def _wxyz_to_R(q):
    return R.from_quat([q[1], q[2], q[3], q[0]])


def _R_to_wxyz(r):
    x, y, z, w = r.as_quat()
    return np.array([w, x, y, z])


def max_pen(m, d, body, allowed):
    """deepest penetration (m) of `body` against bodies in `allowed` (0 = world)."""
    best = 0.0
    for c in d.contact[: d.ncon]:
        if c.dist >= 0:
            continue
        b1, b2 = m.geom_bodyid[c.geom1], m.geom_bodyid[c.geom2]
        if body in (b1, b2) and (b2 if b1 == body else b1) in allowed:
            best = max(best, -c.dist)
    return float(best)


def angle_deg(qa, qb):
    return float(np.degrees((_wxyz_to_R(qa) * _wxyz_to_R(qb).inv()).magnitude()))


def search(m, d, bid, jadr, order, nthread=8, seed=0, log=print, rollout_s=ROLLOUT_S):
    """places objects in `order` (indices); d.qpos holds the reconstructed poses on entry and the chosen poses on exit.
    Returns per-object report dicts (keyed by index)."""
    rng = np.random.default_rng(seed)
    n = len(bid)
    q_rec = d.qpos.copy()
    nstep = max(1, round(rollout_s / m.opt.timestep))
    spec = mujoco.mjtState.mjSTATE_FULLPHYSICS
    nstate = mujoco.mj_stateSize(m, spec)
    datas = [mujoco.MjData(m) for _ in range(nthread)]
    base = q_rec.copy()  # placed objects at their chosen poses, the rest parked; every candidate starts from it
    for k, i in enumerate(order):
        base[jadr[i]: jadr[i] + 3] = PARK + [5.0 * k, 0, 0]
    placed, rep, q_place = [], {}, {}
    for i in order:
        a = jadr[i]
        p0, q0 = q_rec[a: a + 3].copy(), q_rec[a + 3: a + 7].copy()
        d.qpos[:] = base
        d.qpos[a: a + 7] = q_rec[a: a + 7]
        d.qvel[:] = 0
        mujoco.mj_forward(m, d)
        com0 = d.xipos[bid[i]].copy()
        allowed = {0, *[bid[j] for j in placed]}
        mu, sd = np.zeros(6), np.r_[[SIGMA_T] * 3, [SIGMA_R] * 3]
        best = (np.inf, np.zeros(6), None)
        pen0 = max_pen(m, d, bid[i], allowed)
        for t in range(T):
            X = mu + sd * rng.standard_normal((K, 6))
            if t == 0:
                X[0] = 0.0
            S0 = np.empty((K, nstate))
            pen = np.empty(K)
            poses = []
            for c in range(K):
                Rd = R.from_rotvec(X[c, 3:])
                q = _R_to_wxyz(Rd * _wxyz_to_R(q0))
                p = com0 + Rd.apply(p0 - com0) + X[c, :3]
                d.qpos[:] = base
                d.qpos[a: a + 3], d.qpos[a + 3: a + 7] = p, q
                d.qvel[:] = 0
                mujoco.mj_forward(m, d)
                pen[c] = max_pen(m, d, bid[i], allowed)
                mujoco.mj_getState(m, d, S0[c], spec)
                poses.append((p, q))
            S, _ = mujoco.rollout.rollout(m, datas, S0, nstep=nstep)
            E = np.empty(K)
            for c in range(K):
                mujoco.mj_setState(m, d, S[c, -1], spec)
                qf = d.qpos
                e = 0.0
                for j in [*placed, i]:
                    pj = poses[c][0] if j == i else q_place[j][0]
                    qj = poses[c][1] if j == i else q_place[j][1]
                    e += 100 * np.linalg.norm(qf[jadr[j]: jadr[j] + 3] - pj) + angle_deg(qf[jadr[j] + 3: jadr[j] + 7], qj) / DEG_PER_CM
                E[c] = e + W_PEN * 100 * pen[c] + 100 * np.linalg.norm(X[c, :3]) + np.degrees(np.linalg.norm(X[c, 3:])) / DEG_PER_CM
            if t == 0:
                e_rec = float(E[0])
            el = np.argsort(E)[: max(2, int(ELITE * K))]
            if E[el[0]] < best[0]:
                best = (float(E[el[0]]), X[el[0]].copy(), poses[el[0]], float(pen[el[0]]))
            mu, sd = X[el].mean(0), X[el].std(0) + 1e-4
        p, q = best[2]
        base[a: a + 3], base[a + 3: a + 7] = p, q
        placed.append(i)
        q_place[i] = (p.copy(), q.copy())
        rep[i] = {"energy_at_reconstructed_pose": round(e_rec, 3), "energy_chosen": round(best[0], 3),
                  "translation_m": np.round(best[1][:3], 4).tolist(),
                  "norm_m": round(float(np.linalg.norm(best[1][:3])), 4),
                  "rotation_deg": round(float(np.degrees(np.linalg.norm(best[1][3:]))), 1),
                  "pen_at_reconstructed_pose_m": round(pen0, 4), "pen_at_chosen_pose_m": round(best[3], 4),
                  "rollouts": K * T}
        log(i, rep[i])
    d.qpos[:] = base
    d.qvel[:] = 0
    mujoco.mj_forward(m, d)
    return rep

