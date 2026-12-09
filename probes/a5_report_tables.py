"""Rewrite the two A5 tables in results/2026-12-11/report.md (between <!-- a5:rule --> / <!-- a5:eye --> markers and
<!-- /a5 -->) from runs/a5/table.json and runs/a5-eye/table.json (probes/a5_table.py output)."""
import json, re, sys
from pathlib import Path
NAMES = {"c1_mono": "c1 mono s = 1", "c2_mono_robotref": "c2 mono, robot-ref", "c3_stereo": "c3 stereo + snap",
         "c4_stereo_robotref": "c4 stereo + snap, robot-ref", "c5_demo": "c5 demo-calibrated",
         "c6_mono_focal": "c6 mono, known focal"}

def cell(x):
    if x["mode"] == "success":
        return "**S**"
    if x["mode"] == "not run":
        return f"not run ({x['why']})"
    if x["mode"] == "scene broke":
        return f"scene broke (moved {max(x['settle_moved_cm'].values())} cm in settle)"
    return f"{x['mode']} ({x['grasp_dist_cm']} cm)"

def table(j, eye=None):
    conds = [k[:-5] for k in j["totals"] if k.endswith("-none")]
    out = "| episode | " + " | ".join(NAMES[c] for c in conds) + " |\n" + "|---" * (len(conds) + 1) + "|\n"
    for sc, v in j["episodes"].items():
        name = sc.replace("a5_", "").replace("_", " ", 1)
        if eye and sc in eye and eye[sc].get("X"):
            name += f" ({eye[sc]['X']} / {eye[sc]['Y']})"
        cs = []
        for c in conds:
            a, b = cell(v["cells"][f"{c}-none"]), cell(v["cells"][f"{c}-weld"])
            cs.append(a if a == b else f"{a} / {b}")
        out += f"| {name} | " + " | ".join(cs) + " |\n"
    t = j["totals"]
    out += "| **success, plain / assist** | " + " | ".join(
        f"{t[c + '-none'][0]} of {t[c + '-none'][1]} / {t[c + '-weld'][0]} of {t[c + '-weld'][1]}" for c in conds) + " |\n"
    return out

p = Path("results/2026-12-11/report.md"); s = p.read_text()
eye = json.loads(Path("runs/a5-select/eye_map.json").read_text())
for tag, f, e in (("rule", "runs/a5/table.json", None), ("eye", "runs/a5-eye/table.json", eye)):
    new = f"<!-- a5:{tag} -->\n" + table(json.loads(Path(f).read_text()), e) + "<!-- /a5 -->"
    s, n = re.subn(rf"<!-- a5:{tag} -->.*?<!-- /a5 -->", lambda m: new, s, flags=re.S)
    assert n == 1, tag
p.write_text(s)
print("ok")
