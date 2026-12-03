"""General pipeline, settle step: Real2Sim stage 1 (arXiv 2602.12633, "Real-to-Sim for Highly Cluttered Environments via
Physics-Consistent Inter-Object Reasoning", Sec. IV-B), re-implemented on our collision proxies. Report §6f.

What the paper does (stage 1, geometry-aware): a support graph from geometry only; then object poses in SE(3) are optimised
jointly with L = lambda_c * sum_edges L_con + lambda_v * sum L_vis.
  support edge   each object's parent = the candidate below it (upward-facing plane under the object, xy overlap) with
                 the highest H = (1 - d_gap) * (1 - d_com); d_gap = normalised gap between the child's bottom and the
                 parent's plane, d_com = distance of the child's centre of mass from the parent's support polygon.
  proximity edge any pair whose bounding boxes overlap.
  L_con          support pair: mean over child surface samples of max(0, -SDF_parent) (penetration)
                 + max(0, mean of the K smallest SDF_parent values) (multi-contact: pulls K samples onto the parent);
                 proximity-only pair: the penetration term only.
  L_vis          anchors each pose to its initial (fitted) estimate.
What is NOT reproduced: stage 2 (DiffSDFSim differentiable physics over pose, COM, mass, friction; root-to-leaf), and
Kaolin mesh SDFs. The paper's own ablation: stage 1 alone 58-61% stable vs 86-89% with stage 2. Here the normal 2 s MuJoCo
settle follows instead.
Choices the paper does not state (fixed before any run): SDFs and surface samples are of the collision proxies (union of
boxes; analytic SDF), so the optimisation sees exactly what MuJoCo collides; world supports (counter, shelf, wall boxes,
floor plane) are fixed parents/neighbours; d_gap normalised by the child's height, d_com by its footprint half-diagonal;
a best H of 0 means no support edge; K = 3; lambda_c = 1 with lengths in cm; L_vis = 0.05 * (|dt|_cm^2 + (|dr|_deg / 10)^2); Adam (lr 0.05 in cm / 0.1 rad
units scaled below), ITERS steps, central-difference gradients.
"""
import mujoco
import numpy as np
from scipy.spatial.transform import Rotation as R

K_CONTACT = 3
W_VIS = 0.05
ITERS, LR = 400, 0.03
N_SAMPLES_PER_BOX = 200
H_FD = 1e-4
CM = 100.0


def box_sdf(x, c, Rb, half):
    """signed distance (m) of points x (N,3) to a box (centre c, rotation Rb, half extents)."""
    loc = (x - c) @ Rb
    q = np.abs(loc) - half
    return np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0)


def _boxes(m, d, body):
    out = []
    for g in range(m.ngeom):
        if m.geom_bodyid[g] == body and (m.geom_contype[g] or m.geom_conaffinity[g]) and m.geom_type[g] == mujoco.mjtGeom.mjGEOM_BOX:
            out.append(g)
    return out


def optimise(m, d, bid, jadr, log=print, seed=0):
    rng = np.random.default_rng(seed)
    n = len(bid)
    mujoco.mj_forward(m, d)
    # per object: boxes in the body frame, surface samples in the body frame, initial pose, COM
    obj = []
    for i in range(n):
        b = bid[i]
        Rb0, pb0 = d.xmat[b].reshape(3, 3).copy(), d.xpos[b].copy()
        bx, pts = [], []
        for g in _boxes(m, d, b):
            Rg = d.geom_xmat[g].reshape(3, 3)
            lc, lR, h = Rb0.T @ (d.geom_xpos[g] - pb0), Rb0.T @ Rg, m.geom_size[g].copy()
            bx.append((lc, lR, h))
            # uniform samples on the six faces, area-weighted
            areas = np.array([h[1] * h[2], h[1] * h[2], h[0] * h[2], h[0] * h[2], h[0] * h[1], h[0] * h[1]])
            f = rng.choice(6, N_SAMPLES_PER_BOX, p=areas / areas.sum())
            u = rng.uniform(-1, 1, (N_SAMPLES_PER_BOX, 3)) * h
            ax = f // 2
            u[np.arange(N_SAMPLES_PER_BOX), ax] = np.where(f % 2, 1, -1) * h[ax]
            pts.append(lc + u @ lR.T)
        P = np.concatenate(pts)
        # drop samples inside another box of the same body (internal faces of a tray)
        inside = np.zeros(len(P), bool)
        for lc, lR, h in bx:
            inside |= box_sdf(P, lc, lR, h) < -1e-4
        obj.append({"boxes": bx, "P": P[~inside], "R0": Rb0, "p0": pb0, "com0": d.xipos[b].copy()})
    world = []
    for g in range(m.ngeom):
        if m.geom_bodyid[g] == 0 and (m.geom_contype[g] or m.geom_conaffinity[g]):
            if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_BOX:
                world.append(("box", d.geom_xpos[g].copy(), d.geom_xmat[g].reshape(3, 3).copy(), m.geom_size[g].copy()))
            elif m.geom_type[g] == mujoco.mjtGeom.mjGEOM_PLANE:
                Rg = d.geom_xmat[g].reshape(3, 3)
                world.append(("plane", d.geom_xpos[g].copy(), Rg[:, 2].copy(), None))

    def pose(i, x):
        Rd = R.from_rotvec(x[3:]).as_matrix()
        o = obj[i]
        Rw = Rd @ o["R0"]
        pw = o["com0"] + Rd @ (o["p0"] - o["com0"]) + x[:3]
        return Rw, pw

    def world_boxes(i, x):
        Rw, pw = pose(i, x)
        return [(pw + Rw @ lc, Rw @ lR, h) for lc, lR, h in obj[i]["boxes"]]

    def sdf_obj(Xw, i, x):
        return np.min([box_sdf(Xw, c, Rb, h) for c, Rb, h in world_boxes(i, x)], axis=0)

    def sdf_world(Xw, k):
        kind, c, a, h = world[k]
        return box_sdf(Xw, c, a, h) if kind == "box" else (Xw - c) @ a

    def samples(i, x):
        Rw, pw = pose(i, x)
        return obj[i]["P"] @ Rw.T + pw

    # ---- support graph (geometry only), at the initial poses
    zero = np.zeros(6)
    S0 = [samples(i, zero) for i in range(n)]
    bottom = [float(S.min(0)[2]) for S in S0]
    height = [float(np.ptp(S[:, 2])) for S in S0]
    com = [o["com0"] for o in obj]
    halfdiag = [float(np.linalg.norm(np.ptp(S[:, :2], 0)) / 2) for S in S0]
    aabb = [(S.min(0), S.max(0)) for S in S0]

    def top_faces(boxes):
        """upward-facing face of each box: (z, xy polygon corners)."""
        out = []
        for c, Rb, h in boxes:
            k = int(np.argmax(np.abs(Rb[2])))
            s = np.sign(Rb[2, k])
            fc = c + s * h[k] * Rb[:, k]
            o = [j for j in range(3) if j != k]
            corners = np.array([fc + a * h[o[0]] * Rb[:, o[0]] + b * h[o[1]] * Rb[:, o[1]] for a in (-1, 1) for b in (-1, 1)])
            out.append((float(fc[2]), corners[:, :2]))
        return out

    def poly_dist(pt, poly):
        from scipy.spatial import ConvexHull
        from matplotlib.path import Path as MPath
        hull = poly[ConvexHull(poly).vertices]
        if MPath(hull).contains_point(pt):
            return 0.0
        segs = np.c_[hull, np.roll(hull, -1, 0)]
        best = np.inf
        for x0, y0, x1, y1 in segs:
            a, b = np.array([x0, y0]), np.array([x1, y1])
            t = np.clip((pt - a) @ (b - a) / max((b - a) @ (b - a), 1e-12), 0, 1)
            best = min(best, np.linalg.norm(pt - (a + t * (b - a))))
        return best

    cands = {i: [] for i in range(n)}
    for i in range(n):
        for j in range(-len(world), n):  # negative = world geom index -(k+1)
            if j == i:
                continue
            if j >= 0:
                faces = top_faces(world_boxes(j, zero))
                lo, hi = aabb[j]
            else:
                kind, c, a, h = world[-j - 1]
                if kind == "plane":
                    faces = [(float(c[2]), np.array([[-50, -50], [50, -50], [50, 50], [-50, 50.]]))]
                    lo, hi = np.array([-50, -50, -50.]), np.array([50, 50, c[2]])
                else:
                    faces = top_faces([(c, a, h)])
                    ext = np.abs(a) @ h
                    lo, hi = c - ext, c + ext
            if not (lo[0] <= aabb[i][1][0] and aabb[i][0][0] <= hi[0] and lo[1] <= aabb[i][1][1] and aabb[i][0][1] <= hi[1]):
                continue
            for z, poly in faces:
                if z > com[i][2]:  # a support plane lies below the child's centre of mass
                    continue
                d_gap = min(1.0, abs(bottom[i] - z) / max(height[i], 1e-3))
                d_com = min(1.0, poly_dist(com[i][:2], poly) / max(halfdiag[i], 1e-3))
                cands[i].append(((1 - d_gap) * (1 - d_com), j, z))
    # H = 0 means no candidate is a valid support (gap or COM test fully failed): no support edge
    parent = {i: (max(cands[i])[1] if cands[i] and max(cands[i])[0] > 0 else None) for i in range(n)}
    score = {i: (round(max(cands[i])[0], 3) if cands[i] else None) for i in range(n)}
    prox = [(i, j) for i in range(n) for j in range(i + 1, n)
            if np.all(aabb[i][0] <= aabb[j][1]) and np.all(aabb[j][0] <= aabb[i][1])]
    log("support parents", parent, "scores", score, "proximity", prox)

    # ---- loss
    def loss(X):
        Xs = X.reshape(n, 6)
        Sw = [samples(i, Xs[i]) for i in range(n)]
        L = 0.0
        for i in range(n):
            # penetration into every world geom (the root is fixed; all world geoms are neighbours)
            for k in range(len(world)):
                L += CM * np.mean(np.maximum(0, -sdf_world(Sw[i], k)))
            p = parent[i]
            if p is not None:
                sd = sdf_world(Sw[i], -p - 1) if p < 0 else sdf_obj(Sw[i], p, Xs[p])
                if p >= 0:
                    L += CM * np.mean(np.maximum(0, -sd))
                L += CM * max(0.0, float(np.mean(np.partition(sd, K_CONTACT)[:K_CONTACT])))
        for i, j in prox:
            if parent[i] == j:
                continue
            L += CM * np.mean(np.maximum(0, -sdf_obj(Sw[i], j, Xs[j])))
            L += CM * np.mean(np.maximum(0, -sdf_obj(Sw[j], i, Xs[i])))
        dt = CM * np.linalg.norm(Xs[:, :3], axis=1)
        dr = np.degrees(np.linalg.norm(Xs[:, 3:], axis=1)) / 10
        return L + W_VIS * float(np.sum(dt ** 2 + dr ** 2))

    X = np.zeros(6 * n)
    scale = np.tile([0.01, 0.01, 0.01, 0.1, 0.1, 0.1], n)  # Adam step in units of 1 cm / 0.1 rad
    mom, vel = np.zeros_like(X), np.zeros_like(X)
    L0 = loss(X)
    for t in range(1, ITERS + 1):
        g = np.empty_like(X)
        for k in range(len(X)):
            e = np.zeros_like(X)
            e[k] = H_FD
            g[k] = (loss(X + e) - loss(X - e)) / (2 * H_FD)
        g *= scale
        mom = 0.9 * mom + 0.1 * g
        vel = 0.999 * vel + 0.001 * g * g
        X -= LR * scale * (mom / (1 - 0.9 ** t)) / (np.sqrt(vel / (1 - 0.999 ** t)) + 1e-8)
    L1 = loss(X)
    log("loss", round(L0, 3), "->", round(L1, 3))
    Xs = X.reshape(n, 6)
    rep = {}
    for i in range(n):
        Rw, pw = pose(i, Xs[i])
        a = jadr[i]
        d.qpos[a: a + 3] = pw
        x, y, z, w = R.from_matrix(Rw).as_quat()
        d.qpos[a + 3: a + 7] = [w, x, y, z]
        p = parent[i]
        rep[i] = {"support_parent": None if p is None else (f"o{p}" if p >= 0 else f"world{-p - 1}"),
                  "support_score_H": score[i],
                  "translation_m": np.round(Xs[i, :3], 4).tolist(),
                  "norm_m": round(float(np.linalg.norm(Xs[i, :3])), 4),
                  "rotation_deg": round(float(np.degrees(np.linalg.norm(Xs[i, 3:]))), 1),
                  "loss_start": round(L0, 3), "loss_end": round(L1, 3), "iters": ITERS}
    d.qvel[:] = 0
    mujoco.mj_forward(m, d)
    return rep
