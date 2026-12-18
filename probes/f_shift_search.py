"""S-search (answer-key placement, LABELLED diagnostic; rule in recon-fixes.md, Dec 18).
c17 scenes, by-eye map, plain replay with exactly the f_cond.sh settings, moved object shifted on a +-4 cm grid (stage 1);
container grid for episodes that lift but never succeed (stage 2). CPU only. Usage: f_shift_search.py [--jobs 6]"""
import json, os, subprocess, sys, itertools, argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; os.chdir(ROOT)
IE = os.path.expanduser("~/miniconda3/envs/ie/bin/python"); KP = os.path.expanduser("~/vla-recon/droid/karlp")
ENV = dict(os.environ, MUJOCO_GL="egl", __EGL_VENDOR_LIBRARY_FILENAMES="/usr/share/glvnd/egl_vendor.d/50_mesa.json",
           MUJOCO_EGL_DEVICE_ID="1", OMP_NUM_THREADS="2")
OUT = ROOT / "runs/fix/shift_search"; G = [i / 100 for i in range(-4, 5)]
ap = argparse.ArgumentParser(); ap.add_argument("--jobs", type=int, default=6); a = ap.parse_args()

def episodes():
    for line in open("runs/a5-select/recon_queue.txt"):
        ep, sc = line.rstrip("\n").split("\t")[:2]
        d = Path(os.path.expanduser(f"~/vla-recon/droid/{ep}"))
        if not d.is_dir(): d = sorted(Path(os.path.expanduser("~/vla-recon/droid")).glob(f"*{ep}*"))[0]
        yield ep, sc, d

def run(sc, d, tag, sx, sy, cx=None, cy=None):
    R = ROOT / f"runs/fix-eye/{sc}/stereo-thin"; o = OUT / sc / tag
    if (o / "replay.json").exists(): return json.load(open(o / "replay.json"))
    f = json.load(open(R / "stereo_fit.json"))["objects"]; i = {v["mask"]: k for k, v in f.items()}
    cmd = ["nice", IE, "probes/d1_droid_replay.py", "--spec", str(R / "scene_spec.json"), "--episode-dir", str(d), "--karlp", KP,
           "--object", i["object"], "--container", i["container"], "--scale", "none", "--grip", "binary", "--multiccd",
           "--gripper", "parallel", "--pj-force", "40", "--arm-gravcomp", "--mount-roll", "45", "--assist", "none", "--no-video",
           f"--shift-object= {sx:.2f} {sy:.2f} 0", "--out", str(o)]
    if cx is not None: cmd.append(f"--shift-container= {cx:.2f} {cy:.2f} 0")
    o.mkdir(parents=True, exist_ok=True)
    with open(o / "log.txt", "w") as lg: rc = subprocess.run(cmd, env=ENV, stdout=lg, stderr=lg, stdin=subprocess.DEVNULL).returncode
    return json.load(open(o / "replay.json")) if rc == 0 and (o / "replay.json").exists() else None

def summ(rows, key):
    ok = [r for r in rows if r[key]]; n = min(ok, key=lambda r: (r["dx"]**2 + r["dy"]**2), default=None)
    return {"n_points": len(ok), "nearest": None if n is None else [n["dx"], n["dy"], round(100 * (n["dx"]**2 + n["dy"]**2) ** .5, 2)]}

res = {}
with ThreadPoolExecutor(a.jobs) as ex:
    for ep, sc, d in episodes():
        if not (ROOT / f"runs/fix-eye/{sc}/stereo-thin/scene_spec.json").exists():
            res[ep] = {"scene": False}; print(ep, "no scene (counts as failure)", flush=True); continue
        pts = list(itertools.product(G, G))
        out = list(ex.map(lambda p: run(sc, d, f"o_{p[0]:+.2f}_{p[1]:+.2f}", *p), pts))
        rows = [{"dx": p[0], "dy": p[1], "ok": bool(r and r["success"]), "lift": bool(r and r["object_max_lift_m"] >= 0.05), "err": r is None}
                for p, r in zip(pts, out)]
        z = [r for r in rows if r["dx"] == 0 and r["dy"] == 0][0]
        e = {"scene": True, "zero_shift_success": z["ok"], "errors": sum(r["err"] for r in rows), "stage1_success": summ(rows, "ok"),
             "stage1_lift": summ(rows, "lift")}
        if e["stage1_lift"]["nearest"] and not e["stage1_success"]["nearest"]:
            sx, sy = e["stage1_lift"]["nearest"][:2]
            out2 = list(ex.map(lambda p: run(sc, d, f"c_{sx:+.2f}_{sy:+.2f}_{p[0]:+.2f}_{p[1]:+.2f}", sx, sy, *p), pts))
            rows2 = [{"dx": p[0], "dy": p[1], "ok": bool(r and r["success"]), "err": r is None} for p, r in zip(pts, out2)]
            e["stage2_object_shift"] = [sx, sy]; e["stage2_success"] = summ(rows2, "ok"); e["stage2_errors"] = sum(r["err"] for r in rows2)
        e["any_success"] = bool(e["stage1_success"]["nearest"] or (e.get("stage2_success") or {}).get("nearest"))
        res[ep] = e; print(ep, json.dumps(e), flush=True)
        json.dump(res, open(OUT / "summary.json", "w"), indent=1)
print(f"== answer-key placement (+-4 cm): {sum(v.get('any_success', False) for v in res.values())} of {len(res)} replay plain")
