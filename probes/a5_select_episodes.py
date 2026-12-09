"""A5: select DROID episodes for the baseline by a rule fixed before any replay.

Rule (also in results/2026-12-11/report.md §A5):
 1. KarlP calibration source GT, quality (mask IoU) >= 0.85, episode in a success/ folder.
 2. language_instruction1 is "put/place/move X on/in Y" (X, Y <= 3 words, no and / , / then).
 3. X not deformable, Y not furniture.
 4. shuffle with random.Random(0); forced episodes first.
 5. at most 2 per lab.
 6. stereo MP4 of the calibrated camera exists (bucket listing).
 7. frame 0 checked by eye (contact sheet made here; decisions passed back with --decisions).
 8. stop at N accepted.

Modes:
  candidates: steps 1-6 for the first --max-check candidates; downloads the calibrated camera's mono MP4 into
              <droid_root>/_frame0/<uuid>/ and writes frame 0 + a contact sheet.
  download:   for the uuids in --accept, downloads metadata json, trajectory.h5 and the calibrated camera's mono and
              stereo MP4s into <droid_root>/<short name>/ (the layout d1_droid_replay.py reads).
"""
import argparse
import json
import random
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

BUCKET = "gresearch"
ROOT = "robotics/droid_raw/1.0.1"
FORCED = ["PennPAL+06b0ffa5+2023-04-29-18h-21m-36s"]
FORCED_PREFIX = ["GuptaLab+", "2023-05-19-10h-59m-41s"]  # uuid user hash unknown until listed
EXTRA = "RAIL+80edfcb1+2023-06-29-13h-57m-05s"

RX = re.compile(r"^(?:put|place|move) (?:the |a |an )?(?P<x>[a-z][a-z \-]*?) "
                r"(?P<prep>on top of|onto|on|into|inside|in to|in) (?:the |a |an )?(?P<y>[a-z][a-z \-]*?)\.?$")
DEFORM = ["cloth", "towel", "napkin", "rag", "tissue", "paper", "bag", "rope", "cable", "wire", "string", "sponge",
          "sock", "shirt", "clothes", "fabric", "glove", "tape measure", "scarf", "hat", "dough", "water"]
FURN = ["table", "counter", "desk", "shelf", "drawer", "cabinet", "sink", "floor", "stove", "oven", "microwave",
        "chair", "fridge", "refrigerator", "dishwasher"]


def instr_ok(s):
    s = s.strip().lower()
    if any(t in s for t in [" and ", ",", " then "]):
        return None, "multi-step"
    m = RX.match(s)
    if not m:
        return None, "not put-X-on-Y"
    x, y = m.group("x").strip(), m.group("y").strip()
    if len(x.split()) > 3 or len(y.split()) > 3:
        return None, "phrase > 3 words"
    if any(re.search(rf"\b{d}", x) for d in DEFORM):
        return None, f"deformable object ({x})"
    if any(re.search(rf"\b{f}", y) for f in FURN):
        return None, f"furniture target ({y})"
    return (x, y), "ok"


def gcs_list(prefix):
    q = urllib.parse.urlencode({"prefix": prefix, "fields": "items(name,size)"})
    with urllib.request.urlopen(f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o?{q}", timeout=60) as r:
        return {i["name"]: int(i["size"]) for i in json.load(r).get("items", [])}


def gcs_get(name, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        return
    url = f"https://storage.googleapis.com/{BUCKET}/" + urllib.parse.quote(name)
    subprocess.run(["curl", "-sfL", "--retry", "3", "-o", str(dst) + ".part", url], check=True)
    Path(str(dst) + ".part").rename(dst)


def short_name(uuid):
    lab, _, ts = uuid.split("+")  # ts = 2023-05-19-10h-59m-41s
    h, mi, se = re.match(r".*-(\d\d)h-(\d\d)m-(\d\d)s$", ts).groups()
    return f"{lab}_{ts[:10]}_{h}{mi}{se}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["candidates", "download"], required=True)
    ap.add_argument("--droid-root", type=Path, default=Path.home() / "vla-recon/droid")
    ap.add_argument("--max-check", type=int, default=30)
    ap.add_argument("--per-lab", type=int, default=2)
    ap.add_argument("--accept", nargs="*", default=[])
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    idx = a.droid_root / "_index"
    ann = json.loads((idx / "aggregated-annotations-030724.json").read_text())
    ext = json.loads((a.droid_root / "karlp/cam2base_extrinsics.json").read_text())
    a.out.mkdir(parents=True, exist_ok=True)

    if a.mode == "download":
        done = []
        for uuid in a.accept:
            e = ext[uuid]
            serial = [k for k in e if k.isdigit()][0]
            rel = e["relative_path"]
            d = a.droid_root / ("PennPAL" if uuid == FORCED[0] else "RAIL" if uuid == EXTRA else short_name(uuid))
            names = gcs_list(f"{ROOT}/{rel}/")
            want = [n for n in names if n.endswith("trajectory.h5") or (n.split("/")[-1].startswith("metadata_"))
                    or n.endswith(f"MP4/{serial}.mp4") or n.endswith(f"MP4/{serial}-stereo.mp4")]
            for n in want:
                sub = n[len(f"{ROOT}/{rel}/"):]
                gcs_get(n, d / sub)
            done.append({"uuid": uuid, "dir": str(d), "files": {n.split("/")[-1]: names[n] for n in want}})
            print(uuid, "->", d, sum(names[n] for n in want) / 1e6, "MB", flush=True)
        (a.out / "downloads.json").write_text(json.dumps(done, indent=1))
        return

    rows = []
    for uuid, e in ext.items():
        if e.get("source") != "GT" or (e.get("quality_metric") or 0) < 0.85:
            continue
        if "/success/" not in e["relative_path"]:
            continue
        ins = ann.get(uuid, {}).get("language_instruction1", "")
        xy, why = instr_ok(ins)
        rows.append({"uuid": uuid, "lab": uuid.split("+")[0], "iou": e["quality_metric"], "instruction": ins,
                     "xy": xy, "rule23": why})
    passed = [r for r in rows if r["xy"]]
    print(f"step 1 (GT, IoU>=0.85, success): {len(rows)}; steps 2-3: {len(passed)}")
    random.Random(0).shuffle(passed)
    forced = [r for r in passed if r["uuid"] in FORCED or (r["uuid"].startswith(FORCED_PREFIX[0])
                                                            and r["uuid"].endswith(FORCED_PREFIX[1]))]
    for f in FORCED + [FORCED_PREFIX[1]]:
        if not any(f in r["uuid"] for r in forced):
            hit = [r for r in rows if f in r["uuid"]]
            print("forced episode not passing rule 2-3:", f, hit[:1])
            forced += [dict(h, forced_despite=h["rule23"]) for h in hit[:1]]
    order = forced + [r for r in passed if r not in forced]
    per_lab, checked = {}, []
    for r in order:
        if len(checked) >= a.max_check:
            break
        if per_lab.get(r["lab"], 0) >= a.per_lab:
            continue
        e = ext[r["uuid"]]
        serial = [k for k in e if k.isdigit()][0]
        names = gcs_list(f"{ROOT}/{e['relative_path']}/recordings/MP4/")
        mono = f"{ROOT}/{e['relative_path']}/recordings/MP4/{serial}.mp4"
        st = f"{ROOT}/{e['relative_path']}/recordings/MP4/{serial}-stereo.mp4"
        r.update(serial=serial, stereo=st in names, stereo_mb=names.get(st, 0) / 1e6, mono=mono in names)
        if not r["stereo"] or not r["mono"]:
            r["rule6"] = "no stereo MP4" if not r["stereo"] else "no mono MP4"
            checked.append(r)
            print("skip", r["uuid"], r["rule6"], flush=True)
            continue
        fd = a.droid_root / "_frame0" / r["uuid"]
        fd.mkdir(parents=True, exist_ok=True)
        png = fd / "frame0.png"
        if not png.exists():  # first frame only, read over HTTPS range requests (no full MP4 download)
            url = f"https://storage.googleapis.com/{BUCKET}/" + urllib.parse.quote(mono)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", url, "-frames:v", "1", str(png)], check=True)
        r["frame0"] = str(png)
        r["rule6"] = "ok"
        per_lab[r["lab"]] = per_lab.get(r["lab"], 0) + 1
        checked.append(r)
        print("cand", r["uuid"], r["iou"], r["instruction"], flush=True)
    (a.out / "candidates.json").write_text(json.dumps({"n_step1": len(rows), "n_step23": len(passed),
                                                       "checked": checked}, indent=1))


if __name__ == "__main__":
    main()
